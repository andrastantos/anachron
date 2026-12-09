Pins
====

Ristretto is meant for a 40-pin DIP package with a single 5 V supply.

.. list-table::
   :header-rows: 1

   * - Pin
     - Name
     - Direction
     - Description
   * - 1-11
     - a0-a10
     - Output
     - Multiplexed address bus
   * - 12-19
     - d0-d7
     - I/O
     - Data bus
   * - 20
     - GND
     -
     - Ground
   * - 21
     - n_ras_a
     - I/O
     - Active low row select, bank A (driven, or released in split-bus operation)
   * - 22
     - n_ras_b
     - I/O
     - Active low row select, bank B
   * - 23
     - n_cas_0
     - Output
     - Active low column select, byte 0
   * - 24
     - n_cas_1
     - Output
     - Active low column select, byte 1
   * - 25
     - n_nren
     - Output
     - Active low non-DRAM bus cycle qualifier
   * - 26
     - n_we
     - Output
     - Active low write enable
   * - 27
     - n_wait
     - Input
     - Active low wait-state input
   * - 28
     - sys_clk
     - Input
     - Clock input: twice the core clock (see :doc:`Clock <clock>`)
   * - 29
     - n_rst
     - Input
     - Active low reset input
   * - 30
     - n_int
     - Input
     - Active low interrupt input
   * - 31
     - drq_0
     - Input
     - DMA channel 0 request (programmable polarity), or the split-bus request
   * - 32
     - n_dack_0
     - Output
     - Active low DMA channel 0 grant, or the split-bus grant
   * - 33
     - drq_1
     - Input
     - DMA channel 1 request (programmable polarity)
   * - 34
     - n_dack_1
     - Output
     - Active low DMA channel 1 grant
   * - 35
     - drq_2
     - Input
     - DMA channel 2 request (programmable polarity)
   * - 36
     - n_dack_2
     - Output
     - Active low DMA channel 2 grant
   * - 37
     - drq_3
     - Input
     - DMA channel 3 request (programmable polarity)
   * - 38
     - n_dack_3
     - Output
     - Active low DMA channel 3 grant
   * - 39
     - dma_tc
     - Output
     - Active high DMA terminal count
   * - 40
     - VCC
     -
     - 5 V power

The core itself (:code:`BrewV1Top`) has no tri-state drivers: the pad ring of an ASIC, or the RTL wrapper of an FPGA build,
drives the pins from the core's outputs and enables (see :ref:`Pin drivers and bus-interface signals <dma-pin-drivers-and-bus-interface-signals>`).
