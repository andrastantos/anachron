Open work
=========

What is left of retiring the original Espresso core (Espresso V0), and what is known to be unfinished in the current one. Moved here on 2026-12-09 from "Retiring Espresso V0" in the archived book (:code:`docs/cpu_espresso_v0`, "Todo"), which also keeps Espresso V0's own unfixed problems and the full comparison of the two cores (the current core is called Ristretto there).

Retiring Espresso V0
--------------------

Espresso V0's RTL, with Bica (Espresso V0 with an instruction cache, built on its pipeline), is archived in :code:`rtl/espresso_v0` (2026-12-09). The current core, developed as Ristretto, took over the name and :code:`rtl/espresso` the same day; it uses nothing from the archive (its test system's sources are copied into :code:`rtl/espresso/system`). The toolchain and the boards still mean Espresso V0 where they say Espresso V0:

.. list-table::
   :header-rows: 1
   :widths: 25 40 35

   * - Item
     - Dependency on Espresso V0
     - Suggested move
   * - Bica (:code:`rtl/espresso_v0/icache.py`, :code:`BrewV1Top(icache_lines=…)`, the :code:`bica` branches in binutils-gdb, brew-gcc and brew)
     - A configuration of Espresso V0's pipeline; archived with it
     - Redo the cache study on the current fetch unit if wanted
   * - Simulator :code:`--model espresso` (memory map, devices, CSRs)
     - Describes the Anachron system, not the core
     - Done 2026-12-09: follows the current core (:doc:`iss_followups`). Name kept
   * - Simulator :code:`--timing=espresso` and :code:`--timing=bica`
     - Was a cycle-exact port of Espresso V0's control logic
     - Done 2026-12-09: :code:`--timing=espresso` is a port of the current core's RTL, exact for every instruction of the test bench's directed, random and opt-kernel programs; :code:`--timing=bica` stays on the :code:`bica` branch
   * - GCC :code:`-mtune=espresso`, :code:`-mtune=bica`, the :code:`espresso.md` pipeline description (used for every :code:`-mtune`), :code:`__BREW_TUNE_ESPRESSO__`
     - Costs and scheduling tuned to Espresso V0's 3-cycle result latency, 10-cycle taken branches and fetch behaviour
     - Done 2026-12-10 (brew-gcc :code:`brew-base` :code:`e5e9aebfedb`): :code:`espresso.md` describes the current core (:doc:`instruction_timing`), a pass after the second scheduler moves a load, store or multiply next to the following taken branch, where it costs less; no scheduling before register allocation, register renaming after it; costs and block layout rechecked and unchanged. Opt kernels 0.45% (-O2) / 0.35% (-Os) fewer cycles. :code:`-mtune=bica` stays on the :code:`bica` branch
   * - Espresso V0's test rig (:code:`rig.py`, :code:`test_cpu_bct.py`, the Python :code:`assembler.py`) and the timing harness
     - Espresso V0 only
     - Archived with it in :code:`rtl/espresso_v0`
   * - :code:`pdk_15` reference results (Espresso V0 and Bica figures)
     - The current core's area target is stated against them
     - Keep as historical reference
   * - Board schematics (:code:`boards/a1_micro_atx/cpu.kicad_sch`, :code:`boards/lib/anachron.kicad_sym`)
     - Draw Espresso V0's pinout and clock
     - Update for the changes below

What a system built for Espresso V0 must change
-----------------------------------------------

Espresso is not a drop-in replacement. Everything not listed here is invisible to software or a bug fix (the archived "Todo" page has the full comparison).

.. list-table::
   :header-rows: 1
   :widths: 14 28 30 28

   * - Area
     - Espresso V0
     - Espresso
     - Who must change
   * - Clock pin
     - :code:`clk` = core clock (8 MHz target); both edges used
     - :code:`clk` = 2 × core clock (16 MHz for 8 MHz); a power-on flip-flop picks the cycle start (:doc:`impl_clocking`)
     - Board / FPGA clocking; the test bench drives :code:`clk16`
   * - RAS pins
     - :code:`n_ras_a`, :code:`n_ras_b` outputs
     - Adds :code:`n_ras_a_en`, :code:`n_ras_b_en` (driver enables) and :code:`n_ras_a_in`, :code:`n_ras_b_in` (pin levels back in) (:doc:`pinout`)
     - Pad ring / FPGA wrapper; without split bus, tie the enables on and loop the outputs back
   * - Event counters
     - 8 × 32-bit counters at CSRs 0x81xx
     - None (reads 0; the CSR extension port is the hook)
     - Software that reads 0x81xx
   * - MEMSC
     - No lock; :code:`$rD` not a success code
     - Real load-lock; :code:`$rD` is 0 on success, 1 on failure
     - None; atomics start working
   * - Split-bus mode
     - None
     - :code:`spltbus_cfg` CSR 0x0500; DMA channel 0's :code:`drq_0`/:code:`n_dack_0` can become a bank-and-I/O-window bus request (:doc:`dma`)
     - Opt-in; channel 0 is unavailable for DMA while enabled

Unfinished in Espresso
-----------------------

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Item
     - State
   * - The :code:`sw_new` ROM
     - Never run on Espresso. On Espresso V0's RTL test bench it ended after ~160 µs with exit code :code:`x` (not investigated); on the ISS the :code:`espresso` model has :code:`bus_if_cfg_reg` since 2026-12-09 but not the 0xffff_fc00 DRAM alias it uses.
   * - Event counters
     - Not implemented: the CSRs 0x8100 … 0x8110 read 0 (:doc:`spec`). The retirement strobes and the CSR extension port are the hooks.
   * - FPGA multiplier
     - FPGA builds should multiply with a plain :code:`x * y` that the tool maps onto DSP blocks; the to-do is in :doc:`uarch`, "Multiplier".
   * - Bus-interface states
     - A design with fewer states could save some of the bus interface's area; the to-do is in :doc:`impl_bus`.
   * - DRAM speed at 8 MHz
     - With pad and board estimates, t_CAC limits 8 MHz to -80 DRAMs in the worst configuration (two banks of sixteen 1-bit chips); -10 parts need about 6.9 MHz there, 7.7 MHz in a light one (:doc:`impl_bus`, which lists ways to win t_CAC back: a read capture delayed by 5-8 ns, board buffers, stronger pads; none taken). The DRAM parameters were taken from memory of KM41256-class data sheets, unverified.
   * - Power
     - No estimate yet. OpenSTA's :code:`report_power` counts switching power only, because the library has no internal power or leakage; characterizing them, simulation-based activity and per-block reports at both corners are planned.
   * - Wait-state coding
     - Address bits 31..28 give the wait states as the value minus one (0 = 15), as on Espresso V0; Espresso V0's to-do list proposed XOR with 4'b1111 instead. Not taken up.
   * - The ISS
     - The places where the instruction-set simulator should say more about the Anachron system are in :doc:`iss_followups`.
