Bus cycle timing
================

The diagrams show each kind of bus cycle as the test system's simulation produced it (the strobes, address, write
data and :code:`n_wait` from its pin log; read data drawn where it is sampled). :code:`rtl/ristretto/doc/timing/extract.sh` regenerates them: it
builds the test system with its pin log, runs :code:`rtl/ristretto/doc/timing/cycles.s` and :code:`rtl/ristretto/tests/dma.s`, finds each example in the logs
(:code:`rtl/ristretto/doc/timing/gen.py`) and writes their WaveDrom sources, which this page and :doc:`DMA <dma>` hold inline
(each in a :code:`wavedrom` directive after a :code:`.. diagram: NAME` comment). :code:`clk` is the pin clock: its rising edges
alternate between E0, where a core cycle starts, and E1, the middle; its falling edges are the quarter points Q1 and
Q3. The :code:`cycle` row names the bus interface state of each core cycle. The timing names are those of the DRAM data
sheets, as the implementation's :doc:`bus interface <impl_bus>` uses them; it gives the values the netlist allows. In core cycles:

- **Row address** (DRAM and non-DRAM): on the pins from Q3 before RAS or :code:`n_nren` falls (E0) to Q1 after it: t_ASR
  and t_RAH a quarter cycle each.
- **Column address**: at Q1, a quarter before :code:`n_cas_0` falls at E1 (t_ASC); it changes at the next Q1, a quarter after
  :code:`n_cas_1` fell at E0 (t_CAH). In a non-DRAM cycle the column comes at Q1 of the row cycle and CAS falls at the next
  E0.
- **DRAM read data** is sampled where its CAS rises: the low byte at E0 (half a cycle after :code:`n_cas_0` fell: t_CAC),
  the high byte at E1. t_AA runs from the column (Q1) to that edge, t_RAC from RAS falling to the first low-byte
  sample, a cycle. The DRAM needs no data hold after CAS rises (t_OFF 0).
- **DRAM write data**: the low byte at Q1, the high byte at Q3, each a quarter before its CAS falls (t_DS) and held a
  quarter after (t_DH). :code:`n_we` falls with RAS.
- **Non-DRAM read data** is sampled at the E0 where its CAS rises.

.. diagram: dram_burst_read

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "first", "middle", "middle", "middle", "precharge", "idle"]},
     {"name": "n_ras_a/b", "wave": "h.......l.......................................h......."},
     {"name": "n_nren", "wave": "h......................................................."},
     {"name": "n_cas_0", "wave": "h...........l...h...l...h...l...h...l...h..............."},
     {"name": "n_cas_1", "wave": "h...............l...h...l...h...l...h...l...h..........."},
     {"name": "a[10:0]", "wave": "x.....=...=.......=.......=.......=...................x.", "data": ["row", "col 0", "col 1", "col 2", "col 3"]},
     {"node": "......B.C.D.G...I.J....................................."},
     {"name": "n_we", "wave": "x.......h..............................................."},
     {"name": "d[7:0]", "wave": "x..............=.x.=.x.=.x.=.x.=.x.=.x.=.x.=.x..........", "data": ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7"]},
     {"node": "........M.......N......................................."},
     {"node": "..........O.....P......................................."},
     {"node": "............Q...KL......................................"}
    ],
    "edge": ["B<->C t_ASR", "C<->D t_RAH", "D<->G t_ASC", "I<->J t_CAH", "K<->L t_OFF", "M<->N t_RAC", "O<->P t_AA", "Q<->K t_CAC"],
    "head": {"text": "8-byte DRAM burst read (a fetch burst)"},
    "config": {"hscale": 1}
   }

.. diagram: dram_burst_write

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......", "data": ["idle", "first", "middle", "precharge", "idle"]},
     {"name": "n_ras_a/b", "wave": "h.......l.......................h......."},
     {"name": "n_nren", "wave": "h......................................."},
     {"name": "n_cas_0", "wave": "h...........l...h...l...h..............."},
     {"name": "n_cas_1", "wave": "h...............l...h...l...h..........."},
     {"name": "a[10:0]", "wave": "x.....=...=.......=...................x.", "data": ["row", "col 0", "col 1"]},
     {"name": "n_we", "wave": "x.......l..............................."},
     {"name": "d[7:0]", "wave": "z.......x.=...=...=...=...x.............", "data": ["w0", "w1", "w2", "w3"]},
     {"node": "..........A.C.D.F.G....................."}
    ],
    "edge": ["A<->C t_DS", "C<->D t_DH", "D<->F t_DS", "F<->G t_DH"],
    "head": {"text": "4-byte DRAM burst write (a 32-bit store)"},
    "config": {"hscale": 1},
    "foot": {"text": "the data bus stays driven, with no meaning, until the next cycle starts"}
   }

Writes come from stores, so a write burst has at most two beats (four bytes); read bursts are fetches, up to a
512-byte page.

.. diagram: dram_single

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "first", "precharge", "idle", "first", "precharge", "idle"]},
     {"name": "n_ras_a/b", "wave": "h.......l...............h.......l...............h......."},
     {"node": "........................A.......B......................."},
     {"name": "n_nren", "wave": "h......................................................."},
     {"name": "n_cas_0", "wave": "h...........l...h...................l...h..............."},
     {"name": "n_cas_1", "wave": "h...............l...h...................l...h..........."},
     {"name": "a[10:0]", "wave": "x.....=...=...................=...=...................x.", "data": ["row 0", "col 0", "row 1", "col 1"]},
     ["read", {"name": "n_we", "wave": "x.......h..............................................."}, {"name": "d[7:0]", "wave": "x..............=.x.=.x.................=.x.=.x..........", "data": ["r0", "r1", "r2", "r3"]}],
     ["write", {"name": "n_we", "wave": "x.......l..............................................."}, {"name": "d[7:0]", "wave": "z.......x.=...=...x...............=...=...x.............", "data": ["w0", "w1", "w2", "w3"]}]
    ],
    "edge": ["A<->B RAS precharge: 1 cycle"],
    "head": {"text": "Two back-to-back 2-byte DRAM cycles"},
    "config": {"hscale": 1}
   }

Between two DRAM cycles RAS is high for at least one core cycle (precharge).

.. diagram: dram_refresh

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......", "data": ["idle", "refresh", "idle"]},
     {"name": "n_ras_a", "wave": "h.......l.......h......."},
     {"name": "n_ras_b", "wave": "h.......l.......h......."},
     {"name": "n_nren", "wave": "h......................."},
     {"name": "n_cas_0", "wave": "h......................."},
     {"name": "n_cas_1", "wave": "h......................."},
     {"name": "a[10:0]", "wave": "x.....=...x.............", "data": ["row"]},
     {"node": "......A.B.D............."},
     {"name": "n_we", "wave": "x......................."},
     {"name": "d[7:0]", "wave": "x......................."}
    ],
    "edge": ["A<->B t_ASR", "B<->D t_RAH"],
    "head": {"text": "DRAM refresh cycle"},
    "config": {"hscale": 1}
   }

Refresh cycles assert both :code:`n_ras_a` and :code:`n_ras_b` at once; other cycles assert one of them.

.. diagram: nram_16bit

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "nr_first", "nr_wait", "nr_dual", "nr_dual_first", "nr_dual_wait", "nr_last", "idle"]},
     {"name": "n_ras_a/b", "wave": "h..............................................................."},
     {"name": "n_nren", "wave": "h.......l...............h.......l...............h..............."},
     {"name": "n_cas_0", "wave": "h...............l.......h......................................."},
     {"name": "n_cas_1", "wave": "h.......................................l.......h..............."},
     {"name": "a[10:0]", "wave": "x.....=...=...................=...=...........................x.", "data": ["row", "col", "row", "col"]},
     {"node": "......A.B.D....................................................."},
     ["read", {"name": "n_we", "wave": "x.......h......................................................."}, {"name": "d[7:0]", "wave": "x......................=.x.....................=.x..............", "data": ["r0", "r1"]}, {"name": "n_wait", "wave": "x.....................h..x....................h..x.............."}],
     ["write", {"name": "n_we", "wave": "x.......l......................................................."}, {"name": "d[7:0]", "wave": "z.......x.=.......................=.......................x.....", "data": ["w0", "w1"]}, {"name": "n_wait", "wave": "x.....................h..x....................h..x.............."}]
    ],
    "edge": ["A<->B t_ASR", "B<->D t_RAH"],
    "head": {"text": "16-bit non-DRAM access (even, then odd byte); no wait states"},
    "config": {"hscale": 1},
    "foot": {"text": "after nr_last the write data stays until Q1, the address until the next row, n_we until the next cycle starts"}
   }

A 16-bit non-DRAM access is two 8-bit cycles, the even byte (:code:`n_cas_0`) first, with a row phase each.

.. diagram: nram_2ws

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "nr_first", "nr_wait", "nr_wait", "nr_wait", "nr_last", "idle"]},
     {"name": "n_ras_a/b", "wave": "h......................................................."},
     {"name": "n_nren", "wave": "h.......l...............................h..............."},
     {"name": "n_cas_0/1", "wave": "h...............l.......................h..............."},
     {"name": "a[10:0]", "wave": "x.....=...=...........................................x.", "data": ["row", "col"]},
     ["read", {"name": "n_we", "wave": "x.......h..............................................."}, {"name": "d[7:0]", "wave": "x......................................=.x..............", "data": ["r"]}, {"name": "n_wait", "wave": "x.....................................h..x.............."}],
     ["write", {"name": "n_we", "wave": "x.......l..............................................."}, {"name": "d[7:0]", "wave": "z.......x.=.......................................x.....", "data": ["w"]}, {"name": "n_wait", "wave": "x.....................................h..x.............."}]
    ],
    "edge": [],
    "head": {"text": "Non-DRAM cycle; 2 internal wait states"},
    "config": {"hscale": 1}
   }

.. diagram: nram_1ws_1ext

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "nr_first", "nr_wait", "nr_wait", "nr_wait", "nr_last", "idle"]},
     {"name": "n_ras_a/b", "wave": "h......................................................."},
     {"name": "n_nren", "wave": "h.......l...............................h..............."},
     {"name": "n_cas_0/1", "wave": "h...............l.......................h..............."},
     {"name": "a[10:0]", "wave": "x.....=...=...........................................x.", "data": ["row", "col"]},
     ["read", {"name": "n_we", "wave": "x.......h..............................................."}, {"name": "d[7:0]", "wave": "x......................................=.x..............", "data": ["r"]}, {"name": "n_wait", "wave": "x.............................l..x....h..x.............."}],
     ["write", {"name": "n_we", "wave": "x.......l..............................................."}, {"name": "d[7:0]", "wave": "z.......x.=.......................................x.....", "data": ["w"]}, {"name": "n_wait", "wave": "x.............................l..x....h..x.............."}]
    ],
    "edge": [],
    "head": {"text": "Non-DRAM cycle; 1 internal, 1 external wait state"},
    "config": {"hscale": 1}
   }

The external wait state came from a test-bench device holding :code:`n_wait` low across the E0 at which it is first
sampled.
