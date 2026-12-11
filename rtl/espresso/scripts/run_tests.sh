#!/bin/bash
# run_tests.sh [SEEDS]: generate Espresso, build the test bench (with the lockstep trace) and run every test:
# tests/hello.s, tests/system.s and tests/forms.s in lockstep with the ISS, SEEDS random programs (default 48) in
# lockstep, every first instruction word in SCHEDULER and TASK mode in lockstep (tests/gen_allinsn.py), and the
# compiled kernels of brew/benchmarks/opt at -O2 (exit status and output against the ISS), and the reset injection
# test of the DRAM strobes (tb/reset_test.py on two kernels), and the DMA controller and refresh test (tb/dma_test.py,
# tests/dma.s, four seeds), the split-bus test (tb/split_test.py, tests/split.s: four seeds with the external master
# inferring the grant, two with it watching n_dack_0), and the self-checking programs the ISS can't run
# (tb/selftest.py: tests/timer.s), for both the 1.5 um configuration and the FPGA one
# (results/*-fpga.txt), and the FPGA one with its FPGA memories and multiplier (fpgaram: DSP multiplier, block-RAM
# register file, LUT-RAM fetch queue; results/*-fpgaram.txt) and with a LUT-RAM register file instead (fpgalut).
# VARIANTS="asic fpga fpgaram fpgalut" (the default) picks a subset. Results in build/results/.
# The ISS is ~/brew-toolset's, or $ESPRESSO_ISS (tb/run.py): it must have the Espresso system model of
# brew-binutils-gdb bcd83660181 or later.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build
N=${1:-48}
mkdir -p $B/results $B/rnd $B/allinsn
python3 $R/tb/run.py --check-iss || exit 1    # an old ISS gives wrong comparisons and never ends some programs
rm -f $B/sys/sim_top.sv                 # regenerate the test system (tb/gen_system.py), in case it changed
for s in $(seq 1 $N); do python3 $R/tests/gen_random.py $s > $B/rnd/r$s.s; done
for m in sched task; do for g in $(seq 0 15); do python3 $R/tests/gen_allinsn.py $m $g > $B/allinsn/$m-$g.s; done; done
$R/tests/build_opt.sh $B/opt -O2
# Variants: the 1.5 um configuration (latch register file and queue, clock gating: the defaults) and the FPGA one
# (all three off: plain flip-flops, no library cells), and fpgaram (the FPGA one with dsp_mul, rf_ram 2, queue_ram 1),
# each with its own generated RTL and simulator.
for V in ${VARIANTS:-asic fpga fpgaram fpgalut}; do
  DEF=""
  case $V in
    asic) SV=espresso.sv; OBJ=obj-espresso; ARGS=""; SUF="";;
    fpga) SV=espresso-fpga.sv; OBJ=obj-espresso-fpga; ARGS="8 4 0 0 0 0 4 1 1 0 4 0"; SUF="-fpga";;
    fpgaram) SV=espresso-fpgaram.sv; OBJ=obj-espresso-fpgaram; ARGS="8 4 0 0 0 0 4 1 1 0 4 0 1 1 2 1"; SUF="-fpgaram";;
    fpgalut) SV=espresso-fpgalut.sv; OBJ=obj-espresso-fpgalut; ARGS="8 4 0 0 0 0 4 1 1 0 4 0 1 1 1 1"; SUF="-fpgalut";;
  esac
  (cd $B && python3 $R/rtl/espresso.py $SV $ARGS > gen$SUF.log 2>&1)
  $R/tb/build_sim.sh $B/$SV $B/$OBJ +define+ESPRESSO_TRACE $DEF
  SIM="--sim $B/$OBJ/simv"
  python3 $R/tb/run.py $SIM --lockstep $R/tests/hello.s $R/tests/system.s $R/tests/forms.s > $B/results/directed$SUF.txt
  (for s in 1 2; do python3 $R/tb/selftest.py $SIM --seed $s $R/tests/timer.s; done) > $B/results/selftest$SUF.txt || true
  (for s in $(seq 1 $N); do echo $B/rnd/r$s.s; done) | xargs -P 12 -n 4 python3 $R/tb/run.py $SIM --lockstep --timeout-ns 20000000 \
    | grep -E '^(PASS|FAIL)|lockstep' | sort > $B/results/random$SUF.txt || true
  ls $B/allinsn/*.s | xargs -P 12 -n 3 python3 $R/tb/run.py $SIM --lockstep --timeout-ns 4000000000 --iss-timeout 60 \
    | grep -E '^(PASS|FAIL)|lockstep' | sort > $B/results/allinsn$SUF.txt || true
  ls $B/opt/*.elf | xargs -P 6 -n 5 python3 $R/tb/run.py $SIM --timeout-ns 4000000000 | grep -E '^(PASS|FAIL)' | sort \
    > $B/results/opt$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-reset +define+ESPRESSO_RESET_TEST $DEF
  python3 $R/tb/reset_test.py --sim $B/$OBJ-reset/simv $B/opt/memops-O2.elf $B/opt/matmul-O2.elf > $B/results/reset$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-dma +define+ESPRESSO_DMA_TEST $DEF
  (for s in 1 2 3 4; do python3 $R/tb/dma_test.py --sim $B/$OBJ-dma/simv --seed $s; done) > $B/results/dma$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-split +define+ESPRESSO_SPLIT_TEST $DEF
  (for s in 1 2 3 4; do python3 $R/tb/split_test.py --sim $B/$OBJ-split/simv --seed $s; done
   for s in 5 6; do python3 $R/tb/split_test.py --sim $B/$OBJ-split/simv --seed $s --watch-dack; done) > $B/results/split$SUF.txt || true
  for f in directed selftest random allinsn opt reset dma split; do echo "$V $f: $(grep -c '^PASS' $B/results/$f$SUF.txt) pass, $(grep -c '^FAIL' $B/results/$f$SUF.txt) fail"; done
done
# the variants must run every program in the same number of cycles
for f in directed random allinsn opt; do
  for S in -fpga -fpgaram -fpgalut; do
    [ -f $B/results/$f$S.txt ] && [ -f $B/results/$f.txt ] || continue
    cmp -s <(awk '{print $2, $4}' $B/results/$f.txt) <(awk '{print $2, $4}' $B/results/$f$S.txt) \
      && echo "$f: same cycle counts in asic and ${S#-}" || echo "$f: CYCLE COUNTS DIFFER between asic and ${S#-}"
  done
done
