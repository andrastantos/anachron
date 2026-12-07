#!/bin/bash
# run_tests.sh [SEEDS]: generate Ristretto, build the test bench (with the lockstep trace) and run every test:
# tests/hello.s and tests/system.s in lockstep with the ISS, SEEDS random programs (default 48) in lockstep, and the
# compiled kernels of brew/benchmarks/opt at -O2 (exit status and output against the ISS), and the reset injection
# test of the DRAM strobes (tb/reset_test.py on two kernels), and the DMA controller and refresh test (tb/dma_test.py,
# tests/dma.s, four seeds), the split-bus test (tb/split_test.py, tests/split.s: four seeds with the external master
# inferring the grant, two with it watching n_dack_0), and the self-checking programs the ISS can't run
# (tb/selftest.py: tests/timer.s), for both the 1.5 um configuration and the FPGA one
# (results/*-fpga.txt). VARIANTS="asic fpga" (the default) picks a subset. Results in build/results/.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build
N=${1:-48}
mkdir -p $B/results $B/rnd
rm -f $B/sys/sim_top.sv                 # regenerate the test system (tb/gen_system.py), in case it changed
for s in $(seq 1 $N); do python3 $R/tests/gen_random.py $s > $B/rnd/r$s.s; done
$R/tests/build_opt.sh $B/opt -O2
# Two variants: the 1.5 um configuration (latch register file and queue, clock gating: the defaults) and the FPGA one
# (all three off: plain flip-flops, no library cells), each with its own generated RTL and simulator.
for V in ${VARIANTS:-asic fpga}; do
  DEF=""
  if [ $V = asic ]; then SV=ristretto.sv; OBJ=obj-ristretto; ARGS=""; SUF=""
  else SV=ristretto-fpga.sv; OBJ=obj-ristretto-fpga; ARGS="8 4 0 0 0 0 4 1 1 0 4 0"; SUF="-fpga"; fi
  (cd $B && python3 $R/rtl/ristretto.py $SV $ARGS > gen$SUF.log 2>&1)
  $R/tb/build_sim.sh $B/$SV $B/$OBJ +define+RISTRETTO_TRACE $DEF
  SIM="--sim $B/$OBJ/simv"
  python3 $R/tb/run.py $SIM --lockstep $R/tests/hello.s $R/tests/system.s > $B/results/directed$SUF.txt
  (for s in 1 2; do python3 $R/tb/selftest.py $SIM --seed $s $R/tests/timer.s; done) > $B/results/selftest$SUF.txt || true
  (for s in $(seq 1 $N); do echo $B/rnd/r$s.s; done) | xargs -P 12 -n 4 python3 $R/tb/run.py $SIM --lockstep --timeout-ns 20000000 \
    | grep -E '^(PASS|FAIL)|lockstep' | sort > $B/results/random$SUF.txt || true
  ls $B/opt/*.elf | xargs -P 6 -n 5 python3 $R/tb/run.py $SIM --timeout-ns 4000000000 | grep -E '^(PASS|FAIL)' | sort \
    > $B/results/opt$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-reset +define+RISTRETTO_RESET_TEST $DEF
  python3 $R/tb/reset_test.py --sim $B/$OBJ-reset/simv $B/opt/memops-O2.elf $B/opt/matmul-O2.elf > $B/results/reset$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-dma +define+RISTRETTO_DMA_TEST $DEF
  (for s in 1 2 3 4; do python3 $R/tb/dma_test.py --sim $B/$OBJ-dma/simv --seed $s; done) > $B/results/dma$SUF.txt || true
  $R/tb/build_sim.sh $B/$SV $B/$OBJ-split +define+RISTRETTO_SPLIT_TEST $DEF
  (for s in 1 2 3 4; do python3 $R/tb/split_test.py --sim $B/$OBJ-split/simv --seed $s; done
   for s in 5 6; do python3 $R/tb/split_test.py --sim $B/$OBJ-split/simv --seed $s --watch-dack; done) > $B/results/split$SUF.txt || true
  for f in directed selftest random opt reset dma split; do echo "$V $f: $(grep -c '^PASS' $B/results/$f$SUF.txt) pass, $(grep -c '^FAIL' $B/results/$f$SUF.txt) fail"; done
done
# the variants must run every program in the same number of cycles
for f in directed random opt; do
  for S in -fpga; do
    [ -f $B/results/$f$S.txt ] && [ -f $B/results/$f.txt ] || continue
    cmp -s <(awk '{print $2, $4}' $B/results/$f.txt) <(awk '{print $2, $4}' $B/results/$f$S.txt) \
      && echo "$f: same cycle counts in asic and ${S#-}" || echo "$f: CYCLE COUNTS DIFFER between asic and ${S#-}"
  done
done
