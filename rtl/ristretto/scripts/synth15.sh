#!/bin/sh
# synth15.sh [OUTDIR]: generate Ristretto and synthesize it on the 1.5 um library (../../../pdk_15, see its README):
# cell area, flip-flops and latches, the worst slack for each wire-load model (8 MHz core: a 62.5 ns pin clock, from
# which scripts/ristretto.sdc derives the core's clk_a and clk_b), hold with propagated clocks, the latch enable check,
# clock trees, the DRAM strobe check (check_strobes.py) and the DRAM pin timing (io_timing.sh). Default OUTDIR: build/synth15.
# ARGS: ristretto.py's arguments after the output file (default: none, the defaults). LIB=... for another corner.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build; K=$R/../../../pdk_15
OUT=$(realpath -m ${1:-$B/synth15})
mkdir -p $OUT
(cd $OUT && python3 $R/rtl/ristretto.py ristretto.sv $ARGS > gen.log 2>&1)
sed -e '/^[[:space:]]*initial [^;]*<=[^;]*;[[:space:]]*$/d' $OUT/ristretto.sv > $OUT/ristretto-clean.sv
# clock trees (pdk_15/scripts/clock_tree.py) on every net driving more than 16 clock pins, and on clk_b (gate_b's
# output), which mostly drives the latch enable gates
CTS=1 CTS_NETS=gate_b.u_and/z EXTRA_SDC=$R/scripts/ristretto.sdc $K/scripts/synth15.sh $OUT/ristretto-clean.sv BrewV1Top $OUT 62.5 40
grep -E 'dfnt1v0x2|lant1' $OUT/area.txt
grep -h 'wire load\|^wns' $OUT/sta-none.log $OUT/sta-small.log $OUT/sta-medium.log $OUT/sta-large.log
grep -h 'worst slack' $OUT/sta-hold-*.log | sed 's/^/hold (propagated clocks): /'
# the latches' clocks: clk_b (the data and configuration latches), clk_a (the latches in the core's clock gates) and
# clk (those in gate_a and gate_b), the nets the two gates drive and the pin (pdk_15's synth15.sh checks against clk)
gate_net() { grep -A4 "$1.u_and " $OUT/netlist.v | sed -n 's/^ *\.z(\(.*[^ ]\) *).*/\1/p'; }
python3 $K/scripts/check_latch_enables.py $OUT/netlist.v ${LIB:-$K/lib/vsclib_abn15.lib} "clk,$(gate_net gate_a),$(gate_net gate_b)" \
  > $OUT/latch-enables.txt || true
tail -1 $OUT/latch-enables.txt | sed 's/^/latch enables: /'
# the edge-sensitive DRAM pins' gate structure (glitch-free by construction) and the DRAM pin timing
python3 $R/scripts/check_strobes.py $OUT/netlist.v ${LIB:-$K/lib/vsclib_abn15.lib} | tail -1
$R/scripts/io_timing.sh $OUT ${LIB:-$K/lib/vsclib_abn15.lib} large
