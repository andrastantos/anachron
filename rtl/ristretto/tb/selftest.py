#!/usr/bin/env python3
"""selftest.py [--sim SIMV] [--seed N] PROG.s ...: run self-checking programs on the test bench without the ISS
comparison (for features the ISS doesn't model: the timer, tests/timer.s). A program passes if it ends with exit
code 0 (its failed check's number otherwise). Linked as run.py links: .reset at 0, .text at 0x08000000, .task at
0x08004000."""
import argparse, os, re, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.expanduser("~/brew-toolset/bin")


def tool(name):
    return os.path.join(TOOLS, "brew-none-elf-" + name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-ristretto/simv"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout-ns", type=int, default=100 * 1000 * 1000)
    ap.add_argument("progs", nargs="+")
    a = ap.parse_args()
    a.sim = os.path.abspath(a.sim)
    fails = 0
    for src in a.progs:
        src = os.path.abspath(src)
        with tempfile.TemporaryDirectory(dir=os.path.join(R, "build")) as d:
            base = os.path.join(d, "prog")
            subprocess.run([tool("as"), src, "-o", base + ".o"], check=True)
            subprocess.run([tool("ld"), base + ".o", "-o", base + ".elf", "--section-start=.reset=0",
                            "-Ttext=0x08000000", "--section-start=.task=0x08004000", "-e", "_start"], check=True)
            subprocess.run([sys.executable, os.path.join(R, "tb/elf2mef.py"), base + ".elf", d], check=True,
                           stdout=subprocess.DEVNULL)
            p = subprocess.run([a.sim, "+verilator+rand+reset+2", "+verilator+seed+%d" % a.seed,
                                "+timeout_ns=%d" % a.timeout_ns], cwd=d, capture_output=True, text=True,
                               errors="replace", timeout=1800)
        code = re.search(r"TERMINATING WITH EXIT CODE\s+(\d+)", p.stdout)
        cyc = re.search(r"CYCLES (\d+)", p.stdout)
        ok = code is not None and code.group(1) == "0"
        fails += not ok
        print("%s %-20s cycles %-9s exit %s" % ("PASS" if ok else "FAIL", os.path.basename(src),
                                                cyc.group(1) if cyc else "-", code.group(1) if code else "none (timeout)"))
    sys.exit(1 if fails else 0)


main()
