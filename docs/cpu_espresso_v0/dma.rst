.. _dma:

DMA engine
==========

Espresso V0 contains a 4-channel DMA controller. These channels have independent request-grand signals and provide a 'terminal-count' output.

The DMA controller supports I/O to memory, memory to I/O and I/O to I/O transfers. Specifically, memory-to-memory DMAs are not supported.

Signal interface
----------------

The following external pins are used to communicate with the DMA controller:

=================== ========== ===============================================
Name                Direction  Description
=================== ========== ===============================================
:code:`drq_0`       Input      Programmable polarity DMA request input for channel 0
:code:`n_dack_0`    Output     Active low polarity DMA acknowledge output for channel 0
:code:`drq_1`       Input      Programmable polarity DMA request input for channel 1
:code:`n_dack_1`    Output     Active low polarity DMA acknowledge output for channel 1
:code:`drq_2`       Input      Programmable polarity DMA request input for channel 2
:code:`n_dack_2`    Output     Active low polarity DMA acknowledge output for channel 2
:code:`drq_3`       Input      Programmable polarity DMA request input for channel 3
:code:`n_dack_3`    Output     Active low polarity DMA acknowledge output for channel 3
:code:`dma_tc`      Output     Active high terminal count signal
=================== ========== ===============================================

The DMA controller supports single- and burst requests: in single request mode, each assertion of a :code:`drq_x` signal will generate a single transaction. In burst mode, subsequent transactions are generated as long as `drq` is kept asserted.

The DMA controller generates and interrupt (if enabled) and asserts the :code:`dma_tc` (terminal-count) output on the last transfer for a DMA channel. After the transfer is complete, the DMA channel becomes inactive and software needs to re-active the channel if further transfers are needed.

The DMA controller supports programmable polarity on the `drq` lines and allows for lower latency by disabling the CDC crossing on them as well. It is important to note that if no CDC circuitry is used, setup and hold times on the `drq` lines must be observed relative to the clock of Espresso V0: in this case the DMA requestor must be a synchronous peripheral.

Bus-master support
------------------

The DMA channels support bus-master requests, if programmed accordingly. In those cases the `drq` signal associated with the channel serves as a 'bus-request' signal. In response to the request Espresso V0 releases the bus and notifies the bus master through the appropriate `n_dack` output. The external master is expected to keep the `drq` line asserted for the during of the bus activity. When the external master is ready to relinquish the bus, it de-asserts `drq`, which returns control of the bus to Espresso V0. The DMA controller acknowledges the fact by de-asserting `n_dack`.

Channel priority
----------------

DMA channels can be configured as 'high' or 'low' priority. The DMA controller uses round-robin arbitration among all high- and low-priority channels independently to determine the request to service.

Register interface
------------------

The DMA engine registers are mapped as CSRs (see :doc:`csr_summary`), accessible from SCHEDULER mode only. The layout
of the registers is as follows:

================= =========================== ============ ================================
CSR address       Name                        Access       Description
================= =========================== ============ ================================
0x0300            :code:`dma_cha_0_addr`       R/W          Channel 0 address register (first/current address of transfer)
0x0301            :code:`dma_cha_0_limit`      R/W          Channel 0 limit register (last address of transfer)
0x0302            :code:`dma_cha_0_config`     R/W          Channel 0 configuration register
0x0303            :code:`dma_cha_0_status`     R            Channel 0 status register
0x0304            :code:`dma_cha_1_addr`       R/W          Channel 1 address register (first/current address of transfer)
0x0305            :code:`dma_cha_1_limit`      R/W          Channel 1 limit register (last address of transfer)
0x0306            :code:`dma_cha_1_config`     R/W          Channel 1 configuration register
0x0307            :code:`dma_cha_1_status`     R            Channel 1 status register
0x0308            :code:`dma_cha_2_addr`       R/W          Channel 2 address register (first/current address of transfer)
0x0309            :code:`dma_cha_2_limit`      R/W          Channel 2 limit register (last address of transfer)
0x030a            :code:`dma_cha_2_config`     R/W          Channel 2 configuration register
0x030b            :code:`dma_cha_2_status`     R            Channel 2 status register
0x030c            :code:`dma_cha_3_addr`       R/W          Channel 3 address register (first/current address of transfer)
0x030d            :code:`dma_cha_3_limit`      R/W          Channel 3 limit register (last address of transfer)
0x030e            :code:`dma_cha_3_config`     R/W          Channel 3 configuration register
0x030f            :code:`dma_cha_3_status`     R            Channel 3 status register
0x0310            :code:`dma_int_stat`         R/W1C        Interrupt status register (for all channels)
================= =========================== ============ ================================

All registers reset to 0.

The configuration register layout is identical for all channels:

========== =================================== ================================
Bit-field  Name                                Description
========== =================================== ================================
0          :code:`dma_cfg_bit_single`          If set, the DMA channel operates in single request mode. If cleared, it operates in burst mode
1          :code:`dma_cfg_bit_read_not_write`  If set, the DMA channel transfers from memory. If cleared, it transfers to memory
2          :code:`dma_cfg_bit_int_enable`      If set, interrupts are enabled for the DMA channel. If cleared, no interrupts are generated
3          :code:`dma_cfg_bit_is_master`       If set, the DMA channel is used as a bus-master requestor. If cleared, it is a normal DMA channel
4          :code:`dma_cfg_bit_high_priority`   If set, the DMA channel has high arbitration priority. If cleared, it has low priority
5          :code:`dma_cfg_bit_req_polarity`    If set, the DMA channel request pin is active high. If cleared, it is active low (the reset value)
6          :code:`dma_cfg_bit_req_no_cdc`      If set, the DMA channel assumes a synchronous requestor. If cleared, an asynchronous requestor is assumed
========== =================================== ================================

The status register layout is identical for all channels:

========== ==================================== ================================
Bit-field  Name                                 Description
========== ==================================== ================================
0          :code:`dma_stat_bit_ch_active`       If set, the DMA channel is active and will respond to requests. If cleared, it is inactive
1          :code:`dma_stat_bit_ch_req_pending`  If set, the DMA channel is actively requesting control of the bus. If cleared, it doesn't
2          :code:`dma_stat_bit_ch_int_pending`  If set, the DMA channel is requesting an interrupt. This bit is a copy of the corresponding bit in the :code:`dma_int_stat` register
========== ==================================== ================================

The :code:`dma_int_stat` register contains a single bit for each channel:

========== ============================= ================================
Bit-field  Name                          Description
========== ============================= ================================
0          :code:`dma_ch_0_int_pending`  If set, DMA channel 0 is requesting an interrupt. Write 1 to clear pending interrupt.
1          :code:`dma_ch_1_int_pending`  If set, DMA channel 1 is requesting an interrupt. Write 1 to clear pending interrupt.
2          :code:`dma_ch_2_int_pending`  If set, DMA channel 2 is requesting an interrupt. Write 1 to clear pending interrupt.
3          :code:`dma_ch_3_int_pending`  If set, DMA channel 3 is requesting an interrupt. Write 1 to clear pending interrupt.
========== ============================= ================================

These bits are set whenever the corresponding DMA channel starts requesting an interrupt. The bits (and the corresponding interrupt request) can be cleared by writing a '1' into the proper bit in the `dma_int_stat` register.

A DMA transfer is programmed by setting the appropriate configuration register bits, the limit register and finally writing the address register. The act of writing the address register will activate the DMA channel.

The configuration register reads back as written. Since the request polarity bit resets to 0 (active low), a channel with an active-high requestor must be configured before it is activated.

An active DMA channel is accepting requests as long its address register is less then or equal to its limit register. Upon the last transfer, the :code:`dma_tc` output pin is asserted to signal the peripheral that the DMA transfer completed. At the same time, a CPU interrupt is raised (if interrupts are enabled). The interrupt pending bit reflects the fact that an interrupt is raised. This bit can be cleared by writing a '1' to the appropriate bit of the :code:`dma_int_stat` register.

Data transfer during DMA cycles
-------------------------------

The integrated DMA controller is responsible for generating the appropriate bus control signals and addresses. It doesn't generate any data. For an I/O to memory transfer, this means that the DMA controller will generate a write cycle for DRAM while asserting :code:`n_dack_X`. It is dependent on the peripheral to put the data on the data bus and the DRAM to latch that data from the bus.

Conversely, for memory to I/O transfers a DRAM read cycle will be generated, but the addressed DMA peripheral is expected to latch the data presented on the data bus by the DRAM.

.. _wait_states_and_dma_access:


Wait states and DMA access
--------------------------

The timing and the number of wait-states for an I/O device to respond and complete the transfer is determined by the wait-states set in the top four bits of the transfer address. The programmed wait-states are always used, even for DRAM transfer targets. The transfer can be further extended by asserting the :code:`n_wait` signal.

Bus-master support
------------------

Any channel of the DMA controller can be configured to support an external bus-master. In this setup, the external master requests control of the bus by asserting the :code:`drq_X` signal. Ristretto - after completing any active burst and internal arbitration - turns off the drivers for all external bus interface pins and acknowledges the request by asserting the associated :code:`n_dack_X` signal as the bus-grant handshake.

Ristretto grants the bus only from its idle state. At the clock edge where :code:`n_dack_X` and bus_en go low, :code:`nRAS`, :code:`nCAS` and :code:`n_nren` have been inactive for at least one full Ristretto clock cycle so the external master may start a RAS cycle immediately if DRAM precharge time is less then one clock cycle. The data-bus drivers turn off at that same edge.

The external master is in full control of the bus at this point. The :code:`drq_X` signal needs to remain asserted as long as the external master requires control of the bus. Once the external master is ready to relinquish the bus, it de-asserts :code:`drq_X`

Split-bus support
--------------------

Channel 0 pins can be reconfigured into split-bus operation. In this setup an external master can request control of one of the RAS banks of the bus by asserting the :code:`drq_0` signal. Ristretto will break any ongoing burst, finish bus activity then vacate the pre-programmed RAS bank. After vacating the bank (see below for timing details) Ristretto asserts its :code:`n_dack_0` signal. Ristretto can continue operation on the other RAS bank and will stall the pipeline only if a request on the vacated RAS bank is issued by code, instruction fetch, DMA operation.

Ristretto asserts :code:`n_dack_0` at most one Ristretto clock cycle after the later of: the request being registered, selected bank is idle, and no matching I/O access running. It however doesn't guarantee that the precharge time of the DRAM is observed before asserting :code:`n_dack_0`. It is the responsibility of the master (through monitoring :code:`nRAS`) to guarantee that.

Ristretto also suspends DRAM refreshes *on both banks* for the duration of the request. Since Ristretto can only delay up to three refresh cycles, the bus should not be held for more than two refresh cycles. Most DRAMs require that refresh is issued every 15.5us on average.

Ristretto resumes operation when the :code:`drq_0` signal is de-asserted. Ristretto first de-asserts its :code:`n_dack_0` signal and one Ristretto clock cycle later is allowed to drive the bus completely.

It is the responsibility of the cooperating devices to monitor the RAS bank-select signal and honor DRAM pre-charge timing requirements upon accepting control of the bus. In particular: when Ristretto releases control of the bus, turns off the drivers for the corresponding RAS bank-select pin and starts monitoring it.

When it recognizes that the external device relinquishes its control of the bus, Ristretto drives :code:`nRAS` low no earlier than one Ristretto clock cycle after it sees the external master's :code:`RAS` go high.

When split-bus operation is enabled, DMA channel 0 is disconnected from its request and grant pins: it sees no DMA requests. Its configuration registers (including whether the channel is active) are left unchanged.

Implementation note: the :code:`n_dack_0` signal can be used to control bus isolation devices between the two masters.

I/O interlock
~~~~~~~~~~~~~~~
On top of DRAM bank access coordination, I/O register accesses to the external master need to be coordinated as well. To support this, the CPU tests every NRAM bus-access against the :code:`spltbus_cfg_io_mask` and :code:`spltbus_cfg_io_test` configuration registers when split-bus operation is enabled and the external master actively requests the bus.

If Ristretto registers a split-bus request during a conflicting operation (either a matching DRAM bank access or a matching I/O transfer) it holds off asserting :code:`n_dack_0` until the conflicting operation is complete (or in the case of instruction queue fetches can be interrupted).

NRAM access is mapped to the physical address space: :code:`0x000_0000` ... :code:`0x3ff_ffff` and aliased for every wait-state setting (controlled by the top four bits of the physical address). Of this 64MB address space however, only 8MB is decoded on the external bus. The core compares physical address bits A9...A22 to the corresponding bits in :code:`spltbus_cfg_io_mask` and :code:`spltbus_cfg_io_test`. If the corresponding bit in :code:`spltbus_cfg_io_mask` is cleared, the address bit is ignored. If it is set, it must match the corresponding bit in :code:`spltbus_cfg_io_test`.

Bit 4 of :code:`spltbus_cfg` (the mask's lowest bit) compares A9, bit 17 compares A22; likewise bits 18-31 hold the test values for A9-22.

If all bits are either ignored or matched, the whole access is considered a match. In case of a match, the CPU core is stalled until the external master relinquishes the bus, at which point the CPU core resumes operation and completes the blocked I/O access.

Bus-master channels and split-bus operation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Split-bus operation is incompatible with bus-mastering unless the split-bus requestor monitors the :code:`n_dack_0` signal: a bus-master can't detect split-bus requests and Ristretto can't guarantee timely evacuation of the bus. It is the SW's responsibility to ensure that split-bus operation and bus-mastering are never enabled at the same time, unless the split-bus requestor is known to monitor the :code:`n_dack_0`.

Ristretto guarantees that it won't assert :code:`n_dack_0` in split-bus mode while the bus is given out to an external bus-master, or give a grant to a DMA channel configured as a bus-master while a split-bus mode grant is active.

Split-bus control registers
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :code:`spltbus_cfg` register has the following layout:

========== ======================================= ================================
Bit-field  Name                                    Description
========== ======================================= ================================
0          :code:`spltbus_cfg_enable`              If set, :code:`drq_0` and :code:`n_dack_0` pins operate in split-bus mode. If cleared, they are in DMA mode (the reset value)
1          :code:`spltbus_cfg_bit_req_polarity`    If set, the :code:`drq_0` pin is active high. If cleared, it is active low (the reset value)
2          :code:`spltbus_cfg_bit_req_no_cdc`      If set, the :code:`drq_0` pin assumes a synchronous requestor. If cleared, an asynchronous requestor is assumed
3          :code:`spltbus_cfg_bit_bank_sel`        If set, split-bus operation is enabled for physical bank nRAS_A. If clear, it is enabled for nRAS_B
4-17       :code:`spltbus_cfg_io_mask`             Any bit set here enables comparison of the corresponding address bit during NRAM accesses and split-bus operation
18-31      :code:`spltbus_cfg_io_test`             Any enabled bit must match the value set here for the corresponding address bit during NRAM accesses and split-bus operation
========== ======================================= ================================

This register is mapped into CSR space 0x0500.

RAS connection in split-bus operation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Since the shared bank-select signal is tri-stated by the CPU, the line can be directly shared between it and the external master - provided that it too tri-states its bank-select line when no bus-operation is active. An external pull-up resistor is needed to guarantee default operation, as well as that tri-stating only happens after the bank-select signal was driven high (otherwise the rising edge of RAS would depend on the pull-up resistor and wire-capacitance).

This scheme also allows both parties to monitor the activity of the other.

The external master can enable its bus-drivers no earlier than two (four if CDC is enabled) Ristretto clock cycles after :code:`drq_0` is asserted and at least one Ristretto clock cycle after :code:`nRAS` and the register-access chip select were seen de-asserted.

Handshake from the external master POV
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The external master can either monitor the :code:`n_dack_0` signal of the CPU to know when it is safe to drive the bus. Or, it can infer it from the fact that:

1. It requested bus control (:code:`drq_0` is asserted)
2. The RAS bank-select is inactive
3. The register-access chip-select pin is inactive

The external master must allow sufficient time for Ristretto to register and act upon the bus request. It must wait at least one Ristretto clock cycle if CDC is disabled in Ristretto or three if CDC is used. If both the CPU and the external master share the same clock, CDC can safely be disabled. How exactly this is implemented (programmable, ensured by construction, conservative worst-case) is off-topic for the conversation here.

Reset condition
~~~~~~~~~~~~~~~

Any external master must power-up in a state where it never requests bus-control without SW interaction. It is crucial because SW first needs to program the split-bus configuration register into its proper state, otherwise bus-conflicts can occur.

Single-bank operation
~~~~~~~~~~~~~~~~~~~~~~

In a system where a single memory bank is configured any DRAM access stalls the CPU. In effect the :code:`spltbus_cfg_bit_bank_sel` is ignored since every cycle drives both RAS banks. In this mode Ristretto turns off the pin drivers for and monitors both :code:`nRAS` pins.

Split-bus activation and de-activation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The split-bus logic is activated as soon as the :code:`spltbus_cfg` is written with :code:`spltbus_cfg_enable` being set. It is the responsibility of system design and SW to ensure that no active DMA request is present when the channel pins are switched from DMA to split-bus mode.

Similarly, split-bus logic is deactivated as soon as the :code:`spltbus_cfg` is written with :code:`spltbus_cfg_enable` being cleared. It is the responsibility of system design and SW to ensure that no active split-bus request is present when the channel pins are switched from split-bus to DMA mode.

Switching between DMA and split-bus operation mode must guarantee no glitches on :code:`n_dack_0`. SW is responsible for making sure that no active :code:`drq_0` requests (or corresponding responses) are present when programming the :code:`spltbus_cfg` register. Ristretto only ensures no glitches when the pin-mux changes.

Isolation switches
~~~~~~~~~~~~~~~~~~~

For efficient bus-sharing during split-bus operation, isolation switches need to be implemented. These switches, when engaged, sever the address and data buses as well as the :code:`n_cas_X` and :code:`n_we` lines between Ristretto and the shared DRAM bank.

Pin drivers and bus-interface signals
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Ristretto is a core: the tri-state drivers of its bus pins are outside of it, in the pad ring of an ASIC or in the RTL wrapper of an FPGA build. Ristretto provides the driver enables and, where it needs them, the pin inputs:

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Pins
     - Enable
     - Released (driver off)
   * - address, :code:`n_cas_X`, :code:`n_we`, :code:`n_nren`
     - :code:`bus_en`
     - during a bus-master grant (:code:`bus_en` low)
   * - data out
     - :code:`data_out_en`
     - outside write cycles, and during a bus-master grant
   * - :code:`n_ras_a`, :code:`n_ras_b`
     - :code:`n_ras_X_en`
     - during a bus-master grant (both), and during a split-bus grant (the selected bank only; both in single-bank operation)
   * - :code:`n_dack_X`, :code:`tc`, :code:`bus_en`
     - (none)
     - never: always driven

The pad ring or wrapper must turn off the drivers of the address, :code:`n_cas_X`, :code:`n_we` and :code:`n_nren` pins while :code:`bus_en` is low, of the data pins while :code:`data_out_en` is low, and of each :code:`n_ras_X` pin while its :code:`n_ras_X_en` is low. :code:`data_out_en` is always low while :code:`bus_en` is low, so the data drivers need no qualification by :code:`bus_en`. While its drivers are off, Ristretto still drives every strobe output to its inactive level.

The two :code:`n_ras_X` pins are bidirectional: :code:`n_ras_a_in` and :code:`n_ras_b_in` carry the levels at the pins (after the pad's input buffer) back into Ristretto, which uses them to time the DRAM precharge when it takes a bank back after a split-bus grant. They are sampled on Ristretto's clock without synchronization, which assumes that the external master runs on the same clock (as required for the no-CDC request). Each line needs a pull-up resistor on the board.

Ristretto turns off a :code:`n_ras_X` driver only after it has driven the pin high (inactive) for at least one Ristretto clock cycle, and it turns the driver back on with the pin already driven high, so the pull-up never has to produce a RAS edge. Ristretto then drives :code:`n_ras_X` low no earlier than one Ristretto clock cycle after it saw the pin (through :code:`n_ras_X_in`) go high.

Compared with Espresso V0's interface, Ristretto adds the outputs :code:`n_ras_a_en`, :code:`n_ras_b_en` and the inputs :code:`n_ras_a_in`, :code:`n_ras_b_in`. In a system without split-bus operation the enables are equal to :code:`bus_en` and the inputs can be left unused (tied high).
