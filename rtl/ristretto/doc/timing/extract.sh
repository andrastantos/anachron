#!/bin/sh
# extract.sh [CPU_SV]: regenerate the bus timing diagrams (docs/cpu_espresso/external_bus_timing.rst, dma.rst) from a simulation.
# Builds the test system with RISTRETTO_DMA_TEST and RISTRETTO_PINLOG (pin log, tb/gen_system.py) around CPU_SV
# (default build/ristretto.sv), runs cycles.s (DRAM and non-DRAM cycles) and tests/dma.s (DMA cycles, bus-master
# grant), and writes the WaveDrom sources (gen.py) into build/timing/json. The book's pages hold the diagrams
# inline: paste a regenerated NAME.json, indented by three spaces, into the wavedrom directive after the page's
# ".. diagram: NAME" comment.
set -e
T=$(cd "$(dirname "$0")" && pwd); R=$(cd "$T/../.." && pwd)
CPU=${1:-$R/build/ristretto.sv}
TOOLS=${TOOLS:-$HOME/brew-toolset/bin}
W=$R/build/timing; OBJ=$R/build/obj-ristretto-pinlog
mkdir -p $W/cycles $W/dma
python3 $R/tb/gen_system.py $R/build/sys > $R/build/gen_system.log
$R/tb/build_sim.sh "$CPU" $OBJ +define+RISTRETTO_DMA_TEST +define+RISTRETTO_PINLOG
run() {     # run SRC DIR
  $TOOLS/brew-none-elf-as "$1" -o $2/p.o
  $TOOLS/brew-none-elf-ld $2/p.o -o $2/p.elf --section-start=.reset=0 -Ttext=0x08000000 -e _start
  python3 $R/tb/elf2mef.py $2/p.elf $2 > /dev/null
  (cd $2 && $OBJ/simv +verilator+rand+reset+2 +verilator+seed+1 +timeout_ns=${3:-2000000} > sim.log)
  grep -q "EXIT CODE   0" $2/sim.log || { echo "$1 failed (see $2/sim.log)"; exit 1; }
}
run $T/cycles.s $W/cycles
run $R/tests/dma.s $W/dma 100000000
mkdir -p $W/json
python3 $T/gen.py $W/cycles/pins.txt $W/dma/pins.txt $W/json
