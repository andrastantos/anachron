#!/bin/bash
# dram_margins.sh SYNTH_DIR [CORNER] [CONFIG] [FN]: the DRAM pin timing of a pdk_15 netlist (scripts/synth15.sh's
# OUTDIR, synthesized at CORNER: tt, the default, or ss) with estimated pad and board delays: pdk_15's
# scripts/pad_delays.py simulates the output and input pads into the memory configuration's loads (CONFIG: worst,
# the default, two banks of 16 x 1-bit DRAMs; light, two banks of 4 x 4-bit) with an output driver of FN um (NMOS;
# default 400), and scripts/io_timing.sh times the netlist with them (large wire load). Prints the largest DRAM
# parameters the design allows at the DRAM's pins.
set -e
S=$(cd "$(dirname "$0")" && pwd)
K=$(cd "$S/../../../../pdk_15" && pwd)
DIR=$1; CORNER=${2:-tt}; CONFIG=${3:-worst}; FN=${4:-400}
LIB=$K/lib/vsclib_abn15.lib
[ "$CORNER" = ss ] && LIB=$K/lib/vsclib_abn15_ss.lib
OUT=$(python3 $K/scripts/pad_delays.py --corner $CORNER --config $CONFIG --fn $FN)
echo "$OUT" | grep '^#' | sed "s/^# /pads ($CONFIG, $FN um): /"
P=$(echo "$OUT" | sed -n "s/^$CORNER IO_PARAMS='\(.*\)'$/\1/p")
IO_PARAMS="$P" $S/io_timing.sh "$DIR" "$LIB" large | tail -n +2
