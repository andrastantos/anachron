#!/usr/bin/env python3
"""gen.py CYCLES_PINS DMA_PINS OUTDIR: the WaveDrom sources of the bus timing diagrams (docs/cpu_espresso/external_bus_timing.rst
and dma.rst, which hold them inline: paste a regenerated NAME.json, indented by three spaces, into the wavedrom
directive after the page's ".. diagram: NAME" comment) from two pin logs of the test system (tb/gen_system.py, RISTRETTO_PINLOG): one of
cycles.s, one of tests/dma.s. extract.sh runs the whole flow.

A log has one line per quarter core cycle (sampled 10 ns after each pin clock edge). Each example is found by its
shape (bus cycle kind, length, beats, direction), and the window starts one core cycle before it. Strobes, n_wait and
the DMA pins are drawn from the log; the address and the write data are drawn from segment lists that are checked
against the log (each labelled segment holds one value); read data is drawn around the edge where it is sampled. Two
characters per quarter cycle. Node letters are uppercase: WaveDrom hides those.
"""
import sys, os, json

COL = dict(t=0, clk=1, rasa=2, rasb=3, nren=4, cas0=5, cas1=6, addr=7, we=8, doe=9, dout=10, din=11, wait=12, tc=13,
           busen=14, dack=15, drq=16)
W = 2                                   # characters per quarter cycle
CYC = 4 * W


def load(path):
    rows = [l.split() for l in open(path)]
    # E0: the first rising pin clock edge at which a RAS falls (every RAS edge is at E0)
    for i in range(1, len(rows)):
        if rows[i][COL['clk']] == '1' and '0' in rows[i][2] + rows[i][3] and '0' not in rows[i - 1][2] + rows[i - 1][3]:
            ph = i % 4
            break
    return rows[ph:]                    # index % 4 == 0 is E0 from here on


def v(r, name, idx=None):
    x = r[COL[name]]
    return x if idx is None else x[idx]


def events(rows):
    """bus cycles: maximal runs of quarters with a strobe or an n_dack asserted"""
    out, cur = [], None
    for i, r in enumerate(rows):
        act = '0' in r[2] + r[3] + r[4] + r[5] + r[6] or v(r, 'dack') != '1111'
        if act and cur is None:
            cur = i
        elif not act and cur is not None:
            out.append(event(rows, cur, i)); cur = None
    return out


def event(rows, a, b):
    seg = rows[a:b]
    falls = lambda name: sum(1 for k in range(len(seg)) if v(seg[k], name) == '0' and (k == 0 or v(seg[k - 1], name) == '1'))
    dack = [ch for ch in range(4) if any(v(r, 'dack', 3 - ch) == '0' for r in seg)]
    if any(v(r, 'rasa') == '0' and v(r, 'rasb') == '0' for r in seg): kind = 'refresh'
    elif any('0' in v(r, 'rasa') + v(r, 'rasb') for r in seg): kind = 'dram'
    elif any(v(r, 'nren') == '0' for r in seg): kind = 'nram'
    else: kind = 'master'
    return dict(start=a, end=b, len=b - a, kind=kind, cas0=falls('cas0'), cas1=falls('cas1'), we=v(rows[a], 'we'),
                row=v(rows[a], 'addr'), dack=dack[0] if dack else None)


def find(evs, test, what):
    for i, e in enumerate(evs):
        if e['start'] >= 4 and test(e, evs[i + 1] if i + 1 < len(evs) else None, evs[i - 1] if i else None):
            return e
    sys.exit('no ' + what + ' in the log')


def strobe(seg, name, idx=None, z=()):
    out, prev = [], None
    for k, r in enumerate(seg):
        c = 'z' if k in z else ('h' if v(r, name, idx) == '1' else 'l')
        for _ in range(W):
            out.append('.' if c == prev else c); prev = c
    return ''.join(out)


def segs(n, spec, seg=None, col=None, en=None):
    """spec: (quarter, label) pairs; label x, z, h, l or a bus value's name; quarters may be halves. Bus values are
    checked against the log column col (one value per segment; with en, that column 1 throughout)."""
    s = ['.'] * (4 * n * W); data = []
    pts = sorted(spec)
    for i, (q, lab) in enumerate(pts):
        p = int(round(q * W))
        end = int(round(pts[i + 1][0] * W)) if i + 1 < len(pts) else 4 * n * W
        s[p] = lab if lab in ('x', 'z', 'h', 'l') else '='
        if s[p] == '=':
            data.append(lab)
            if col is not None:
                ks = range(p // W, (end - 1) // W + 1)
                vals = {v(seg[k], col) for k in ks}
                assert len(vals) == 1, (col, lab, q, vals)
                assert en is None or all(v(seg[k], en) == '1' for k in ks), (lab, q)
    return ''.join(s), data


def clk(n): return ''.join(('h' if k % 2 == 0 else 'l') + '.' * (W - 1) for k in range(4 * n))
def cycrow(names): return {'name': 'cycle', 'wave': ''.join('=' + '.' * (CYC - 1) for _ in names), 'data': names}


def nodes(n, marks):
    s = ['.'] * (4 * n * W)
    for q, ch in marks: s[int(round(q * W))] = ch.upper()
    return ''.join(s)


def lane(name, wave, data=None):
    d = {'name': name, 'wave': wave}
    if data: d['data'] = data
    return d


def nwait(seg, n, edges):
    """n_wait as sampled at each E0 in edges (the log's value in the quarter before), drawn around the edge"""
    sp = [(0, 'x')]
    for q in edges:
        sp += [(q - 1, 'h' if v(seg[q - 1], 'wait') == '1' else 'l'), (q + 0.5, 'x')]
    return segs(n, sp)[0]


def save(name, title, signal, edges, foot=None):
    d = {'signal': signal, 'edge': edges, 'head': {'text': title}, 'config': {'hscale': 1}}
    if foot: d['foot'] = {'text': foot}
    with open(os.path.join(OUT, name + '.json'), 'w') as f:
        f.write(fmt(d))


def fmt(d):
    """WaveDrom source with one signal (and one edge) per line, as the book's pages hold it"""
    out = ['{"signal": [']
    out += ['  ' + json.dumps(s) + (',' if i < len(d['signal']) - 1 else '') for i, s in enumerate(d['signal'])]
    out.append(' ],')
    rest = [k for k in d if k != 'signal']
    for j, k in enumerate(rest):
        out.append(' ' + json.dumps(k) + ': ' + json.dumps(d[k]) + (',' if j < len(rest) - 1 else ''))
    return '\n'.join(out) + '\n}\n'


def win(rows, e, n):
    seg = rows[e['start'] - 4:e['start'] - 4 + 4 * n]
    assert all(v(r, 'rasa') + v(r, 'rasb') + v(r, 'nren') == '111' for r in seg[:4]), ('no idle cycle before', e)
    return seg


def check_same(a, b, names):
    for nm in names: assert strobe(a, nm) == strobe(b, nm), nm


C = load(sys.argv[1]); D = load(sys.argv[2]); OUT = sys.argv[3]
EC, ED = events(C), events(D)
dram = lambda e, beats, we, ln: e['kind'] == 'dram' and e['dack'] is None and e['cas0'] == beats and \
    e['cas1'] == beats and e['we'] == we and e['len'] == ln

# ---- 8-byte DRAM burst read (a fetch burst): idle, first, middle x3, precharge, idle; RAS falls at quarter 4
n = 7; s = win(C, find(EC, lambda e, nx, pv: dram(e, 4, '1', 20), 'burst read'), n)
a, ad = segs(n, [(0, 'x'), (3, 'row'), (5, 'col 0'), (9, 'col 1'), (13, 'col 2'), (17, 'col 3'), (27, 'x')], s, 'addr')
rd = [(0, 'x')]
for i, q in enumerate([8, 10, 12, 14, 16, 18, 20, 22]):      # sampled where its CAS rises: E0 low, E1 high byte
    rd += [(q - 0.5, 'r%d' % i), (q + 0.5, 'x')]
save('dram_burst_read', '8-byte DRAM burst read (a fetch burst)', [
    lane('clk', clk(n)), cycrow(['idle', 'first', 'middle', 'middle', 'middle', 'precharge', 'idle']),
    lane('n_ras_a/b', strobe(s, 'rasa')), lane('n_nren', strobe(s, 'nren')),
    lane('n_cas_0', strobe(s, 'cas0')), lane('n_cas_1', strobe(s, 'cas1')),
    lane('a[10:0]', a, ad),
    {'node': nodes(n, [(3, 'b'), (4, 'c'), (5, 'd'), (6, 'g'), (8, 'i'), (9, 'j')])},
    lane('n_we', segs(n, [(0, 'x'), (4, 'h')])[0]),
    lane('d[7:0]', *segs(n, rd)),
    {'node': nodes(n, [(4, 'm'), (8, 'n')])},
    {'node': nodes(n, [(5, 'o'), (8, 'p')])},
    {'node': nodes(n, [(6, 'q'), (8, 'k'), (8.5, 'l')])},
], ['B<->C t_ASR', 'C<->D t_RAH', 'D<->G t_ASC', 'I<->J t_CAH', 'K<->L t_OFF', 'M<->N t_RAC', 'O<->P t_AA', 'Q<->K t_CAC'])

# ---- 4-byte DRAM burst write (a 32-bit store): idle, first, middle, precharge, idle
n = 5; s = win(C, find(EC, lambda e, nx, pv: dram(e, 2, '0', 12), 'burst write'), n)
save('dram_burst_write', '4-byte DRAM burst write (a 32-bit store)', [
    lane('clk', clk(n)), cycrow(['idle', 'first', 'middle', 'precharge', 'idle']),
    lane('n_ras_a/b', strobe(s, 'rasa')), lane('n_nren', strobe(s, 'nren')),
    lane('n_cas_0', strobe(s, 'cas0')), lane('n_cas_1', strobe(s, 'cas1')),
    lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row'), (5, 'col 0'), (9, 'col 1'), (19, 'x')], s, 'addr')),
    lane('n_we', segs(n, [(0, 'x'), (4, 'l')])[0]),
    lane('d[7:0]', *segs(n, [(0, 'z'), (4, 'x'), (5, 'w0'), (7, 'w1'), (9, 'w2'), (11, 'w3'), (13, 'x')], s, 'dout', 'doe')),
    {'node': nodes(n, [(5, 'a'), (6, 'c'), (7, 'd'), (8, 'f'), (9, 'g')])},
], ['A<->C t_DS', 'C<->D t_DH', 'D<->F t_DS', 'F<->G t_DH'],
   'the data bus stays driven, with no meaning, until the next cycle starts')

# ---- two back-to-back single-beat DRAM cycles, reads and writes
pair = lambda we: (lambda e, nx, pv: dram(e, 1, we, 8) and nx is not None and dram(nx, 1, we, 8) and
                   nx['start'] - e['start'] == 12)
n = 7; s = win(C, find(EC, pair('1'), 'single-beat read pair'), n); sw = win(C, find(EC, pair('0'), 'single-beat write pair'), n)
check_same(s, sw, ['rasa', 'rasb', 'nren', 'cas0', 'cas1'])
save('dram_single', 'Two back-to-back 2-byte DRAM cycles', [
    lane('clk', clk(n)), cycrow(['idle', 'first', 'precharge', 'idle', 'first', 'precharge', 'idle']),
    lane('n_ras_a/b', strobe(s, 'rasa')), {'node': nodes(n, [(12, 'a'), (16, 'b')])},
    lane('n_nren', strobe(s, 'nren')), lane('n_cas_0', strobe(s, 'cas0')), lane('n_cas_1', strobe(s, 'cas1')),
    lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row 0'), (5, 'col 0'), (15, 'row 1'), (17, 'col 1'), (27, 'x')], s, 'addr')),
    ['read', lane('n_we', segs(n, [(0, 'x'), (4, 'h')])[0]),
     lane('d[7:0]', *segs(n, [(0, 'x'), (7.5, 'r0'), (8.5, 'x'), (9.5, 'r1'), (10.5, 'x'), (19.5, 'r2'), (20.5, 'x'),
                              (21.5, 'r3'), (22.5, 'x')]))],
    ['write', lane('n_we', segs(n, [(0, 'x'), (4, 'l')])[0]),
     lane('d[7:0]', *segs(n, [(0, 'z'), (4, 'x'), (5, 'w0'), (7, 'w1'), (9, 'x'), (17, 'w2'), (19, 'w3'), (21, 'x')],
                          sw, 'dout', 'doe'))],
], ['A<->B RAS precharge: 1 cycle'])

# ---- refresh
n = 3; s = win(C, find(EC, lambda e, nx, pv: e['kind'] == 'refresh' and e['len'] == 4, 'refresh'), n)
save('dram_refresh', 'DRAM refresh cycle', [
    lane('clk', clk(n)), cycrow(['idle', 'refresh', 'idle']),
    lane('n_ras_a', strobe(s, 'rasa')), lane('n_ras_b', strobe(s, 'rasb')), lane('n_nren', strobe(s, 'nren')),
    lane('n_cas_0', strobe(s, 'cas0')), lane('n_cas_1', strobe(s, 'cas1')),
    lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row'), (5, 'x')], s, 'addr')),
    {'node': nodes(n, [(3, 'a'), (4, 'b'), (5, 'd')])},
    lane('n_we', segs(n, [(0, 'x')])[0]), lane('d[7:0]', segs(n, [(0, 'x')])[0]),
], ['A<->B t_ASR', 'B<->D t_RAH'])

# ---- non-DRAM. n_wait is sampled at each E0 from the end of the last internal wait state on (ws: internal ones)
def nram_edges(e0, end, ws): return list(range(e0 + 8 + 4 * ws, end + 1, 4))
nram = lambda e, we, ln, c0, c1: e['kind'] == 'nram' and e['we'] == we and e['len'] == ln and e['cas0'] == c0 and e['cas1'] == c1
dual = lambda we: (lambda e, nx, pv: nram(e, we, 8, 1, 0) and nx is not None and nram(nx, we, 8, 0, 1) and
                   nx['start'] - e['start'] == 12)
n = 8; s = win(C, find(EC, dual('1'), '16-bit non-DRAM read'), n); sw = win(C, find(EC, dual('0'), '16-bit non-DRAM write'), n)
check_same(s, sw, ['rasa', 'nren', 'cas0', 'cas1'])
save('nram_16bit', '16-bit non-DRAM access (even, then odd byte); no wait states', [
    lane('clk', clk(n)), cycrow(['idle', 'nr_first', 'nr_wait', 'nr_dual', 'nr_dual_first', 'nr_dual_wait', 'nr_last', 'idle']),
    lane('n_ras_a/b', strobe(s, 'rasa')), lane('n_nren', strobe(s, 'nren')),
    lane('n_cas_0', strobe(s, 'cas0')), lane('n_cas_1', strobe(s, 'cas1')),
    lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row'), (5, 'col'), (15, 'row'), (17, 'col'), (31, 'x')], s, 'addr')),
    {'node': nodes(n, [(3, 'a'), (4, 'b'), (5, 'd')])},
    ['read', lane('n_we', segs(n, [(0, 'x'), (4, 'h')])[0]),
     lane('d[7:0]', *segs(n, [(0, 'x'), (11.5, 'r0'), (12.5, 'x'), (23.5, 'r1'), (24.5, 'x')])),
     lane('n_wait', nwait(s, n, nram_edges(4, 12, 0) + nram_edges(16, 24, 0)))],
    ['write', lane('n_we', segs(n, [(0, 'x'), (4, 'l')])[0]),
     lane('d[7:0]', *segs(n, [(0, 'z'), (4, 'x'), (5, 'w0'), (17, 'w1'), (29, 'x')], sw, 'dout', 'doe')),
     lane('n_wait', nwait(sw, n, nram_edges(4, 12, 0) + nram_edges(16, 24, 0)))],
], ['A<->B t_ASR', 'B<->D t_RAH'], 'after nr_last the write data stays until Q1, the address until the next row, n_we until the next cycle starts')

def nram8(name, title, row_test, ws):
    one = lambda we: (lambda e, nx, pv: nram(e, we, 16, 1, 0) and row_test(e['row']))
    n = 7; s = win(C, find(EC, one('1'), title + ' (read)'), n); sw = win(C, find(EC, one('0'), title + ' (write)'), n)
    check_same(s, sw, ['rasa', 'nren', 'cas0', 'cas1'])
    save(name, title, [
        lane('clk', clk(n)), cycrow(['idle', 'nr_first', 'nr_wait', 'nr_wait', 'nr_wait', 'nr_last', 'idle']),
        lane('n_ras_a/b', strobe(s, 'rasa')), lane('n_nren', strobe(s, 'nren')), lane('n_cas_0/1', strobe(s, 'cas0')),
        lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row'), (5, 'col'), (27, 'x')], s, 'addr')),
        ['read', lane('n_we', segs(n, [(0, 'x'), (4, 'h')])[0]),
         lane('d[7:0]', *segs(n, [(0, 'x'), (19.5, 'r'), (20.5, 'x')])),
         lane('n_wait', nwait(s, n, nram_edges(4, 20, ws)))],
        ['write', lane('n_we', segs(n, [(0, 'x'), (4, 'l')])[0]),
         lane('d[7:0]', *segs(n, [(0, 'z'), (4, 'x'), (5, 'w'), (25, 'x')], sw, 'dout', 'doe')),
         lane('n_wait', nwait(sw, n, nram_edges(4, 20, ws)))],
    ], [])

nram8('nram_2ws', 'Non-DRAM cycle; 2 internal wait states', lambda r: r != '080', 2)
nram8('nram_1ws_1ext', 'Non-DRAM cycle; 1 internal, 1 external wait state', lambda r: r == '080', 1)

# ---- DMA cycles: idle, dma_first, dma_wait..., dma_last, idle
def dma_ev(we, ln): return lambda e, nx, pv: e['kind'] == 'dram' and e['dack'] is not None and e['we'] == we and e['len'] == ln

def dma(name, title, er, ew, ws_r, ws_w):
    n = er['len'] // 4 + 2
    sr, sw = win(D, er, n), win(D, ew, n)
    cr = 'cas0' if er['cas0'] else 'cas1'
    cw = 'cas0' if ew['cas0'] else 'cas1'
    check_same(sr, sw, ['rasa', 'nren'])
    assert strobe(sr, 'dack', 3 - er['dack']) == strobe(sw, 'dack', 3 - ew['dack'])
    last = 4 * (n - 1)                  # n_dack rises at E0 of the cycle after dma_last
    crf = next(k for k in range(4, 4 * n) if v(sr[k], cr) == '0')
    cwf = next(k for k in range(4, 4 * n) if v(sw[k], cw) == '0')
    assert cwf == last - 4              # a write's CAS only in dma_last
    rd_valid, wd_valid = crf + 2, cwf - 2
    save(name, title, [
        lane('clk', clk(n)), cycrow(['idle', 'dma_first'] + ['dma_wait'] * (n - 4) + ['dma_last', 'idle']),
        lane('n_ras_a/b', strobe(sr, 'rasa')), lane('n_nren', strobe(sr, 'nren')),
        lane('a[10:0]', *segs(n, [(0, 'x'), (3, 'row'), (5, 'col'), (last + 3, 'x')], sr, 'addr')),
        {'node': nodes(n, [(5, 'a'), (crf, 'b')])},
        lane('n_dack_X', strobe(sr, 'dack', 3 - er['dack'])),
        lane('dma_tc', *segs(n, [(0, 'l'), (4, '1 on the last'), (last, 'l')])),
        ['read', lane('n_we', segs(n, [(0, 'x'), (4, 'h')])[0]),
         lane('n_wait', nwait(sr, n, nram_edges(4, last - 4, ws_r))),
         lane('n_cas_0/1', strobe(sr, cr)),
         lane('d[7:0] (DRAM)', *segs(n, [(0, 'z'), (rd_valid, 'r'), (last + 0.5, 'z')])),
         {'node': nodes(n, [(crf, 'c'), (rd_valid, 'e')])}],
        ['write', lane('n_we', segs(n, [(0, 'x'), (4, 'l')])[0]),
         lane('n_wait', nwait(sw, n, nram_edges(4, last - 4, ws_w))),
         lane('n_cas_0/1', strobe(sw, cw)),
         lane('d[7:0] (I/O)', *segs(n, [(0, 'z'), (4, 'x'), (wd_valid, 'w'), (last + 0.5, 'z')])),
         {'node': nodes(n, [(wd_valid, 'f'), (cwf, 'h'), (last, 'i')])}],
    ], ['A<->B t_ASC', 'C<->E t_CAC', 'F<->H t_DS', 'H<->I t_DH'],
       'read: memory to I/O, the DRAM drives the data and the peripheral takes it as n_dack_X rises; '
       'write: I/O to memory, the peripheral drives it and the DRAM latches it as CAS falls')

# tests/dma.s: channel 0 writes and channel 1 reads without wait states; channel 1 reads with 2 internal wait states
# (address 0x3...), channel 2 writes with 2 external ones (its device holds n_wait)
dma('dma_0ws', 'DMA cycles; no wait states', find(ED, dma_ev('1', 12), 'DMA read'), find(ED, dma_ev('0', 12), 'DMA write'), 0, 0)
dma('dma_ws', 'DMA cycles; read: 2 internal wait states; write: 2 external wait states',
    find(ED, lambda e, nx, pv: dma_ev('1', 20)(e, nx, pv) and e['dack'] == 1, 'DMA read with wait states'),
    find(ED, lambda e, nx, pv: dma_ev('0', 20)(e, nx, pv) and e['dack'] == 2, 'DMA write with wait states'), 2, 0)

# ---- bus-master grant and release: two windows joined by a gap
g = find(ED, lambda e, nx, pv: e['kind'] == 'master' and e['dack'] is not None, 'bus-master grant')
ch = g['dack']
G, E = g['start'], g['end']
assert all(v(D[k], 'rasa') == '1' for k in range(G - 4, G)) and v(D[G - 5], 'rasa') == '0', 'RAS not up 1 cycle before the grant'
drop = next(k for k in range(G, E) if v(D[k], 'drq', 3 - ch) == '0')     # active-high request (tests/dma.s)
w1, w2 = D[G - 12:G + 8], D[drop - 4:E + 8]
n1, n2 = len(w1) // 4, len(w2) // 4
def name_cycles(seg):
    names = []
    for c in range(len(seg) // 4):
        q = seg[4 * c:4 * c + 4]
        if v(q[0], 'busen') == '0': names.append('external')
        elif v(q[0], 'rasa') == '0':
            nxt = seg[4 * c + 4] if 4 * c + 4 < len(seg) else None
            first = c > 0 and v(seg[4 * c - 1], 'rasa') == '1'
            names.append('first' if first else 'precharge' if nxt is not None and v(nxt, 'rasa') == '1' else 'middle')
        else: names.append('idle')
    return names
c1, c2 = name_cycles(w1), name_cycles(w2)
z1 = {k for k, r in enumerate(w1) if v(r, 'busen') == '0'}
z2 = {k for k, r in enumerate(w2) if v(r, 'busen') == '0'}
two = lambda a, b: a + '|' + b
st = lambda nm, i=None: two(strobe(w1, nm, i, z1), strobe(w2, nm, i, z2))
ras2 = next(k for k in range(len(w2)) if k >= E - (drop - 4) and v(w2[k], 'rasa') + v(w2[k], 'nren') != '11')
a1 = segs(n1, [(0, 'x'), (1, 'col'), (12, 'z')], w1, 'addr')[0]
a2 = segs(n2, [(0, 'z'), (E - (drop - 4), 'x'), (ras2 - 1, 'row'), (ras2 + 1, 'col')], w2, 'addr')[0]
save('bus_master', 'Bus-master grant and release (active-high request)', [
    lane('clk', two(clk(n1), clk(n2))),
    {'name': 'cycle', 'wave': two(cycrow(c1)['wave'], cycrow(c2)['wave']), 'data': c1 + c2},
    lane('n_ras_a/b', st('rasa')), lane('n_nren', st('nren')), lane('n_cas_0', st('cas0')), lane('n_cas_1', st('cas1')),
    lane('a[10:0]', two(a1, a2), ['col', 'row', 'col']),
    lane('n_we', two(segs(n1, [(0, 'h'), (12, 'z')])[0], segs(n2, [(0, 'z'), (E - (drop - 4), 'h')])[0])),
    lane('d[7:0]', two(segs(n1, [(0, 'z')])[0], segs(n2, [(0, 'z')])[0])),
    lane('bus_en', two(strobe(w1, 'busen'), strobe(w2, 'busen'))),
    ['DMA', lane('drq_X', two(strobe(w1, 'drq', 3 - ch), strobe(w2, 'drq', 3 - ch))),
            lane('n_dack_X', two(strobe(w1, 'dack', 3 - ch), strobe(w2, 'dack', 3 - ch)))],
    {'node': two(nodes(n1, [(8, 'a'), (12, 'b')]), nodes(n2, [(4, 'c'), (E - (drop - 4), 'd')]))},
], ['A<->B strobes inactive for 1 cycle before the grant', 'C<->D drq_X dropped to release'],
   'z: the drivers are off (bus_en low); the master owns the bus between the two windows')
