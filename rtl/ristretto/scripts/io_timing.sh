#!/bin/bash
# io_timing.sh SYNTH_DIR [LIB] [WIRE_LOAD] [PERIOD_NS]: DRAM pin timing of a pdk_15 netlist (pdk_15/scripts/synth15.sh's
# OUTDIR) under scripts/ristretto_io.sdc, with propagated clocks. PERIOD_NS: the pin clock's period (default 62.5, an
# 8 MHz core). Prints the largest (or, for t_OFF, smallest) DRAM parameter each check allows: the parameter assumed in
# the SDC plus the check's worst slack. Pad and board delays are the SDC's parameters (default 0: the numbers are at the
# core's pins); override them as Tcl assignments in IO_PARAMS, e.g. IO_PARAMS='set ristretto_pad_out 10' (see
# ristretto_io.sdc for the parameters; scripts/dram_margins.sh passes estimated pad delays this way). A second analysis
# checks the row address against RAS and n_nren (t_ASR, t_RAH; ristretto_io.sdc, ristretto_row_pass).
set -e
export PATH=/opt/asic_tools/opensta/bin:$PATH
S=$(cd "$(dirname "$0")" && pwd)
K=$(cd "$S/../../../../pdk_15" && pwd)
DIR=$(realpath "$1"); LIB=${2:-$K/lib/vsclib_abn15.lib}; WL=${3:-large}
PERIOD=${4:-62.5}
TCL=$(mktemp --suffix=.tcl)
cat > $TCL <<EOF
read_liberty $LIB
read_verilog $DIR/netlist.v
link_design BrewV1Top
$( [ "$WL" != none ] && echo "set_wire_load_model -name $WL" )
create_clock -name clk -period $PERIOD [get_ports clk]
${IO_PARAMS}
source $S/ristretto.sdc
source $S/ristretto_io.sdc
foreach v {t_cac t_off t_asc t_cah t_aa t_rac t_ds pad_in cas_fall_min cas_fall_max cas_rise_min ras_fall_max addr_min addr_max dout_min dout_max} { puts "param \$v [set ristretto_\$v]" }
proc chk {name args} { puts "== \$name"; report_checks {*}\$args -format end -digits 2 }
chk cac0 -from [get_clocks cas0] -path_delay max
chk cac1 -from [get_clocks cas1] -path_delay max
chk off  -from \$ristretto_din -path_delay min
chk cah0 -to [get_clocks cas0] -through \$ristretto_addr -path_delay min
chk cah1 -to [get_clocks cas1] -through \$ristretto_addr -path_delay min
chk aa   -to [get_clocks clk] -through \$ristretto_addr -path_delay max
chk rac  -to [get_clocks clk] -through [get_ports {dram_n_ras_a dram_n_ras_b}] -path_delay max
EOF
cat >> $TCL <<'EOF'
chk asc0 -to [get_clocks cas0] -through $ristretto_addr -path_delay max
chk asc1 -to [get_clocks cas1] -through $ristretto_addr -path_delay max
chk ds0  -to [get_clocks cas0] -through $ristretto_dout -path_delay max
chk ds1  -to [get_clocks cas1] -through $ristretto_dout -path_delay max
chk dh0  -to [get_clocks cas0] -through $ristretto_dout -path_delay min
chk dh1  -to [get_clocks cas1] -through $ristretto_dout -path_delay min
puts "param t_dh [set ristretto_t_dh]"
EOF
# second pass: the row address against RAS and n_nren (ristretto_io.sdc, ristretto_row_pass)
TCL2=$(mktemp --suffix=.tcl)
trap 'rm -f $TCL $TCL2' EXIT
cat > $TCL2 <<EOF
read_liberty $LIB
read_verilog $DIR/netlist.v
link_design BrewV1Top
$( [ "$WL" != none ] && echo "set_wire_load_model -name $WL" )
create_clock -name clk -period $PERIOD [get_ports clk]
${IO_PARAMS}
set ristretto_row_pass 1
source $S/ristretto.sdc
source $S/ristretto_io.sdc
foreach v {t_asr t_rah} { puts "param \$v [set ristretto_\$v]" }
proc chk {name args} { puts "== \$name"; report_checks {*}\$args -format end -digits 2 }
chk asr -to [get_clocks {rasa rasb}] -through \$ristretto_addr -path_delay max
chk rah -to [get_clocks {rasa rasb}] -through \$ristretto_addr -path_delay min
chk asrn -to [get_clocks nren] -through \$ristretto_addr -path_delay max
chk rahn -to [get_clocks nren] -through \$ristretto_addr -path_delay min
EOF
{ sta -no_init -no_splash -exit $TCL < /dev/null 2>&1; sta -no_init -no_splash -exit $TCL2 < /dev/null 2>&1; } | awk -v lib="$(basename $LIB)" -v wl=$WL -v period=$PERIOD '
  /^param/ { p[$2] = $3; next }
  /^== / { c = $2; next }
  /\((MET|VIOLATED)\)/ { v = $(NF-1) + 0; if (!(c in s) || v < s[c]) s[c] = v }     # the worst over path groups
  function m(a, b) { return a < b ? a : b }
  END {
    printf "%s, wire load %s, clk period %s ns\n", lib, wl, period
    printf "  pads (ns, min/max at the DRAM): CAS fall %g/%g, CAS rise %g/-, RAS fall -/%g, address %g/%g, data out %g/%g, data in %g\n", p["cas_fall_min"], p["cas_fall_max"], p["cas_rise_min"], p["ras_fall_max"], p["addr_min"], p["addr_max"], p["dout_min"], p["dout_max"], p["pad_in"]
    printf "  t_CAC  <= %6.2f ns   (low byte %.2f, high byte %.2f)\n", p["t_cac"] + m(s["cac0"], s["cac1"]), p["t_cac"] + s["cac0"], p["t_cac"] + s["cac1"]
    printf "  t_AA   <= %6.2f ns\n", p["t_aa"] + s["aa"]
    printf "  t_RAC  <= %6.2f ns\n", p["t_rac"] + s["rac"]
    printf "  t_OFF  >= %6.2f ns   (DRAM data hold after CAS rises)\n", p["t_off"] - s["off"]
    printf "  t_ASC  <= %6.2f ns   (CAS0 %.2f, CAS1 %.2f; negative: the address changes after CAS falls)\n", p["t_asc"] + m(s["asc0"], s["asc1"]), p["t_asc"] + s["asc0"], p["t_asc"] + s["asc1"]
    printf "  t_CAH  <= %6.2f ns   (CAS0 %.2f, CAS1 %.2f)\n", p["t_cah"] + m(s["cah0"], s["cah1"]), p["t_cah"] + s["cah0"], p["t_cah"] + s["cah1"]
    printf "  t_DS   <= %6.2f ns   (low byte %.2f, high byte %.2f; negative: data changes after CAS falls)\n", p["t_ds"] + m(s["ds0"], s["ds1"]), p["t_ds"] + s["ds0"], p["t_ds"] + s["ds1"]
    printf "  t_DH   <= %6.2f ns   (low byte %.2f, high byte %.2f)\n", p["t_dh"] + m(s["dh0"], s["dh1"]), p["t_dh"] + s["dh0"], p["t_dh"] + s["dh1"]
    printf "  t_ASR  <= %6.2f ns   (RAS; the board latch on n_nren: %.2f; negative: the row comes after the strobe falls)\n", p["t_asr"] + s["asr"], p["t_asr"] + s["asrn"]
    printf "  t_RAH  <= %6.2f ns   (RAS; n_nren: %.2f)\n", p["t_rah"] + s["rah"], p["t_rah"] + s["rahn"]
  }'
