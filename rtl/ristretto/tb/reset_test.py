#!/usr/bin/env python3
"""reset_test.py --sim SIMV [--seed N] PROG.elf...: reset injection test of the DRAM strobes.

SIMV is the test bench built with -DRISTRETTO_RESET_TEST (tb/gen_system.py): it asserts reset during a cycle in each
bus state (DRAM write and read bursts, first and middle cycle; precharge; non-DRAM wait; refresh), for 1 and for 4
cycles, and logs the strobes after every core clock edge (E0 and E1, where they change). A program passes if it still
finishes with exit code 0 (it restarts after each reset), all 14 injections happened, and the log shows:

- no DRAM CAS (a CAS low while n_nren is high: DRAM and DMA cycles) low while both RAS are high;
- RAS, WE and the data drive not changing at an edge where a DRAM CAS falls or rises.

The CAS pins are flip-flops ANDed in one gate whose two inputs never change at the same edge (bus_if.py, "Pin
timing"), so there are no gate hazards to check; scripts/check_strobes.py checks that structure on the netlist.
"""
import argparse, collections, itertools, os, re, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def analyze(path):
    """Problems found in a pins.txt log: {description: count}."""
    problems = collections.Counter()
    prev = None
    edges = 0
    powered_up = False             # skip the power-on reset: the registers start with random values
    seen_reset = False
    for line in open(path):
        p = line.split()
        if len(p) == 8 and "x" not in line:
            e, rst, casp, ras, nwe, oe, nren, _st = p
            if not powered_up:
                seen_reset |= rst == "1"
                powered_up = seen_reset and rst == "0"
                if not powered_up:
                    continue
            # a DRAM CAS: low while n_nren is high (DMA cycles included)
            cur = (e, [int(casp[0]) == 0 and nren == "1", int(casp[1]) == 0 and nren == "1"], ras, nwe, oe)
            if prev is not None and prev[0] != e:
                edges += 1
                for k, name in ((0, "CAS0"), (1, "CAS1")):
                    if cur[1][k] and cur[2] == "11":
                        problems[f"{name} low with both RAS high"] += 1
                    if prev[1][k] != cur[1][k]:
                        for j, sig in ((2, "RAS"), (3, "WE"), (4, "data drive")):
                            if prev[j] != cur[j]:
                                problems[f"{sig} changes at the edge where {name} {'falls' if cur[1][k] else 'rises'}"] += 1
            prev = cur
            continue
        prev = None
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
