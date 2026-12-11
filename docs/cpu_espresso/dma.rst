DMA
===

A DMA controller of four channels (a build option: 0 to 4) with independent request/grant pins and a terminal-count
output. It transfers I/O to memory, memory to I/O, and I/O to I/O (a transfer whose memory side nobody uses);
memory-to-memory transfers are not supported.

.. list-table::
   :header-rows: 1

   * - Pin
     - Direction
     - Description
   * - drq_0 - drq_3
     - Input
     - DMA request, programmable polarity
   * - n_dack_0 - n_dack_3
     - Output
     - DMA acknowledge, active low
   * - dma_tc
     - Output
     - Terminal count, active high

**Requests.** Single mode: each assertion of :code:`drq_x` gives one transfer (one per rising edge of the request,
remembered until served). Burst mode: transfers continue as long as :code:`drq_x` is asserted. The polarity of each request
is programmable, and the clock-domain crossing (two flip-flops) can be turned off for lower latency; then the
requester must meet setup and hold against Espresso's clock (a synchronous peripheral).

**Transfers.** One byte per transfer, on the lane of address bit 0; the address counts up by one. A channel is active
from the write of its address register until its last transfer, the one at which the address reaches the limit: that
transfer asserts :code:`dma_tc` together with :code:`n_dack_x`, the channel goes inactive and, with its interrupt enabled, sets its
pending bit. Software re-activates the channel for more transfers.

**Priority.** Channels are high or low priority; round-robin arbitration within each group, high before low. A
burst-mode channel whose request stays up holds the CPU off the bus until its block is done.

Registers
---------

The DMA registers are CSRs, SCHEDULER mode only, all reset to 0:

.. list-table::
   :header-rows: 1

   * - CSR address
     - Name
     - Access
     - Description
   * - 0x0300 + 4i
     - :code:`dma_cha_i_addr`
     - R/W
     - First/current address of the transfer (wait states in bits 31..28); writing it activates the channel
   * - 0x0301 + 4i
     - :code:`dma_cha_i_limit`
     - R/W
     - Address of the last transfer
   * - 0x0302 + 4i
     - :code:`dma_cha_i_config`
     - R/W
     - Configuration; writing it deactivates the channel
   * - 0x0303 + 4i
     - :code:`dma_cha_i_status`
     - R
     - Status
   * - 0x0310
     - :code:`dma_int_stat`
     - R/W1C
     - Interrupt pending bits of all channels

Configuration register (the same for all channels):

.. list-table::
   :header-rows: 1

   * - Bit
     - Name
     - Description
   * - 0
     - :code:`dma_cfg_bit_single`
     - 1: single request mode; 0: burst mode
   * - 1
     - :code:`dma_cfg_bit_read_not_write`
     - 1: transfers from memory; 0: to memory
   * - 2
     - :code:`dma_cfg_bit_int_enable`
     - 1: the channel raises an interrupt after its last transfer
   * - 3
     - :code:`dma_cfg_bit_is_master`
     - 1: the channel is a bus-master requester; 0: a normal DMA channel
   * - 4
     - :code:`dma_cfg_bit_high_priority`
     - 1: high arbitration priority; 0: low
   * - 5
     - :code:`dma_cfg_bit_req_polarity`
     - 1: the request pin is active high; 0: active low (the reset value)
   * - 6
     - :code:`dma_cfg_bit_req_no_cdc`
     - 1: synchronous requester (no clock-domain crossing); 0: asynchronous

Status register:

.. list-table::
   :header-rows: 1

   * - Bit
     - Name
     - Description
   * - 0
     - :code:`dma_stat_bit_ch_active`
     - The channel is active and responds to requests
   * - 1
     - :code:`dma_stat_bit_ch_req_pending`
     - The channel is requesting the bus
   * - 2
     - :code:`dma_stat_bit_ch_int_pending`
     - The channel requests an interrupt (a copy of its :code:`dma_int_stat` bit)

:code:`dma_int_stat` has bit i for channel i: set when the channel starts requesting an interrupt, cleared (with the
request) by writing 1 to it. The OR of the pending bits is ORed into the CPU's interrupt request.

A transfer is programmed by writing the configuration, then the limit, then the address register, which activates
the channel. The configuration reads back as written. Since the request polarity resets to active low, a channel with
an active-high requester must be configured before it is activated.

Data transfer during DMA cycles
-------------------------------

The controller generates the bus control signals and the memory address, never the data. For an I/O to memory
transfer it generates a DRAM write cycle while asserting :code:`n_dack_x`: the peripheral puts the data on the bus and the
DRAM latches it. For memory to I/O it generates a DRAM read cycle, and the peripheral latches the data the DRAM puts on
the bus.

A DMA cycle is a DRAM cycle with non-DRAM timing, one byte, no bursts: the row with RAS, then the column; RAS,
:code:`n_dack_x` and :code:`n_we` for the whole cycle; the data bus isn't driven by Espresso. For a read, CAS falls after the
first cycle, so the DRAM's data is on the bus well before the peripheral takes it as :code:`n_dack_x` rises; for a write,
CAS falls only in the last cycle, after the wait states that gave the peripheral time to drive the data, which the
DRAM latches as CAS falls. Read and write cycles take the same number of cycles. A DMA cycle under reset runs to its end, but
:code:`n_dack_x` and :code:`dma_tc` drop at once.

.. _dma-wait-states-and-dma:

Wait states and DMA
-------------------

The wait states for the I/O device to respond come from the top four bits of the transfer address; the programmed
wait states are always used, even for DRAM targets. :code:`n_wait` can extend the transfer further; it is sampled at the
end of each :code:`dma_wait` cycle once the internal wait states are over.

.. diagram: dma_0ws

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......", "data": ["idle", "dma_first", "dma_wait", "dma_last", "idle"]},
     {"name": "n_ras_a/b", "wave": "h.......l.......................h......."},
     {"name": "n_nren", "wave": "h......................................."},
     {"name": "a[10:0]", "wave": "x.....=...=...........................x.", "data": ["row", "col"]},
     {"node": "..........A.....B......................."},
     {"name": "n_dack_X", "wave": "h.......l.......................h......."},
     {"name": "dma_tc", "wave": "l.......=.......................l.......", "data": ["1 on the last"]},
     ["read", {"name": "n_we", "wave": "x.......h..............................."}, {"name": "n_wait", "wave": "x.....................h..x.............."}, {"name": "n_cas_0/1", "wave": "h...............l...............h......."}, {"name": "d[7:0] (DRAM)", "wave": "z...................=............z......", "data": ["r"]}, {"node": "................C...E..................."}],
     ["write", {"name": "n_we", "wave": "x.......l..............................."}, {"name": "n_wait", "wave": "x.....................h..x.............."}, {"name": "n_cas_0/1", "wave": "h.......................l.......h......."}, {"name": "d[7:0] (I/O)", "wave": "z.......x...........=............z......", "data": ["w"]}, {"node": "....................F...H.......I......."}]
    ],
    "edge": ["A<->B t_ASC", "C<->E t_CAC", "F<->H t_DS", "H<->I t_DH"],
    "head": {"text": "DMA cycles; no wait states"},
    "config": {"hscale": 1},
    "foot": {"text": "read: memory to I/O, the DRAM drives the data and the peripheral takes it as n_dack_X rises; write: I/O to memory, the peripheral drives it and the DRAM latches it as CAS falls"}
   }

.. diagram: dma_ws

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......=.......=.......", "data": ["idle", "dma_first", "dma_wait", "dma_wait", "dma_wait", "dma_last", "idle"]},
     {"name": "n_ras_a/b", "wave": "h.......l.......................................h......."},
     {"name": "n_nren", "wave": "h......................................................."},
     {"name": "a[10:0]", "wave": "x.....=...=...........................................x.", "data": ["row", "col"]},
     {"node": "..........A.....B......................................."},
     {"name": "n_dack_X", "wave": "h.......l.......................................h......."},
     {"name": "dma_tc", "wave": "l.......=.......................................l.......", "data": ["1 on the last"]},
     ["read", {"name": "n_we", "wave": "x.......h..............................................."}, {"name": "n_wait", "wave": "x.....................................h..x.............."}, {"name": "n_cas_0/1", "wave": "h...............l...............................h......."}, {"name": "d[7:0] (DRAM)", "wave": "z...................=............................z......", "data": ["r"]}, {"node": "................C...E..................................."}],
     ["write", {"name": "n_we", "wave": "x.......l..............................................."}, {"name": "n_wait", "wave": "x.....................l..x....l..x....h..x.............."}, {"name": "n_cas_0/1", "wave": "h.......................................l.......h......."}, {"name": "d[7:0] (I/O)", "wave": "z.......x...........................=............z......", "data": ["w"]}, {"node": "....................................F...H.......I......."}]
    ],
    "edge": ["A<->B t_ASC", "C<->E t_CAC", "F<->H t_DS", "H<->I t_DH"],
    "head": {"text": "DMA cycles; read: 2 internal wait states; write: 2 external wait states"},
    "config": {"hscale": 1},
    "foot": {"text": "read: memory to I/O, the DRAM drives the data and the peripheral takes it as n_dack_X rises; write: I/O to memory, the peripheral drives it and the DRAM latches it as CAS falls"}
   }

The column address comes at Q1 of the first cycle, so t_ASC is three quarters of a cycle. On a read the DRAM drives
its data t_CAC after CAS falls; the peripheral takes it as :code:`n_dack_x` rises. On a write the peripheral's data must be
valid t_DS before CAS falls at the start of the last cycle and held until :code:`n_dack_x` rises.

Bus-master support
------------------

Any channel can serve an external bus master. The master requests the bus by asserting :code:`drq_x`. Espresso, after
completing any running burst and its own arbitration, turns off the drivers of all external bus pins and acknowledges
by asserting :code:`n_dack_x` (the bus grant).

Espresso grants the bus only from its idle state. At the clock edge where :code:`n_dack_x` and :code:`bus_en` go low, :code:`n_ras`,
:code:`n_cas` and :code:`n_nren` have been inactive for at least one full core cycle, so the master may start a RAS cycle at once
if the DRAM's precharge time is less than one cycle; :code:`n_we` is inactive too. The data drivers turn off at the same
edge.

The master then controls the bus. It keeps :code:`drq_x` asserted as long as it needs the bus and de-asserts it to give the
bus back; Espresso then de-asserts :code:`n_dack_x`. A grant isn't taken back when software deactivates the channel, only
when the master drops its request, and it ends at reset (the master must release the bus on the same reset). Refresh
waits during a grant (up to three owed refreshes are kept).

.. diagram: bus_master

.. wavedrom::

   {"signal": [
     {"name": "clk", "wave": "h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.|h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l.h.l."},
     {"name": "cycle", "wave": "=.......=.......=.......=.......=.......|=.......=.......=.......=.......=.......=.......", "data": ["middle", "precharge", "idle", "external", "external", "external", "external", "external", "external", "idle", "first"]},
     {"name": "n_ras_a/b", "wave": "l...............h.......z...............|z...............................h.......l......."},
     {"name": "n_nren", "wave": "h.......................z...............|z...............................h..............."},
     {"name": "n_cas_0", "wave": "h...l...h...............z...............|z...............................h...........l..."},
     {"name": "n_cas_1", "wave": "l...h...l...h...........z...............|z...............................h..............."},
     {"name": "a[10:0]", "wave": "x.=.....................z...............|z...............................x.....=...=.....", "data": ["col", "row", "col"]},
     {"name": "n_we", "wave": "h.......................z...............|z...............................h..............."},
     {"name": "d[7:0]", "wave": "z.......................................|z..............................................."},
     {"name": "bus_en", "wave": "h.......................l...............|l...............................h..............."},
     ["DMA", {"name": "drq_X", "wave": "h.......................................|h.......l......................................."}, {"name": "n_dack_X", "wave": "h.......................l...............|l...............................h..............."}],
     {"node": "................A.......B...............|........C.......................D..............."}
    ],
    "edge": ["A<->B strobes inactive for 1 cycle before the grant", "C<->D drq_X dropped to release"],
    "head": {"text": "Bus-master grant and release (active-high request)"},
    "config": {"hscale": 1},
    "foot": {"text": "z: the drivers are off (bus_en low); the master owns the bus between the two windows"}
   }

The request went through the channel's synchronizer (no-CDC bit clear) in this example, which is why :code:`n_dack_x`
rises a few cycles after :code:`drq_x` fell.

.. _dma-split-bus-support:

Split-bus support
-----------------

Channel 0's pins can be switched to split-bus operation. Then an external master requests one of the RAS banks of the
bus by asserting :code:`drq_0`. Espresso breaks any burst in progress, finishes its bus activity and vacates the
pre-programmed RAS bank, then asserts :code:`n_dack_0`. It continues to work on the other bank and stalls only when code,
instruction fetch or a DMA operation needs the vacated bank.

Espresso asserts :code:`n_dack_0` at most one core cycle after the latest of: the request being registered, the selected
bank being idle, and no matching I/O access running. It doesn't guarantee that the DRAM's precharge time has passed
when it asserts :code:`n_dack_0`: the master ensures that by monitoring :code:`n_ras`.

Espresso suspends DRAM refresh on both banks for the duration of the request. Since it can only hold back up to three
refreshes, the bus should not be held for more than two refresh periods (most DRAMs need a refresh every 15.5 µs on
average).

Espresso resumes when :code:`drq_0` is de-asserted: it first de-asserts :code:`n_dack_0`, and one core cycle later it may drive
the bus fully.

The cooperating devices monitor the bank's RAS and honour the DRAM precharge time when they take over the bus. In
particular: when Espresso releases the bus, it turns off the driver of the bank's RAS pin and starts monitoring it.
When it sees the external device let go, it drives :code:`n_ras` low no earlier than one core cycle after it saw the
external master's RAS go high.

While split-bus operation is enabled, DMA channel 0 is disconnected from its request and grant pins: it sees no
requests. Its configuration registers (including whether it is active) are unchanged.

:code:`n_dack_0` can control bus isolation devices between the two masters.

**I/O interlock.** Besides the DRAM bank, I/O register accesses to the external master are coordinated: while
split-bus operation is enabled and the external master requests the bus, every non-DRAM access is tested against
:code:`spltbus_cfg_io_mask` and :code:`spltbus_cfg_io_test`. Non-DRAM addresses are 0x000_0000 - 0x3ff_ffff, aliased for every
wait-state setting; of these 64 MB the external bus decodes 8 MB. Physical address bits A9 - A22 are compared: a bit
whose mask bit is clear is ignored, one whose mask bit is set must equal its test bit. Bit 4 of :code:`spltbus_cfg` (the
mask's lowest bit) compares A9, bit 17 A22; bits 18 - 31 hold the test values for A9 - A22. If every bit is ignored or
matches, the access matches: the CPU stalls until the external master releases the bus, then completes the access.

If Espresso registers a split-bus request during a conflicting operation (an access to the bank or a matching I/O
transfer), it holds off :code:`n_dack_0` until that operation completes (an instruction fetch burst is cut).

**Bus-master channels and split-bus operation.** Split-bus operation doesn't mix with bus mastering unless the split-bus
requester monitors :code:`n_dack_0`: a bus master can't detect split-bus requests, and Espresso can't vacate the bus in time.
Software must not enable both at once unless the split-bus requester is known to monitor :code:`n_dack_0`. Espresso never
asserts :code:`n_dack_0` in split-bus mode while the bus is granted to a bus master, nor grants a bus-master channel while a
split-bus grant is active.

:code:`spltbus_cfg` (CSR 0x0500):

.. list-table::
   :header-rows: 1

   * - Bits
     - Name
     - Description
   * - 0
     - :code:`spltbus_cfg_enable`
     - 1: :code:`drq_0` and :code:`n_dack_0` operate in split-bus mode; 0: DMA mode (the reset value)
   * - 1
     - :code:`spltbus_cfg_bit_req_polarity`
     - 1: :code:`drq_0` is active high; 0: active low (the reset value)
   * - 2
     - :code:`spltbus_cfg_bit_req_no_cdc`
     - 1: synchronous requester; 0: asynchronous
   * - 3
     - :code:`spltbus_cfg_bit_bank_sel`
     - 1: the shared bank is :code:`n_ras_a`; 0: :code:`n_ras_b`
   * - 17..4
     - :code:`spltbus_cfg_io_mask`
     - A bit set enables the comparison of the corresponding address bit
   * - 31..18
     - :code:`spltbus_cfg_io_test`
     - The value each enabled address bit must have

**RAS connection.** The shared bank's RAS line is tri-stated by Espresso, so it can be wired directly to the external
master, which also tri-states its RAS when it has no bus operation. An external pull-up keeps the line inactive; each
side tri-states only after driving the line high (otherwise the rising edge of RAS would depend on the pull-up and the
wire capacitance). Both parties can monitor each other's activity. The external master may enable its bus drivers no
earlier than two (four with the clock-domain crossing) core cycles after asserting :code:`drq_0` and at least one core cycle
after it saw :code:`n_ras` and the register-access chip select inactive.

**Handshake from the external master's side.** The master either monitors :code:`n_dack_0`, or infers the grant from: it
requested the bus (:code:`drq_0` asserted), the bank's RAS is inactive, and the register-access chip select is inactive.
It must allow Espresso time to register the request: at least one core cycle without the clock-domain crossing, three
with it. If the CPU and the master share the clock, the crossing can be turned off.

**Reset.** An external master must power up in a state where it never requests the bus without software action:
software first programs :code:`spltbus_cfg`, otherwise the bus can conflict.

**Single-bank operation.** With one DRAM bank every DRAM access stalls the CPU during a grant: :code:`spltbus_cfg_bit_bank_sel`
is ignored, since every cycle drives both RAS pins, and Espresso releases and monitors both :code:`n_ras` pins.

**Activation.** Split-bus operation starts when :code:`spltbus_cfg` is written with :code:`spltbus_cfg_enable` set and stops when it
is written with the bit clear. System design and software ensure that no request is active on :code:`drq_0` (nor its
response) when the pins switch between DMA and split-bus mode; Espresso ensures that the pin multiplexer itself
doesn't glitch :code:`n_dack_0`.

**Isolation switches.** For efficient bus sharing, isolation switches between Espresso and the shared DRAM bank sever
the address and data buses and the :code:`n_cas_x` and :code:`n_we` lines while engaged.

.. _dma-pin-drivers-and-bus-interface-signals:

Pin drivers and bus-interface signals
-------------------------------------

Espresso is a core: the tri-state drivers of its bus pins are outside it, in the pad ring of an ASIC or the RTL
wrapper of an FPGA build. It provides the driver enables and, where it needs them, the pin inputs:

.. list-table::
   :header-rows: 1

   * - Pins
     - Enable
     - Released (driver off)
   * - address, :code:`n_cas_x`, :code:`n_we`, :code:`n_nren`
     - :code:`bus_en`
     - during a bus-master grant (:code:`bus_en` low)
   * - data out
     - :code:`data_out_en`
     - outside write cycles, and during a bus-master grant
   * - :code:`n_ras_a`, :code:`n_ras_b`
     - :code:`n_ras_x_en`
     - during a bus-master grant (both) and a split-bus grant (the selected bank; both in single-bank operation)
   * - :code:`n_dack_x`, :code:`dma_tc`
     - (none)
     - never: always driven

:code:`bus_en` and the other enables are core outputs, not pins: the 40-pin package (:doc:`pinout`) has none of them. A bus
master learns of its grant from its channel's :code:`n_dack_x`.

The pad ring or wrapper turns off the drivers of the address, :code:`n_cas_x`, :code:`n_we` and :code:`n_nren` while :code:`bus_en` is low, of
the data pins while :code:`data_out_en` is low, and of each :code:`n_ras_x` while its :code:`n_ras_x_en` is low. :code:`data_out_en` is always
low while :code:`bus_en` is low. While its drivers are off, Espresso still drives every strobe output to its inactive level.

The two :code:`n_ras_x` pins are bidirectional: :code:`n_ras_a_in` and :code:`n_ras_b_in` bring the levels at the pins (after the pad's
input buffer) back into Espresso, which uses them to time the DRAM precharge when it takes a bank back after a
split-bus grant. They are sampled on Espresso's clock without synchronization, which assumes the external master runs
on the same clock (as the no-CDC request does). Each line needs a pull-up on the board. Espresso turns off an
:code:`n_ras_x` driver only after driving the pin high for at least one core cycle, and turns it back on with the pin already
driven high, so the pull-up never has to make a RAS edge; then it drives :code:`n_ras_x` low no earlier than one core cycle
after it saw the pin (through :code:`n_ras_x_in`) go high.

In a system without split-bus operation the RAS enables are equal to :code:`bus_en`, and the inputs can be left unused (tied
high).
