#!/usr/bin/env python3
"""iss_timing.py [-v] [--sim SIMV] [--run RUN] [--refresh] PROG.s|BODY.s|PROG.elf ...: checks the ISS's cycle model
against Espresso. Runs each program on the test bench (built with +define+ESPRESSO_TRACE, default
build/obj-espresso/simv) and on the ISS with --model espresso --environment operating --scheduler-exceptions=reset
--timing=espresso --trace-insn,
and compares every instruction's retirement cycle (the bench trace's 6th column, the ISS trace's [cycle]) after
removing the first instruction's offset (9 cycles: the bench counts from the start of simulation, the ISS from reset).
Prints one line per program: OK or DIFF, instructions retired on each side (the bench also retires the terminating
loop), the cycles from the first to the last instruction both ran, how many instructions differ and the first one
(-v: the instructions around it). A .s file under tests/itime is wrapped as tb/itime.py does (--refresh as there),
another .s file assembled and linked as tb/run.py does. RUN is the ISS (default: brew-none-elf-run in ~/brew-toolset;
point it at a binutils build tree's sim/brew/run to check a model under development)."""
import argparse, os, re, subprocess, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, "tb"))
import run as benchrun, itime
SIM = os.path.join(R, "build/obj-espresso/simv")
RUN = os.path.expanduser("~/brew-toolset/bin/brew-none-elf-run")

def build(src, w, refresh):
    if src.endswith(".elf"):
        return os.path.abspath(src)
    if "/itime/" in os.path.abspath(src):
        open(w + "/p.s", "w").write(itime.PROG % ("" if refresh else itime.NO_REFRESH, open(src).read()))
        subprocess.run([itime.T + "as", w + "/p.s", "-o", w + "/p.o"], check=True)
        subprocess.run([itime.T + "ld", w + "/p.o", "-o", w + "/p.elf", "--section-start=.reset=0",
                        "-Ttext=0x08000000", "-Tdata=0x08010000", "-e", "_start"], check=True)
        return w + "/p.elf"
    return benchrun.build(src, w)

def bench(sim, elf, w):
    _, code, cyc, raw, tpath = benchrun.run_sim(sim, elf, w, 1, 2000 * 1000 * 1000)
    out = []
    for line in open(tpath):
        f = line.split()
        out.append((int(f[0], 16), int(f[5])))
    return out

def iss(run, elf):
    p = subprocess.run([run, "--model", "espresso", "--environment", "operating", "--scheduler-exceptions=reset", "--timing=espresso", "--trace-insn",
                        elf], capture_output=True, text=True, errors="replace", timeout=3600)
    out = []
    for line in (p.stdout + p.stderr).splitlines():
        m = re.search(r"insn:\s+\[(\d+)\] \$[st]pc: 0x([0-9a-f]+)", line)
        if m:
            out.append((int(m.group(2), 16), int(m.group(1))))
            continue
        m = re.search(r"insn:\s+\[(\d+)\] interrupt \(exc_hwi\) at \$tpc: 0x([0-9a-f]+)", line)
        if m:
            out.append((int(m.group(2), 16), int(m.group(1))))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--sim", default=SIM)
    ap.add_argument("--run", default=RUN)
    ap.add_argument("progs", nargs="+")
    a = ap.parse_args()
    bad = 0
    for prog in a.progs:
        with tempfile.TemporaryDirectory() as w:
            elf = build(prog, w, a.refresh)
            b = bench(a.sim, elf, w)
            s = iss(a.run, elf)
        n = min(len(b), len(s))
        ob, os_ = b[0][1], s[0][1]
        first = None
        diffs = 0
        for i in range(n):
            if b[i][0] != s[i][0]:
                first = first or (i, "pc bench %08x iss %08x" % (b[i][0], s[i][0]))
                break
            db, ds = b[i][1] - ob, s[i][1] - os_
            if db != ds:
                diffs += 1
                if first is None:
                    first = (i, "pc %08x bench +%d iss +%d (prev bench +%d iss +%d)" % (
                        b[i][0], db, ds, b[i-1][1] - ob if i else 0, s[i-1][1] - os_ if i else 0))
        tot_b, tot_s = b[n-1][1] - ob, s[n-1][1] - os_
        ok = first is None and len(b) >= len(s)
        bad += not ok
        print("%-4s %-28s insns %d/%d cycles bench %d iss %d differ %d%s" % (
            "OK" if ok else "DIFF", os.path.basename(prog), len(b), len(s), tot_b, tot_s, diffs,
            "" if first is None else "  first #%d: %s" % first), flush=True)
        if a.v and first is not None:
            i = first[0]
            for k in range(max(0, i - 8), min(n, i + 8)):
                print("   %5d %08x bench %8d iss %8d   abs %d %d" % (k, b[k][0], b[k][1] - ob, s[k][1] - os_, b[k][1], s[k][1]))
    sys.exit(1 if bad else 0)

main()
