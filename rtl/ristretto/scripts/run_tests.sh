#!/bin/sh
# run_tests.sh [SEEDS]: generate Ristretto, build the test bench (with the lockstep trace) and run every test:
# tests/hello.s and tests/system.s in lockstep with the ISS, SEEDS random programs (default 48) in lockstep, and the
# compiled kernels of brew/benchmarks/opt at -O2 (exit status and output against the ISS). Results in build/results/.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); B=$R/build
N=${1:-48}
mkdir -p $B/results $B/rnd
(cd $B && python3 $R/rtl/ristretto.py ristretto.sv > gen.log 2>&1)
$R/tb/build_sim.sh $B/ristretto.sv $B/obj-ristretto +define+RISTRETTO_TRACE
python3 $R/tb/run.py --lockstep $R/tests/hello.s $R/tests/system.s | tee $B/results/directed.txt
for s in $(seq 1 $N); do python3 $R/tests/gen_random.py $s > $B/rnd/r$s.s; done
(for s in $(seq 1 $N); do echo $B/rnd/r$s.s; done) | xargs -P 12 -n 4 python3 $R/tb/run.py --lockstep --timeout-ns 20000000 \
  | grep -E '^(PASS|FAIL)|lockstep' | sort > $B/results/random.txt || true
$R/tests/build_opt.sh $B/opt -O2
ls $B/opt/*.elf | xargs -P 6 -n 5 python3 $R/tb/run.py --timeout-ns 4000000000 | grep -E '^(PASS|FAIL)' | sort \
  > $B/results/opt.txt || true
for f in directed random opt; do echo "$f: $(grep -c '^PASS' $B/results/$f.txt) pass, $(grep -c '^FAIL' $B/results/$f.txt) fail"; done
