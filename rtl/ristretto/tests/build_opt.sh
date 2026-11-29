#!/bin/sh
# build_opt.sh OUTDIR [OPT]: build brew/benchmarks/opt's kernels (self-checking: exit 0 when their checksum matches)
# for the Anachron test system: operating environment, crt0 (.reset) at 0 in ROM, everything else in DRAM at
# 0x08000000, stack (tests/system.ld) at the top of the 128 KB the system's DRAM model has in bank A (see tb/elf2mef.py).
set -e
T=$HOME/brew-toolset/bin/brew-none-elf
SRC=$(cd "$(dirname "$0")/../../../.." && pwd)/brew/benchmarks/opt
OUT=$1; OPT=${2:--O2}
mkdir -p "$OUT"
for c in $SRC/*.c; do
  t=$(basename $c .c)
  $T-gcc $OPT -Wall -menvironment=operating "$c" -lc -lm -o "$OUT/$t$OPT.elf" \
    -T $(dirname "$0")/system.ld -Wl,--section-start=.reset=0 -Wl,-Ttext-segment=0x08000000
done
