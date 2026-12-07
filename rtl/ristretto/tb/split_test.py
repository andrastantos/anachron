#!/usr/bin/env python3
"""split_test.py [--sim SIMV] [--seed N] [--watch-dack]: split-bus test.

SIMV is the test bench built with -DRISTRETTO_SPLIT_TEST (tb/gen_system.py): bank A is a VRAM shared with an
external master ("Disco") on channel 0's pins, behind isolation switches, with Disco's registers in the non-DRAM
window 0x40000-0x40fff; the system's DRAM is bank B. It runs tests/split.s (linked into bank B; self-checking: exit
code 0 or the number of the failed check) and checks the bench's log, split_log.txt:
- Disco got the bank (at least 20 grants) and read back what it wrote (no bad reads);
- no RAS driver overlap on the shared line, Disco never drove the VRAM side through closed switches, the CPU's RAS A
  pin stayed inactive during every grant, no two drivers on the VRAM side's data bus, no access to Disco's registers
  while it owned the bank; every grant (n_dack_0 falling) at least a core cycle after the VRAM RAS line and the
  register select went inactive;
- the VRAM RAS line: high for at least one core clock cycle between cycles (t_RP, the spec's guarantee in both
  directions) and low for at least one (no runt pulses); the bench's core cycle is 80 ns (clk16 at 12.5 MHz);
- refresh: about one refresh cycle per 128 clocks (bus_if_cfg_reg's reset value), within 5% (refresh waits during
  grants and catches up).
Disco's phase against the CPU's E0 is random (from the seed); --watch-dack makes it wait for n_dack_0 instead of
inferring the grant.
"""
import argparse, os, re, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.expanduser("~/brew-toolset/bin")


def tool(name):
    return os.path.join(TOOLS, "brew-none-elf-" + name)


def check_log(path):
    t = open(path).read()
    problems = []
    m = re.search(r"disco grants (\d+) reads (\d+) writes (\d+) bad (\d+) max_grant (\d+) phase (\d+) watch_dack (\d+)", t)
    v = re.search(r"violations rasdrv (\d+) switch (\d+) bank (\d+) data (\d+) io (\d+) dack (\d+)", t)
    r = re.search(r"ras min_trp (\d+) min_tras (\d+)", t)
    f = re.search(r"refresh (\d+) (\d+)", t)
    if not (m and v and r and f):
        return ["incomplete split_log.txt"], t
    grants, reads, writes, bad, max_grant, phase, watch = map(int, m.groups())
    if grants < 20:
        problems.append("Disco: %d grants, expected at least 20" % grants)
    if bad:
        problems.append("Disco: %d of %d reads differ from what it wrote" % (bad, reads))
    for name, n in zip(("RAS driver overlap", "Disco driving through closed switches", "CPU RAS A active during a grant",
                        "data bus contention", "register access during a grant",
                        "grant less than a cycle after RAS / the register select went inactive"), map(int, v.groups())):
        if n:
            problems.append("%s: %d pin clock edges" % (name, n))
    trp, tras = map(int, r.groups())
    cycle = 80                     # ns: the bench's core clock (sim_top: clk16 toggles every 20 ns)
    if trp < cycle:
        problems.append("VRAM RAS high for only %d ns between cycles (t_RP; one cycle is %d ns)" % (trp, cycle))
    if tras < cycle:
        problems.append("VRAM RAS low for only %d ns (runt pulse; one cycle is %d ns)" % (tras, cycle))
    n, clocks = map(int, f.groups())
    want = clocks / 128
    if abs(n - want) > 0.05 * want + 3:
        problems.append("refresh: %d cycles in %d clocks, expected about %.0f" % (n, clocks, want))
    return problems, t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-ristretto-split/simv"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--watch-dack", action="store_true")
    ap.add_argument("--timeout-ns", type=int, default=200 * 1000 * 1000)
    a = ap.parse_args()
    a.sim = os.path.abspath(a.sim)
    src = os.path.join(R, "tests/split.s")
    with tempfile.TemporaryDirectory(dir=os.path.join(R, "build")) as d:
        subprocess.run([tool("as"), src, "-o", os.path.join(d, "split.o")], check=True)
        subprocess.run([tool("ld"), os.path.join(d, "split.o"), "-o", os.path.join(d, "split.elf"),
                        "--section-start=.reset=0", "-Ttext=0x08020000", "-e", "_start"], check=True)
        subprocess.run([sys.executable, os.path.join(R, "tb/elf2mef.py"), os.path.join(d, "split.elf"), d], check=True,
                       stdout=subprocess.DEVNULL)
        args = [a.sim, "+verilator+rand+reset+2", "+verilator+seed+%d" % a.seed, "+timeout_ns=%d" % a.timeout_ns]
        if a.watch_dack:
            args.append("+disco_watch_dack")
        p = subprocess.run(args, cwd=d, capture_output=True, text=True, errors="replace", timeout=1800)
        code = re.search(r"TERMINATING WITH EXIT CODE\s+(\d+)", p.stdout)
        log = os.path.join(d, "split_log.txt")
        problems, text = check_log(log) if os.path.exists(log) else (["no split_log.txt"], "")
    if code is None:
        problems.insert(0, "no exit code (timeout?)")
    elif code.group(1) != "0":
        problems.insert(0, "exit code %s (the program's failed check)" % code.group(1))
    m = re.search(r"disco grants (\d+) reads (\d+) writes (\d+) bad \d+ max_grant (\d+) phase (\d+)", text)
    summary = ("%s grants, %s reads, %s writes, longest grant %s cycles, phase %s" % m.groups()) if m else ""
    mode = "watch-dack" if a.watch_dack else "inferred"
    print("%s split.s seed %d %s  %s" % ("FAIL" if problems else "PASS", a.seed, mode, summary))
    for pr in problems:
        print("  " + pr)
    for line in text.splitlines():
        if line.startswith("early grant"):
            print("  " + line)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
