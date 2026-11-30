#!/usr/bin/env python3
"""reset_test.py --sim SIMV [--seed N] PROG.elf...: reset injection test of the DRAM strobes.

SIMV is the test bench built with -DRISTRETTO_RESET_TEST (tb/gen_system.py): it asserts reset during a cycle in each
bus state (DRAM write and read bursts, first and middle cycle; precharge; non-DRAM wait; refresh), for 1 and for 4
cycles, and logs the CAS gates' flip-flop inputs and the other strobes after every clock edge. A program passes if
it still finishes with exit code 0 (it restarts after each reset), all 14 injections happened, and the log shows:

- no hazard in the CAS gates (cells.DramCas: n_cas_0 = (clk | clk_d | win_a_0 | win_b_0) & nr_n_cas_0, n_cas_1 =
  (~clk | ~clk_d | win_b_1 | win_c_1) & nr_n_cas_1): at every edge the changing inputs (the clock, its delayed copy
  in the same direction, the flip-flops that changed) are applied in every order, and none makes the pin change
  more than once. This is the RTL property the gates' glitch-freedom rests on (doc/design.md, "Glitch-free strobes
  and reset"); without the delay cells (FPGA builds) the delayed copy is the clock itself, the same check.
- no DRAM CAS (the window part, without the non-DRAM strobe) low while both RAS are high;
- RAS, WE and the data drive not changing at an edge where a DRAM CAS falls or rises.
"""
import argparse, collections, itertools, os, re, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cas(c, cd, a, b, s):
    return (c | cd | a | b) & s


def analyze(path):
    """Problems found in a pins.txt log: {description: count}."""
    problems = collections.Counter()
    prev = None
    edges = 0
    powered_up = False             # skip the power-on reset: the registers start with random values
    seen_reset = False
    for line in open(path):
        p = line.split()
        if len(p) != 9 or "x" in line:
            prev = None
            continue
        e, rst, c0, c1, ras, nwe, oe, _nren, _st = p
        if not powered_up:
            seen_reset |= rst == "1"
            powered_up = seen_reset and rst == "0"
            if not powered_up:
                continue
        cur = (e, [int(x) for x in c0], [int(x) for x in c1], ras, nwe, oe)
        if prev is None or prev[0] == e:
            prev = cur
            continue
        edges += 1
        clk_pre = 1 if prev[0] == "r" else 0          # clock level between the two edges
        for name, pv, qv, inv in (("CAS0", prev[1], cur[1], False), ("CAS1", prev[2], cur[2], True)):
            t0, t1 = (1 - clk_pre, clk_pre) if inv else (clk_pre, 1 - clk_pre)
            pre = (t0, t0, *pv)
            post = (t1, t1, *qv)
            ch = [i for i in range(5) if pre[i] != post[i]]
            for order in itertools.permutations(ch):
                v = list(pre)
                outs = [cas(*v)]
                for i in order:
                    v[i] = post[i]
                    outs.append(cas(*v))
                if sum(outs[j] != outs[j + 1] for j in range(len(outs) - 1)) > 1:
                    problems[f"{name} can glitch: inputs {''.join(map(str, pre))} -> {''.join(map(str, post))}"] += 1
                    break
            dram_low_pre = (t0 | pv[0] | pv[1]) == 0
            dram_low_post = (t1 | qv[0] | qv[1]) == 0
            if dram_low_post and cur[3] == "11":
                problems[f"{name} low with both RAS high"] += 1
            if dram_low_pre != dram_low_post:
                for k, sig in ((3, "RAS"), (4, "WE"), (5, "data drive")):
                    if prev[k] != cur[k]:
                        problems[f"{sig} changes at the edge where {name} {'falls' if dram_low_post else 'rises'}"] += 1
        prev = cur
    return edges, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-ristretto-reset/simv"))
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--timeout-ns", type=int, default=400 * 1000 * 1000)
    ap.add_argument("progs", nargs="+")
    a = ap.parse_args()
    a.sim = os.path.abspath(a.sim)
    fails = 0
    for prog in a.progs:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, os.path.join(R, "tb/elf2mef.py"), prog, d], check=True,
                           stdout=subprocess.DEVNULL)
            p = subprocess.run([a.sim, "+verilator+rand+reset+2", "+verilator+seed+%d" % a.seed,
                                "+timeout_ns=%d" % a.timeout_ns], cwd=d, capture_output=True, text=True,
                               errors="replace", timeout=3600)
            code = re.search(r"TERMINATING WITH EXIT CODE\s+(\d+)", p.stdout)
            inj = open(os.path.join(d, "inject.txt")).read() if os.path.exists(os.path.join(d, "inject.txt")) else ""
            n_inj = len(re.findall(r"cond \d+ len", inj))
            edges, problems = analyze(os.path.join(d, "pins.txt"))
        msgs = []
        if not code or code.group(1) != "0":
            msgs.append("exit code %s" % (code.group(1) if code else "none (timeout)"))
        if n_inj != 14 or "done" not in inj:
            msgs.append("%d of 14 injections" % n_inj)
        msgs += ["%s (x%d)" % (k, v) for k, v in sorted(problems.items())]
        print("%s %-28s %d edges, %d resets injected" % ("FAIL" if msgs else "PASS", os.path.basename(prog), edges,
                                                        n_inj))
        for m in msgs:
            print("  " + m)
        fails += bool(msgs)
    sys.exit(1 if fails else 0)


main()
