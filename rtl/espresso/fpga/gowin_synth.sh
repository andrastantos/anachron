#!/bin/sh
# gowin_synth.sh [OUTDIR]: synthesize, place and route Espresso's FPGA configuration (espresso.py's arguments
# 8 4 0 0 0 0 4 1 1 0 4 0: no latches, clock gates or library cells; the core runs on the pin clock with clk_en, every
# other cycle) with the GoWin tools, core only: espresso_pads.sv adds the pins' tri-state drivers (the package's 37
# signal pins and the clock), no board. Default OUTDIR: build/gowin.
#   PERIOD   pin clock period in ns (default 16: 62.5 MHz, a 31.25 MHz core clock)
#   DEVICE   part number (default GW2AR-LV18QN88C8/I7, the Tang Nano 20K's), FAMILY its device name (GW2AR-18C)
#   GOWIN    install root (default /opt/gowin)
#   CST      pin constraints (default fpga/espresso_gowin.cst: I/O standard only, the placer picks the pins);
#            a board's, e.g. CST=fpga/unic_gw1_usb.cst DEVICE=GW1NR-LV9QN88C6/I5 FAMILY=GW1NR-9C for UNiC board_gw1_usb
# Timing: most registers load only when clk_en is set, so register-to-register paths get two pin cycles; the
# registers that run at pin rate (the phase toggle, whose output is clk_en; the CAS window flip-flops; din_low,
# nr_din_high, rsp_data) get one, and col_q / dram_data_out (falling edge, loaded at Q1) half a pin cycle.
# I/O timing is not constrained. Results: OUTDIR/summary.txt (resources, worst setup and hold slack, Fmax).
set -e
R=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m ${1:-$R/build/gowin})
P=${PERIOD:-16}; H=$(python3 -c "print($P/2)")
DEVICE=${DEVICE:-GW2AR-LV18QN88C8/I7}; FAMILY=${FAMILY:-GW2AR-18C}; GOWIN=${GOWIN:-/opt/gowin}
CST=$(realpath ${CST:-$R/fpga/espresso_gowin.cst})
rm -rf $OUT/impl; mkdir -p $OUT
(cd $OUT && python3 $R/rtl/espresso.py espresso-fpga.sv 8 4 0 0 0 0 4 1 1 0 4 0 > gen.log 2>&1)
FAST='u_core/ph/phase* u_core/bus1/rsp_data* u_core/bus1/din_low* u_core/bus1/nr_din_high* u_core/bus1/cas/*'
cat > $OUT/espresso.sdc <<SDC
create_clock -name clk -period $P [get_ports {sys_clk}]
set_multicycle_path -from [get_clocks {clk}] -to [get_clocks {clk}] -setup -end 2
set_multicycle_path -from [get_clocks {clk}] -to [get_clocks {clk}] -hold -end 1
set_max_delay $P -from [get_regs {$FAST}]
set_max_delay $P -to [get_regs {$FAST}]
set_max_delay $H -to [get_regs {u_core/bus1/col_q* u_core/bus1/dram_data_out*}]
SDC
cat > $OUT/run.tcl <<TCL
set_device -name $FAMILY $DEVICE
add_file $OUT/espresso-fpga.sv
add_file $R/fpga/espresso_pads.sv
add_file $CST
add_file $OUT/espresso.sdc
set_option -verilog_std sysv2017
set_option -top_module espresso_pads
set_option -output_base_name espresso
set_option -rpt_auto_place_io_info 1
foreach o {sspi mspi ready done reconfign} { set_option -use_\${o}_as_gpio 1 }
run all
TCL
# the IDE's bundled FreeType is older than the system fontconfig needs (see /opt/gowin/fixes.md); no OpenGL
cd $OUT && LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libfreetype.so QT_XCB_GL_INTEGRATION=none \
  $GOWIN/IDE/bin/gw_sh run.tcl > gw.log 2>&1 || { grep -E 'ERROR' gw.log; exit 1; }
T=$(sed 's/<[^>]*>/ /g' impl/pnr/espresso_tr_content.html | tr -s ' \n' ' ')
{
  echo "device $DEVICE, pin clock period $P ns ($(python3 -c "print(round(1000/$P,2))") MHz; core clock half that)"
  grep -A16 'Resource Usage Summary' impl/pnr/espresso.rpt.txt | grep -E 'Logic  |LUT,|SSRAM|as FF|CLS|I/O Port'
  echo "$T" | grep -o 'Max Frequency Summary.\{0,120\}' | sed 's/.*Entity 1 clk [0-9.]*(MHz) \([0-9.]*\)(MHz).*/Fmax (pin clock, with the multicycle paths): \1 MHz/'
  echo "$T" | grep -o 'Total Negative Slack Summary.\{0,120\}' | sed 's/.*Endpoints clk Setup \([-0-9.]*\) \([0-9]*\) clk Hold \([-0-9.]*\) \([0-9]*\).*/TNS setup \1 ns (\2 endpoints), hold \3 ns (\4)/'
  echo "$T" | grep -o 'Path Summary: Slack [-0-9.]* .\{0,240\}' | head -1 | sed 's/Data Arrival Path.*//; s/Path Summary: /worst setup path: /'
} > summary.txt
cat summary.txt
