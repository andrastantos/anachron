Microarchitecture
=================

Goal: the Brew ISA as specified in :doc:`spec`, with the Anachron system interface of these pages, in about 27 mm² of
cells on the 1.5 µm library (:code:`pdk_15/lib/vsclib_abn15.lib`), at 8 MHz (125 ns).

On this page and the implementation pages after it, source paths such as :code:`rtl/bus_if.py`, :code:`scripts/ristretto.sdc` or
:code:`tb/run.py` are relative to :code:`rtl/ristretto` in the anachron repository.

What the area is made of
------------------------

On the 1.5 µm library a flip-flop (:code:`dfnt1v0x2`, no reset, no enable) is 18 tracks = 6,636 µm²; a 2-input mux is about
4-5 tracks, a full adder about 9. Logic is cheap, storage is not: a deeply pipelined core
spends most of its area on flip-flops (pipeline registers, queue entries). At 125 ns per cycle there is time for
decode, register read, a 32-bit add and write-back in one cycle, so Ristretto spends logic depth instead of
registers.

Pipeline: two stages
--------------------

- **Fetch (F)**: fetches 16-bit words in bursts into an instruction queue. No instruction register: the execute stage
  decodes straight out of the queue's first three entries.
- **Execute (X)**: in one cycle, decodes the instruction at the head of the queue (once all its words are there),
  reads the register file, computes (ALU, shifter, branch condition and target), writes the result back and pops the
  instruction. Exceptions are precise by construction. Instructions that need more cycles keep X in a small state
  machine and the instruction stays at the head of the queue until it completes:

  - loads and stores (the address is registered in the first cycle; protection check, translation and the bus
    access follow; a load writes :code:`$rD` when its data arrives),
  - :code:`$pc <- mem32[…]`, :code:`call mem32[…]`,
  - multiply (iterative, :code:`mul_bits` bits per cycle, default 4: 9 cycles; reusing the memory unit's address and
    data registers and the shared adder; see :ref:`Multiplier <uarch-multiplier>`),
  - :code:`woi` (waits for an interrupt).

- Taken branches, :code:`stm`, exceptions: X pops the instruction, sets the new PC and flushes the queue; fetch restarts
  at the target in the next cycle.

Modules of the execute stage (one file each in :code:`rtl/`): :code:`Decode` (length, immediate, instruction classes,
register read addresses; its outputs are the :code:`DecodeIf` bundle), :code:`Alu` (operand selection, logic operations, the one
:code:`Adder` shared by the ALU, compares, addresses and multiply steps, the :code:`Shifter`), :code:`BranchCond`, :code:`PcUnit` (:code:`$spc`,
:code:`$tpc`, the mode, the next-PC and pc-relative adders, jump targets, the redirect address), :code:`MemUnit` (memory unit,
load lock, and the multiplier's registers), :code:`CsrUnit`, :code:`RegFile`; :code:`Execute` itself keeps the state machine,
exceptions, completion and the write-back multiplexer. The split is for structure and per-module area reports: the
flat synthesis optimizes across it (same area as one module), while a per-module synthesis
(:code:`pdk_15/scripts/hier15.sh`) can't, so its unit areas are upper bounds (together ~1.5 mm² above Execute
synthesized as one block).

Fetch
-----

- Queue: a circular buffer of :code:`queue_words` 16-bit entries (default 8) with a read window of three words for the
  execute stage. Each entry carries an access-violation flag (a fetch AV becomes :code:`exc_inst_av` when X reaches it).
  The entries are latches (:code:`queue_latches=True`, the default), open from E1 to Q3 (see :ref:`Clocking <impl_clocking-clocking>`): their data (the
  bus interface's response register, loaded at E1, and the AV flag) and enables (response valid, drop, AV push, write
  pointer) all come from flip-flops, the late redirect is left out of the enable (a word written into an entry a
  redirect empties is never used), and a word is counted at the next edge, so the execute stage only uses it once its
  latch has closed: no write register and no bypass. Fetch block 3.79 → 2.76 mm² when introduced.

In both the register file and the queue, the last gate of every latch enable is a library AND2 with :code:`clk_b` on one
input (:code:`rtl/cells.py`, :code:`LatchEnable`: :code:`an2v0x4` for the register file's 32-latch enables, :code:`an2v0x2` for the queue's;
until the 16 MHz clocking a NOR2 with the 8 MHz clock), instantiated explicitly rather than left to ABC: while :code:`clk_b`
is low it holds the enable closed whatever the decode does. Silicon writes a module's :code:`generate()` result as its whole
definition and instantiates it under its prefixed class name, so the module is a wrapper of that name: under :code:`PDK15`
(defined by the 1.5 µm flow, which also reads the library with :code:`read_liberty -lib`, so the cell is a black box; not
:code:`SYNTHESIS`, which FPGA tools define too) it instantiates the cell, otherwise (iverilog, Verilator) it is the gate's
behaviour. OpenSTA then checks each enable as a clock-gating check (setup before E1).

Every synthesis checks the latches (:code:`scripts/synth15.sh`): hold with propagated clocks (:code:`sta-hold-*.log`) and the
structure of every latch enable (:code:`latch-enables.txt`, :code:`pdk_15/scripts/check_latch_enables.py`: traced back gate by
gate, the enable must be held closed by a clock in one phase, each gate having an input pinned by the clock at its
controlling value).

- Bursts: a burst starts when the queue has room for at least :code:`min_burst` words (counting words still to arrive)
  and runs until the queue is full, the end of a 512-byte DRAM page, a taken branch, or the execute stage needing
  the bus for a data access (but not before the queue, counting words still to arrive, holds 4 words: otherwise the
  instruction after the access is incomplete and needs a burst of its own after it). The bus interface can end a burst after any beat; responses already on their way after
  a flush are dropped.
- TASK mode: the fetch address is translated once per burst (:code:`$tpc` + :code:`csr_pmem_base`, limit check at 1 KB
  granularity: a burst never crosses a 1 KB boundary because it stops at 512-byte pages).

Register file
-------------

15 × 32 latches (:code:`lant1`: 10 tracks against the flip-flop's 18, and no enable multiplexer), two combinational read
ports, one write port (:code:`rf_latches=True`, the default; :code:`False` gives flip-flops). The execute stage computes the
write data in the same cycle from register reads, so a latch can't be written in that cycle: the write port is
registered (37 flip-flops) and the selected latch is open from E1 to Q3 of the next cycle, its enable decoded from
flip-flops and gated with :code:`clk_b` by the AND2 cell described under Fetch. Its data is the registered write data
itself, which changes only after the next E0, a quarter cycle after the latch closed (with the 8 MHz clock the latch
closed at the edge where that register changed, and a falling-edge copy of it, 32 flip-flops, was needed for hold).
A read of the register being written in that cycle
takes the registered data (bypass), so the execute stage sees the same file as with flip-flops. For timing, paths
from the latches are two-cycle paths (:code:`scripts/ristretto.sdc`): a latch's new value is first used one cycle after it
opens. On the 1.5 µm library the file is 5.90 mm² against 9.43 with flip-flops.

Memory unit (part of X)
-----------------------

One address register and one data register, shared with the multiplier. Alignment check on the logical address,
TASK-mode limit check and base addition, then one or two bus beats (32-bit = two 16-bit beats in one burst).
:code:`memll`/:code:`memsc`: one lock register (address and valid bit). The access's size, kind and destination register come
from the live decode in every cycle of the access, and the return address of :code:`call mem32` from the PC unit's next-PC:
the instruction stays at the head of the queue and the PC doesn't advance until it completes, so no registers copy
them (that saved 45 flip-flops, ~0.3 mm²; it puts the decoder into the memory-fault → exception → redirect path,
which still has 9.6 ns of slack at the slow corner).

.. _uarch-multiplier:

Multiplier
----------

Iterative, most significant bits first: each step does acc = 2^k acc + x * (the top k bits of y), y <<= k, with
k = :code:`mul_bits` (default 4), so a multiply takes 32/k steps after its decode cycle (9 cycles with k = 4; 33 with
k = 1, the previous design). The accumulator and the multiplier y are the memory unit's address and data registers,
x is read from the register file in every step (the instruction stays at the head of the queue). The shifted
accumulator and the k partial products (x AND one bit of the digit, shifted) go through a carry-save tree of 3:2
compressors to two operands, which the ALU's shared adder adds: one carry chain per step, as with k = 1. (Building
the partial product with its own adder, then accumulating, put two carry chains in series and failed the slow
corner by 10-18 ns for every k > 1.)

Measured (2026-12-03; opt kernels against k = 1, area typical; all sizes meet timing at both corners):

.. list-table::
   :header-rows: 1

   * - k
     - Cycles per multiply
     - Area (flat)
     - Per-module total
     - Opt kernel cycles, geomean / total
     - Slow/large slack
   * - 1
     - 33
     - 26.46 mm², 84,132 transistors
     - 30.35 mm²
     - -
     - +13.8 ns
   * - 2
     - 17
     - 26.92, 85,415
     - 30.80
     - -6.1% / -4.2%
     - +12.3 ns
   * - **4**
     - **9**
     - **27.99, 87,684**
     - **31.48**
     - **-9.5% / -6.3%**
     - +7.9 ns
   * - 8
     - 5
     - 29.15, 91,157
     - 33.20
     - -10.8% / -7.2%
     - +12.2 ns
   * - 16
     - 3
     - 31.38, 97,042
     - 35.31
     - -11.5% / -7.6%
     - +5.8 ns
   * - 32
     - 2
     - 33.61, 103,106
     - 37.74
     - -11.7% / -7.7%
     - +3.9 ns

With k = 4: :code:`fir_q15` -43%, :code:`bitops` -27%, :code:`matmul` -20%, :code:`int64` -19%. Beyond 4 bits the returns flatten (multiplies stop being the bottleneck). The flat
totals vary by about ±0.5 mm² between synthesis runs; the per-module totals are steadier.

To do: FPGA builds should multiply with a plain :code:`x * y` (one or two steps) that the tool maps onto DSP blocks; the
explicit carry-save tree, needed here because the step shares the ALU's adder, prevents that and maps poorly onto
LUTs. :code:`run_tests.sh` compares cycle counts between the two configurations, which would then differ for multiplies.

CSRs and system
---------------

:code:`csr_ecause`, :code:`csr_eaddr`, the four protection registers, :code:`bus_if_cfg_reg`, :code:`csr_mach_arch`, :code:`csr_capability`.
An extension port (address, strobes, data, "claimed"): the DMA controller's and the timer's CSRs (each block
gets its own copy of the port, and their read data and claims are ORed); event counters would attach there too (not
implemented). :code:`n_int` is
synchronized with two flip-flops, and so is the reset: every register resets synchronously, so :code:`rst` must meet
setup and hold like data and reach all registers in the same cycle; the two flip-flops (without reset) delay its
assertion and release by two cycles, and everything else resets from their output (:code:`trace_rst` for test benches).

Parameters
----------

:code:`nram_base` (:ref:`Memory map <memory-memory-map>`), :code:`has_multiply`, :code:`has_shift`; :code:`queue_words`, :code:`min_burst` (fetch); :code:`rf_latches`,
:code:`queue_latches`, :code:`clock_gating`, :code:`load_latches` (the 1.5 µm structures: latch register file, latch fetch queue,
clock-gated registers, latch load registers; all default on), :code:`dma_channels` (DMA controller, 0-4, default 4),
:code:`refresh` (refresh generator, default on), :code:`timer` (default on; CLI arguments 7, 8 and 9 after the output file,
independent of the build target), :code:`csr_latches` (configuration registers in latches, default on, 10th; only with
:code:`load_latches`, so FPGA builds keep flip-flops), :code:`mul_bits` (multiplier bits per step: 1, 2, 4, 8, 16, 32; default 4;
11th; the same in every build), :code:`gated_clocks` (see :ref:`Clocking <impl_clocking-clocking>`, default on, 12th). FPGA builds turn the 1.5 µm
structures and the gated clocks off (:code:`ristretto.py OUT.sv 8 4 0 0 0 0 4 1 1 0 4 0`): plain flip-flops on the pin
clock with clock enables, no library cells (the clock wrappers only as their behaviour). :code:`scripts/run_tests.sh`
tests both configurations and checks that they run every program in the same number of cycles. (:code:`cas_delay`, the 7th
argument until 2026-12-03, is gone with the 8 MHz clock.)
