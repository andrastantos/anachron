CSRs
====

The CSRs are Ristretto's internal registers and peripherals, accessed with the CSR instructions; there are 65536 CSR
addresses, most unused. Addresses from 0x8000 are reachable from both modes; those below only from SCHEDULER mode (in
TASK mode an access to :code:`x` goes to :code:`x | 0x8000`). Reads of unused addresses return 0 and writes to them are ignored.

.. list-table::
   :header-rows: 1

   * - Address
     - Name
     - Access
     - Reset
     - Description
   * - 0x0000
     - :code:`csr_ecause`
     - R, clears on read
     - 0
     - Exception cause
   * - 0x0001
     - :code:`csr_eaddr`
     - R
     - undefined
     - Exception address
   * - 0x0080
     - :code:`csr_pmem_base`
     - R/W
     - 0
     - Base address for code (fetches)
   * - 0x0081
     - :code:`csr_pmem_limit`
     - R/W
     - 0
     - Limit address for code
   * - 0x0082
     - :code:`csr_dmem_base`
     - R/W
     - 0
     - Base address for data (loads and stores)
   * - 0x0083
     - :code:`csr_dmem_limit`
     - R/W
     - 0
     - Limit address for data
   * - 0x0200
     - :code:`bus_if_cfg_reg`
     - R/W
     - 0x0000_0080
     - Bus interface configuration
   * - 0x0300 + 4i
     - :code:`dma_cha_i_addr`
     - R/W
     - 0
     - DMA channel i address (i = 0 - 3)
   * - 0x0301 + 4i
     - :code:`dma_cha_i_limit`
     - R/W
     - 0
     - DMA channel i limit
   * - 0x0302 + 4i
     - :code:`dma_cha_i_config`
     - R/W
     - 0
     - DMA channel i configuration
   * - 0x0303 + 4i
     - :code:`dma_cha_i_status`
     - R
     - 0
     - DMA channel i status
   * - 0x0310
     - :code:`dma_int_stat`
     - R/W1C
     - 0
     - DMA interrupt status (all channels)
   * - 0x0400
     - :code:`timer_val_limit`
     - R/W
     - 0
     - Timer limit when written (every write also restarts the counter at 0), current count when read
   * - 0x0401
     - :code:`timer_int_status`
     - R/W1C
     - 0
     - Bit 0: timer interrupt pending
   * - 0x0402
     - :code:`timer_ctrl`
     - R/W
     - 0
     - Bit 0: timer interrupt enabled (the counter runs regardless)
   * - 0x0500
     - :code:`spltbus_cfg`
     - R/W
     - 0
     - Split-bus configuration
   * - 0x8000
     - :code:`csr_mach_arch`
     - R
     - 0
     - Machine architecture and version
   * - 0x8001
     - :code:`csr_capability`
     - R
     -
     - Bit 0 :code:`FP_SUPPORT` (clear), bit 1 :code:`MUL_SUPPORT`, bit 2 :code:`SHIFT_SUPPORT` (from the build options)

Without a DMA controller, timer or split-bus logic (build options) their addresses are unused.
