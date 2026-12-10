#!/usr/bin/env python3
"""run.py [--sim OBJDIR/simv] [--seed N] [--timeout-ns N] [-v] PROG.s|PROG.elf ...

Runs each program on the Anachron system test bench (a Verilated CPU in the FPGA system, see build_sim.sh) and on
the ISS (brew-none-elf-run --model espresso --environment operating: its Anachron system model), and compares what both print through GPIO3 and
the exit code written to GPIO4 / simctl. A .s file is assembled and linked first (.reset at 0, in ROM; .text at 0x08000000, in DRAM; .task, for TASK-mode code, at 0x08004000). Prints one
line per program: PASS/FAIL, the system's cycle count and the ISS's instruction count. Exit status 1 if any failed.

The default simulator is build/obj-espresso/simv; --sim picks another build (e.g. build/obj-espresso-fpga/simv).

--lockstep (Espresso built with +define+ESPRESSO_TRACE): also compares every retired instruction with the ISS's
--trace-insn: the PC and the register written (index and value), and reports the first difference.
The ISS is ~/brew-toolset's brew-none-elf-run, or $ESPRESSO_ISS.
"""
import argparse, os, re, subprocess, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.expanduser("~/brew-toolset/bin")
ISS = os.environ.get("ESPRESSO_ISS") or os.path.join(TOOLS, "brew-none-elf-run")   # e.g. a build tree's sim/brew/run
# the Anachron system with the current core; a SCHEDULER-mode exception restarts at 0 as on the hardware (the ISS
# stops there by default)
ISS_ARGS = ["--model", "espresso", "--environment", "operating", "--scheduler-exceptions=reset"]

def tool(name):
    return os.path.join(TOOLS, "brew-none-elf-" + name)

def build(src, work):
    if src.endswith(".elf"):
        return os.path.abspath(src)
    base = os.path.join(work, os.path.basename(src)[:-2])
    subprocess.run([tool("as"), src, "-o", base + ".o"], check=True)
    subprocess.run([tool("ld"), base + ".o", "-o", base + ".elf", "--section-start=.reset=0", "-Ttext=0x08000000", "--section-start=.task=0x08004000",
                    "-e", "_start"],
                   check=True)
    return base + ".elf"

ISS_TIMEOUT = 600      # seconds; --iss-timeout

def run_iss(elf):
    """(output, exit code, instructions); exit code None if the ISS ran out of time."""
    try:
        p = subprocess.run([ISS] + ISS_ARGS + ["-v", "--profile-insn",
                            elf], capture_output=True, text=True, timeout=ISS_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "", None, None
    m = re.search(r"Total instructions:\s+([\d,]+)", p.stdout + p.stderr)
    insns = int(m.group(1).replace(",", "")) if m else None
    out = re.sub(r"(?s)\n?Brew instruction profile.*", "", p.stdout)
    out = "\n".join(l for l in out.splitlines() if not l.startswith(("Setting model", "Done with model", os.path.basename(ISS) + " ")))
    return out, p.returncode, insns

REGS = {"$r%d" % i: i for i in range(12)}
REGS.update({"$fp": 12, "$sp": 13, "$lr": 14})

def iss_trace(elf, limit):
    """[(pc, (reg, value) or None)] from the ISS's --trace-insn (console output may be interleaved)."""
    p = subprocess.run([ISS] + ISS_ARGS + ["--trace-insn", elf],
                       capture_output=True, text=True, errors="replace", timeout=ISS_TIMEOUT)
    out = []
    for line in (p.stdout + p.stderr).splitlines():
        m = re.search(r"insn:\s+\$[st]pc: 0x([0-9a-f]+) (.*)", line)
        if not m:
            continue
        # an excepting instruction's line ends in "exception: ..."; the ISS shows a faulting load writing its
        # register's old value back, which is invisible: compare it as no write
        exc = "exception:" in m.group(2)
        w = None if exc else re.search(r"(\$(?:r\d+|fp|sp|lr)) <- 0x([0-9a-f]+) \(int32\)", m.group(2))
        out.append((int(m.group(1), 16), (REGS[w.group(1)], int(w.group(2), 16)) if w else None, m.group(2), exc))
        if len(out) >= limit:
            break
    return out

def sim_trace(path):
    out = []
    for line in open(path):
        pc, exc, wr, addr, data = line.split()[:5]
        out.append((int(pc, 16), int(exc), (int(addr), int(data, 16)) if wr == "1" else None))
    return out

def lockstep(elf, trace_path):
    sim = sim_trace(trace_path)
    iss = iss_trace(elf, len(sim) + 1)
    for i, (s, r) in enumerate(zip(sim, iss)):
        if s[0] != r[0] or s[2] != r[1] or bool(s[1]) != r[3]:
            return "instruction %d: sim pc %08x write %s exc %d; iss pc %08x write %s exc %d (%s)" % (
                i, s[0], s[2], s[1], r[0], r[1], r[3], r[2].strip()[:70])
    if len(sim) < len(iss) - 1:
        return "sim retired %d instructions, iss more" % len(sim)
    return None

def run_sim(sim, elf, work, seed, timeout_ns):
    d = os.path.join(work, "img")
    subprocess.run([sys.executable, os.path.join(R, "tb/elf2mef.py"), elf, d], check=True)
    p = subprocess.run([sim, "+verilator+rand+reset+2", "+verilator+seed+%d" % seed, "+timeout_ns=%d" % timeout_ns],
                       cwd=d, capture_output=True, text=True, errors="replace", timeout=3600)
    text = p.stdout
    code = re.search(r"TERMINATING WITH EXIT CODE\s+(\d+)", text)
    cyc = re.search(r"CYCLES (\d+)", text)
    out = text
    for pat in (r"(?m)^Reset (applied|removed)\n", r"(?s)\n?==================== TERMINATING.*", r"(?s)Timeout on simulation.*",
                r"(?m)^- .*\n?"):
        out = re.sub(pat, "", out)
    return out, int(code.group(1)) if code else None, int(cyc.group(1)) if cyc else None, text, os.path.join(d, "trace.txt")

# An ISS older than brew-binutils-gdb bcd83660181 (the Espresso system model) aborts on bus_if_cfg_reg, which this
# program reads, or rejects --scheduler-exceptions: lockstep runs against such an ISS compare with the wrong model,
# and some programs never end on it.
ISS_PROBE = """
	.section .reset,"ax"
	.global _start
_start:
	$r1 <- csr[0x200]
	$r0 <- 0x20200
	$r1 <- 0
	mem8[$r0] <- $r1
1:	$pc <- 1b
	.section .note.GNU-stack,"",@progbits
"""

def check_iss():
    with tempfile.TemporaryDirectory(dir=os.path.join(R, "build")) as work:
        src = os.path.join(work, "iss_probe.s")
        open(src, "w").write(ISS_PROBE)
        try:
            p = subprocess.run([ISS] + ISS_ARGS + [build(src, work)],
                               capture_output=True, text=True, timeout=60)
            ok = p.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            ok = False
    if not ok:
        print("The ISS (%s) lacks the Espresso system model or --scheduler-exceptions. Set\n"
              "ESPRESSO_ISS to a current one, e.g. ESPRESSO_ISS=<binutils build>/sim/brew/run, or update ~/brew-toolset."
              % ISS, file=sys.stderr)
    return ok

def main():
    global ISS_TIMEOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-espresso/simv"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout-ns", type=int, default=1000 * 1000 * 1000)
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--lockstep", action="store_true")
    ap.add_argument("--iss-timeout", type=int, default=ISS_TIMEOUT, help="seconds for each ISS run")
    ap.add_argument("--check-iss", action="store_true", help="only check that the ISS is current")
    ap.add_argument("progs", nargs="*")
    a = ap.parse_args()
    if a.check_iss:
        sys.exit(0 if check_iss() else 1)
    if not a.progs:
        ap.error("no programs")
    ISS_TIMEOUT = a.iss_timeout
    a.sim = os.path.abspath(a.sim)
    failed = 0
    for prog in a.progs:
        with tempfile.TemporaryDirectory(dir=os.path.join(R, "build")) as work:
            elf = build(prog, work)
            iss_out, iss_code, insns = run_iss(elf)
            if iss_code is None:
                print("FAIL %-30s the ISS took more than %d s (is it current? run.py --check-iss)" % (
                    os.path.basename(prog), ISS_TIMEOUT), flush=True)
                failed += 1
                continue
            sim_out, sim_code, cycles, raw, trace = run_sim(a.sim, elf, work, a.seed, a.timeout_ns)
            try:
                diff = lockstep(elf, trace) if a.lockstep else None
            except subprocess.TimeoutExpired:
                diff = "the ISS's trace took more than %d s" % ISS_TIMEOUT
        ok = sim_code is not None and sim_code == iss_code and sim_out.strip() == iss_out.strip() and diff is None
        failed += not ok
        print("%-4s %-30s cycles %-9s insns %-9s exit sim %s / iss %s" % (
            "PASS" if ok else "FAIL", os.path.basename(prog), cycles, insns, sim_code, iss_code), flush=True)
        if not ok or a.v:
            print("  sim output: %r\n  iss output: %r" % (sim_out[-400:], iss_out[-400:]))
            if diff:
                print("  lockstep: " + diff)
            if sim_code is None:
                print("  simulator tail: %r" % raw[-400:])
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
