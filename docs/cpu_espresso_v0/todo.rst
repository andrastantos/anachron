Appendix F: Todo
================

Espresso V0
-----------

These are not implemented at the moment:
- Wait-state coding should be XOR-ed by 4'b1111, instead of x-1
- CSR bus should come off of he bus-interface (but that means a 32-bit interface to memory unit)
- Should really have registers on the input of the stages as opposed to on the outputs
- we should hold the last address and data for an extra half clock-cycle (at least) after the termination of the cycle.
- Exception signalling should become enumeration instead of one-hot encoded.

.. todo:: MEMSC returns a value! I don't think GAS is properly doing this, but I'm sure Espresso V0 doesn't.

.. todo:: implement proper MEMLL MEMSC behavior: Espresso V0 should implement MEMLL and MEMSC instructions in the same way as the ISA simulator does: a single lock-address and a valid bit stored on MEMLL and checked on MEMSC. Any change in operating mode (SCHEDULER->TASK or TASK->SCHEDULER) clears the valid bit. RESET should also clear the valid bit.


Toolchain
---------

.. todo:: We'll need to make sure we use sign-extend loads appropriately: apparently Moxie didn't have sign-extend loads

.. todo:: brew.opt needs to be updated to actually generate mfloat and mno-float options.

.. todo:: add floating point instructions (probably for something like fastmath only)

.. todo:: figure out if we really need 'upper' version of multiplies and how to efficiently use them. Right now 64-bit multiplies are borken, I think.

.. todo::
   we probably want to control register allocation order. Some comment from code::

      /* The order in which registers should be allocated.
         It is better to use the registers the caller need not save.
         Allocate r0 through r3 in reverse order since r3 is least likely
         to contain a function parameter; in addition results are returned
         in r0.  It is quite good to use lr since other calls may clobber
         it anyway.  */
      #define REG_ALLOC_ORDER						\

.. todo::
   we should use this::

      CALL_REALLY_USED_REGISTERS instead of CALL_USED_REGISTERS -> that's legacy.

.. todo::
   there's a GCC macro: :code:`__REGISTER_PREFIX__`. If there's a GAS equivalent, maybe we can coerce GAS expression parser to stop at register names? I actually think this is outdated. I have a completely re-written parser at this point which doesn't depend on the demented GAS expression parser. It identifies expression boundaries on its own and calls the GAS parser for only the appropriate segments.

.. todo:: we need a predefined macro for -msoft-float

Espresso V0
-----------

Seriously think through page size: right now base and limit registers are 1k aligned. That works well for memory-constrained systems, but will be hell to emulate with an MMU. 4k alignment is actually something that can be programmed into an MMU.

Update :code:`roadmap.rst` with whatever the conclusion is.

Retiring Espresso V0
--------------------

Espresso V0 is being retired; Ristretto (:code:`rtl/espresso`) replaces it as the Anachron system's CPU. This section lists the Espresso V0 problems that are still open, the differences a user of the core, its documentation or its test benches will meet when moving to Ristretto, and what in the repository depends on Espresso V0. (Written 2026-12-08 from both cores' RTL, the shared system model, these documents and Ristretto's :code:`doc/design.md`, :code:`doc/spec.md` and :code:`doc/iss_followups.md`.)

Open problems in Espresso V0
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Espresso V0 has 17 known unfixed problems: 7 confirmed in its RTL, 5 in its documentation or test system, and 5 that are likely (Ristretto's bus interface copied Espresso V0's structure and had them) but were never checked on Espresso V0 itself. Ristretto fixes or avoids all of them except the untested :code:`sw_new` ROM (#11) and the XOR wait-state coding idea of #12, which it doesn't take up either. Problems already fixed (memory-indirect jumps, anachron :code:`6b5d63b`; the fetch burst hold, :code:`cfd2ad2`; :code:`has_multiply` passed as :code:`has_shift`, :code:`9f323ae`; the SDC port names, :code:`7d0321d`; :code:`n_we` during bus-master grants, :code:`db00689`) are left out.

Confirmed in the RTL
^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 3 40 25 25

   * - #
     - Problem
     - Evidence
     - Ristretto
   * - 1
     - **MEMSC never reports success or failure, and MEMLL sets no lock** (the two todos at the top of this page). :code:`memll` is a plain load; :code:`memsc` always stores and writes :code:`$rD` from the memory unit's store output (:code:`execute.py` line 704), not a success code. What value that is wasn't determined: GCC's atomics retry until :code:`$rD` is 0, so unless it is 0 they never exit, and if it is, no conflict is ever detected.
     - :code:`decode.py` lines 290-329 (:code:`memsc` has a result register); :doc:`unimplemented_features`
     - Lock address and valid bit, cleared by :code:`memsc`, mode changes and reset (:code:`ll_addr`)
   * - 2
     - **DMA write cycles assert CAS at the start of the cycle**, before the peripheral drives the data, so the DRAM latches whatever is on the bus.
     - :code:`bus_if.py` "BUG BUG BUG" at :code:`nr_cas_logic`; the TODO in :doc:`external_bus_timing`
     - CAS falls only in :code:`dma_last`, after the wait states; a write cycle takes as many cycles as a read (its CAS is a cycle shorter)
   * - 3
     - **The DMA interrupt is not connected.** :code:`cpu_dma.py` produces :code:`interrupt`; :code:`BrewV1Top` ORs only :code:`n_int` and the timer into the core.
     - :code:`brew_v1.py` line 175
     - ORed into the core's interrupt request
   * - 4
     - **DMA config reads back in a different bit order and without int_enable.**
     - :code:`cpu_dma.py` register map
     - Reads back as written
   * - 5
     - **The refresh period is the divider + 1 cycles, and only one refresh can be owed.** The counter stops while a refresh waits, so a long burst or bus-master grant lowers the refresh rate. Reading :code:`bus_if_cfg_reg` bits 7..0 returns the running count, not the divider.
     - :code:`bus_if.py` lines 220-256
     - Exact period, up to 3 owed refreshes, the divider reads back
   * - 6
     - **The timer answers at every CSR address 0x04xx** (only address bits 15..8 and 1..0 are decoded), with an empty fourth register.
     - :code:`apb_timer.py` decode
     - The three documented addresses only
   * - 7
     - **The system deadlocks with all-zero power-on values** in Verilator (some register depends on its power-on value; iverilog's X propagation hides it). Not root-caused.
     - Ristretto test bench bring-up, 2026-11-29
     - Every register reset; random power-on values in every test run

Documentation and test system
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 3 40 25 25

   * - #
     - Problem
     - Where
     - Ristretto
   * - 8
     - :doc:`dma` lists the DMA registers at the old memory map (0x400_0c00); :doc:`address_translation` gives the protection registers at 0x400_0000 + offsets (CSRs 0x80-0x83 in the RTL). :doc:`dma` still says "Espresso V0 contains a 4-channel DMA controller" while describing Ristretto-only split-bus behaviour.
     - :doc:`dma`, :doc:`address_translation`
     - Ristretto's own :code:`doc/system.md` (DMA registers at CSRs 0x0300-0x0310, protection at CSRs 0x80-0x83); these pages are unchanged
   * - 9
     - :doc:`csr_summary` marks :code:`csr_eaddr` as clear-on-read and :code:`csr_ecause` as read-only; the RTL and the ISS clear :code:`csr_ecause` on read. :doc:`exceptions` says both clear.
     - :doc:`csr_summary`, :doc:`exceptions`
     - Follows the RTL and the ISS (:code:`csr_ecause` clears on read, :code:`csr_eaddr` doesn't), and :code:`doc/system.md` says so; these pages are unchanged
   * - 10
     - :doc:`external_bus_timing` has no row-address setup (t_ASR), column setup (t_ASC) or write-data setup (t_DS) figures; the waveforms show them changing on the strobe edge.
     - :doc:`external_bus_timing`
     - Quarter-cycle margins, checked by :code:`ristretto_io.sdc`; :code:`doc/system.md` "Bus cycle timing" has diagrams from a simulation with t_ASR, t_ASC, t_DS and the other DRAM parameters
   * - 11
     - The :code:`sw_new` ROM ends after ~160 µs with exit code :code:`x` on the RTL test bench. Not investigated.
     - CLAUDE.md, run-time environments
     - Not run on Ristretto yet
   * - 12
     - Items of the list at the top of this page never done: wait-state coding as XOR instead of minus one, and holding address and data half a cycle after a non-DRAM cycle ends (devices with hold-time requirements).
     - This page; :code:`bus_if.py` line 120
     - Same wait-state coding. After a non-DRAM cycle's strobes rise Ristretto holds the write data at least 1¼ cycles, the address 1¾ and :code:`n_we` until the next cycle (:code:`nr_last` plus an idle cycle; not checked on Espresso V0)

Likely, not checked on Espresso V0
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 3 40 25 25

   * - #
     - Problem
     - Why likely
     - Ristretto
   * - 13
     - **The row address has ~0 setup to RAS / n_nren** at the pins and negative setup at the DRAM: the address switches to the row on the edge where RAS falls.
     - Same structure as Ristretto's bus interface before 2026-12-08, which failed the new test-bench check at its first DRAM cycle
     - :code:`row_early` at Q3: t_ASR 22.6 ns (slow corner, worst loads, with pads)
   * - 14
     - **The column address and write data change on the edge where their CAS falls** (t_ASC and t_DS about -3 to -5 ns at the slow corner).
     - Inherited by Ristretto's 8 MHz bus interface and measured there (2026-11-30)
     - Changed at Q1/Q3, a quarter cycle from every strobe edge
   * - 15
     - **A reset during a DRAM burst cuts CAS to a runt** (~2.7 ns), writing a garbage byte: the bus FSM resets to idle at once.
     - :code:`bus_if.py` :code:`fsm.reset_value`; Ristretto's copy of the structure did it
     - The burst ends like a dropped request; checked in every bus state by :code:`reset_test.py`
   * - 16
     - **n_dack and tc take any value at power-on** until the first bus cycle; :code:`tc` is registered at every cycle start from the DMA request, not gated to DMA cycles.
     - :code:`bus_if.py` lines 331, 481; Ristretto's DMA test caught spurious acknowledges from random power-on state
     - Reset at once; :code:`tc` only on a block's last transfer
   * - 17
     - **The DRAM margins at 8 MHz are untimed**: no I/O constraints or pad analysis exist for Espresso V0.
     - Never set up
     - :code:`io_timing.sh`, :code:`dram_margins.sh`: -80 parts fit the worst configuration

Differences between Espresso V0 and Ristretto
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Ristretto runs the same software at half Espresso V0's area and in 21.6% fewer cycles (opt kernels, -O2, geometric mean, measured 2026-12-03), but it is not a drop-in replacement. Three differences break a system or software built for Espresso V0: the clock pin runs at twice the core frequency, there are four new RAS pins, and the event counters are gone. Everything else is either invisible to software or a bug fix.

Breaking changes
^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 12 28 30 30

   * - Area
     - Espresso V0
     - Ristretto
     - Who must change
   * - Clock pin
     - :code:`clk` = core clock (8 MHz target); both edges used
     - :code:`clk` = 2 × core clock (16 MHz for 8 MHz); a power-on flip-flop picks the cycle start
     - Board / FPGA clocking; the test bench drives :code:`clk16`
   * - RAS pins
     - :code:`n_ras_a`, :code:`n_ras_b` outputs
     - Adds :code:`n_ras_a_en`, :code:`n_ras_b_en` (driver enables) and :code:`n_ras_a_in`, :code:`n_ras_b_in` (pin levels back in)
     - Pad ring / FPGA wrapper; without split bus, tie the enables on and loop the outputs back
   * - Event counters
     - 8 × 32-bit counters at CSRs 0x81xx (:doc:`event_counters`)
     - None (the CSR extension port is the hook)
     - Software that reads 0x81xx
   * - MEMSC
     - No lock, :code:`$rD` not a success code (#1)
     - Real load-lock; :code:`$rD` is 0 on success, 1 on failure
     - None; atomics start working
   * - Split-bus mode
     - None
     - :code:`spltbus_cfg` CSR 0x0500; DMA channel 0's :code:`drq_0`/:code:`n_dack_0` can become a bank-and-I/O-window bus request (:doc:`dma`)
     - Opt-in; channel 0 is unavailable for DMA while enabled

Pipeline and performance
^^^^^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 16 42 42

   * -
     - Espresso V0
     - Ristretto
   * - Structure
     - Fetch (instruction buffer, 11-entry queue, assembler), decode, register file with reservation scoreboard, two execute stages, memory
     - Two stages: fetch into an 8-word queue; execute decodes, reads, computes and writes back in one cycle straight from the queue
   * - Result latency
     - 3 cycles (dependent ALU operations stall)
     - 1 cycle
   * - Loads
     - 32-bit: issue stalls 3 cycles, result latency 6
     - Multi-cycle state in execute; the response is usable one cycle after the bus beat
   * - Taken branch
     - ~9 cycles (refill)
     - Queue flush; fetch restarts at the target in the next cycle
   * - Multiply
     - Pipelined multiplier (11% of Espresso V0's area), blocks the next instruction one cycle
     - Iterative, 4 bits per step: 9 cycles
   * - Shifter
     - Barrel shifters in execute
     - One right shifter with bit reversal for left shifts, single cycle
   * - Fetch bursts
     - End at 256-byte pages
     - End at 512-byte DRAM pages; a data access doesn't cut a burst below 4 queued words
   * - CSR writes
     - One execute cycle
     - Two-phase (setup + access cycle), one extra cycle
   * - Cycles, opt kernels (-O2, geometric mean)
     - 1.00
     - 0.784

Bus interface
^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 16 42 42

   * -
     - Espresso V0
     - Ristretto
   * - Strobe edges
     - RAS/CAS on the core clock's edges; column address and write data change with CAS
     - Strobes at E0/E1, column address and write data at Q1/Q3 (a quarter cycle from every strobe edge)
   * - Row address
     - Switches with RAS (t_ASR ≈ 0)
     - Shown from Q3 of the previous cycle (:code:`row_early`); a late request from idle waits a cycle
   * - Reset in a burst
     - Immediate FSM reset (runt CAS likely)
     - The beat completes, then precharge, then idle
   * - DMA cycles
     - CAS at cycle start for writes too
     - Write CAS only in the last cycle, after the wait states (same cycle count as a read)
   * - Bus-master grant
     - :code:`n_dack` low while the request is up
     - Same; granted only from idle after RAS/CAS/:code:`n_nren` were inactive for a full cycle; :code:`n_we` inactive
   * - Requester priority
     - Refresh, DMA, data, fetch
     - Same, plus the split-bus requester, blocked per bank and I/O window

Peripherals and CSRs
^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 16 42 42

   * -
     - Espresso V0
     - Ristretto
   * - DMA
     - 4 channels, CSRs 0x0300-0x0310; interrupt unconnected; config read back reordered
     - Same map and bits (0-4 channels, a parameter); interrupt connected; config reads back as written; a config write deactivates a channel
   * - Refresh
     - Period divider + 1, one owed, divider not readable
     - Exact period, 3 owed, divider reads back
   * - Timer
     - CSRs alias over all of 0x04xx
     - 0x0400-0x0402 only; every limit write restarts the count
   * - Unknown CSRs
     - Not checked
     - Read 0, writes ignored
   * - Reset
     - Two-flip-flop synchronizer, synchronous resets
     - Same
   * - Build options
     - :code:`has_multiply`, :code:`has_shift`, :code:`nram_base`
     - Same, plus :code:`dma_channels`, :code:`refresh`, :code:`timer`, :code:`split_bus`, :code:`mul_bits`, :code:`queue_words`, :code:`min_burst` and the 1.5 µm structure switches (latches, clock gating, gated clocks)

Implementation
^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 16 42 42

   * - pdk_15, typical corner
     - Espresso V0
     - Ristretto
   * - Cell area
     - 56.14 mm²
     - 29.50 mm² (53%)
   * - Transistors
     - 179,710
     - 89,974 (50%)
   * - Storage
     - 2,948 flip-flops
     - About 650 flip-flops + 930 latches (register file, queue, configuration registers)
   * - Clocks
     - One, both edges
     - :code:`clk_a`/:code:`clk_b` gated from the pin clock, with clock trees; FPGA builds use the pin clock with :code:`clk_en`
   * - Timing
     - 52.6 / 56.8 ns minimum period (medium / large wire load); slow corner 73.8 / 79.1 ns
     - Meets 125 ns at both corners; slow corner, large wire load: +8.3 ns slack
   * - DRAM pin timing
     - Not analysed
     - :code:`io_timing.sh` / :code:`dram_margins.sh`; t_CAC limits 8 MHz to -80 parts in the worst configuration
   * - Tests
     - :code:`test_cpu_bct.py` rig (17 tests), the RTL timing harness, 37 + 68 timing programs
     - Lockstep against the ISS (48 random programs, :code:`system.s`), all opt kernels, DMA, timer, reset and split-bus benches, in both configurations

What retiring Espresso V0 touches
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Ristretto still depends on Espresso V0's directory for its test system, which must move before :code:`rtl/espresso_v0` can go; its system specification is its own :code:`doc/system.md` since 2026-12-08. Bica (Espresso V0 with an instruction cache) is built on Espresso V0's RTL and retires with it unless ported.

.. list-table::
   :header-rows: 1
   :widths: 25 40 35

   * - Item
     - Dependency on Espresso V0
     - Suggested move
   * - Anachron test system: :code:`rtl/espresso_v0/fpga_system.py`, :code:`gen_anacron_fpga.py`, :code:`apb_uart.py`, :code:`apb_gpio.py`, :code:`fpga_top.sv`, :code:`sim_top.sv`, :code:`dram_emu.py`
     - Ristretto's :code:`tb/gen_system.py` imports :code:`gen_anacron_fpga` from :code:`rtl/espresso_v0` and patches the generated system; :code:`elf2mef.py` follows its DRAM layout
     - A shared :code:`rtl/system/` (or :code:`rtl/anachron/`) used by Ristretto
   * - These documents (:code:`docs/cpu_espresso/`)
     - None for Ristretto any more: :code:`rtl/espresso/doc/system.md` holds the system interface (copied from :doc:`csr_summary`, :doc:`external_bus_timing`, :doc:`memory`, :doc:`exceptions`, :doc:`boot`, :doc:`dma`, :doc:`pinout`, :doc:`address_translation` and :doc:`uarch`, corrected for Ristretto), with bus timing diagrams generated from a simulation
     - Decide the book's future: become the renamed core's book (:code:`system.md` and :code:`design.md` as its pages, Espresso V0-only pages such as :doc:`uarch`, :doc:`instruction_timing`, :doc:`synthesis_results`, this page and :code:`debug_sessions/` archived), or keep Ristretto's documents as markdown and archive the book
   * - Bica (:code:`rtl/espresso_v0/icache.py`, :code:`BrewV1Top(icache_lines=…)`, the :code:`bica` branches in binutils-gdb, brew-gcc and brew)
     - A configuration of Espresso V0's pipeline
     - Retire with Espresso V0, or redo the cache study on Ristretto's fetch unit
   * - Simulator :code:`--model espresso` (memory map, devices, CSRs)
     - Describes the Anachron system, not the core
     - Keep; perhaps rename (:code:`anachron`)
   * - Simulator :code:`--timing=espresso` (:code:`espresso-timing.c`, :code:`espresso-decode.def` generated from :code:`rtl/espresso_v0/decode.py`) and :code:`--timing=bica`
     - Cycle-exact port of Espresso V0's control logic
     - Freeze or remove; a :code:`--timing=ristretto` model would be much simpler (two stages)
   * - GCC :code:`-mtune=espresso`, :code:`-mtune=bica`, the :code:`espresso.md` pipeline description (used for every :code:`-mtune`), :code:`__BREW_TUNE_ESPRESSO__`
     - Costs and scheduling tuned to Espresso V0's 3-cycle latency and fetch behaviour
     - Re-tune for Ristretto (1-cycle results, 9-cycle multiply, cheaper taken branches); keep :code:`espresso` as an accepted name or drop it
   * - Espresso V0 test rig (:code:`rig.py`, :code:`test_cpu_bct.py`, the Python :code:`assembler.py`) and the timing harness
     - Espresso V0-only
     - Archive with Espresso V0
   * - :code:`pdk_15` reference results (Espresso V0 and Bica figures)
     - Ristretto's area target is stated against them
     - Keep as historical reference
   * - Board schematics (:code:`boards/a1_micro_atx/cpu.kicad_sch`, :code:`boards/lib/anachron.kicad_sym`)
     - Draw Espresso V0's pinout and clock
     - Update for the 2× clock and the RAS enable/input pins
   * - Shared files at the top of :code:`rtl/` (:code:`brew_types.py`, :code:`brew_utils.py`, :code:`reg_file.py`, :code:`cache.py`, :code:`fe_decode.py`, :code:`inst_fifo.py`)
     - Not checked whether only Espresso V0 uses them
     - Check before deleting
