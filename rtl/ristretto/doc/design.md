# Ristretto: microarchitecture

Goal: the Brew ISA as specified in `spec.md`, with Espresso's external interface, in about half of Espresso's cell
area on the 1.5 µm library (`pdk_15/lib/vsclib_abn15.lib`: Espresso is 55.1 mm² of cells), at 8 MHz (125 ns).

## What the area is made of

On the 1.5 µm library a flip-flop (`dfnt1v0x2`, no reset, no enable) is 18 tracks = 6,636 µm²; a 2-input mux is about
4-5 tracks, a full adder about 9. Logic is cheap, storage is not: Espresso has 2,948 flip-flops (19.6 mm², 36% of its
area), most of them pipeline registers, queue entries, DMA, timer and event counters. At 125 ns per cycle there is
time for decode, register read, a 32-bit add and write-back in one cycle (Espresso's worst path is ~57 ns at the
typical corner), so Ristretto spends logic depth instead of registers.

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
  - multiply (iterative, 1 bit per cycle, reusing the memory unit's address and data registers),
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
  The entries are latches (`queue_latches=True`, the default), transparent while the clock is low: their data (the
  bus interface's falling-edge response register, the AV flag) and enables (response valid, drop, AV push, write pointer) all
  come from flip-flops, the late redirect is left out of the enable (a word written into an entry a redirect empties
  is never used), and a word is counted at the next edge, so the execute stage only uses it once its latch has
  closed: no write register and no bypass. The data must be stable until half a cycle after the latch closes, for
  the same hold reason as in the register file: the response is a falling-edge register (see "Read path" under the
  bus interface), and the AV flag has a falling-edge copy. Fetch block 3.79 → 2.76 mm².

In both the register file and the queue, the last gate of every latch enable is a library NOR2 with the clock on one
input (`rtl/cells.py`, `LatchEnable`: `nr2v1x4` for the register file's 32-latch enables, `nr2v1x2` for the queue's),
instantiated explicitly rather than left to ABC: while the clock is high it holds the enable closed whatever the
decode does. Silicon writes a module's `generate()` result as its whole definition and instantiates it under its
prefixed class name, so the module is a wrapper of that name: under `PDK15` (defined by the 1.5 µm flow, which
also reads the library with `read_liberty -lib`, so the cell is a black box; not `SYNTHESIS`, which FPGA tools define too) it instantiates the cell, otherwise (iverilog,
Verilator) it is the NOR's behaviour. OpenSTA then checks each enable as a clock-gating check (setup before the clock
falls: 32.5 ns slack at the slow corner, large wire load).

Every synthesis checks the latches (`pdk_15/scripts/synth15.sh`): hold with propagated clocks (`sta-hold-*.log`) and
the structure of every latch enable (`latch-enables.txt`, `pdk_15/scripts/check_latch_enables.py`: traced back gate
by gate, the enable must be held closed by the clock while it is high, each gate having an input pinned by the clock
at its controlling value).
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
registered (37 flip-flops) and the selected latch is transparent while the clock is low in the next cycle, its
enable decoded from flip-flops and gated with the clock by the NOR2 cell described under Fetch. Its data is a falling-edge copy of the write data
(32 more flip-flops), stable from the latch opening until half a cycle after it closes: the latch closes late, after
the clock has gone through the gating gate and the enable's buffer tree, so data taken from the rising-edge register
would violate hold (it did, by 5-12 ns with propagated clocks). A read of the register being written in that cycle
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
`bus_if.py` docstring): DRAM page-mode bursts with both clock edges, two banks with the size and swap settings of
`bus_if_cfg_reg`, RAS-only refresh from an 8-bit divider, non-DRAM cycles (8-bit, internal wait states from address
bits 31..28 plus `n_wait`). Requesters in priority order: refresh, (DMA: port reserved), data, fetch.

The bus interface is the one part that follows Espresso's closely: the pin waveforms fix its behaviour, and it was
written from those waveforms and from the edge choices in Espresso's `bus_if.py` (read as documentation), so its
state machine has Espresso's structure without the DMA and external-master states. An independent design could
save some of its area; not done yet.

**DRAM pin timing** (`scripts/ristretto_io.sdc`, `scripts/io_timing.sh SYNTH_DIR [LIB] [WIRE_LOAD]`, run by
`synth15.sh`): the CAS pins carry the clock through gates, so they are generated clocks; read data is constrained from
CAS falling, the address and write data against it, t_AA and t_RAC through a measured core input delay. `io_timing.sh`
prints the largest DRAM parameters the netlist allows (at the core's pins; pad and board delays are SDC parameters).

The column address and the write data change at the clock edge on which their CAS falls (on a double-pumped bus
the address can't move to the other edge: it would race CAS1's hold instead, and no clock edge falls between the two).
So each CAS falls `cas_delay` delay cells after its clock edge (`cells.DramCas`: the clock and a delayed copy into
the CAS gate, which falls when both have fallen and rises with the clock, so the read data is still sampled where
CAS rises). STA's early clock arrival through such a gate is the undelayed input, which can't end a fall on its own,
so the setup checks against CAS falling (t_ASC, t_DS) run in a pass of their own with those inputs disabled.
At 8 MHz, large wire load, typical / slow corner, by `cas_delay`:

| | 0 | 2 | 3 (default) | 4 |
|---|---|---|---|---|
| t_CAC <= | 55.3 / 53.5 | 51.5 / 47.1 | 47.6 / 42.5 | 46.7 / 40.2 |
| t_ASC margin | -3.5 / -4.9 | +3.2 / +4.6 | +5.6 / +8.1 | +8.0 / +11.6 |
| t_DS margin | -2.0 / -2.9 | +4.7 / +6.6 | +6.8 / +9.4 | +8.9 / +12.3 |

(ns, minus pad and board delays; the margins also absorb the address bus's extra board delay over CAS, the SDC's
`ristretto_addr_skew`). The typical library is the fastest corner characterized; a faster one shrinks the delay and
the address path alike. t_AA <= 51.7 and t_RAC <= 118.4 (slow) don't change. The cost besides t_CAC: the CAS pulse
is the delay shorter (half a cycle minus ~10 ns at slow) and three delay cells (~0.01 mm²).
The t_CAC column for 3 is measured with the falling-edge response register (below), which puts a multiplexer between
the high-byte data pins and their sampling register; the other columns are from before it (it costs 1.1-1.5 ns).

**Read path.** A DRAM beat's low byte is sampled at the end of its column cycle C (`din_low`, rising edge), the high
byte in the middle of C+1 (CAS1 falls at the start of C+1). The response register `rsp_data` is a falling-edge
register loaded in the middle of C+1, from `din_low` and the high-byte pins directly (non-DRAM beats: from `din_low`
and `nr_din_high`, both loaded by the end of C), and the response is valid in C+1. Its consumers:
- the fetch queue's latches, open in the low phase of C+1: the data is there when they open and stays until the
  middle of C+2, half a cycle after they close, so the queue needs no copy of its own; a fetched word can be decoded
  in C+2;
- the memory unit: load data into the register file's write register, `mdata` (first half of a 32-bit load) and the
  PC (memory-indirect jumps) at the end of C+1, half-cycle paths (40.5 ns slack at the slow corner, large wire load).
The beat's byte enables are held in a register (`rsp_be`) for C+1, where `byte_en` already shows the next beat's.
Before (2026-12-01) the response was a rising-edge register loaded at the end of C+1 and valid in C+2, and the queue
kept a falling-edge copy of it: every read was a cycle longer, and 24 more flip-flops. The change saves a cycle on
every refill after a taken branch or exception and on every load: opt kernels (-O2) -5.8% cycles (geometric mean;
-2.1 to -9.0% each), random programs -1.35%. Faster fetch makes loads and stores reach execute earlier, so they cut
the running burst earlier; the burst rule under Fetch (4 words) keeps that from leaving the next instruction
incomplete (without it `sort_insertion` ran 16% slower).

**Glitch-free strobes and reset.** RAS, `n_nren` and `n_we` come straight from flip-flops; each CAS pin is
`(clk | clk_d | win_a | win_b) & nr_n_cas` (CAS1 with `~clk`, `~clk_d`), instantiated as library cells
(`cells.DramCas`) so synthesis can't restructure it. Its window inputs are a flip-flop and its copy on the other
edge, so in every reachable transition its inputs change in one direction, or a steady input holds the gate (checked
with every arrival order over the simulation's gate transitions, resets included). Every synthesis checks the
structure (`scripts/check_strobes.py`, run by `synth15.sh`): each edge-sensitive pin's cone must reach only
flip-flops and the clock, through unate cells, with each source reaching the pin in one polarity. Reset in a DRAM burst (`first`, `middle`) ends it the way a dropped
request does: the request is masked, the beat in flight completes, then precharge and idle; the state machine and
the pin registers reset outside a burst (`brst`), the access's own registers (address, write data, direction) once
the bus is idle (`drst`). An immediate reset cut CAS0 short (a runt of ~2.7 ns while RAS was low: a byte written
with whatever was on the bus). Checked with resets injected in every bus state (1 and 4 cycles; `tb/reset_test.py`, part of
`run_tests.sh`): no hazard, CAS low only with RAS low, RAS, WE and the data drive steady at CAS edges. Non-DRAM cycles and refresh are cut at the reset
edge (clean edges). The test system's DRAM model no longer resets its row latch (`rtl/espresso/fpga_system.py`;
a DRAM chip has no reset).

## CSRs and system

`csr_ecause`, `csr_eaddr`, the four protection registers, `bus_if_cfg_reg`, `csr_mach_arch`, `csr_capability`.
An extension port (address, strobes, data, "claimed") for the timer, DMA and event counters later. `n_int` is
synchronized with two flip-flops, and so is the reset: every register resets synchronously, so `rst` must meet
setup and hold like data and reach all registers in the same cycle; the two flip-flops (without reset) delay its
assertion and release by two cycles, and everything else resets from their output (`trace_rst` for test benches).
Espresso's `BrewV1Top` has the same synchronizer.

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

`ce.latch(d)` makes a latch instead (`load_latches=True`, the default; otherwise it is `reg()`): open in the low phase
of the cycles the enable is 1, through one shared `LatchEnable` cell, closing at the rising edge. That only suits a
register that no logic reads in the cycle it is written and whose enable settles before the clock falls (half a
cycle; the `LatchEnable`'s clock-gating check). Most load enables come from the decoder and settle at ~70 ns at the
slow corner (CSR writes 69.5, exceptions 71.4, a memory instruction starting 71.2), too late; `ll_addr`'s (the
`memll` load completing) settles at 18 ns, so `ll_addr` is a latch (30 bits, ~0.09 mm²). Its data comes from `maddr`;
hold at the latches' data pins is at least +6.2 ns.

Timing constraints (`scripts/ristretto.sdc`): paths from the data latches (register file, fetch queue, `ll_addr`) are
two-cycle paths (a latch's new value is first used in the next cycle), but not paths from the clock gates' own
latches (`*u_latch`), whose output must settle at the gate's AND within the low phase.

## Parameters

`nram_base`, `has_multiply`, `has_shift` (as Espresso); `queue_words`, `min_burst` (fetch); `rf_latches`,
`queue_latches`, `clock_gating`, `load_latches` (the 1.5 µm structures: latch register file, latch fetch queue,
clock-gated registers, latch load registers; all default on), `cas_delay` (delay cells before the CAS pins'
falling edges, default 3). FPGA builds turn all five off (`ristretto.py OUT.sv 8 4 0 0 0 0 0`): plain flip-flops on
one clock, no library cells. `scripts/run_tests.sh` tests both configurations and checks that they run every program
in the same number of cycles.
