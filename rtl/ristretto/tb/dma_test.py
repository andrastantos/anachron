#!/usr/bin/env python3
"""dma_test.py [--sim SIMV] [--seed N]: DMA controller and refresh test.

SIMV is the test bench built with -DRISTRETTO_DMA_TEST, whose devices (tb/gen_system.py) request DMA on all four
channels and log every transfer. It runs tests/dma.s (SCHEDULER mode, self-checking: exit code 0 or the number of the
failed check; see there) and then checks the device log, dma_log.txt:
- channel 1 (memory to I/O) received the program's pattern (7i + 3, 16 bytes) in each of its three blocks, with tc on
  the last transfer of each block and nowhere else; in check 2 its address has two wait states: every n_dack is at
  least 5 cycles (first cycle, 3 wait cycles, last cycle); channel 2's device holds n_wait low for 3 cycles: at least 5;
- channels 0 and 2 (I/O to memory) have tc on the last transfer of each block only (their data the program checks);
  channel 0's second block comes from check 7, which first holds it off with split-bus operation enabled;
- check 3 (channels 1 and 2, both low priority) alternates between them while both are active;
- check 4 (channel 2 high priority, started after channel 1): once channel 2 has started, channel 1 gets no transfer
  until channel 2's block is complete;
- channel 3 (bus master) got the bus at least twice, for its 30 cycles, without the core driving anything;
- refresh: one refresh cycle per 128 clocks (bus_if_cfg_reg's reset value), within 2%.
The ISS doesn't model DMA, so the program isn't compared with it.
"""
import argparse, os, re, subprocess, sys, tempfile

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, "tb"))
TOOLS = os.path.expanduser("~/brew-toolset/bin")


def tool(name):
    return os.path.join(TOOLS, "brew-none-elf-" + name)


def check_log(path):
    problems = []
    xfers = []                     # (channel, data, tc, length, time)
    grants = []
    refresh = None
    for line in open(path):
        p = line.split()
        if p[0] == "x":
            xfers.append((int(p[1]), int(p[2], 16), int(p[3]), int(p[4]), int(p[5])))
        elif p[0] == "m":
            grants.append((int(p[1]), int(p[2]), int(p[3])))
        elif p[0] == "refresh":
            refresh = (int(p[1]), int(p[2]))
    by_ch = {c: [x for x in xfers if x[0] == c] for c in range(3)}
    blocks = {0: [16, 16], 1: [16, 16, 16], 2: [16, 16]}     # channel 0's second block: check 7 (split-bus mux)
    for c in range(3):
        n = sum(blocks[c])
        if len(by_ch[c]) != n:
            problems.append("channel %d: %d transfers, expected %d" % (c, len(by_ch[c]), n))
            continue
        ends = set()
        k = 0
        for b in blocks[c]:
            k += b
            ends.add(k - 1)
        bad_tc = [i for i, x in enumerate(by_ch[c]) if bool(x[2]) != (i in ends)]
        if bad_tc:
            problems.append("channel %d: tc wrong on transfers %s" % (c, bad_tc[:5]))
    if len(by_ch[1]) == 48:
        want = [(7 * i + 3) & 0xff for i in range(16)] * 3
        got = [x[1] for x in by_ch[1]]
        if got != want:
            problems.append("channel 1 received %s, expected %s" % (" ".join("%02x" % g for g in got[:16]),
                                                                    " ".join("%02x" % w for w in want[:16])))
        short = [x[3] for x in by_ch[1][:16] if x[3] < 5]          # check 2's block: address 0x38... (2 wait states)
        if short:
            problems.append("channel 1: n_dack shorter than 5 cycles despite 2 wait states: %s" % short[:5])
    short2 = [x[3] for x in by_ch[2] if x[3] < 5]
    if short2:
        problems.append("channel 2: n_dack shorter than 5 cycles despite 3 external wait states: %s" % short2[:5])
    if len(by_ch[1]) == 48 and len(by_ch[2]) == 32:
        # check 3: the second block of channel 1 and the first of channel 2
        c1 = [x[4] for x in by_ch[1][16:32]]
        c2 = [x[4] for x in by_ch[2][0:16]]
        seq = [ch for t, ch in sorted([(t, 1) for t in c1] + [(t, 2) for t in c2])]
        # from channel 2's first transfer until the first of the two blocks is complete, grants must alternate
        start = seq.index(2)
        end = min(max(i for i, ch in enumerate(seq) if ch == 1), max(i for i, ch in enumerate(seq) if ch == 2))
        window = seq[start:end + 1]
        if any(window[i] == window[i + 1] for i in range(len(window) - 1)):
            problems.append("check 3: no round robin while both channels request: %s" % "".join(map(str, seq)))
        # check 4: channel 2's second block runs uninterrupted once it has started
        c2b = [x[4] for x in by_ch[2][16:32]]
        c1c = [x[4] for x in by_ch[1][32:48]]
        inter = [t for t in c1c if c2b[0] < t < c2b[-1]]
        if inter:
            problems.append("check 4: channel 1 transferred during channel 2's high-priority block (%d times)" % len(inter))
    if len(grants) < 2:
        problems.append("bus master: %d grants, expected at least 2" % len(grants))
    for s, e, v in grants:
        if v:
            problems.append("bus master: %d cycles with the core driving the bus during the grant at %d" % (v, s))
    if refresh is None:
        problems.append("no refresh count")
    else:
        n, clocks = refresh
        want = clocks / 128
        if abs(n - want) > 0.02 * want + 2:
            problems.append("refresh: %d cycles in %d clocks, expected about %.0f" % (n, clocks, want))
    return problems, len(xfers), len(grants), refresh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default=os.path.join(R, "build/obj-ristretto-dma/simv"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout-ns", type=int, default=100 * 1000 * 1000)
    a = ap.parse_args()
    a.sim = os.path.abspath(a.sim)
    src = os.path.join(R, "tests/dma.s")
    with tempfile.TemporaryDirectory(dir=os.path.join(R, "build")) as d:
        subprocess.run([tool("as"), src, "-o", os.path.join(d, "dma.o")], check=True)
        subprocess.run([tool("ld"), os.path.join(d, "dma.o"), "-o", os.path.join(d, "dma.elf"),
                        "--section-start=.reset=0", "-Ttext=0x08000000", "-e", "_start"], check=True)
        subprocess.run([sys.executable, os.path.join(R, "tb/elf2mef.py"), os.path.join(d, "dma.elf"), d], check=True,
                       stdout=subprocess.DEVNULL)
        p = subprocess.run([a.sim, "+verilator+rand+reset+2", "+verilator+seed+%d" % a.seed,
                            "+timeout_ns=%d" % a.timeout_ns], cwd=d, capture_output=True, text=True, errors="replace",
                           timeout=1800)
        code = re.search(r"TERMINATING WITH EXIT CODE\s+(\d+)", p.stdout)
        log = os.path.join(d, "dma_log.txt")
        problems, nx, ng, refresh = check_log(log) if os.path.exists(log) else (["no dma_log.txt"], 0, 0, None)
        if a.seed == 1:
            import shutil
            shutil.copy(log, os.path.join(R, "build/results/dma_log.txt")) if os.path.exists(log) else None
    if not code or code.group(1) != "0":
        problems.insert(0, "exit code %s (the program's failed check)" % (code.group(1) if code else "none (timeout)"))
    print("%s dma.s  %d transfers, %d bus-master grants, refresh %s" % ("FAIL" if problems else "PASS", nx, ng,
                                                                       "%d in %d clocks" % refresh if refresh else "-"))
    for m in problems:
        print("  " + m)
    sys.exit(1 if problems else 0)


main()
