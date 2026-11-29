#!/bin/sh
# synth15.sh [OUTDIR]: generate Ristretto and synthesize it on the 1.5 um library (../../../pdk_15, see its README):
# cell area, flip-flops and minimum period for each wire-load model. Default OUTDIR: build/synth15.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build; K=$R/../../../pdk_15
OUT=$(realpath -m ${1:-$B/synth15})
(cd $B && python3 $R/rtl/ristretto.py ristretto.sv > gen.log 2>&1)
sed -e '/^[[:space:]]*initial [^;]*<=[^;]*;[[:space:]]*$/d' $B/ristretto.sv > $B/ristretto-clean.sv
$K/scripts/synth15.sh $B/ristretto-clean.sv BrewV1Top $OUT 100 30
grep -E 'dfnt1v0x2' $OUT/area.txt | tail -1
