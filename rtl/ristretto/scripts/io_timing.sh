#!/bin/bash
# io_timing.sh SYNTH_DIR [LIB] [WIRE_LOAD] [PERIOD_NS]: DRAM pin timing of a pdk_15 netlist (pdk_15/scripts/synth15.sh's
# OUTDIR) under scripts/ristretto_io.sdc, with propagated clocks. Prints the largest (or, for t_OFF, smallest) DRAM
# parameter each check allows: the parameter assumed in the SDC plus the check's worst slack. Pad and board delays
# are the SDC's parameters (default 0: the numbers are at the core's pins); override them as Tcl assignments in
# IO_PARAMS, e.g. IO_PARAMS='set ristretto_pad_out 10; set ristretto_pad_in 5'.
set -e
export PATH=/opt/asic_tools/opensta/bin:$PATH
S=$(cd "$(dirname "$0")" && pwd)
K=$(cd "$S/../../../../pdk_15" && pwd)
DIR=$(realpath "$1"); LIB=${2:-$K/lib/vsclib_abn15.lib}; WL=${3:-large}; PERIOD=${4:-125}
TCL=$(mktemp --suffix=.tcl); TCL2=$(mktemp --suffix=.tcl)
trap 'rm -f $TCL $TCL2' EXIT
cat > $TCL <<EOF
read_liberty $LIB
read_verilog $DIR/netlist.v
link_design BrewV1Top
$( [ "$WL" != none ] && echo "set_wire_load_model -name $WL" )
create_clock -name clk -period $PERIOD [get_ports clk]
${IO_PARAMS}
source $S/ristretto.sdc
source $S/ristretto_io.sdc
foreach v {t_cac t_off t_asc t_cah t_aa t_rac t_ds pad_out pad_in addr_skew} { puts "param \$v [set ristretto_\$v]" }
proc chk {name args} { puts "== \$name"; report_checks {*}\$args -format end -digits 2 }
chk cac0 -from [get_clocks cas0] -path_delay max
chk cac1 -from [get_clocks cas1] -path_delay max
chk off  -from \$ristretto_din -path_delay min
chk cah0 -to [get_clocks cas0] -through \$ristretto_addr -path_delay min
chk cah1 -to [get_clocks cas1] -through \$ristretto_addr -path_delay min
chk aa   -to [get_clocks clk] -through \$ristretto_addr -path_delay max
chk rac  -to [get_clocks clk] -through [get_ports {dram_n_ras_a dram_n_ras_b}] -path_delay max
EOF
# the setup checks against the earliest CAS fall, in a pass of their own (ristretto_io.sdc, ristretto_cas_fall_pass)
sed -e 's/^\(source .*ristretto_io.sdc\)$/set ristretto_cas_fall_pass 1\n\1/' -e '/^chk /d' -e '/^foreach v /d' $TCL > $TCL2
cat >> $TCL2 <<EOF
chk asc0 -to [get_clocks cas0] -through \$ristretto_addr -path_delay max
chk asc1 -to [get_clocks cas1] -through \$ristretto_addr -path_delay max
chk ds0  -to [get_clocks cas0] -through \$ristretto_dout -path_delay max
chk ds1  -to [get_clocks cas1] -through \$ristretto_dout -path_delay max
EOF
{ sta -no_init -no_splash -exit $TCL < /dev/null 2>&1; sta -no_init -no_splash -exit $TCL2 < /dev/null 2>&1; } | awk -v lib="$(basename $LIB)" -v wl=$WL '
  /^param/ { p[$2] = $3; next }
  /^== / { c = $2; next }
  /\((MET|VIOLATED)\)/ { if (!(c in s)) s[c] = $(NF-1) + 0 }
  function m(a, b) { return a < b ? a : b }
  END {
    printf "%s, wire load %s (DRAM pins: pad_out %g, pad_in %g, addr_skew %g ns)\n", lib, wl, p["pad_out"], p["pad_in"], p["addr_skew"]
    printf "  t_CAC  <= %6.2f ns   (low byte %.2f, high byte %.2f)\n", p["t_cac"] + m(s["cac0"], s["cac1"]), p["t_cac"] + s["cac0"], p["t_cac"] + s["cac1"]
    printf "  t_AA   <= %6.2f ns\n", p["t_aa"] + s["aa"]
    printf "  t_RAC  <= %6.2f ns\n", p["t_rac"] + s["rac"]
    printf "  t_OFF  >= %6.2f ns   (DRAM data hold after CAS rises)\n", p["t_off"] - s["off"]
    printf "  t_ASC  <= %6.2f ns   (CAS0 %.2f, CAS1 %.2f; negative: the address changes after CAS falls)\n", p["t_asc"] + m(s["asc0"], s["asc1"]), p["t_asc"] + s["asc0"], p["t_asc"] + s["asc1"]
    printf "  t_CAH  <= %6.2f ns   (CAS0 %.2f, CAS1 %.2f)\n", p["t_cah"] + m(s["cah0"], s["cah1"]), p["t_cah"] + s["cah0"], p["t_cah"] + s["cah1"]
    printf "  t_DS   <= %6.2f ns   (low byte %.2f, high byte %.2f; negative: data changes after CAS falls)\n", p["t_ds"] + m(s["ds0"], s["ds1"]), p["t_ds"] + s["ds0"], p["t_ds"] + s["ds1"]
  }'
