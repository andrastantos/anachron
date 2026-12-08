# Ristretto: microarchitecture

Goal: the Brew ISA as specified in `spec.md`, with Espresso's external interface, in about half of Espresso's cell
area on the 1.5 µm library (`pdk_15/lib/vsclib_abn15.lib`: Espresso is 55.1 mm² of cells), at 8 MHz (125 ns).

## What the area is made of

On the 1.5 µm library a flip-flop (`dfnt1v0x2`, no reset, no enable) is 18 tracks = 6,636 µm²; a 2-input mux is about
4-5 tracks, a full adder about 9. Logic is cheap, storage is not: Espresso has 2,948 flip-flops (19.6 mm², 36% of its
area), most of them pipeline registers, queue entries, DMA, timer and event counters. At 125 ns per cycle there is
time for decode, register read, a 32-bit add and write-back in one cycle (Espresso's worst path is ~57 ns at the
typical corner), so Ristretto spends logic depth instead of registers.

## Clocking

The `clk` pin carries twice the core clock's frequency: 16 MHz for the 8 MHz core (since 2026-12-03; before, the pin
was the 8 MHz core clock and the design used both of its edges). Its rising edges alternate between **E0**, where a
core cycle starts, and **E1**, its middle; its falling edges are the quarter points **Q1** and **Q3**. One flip-flop
(`cells.ClockPhase`) tells E0 from E1 (which is which is set by its power-on value). With `gated_clocks` (the
default, the 1.5 µm build) two clock gates (`cells.ClockGate`, the instances `gate_a`, `gate_b` in `BrewV1Top`) make
the core's clocks from the pin clock:

- **`clk_a`**, its E0 pulses (high from E0 to Q1): every register of the core runs on its rising edge.
- **`clk_b`**, its E1 pulses (high from E1 to Q3): it replaces the falling edge of an 8 MHz clock. Every latch (register
  file, fetch queue, configuration registers, `ll_addr`) is open while it is high: the last gate of each latch
  enable is a library AND2 with `clk_b` on one input (`cells.LatchEnable`), which holds the enable closed while
  `clk_b` is low whatever the decode does. An enable comes from `clk_a` registers and settles before E1 (an OpenSTA
  clock-gating check), and the latch's data comes from `clk_a` registers too: it changes only after the next E0, a
  quarter cycle after the latch closed at Q3. With the 8 MHz clock the latches were open for the whole low phase and
  closed at the edge where their data changed, so each needed a falling-edge copy of its data (40 flip-flops); with
  the window closing at Q3 none is needed.
- The bus interface also uses the pin clock itself, for the pin timing (see "Bus interface").

Without gated clocks (FPGA builds: `gated_clocks 0`, which needs the latch structures and clock gating off) every
register runs on the pin clock, the core's with a clock enable in the E0 cycles (`clk_en`, which FPGAs have in every
flip-flop): every module has a `clk_en` port, which Silicon's registers bind to automatically (registers with an enable
of their own AND it in; `cells.EnFSM` passes it to the FSMs, whose enable port Silicon's registers don't bind to).
Silicon's synchronous resets take priority over the clock enable, so the core's reset is the synchronizer's output
ANDed with `clk_en` (a reset held through a cycle would otherwise also act at its E1 edge, half a cycle early). In the
1.5 µm build `clk_en` is 1.

Static timing (`scripts/ristretto.sdc`): the pin clock is created on `clk` (62.5 ns), `clk_a` and `clk_b` are
generated clocks at the gates' AND cells (edges 1 2 5 and 3 4 7 of the pin clock), and all clocks are propagated, in
the setup runs too. Yosys builds no clock tree, so `scripts/synth15.sh` adds one to the netlist before timing it
(`CTS=1` of `pdk_15/scripts/synth15.sh`, `pdk_15/scripts/clock_tree.py`): every net driving more than 16 clock pins
(flip-flop clocks, latch enables) and `clk_b` (gate_b's output, which mostly drives the latch enable ANDs) gets a
balanced buffer tree, at most 16 loads per buffer, each buffer the smallest whose maximum load is four times its
load under the large wire load. 110 buffers (0.28 mm²): `clk_a` 312 loads, 2 levels and 22 buffers; the pin clock,
`clk_b`, the 32-latch register-file and DMA enables and the clock-gated groups over 16 bits one level each. Until
2026-12-04 the gates drove their whole domain themselves and STA assigned their clock arc a 2.5 ns delay and 1 ns slew
in place of a tree, but OpenSTA still added the net's load after the arc (`clk_a` reached its flip-flops 8.7 ns after
`clk` at the typical corner, against ~3-4 ns through the tree). With the trees and the bus interface's gating, on
pdk_15's corrected library (nrd/nrs on every transistor, 2026-12-04: the strong cells were too weak before): 28.35 mm²
/ 86,979 transistors typical, 28.41 mm² / 87,020 slow (27.45 / 86,393 and 28.15 / 87,464 on the old library: ABC,
which has no delay target in this flow, upsizes more with stronger cells), setup slack at the slow corner and large
wire load 9.8 ns (the worst path over all path groups; 7.4 ns before the library fix), hold +1.5 / +2.1 ns; the DRAM pin timing moved by under 1 ns. Clock propagation stops at every clock gate's latch output (its enable is no clock: otherwise OpenSTA takes
the path through the latch and the AND's enable input as the gated clock's latest arrival, ~25 ns late at the slow
corner). The latch enable check runs with the three clock nets (`clk`, `clk_a`, `clk_b`;
`pdk_15/scripts/check_latch_enables.py` takes several).

Result at the change (typical / slow corner, against the last 8 MHz build; before the clock trees): 670 → 630 flip-flops, 928 → 930 latches (the two gates'),
27.81 → 27.51 mm² and 87,895 → 86,685 transistors typical, 28.60 → 27.97 mm² and 88,727 → 87,277 slow; setup met at
both corners and every wire load (core min. period 88.7 / 114.8 ns, large wire load), hold +1.7 / +2.2 ns with
propagated clocks; every program runs the same cycles. A first version divided the pin clock by two
(an 8 MHz core clock with an exact duty cycle, the core unchanged) and kept the copies; the gated clocks replaced it.

## Pipeline: two stages

- **Fetch (F)**: fetches 16-bit words in bursts into an instruction queue. No instruction register: the execute stage
  decodes straight out of the queue's first three entries.
- **Execute (X)**: in one cycle, decodes the instruction at the head of the queue (once all its words are there),
  reads the register file, computes (ALU, shifter, branch condition and target), writes the result back and pops the
  instruction. Exceptions are precise by construction. Instructions that need more cycles keep X in a small state
  machine and the instruction stays at the head of the queue until it completes:
  - loads and stores (the address is registered in the first cycle; protection check, translation and the bus
    access follow; a load writes `$rD` when its data arrives),
  - `$pc <- mem32[…]`, `call mem32[…]`,
  - multiply (iterative, `mul_bits` bits per cycle, default 4: 9 cycles; reusing the memory unit's address and
    data registers and the shared adder; see "Multiplier"),
  - `woi` (waits for an interrupt).
- Taken branches, `stm`, exceptions: X pops the instruction, sets the new PC and flushes the queue; fetch restarts
  at the target in the next cycle.

Modules of the execute stage (one file each in `rtl/`): `Decode` (length, immediate, instruction classes,
register read addresses; its outputs are the `DecodeIf` bundle), `Alu` (operand selection, logic operations, the one
`Adder` shared by the ALU, compares, addresses and multiply steps, the `Shifter`), `BranchCond`, `PcUnit` (`$spc`,
`$tpc`, the mode, the next-PC and pc-relative adders, jump targets, the redirect address), `MemUnit` (memory unit,
load lock, and the multiplier's registers), `CsrUnit`, `RegFile`; `Execute` itself keeps the state machine,
exceptions, completion and the write-back multiplexer. The split is for structure and per-module area reports: the
flat synthesis optimizes across it (same area as one module), while a per-module synthesis
(`pdk_15/scripts/hier15.sh`) can't, so its unit areas are upper bounds (together ~1.5 mm² above Execute
synthesized as one block).

## Fetch

- Queue: a circular buffer of `queue_words` 16-bit entries (default 8) with a read window of three words for the
  execute stage. Each entry carries an access-violation flag (a fetch AV becomes `exc_inst_av` when X reaches it).
  The entries are latches (`queue_latches=True`, the default), open from E1 to Q3 (see "Clocking"): their data (the
  bus interface's response register, loaded at E1, and the AV flag) and enables (response valid, drop, AV push, write
  pointer) all come from flip-flops, the late redirect is left out of the enable (a word written into an entry a
  redirect empties is never used), and a word is counted at the next edge, so the execute stage only uses it once its
  latch has closed: no write register and no bypass. Fetch block 3.79 → 2.76 mm² when introduced.

In both the register file and the queue, the last gate of every latch enable is a library AND2 with `clk_b` on one
input (`rtl/cells.py`, `LatchEnable`: `an2v0x4` for the register file's 32-latch enables, `an2v0x2` for the queue's;
until the 16 MHz clocking a NOR2 with the 8 MHz clock), instantiated explicitly rather than left to ABC: while `clk_b`
is low it holds the enable closed whatever the decode does. Silicon writes a module's `generate()` result as its whole
definition and instantiates it under its prefixed class name, so the module is a wrapper of that name: under `PDK15`
(defined by the 1.5 µm flow, which also reads the library with `read_liberty -lib`, so the cell is a black box; not
`SYNTHESIS`, which FPGA tools define too) it instantiates the cell, otherwise (iverilog, Verilator) it is the gate's
behaviour. OpenSTA then checks each enable as a clock-gating check (setup before E1).

Every synthesis checks the latches (`scripts/synth15.sh`): hold with propagated clocks (`sta-hold-*.log`) and the
structure of every latch enable (`latch-enables.txt`, `pdk_15/scripts/check_latch_enables.py`: traced back gate by
gate, the enable must be held closed by a clock in one phase, each gate having an input pinned by the clock at its
controlling value).
- Bursts: a burst starts when the queue has room for at least `min_burst` words (counting words still to arrive)
  and runs until the queue is full, the end of a 512-byte DRAM page, a taken branch, or the execute stage needing
  the bus for a data access (but not before the queue, counting words still to arrive, holds 4 words: otherwise the
  instruction after the access is incomplete and needs a burst of its own after it). The bus interface can end a burst after any beat; responses already on their way after
  a flush are dropped.
- TASK mode: the fetch address is translated once per burst (`$tpc` + `csr_pmem_base`, limit check at 1 KB
  granularity: a burst never crosses a 1 KB boundary because it stops at 512-byte pages).

## Register file

15 × 32 latches (`lant1`: 10 tracks against the flip-flop's 18, and no enable multiplexer), two combinational read
ports, one write port (`rf_latches=True`, the default; `False` gives flip-flops). The execute stage computes the
write data in the same cycle from register reads, so a latch can't be written in that cycle: the write port is
registered (37 flip-flops) and the selected latch is open from E1 to Q3 of the next cycle, its enable decoded from
flip-flops and gated with `clk_b` by the AND2 cell described under Fetch. Its data is the registered write data
itself, which changes only after the next E0, a quarter cycle after the latch closed (with the 8 MHz clock the latch
closed at the edge where that register changed, and a falling-edge copy of it, 32 flip-flops, was needed for hold).
A read of the register being written in that cycle
takes the registered data (bypass), so the execute stage sees the same file as with flip-flops. For timing, paths
from the latches are two-cycle paths (`scripts/ristretto.sdc`): a latch's new value is first used one cycle after it
opens. On the 1.5 µm library the file is 5.90 mm² against 9.43 with flip-flops.

## Memory unit (part of X)

One address register and one data register, shared with the multiplier. Alignment check on the logical address,
TASK-mode limit check and base addition, then one or two bus beats (32-bit = two 16-bit beats in one burst).
`memll`/`memsc`: one lock register (address and valid bit). The access's size, kind and destination register come
from the live decode in every cycle of the access, and the return address of `call mem32` from the PC unit's next-PC:
the instruction stays at the head of the queue and the PC doesn't advance until it completes, so no registers copy
them (that saved 45 flip-flops, ~0.3 mm²; it puts the decoder into the memory-fault → exception → redirect path,
which still has 9.6 ns of slack at the slow corner).

## Bus interface

Pin-compatible with Espresso (`cpu_espresso/external_bus_timing.rst`, `memory.rst`; the waveforms in Espresso's
`bus_if.py` docstring) apart from the clock (the pin clock is twice Espresso's): DRAM page-mode bursts with two
beats a cycle, two banks with the size and swap settings of
`bus_if_cfg_reg`, RAS-only refresh (see "Refresh"), non-DRAM cycles (8-bit, internal wait states from address bits
31..28 plus `n_wait`), DMA cycles and bus-master grants (see "DMA"). Requesters in priority order: refresh, DMA,
data, fetch (`cpu_espresso/uarch.rst`).

The bus interface is the one part that follows Espresso's closely: the pin waveforms fix its behaviour, and it was
written from those waveforms and from the edge choices in Espresso's `bus_if.py` (read as documentation), so its
state machine has Espresso's structure; its DMA and external-master states are Ristretto's own (see "DMA"). An
independent design could save some of its area; not done yet.

**Pin timing** (`rtl/bus_if.py`, "Pin timing"). The strobes change at E0 and E1, the column address and the write
data at Q1 and Q3, a quarter cycle (31 ns) from every strobe edge:
- `n_cas_0` is low from E1 to the next E0, `n_cas_1` from that E0 to E1, as with the 8 MHz clock. Each is a pin-clock
  flip-flop (the DRAM window, loaded from `win_a_*`) ANDed with the non-DRAM strobe (a `clk_a` flip-flop: its inputs
  include the memory unit's late request, a full-cycle path that a pin-clock register loaded at E0 would make a
  half-cycle one) in an explicit cell (`cells.CasGate`).
- The column address comes at Q1 of its column cycle (`col_q`, a falling-edge register on the pin clock): a quarter
  before CAS0 falls (E1), a quarter after the previous beat's CAS1 fell (E0). The row, from Q3 of the cycle before a
  row-phase cycle until Q1 of the row-phase cycle (`row_early`, `row_shown`): a quarter cycle of setup and of hold
  around RAS or `n_nren` falling at E0 (see "Row address setup").
- Write data: the low byte at Q1 (CAS0 falls at E1), the high byte at Q3 (CAS1 falls at E0), from one falling-edge
  register. A 16-bit non-DRAM write's byte selection comes from state registers only (it used the combinational
  next-cycle strobe, which depends on `n_wait` and the reset and is too slow for the quarter cycle to Q1).
- Read data is sampled where its CAS rises: the low byte at E0 (`din_low`, behind a clock gate on the pin clock), the
  high byte at E1 (`rsp_data`, on `clk_b`).

With the 8 MHz clock the column address and the write data changed at the edge on which their CAS fell (no clock
edge falls between the two CAS pulses of a double-pumped bus), and three delay cells in front of each CAS fall
(`cells.DramCas`, removed) bought a few ns of t_ASC and t_DS at the cost of t_CAC.

`scripts/ristretto_io.sdc` and `scripts/io_timing.sh SYNTH_DIR [LIB] [WIRE_LOAD]` (run by `synth15.sh`): the CAS pins
are generated clocks of the pin clock's rising edges (the non-DRAM strobe's input of `CasGate` disabled in them); read
data is constrained from CAS falling, the address and write data against it (setup and hold), t_AA and t_RAC through
a measured core input delay. `io_timing.sh` prints the largest DRAM parameters the netlist allows, at the core's pins
(pad and board delays are SDC parameters), each the worst over the capturing clocks' path groups (until 2026-12-04 it
took the first group OpenSTA printed, which overstated t_RAC: 116.5 / 115.7 ns reported, 109.8 / 105.9 real). Large
wire load, typical / slow corner, with the clock trees, before them (corrected), and the last 8 MHz build (3 delay
cells; slow corner):

| | 16 MHz, clock trees | 16 MHz, assigned clock delay | 8 MHz, 3 delay cells (slow) |
|---|---|---|---|
| t_CAC <= | 58.0 / 56.2 | 56.2 / 54.2 | 42.4 |
| t_AA <= | 82.0 / 79.0 | 82.0 / 79.0 | 51.7 |
| t_RAC <= | 115.9 / 114.1 | 109.8 / 105.9 | 118.4 |
| t_OFF >= | -2.2 / -3.2 | -4.7 / -6.3 | |
| t_ASC <= | 25.9 / 23.9 | 25.9 / 23.9 | 8.1 |
| t_CAH <= | 32.1 / 32.4 | 32.1 / 32.4 | 50.5 |
| t_DS <= | 31.7 / 31.9 | 31.7 / 31.9 | 9.4 |
| t_DH <= | 30.8 / 30.6 | 30.8 / 30.6 | not checked |

(ns; t_ASC to t_DH are the largest the DRAM may require.) The quarter-cycle margins assume a 50% duty cycle of the pin
clock (40/60 takes ~6 ns off them); the core itself no longer depends on any duty cycle.

**DRAM margins with pads** (2026-12-04). The numbers above are at the core's pins. `scripts/dram_margins.sh SYNTH_DIR
[CORNER] [CONFIG] [FN]` adds estimated pad and board delays: pdk_15's `scripts/pad_delays.py` simulates an output pad
(four tapered inverters ending in an n FN / p 2·FN µm stage, default 400, a 24 mA-class driver of the period; 2 pF of
pad, 8 nH of package, 10 nH of trace) into the DRAM load, and an input pad (ESD and a receiver, 1.1 / 1.4 ns), and
`io_timing.sh` times the netlist with them. Delays are to the DRAM pin crossing its TTL thresholds: the earliest
(rising through 0.8 V, falling through 2.4 V) for hold-type checks, the latest for setup-type ones, each signal group
separately (`ristretto_io.sdc` takes `ristretto_cas_fall_min/_max`, `_cas_rise_min`, `_ras_fall_max`, `_addr_min/_max`,
`_dout_min/_max`, `_pad_in`; the old `ristretto_pad_out` / `_addr_skew` remain as their defaults). No output rings
across a threshold. Not modelled: ground bounce of simultaneously switching outputs, transmission-line effects of
long traces, the board's own skews.

Loads (pF) for 256-kbit parts (KM41256-class input capacitance: address and data in 5, RAS/CAS/WE 8, data out 7)
plus traces: **worst**, two banks of 16 × 1-bit chips: CAS of a byte lane 143 (16 chips), RAS 143, address 180
(32 chips), a data bit 34; **light**, two banks of 4 × 4-bit chips: 42, 42, 55, 24. Pad delays (worst, 400 µm, slow
corner): CAS falling 8.7-13.8 ns, rising from 5.8 ns, address 6.5-16.5 ns, data out 4.0-6.0 ns. The largest DRAM
parameters Ristretto allows at the DRAM's pins (large wire load; ns; pdk_15 library with nrd/nrs):

| | worst, 400 µm (tt / ss) | light, 400 µm (tt / ss) | worst, 200 µm (ss) | at the core's pins (tt / ss) |
|---|---|---|---|---|
| t_CAC <= | 45.5 / **40.5** | 51.3 / **47.8** | 29.8 | 57.5 / 55.6 |
| t_RAC <= | 104.4 / 99.4 | 110.2 / 106.7 | 88.8 | 116.4 / 114.6 |
| t_CAH <= | 25.8 / 25.1 | 30.2 / 30.1 | 20.5 | 32.1 / 32.4 |
| t_DH <= | 23.0 / 20.8 | 28.6 / 27.9 | 12.9 | 30.8 / 30.6 |
| t_ASC <= | 20.2 / 16.3 | 24.2 / 21.6 | 9.5 | 26.0 / 24.0 |
| t_DS <= | 34.3 / 34.6 | 31.7 / 31.7 | 35.6 | 31.7 / 31.9 |
| t_OFF >= | -7.6 / -10.3 | -6.5 / -8.6 | -15.8 | -2.2 / -3.2 |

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
to the row at the E0 where RAS (or `n_nren`) fell, both from `clk_a` flip-flops, so t_ASR was about 0 at the core's
pins (the address a flip-flop and a multiplexer late against RAS's flip-flop and inverter) and negative at the DRAM,
where the heavily loaded address net arrives up to ~8 ns after RAS at the slow corner; 256-kbit parts want t_ASR >= 0.
Nothing checked it (`ristretto_io.sdc` had no row-address checks), and the test benches' DRAM models latched the row
5-10 ns after RAS fell, so it couldn't show. Now:
- A falling-edge register on the pin clock takes, at Q3, the row of the cycle that will start at the next E0
  (`row_early`: in idle the arbitration winner's, before the second byte of a 16-bit non-DRAM access the access's),
  with `row_shown` set if a row-phase cycle follows; the pins show it from Q3 to Q1 of the row-phase cycle. The
  column timing is unchanged.
- At Q3 the winner's request may not have settled yet (it settles by the end of the cycle). A cycle starts from idle
  only if the row shown is the one it uses: `row_gate` compares `row_early` with each requester's row, taken
  straight from its own address in parallel with the arbitration (the owner then selects one of four bits; comparing
  behind the owner's multiplexers cost 5.5 ns of slack at the slow corner). A request that came or changed after Q3
  waits one cycle. In every test the requests had settled by Q3: every program runs in the same cycles as before.
- STA: paths into `row_early` / `row_shown` have until Q3 (`ristretto.sdc`: multicycle 2 on the pin clock's falling
  edges; `row_early` loads only at Q3, `row_shown` a constant at Q1). spltbus_cfg's latches joined the two-cycle
  configuration latches (their path into the arbitration exceeded half a cycle). `ristretto_io.sdc` checks the row
  against RAS and `n_nren` in a second analysis (`ristretto_row_pass`, run by `io_timing.sh`: RAS and `n_nren` as
  clocks falling at E0); `pad_delays.py` adds RAS's earliest fall and an `n_nren` load (25 pF: the board's row latch,
  the decoder).
- Every test bench now stops on a row-address setup violation (the address pins changed less than 15 ns, three
  quarters of the bench's quarter cycle, before RAS or `n_nren` fell; `tb/gen_system.py`), and the VRAM model, the
  non-DRAM decoder's row latch and the register-window decode latch the row at the strobe's edge. The old RTL fails
  that check at its first DRAM cycle.

| | at the core's pins (tt / ss) | worst configuration, 400 µm pads (tt / ss) |
|---|---|---|
| t_ASR <= (RAS) | 30.7 / 30.3 | 24.9 / 22.6 |
| t_ASR <= (`n_nren`, board latch) | 30.3 / 29.8 | 20.6 / 17.7 |
| t_RAH <= (RAS) | 29.6 / 29.1 | 23.4 / 21.8 |
| t_RAH <= (`n_nren`) | 30.0 / 29.6 | 30.6 / 30.7 |

Synthesis: setup at the slow corner and large wire load +8.3 ns (worst flip-flop or gate path; +9.4 before), typical
+14.6 ns; hold +1.55 / +2.12 ns; 29.50 mm² / 89,974 transistors typical, 29.73 mm² / 89,964 slow (flat synthesis,
±0.5 mm² run to run).

**Read path.** A DRAM beat's low byte is sampled at the end of its column cycle C (`din_low`, E0), the high byte in
the middle of C+1 (CAS1 falls at the start of C+1). The response register `rsp_data` is loaded at E1 of C+1 (on
`clk_b`; FPGA builds: the pin clock with an enable), from `din_low` and the high-byte pins directly (non-DRAM beats: from `din_low` and `nr_din_high`, both
loaded by the end of C), and the response is valid in C+1. Its consumers:
- the fetch queue's latches, open from E1 to Q3 of C+1: the data arrives as they open and stays until E1 of C+2;
  a fetched word can be decoded in C+2;
- the memory unit: load data into the register file's write register, `mdata` (first half of a 32-bit load) and the
  PC (memory-indirect jumps) at the end of C+1, half-cycle paths. It changes only at E1, so `clk_a` never samples it
  at the edge it changes.

`din_low` and `nr_din_high` are behind clock gates on the pin clock (enabled at E0), not on `clk_a`: the DRAM holds
the data only until its CAS has risen (t_OFF may be 0), and a gate on `clk_a` sits behind `clk_a`'s tree, two levels
deeper than the CAS pins' clock: there the core needed the data 0.7 ns after CAS rose (typical).
The beat's byte enables are held in a register (`rsp_be`) for C+1, where `byte_en` already shows the next beat's.
Before (2026-12-01) the response was a rising-edge register loaded at the end of C+1 and valid in C+2, and the queue
kept a falling-edge copy of it: every read was a cycle longer, and 24 more flip-flops. The change saves a cycle on
every refill after a taken branch or exception and on every load: opt kernels (-O2) -5.8% cycles (geometric mean;
-2.1 to -9.0% each), random programs -1.35%. Faster fetch makes loads and stores reach execute earlier, so they cut
the running burst earlier; the burst rule under Fetch (4 words) keeps that from leaving the next instruction
incomplete (without it `sort_insertion` ran 16% slower).

**Glitch-free strobes and reset.** RAS, `n_nren` and `n_we` come straight from flip-flops; each CAS pin is the AND
of two flip-flops (`cells.CasGate`), the DRAM window and the non-DRAM strobe, of which at most one changes at any edge
(DRAM beats and non-DRAM or DMA strobes are separated by a precharge or idle cycle). (With the 8 MHz clock each CAS
gate had the clock and a delayed copy as inputs, and the test checked every arrival order of their changes.) Every
synthesis checks the
structure (`scripts/check_strobes.py`, run by `synth15.sh`): each edge-sensitive pin's cone must reach only
flip-flops and the clock, through unate cells, with each source reaching the pin in one polarity. Reset in a DRAM burst (`first`, `middle`) ends it the way a dropped
request does: the request is masked, the beat in flight completes, then precharge and idle; the state machine and
the pin registers reset outside a burst (`brst`), the access's own registers (address, write data, direction) once
the bus is idle (`drst`). An immediate reset cut CAS0 short (a runt of ~2.7 ns while RAS was low: a byte written
with whatever was on the bus). Checked with resets injected in every bus state (1 and 4 cycles; `tb/reset_test.py`, part of
`run_tests.sh`): CAS low only with RAS low, RAS, WE and the data drive steady at CAS edges. Non-DRAM cycles and refresh are cut at the reset
edge (clean edges). The test system's DRAM model no longer resets its row latch (`rtl/espresso/fpga_system.py`;
a DRAM chip has no reset).

## DMA

A DMA controller of up to four channels (`rtl/dma.py`, parameter `dma_channels`, default 4; 0 leaves it out, and
the `drq` pins are ignored, `n_dack` and `tc` inactive). Written from Espresso's documentation
(`cpu_espresso/dma.rst`, `csr_summary.rst`, `uarch.rst`, `external_bus_timing.rst`); Espresso's code (`cpu_dma.py`,
`bus_if.py`) was read only where the documentation is silent or contradicts itself, as listed below.

- **Transfers**: between a peripheral (selected by its `n_dack`; it drives or takes the data) and memory (the
  controller generates the DRAM cycle and the address, never the data): I/O to memory (a DRAM write) or memory to
  I/O (a DRAM read); I/O to I/O is a transfer whose memory side nobody uses. One byte per transfer, on the lane of
  address bit 0 (code); the address counts up by one (code). A channel is active from the write of its address
  register until its last transfer, the one at which address >= limit (documented as "accepting requests as long
  as address <= limit"); that transfer asserts `tc` with `n_dack`, the channel goes inactive and, with its
  interrupt enabled, sets its pending bit in `dma_int_stat` (write 1 to clear).
- **Requests**: the `drq` pins, through two synchronizer flip-flops unless the channel's no-CDC bit is set (code),
  and of the polarity its config selects. Single mode: one transfer per rising request edge, remembered until
  served (code: edge-sensitive); burst mode: transfers as long as the request is up; bus-master mode: see below.
- **Arbitration**: high-priority channels before low-priority ones, round robin within each group (documented);
  among the requesters of the bus, refresh, DMA, data, fetch (documented), so a burst-mode channel whose request
  stays up holds the CPU off the bus until its block is done.
- **Bus cycle** (Ristretto's): a DRAM cycle with non-DRAM timing, one byte: `dma_first` (RAS falls; row address in
  the first half, then the column), `dma_wait` (the wait states of address bits 31..28 minus one, then `n_wait`:
  documented, "always used, even for DRAM"), `dma_last`. RAS, `n_dack` and `n_we` for the whole cycle; the data bus
  isn't driven. CAS: for a read (memory to I/O) from `dma_wait` on, so the DRAM's data is on the bus well before the
  peripheral takes it as `n_dack` rises; for a write (I/O to memory) only in `dma_last`, so the DRAM latches the
  data when CAS falls after the wait states that gave the peripheral time to drive it. Espresso's CAS falls at the
  start of the cycle for both, which its documentation marks as wrong for writes ("n_cas needs to be delayed until
  data is ready on the data-bus"); Ristretto's write cycle is one cycle longer than its read cycle for that.
- **Bus master** (a channel with `is_master`): its request is a bus request. The bus interface releases the bus
  (state `external`: `bus_en` low, every strobe inactive, the data bus not driven, the channel's `n_dack` low) for as
  long as the request stays up (documented); a grant isn't taken back when software deactivates the channel, only
  when the master drops its request. Refresh waits meanwhile (up to three owed refreshes are kept).
- **Interrupt**: the OR of the pending bits, ORed into the core's interrupt request (documented: "a CPU interrupt is
  raised"; Espresso's controller has the output, but its top level doesn't connect it).
- **Reset**: like a DRAM burst, a DMA cycle under reset runs to its end (RAS and a read's CAS without runt pulses), but
  `n_dack` and `tc` drop at once (a peripheral mustn't be acknowledged under reset, nor by the random state after
  power-on: found by the DMA test with some seeds), and a write's CAS doesn't fall (a RAS-only cycle). A bus-master
  grant ends at reset (Espresso's too); the master must release the bus on the same reset.

CSRs (SCHEDULER mode only), all reset to 0:

| Address | Register | Access | |
|---|---|---|---|
| `0x0300 + 4i` | `dma_cha_i_addr` | R/W | current address (wait states in bits 31..28); writing it activates the channel |
| `0x0301 + 4i` | `dma_cha_i_limit` | R/W | address of the last transfer |
| `0x0302 + 4i` | `dma_cha_i_config` | R/W | 0 single, 1 read_not_write (from memory), 2 int_enable, 3 is_master, 4 high_priority, 5 req_polarity (1: active high), 6 req_no_cdc; writing it deactivates the channel |
| `0x0303 + 4i` | `dma_cha_i_status` | R | 0 active, 1 req_pending, 2 int_pending |
| `0x0310` | `dma_int_stat` | R/W1C | a pending bit per channel |

Where the documentation was resolved (fixed in `cpu_espresso/dma.rst`, `pinout.rst` and `uarch.rst` on 2026-12-02):
- `dma.rst` lists the registers at `0x400_0c00 + 4k` (memory-mapped offsets from an older design);
  `csr_summary.rst` has CSRs `0x0300` ... `0x0310`, Ristretto's (and Espresso's) scheme.
- `dma.rst`'s config table lists bit 2 twice (int_enable and is_master); the code numbers them 2 and 3 and shifts
  the rest: high_priority 4, polarity 5, no-CDC 6. Ristretto uses the code's numbering.
- Polarity: `dma.rst` calls the bit `req_active_low` (set: active low; reset 0: active high, as `pinout.rst`'s
  "active high DMA request" says); the code calls it `req_polarity`, 1 = active high, so its reset value 0 means
  active low. Ristretto follows the code (software written for Espresso works unchanged), and so does the
  documentation now (`req_polarity`, 1 = active high, reset 0 = active low; `pinout.rst`: "programmable polarity").
- `uarch.rst` gave `bus_if_cfg_reg` at `0x400_0800` (the same old map); it is CSR `0x0200`.
- Espresso reads the config register back in another bit order and without int_enable; Ristretto reads it back as
  written ("R/W").
- Deactivation: not documented. Ristretto: a config write deactivates a channel (the documented programming order
  is config, limit, address), which also stops a bus-master channel.

**Tested** by `tb/dma_test.py` (in `run_tests.sh`, both configurations, four seeds of random power-on state):
`tests/dma.s` drives all four channels against test-bench devices (`tb/gen_system.py`, under
`RISTRETTO_DMA_TEST`): single-mode I/O to memory with its interrupt waking `woi`, burst memory to I/O with an active
low, synchronous request and two internal wait states, two channels at once (round robin), high against low
priority, external wait states from a device (`n_wait`), CSR read-back, and a bus master that takes the bus every
3,000 cycles for 30, checking every cycle that the core has let go. The script checks the program's result, the
data every device received, `tc` (on each block's last transfer only), the transfer lengths, the arbitration order,
the grants, and the refresh rate. The instruction-set simulator doesn't model DMA, so the program runs without the
lockstep comparison. The test system (`rtl/espresso/fpga_system.py`) used to drive `n_wait` 0 when no device was
selected, as in a DMA cycle, which hung any DMA cycle (Espresso's too); since 2026-12-02 it reads 1 then, as the
board's pull-up would.

## Refresh

The refresh generator (`rtl/refresh.py`, parameter `refresh`, default on; without it the bus interface never
refreshes): a timer counts `bus_if_cfg_reg` bits 7..0 cycles (reset value 0x80: every 128 cycles, as
`cpu_espresso/uarch.rst` gives it; 0 means 256), and every period another refresh is owed; the bus interface serves
owed refreshes as RAS-only cycles on both banks at the highest priority, between its other cycles, and the 11-bit row
counter moves on after each (wrapping after 2047, documented). Up to three owed refreshes are kept, so a long
bus-master grant or burst doesn't lose any. `refresh_disable` (bit 8) stops the requests. Reading bits 7..0 returns
the divider as written (the previous implementation, inside `bus_if.py`, returned the running count and refreshed
every 129 cycles; benchmark cycle counts moved slightly with the exact period). The DMA test checks the rate: one
refresh per 128 cycles within 2%.

## Timer

The timer (`rtl/timer.py`, parameter `timer`, default on). Its only documentation is three lines of
`cpu_espresso/csr_summary.rst`; Espresso's `apb_timer.py` filled in the rest, and where the two disagree Ristretto
does what Espresso does:

- A 32-bit counter counts up every cycle from 0 to the limit and starts again at 0 (it reaches the limit every
  limit + 1 cycles); every write of the limit restarts it at 0, also one with an unchanged value (code;
  `csr_summary.rst` says so since 2026-12-08; `tests/timer.s` check 11).
- While enabled, reaching the limit sets the interrupt pending bit (write 1 to clear), which is ORed into the
  core's interrupt request (code: Espresso's top level ORs it with `n_int`).
- CSRs (SCHEDULER mode only), all reset to 0: `0x0400` `timer_val_limit` (write: limit; read: current count),
  `0x0401` `timer_int_status` (bit 0 pending, W1C), `0x0402` `timer_ctrl` (bit 0: the interrupt enabled).

Discrepancies between the documentation and Espresso (Ristretto follows Espresso):
- `timer_ctrl` bit 0 was documented as "when set, timer is enabled"; in Espresso the counter runs regardless and the
  bit only gates the interrupt (the tick that sets the pending bit). Resolved 2026-12-08: Espresso's behaviour is the
  intended one, and `csr_summary.rst` now says "the timer interrupt is enabled (the counter runs regardless)".
- The register names: documented `timer_val_limit` / `timer_int_status`, in Espresso's code `timer_cnt_limit` /
  `timer_int_stat` (Ristretto uses the documented names; no behaviour depends on them).
- Not a disagreement, but undocumented: Espresso decodes only CSR address bits 15..8 and 1..0, so its timer answers
  at every address `0x04xx` (aliases), with a fourth, empty register at offset 3. Ristretto decodes the three
  documented addresses exactly; other `0x04xx` addresses are unknown CSRs, as anywhere else.
- Implied by the documented reset values, not stated: with the limit at 0 the count stays 0 and an enabled timer
  interrupts every cycle, so software sets the limit before enabling.

Tested by `tests/timer.s` (run by `tb/selftest.py`, without the ISS comparison: the ISS doesn't know these CSRs):
reset values, counting below the limit and the restart by a limit write, the wrap, no interrupt while disabled,
`woi` woken by the interrupt and the W1C clear, and an interrupt in TASK mode (an endless task loop ends with
`exc_hwi`: the first test of the core's interrupt path).

## CSRs and system

`csr_ecause`, `csr_eaddr`, the four protection registers, `bus_if_cfg_reg`, `csr_mach_arch`, `csr_capability`.
An extension port (address, strobes, data, "claimed"): the DMA controller's and the timer's CSRs (each block
gets its own copy of the port, and their read data and claims are ORed); event counters would attach there too (not
implemented). `n_int` is
synchronized with two flip-flops, and so is the reset: every register resets synchronously, so `rst` must meet
setup and hold like data and reach all registers in the same cycle; the two flip-flops (without reset) delay its
assertion and release by two cycles, and everything else resets from their output (`trace_rst` for test benches).
Espresso's `BrewV1Top` has the same synchronizer.

## Configuration registers in latches

The 274 bits written only by CSR writes are latches (`csr_latches`, default on with the other 1.5 µm latch
structures; FPGA builds keep flip-flops): the four protection registers (72 bits), `bus_if_cfg_reg` (13), each DMA
channel's limit and config (156) and the timer's limit and control (33). Not `ecause`/`eaddr` (written by
exceptions), the DMA address and timer count (counters) or the interrupt pending bits (set by events).

A CSR write's strobe comes from the decoder and settles at ~70 ns at the slow corner, too late for a latch enable,
which must settle before E1 (half a cycle). So **CSR writes are two-phase**, like an APB access (in every build, so
that both configurations run the same cycles): the decode cycle (setup), then one cycle in the execute stage's
`csrw` state (access), the instruction held at the head of the queue. In the access cycle the write strobes come from
the state register and the held instruction's CSR address and settle early; each register's latch (`cells.CfgLatch`,
explicit `lant1v0x05` cells named `u_cfg`) opens from E1 to Q3 through a `LatchEnable`, with the write data
straight from the register file's read port (`$rB`), stable through the cycle and changing only well after it, when
the instruction leaves the queue (hold is checked). Reset: the latches are open during reset while the execute
stage reads register index 15, which is 0, as write data (the documented reset values); the refresh divider's bit 7
(reset value 0x80) is ORed with the reset (a `clk_a` register, steady through the window). A CSR write costs one more execute cycle (none in the
benchmark kernels; `tests/system.s`, with four, runs the same 598 cycles: it is fetch-bound, and the extra cycle
hides behind fetch).

Timing: a written value appears in the middle of the access cycle, so readers that may use it in that cycle are
timed from the latch's opening (`scripts/ristretto.sdc` leaves `*u_cfg` out of the register file's two-cycle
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
one `LatchEnable` each instead).

## Clock-gated registers

Registers that load in some cycles and hold their value otherwise need a hold multiplexer in front of every
flip-flop (about 2,600-2,950 µm² a bit on the 1.5 µm library). In CsrUnit (the protection registers, `ecause`,
`eaddr`) and MemUnit (`maddr`, `mdata`) they are clocked through a clock gate instead (`clock_gating=True`, the default): `cells.ClockGate`, an inverter, a `lant1`
latch open while the clock is low and an `an2` (`gclk = clk & en_l`), so the enable only has to settle by the rising
edge and the gated clock can't glitch. `cells.ClockEnable` stands for one enable shared by registers:
`ce = ClockEnable(clk=clk, rst=rst, en=en, gating=gating)`, then `q <<= ce.reg(d)` per register; the gate is made once, at the first
`reg()`, and sharing is explicit (two objects make two gates). The gate's enable includes the reset, since Silicon's
registers reset synchronously. With `clock_gating=False`, `reg()` is an ordinary register with a clock enable.
When introduced (246 bits behind 10 gates, before the copy registers went): about 0.73 mm² of multiplexers saved,
the gates cost 0.07 mm² (core 23.33 → 22.33 mm² typical, 23.81 → 23.02 slow). The gated flip-flops see the clock
~2.2 ns late, which tightens hold on paths into them from ungated flip-flops (worst +1.4 ns typical).
The bus interface's request registers followed on 2026-12-04 (`BusIf(gating=)`): those loaded at the start of a bus
cycle (row, bank, wait states, access kind, DMA channel and tc: 22 bits, reset by `brst`) and at each accepted beat
(column, byte enables, write data: 29 bits, reset by `drst`) behind one gate each, the read registers `din_low` and
`nr_din_high` (8 bits each) behind gates on the pin clock (see "Read path"), and `rsp_data` (16 bits) on `clk_b`
(it loaded at every E1): about 0.22 mm² saved (typical). Left with multiplexers: groups of 1-2 bits (`owner`, `rnw`,
`drive_data`), where a gate costs more than it saves.

`ce.latch(d)` makes a latch instead (`load_latches=True`, the default; otherwise it is `reg()`): open from E1 to Q3 of
the cycles the enable is 1, through one shared `LatchEnable` cell. That only suits a register that no logic reads in
the cycle it is written and whose enable settles before E1 (half a cycle; the `LatchEnable`'s clock-gating check). Most load enables come from the decoder and settle at ~70 ns at the
slow corner (CSR writes 69.5, exceptions 71.4, a memory instruction starting 71.2), too late; `ll_addr`'s (the
`memll` load completing) settles at 18 ns, so `ll_addr` is a latch (30 bits, ~0.09 mm²). Its data comes from `maddr`;
hold at the latches' data pins is at least +6.2 ns.

Timing constraints (`scripts/ristretto.sdc`): paths from the data latches (register file, fetch queue, `ll_addr`) are
two-cycle paths (a latch's new value is first used in the next cycle), but not paths from the clock gates' own
latches (`*u_latch`), whose output must settle at the gate's AND while its clock is low.

## Multiplier

Iterative, most significant bits first: each step does acc = 2^k acc + x * (the top k bits of y), y <<= k, with
k = `mul_bits` (default 4), so a multiply takes 32/k steps after its decode cycle (9 cycles with k = 4; 33 with
k = 1, the previous design). The accumulator and the multiplier y are the memory unit's address and data registers,
x is read from the register file in every step (the instruction stays at the head of the queue). The shifted
accumulator and the k partial products (x AND one bit of the digit, shifted) go through a carry-save tree of 3:2
compressors to two operands, which the ALU's shared adder adds: one carry chain per step, as with k = 1. (Building
the partial product with its own adder, then accumulating, put two carry chains in series and failed the slow
corner by 10-18 ns for every k > 1.)

Measured (2026-12-03; opt kernels against k = 1, area typical; all sizes meet timing at both corners):

| k | Cycles per multiply | Area (flat) | Per-module total | Opt kernel cycles, geomean / total | Slow/large slack |
|---|---|---|---|---|---|
| 1 | 33 | 26.46 mm², 84,132 transistors | 30.35 mm² | - | +13.8 ns |
| 2 | 17 | 26.92, 85,415 | 30.80 | -6.1% / -4.2% | +12.3 ns |
| **4** | **9** | **27.99, 87,684** | **31.48** | **-9.5% / -6.3%** | +7.9 ns |
| 8 | 5 | 29.15, 91,157 | 33.20 | -10.8% / -7.2% | +12.2 ns |
| 16 | 3 | 31.38, 97,042 | 35.31 | -11.5% / -7.6% | +5.8 ns |
| 32 | 2 | 33.61, 103,106 | 37.74 | -11.7% / -7.7% | +3.9 ns |

With k = 4: `fir_q15` -43%, `bitops` -27%, `matmul` -20%, `int64` -19%; Ristretto takes 21.6% fewer cycles than
Espresso (13.4% with k = 1). Beyond 4 bits the returns flatten (multiplies stop being the bottleneck). The flat
totals vary by about ±0.5 mm² between synthesis runs; the per-module totals are steadier.

To do: FPGA builds should multiply with a plain `x * y` (one or two steps) that the tool maps onto DSP blocks; the
explicit carry-save tree, needed here because the step shares the ALU's adder, prevents that and maps poorly onto
LUTs. `run_tests.sh` compares cycle counts between the two configurations, which would then differ for multiplies.

## Parameters

`nram_base`, `has_multiply`, `has_shift` (as Espresso); `queue_words`, `min_burst` (fetch); `rf_latches`,
`queue_latches`, `clock_gating`, `load_latches` (the 1.5 µm structures: latch register file, latch fetch queue,
clock-gated registers, latch load registers; all default on), `dma_channels` (DMA controller, 0-4, default 4),
`refresh` (refresh generator, default on), `timer` (default on; CLI arguments 7, 8 and 9 after the output file,
independent of the build target), `csr_latches` (configuration registers in latches, default on, 10th; only with
`load_latches`, so FPGA builds keep flip-flops), `mul_bits` (multiplier bits per step: 1, 2, 4, 8, 16, 32; default 4;
11th; the same in every build), `gated_clocks` (see "Clocking", default on, 12th). FPGA builds turn the 1.5 µm
structures and the gated clocks off (`ristretto.py OUT.sv 8 4 0 0 0 0 4 1 1 0 4 0`): plain flip-flops on the pin
clock with clock enables, no library cells (the clock wrappers only as their behaviour). `scripts/run_tests.sh`
tests both configurations and checks that they run every program in the same number of cycles. (`cas_delay`, the 7th
argument until 2026-12-03, is gone with the 8 MHz clock.)

## Tried and not kept

**Tri-state multiplexers** (2026-12-01). The wide multiplexers as tri-state buses: every source bit drives a shared
wire through pdk_15's custom tri-state inverter `ivt1v0x05` (4 transistors, 4 tracks; kept in pdk_15), the selects
one-hot. The code is in `doc/experiments/tristate-muxes.diff.txt` (applies to the tree it was reverted to, anachron
`2024330`; `git apply`): `cells.TriBus` (n sources × w bits, optional groups joined by a NAND), a `tristate`
parameter (9th CLI argument), the register file's read ports, the fetch window, and the bus wire load in
`scripts/ristretto.sdc`.

- Where: the register file's two read ports (16 sources × 32 bits; as two half buses of 8 registers plus an idle
  constant-0 driver each, joined by a NAND per bit, index 15 = both idle) and the fetch window (3 × 8 sources × 17
  bits). Not the write-back multiplexer (on the critical path, priority selection to rebuild as one-hot) or the CSR
  read multiplexer (narrow, uneven sources: ~0.1 mm² at best).
- Area: core 21.68 → 20.70 mm², 68,687 → 64,920 transistors typical; 22.26 → 21.35 mm², 69,843 → 65,855 slow (1,560
  tri-state cells). Per module: register file 6.36 → 4.67 mm²; the fetch window 0.32 mm² in the flat synthesis (0.05
  per module).
- Timing (setup slack at flip-flops, 125 ns): typical improved slightly (large wire load +29.7 → +30.9 ns), the slow
  corner didn't close: medium +23.5 → +3.4 ns, **large +15.0 → -7.2 ns**. Register file only: -2.9 ns (one 16-source
  bus per port) and -10.8 ns (two half buses); the spread is mapping noise. The path: fetch window -> decode ->
  register read bus (8-11 ns at the slow corner) -> the 32-bit adder, which ABC mapped as a ripple chain of
  minimum-size NOR/inverter pairs (~60 ns): it sees the logic after a black-box bus cell as a new, short path and
  doesn't speed it up. A structurally fast adder (carry-select) would be needed to keep the buses.
- Lessons: (1) synthesis can't see loads through black-box cells, so a bus's select drivers and its receiver must be
  explicit, sized cells (minimum-size select inverters and a receiver merged into the logic behind it gave a 26 ns
  bus); (2) a bus's load is mostly the other drivers' drains (24.5 fF each, now the cell's output capacitance in
  Liberty): a 16-source bus was 0.70 pF / 6.7 ns slow, a half bus 0.4 pF / 3.6 ns; (3) STA times a tri-state cell's
  disable arc as an arrival on the bus, so it must measure when the cell lets go, not a pull resistor's RC (the first
  characterization gave 13.6 ns); (4) the pdk_15 flow ignores ABC's delay target (no `{D}` in its script; with one,
  the netlists didn't change either), so a tighter target is no remedy.
- Checked: each bus against the logic version gate by gate in iverilog (a model of the cell; random data and selects;
  never undriven or contended); the full test suite passed in both configurations with unchanged cycle counts.

**Multi-cycle shifter** (2026-12-03). A smaller shifter, run several times: `shift_levels` = L, a bidirectional
shifter of L levels shifting by up to 2^L - 1 bits per pass, the first pass in the decode cycle (shifts by less than
2^L stay single-cycle), further passes in an execute state that keeps the partial result in the memory unit's data
register (as the multiplier does) with a 5-bit remaining count; a shift took ceil(amount / (2^L - 1)) cycles. The code
is in `doc/experiments/multicycle-shifter.diff.txt` (applies to anachron `2cc65a3`: CLI arguments 13 `shift_levels`,
14 `shift_bidir`).

| Shifter | Shifter mm² | ALU mm² | Core (per-module total) | Opt kernel cycles, geomean / total | Worst kernels |
|---|---|---|---|---|---|
| 5 levels (kept: right shifter + bit reversal) | 1.03 | 3.51 | 30.67 mm², 93,820 transistors | - | - |
| 5 levels, bidirectional | 1.27 | 3.84 | 31.00 | 0 | - |
| 4 levels | 1.01 | 3.65 | 30.82 (+0.15) | +0.07% / +0.06% | int64 +0.7% |
| 3 levels | 0.75 | 3.41 | 30.58 (-0.09) | +0.5% / +0.4% | int64 +2.3%, crc32_table +1.8% |
| 2 levels | 0.52 | 3.16 | 30.32 (-0.35) | +4.5% / +2.5% | crc32_bitwise +19%, crc32_table +16% |
| 1 level | 0.24 | 2.75 | 29.92 (-0.75) | +17% / +10% | crc32_bitwise +94%, crc32_table +62% |

The loop's control (an input multiplexer on the shifter, the count register, an input on the data register) eats
most of the shifter's savings: only 2 or 1 level saves anything noticeable (1.2% or 2.6% of the core), at 4.5% or 17%
of performance. Per-module totals because the flat totals varied by up to ±0.5 mm² between runs (the bidirectional
5-level shifter, the same size as the kept one, came out +0.87 mm² there). A bidirectional shifter only pays at 3
levels or fewer; at 5 the right shifter with bit reversal is smaller. All variants passed the 48 random programs in
lockstep and the opt kernels, and met timing at both corners.
