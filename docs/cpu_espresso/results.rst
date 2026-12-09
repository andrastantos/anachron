Results
=======

Area, timing and performance of the default build (:code:`python3 rtl/espresso/rtl/espresso.py OUT.sv`: 4 DMA channels with split-bus operation, refresh, timer, multiplier with 4 bits per step, latch register file, fetch queue and configuration registers, clock gating, 16 MHz pin clock), measured on 2026-12-09 at anachron :code:`b61e96d` (the RTL as of the row-address setup change of 2026-12-08). Espresso V0's figures are from the same flows (:code:`pdk_15`, the test system).

The 1.5 µm figures are estimates: the library (:code:`pdk_15/lib`) was characterized from public pieces (vsclib netlists, MOSIS models; see :code:`pdk_15/README.md`), and synthesis has no placement or routing, so wiring is a wire-load model. Use them for comparisons.

Area
----

Yosys and OpenSTA on the 1.5 µm library (:code:`rtl/espresso/scripts/synth15.sh`; :code:`LIB=…_ss.lib` for the slow corner), flat netlist, clock trees included:

.. list-table::
   :header-rows: 1
   :widths: 34 22 22 22

   * -
     - Espresso, typical
     - Espresso, slow
     - Espresso V0, typical / slow
   * - Cell area
     - 29.50 mm²
     - 29.73 mm²
     - 56.14 / 56.66 mm²
   * - Transistors
     - 89,974
     - 89,964
     - 179,710
   * - Cells
     - 13,245
     - 13,277
     -
   * - Flip-flops / latches
     - 650 / 966
     - 650 / 966
     - all storage in flip-flops
   * - Clock trees
     - 112 buffers, 0.28 mm²
     - 112 buffers, 0.28 mm²
     - none

Espresso has 53% of Espresso V0's cell area and 50% of its transistors, with the same integrated peripherals (DMA, refresh, timer), split-bus support that Espresso V0 lacks, and none of Espresso V0's event counters. A transistor count is each cell's netlist count times its instances.

Where the area goes, from a per-module synthesis (:code:`pdk_15/scripts/hier15.sh` and :code:`hier_report.py`). It can't optimize across module boundaries, so its total, 34.90 mm² / 102,580 transistors, is above the flat one; use the shares:

.. list-table::
   :header-rows: 1
   :widths: 30 12 10 12 12 24

   * - Module
     - mm²
     - Share
     - Flip-flops
     - Latches
     - Transistors
   * - Execute stage
     - 20.95
     - 60.0%
     - 217
     - 586
     - 60,976
   * - … register file
     - 6.23
     - 17.8%
     - 37
     - 480
     - 19,274
   * - … ALU (adder 0.52, shifter 1.05)
     - 4.98
     - 14.3%
     - 0
     - 0
     - 12,851
   * - … PC unit
     - 2.46
     - 7.0%
     - 65
     - 0
     - 7,528
   * - … memory unit and multiplier registers
     - 2.31
     - 6.6%
     - 73
     - 32
     - 6,877
   * - … control, write-back
     - 2.27
     - 6.5%
     - 0
     - 0
     - 6,883
   * - … CSRs
     - 1.63
     - 4.7%
     - 39
     - 74
     - 4,958
   * - … branch condition, decode, state machine
     - 1.07
     - 3.1%
     - 3
     - 0
     - 2,605
   * - DMA controller (4 channels)
     - 5.23
     - 15.0%
     - 164
     - 160
     - 16,000
   * - Bus interface (with refresh 0.43)
     - 4.21
     - 12.0%
     - 179
     - 17
     - 12,458
   * - Fetch
     - 3.00
     - 8.6%
     - 50
     - 136
     - 8,899
   * - Timer
     - 0.89
     - 2.5%
     - 33
     - 33
     - 2,817
   * - Split-bus support
     - 0.39
     - 1.1%
     - 2
     - 32
     - 912
   * - Top level (clock gates, clock phase, reset)
     - 0.25
     - 0.7%
     - 5
     - 2
     - 518

Fewer DMA channels or none, no refresh or no timer are build options (:doc:`uarch`, "Parameters"); the multiplier's size against its speed is in :doc:`uarch`, "Multiplier".

Timing
------

The core runs at 8 MHz (125 ns per cycle, from a 16 MHz pin clock: :doc:`impl_clocking`). Static timing with OpenSTA, propagated clocks, at the large wire load (the pessimistic one) and the medium one:

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * -
     - Typical (5 V, 25 °C)
     - Slow (4.5 V, 85 °C)
   * - Worst setup slack, large / medium wire load
     - +14.6 / +16.0 ns
     - +8.3 / +10.2 ns
   * - Worst hold slack (latches and flip-flops)
     - +1.55 ns
     - +2.12 ns
   * - Latch enables (clock-gated, glitch-free) / DRAM strobe structure
     - checked
     - checked

So 8 MHz holds at the slow corner with 7% margin at the large wire load. Espresso V0, for comparison, has a minimum period of 52.6 / 56.8 ns (typical, medium / large wire load) and 73.8 / 79.1 ns (slow): it is a deeper pipeline with a shorter cycle.

DRAM timing at the core's pins (slow corner, large wire load, no pad or board delays; :doc:`impl_bus` has the method and the figures with pads):

.. list-table::
   :header-rows: 1
   :widths: 25 20 55

   * - Parameter
     - Allowed
     - Meaning
   * - t_CAC
     - ≤ 55.8 ns
     - CAS falling to read data
   * - t_AA
     - ≤ 82.2 ns
     - column address to read data
   * - t_RAC
     - ≤ 114.4 ns
     - RAS falling to read data
   * - t_ASR / t_RAH
     - 30.3 / 29.1 ns
     - row address setup to / hold after RAS
   * - t_ASC / t_CAH
     - 27.0 / 32.4 ns
     - column address setup to / hold after CAS
   * - t_DS / t_DH
     - 31.9 / 30.6 ns
     - write data setup to / hold after CAS
   * - t_OFF
     - ≥ −3.2 ns
     - read data hold needed after CAS rises (none)

Performance
-----------

The 24 code-generation kernels of :code:`brew/benchmarks/opt` (:code:`rtl/espresso/tests/build_opt.sh`, GCC 16 at -O2, operating environment, code and data in DRAM, startup in ROM) in the test system, on Espresso and on Espresso V0 (its RTL in the same system), with refresh on. Instructions are the ISS's count; cycles run from reset to the exit write, so each includes the program's startup (about 5,000 cycles on Espresso: the empty program). Every kernel passes (output and exit code against the ISS).

* Espresso runs them in **0.784× Espresso V0's cycles** (geometric mean; 21.6% fewer), from 0.68× (:code:`crc32_table`) to 0.97× (:code:`calls`).
* IPC 0.329 (geometric mean; 0.349 aggregate: 15,056,903 instructions in 43,118,577 cycles), Espresso V0 0.258 (0.270).

Espresso's one-cycle execution and cheaper taken branches outweigh Espresso V0's faster multiply; the kernels gaining least are the call-heavy :code:`calls` and the multiply-heavy :code:`fir_q15` and :code:`int64`. The cycle model in the simulator (:code:`--timing=espresso`) models Espresso V0, not Espresso.

.. list-table::
   :header-rows: 1
   :widths: 20 14 14 9 14 9 10

   * - Kernel
     - Instructions
     - Espresso cycles
     - IPC
     - Espresso V0 cycles
     - IPC
     - Ratio
   * - base64
     - 154,930
     - 424,059
     - 0.365
     - 515,282
     - 0.301
     - 0.82
   * - bintree
     - 614,693
     - 2,061,443
     - 0.298
     - 2,550,917
     - 0.241
     - 0.81
   * - bitfields
     - 355,610
     - 998,538
     - 0.356
     - 1,281,265
     - 0.278
     - 0.78
   * - bitops
     - 266,668
     - 762,597
     - 0.350
     - 961,868
     - 0.277
     - 0.79
   * - bsearch
     - 959,692
     - 2,689,536
     - 0.357
     - 3,636,558
     - 0.264
     - 0.74
   * - calls
     - 121,547
     - 457,545
     - 0.266
     - 469,286
     - 0.259
     - 0.97
   * - crc32_bitwise
     - 134,433
     - 313,054
     - 0.429
     - 407,299
     - 0.330
     - 0.77
   * - crc32_table
     - 175,527
     - 453,192
     - 0.387
     - 668,340
     - 0.263
     - 0.68
   * - divmod
     - 2,886,446
     - 7,658,763
     - 0.377
     - 10,044,779
     - 0.287
     - 0.76
   * - fir_q15
     - 169,350
     - 644,037
     - 0.263
     - 745,969
     - 0.227
     - 0.86
   * - hash_table
     - 259,881
     - 878,081
     - 0.296
     - 1,087,104
     - 0.239
     - 0.81
   * - int64
     - 286,115
     - 920,843
     - 0.311
     - 1,073,743
     - 0.266
     - 0.86
   * - linked_list
     - 200,254
     - 820,701
     - 0.244
     - 1,021,759
     - 0.196
     - 0.80
   * - loops
     - 928,911
     - 2,571,130
     - 0.361
     - 3,457,187
     - 0.269
     - 0.74
   * - matmul
     - 452,766
     - 1,365,482
     - 0.332
     - 1,742,662
     - 0.260
     - 0.78
   * - memops
     - 211,858
     - 750,734
     - 0.282
     - 956,046
     - 0.222
     - 0.79
   * - minmax_clamp
     - 141,776
     - 429,563
     - 0.330
     - 588,237
     - 0.241
     - 0.73
   * - qsort_lib
     - 259,107
     - 943,619
     - 0.275
     - 1,209,730
     - 0.214
     - 0.78
   * - sieve
     - 293,177
     - 782,808
     - 0.375
     - 1,069,021
     - 0.274
     - 0.73
   * - softfloat
     - 1,362,447
     - 4,020,974
     - 0.339
     - 4,877,330
     - 0.279
     - 0.82
   * - sort_insertion
     - 249,144
     - 888,918
     - 0.280
     - 1,103,882
     - 0.226
     - 0.81
   * - strings
     - 1,533,353
     - 4,094,984
     - 0.374
     - 5,494,977
     - 0.279
     - 0.75
   * - switch_lexer
     - 161,932
     - 457,714
     - 0.354
     - 636,553
     - 0.254
     - 0.72
   * - utf8
     - 2,877,286
     - 7,730,262
     - 0.372
     - 10,118,199
     - 0.284
     - 0.76

Ratio is Espresso's cycles over Espresso V0's. Reproduce with :code:`rtl/espresso/scripts/run_tests.sh` (:code:`build/results/opt.txt`).
