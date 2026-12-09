Clocks and storage
==================

.. _impl_clocking-clocking:

Clocking
--------

The :code:`clk` pin carries twice the core clock's frequency: 16 MHz for the 8 MHz core (since 2026-12-03; before, the pin
was the 8 MHz core clock and the design used both of its edges). Its rising edges alternate between **E0**, where a
core cycle starts, and **E1**, its middle; its falling edges are the quarter points **Q1** and **Q3**. One flip-flop
(:code:`cells.ClockPhase`) tells E0 from E1 (which is which is set by its power-on value). With :code:`gated_clocks` (the
default, the 1.5 µm build) two clock gates (:code:`cells.ClockGate`, the instances :code:`gate_a`, :code:`gate_b` in :code:`BrewV1Top`) make
the core's clocks from the pin clock:

- :code:`clk_a`, its E0 pulses (high from E0 to Q1): every register of the core runs on its rising edge.
- :code:`clk_b`, its E1 pulses (high from E1 to Q3): it replaces the falling edge of an 8 MHz clock. Every latch (register
  file, fetch queue, configuration registers, :code:`ll_addr`) is open while it is high: the last gate of each latch
  enable is a library AND2 with :code:`clk_b` on one input (:code:`cells.LatchEnable`), which holds the enable closed while
  :code:`clk_b` is low whatever the decode does. An enable comes from :code:`clk_a` registers and settles before E1 (an OpenSTA
  clock-gating check), and the latch's data comes from :code:`clk_a` registers too: it changes only after the next E0, a
  quarter cycle after the latch closed at Q3. With the 8 MHz clock the latches were open for the whole low phase and
  closed at the edge where their data changed, so each needed a falling-edge copy of its data (40 flip-flops); with
  the window closing at Q3 none is needed.
- The bus interface also uses the pin clock itself, for the pin timing (see :doc:`Bus interface <impl_bus>`).

.. diagram: clocks_pdk15 (drawn by hand, not generated)

.. wavedrom::

   {"signal": [
     {"name": "clk (pin, 16 MHz)", "wave": "l.h.l.h.l.h.l.h.l.h."},
     {"name": "edge", "wave": "=.=.=.=.=.=.=.=.=.=.", "data": ["Q3", "E0", "Q1", "E1", "Q3", "E0", "Q1", "E1", "Q3", "E0"]},
     {"name": "core cycle", "wave": "x.=.......=.......=.", "data": ["cycle n", "cycle n+1", "n+2"]},
     {"name": "phase (ClockPhase)", "wave": "0.1...0...1...0...1."},
     {},
     {"name": "clk_a (gate_a: clk & ~phase)", "wave": "0.1.0.....1.0.....1."},
     {"name": "clk_b (gate_b: clk & phase)", "wave": "0.....1.0.....1.0..."},
     {},
     {"name": "registers (clk_a rising)", "wave": "x.=.......=.......=.", "data": ["state of cycle n", "cycle n+1", "n+2"]},
     {"name": "latch windows (clk_b high)", "wave": "x.....=.x.....=.x...", "data": ["open", "open"]}
   ],
    "head": {"text": "Clocks of the 1.5 um build (gated_clocks, the default)"},
    "foot": {"text": "each edge label sits at the start of the quarter cycle that edge begins; a latch's data and enable come from clk_a registers, so they are stable while it is open"},
    "config": {"hscale": 2}
   }

Without gated clocks (FPGA builds: :code:`gated_clocks 0`, which needs the latch structures and clock gating off) every
register runs on the pin clock, the core's with a clock enable in the E0 cycles (:code:`clk_en`, which FPGAs have in every
flip-flop): every module has a :code:`clk_en` port, which Silicon's registers bind to automatically (registers with an enable
of their own AND it in; :code:`cells.EnFSM` passes it to the FSMs, whose enable port Silicon's registers don't bind to).
Silicon's synchronous resets take priority over the clock enable, so the core's reset is the synchronizer's output
ANDed with :code:`clk_en` (a reset held through a cycle would otherwise also act at its E1 edge, half a cycle early). In the
1.5 µm build :code:`clk_en` is 1.

.. diagram: clocks_fpga (drawn by hand, not generated)

.. wavedrom::

   {"signal": [
     {"name": "clk (pin, 16 MHz)", "wave": "l.h.l.h.l.h.l.h.l.h."},
     {"name": "edge", "wave": "=.=.=.=.=.=.=.=.=.=.", "data": ["Q3", "E0", "Q1", "E1", "Q3", "E0", "Q1", "E1", "Q3", "E0"]},
     {"name": "core cycle", "wave": "x.=.......=.......=.", "data": ["cycle n", "cycle n+1", "n+2"]},
     {"name": "phase (ClockPhase)", "wave": "0.1...0...1...0...1."},
     {"name": "clk_en (~phase)", "wave": "1.0...1...0...1...0."},
     {},
     {"name": "core registers (clk rising, clk_en)", "wave": "x.=.......=.......=.", "data": ["state of cycle n", "cycle n+1", "n+2"]},
     {"name": "bus interface E1 registers", "wave": "x.....=.......=.....", "data": ["loaded at E1", "loaded at E1"]}
   ],
    "head": {"text": "Clocks of the FPGA build (gated_clocks 0)"},
    "foot": {"text": "one clock, the pin clock; clk_en is high in the pin-clock cycle before each E0, so the core's registers load only at E0; no latches"},
    "config": {"hscale": 2}
   }

Static timing (:code:`scripts/ristretto.sdc`): the pin clock is created on :code:`clk` (62.5 ns), :code:`clk_a` and :code:`clk_b` are
generated clocks at the gates' AND cells (edges 1 2 5 and 3 4 7 of the pin clock), and all clocks are propagated, in
the setup runs too. Yosys builds no clock tree, so :code:`scripts/synth15.sh` adds one to the netlist before timing it
(:code:`CTS=1` of :code:`pdk_15/scripts/synth15.sh`, :code:`pdk_15/scripts/clock_tree.py`): every net driving more than 16 clock pins
(flip-flop clocks, latch enables) and :code:`clk_b` (gate_b's output, which mostly drives the latch enable ANDs) gets a
balanced buffer tree, at most 16 loads per buffer, each buffer the smallest whose maximum load is four times its
load under the large wire load. 110 buffers (0.28 mm²): :code:`clk_a` 312 loads, 2 levels and 22 buffers; the pin clock,
:code:`clk_b`, the 32-latch register-file and DMA enables and the clock-gated groups over 16 bits one level each. Until
2026-12-04 the gates drove their whole domain themselves and STA assigned their clock arc a 2.5 ns delay and 1 ns slew
in place of a tree, but OpenSTA still added the net's load after the arc (:code:`clk_a` reached its flip-flops 8.7 ns after
:code:`clk` at the typical corner, against ~3-4 ns through the tree). With the trees and the bus interface's gating, on
pdk_15's corrected library (nrd/nrs on every transistor, 2026-12-04: the strong cells were too weak before): 28.35 mm²
/ 86,979 transistors typical, 28.41 mm² / 87,020 slow (27.45 / 86,393 and 28.15 / 87,464 on the old library: ABC,
which has no delay target in this flow, upsizes more with stronger cells), setup slack at the slow corner and large
wire load 9.8 ns (the worst path over all path groups; 7.4 ns before the library fix), hold +1.5 / +2.1 ns; the DRAM pin timing moved by under 1 ns. Clock propagation stops at every clock gate's latch output (its enable is no clock: otherwise OpenSTA takes
the path through the latch and the AND's enable input as the gated clock's latest arrival, ~25 ns late at the slow
corner). The latch enable check runs with the three clock nets (:code:`clk`, :code:`clk_a`, :code:`clk_b`;
:code:`pdk_15/scripts/check_latch_enables.py` takes several).

Result at the change (typical / slow corner, against the last 8 MHz build; before the clock trees): 670 → 630 flip-flops, 928 → 930 latches (the two gates'),
27.81 → 27.51 mm² and 87,895 → 86,685 transistors typical, 28.60 → 27.97 mm² and 88,727 → 87,277 slow; setup met at
both corners and every wire load (core min. period 88.7 / 114.8 ns, large wire load), hold +1.7 / +2.2 ns with
propagated clocks; every program runs the same cycles. A first version divided the pin clock by two
(an 8 MHz core clock with an exact duty cycle, the core unchanged) and kept the copies; the gated clocks replaced it.

Configuration registers in latches
----------------------------------

The 274 bits written only by CSR writes are latches (:code:`csr_latches`, default on with the other 1.5 µm latch
structures; FPGA builds keep flip-flops): the four protection registers (72 bits), :code:`bus_if_cfg_reg` (13), each DMA
channel's limit and config (156) and the timer's limit and control (33). Not :code:`ecause`/:code:`eaddr` (written by
exceptions), the DMA address and timer count (counters) or the interrupt pending bits (set by events).

A CSR write's strobe comes from the decoder and settles at ~70 ns at the slow corner, too late for a latch enable,
which must settle before E1 (half a cycle). So **CSR writes are two-phase**, like an APB access (in every build, so
that both configurations run the same cycles): the decode cycle (setup), then one cycle in the execute stage's
:code:`csrw` state (access), the instruction held at the head of the queue. In the access cycle the write strobes come from
the state register and the held instruction's CSR address and settle early; each register's latch (:code:`cells.CfgLatch`,
explicit :code:`lant1v0x05` cells named :code:`u_cfg`) opens from E1 to Q3 through a :code:`LatchEnable`, with the write data
straight from the register file's read port (:code:`$rB`), stable through the cycle and changing only well after it, when
the instruction leaves the queue (hold is checked). Reset: the latches are open during reset while the execute
stage reads register index 15, which is 0, as write data (the documented reset values); the refresh divider's bit 7
(reset value 0x80) is ORed with the reset (a :code:`clk_a` register, steady through the window). A CSR write costs one more execute cycle (none in the
benchmark kernels; :code:`tests/system.s`, with four, runs the same 598 cycles: it is fetch-bound, and the extra cycle
hides behind fetch).

Timing: a written value appears in the middle of the access cycle, so readers that may use it in that cycle are
timed from the latch's opening (:code:`scripts/ristretto.sdc` leaves :code:`*u_cfg` out of the register file's two-cycle
exception): the bus interface's configuration (bank size, refresh) and the timer meet that. Two groups get a
two-cycle exception, each backed by the RTL: the protection registers (written only in SCHEDULER mode, read only by
TASK-mode translation, which can't start before the cycle after the access) and the DMA controller's limit and config
(during the access cycle of such a write the controller starts no transfer and holds a running bus-master grant, so
no bus state depends on the half-updated latch; its own request-history registers can take a mid-cycle value only
for the channel being written, which a config write deactivates and the activating address write resets). Without
the freeze the DMA paths failed by up to 29 ns at the slow corner. The same invariants cover hold into latch enables
(the latches open at E1, inside the window of the enables they feed): from the data latches (a word written in a
window is used from the next cycle on) and from the protection registers (the fetch queue's AV flag), both excepted.

Area (typical, default build): 27.62 → 26.46 mm², 87,964 → 84,132 transistors (slow 28.29 → 27.22 mm², 89,081 →
85,290); 272 flip-flops became 261 latches (the configuration latches don't need per-register clock gates any more:
one :code:`LatchEnable` each instead).

Clock-gated registers
---------------------

Registers that load in some cycles and hold their value otherwise need a hold multiplexer in front of every
flip-flop (about 2,600-2,950 µm² a bit on the 1.5 µm library). In CsrUnit (the protection registers, :code:`ecause`,
:code:`eaddr`) and MemUnit (:code:`maddr`, :code:`mdata`) they are clocked through a clock gate instead (:code:`clock_gating=True`, the default): :code:`cells.ClockGate`, an inverter, a :code:`lant1`
latch open while the clock is low and an :code:`an2` (:code:`gclk = clk & en_l`), so the enable only has to settle by the rising
edge and the gated clock can't glitch. :code:`cells.ClockEnable` stands for one enable shared by registers:
:code:`ce = ClockEnable(clk=clk, rst=rst, en=en, gating=gating)`, then :code:`q <<= ce.reg(d)` per register; the gate is made once, at the first
:code:`reg()`, and sharing is explicit (two objects make two gates). The gate's enable includes the reset, since Silicon's
registers reset synchronously. With :code:`clock_gating=False`, :code:`reg()` is an ordinary register with a clock enable.
When introduced (246 bits behind 10 gates, before the copy registers went): about 0.73 mm² of multiplexers saved,
the gates cost 0.07 mm² (core 23.33 → 22.33 mm² typical, 23.81 → 23.02 slow). The gated flip-flops see the clock
~2.2 ns late, which tightens hold on paths into them from ungated flip-flops (worst +1.4 ns typical).
The bus interface's request registers followed on 2026-12-04 (:code:`BusIf(gating=)`): those loaded at the start of a bus
cycle (row, bank, wait states, access kind, DMA channel and tc: 22 bits, reset by :code:`brst`) and at each accepted beat
(column, byte enables, write data: 29 bits, reset by :code:`drst`) behind one gate each, the read registers :code:`din_low` and
:code:`nr_din_high` (8 bits each) behind gates on the pin clock (see "Read path"), and :code:`rsp_data` (16 bits) on :code:`clk_b`
(it loaded at every E1): about 0.22 mm² saved (typical). Left with multiplexers: groups of 1-2 bits (:code:`owner`, :code:`rnw`,
:code:`drive_data`), where a gate costs more than it saves.

:code:`ce.latch(d)` makes a latch instead (:code:`load_latches=True`, the default; otherwise it is :code:`reg()`): open from E1 to Q3 of
the cycles the enable is 1, through one shared :code:`LatchEnable` cell. That only suits a register that no logic reads in
the cycle it is written and whose enable settles before E1 (half a cycle; the :code:`LatchEnable`'s clock-gating check). Most load enables come from the decoder and settle at ~70 ns at the
slow corner (CSR writes 69.5, exceptions 71.4, a memory instruction starting 71.2), too late; :code:`ll_addr`'s (the
:code:`memll` load completing) settles at 18 ns, so :code:`ll_addr` is a latch (30 bits, ~0.09 mm²). Its data comes from :code:`maddr`;
hold at the latches' data pins is at least +6.2 ns.

Timing constraints (:code:`scripts/ristretto.sdc`): paths from the data latches (register file, fetch queue, :code:`ll_addr`) are
two-cycle paths (a latch's new value is first used in the next cycle), but not paths from the clock gates' own
latches (:code:`*u_latch`), whose output must settle at the gate's AND while its clock is low.
