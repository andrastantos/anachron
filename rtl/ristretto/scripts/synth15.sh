#!/bin/sh
# synth15.sh [OUTDIR]: generate Ristretto and synthesize it on the 1.5 um library (../../../pdk_15, see its README):
# cell area, flip-flops and latches, the worst slack at 125 ns for each wire-load model, the DRAM strobe check
# (check_strobes.py) and the DRAM pin timing (io_timing.sh). Default OUTDIR: build/synth15.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build; K=$R/../../../pdk_15
OUT=$(realpath -m ${1:-$B/synth15})
(cd $B && python3 $R/rtl/ristretto.py ristretto.sv > gen.log 2>&1)
sed -e '/^[[:space:]]*initial [^;]*<=[^;]*;[[:space:]]*$/d' $B/ristretto.sv > $B/ristretto-clean.sv
# 125 ns (8 MHz); the register file's latches are two-cycle paths (scripts/ristretto.sdc). LIB=... for another corner.
EXTRA_SDC=$R/scripts/ristretto.sdc $K/scripts/synth15.sh $B/ristretto-clean.sv BrewV1Top $OUT 125 40
grep -E 'dfnt1v0x2|lant1' $OUT/area.txt
grep -h 'wire load\|^wns' $OUT/sta-none.log $OUT/sta-small.log $OUT/sta-medium.log $OUT/sta-large.log
grep -h 'worst slack' $OUT/sta-hold-*.log | sed 's/^/hold (propagated clocks): /'
tail -1 $OUT/latch-enables.txt | sed 's/^/latch enables: /'
# the edge-sensitive DRAM pins' gate structure (glitch-free by construction) and the DRAM pin timing
python3 $R/scripts/check_strobes.py $OUT/netlist.v ${LIB:-$K/lib/vsclib_abn15.lib} | tail -1
$R/scripts/io_timing.sh $OUT ${LIB:-$K/lib/vsclib_abn15.lib} large
