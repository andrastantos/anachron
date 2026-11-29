#!/bin/sh
# build_sim.sh CPU_SV OBJDIR [VERILATOR_ARGS...]: Verilate the Anachron system (build/sys, from gen_system.py) with the CPU in CPU_SV
# (a module BrewV1Top: Espresso's brew.sv or Ristretto's generated SystemVerilog) into OBJDIR/simv.
# Registers start with random values (--x-initial unique; run with +verilator+rand+reset+2): with all-zero initial
# values the Espresso system deadlocks, which iverilog's X values hide.
set -e
CPU=$1; OBJ=$2; shift 2; EXTRA="$*"     # e.g. +define+RISTRETTO_TRACE
export PATH=/opt/asic_tools/oss-cad-suite/bin:$PATH
R=$(cd "$(dirname "$0")/.." && pwd); S=$R/build/sys
[ -f $S/sim_top.sv ] || python3 $R/tb/gen_system.py $S > $R/build/gen_system.log
verilator --binary --timing -j 16 -O3 -Wno-fatal -Wno-lint -Wno-style --x-initial unique --x-assign unique \
  --top-module top -Mdir "$OBJ" -o simv $EXTRA $S/sim_top.sv $S/fpga_top.sv $S/fpga_system.sv $S/apb_uart.sv $S/apb_gpio.sv "$CPU" \
  > "$OBJ.log" 2>&1 || { grep -m5 Error "$OBJ.log"; exit 1; }
