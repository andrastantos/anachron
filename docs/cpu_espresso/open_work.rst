Open work
=========

What is left before Ristretto can replace Espresso as the Anachron system's CPU and take its name, and what is known to be unfinished in Ristretto itself. Moved here on 2026-12-09 from "Retiring Espresso" in the archived book (:code:`docs/cpu_espresso_v0`, "Todo"), which also keeps Espresso's own unfixed problems and the full comparison of the two cores.

Retiring Espresso
-----------------

Ristretto still depends on Espresso's directory for its test system, which must move before :code:`rtl/espresso` can go. Bica (Espresso with an instruction cache) is built on Espresso's RTL and retires with it unless ported.

.. list-table::
   :header-rows: 1
   :widths: 25 40 35

   * - Item
     - Dependency on Espresso
     - Suggested move
   * - Anachron test system: :code:`rtl/espresso/fpga_system.py`, :code:`gen_anacron_fpga.py`, :code:`apb_uart.py`, :code:`apb_gpio.py`, :code:`fpga_top.sv`, :code:`sim_top.sv`, :code:`dram_emu.py`
     - Ristretto's :code:`tb/gen_system.py` imports :code:`gen_anacron_fpga` from :code:`rtl/espresso` and patches the generated system; :code:`elf2mef.py` follows its DRAM layout
     - A shared :code:`rtl/system/` (or :code:`rtl/anachron/`) used by Ristretto
   * - The name
     - Ristretto is to become Espresso: these pages, :code:`rtl/ristretto`, its module and file names and the code comments say "Ristretto"
     - One pass when the old core is gone; the book's title and appendices already say "Espresso"
   * - Bica (:code:`rtl/espresso/icache.py`, :code:`BrewV1Top(icache_lines=…)`, the :code:`bica` branches in binutils-gdb, brew-gcc and brew)
     - A configuration of Espresso's pipeline
     - Retire with Espresso, or redo the cache study on Ristretto's fetch unit
   * - Simulator :code:`--model espresso` (memory map, devices, CSRs)
     - Describes the Anachron system, not the core
     - Keep; perhaps rename (:code:`anachron`). Its gaps are in :doc:`iss_followups`
   * - Simulator :code:`--timing=espresso` (:code:`espresso-timing.c`, :code:`espresso-decode.def` generated from :code:`rtl/espresso/decode.py`) and :code:`--timing=bica`
     - Cycle-exact port of Espresso's control logic
     - Freeze or remove; a :code:`--timing=ristretto` model would be much simpler (two stages; the costs are in :doc:`instruction_timing`)
   * - GCC :code:`-mtune=espresso`, :code:`-mtune=bica`, the :code:`espresso.md` pipeline description (used for every :code:`-mtune`), :code:`__BREW_TUNE_ESPRESSO__`
     - Costs and scheduling tuned to Espresso's 3-cycle result latency, 10-cycle taken branches and fetch behaviour
     - Re-tune for Ristretto (:doc:`instruction_timing`: 1-cycle results, 4-6 cycle taken branches, 9-cycle multiply); keep :code:`espresso` as an accepted name or drop it
   * - Espresso test rig (:code:`rig.py`, :code:`test_cpu_bct.py`, the Python :code:`assembler.py`) and the timing harness
     - Espresso-only
     - Archive with Espresso
   * - :code:`pdk_15` reference results (Espresso and Bica figures)
     - Ristretto's area target is stated against them
     - Keep as historical reference
   * - Board schematics (:code:`boards/a1_micro_atx/cpu.kicad_sch`, :code:`boards/lib/anachron.kicad_sym`)
     - Draw Espresso's pinout and clock
     - Update for the changes below
   * - Shared files at the top of :code:`rtl/` (:code:`brew_types.py`, :code:`brew_utils.py`, :code:`reg_file.py`, :code:`cache.py`, :code:`fe_decode.py`, :code:`inst_fifo.py`)
     - Not checked whether only Espresso uses them
     - Check before deleting

What a system built for Espresso must change
--------------------------------------------

Ristretto is not a drop-in replacement. Everything not listed here is invisible to software or a bug fix (the archived "Todo" page has the full comparison).

.. list-table::
   :header-rows: 1
   :widths: 14 28 30 28

   * - Area
     - Espresso
     - Ristretto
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

Unfinished in Ristretto
-----------------------

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Item
     - State
   * - The :code:`sw_new` ROM
     - Never run on Ristretto. On Espresso's RTL test bench it ended after ~160 µs with exit code :code:`x` (not investigated); on the ISS the :code:`espresso` model lacks :code:`bus_if_cfg_reg` (:doc:`iss_followups`, item 7) and the 0xffff_fc00 DRAM alias it uses.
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
     - Address bits 31..28 give the wait states as the value minus one (0 = 15), as on Espresso; Espresso's to-do list proposed XOR with 4'b1111 instead. Not taken up.
   * - The ISS
     - The places where the instruction-set simulator should say more about the Anachron system are in :doc:`iss_followups`.
