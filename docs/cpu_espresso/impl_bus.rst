Bus interface, DMA, refresh and timer: implementation
=====================================================

.. _impl_bus-bus-interface:

Bus interface
-------------

The Anachron memory interface (:doc:`Memory interface <memory>`, :doc:`Bus interface <bus_interface>`): DRAM page-mode bursts with two
beats a cycle, two banks with the size and swap settings of :code:`bus_if_cfg_reg`, RAS-only refresh (see :ref:`Refresh <impl_bus-refresh>`),
non-DRAM cycles (8-bit, internal wait states from address bits 31..28 plus :code:`n_wait`), DMA cycles and bus-master
grants (see :ref:`DMA <impl_bus-dma>`). Requesters in priority order: refresh, DMA, data, fetch.

The state machine has one state per bus cycle phase (DRAM first/middle beats, precharge, refresh, non-DRAM first,
wait and dual-byte states, DMA first/wait/last, external master), returning to idle between requests. A design with
fewer states could save some of its area; not done yet.

**Pin timing** (:code:`rtl/bus_if.py`, "Pin timing"). Diagrams of every kind of bus cycle are in :doc:`Bus cycle timing <external_bus_timing>`. The strobes change at E0 and E1, the column address and the write
data at Q1 and Q3, a quarter cycle (31 ns) from every strobe edge:

- :code:`n_cas_0` is low from E1 to the next E0, :code:`n_cas_1` from that E0 to E1, as with the 8 MHz clock. Each is a pin-clock
  flip-flop (the DRAM window, loaded from :code:`win_a_*`) ANDed with the non-DRAM strobe (a :code:`clk_a` flip-flop: its inputs
  include the memory unit's late request, a full-cycle path that a pin-clock register loaded at E0 would make a
  half-cycle one) in an explicit cell (:code:`cells.CasGate`).
- The column address comes at Q1 of its column cycle (:code:`col_q`, a falling-edge register on the pin clock): a quarter
  before CAS0 falls (E1), a quarter after the previous beat's CAS1 fell (E0). The row, from Q3 of the cycle before a
  row-phase cycle until Q1 of the row-phase cycle (:code:`row_early`, :code:`row_shown`): a quarter cycle of setup and of hold
  around RAS or :code:`n_nren` falling at E0 (see "Row address setup").
- Write data: the low byte at Q1 (CAS0 falls at E1), the high byte at Q3 (CAS1 falls at E0), from one falling-edge
  register. A 16-bit non-DRAM write's byte selection comes from state registers only (it used the combinational
  next-cycle strobe, which depends on :code:`n_wait` and the reset and is too slow for the quarter cycle to Q1).
- Read data is sampled where its CAS rises: the low byte at E0 (:code:`din_low`, behind a clock gate on the pin clock), the
  high byte at E1 (:code:`rsp_data`, on :code:`clk_b`).

With the 8 MHz clock the column address and the write data changed at the edge on which their CAS fell (no clock
edge falls between the two CAS pulses of a double-pumped bus), and three delay cells in front of each CAS fall
(:code:`cells.DramCas`, removed) bought a few ns of t_ASC and t_DS at the cost of t_CAC.

:code:`scripts/ristretto_io.sdc` and :code:`scripts/io_timing.sh SYNTH_DIR [LIB] [WIRE_LOAD]` (run by :code:`synth15.sh`): the CAS pins
are generated clocks of the pin clock's rising edges (the non-DRAM strobe's input of :code:`CasGate` disabled in them); read
data is constrained from CAS falling, the address and write data against it (setup and hold), t_AA and t_RAC through
a measured core input delay. :code:`io_timing.sh` prints the largest DRAM parameters the netlist allows, at the core's pins
(pad and board delays are SDC parameters), each the worst over the capturing clocks' path groups (until 2026-12-04 it
took the first group OpenSTA printed, which overstated t_RAC: 116.5 / 115.7 ns reported, 109.8 / 105.9 real). Large
wire load, typical / slow corner, with the clock trees, before them (corrected), and the last 8 MHz build (3 delay
cells; slow corner):

.. list-table::
   :header-rows: 1

   * -
     - 16 MHz, clock trees
     - 16 MHz, assigned clock delay
     - 8 MHz, 3 delay cells (slow)
   * - t_CAC <=
     - 58.0 / 56.2
     - 56.2 / 54.2
     - 42.4
   * - t_AA <=
     - 82.0 / 79.0
     - 82.0 / 79.0
     - 51.7
   * - t_RAC <=
     - 115.9 / 114.1
     - 109.8 / 105.9
     - 118.4
   * - t_OFF >=
     - -2.2 / -3.2
     - -4.7 / -6.3
     -
   * - t_ASC <=
     - 25.9 / 23.9
     - 25.9 / 23.9
     - 8.1
   * - t_CAH <=
     - 32.1 / 32.4
     - 32.1 / 32.4
     - 50.5
   * - t_DS <=
     - 31.7 / 31.9
     - 31.7 / 31.9
     - 9.4
   * - t_DH <=
     - 30.8 / 30.6
     - 30.8 / 30.6
     - not checked

(ns; t_ASC to t_DH are the largest the DRAM may require.) The quarter-cycle margins assume a 50% duty cycle of the pin
clock (40/60 takes ~6 ns off them); the core itself no longer depends on any duty cycle.

**DRAM margins with pads** (2026-12-04). The numbers above are at the core's pins. :code:`scripts/dram_margins.sh SYNTH_DIR
[CORNER] [CONFIG] [FN]` adds estimated pad and board delays: pdk_15's :code:`scripts/pad_delays.py` simulates an output pad
(four tapered inverters ending in an n FN / p 2·FN µm stage, default 400, a 24 mA-class driver of the period; 2 pF of
pad, 8 nH of package, 10 nH of trace) into the DRAM load, and an input pad (ESD and a receiver, 1.1 / 1.4 ns), and
:code:`io_timing.sh` times the netlist with them. Delays are to the DRAM pin crossing its TTL thresholds: the earliest
(rising through 0.8 V, falling through 2.4 V) for hold-type checks, the latest for setup-type ones, each signal group
separately (:code:`ristretto_io.sdc` takes :code:`ristretto_cas_fall_min/_max`, :code:`_cas_rise_min`, :code:`_ras_fall_max`, :code:`_addr_min/_max`,
:code:`_dout_min/_max`, :code:`_pad_in`; the old :code:`ristretto_pad_out` / :code:`_addr_skew` remain as their defaults). No output rings
across a threshold. Not modelled: ground bounce of simultaneously switching outputs, transmission-line effects of
long traces, the board's own skews.

Loads (pF) for 256-kbit parts (KM41256-class input capacitance: address and data in 5, RAS/CAS/WE 8, data out 7)
plus traces: **worst**, two banks of 16 × 1-bit chips: CAS of a byte lane 143 (16 chips), RAS 143, address 180
(32 chips), a data bit 34; **light**, two banks of 4 × 4-bit chips: 42, 42, 55, 24. Pad delays (worst, 400 µm, slow
corner): CAS falling 8.7-13.8 ns, rising from 5.8 ns, address 6.5-16.5 ns, data out 4.0-6.0 ns. The largest DRAM
parameters Ristretto allows at the DRAM's pins (large wire load; ns; pdk_15 library with nrd/nrs):

.. list-table::
   :header-rows: 1

   * -
     - worst, 400 µm (tt / ss)
     - light, 400 µm (tt / ss)
     - worst, 200 µm (ss)
     - at the core's pins (tt / ss)
   * - t_CAC <=
     - 45.5 / **40.5**
     - 51.3 / **47.8**
     - 29.8
     - 57.5 / 55.6
   * - t_RAC <=
     - 104.4 / 99.4
     - 110.2 / 106.7
     - 88.8
     - 116.4 / 114.6
   * - t_CAH <=
     - 25.8 / 25.1
     - 30.2 / 30.1
     - 20.5
     - 32.1 / 32.4
   * - t_DH <=
     - 23.0 / 20.8
     - 28.6 / 27.9
     - 12.9
     - 30.8 / 30.6
   * - t_ASC <=
     - 20.2 / 16.3
     - 24.2 / 21.6
     - 9.5
     - 26.0 / 24.0
   * - t_DS <=
     - 34.3 / 34.6
     - 31.7 / 31.7
     - 35.6
     - 31.7 / 31.9
   * - t_OFF >=
     - -7.6 / -10.3
     - -6.5 / -8.6
     - -15.8
     - -2.2 / -3.2

Against typical page-mode 256-kbit parts (from memory of KM41256-class datasheets, to be checked against real ones:
t_CAC 40 / 50 / 60 / 75 ns and t_RAC 80 / 100 / 120 / 150 ns for -80 / -10 / -12 / -15, t_CAH and t_DH about
15 / 20 / 25 / 30 ns; t_ASC, t_DS and t_OFF min 0) at 8 MHz: in the worst configuration only -80 parts fit (t_CAC
40 against 40.5); -10 parts miss t_CAC by 9.5 ns and t_RAC by 0.6 ns. In the light one -10 parts miss t_CAC by 2.2 ns.
t_CAC is the limit: CAS is low for half a cycle and the data is sampled where it rises, so the CAS output pad, the
input pad and ~7 ns in the core all come out of 62.5 ns; t_RAC has a whole cycle. Scaling the half cycle, -10 parts
need about 6.9 MHz in the worst configuration and 7.7 MHz in the light one (-12: 6.1 MHz worst). Ways to win t_CAC
back, none taken yet: sample the read data a few ns after the core's CAS edge (the data stays valid at the core's
pins until the CAS rise reaches the DRAM plus t_OFF plus the input pad: the t_OFF margin is -10 ns at the slow
corner, so a capture clock delayed by 5-8 ns would be safe and gain that much); buffer the address and strobes on the
board (as large DRAM arrays did; about the light configuration's numbers, minus the buffer's delay); or stronger pads.

**Row address setup** (2026-12-08). Until this change the row came with its strobe: the address multiplexer switched
to the row at the E0 where RAS (or :code:`n_nren`) fell, both from :code:`clk_a` flip-flops, so t_ASR was about 0 at the core's
pins (the address a flip-flop and a multiplexer late against RAS's flip-flop and inverter) and negative at the DRAM,
where the heavily loaded address net arrives up to ~8 ns after RAS at the slow corner; 256-kbit parts want t_ASR >= 0.
Nothing checked it (:code:`ristretto_io.sdc` had no row-address checks), and the test benches' DRAM models latched the row
5-10 ns after RAS fell, so it couldn't show. Now:

- A falling-edge register on the pin clock takes, at Q3, the row of the cycle that will start at the next E0
  (:code:`row_early`: in idle the arbitration winner's, before the second byte of a 16-bit non-DRAM access the access's),
  with :code:`row_shown` set if a row-phase cycle follows; the pins show it from Q3 to Q1 of the row-phase cycle. The
  column timing is unchanged.
- At Q3 the winner's request may not have settled yet (it settles by the end of the cycle). A cycle starts from idle
  only if the row shown is the one it uses: :code:`row_gate` compares :code:`row_early` with each requester's row, taken
  straight from its own address in parallel with the arbitration (the owner then selects one of four bits; comparing
  behind the owner's multiplexers cost 5.5 ns of slack at the slow corner). A request that came or changed after Q3
  waits one cycle. In every test the requests had settled by Q3: every program runs in the same cycles as before.
- STA: paths into :code:`row_early` / :code:`row_shown` have until Q3 (:code:`ristretto.sdc`: multicycle 2 on the pin clock's falling
  edges; :code:`row_early` loads only at Q3, :code:`row_shown` a constant at Q1). spltbus_cfg's latches joined the two-cycle
  configuration latches (their path into the arbitration exceeded half a cycle). :code:`ristretto_io.sdc` checks the row
  against RAS and :code:`n_nren` in a second analysis (:code:`ristretto_row_pass`, run by :code:`io_timing.sh`: RAS and :code:`n_nren` as
  clocks falling at E0); :code:`pad_delays.py` adds RAS's earliest fall and an :code:`n_nren` load (25 pF: the board's row latch,
  the decoder).
- Every test bench now stops on a row-address setup violation (the address pins changed less than 15 ns, three
  quarters of the bench's quarter cycle, before RAS or :code:`n_nren` fell; :code:`tb/gen_system.py`), and the VRAM model, the
  non-DRAM decoder's row latch and the register-window decode latch the row at the strobe's edge. The old RTL fails
  that check at its first DRAM cycle.

.. list-table::
   :header-rows: 1

   * -
     - at the core's pins (tt / ss)
     - worst configuration, 400 µm pads (tt / ss)
   * - t_ASR <= (RAS)
     - 30.7 / 30.3
     - 24.9 / 22.6
   * - t_ASR <= (:code:`n_nren`, board latch)
     - 30.3 / 29.8
     - 20.6 / 17.7
   * - t_RAH <= (RAS)
     - 29.6 / 29.1
     - 23.4 / 21.8
   * - t_RAH <= (:code:`n_nren`)
     - 30.0 / 29.6
     - 30.6 / 30.7

Synthesis: setup at the slow corner and large wire load +8.3 ns (worst flip-flop or gate path; +9.4 before), typical
+14.6 ns; hold +1.55 / +2.12 ns; 29.50 mm² / 89,974 transistors typical, 29.73 mm² / 89,964 slow (flat synthesis,
±0.5 mm² run to run).

**Read path.** A DRAM beat's low byte is sampled at the end of its column cycle C (:code:`din_low`, E0), the high byte in
the middle of C+1 (CAS1 falls at the start of C+1). The response register :code:`rsp_data` is loaded at E1 of C+1 (on
:code:`clk_b`; FPGA builds: the pin clock with an enable), from :code:`din_low` and the high-byte pins directly (non-DRAM beats: from :code:`din_low` and :code:`nr_din_high`, both
loaded by the end of C), and the response is valid in C+1. Its consumers:

- the fetch queue's latches, open from E1 to Q3 of C+1: the data arrives as they open and stays until E1 of C+2;
  a fetched word can be decoded in C+2;
- the memory unit: load data into the register file's write register, :code:`mdata` (first half of a 32-bit load) and the
  PC (memory-indirect jumps) at the end of C+1, half-cycle paths. It changes only at E1, so :code:`clk_a` never samples it
  at the edge it changes.

:code:`din_low` and :code:`nr_din_high` are behind clock gates on the pin clock (enabled at E0), not on :code:`clk_a`: the DRAM holds
the data only until its CAS has risen (t_OFF may be 0), and a gate on :code:`clk_a` sits behind :code:`clk_a`'s tree, two levels
deeper than the CAS pins' clock: there the core needed the data 0.7 ns after CAS rose (typical).
The beat's byte enables are held in a register (:code:`rsp_be`) for C+1, where :code:`byte_en` already shows the next beat's.
Before (2026-12-01) the response was a rising-edge register loaded at the end of C+1 and valid in C+2, and the queue
kept a falling-edge copy of it: every read was a cycle longer, and 24 more flip-flops. The change saves a cycle on
every refill after a taken branch or exception and on every load: opt kernels (-O2) -5.8% cycles (geometric mean;
-2.1 to -9.0% each), random programs -1.35%. Faster fetch makes loads and stores reach execute earlier, so they cut
the running burst earlier; the burst rule under Fetch (4 words) keeps that from leaving the next instruction
incomplete (without it :code:`sort_insertion` ran 16% slower).

**Glitch-free strobes and reset.** RAS, :code:`n_nren` and :code:`n_we` come straight from flip-flops; each CAS pin is the AND
of two flip-flops (:code:`cells.CasGate`), the DRAM window and the non-DRAM strobe, of which at most one changes at any edge
(DRAM beats and non-DRAM or DMA strobes are separated by a precharge or idle cycle). (With the 8 MHz clock each CAS
gate had the clock and a delayed copy as inputs, and the test checked every arrival order of their changes.) Every
synthesis checks the
structure (:code:`scripts/check_strobes.py`, run by :code:`synth15.sh`): each edge-sensitive pin's cone must reach only
flip-flops and the clock, through unate cells, with each source reaching the pin in one polarity. Reset in a DRAM burst (:code:`first`, :code:`middle`) ends it the way a dropped
request does: the request is masked, the beat in flight completes, then precharge and idle; the state machine and
the pin registers reset outside a burst (:code:`brst`), the access's own registers (address, write data, direction) once
the bus is idle (:code:`drst`). An immediate reset cut CAS0 short (a runt of ~2.7 ns while RAS was low: a byte written
with whatever was on the bus). Checked with resets injected in every bus state (1 and 4 cycles; :code:`tb/reset_test.py`, part of
:code:`run_tests.sh`): CAS low only with RAS low, RAS, WE and the data drive steady at CAS edges. Non-DRAM cycles and refresh are cut at the reset
edge (clean edges). The test system's DRAM model no longer resets its row latch (a DRAM chip has no reset).

.. _impl_bus-dma:

DMA
---

A DMA controller of up to four channels (:code:`rtl/dma.py`, parameter :code:`dma_channels`, default 4; 0 leaves it out, and
the :code:`drq` pins are ignored, :code:`n_dack` and :code:`tc` inactive). Its programming interface is in :doc:`DMA <dma>`; this
section is the implementation.

- **Transfers**: between a peripheral (selected by its :code:`n_dack`; it drives or takes the data) and memory (the
  controller generates the DRAM cycle and the address, never the data): I/O to memory (a DRAM write) or memory to
  I/O (a DRAM read); I/O to I/O is a transfer whose memory side nobody uses. One byte per transfer, on the lane of
  address bit 0 (code); the address counts up by one (code). A channel is active from the write of its address
  register until its last transfer, the one at which address >= limit (documented as "accepting requests as long
  as address <= limit"); that transfer asserts :code:`tc` with :code:`n_dack`, the channel goes inactive and, with its
  interrupt enabled, sets its pending bit in :code:`dma_int_stat` (write 1 to clear).
- **Requests**: the :code:`drq` pins, through two synchronizer flip-flops unless the channel's no-CDC bit is set (code),
  and of the polarity its config selects. Single mode: one transfer per rising request edge, remembered until
  served (code: edge-sensitive); burst mode: transfers as long as the request is up; bus-master mode: see below.
- **Arbitration**: high-priority channels before low-priority ones, round robin within each group (documented);
  among the requesters of the bus, refresh, DMA, data, fetch (documented), so a burst-mode channel whose request
  stays up holds the CPU off the bus until its block is done.
- **Bus cycle** (Ristretto's): a DRAM cycle with non-DRAM timing, one byte: :code:`dma_first` (RAS falls; row address in
  the first half, then the column), :code:`dma_wait` (the wait states of address bits 31..28 minus one, then :code:`n_wait`:
  documented, "always used, even for DRAM"), :code:`dma_last`. RAS, :code:`n_dack` and :code:`n_we` for the whole cycle; the data bus
  isn't driven. CAS: for a read (memory to I/O) from :code:`dma_wait` on, so the DRAM's data is on the bus well before the
  peripheral takes it as :code:`n_dack` rises; for a write (I/O to memory) only in :code:`dma_last`, so the DRAM latches the
  data when CAS falls after the wait states that gave the peripheral time to drive it. Both take the same
  number of cycles (a write's CAS is a cycle shorter).
- **Bus master** (a channel with :code:`is_master`): its request is a bus request. The bus interface releases the bus
  (state :code:`external`: :code:`bus_en` low, every strobe inactive, the data bus not driven, the channel's :code:`n_dack` low) for as
  long as the request stays up; a grant isn't taken back when software deactivates the channel, only
  when the master drops its request. Refresh waits meanwhile (up to three owed refreshes are kept).
- **Interrupt**: the OR of the pending bits, ORed into the core's interrupt request.
- **Reset**: like a DRAM burst, a DMA cycle under reset runs to its end (RAS and a read's CAS without runt pulses), but
  :code:`n_dack` and :code:`tc` drop at once (a peripheral mustn't be acknowledged under reset, nor by the random state after
  power-on: found by the DMA test with some seeds), and a write's CAS doesn't fall (a RAS-only cycle). A bus-master
  grant ends at reset; the master must release the bus on the same reset.

CSRs (SCHEDULER mode only), all reset to 0:

.. list-table::
   :header-rows: 1

   * - Address
     - Register
     - Access
     -
   * - :code:`0x0300 + 4i`
     - :code:`dma_cha_i_addr`
     - R/W
     - current address (wait states in bits 31..28); writing it activates the channel
   * - :code:`0x0301 + 4i`
     - :code:`dma_cha_i_limit`
     - R/W
     - address of the last transfer
   * - :code:`0x0302 + 4i`
     - :code:`dma_cha_i_config`
     - R/W
     - 0 single, 1 read_not_write (from memory), 2 int_enable, 3 is_master, 4 high_priority, 5 req_polarity (1: active high), 6 req_no_cdc; writing it deactivates the channel
   * - :code:`0x0303 + 4i`
     - :code:`dma_cha_i_status`
     - R
     - 0 active, 1 req_pending, 2 int_pending
   * - :code:`0x0310`
     - :code:`dma_int_stat`
     - R/W1C
     - a pending bit per channel

**Tested** by :code:`tb/dma_test.py` (in :code:`run_tests.sh`, both configurations, four seeds of random power-on state):
:code:`tests/dma.s` drives all four channels against test-bench devices (:code:`tb/gen_system.py`, under
:code:`RISTRETTO_DMA_TEST`): single-mode I/O to memory with its interrupt waking :code:`woi`, burst memory to I/O with an active
low, synchronous request and two internal wait states, two channels at once (round robin), high against low
priority, external wait states from a device (:code:`n_wait`), CSR read-back, and a bus master that takes the bus every
3,000 cycles for 30, checking every cycle that the core has let go. The script checks the program's result, the
data every device received, :code:`tc` (on each block's last transfer only), the transfer lengths, the arbitration order,
the grants, and the refresh rate. The instruction-set simulator doesn't model DMA, so the program runs without the
lockstep comparison. The test system used to drive :code:`n_wait` 0 when no device was selected, as in a DMA cycle, which
hung any DMA cycle; since 2026-12-02 it reads 1 then, as the board's pull-up would.

.. _impl_bus-refresh:

Refresh
-------

The refresh generator (:code:`rtl/refresh.py`, parameter :code:`refresh`, default on; without it the bus interface never
refreshes): a timer counts :code:`bus_if_cfg_reg` bits 7..0 cycles (reset value 0x80: every 128 cycles; 0 means 256), and every period another refresh is owed; the bus interface serves
owed refreshes as RAS-only cycles on both banks at the highest priority, between its other cycles, and the 11-bit row
counter moves on after each (wrapping after 2047). Up to three owed refreshes are kept, so a long
bus-master grant or burst doesn't lose any. :code:`refresh_disable` (bit 8) stops the requests. Reading bits 7..0 returns
the divider as written (the previous implementation, inside :code:`bus_if.py`, returned the running count and refreshed
every 129 cycles; benchmark cycle counts moved slightly with the exact period). The DMA test checks the rate: one
refresh per 128 cycles within 2%.

Timer
-----

The timer (:code:`rtl/timer.py`, parameter :code:`timer`, default on); its behaviour and registers are in :doc:`Timer <timer>`.
The counter's next value is 0 when it reaches the limit or when the limit is written, otherwise count + 1; the
pending bit is set by reaching the limit while the interrupt is enabled and cleared by writing 1. The three CSRs
(:code:`0x0400` - :code:`0x0402`) are decoded exactly.

Tested by :code:`tests/timer.s` (run by :code:`tb/selftest.py`, without the ISS comparison: the ISS doesn't know these CSRs):
reset values, counting below the limit and the restart by a limit write, the wrap, no interrupt while disabled,
:code:`woi` woken by the interrupt and the W1C clear, and an interrupt in TASK mode (an endless task loop ends with
:code:`exc_hwi`: the first test of the core's interrupt path).
