Bus interface
=============

The bus interface serves, in decreasing priority: the refresh generator, the DMA controller, the CPU's data port and
its fetch port. It arbitrates in its idle state only, and the winner keeps the bus until its burst (or bus-master
grant) ends; the state machine returns to idle between requests. In split-bus operation the external master's bank
and I/O window are blocked for the CPU (see :ref:`Split-bus support <dma-split-bus-support>`).

The bus strobes are glitch-free: RAS, :code:`n_nren` and :code:`n_we` come straight from flip-flops, and each CAS from one gate
whose inputs change one at a time. A reset during a DRAM burst lets the beat in flight complete, precharges and goes
idle (no shortened CAS pulse).

:code:`bus_if_cfg_reg` (CSR 0x0200):

.. list-table::
   :header-rows: 1

   * - Bits
     - Name
     - Reset
     - Description
   * - 7..0
     - :code:`refresh_counter`
     - 0x80
     - Refresh period divider, in core cycles (0 means 256)
   * - 8
     - :code:`refresh_disable`
     - 0
     - 1 disables DRAM refresh
   * - 10..9
     - :code:`dram_bank_size`
     - 0
     - DRAM bank size: 0 128 KB, 1 512 KB, 2 2 MB, 3 8 MB
   * - 11
     - :code:`dram_bank_swap`
     - 0
     - 1 swaps the two banks in the memory map
   * - 12
     - :code:`dram_single_bank`
     - 0
     - 1: both :code:`n_ras` pins select the same bank

Refresh
-------

A timer counts :code:`refresh_counter` core cycles, and each period another refresh is owed. The bus interface serves owed
refreshes between its other cycles at the highest priority, as RAS-only cycles on both banks, and the 11-bit refresh
row counter advances after each (wrapping after 2047). Up to three owed refreshes are kept, so a long burst or
bus-master grant loses none. The default, every 128 cycles, refreshes most DRAMs at 8.3 MHz or faster: it meets
2 ms/128 rows, 4 ms/256, 8 ms/512, 16 ms/1024 and 32 ms/2048 (check the DRAM's data sheet). Other clock rates or DRAMs
need another setting. Reading :code:`refresh_counter` returns the divider as written.
