#!/usr/bin/env python3
"""check_strobes.py NETLIST LIB: check the edge-sensitive DRAM pins of a pdk_15 netlist (pdk_15/scripts/synth15.sh's
netlist.v) for structures that can glitch.

The DRAM acts on edges of RAS and CAS (and of WE while CAS is low: a late write), non-DRAM devices on n_nren, and
DMA peripherals and bus masters on n_dack, tc and bus_en (checked where the netlist drives them from logic); the RAS
pins' driver enables switch drivers on a shared line.
A pin is accepted if its logic cone is built only from flip-flop outputs and input ports (the clock), through cells
whose function is unate in every input, and every source reaches the pin with one polarity on all its paths (no
signal reconverges with opposite signs, which is what makes a gate network hazard-free when inputs change in one
direction). That the flip-flop inputs only change in compatible directions at each edge (for CAS: the DRAM window
and the non-DRAM strobe never change at the same edge, rtl/bus_if.py "Pin timing") is an RTL property, not checked
here. Exit status 1 if a pin fails."""
import itertools, os, re, sys
K = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../pdk_15/scripts")
sys.path.insert(0, K)
import liberty

PINS = ["dram_n_cas_0", "dram_n_cas_1", "dram_n_ras_a", "dram_n_ras_b", "dram_n_nren", "dram_n_we"]
# the DMA handshake (with a DMA controller): peripherals act on n_dack, tc and bus_en (each a flip-flop); a netlist
# without them (dma_channels 0: constants) skips them
OPTIONAL_PINS = ["dram_n_dack[0]", "dram_n_dack[1]", "dram_n_dack[2]", "dram_n_dack[3]", "dram_tc", "dram_bus_en",
                 # the RAS driver enables (a glitch is a drive pulse on a line shared in split-bus operation)
                 "dram_n_ras_a_en", "dram_n_ras_b_en"]


def parse_function(text):
    """A Liberty function as a Python callable over a dict of pin values: + or, * or juxtaposition and, ' postfix
    not, ! prefix not, parentheses, 0/1."""
    toks = re.findall(r"[A-Za-z_]\w*|[()+*'!^01]", text)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def atom():
        nonlocal pos
        t = peek()
        if t == "!":
            pos += 1
            f = atom()
            g = lambda v, f=f: 1 - f(v)
        elif t == "(":
            pos += 1
            g = expr()
            assert peek() == ")", text
            pos += 1
        elif t in ("0", "1"):
            pos += 1
            g = lambda v, c=int(t): c
        else:
            pos += 1
            g = lambda v, n=t: v[n]
        while peek() == "'":
            pos += 1
            g = lambda v, f=g: 1 - f(v)
        return g

    def term():
        f = atom()
        while peek() not in (None, "+", ")", "^"):
            if peek() == "*":
                nonlocal_pos_skip()
            h = atom()
            f = lambda v, a=f, b=h: a(v) & b(v)
        return f

    def nonlocal_pos_skip():
        nonlocal pos
        pos += 1

    def xterm():
        f = term()
        while peek() == "^":
            nonlocal_pos_skip()
            h = term()
            f = lambda v, a=f, b=h: a(v) ^ b(v)
        return f

    def expr():
        f = xterm()
        while peek() == "+":
            nonlocal_pos_skip()
            h = xterm()
            f = lambda v, a=f, b=h: a(v) | b(v)
        return f

    return expr()


def load_cells(path):
    lib = liberty.parse(open(path).read())
    cells = {}
    for c in liberty.sub(lib, "cell"):
        name = c["args"][0]
        ins, outs = [], {}
        for p in liberty.sub(c, "pin"):
            pn = p["args"][0]
            d = p["attrs"].get("direction", "").strip('"')
            if d == "input":
                ins.append(pn)
            elif d == "output":
                outs[pn] = p["attrs"].get("function", "").strip('"')
        cells[name] = (ins, outs)
    return cells


def unateness(func, ins):
    """{input: +1 positive unate, -1 negative unate, 0 binate} of a function over its inputs."""
    f = parse_function(func)
    res = {}
    for i in ins:
        up = down = False
        others = [x for x in ins if x != i]
        for vals in itertools.product((0, 1), repeat=len(others)):
            v = dict(zip(others, vals))
            v[i] = 0; a = f(v)
            v[i] = 1; b = f(v)
            up |= b > a
            down |= b < a
        res[i] = 0 if (up and down) else (1 if up else (-1 if down else 1))
    return res


def main():
    net = open(sys.argv[1]).read()
    cells = load_cells(sys.argv[2])
    drv = {}                       # net -> (instance, cell type, output pin, {input pin: net})
    for m in re.finditer(r"\n\s*(\w+)\s+(\\?\S+)\s*\(\s*((?:\.\w+\([^)]*\)\s*,?\s*)+)\);", net):
        typ, inst, pins = m.groups()
        if typ not in cells:
            continue
        pm = {k: v.strip() for k, v in re.findall(r"\.(\w+)\(([^)]*)\)", pins)}
        ins, outs = cells[typ]
        for o in outs:
            if o in pm:
                drv[pm[o]] = (inst, typ, o, {i: pm[i] for i in ins if i in pm})
    assigns = {a.strip(): b.strip() for a, b in re.findall(r"assign\s+(\S+)\s*=\s*([^;]+);", net)}
    for name, rhs in list(assigns.items()):    # a vector assigned a concatenation: one entry per bit
        m = re.fullmatch(r"\{(.*)\}", rhs)
        if m:
            parts = [x.strip() for x in m.group(1).split(",")]
            for k, part in enumerate(reversed(parts)):
                assigns["%s[%d]" % (name, k)] = part
    unate_cache = {}
    bad = 0
    for pin in PINS + OPTIONAL_PINS:
        base = pin.split("[")[0]
        if not re.search(r"\b(output|input)\b[^;]*\b%s\b" % base, net):
            continue
        if pin in OPTIONAL_PINS and re.fullmatch(r"\d*'[bh][01]+|[01]", assigns.get(pin, "")):
            continue                   # a constant (no DMA controller)
        sources = {}               # leaf -> set of polarities
        problems = []
        seen = set()

        def walk(n, pol, depth=0):
            n = assigns.get(n, n)
            if n not in drv:
                sources.setdefault(n + " (port)", set()).add(pol)
                return
            inst, typ, o, ins = drv[n]
            if typ.startswith("dfnt"):
                sources.setdefault(n + " (flip-flop)", set()).add(pol)
                return
            if typ.startswith("lant"):
                problems.append(f"latch {inst} in the cone")
                return
            seen.add(inst)
            if depth > 40:
                problems.append("cone too deep")
                return
            key = (typ, o)
            if key not in unate_cache:
                unate_cache[key] = unateness(cells[typ][1][o], cells[typ][0])
            for i, src in ins.items():
                u = unate_cache[key][i]
                if u == 0:
                    problems.append(f"{inst} ({typ}) is binate in {i}")
                    continue
                walk(src, pol * u, depth + 1)

        walk(pin, 1)
        for s, pols in sources.items():
            if len(pols) > 1:
                problems.append(f"{s} reaches the pin with both polarities")
            if s.endswith("(port)") and not s.startswith("clk"):
                problems.append(f"{s}: an input other than the clock")
        status = "ok" if not problems else "FAIL"
        bad += bool(problems)
        print(f"{pin}: {status} ({len(seen)} cells; from {', '.join(sorted(sources))})")
        for p in problems:
            print("    " + p)
    print(f"strobes: {bad} failing")
    sys.exit(1 if bad else 0)


main()
