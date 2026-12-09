#!/usr/bin/env python3
"""itime.py [--sim SIMV] [--refresh] BODY.s ...: instruction timing on the test bench (the measurements behind
docs/cpu_espresso/instruction_timing.rst; bodies in tests/itime/).

Wraps each BODY (SCHEDULER-mode code) into a program with its code at 0x08000000 (DRAM, 512-byte aligned), a
256-byte data block at label `data` (0x08010000, DRAM) and a terminator, runs it on a simulator built with
+define+RISTRETTO_TRACE (default build/obj-ristretto/simv, from scripts/run_tests.sh), and prints every retired
instruction with its retirement cycle, the cycles since the previous retirement, its address and its disassembly.
DRAM refresh is switched off first (bus_if_cfg_reg = 0x180) unless --refresh is given, so the numbers don't depend
on where refreshes fall. An instruction's cost is the difference to the previous one; 'EXC' marks an exception.
"""
import argparse, os, re, subprocess, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.expanduser("~/brew-toolset/bin/brew-none-elf-")

PROG = """	.section .reset,"ax"
	.global _start
_start:
	$pc <- main
	.text
	.p2align 9
main:
%s
%s
	$r1 <- 0x20200
	$r2 <- 0
	mem8[$r1] <- $r2
9:	$pc <- 9b
	.data
	.p2align 4
data:	.fill 256, 1, 0x11
	.section .note.GNU-stack,"",@progbits
"""
NO_REFRESH = "	$r1 <- 0x180\n	csr[0x200] <- $r1"

def run(sim, src, refresh, w):
    open(w + "/p.s", "w").write(PROG % ("" if refresh else NO_REFRESH, open(src).read()))
    subprocess.run([T + "as", w + "/p.s", "-o", w + "/p.o"], check=True)
    subprocess.run([T + "ld", w + "/p.o", "-o", w + "/p.elf", "--section-start=.reset=0", "-Ttext=0x08000000",
                    "-Tdata=0x08010000", "-e", "_start"], check=True)
    dis = {}
    for l in subprocess.run([T + "objdump", "-d", w + "/p.elf"], capture_output=True, text=True).stdout.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{2} )+\s*(.*)", l)
        if m:
            dis[int(m.group(1), 16)] = m.group(2).strip()
    d = w + "/img"
    subprocess.run([sys.executable, R + "/tb/elf2mef.py", w + "/p.elf", d], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sim, "+verilator+rand+reset+2", "+verilator+seed+1", "+timeout_ns=20000000"], cwd=d,
                   capture_output=True, text=True, check=True)
    prev = None
    for line in open(d + "/trace.txt"):
        pc, exc, _wr, _a, _v, cyc = line.split()
        pc, cyc = int(pc, 16), int(cyc)
        if pc >= 0x08000000:
            print("%6d %+4d  %08x  %s%s" % (cyc, cyc - prev, pc, dis.get(pc, "?"), "  EXC" if exc == "1" else ""))
        prev = cyc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-ristretto/simv"))
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("bodies", nargs="+")
    a = ap.parse_args()
    for b in a.bodies:
        print("==", os.path.basename(b))
        with tempfile.TemporaryDirectory() as w:
            run(a.sim, b, a.refresh, w)

if __name__ == "__main__":
    main()
