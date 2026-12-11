#!/usr/bin/env python3
"""unic_pins.py SCHEMATIC PINOUT_RST OUT.cst: the GoWin pin constraints for Espresso (espresso_pads.sv) on a UNiC board.

The board's KiCad schematic gives the FPGA ball behind each pin of the 40-pin socket (SOCKET1 pin n, net PINn, a
2N7002 pass gate, net PINn_F, the FPGA's ball); docs/cpu_espresso/pinout.rst gives Espresso's signal on each package
pin. The schematic is read with a minimal netlister (one sheet: symbols with rotation and mirroring, wires, junctions,
labels, power symbols); no KiCad needed. Used for unic/board_gw1_usb (run in rtl/espresso/fpga):
  ./unic_pins.py ../../../../unic/board_gw1_usb/board_gw1_usb.kicad_sch ../../../docs/cpu_espresso/pinout.rst \\
    unic_gw1_usb.cst
"""
import sys, math, re, collections
def parse(s):
    tok = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', s)
    st = [[]]
    for t in tok:
        if t == '(':
            st.append([])
        elif t == ')':
            x = st.pop(); st[-1].append(x)
        else:
            st[-1].append(t[1:-1] if t.startswith('"') else t)
    return st[0][0]

def find(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]
def one(node, name):
    r = find(node, name); return r[0] if r else None
def prop(node, key):
    for p in find(node, 'property'):
        if p[1] == key: return p[2]

def netlist(path):
    sch = parse(open(path).read())
    libs = {}
    for ls in find(one(sch, 'lib_symbols'), 'symbol'):
        pins = []
        def walk(n):
            for c in n:
                if isinstance(c, list) and c and c[0] == 'symbol':
                    walk(c)
                elif isinstance(c, list) and c and c[0] == 'pin':
                    at = one(c, 'at')
                    pins.append((float(at[1]), float(at[2]), one(c, 'number')[1], one(c, 'name')[1], n[1]))
        walk(ls)
        libs[ls[1]] = pins
    R = lambda v: (round(v[0], 2), round(v[1], 2))
    points = collections.defaultdict(list)
    segs = []
    for w in find(sch, 'wire'):
        pts = one(w, 'pts')
        segs.append((R((float(pts[1][1]), float(pts[1][2]))), R((float(pts[2][1]), float(pts[2][2])))))
    comps = {}
    for s in find(sch, 'symbol'):
        lib = one(s, 'lib_id')[1]; at = one(s, 'at')
        X, Y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0
        unit = int(one(s, 'unit')[1]) if one(s, 'unit') else 1
        mir = one(s, 'mirror'); mir = mir[1] if mir else None
        ref = prop(s, 'Reference'); comps[ref] = (lib, prop(s, 'Value'))
        for (x, y, num, nm, sub) in libs[lib]:
            m = re.search(r'_(\d+)_(\d+)$', sub)
            if m and int(m.group(1)) not in (0, unit):
                continue
            y = -y                      # library y points up, sheet y down
            if mir == 'x': y = -y
            if mir == 'y': x = -x
            a = math.radians(-rot)
            points[R((X + x * math.cos(a) - y * math.sin(a), Y + x * math.sin(a) + y * math.cos(a)))].append(
                ('pin', ref, num, nm, lib, prop(s, 'Value')))
    for l in find(sch, 'label') + find(sch, 'global_label'):
        at = one(l, 'at'); points[R((float(at[1]), float(at[2])))].append(('label', l[1]))
    for a, b in segs:
        points[a]; points[b]
    parent = {}
    def f(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def on(p, a, b):
        (x, y), (x1, y1), (x2, y2) = p, a, b
        return (abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < 1e-3
                and min(x1, x2) - 1e-3 <= x <= max(x1, x2) + 1e-3 and min(y1, y2) - 1e-3 <= y <= max(y1, y2) + 1e-3)
    allp = list(points)
    for a, b in segs:
        parent[f(a)] = f(b)
        for p in allp:
            if p not in (a, b) and on(p, a, b):
                parent[f(p)] = f(a)
    byname = {}
    for p, items in points.items():
        for it in items:
            name = it[1] if it[0] == 'label' else (it[5] if it[0] == 'pin' and it[4].startswith('power:') else None)
            if name:
                if name in byname: parent[f(p)] = f(byname[name])
                else: byname[name] = p
    nets = collections.defaultdict(set)
    for p, items in points.items():
        for it in items:
            if it[0] == 'pin' and not it[4].startswith('power:'):
                nets[f(p)].add((it[1], it[2], it[3]))
    return comps, list(nets.values())

def socket_balls(comps, nets, socket='SOCKET1'):
    fpga = [r for r, (lib, val) in comps.items() if re.search(r'GW[12]', lib + (val or ''))]
    assert len(fpga) == 1, fpga
    net_of = {(r, n): i for i, net in enumerate(nets) for r, n, nm in net}
    balls = {}
    for k in range(1, 41):
        net = nets[net_of[(socket, str(k))]]
        fets = [r for r, n, nm in net if comps[r][0].startswith('Transistor_FET') and nm == 'D']
        assert len(fets) == 1, (k, fets)
        src = nets[net_of[(fets[0], '2')]]       # 2N7002: 1 gate, 2 source, 3 drain
        b = [(n, nm) for r, n, nm in src if r == fpga[0]]
        assert len(b) == 1, (k, b)
        balls[k] = b[0]
    assert len({b for b, _ in balls.values()}) == 40
    return comps[fpga[0]][1], balls

def package_pins(rst):
    pins = {}
    for p, name, d in re.findall(r'\* - ([0-9-]+)\n\s+- (\S+)\n\s+-([^\n]*)', open(rst).read()):
        if '-' in p:
            a, b = map(int, p.split('-')); base, lo = re.match(r'([a-z]+)(\d+)', name).groups()
            for i, k in enumerate(range(a, b + 1)):
                pins[k] = (f'{base}{int(lo) + i}', d.strip())
        else:
            pins[int(p)] = (name, d.strip())
    return pins

def port(n):
    m = re.match(r'([ad])(\d+)$', n) or re.match(r'(drq|n_dack)_(\d)$', n)
    return f'{m.group(1)}[{m.group(2)}]' if m else (None if n in ('GND', 'VCC') else n)

def main():
    sch, rst, out = sys.argv[1:4]
    part, balls = socket_balls(*netlist(sch))
    pins = package_pins(rst)
    L = [f"// Espresso on the UNiC board_gw1_usb (unic/board_gw1_usb, {part.replace('-QN88-', 'QN88')}): package pin (docs/cpu_espresso/pinout.rst)",
         "// -> UNiC socket pin -> 2N7002 pass gate -> FPGA ball, from the board's schematic (the same balls as unic/cores/",
         "// pin_constraints.cst). Socket pins 20 (GND) and 40 (VCC) reach balls 71 and 19 the same way; leave those unused.",
         "// Socket pin 28 (sys_clk) is ball 11, a global clock input (GCLKT_6). Regenerate with fpga/unic_pins.py."]
    for k in range(1, 41):
        n, d = pins[k]; ball, fn = balls[k]; p = port(n)
        if not p:
            L.append(f'// socket pin {k}: {n}, ball {ball} ({fn}): not used'); continue
        L.append(f'IO_LOC  "{p}" {ball};  // socket pin {k}, {n}, {fn}')
        L.append(f'IO_PORT "{p}" IO_TYPE=LVCMOS33 PULL_MODE=NONE' + ('' if d == 'Input' else ' DRIVE=8') + ' BANK_VCCIO=3.3;')
    open(out, 'w').write('\n'.join(L) + '\n')

if __name__ == '__main__':
    main()
