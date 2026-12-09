What Ristretto implements
=========================

Ristretto is an implementation of the Brew ISA for the Anachron system, written from scratch to be small. This page is the contract it is built and tested against. It is not an ISA description: the ISA is in :code:`brew/docs_src`.

**Sources, in order of precedence:**

1. The instruction-set simulator (ISS), :code:`brew-binutils-gdb`: :code:`opcodes/brew-decode.c` (:code:`brew_sim_insn`: every instruction's semantics), :code:`sim/brew/interp.c` (:code:`sim_engine_run`, :code:`step`: instruction stepping, exceptions, mode changes), :code:`sim/brew/models.c` (the Anachron system model, named :code:`espresso`: memory map, protection, CSRs). The reference run is :code:`brew-none-elf-run --model espresso --environment operating`.
2. The system interface, the pages of this book (pins, clock, memory interface, memory map, exceptions, CSRs, peripherals), and the ISA documents in :code:`brew/docs_src`. Where the ISS is silent and the book had to decide, the case is listed in :doc:`iss_followups`: it marks a place where the ISS should say more.

Behaviour is defined at the architectural level: results, memory contents, exceptions and their CSR values, mode changes. Cycle timing is free (the ISS has none; Ristretto's is in :doc:`instruction_timing`) except for the external bus protocol, which must be what the Anachron system's memories and devices expect.

Programmer-visible state
------------------------

* :code:`$r0` … :code:`$r14` (32 bits; register index 15 is an escape in every field, never a register). Undefined after reset (the ISS sets :code:`$sp` to 0x01000000; tests must not depend on it).
* :code:`$spc` (SCHEDULER mode PC) and :code:`$tpc` (TASK mode PC), 32 bits each, bit 0 ignored for fetches. :code:`$pc` is whichever belongs to the current mode.
* The mode: SCHEDULER or TASK. Reset: SCHEDULER, :code:`$spc` = 0.
* The load-lock: one address and a valid bit (:code:`memll` sets, :code:`memsc` checks and clears; any mode change and reset clear it).
* CSRs (below).

The type-less variant only: every register is INT32. Register types do not exist in Ristretto.

Instruction length
------------------

From the first 16-bit word alone (:code:`brew_insn_len`, mirrored in :code:`brew/docs_src/check_isa.py:get_inst_len`): an immediate :code:`E` follows if D = f, or C = f and (B ≠ f or A = f), or C = e and A = f, or C < c and (B = f or A = f). :code:`E` is 16 bits (32-bit instruction) if D = f or A ≠ f, else 32 bits (48-bit instruction); without :code:`E` the instruction is 16 bits. So: branches and the short forms (B = f) have a 16-bit :code:`E`; the forms with A = f (binary ALU with a 32-bit constant, :code:`.00f`, :code:`20ef`…, absolute :code:`.e.f`/:code:`.f.f` memory references) a 32-bit :code:`E`. Prefix instructions and the extension groups (field D = C = 0xf, or the other :code:`UNKNOWN` patterns at the top of :code:`brew_sim_insn`) raise :code:`exc_unknown_inst`.

Instructions
------------

Field names: the first word is :code:`D C B A` (bits 15..12, 11..8, 7..4, 3..0); :code:`E` is the 16- or 32-bit immediate after it (16-bit :code:`E` is sign-extended to 32 bits). :code:`.` in a pattern means any value except 0xf. All arithmetic is 32-bit two's complement, wrapping.

.. list-table::
   :header-rows: 1
   :widths: 15 40 45

   * - Group
     - Patterns
     - Semantics (ISS)
   * - Software interrupts
     - :code:`0000` … :code:`7000`
     - :code:`fill`, :code:`break`, :code:`syscall`, :code:`swi 3` … :code:`swi 7`: raise :code:`exc_swi_0` … :code:`exc_swi_7`
   * - Mode
     - :code:`8000` :code:`stm`
     - switch to TASK mode (fetch continues at :code:`$tpc`)
   * - Power
     - :code:`9000` :code:`woi`, :code:`a000` :code:`pflush`
     - :code:`pflush`: no effect. :code:`woi`: no effect in the ISS; Ristretto waits for an interrupt (see :doc:`iss_followups`)
   * - Fence
     - :code:`.001` with bits 15..12 as flags
     - no effect (in-order, single master for the CPU)
   * - PC moves
     - :code:`.002` :code:`$pc <- $rD`, :code:`.003` :code:`$tpc <- $rD`, :code:`.004` :code:`$rD <- $pc`, :code:`.005` :code:`$rD <- $tpc`
     - :code:`$pc <- …` is a jump; writing :code:`$tpc` is a jump only in TASK mode. :code:`$rD <- $pc` reads the address of this instruction
   * - Load immediate
     - :code:`.00f` (48-bit), :code:`.0f0` (32-bit, E sign-extended)
     - :code:`$rD <- E`
   * - Unary
     - :code:`.01.` tiny, :code:`.02.` link, :code:`.03.` negate, :code:`.04.` not, :code:`.05.` bse, :code:`.06.` wse
     - :code:`$rD <- A` as 4-bit ones'-complement (−7 … 7), :code:`$rD <- $pc + 2A`, :code:`-$rA`, :code:`~$rA`, sign-extend byte / halfword of :code:`$rA`
   * - Binary ALU, register
     - :code:`.1..` xor, :code:`.2..` or, :code:`.3..` and, :code:`.4..` add, :code:`.5..` sub, :code:`.6..` :code:`<<`, :code:`.7..` :code:`>>`, :code:`.8..` :code:`>>>`, :code:`.9..` :code:`*`
     - :code:`$rD <- $rA op $rB`; shift amounts use the low 5 bits; :code:`*` keeps the low 32 bits
   * - Binary ALU, 32-bit immediate (field A = f)
     - :code:`.1.f` … :code:`.9.f`
     - :code:`$rD <- E op $rB` (shifts: :code:`E << $rB` etc.)
   * - Binary ALU, short immediate (field B = f)
     - :code:`.1f.` … :code:`.9f.`
     - :code:`$rD <- E op $rA`, except shifts: :code:`$rD <- $rA op E` (:code:`swap_short_ops`)
   * - Tiny add
     - :code:`.b..`
     - :code:`$rD <- $rB + A` (A as 4-bit ones'-complement)
   * - Jumps and calls
     - :code:`20ef`/:code:`20fe` :code:`$pc <- E`, :code:`30ef`/:code:`30fe` :code:`$tpc <- E`, :code:`40ef`/:code:`40fe` :code:`call E`
     - :code:`call`: :code:`$lr <- address of the next instruction`, :code:`$pc <- E`
   * - CSR
     - :code:`.0f8` :code:`$rD <- CSR[E]`, :code:`.0f9` :code:`CSR[E] <- $rD`
     - see `CSRs`_
   * - Tiny load/store
     - :code:`.c..` store, :code:`.d..` load
     - :code:`mem32[$fp or $sp (A bit 0) + sext(bits 7..1) × 4]`, 32-bit
   * - Load/store, :code:`.e..` (no offset) and :code:`.f..` (with E)
     - field B: 4 :code:`mem8`, 5 :code:`mem16`, 6 :code:`mem32`, 7 :code:`memll32`, 8 :code:`mem8 <-`, 9 :code:`mem16 <-`, a :code:`mem32 <-`, b :code:`memsc32 <-`, c :code:`smem8`, d :code:`smem16`
     - address :code:`$rA (+ E)`; field A = f means no base register (absolute :code:`E`). Loads zero-extend unless :code:`smem`. :code:`memsc`: store only if the lock is valid for this address, :code:`$rD <- 0` on success, 1 on failure; clears the lock
   * - Memory-indirect
     - field B = e: D = 1 :code:`inv32` (no effect), 2 :code:`$pc <- mem32[…]`, 3 :code:`$tpc <- mem32[…]`, 4 :code:`call mem32[…]`
     - as the PC moves above, the target loaded from memory
   * - Compare with zero
     - :code:`f00.` … :code:`f05.`, :code:`f08.` … :code:`f0d.`
     - :code:`if $rA ==, !=, <, >=, >, <= 0` (signed), :code:`$pc <- $pc + offset`. The :code:`f08`–:code:`f0d` forms are the same in the type-less variant
   * - Compare
     - :code:`f1..` :code:`==`, :code:`f2..` :code:`!=`, :code:`f3..` signed :code:`<`, :code:`f4..` signed :code:`>=`, :code:`f5..` :code:`<`, :code:`f6..` :code:`>=`; :code:`f9..` … :code:`fe..` the same
     - :code:`if $rB op $rA $pc <- $pc + offset`
   * - Bit test
     - :code:`f.f.` :code:`if $rA[bit] == 1`, :code:`f..f` :code:`if $rB[bit] == 0`
     - bit from field C: 0 1 2 3 4 5 6 7 8 9 14 15 16 30 31

Branch offsets: :code:`E` with its LSB moved to bit 16 (:code:`brew_unmunge_address`): range −65536 … +65534, relative to the branch's own address.

**Not implemented** (raise :code:`exc_unknown_inst`): :code:`popcnt` (:code:`.07.`), :code:`1 /` (:code:`.08.`), :code:`rsqrt` (:code:`.09.`), every type instruction (:code:`.0c.`, :code:`.0d.`, :code:`.0e.`, :code:`.a..`, :code:`80ef`, :code:`90ef`, bulk type load/store :code:`.e0.` … :code:`.e3.`, :code:`.f0.` … :code:`.f3.`), and every other :code:`UNKNOWN` encoding of :code:`brew_sim_insn`. Multiply (all :code:`.9..` forms) and shifts (:code:`.6..` … :code:`.8..`) raise it too when the core is built without them (:code:`has_multiply`, :code:`has_shift`), and :code:`csr_capability` reports that.

Exceptions, interrupts and modes
--------------------------------

* An exception in TASK mode (:code:`interp.c`, after :code:`brew_sim_insn`): the instruction has no effect (registers, memory and :code:`$tpc` unchanged; a faulting load leaves :code:`$rD` unchanged); :code:`csr_ecause` gets the cause; :code:`csr_eaddr` gets the logical target address for :code:`exc_unaligned`, :code:`exc_mem_av` and :code:`exc_inst_av`, the instruction's own address otherwise; the CPU switches to SCHEDULER mode and continues at :code:`$spc` (which still points after the :code:`stm` that entered TASK mode). :code:`$tpc` keeps pointing at the excepting instruction (also for :code:`syscall`: the scheduler steps over it).
* An exception in SCHEDULER mode: :code:`csr_ecause` and :code:`csr_eaddr` as above, then execution restarts at address 0 in SCHEDULER mode, like a reset (:doc:`boot`; the ISS stops instead: :doc:`iss_followups`).
* Interrupt (:code:`n_int`, level-sensitive, active low; :doc:`exceptions`; not modelled in the ISS): in TASK mode, taken between instructions as an exception :code:`exc_hwi` (:code:`csr_eaddr` = the address of the next instruction to execute, which is where :code:`$tpc` points); in SCHEDULER mode only :code:`csr_ecause <- exc_hwi`, execution continues.
* Causes: :code:`exc_reset` 0x00, :code:`exc_hwi` 0x10, :code:`exc_swi_0` … :code:`exc_swi_7` 0x20 … 0x27, :code:`exc_unknown_inst` 0x30, :code:`exc_type` 0x31 (never raised), :code:`exc_unaligned` 0x32, :code:`exc_inst_av` 0x40, :code:`exc_mem_av` 0x41.
* Alignment: 16-bit accesses on even addresses, 32-bit on multiples of 4, else :code:`exc_unaligned` (also in SCHEDULER mode). Instruction fetches ignore bit 0 of the PC.
* A mode change in either direction clears the load-lock.

Memory and protection
---------------------

* Physical addresses (the ISS's system model): bits 31..28 select wait states and are otherwise ignored; ROM at 0 (non-DRAM bus), DRAM at 0x0800_0000. The external bus decodes the rest (:doc:`memory`, "Memory map").
* SCHEDULER mode: logical = physical, no checks.
* TASK mode: fetches use :code:`csr_pmem_base`/:code:`csr_pmem_limit`, loads and stores :code:`csr_dmem_base`/:code:`csr_dmem_limit`. With :code:`a` = logical address & 0x0fff_ffff: an access violation (:code:`exc_inst_av` / :code:`exc_mem_av`, :code:`csr_eaddr` = the logical address) if :code:`a & ~1023 > limit`; otherwise physical = (:code:`a` + base) & 0x0fff_ffff. Base and limit keep bits 27..10.

CSRs
----

CSR addresses are 16 bits. In TASK mode an access to address :code:`x` goes to :code:`x | 0x8000` (:code:`brew_model_read_csr`), so TASK mode only reaches the 0x8000 page.

.. list-table::
   :header-rows: 1
   :widths: 15 30 15 10 30

   * - Address
     - Name
     - Access
     - Reset
     - Ristretto
   * - 0x0000
     - :code:`csr_ecause`
     - R, clears on read
     - 0
     - yes
   * - 0x0001
     - :code:`csr_eaddr`
     - R
     - undefined
     - yes
   * - 0x0080 … 0x0083
     - :code:`csr_pmem_base`, :code:`csr_pmem_limit`, :code:`csr_dmem_base`, :code:`csr_dmem_limit`
     - R/W, bits 27..10
     - 0
     - yes
   * - 0x0200
     - :code:`bus_if_cfg_reg`
     - R/W
     - 0x80
     - yes (external bus; not in the ISS)
   * - 0x0300 … 0x0310
     - DMA
     -
     -
     - yes (:doc:`dma`; not in the ISS)
   * - 0x0400 … 0x0402
     - timer
     -
     -
     - yes (:doc:`timer`; not in the ISS)
   * - 0x0500
     - :code:`spltbus_cfg`
     - R/W
     - 0
     - yes (:doc:`dma`, "Split-bus support"; not in the ISS)
   * - 0x8000
     - :code:`csr_mach_arch`
     - R
     - 0
     - yes (0, as the ISS)
   * - 0x8001
     - :code:`csr_capability`
     - R
     -
     - :code:`MUL_SUPPORT` bit 1, :code:`SHIFT_SUPPORT` bit 2 from the build options; :code:`FP_SUPPORT` bit 0 clear
   * - 0x8100 … 0x8110
     - event counters
     -
     -
     - not implemented (reads 0)

Reads of unimplemented CSRs return 0 and writes are ignored (the ISS aborts: :doc:`iss_followups`).

External interface
------------------

:code:`BrewV1Top`'s ports: :code:`clk`, :code:`rst`, :code:`dram` (:code:`ExternalBusIf`), :code:`drq[3:0]`, :code:`n_int`; build parameters include :code:`nram_base`, :code:`has_multiply`, :code:`has_shift`, :code:`dma_channels`, :code:`refresh`, :code:`timer` and :code:`split_bus` (:doc:`uarch`, "Parameters"). The bus protocol is the one in :doc:`memory`: 8-bit data on both halves of the core cycle, DRAM row/column multiplexing, two banks, refresh, non-DRAM cycles with internal (address bits 31..28) and external (:code:`n_wait`) wait states. The DMA pins (:code:`drq`, :code:`n_dack`, :code:`tc`) belong to the DMA controller (:doc:`dma`); in a build without one (:code:`dma_channels` 0) :code:`n_dack` and :code:`tc` stay inactive and :code:`drq` is ignored, except :code:`drq_0` as the split-bus request.

Extension points
----------------

The core's hooks for blocks outside it, and what uses them:

* A CSR port (address, read/write strobes, write data, read data with a "claimed" flag): the DMA controller (0x0300 … 0x0310), the timer (0x0400 … 0x0402) and split-bus support (0x0500), each with its own copy of the port, their read data and claims ORed.
* A bus-master request port into the bus interface's arbiter: the DMA controller.
* Interrupt inputs ORed with the synchronized :code:`n_int`: the DMA controller's and the timer's.
* Retirement strobes (instruction retired, its address, exception, register write): used by the test benches' lockstep trace; event counters (not implemented) would count them.
