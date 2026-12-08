# Ristretto: system interface

What a system designer and system software see of Ristretto: pins, clock, reset, the memory interface and its bus
cycles, the memory map, address translation, exceptions and interrupts, the CSRs, and the integrated peripherals (bus
interface configuration, refresh, DMA with split-bus operation, timer). The instruction semantics are in `spec.md`,
the microarchitecture (and the exact pin timing) in `design.md`.

## Pins

Ristretto is meant for a 40-pin DIP package with a single 5 V supply.

| Pin | Name | Direction | Description |
|---|---|---|---|
| 1-11 | a0-a10 | Output | Multiplexed address bus |
| 12-19 | d0-d7 | I/O | Data bus |
| 20 | GND | | Ground |
| 21 | n_ras_a | I/O | Active low row select, bank A (driven, or released in split-bus operation) |
| 22 | n_ras_b | I/O | Active low row select, bank B |
| 23 | n_cas_0 | Output | Active low column select, byte 0 |
| 24 | n_cas_1 | Output | Active low column select, byte 1 |
| 25 | n_nren | Output | Active low non-DRAM bus cycle qualifier |
| 26 | n_we | Output | Active low write enable |
| 27 | n_wait | Input | Active low wait-state input |
| 28 | sys_clk | Input | Clock input: twice the core clock (see "Clock") |
| 29 | n_rst | Input | Active low reset input |
| 30 | n_int | Input | Active low interrupt input |
| 31 | drq_0 | Input | DMA channel 0 request (programmable polarity), or the split-bus request |
| 32 | n_dack_0 | Output | Active low DMA channel 0 grant, or the split-bus grant |
| 33 | drq_1 | Input | DMA channel 1 request (programmable polarity) |
| 34 | n_dack_1 | Output | Active low DMA channel 1 grant |
| 35 | drq_2 | Input | DMA channel 2 request (programmable polarity) |
| 36 | n_dack_2 | Output | Active low DMA channel 2 grant |
| 37 | drq_3 | Input | DMA channel 3 request (programmable polarity) |
| 38 | n_dack_3 | Output | Active low DMA channel 3 grant |
| 39 | dma_tc | Output | Active high DMA terminal count |
| 40 | VCC | | 5 V power |

The core itself (`BrewV1Top`) has no tri-state drivers: the pad ring of an ASIC, or the RTL wrapper of an FPGA build,
drives the pins from the core's outputs and enables (see "Pin drivers and bus-interface signals" under DMA).

## Clock

The `sys_clk` pin (the core's `clk` port) carries twice the core clock: 16 MHz for an 8 MHz core. Its rising edges
alternate between the start of a core cycle and its middle; Ristretto tells them apart by itself (`design.md`,
"Clocking"). The core doesn't depend on the duty cycle of `sys_clk`, but the bus pins change on both of its edges, and
the quarter-cycle margins of the DRAM timing assume 50% (a 40/60 duty cycle takes about 6 ns off them at 8 MHz).

The core clock is limited by the timing requirements of the attached DRAM. Some standard core clock rates by DRAM
speed grade:

| Part number | uPD41464 | | | KM41256 | | |
|---|---|---|---|---|---|---|
| Speed grade | -80 | -10 | -12 | -10 | -12 | -15 |
| t_rcd | 40 ns | 50 ns | 60 ns | 50 ns | 60 ns | 75 ns |
| t_cas | 40 ns | 50 ns | 60 ns | 50 ns | 60 ns | 75 ns |
| t_cp | 30 ns | 40 ns | 50 ns | 45 ns | 50 ns | 60 ns |
| t_rp | 70 ns | 90 ns | 90 ns | 90 ns | 100 ns | 100 ns |
| Core clock | 12.5 MHz | 10 MHz | 8.3 MHz | 10 MHz | 8.3 MHz | 6.6 MHz |

(The pin and pad delays of an actual implementation reduce these: `design.md`, "DRAM margins with pads".)

Ristretto is a static device: the clock can be arbitrarily slow, even stopped, without losing state. DRAM refresh
stops with the clock, though: unless external means maintain the DRAM content, stopping or slowing the clock is
ill-advised.

## Reset and boot

Ristretto boots on power-on or an external reset (`n_rst`; the core's `rst` port is active high). The reset input is
synchronized by two flip-flops, so it acts two core cycles after it is asserted and releases two cycles after it is
removed; every register resets synchronously.

Reset makes the processor start executing from address 0 in SCHEDULER mode. CSRs take their reset values; processor
registers are undefined.

When a SCHEDULER-mode exception occurs, Ristretto also starts executing from address 0. System software tells the two
apart by `csr_ecause`: it reads 0 after a reset and the exception's cause after a SCHEDULER-mode exception.

## Memory interface

Ristretto connects directly to DRAM: a multiplexed address bus, dedicated data pins, and `n_ras`/`n_cas` strobes that
qualify the parts of an access. A few extra signals connect non-DRAM devices (EPROMs and I/O devices); all external
peripherals are accessed through this interface.

This gives glue-logic-free access to DRAM and the full bandwidth between the CPU and its memory: since Ristretto knows
the context of an access, it generates page-mode bursts. The interface is also economical in pins: the multiplexed
address halves the address pins for one extra control signal. The cost is that non-DRAM devices need an address latch
and are slower to access, which mostly affects devices that are already much slower than DRAM.

| Pin | Direction | Description |
|---|---|---|
| a[10:0] | Output | Multiplexed address bus |
| d[7:0] | I/O | Data bus |
| n_ras_a | Output (I/O in split-bus operation) | Active low row select, bank A |
| n_ras_b | Output (I/O in split-bus operation) | Active low row select, bank B |
| n_cas_0 | Output | Active low column select, byte 0 |
| n_cas_1 | Output | Active low column select, byte 1 |
| n_nren | Output | Active low non-DRAM bus cycle qualifier |
| n_we | Output | Active low write enable |
| n_wait | Input | Active low wait-state input |

### Address multiplexing

Two address-multiplexing schemes, chosen by the target device (addresses are byte addresses):

| Pin | DRAM row | DRAM column | non-DRAM row | non-DRAM column |
|---|---|---|---|---|
| a[0] | addr[9] | addr[1] | addr[12] | addr[1] |
| a[1] | addr[10] | addr[2] | addr[13] | addr[2] |
| a[2] | addr[11] | addr[3] | addr[14] | addr[3] |
| a[3] | addr[12] | addr[4] | addr[15] | addr[4] |
| a[4] | addr[13] | addr[5] | addr[16] | addr[5] |
| a[5] | addr[14] | addr[6] | addr[17] | addr[6] |
| a[6] | addr[15] | addr[7] | addr[18] | addr[7] |
| a[7] | addr[16] | addr[8] | addr[19] | addr[8] |
| a[8] | addr[18] | addr[17] | addr[20] | addr[9] |
| a[9] | addr[20] | addr[19] | addr[21] | addr[10] |
| a[10] | addr[22] | addr[21] | addr[22] | addr[11] |

### Data multiplexing (DDR)

DRAM needs roughly a 50% duty cycle on `n_cas`: asserted for a minimum time, then de-asserted for about as long.
Ristretto uses that to run two sets of DRAM on the same data bus: they share the address and data lines but have
their own `n_cas`, active in opposite halves of the core cycle (`n_cas_0` for the low byte, `n_cas_1` for the high
byte). So the bus moves 16 bits per core cycle over 8 data pins.

The 8-bit bus fits the 40-pin package and makes 8-bit peripherals easy to connect. The price is in non-DRAM devices:
an extra address latch, and 8-bit transfers that take several cycles each, so code in EPROM runs slowly; speed-
sensitive code should be copied to DRAM and run from there.

### DRAM

Up to 16 MB of DRAM in two banks (`n_ras_a`, `n_ras_b`); each bank holds 128 KB (4164/4464 chips) to 8 MB, and the
two banks may differ in size.

**Bank size detection.** DRAM chips with fewer address pins alias their contents between addresses that differ only in
the unused bits. System software finds the alias boundary of each bank during its memory test and deduces the chip
size.

**Bank decode.** For a contiguous DRAM space the two banks are decoded to adjacent address ranges. The bus interface
has one bank-size setting (`bus_if_cfg_reg.dram_bank_size`), set for the larger bank, which selects the address bit
that chooses the bank (byte address bit 17, 19, 21 or 23 for 128 KB, 512 KB, 2 MB, 8 MB). For a gap-free map the larger
bank goes to the lower addresses: `dram_bank_swap` swaps which `n_ras` pin serves the lower range. With
`dram_single_bank` both `n_ras` pins select the same bank.

A DRAM access is a page-mode burst: the row on the falling edge of `n_ras_a` or `n_ras_b`, then one column per core
cycle, the low byte with `n_cas_0` in the first half of the cycle and the high byte with `n_cas_1` in the second half,
and one precharge cycle after the burst. Bursts stay within a 512-byte DRAM page. Refresh cycles assert both `n_ras`
pins at the same time (RAS-only refresh); other cycles assert one of them.

### ROM and I/O devices

Only memory-mapped I/O; I/O devices and ROMs are treated the same. The qualifier `n_nren` marks non-DRAM accesses
(DRAM accesses use `n_ras_a/b`).

The full address is rebuilt outside: a row address latch captures the address pins on the falling edge of `n_nren`
(`addr[22:12]`); the following falling edge of `n_cas_0` or `n_cas_1` marks the start of the transfer and the
availability of the low address bits. All non-DRAM transfers are 8 bits wide (a 16-bit access becomes two), and the
address pins carry a 16-bit address, so `addr[0]` is recovered from which `n_cas` is asserted (`n_cas_0`: even).

An address decoder can use the top address bits, present in the first address cycle, to select between devices, which
leaves it time; no chip select should be issued before the second part of the address cycle, marked by one of the
`n_cas` signals.

Non-DRAM cycles don't burst.

### Wait states

Non-DRAM accesses have internal and external wait states. The internal ones come from address bits 31..28, giving 16
settings: 0 means 15 wait states, any other value one less than the value (use 1 for no wait states). The setting is
ignored for DRAM and CSR accesses, though bits 31..28 are reserved there as well. The 16 wait-state settings alias to
the same memory, so a fine-grained wait-state control needs no configuration logic: address 0 (the boot vector) has the
most wait states, so even very slow ROMs boot, and software can jump to an alias with fewer once it knows the device.

External wait states: after the internal ones, the cycle is extended for as long as `n_wait` is low; it is sampled at
the end of each core cycle (E0) from the last internal wait state on, while `n_nren` and an `n_cas` are asserted. Several devices can share `n_wait` through a
wired AND (open collector); with no external wait states, tie it high (a pull-up on the board). `n_wait` is ignored for
DRAM and CSR accesses. For DMA cycles see "Wait states and DMA".

After a non-DRAM cycle's strobes rise (at E0 of `nr_last`, a cycle with no strobe asserted, followed by at least one
idle cycle), the bus holds: the write data at least until Q1 of the cycle after `nr_last` (1¼ cycles), the address
until the next cycle's row appears (at least 1¾ cycles), `n_we` until the next cycle starts (at least two cycles).

### Bus cycle timing

The diagrams show each kind of bus cycle as the test system's simulation produced it (the strobes, address, write
data and `n_wait` from its pin log; read data drawn where it is sampled). `timing/extract.sh` regenerates them: it
builds the test system with its pin log, runs `timing/cycles.s` and `tests/dma.s`, finds each example in the logs
(`timing/gen.py`) and renders the SVGs (`timing/render.sh`). `clk` is the pin clock: its rising edges
alternate between E0, where a core cycle starts, and E1, the middle; its falling edges are the quarter points Q1 and
Q3. The `cycle` row names the bus interface state of each core cycle. The timing names are those of the DRAM data
sheets, as `design.md` ("Bus interface") uses them; it gives the values the netlist allows. In core cycles:

- **Row address** (DRAM and non-DRAM): on the pins from Q3 before RAS or `n_nren` falls (E0) to Q1 after it: t_ASR
  and t_RAH a quarter cycle each.
- **Column address**: at Q1, a quarter before `n_cas_0` falls at E1 (t_ASC); it changes at the next Q1, a quarter after
  `n_cas_1` fell at E0 (t_CAH). In a non-DRAM cycle the column comes at Q1 of the row cycle and CAS falls at the next
  E0.
- **DRAM read data** is sampled where its CAS rises: the low byte at E0 (half a cycle after `n_cas_0` fell: t_CAC),
  the high byte at E1. t_AA runs from the column (Q1) to that edge, t_RAC from RAS falling to the first low-byte
  sample, a cycle. The DRAM needs no data hold after CAS rises (t_OFF 0).
- **DRAM write data**: the low byte at Q1, the high byte at Q3, each a quarter before its CAS falls (t_DS) and held a
  quarter after (t_DH). `n_we` falls with RAS.
- **Non-DRAM read data** is sampled at the E0 where its CAS rises.

![8-byte DRAM burst read](timing/dram_burst_read.svg)

![4-byte DRAM burst write](timing/dram_burst_write.svg)

Writes come from stores, so a write burst has at most two beats (four bytes); read bursts are fetches, up to a
512-byte page.

![Two back-to-back 2-byte DRAM cycles](timing/dram_single.svg)

Between two DRAM cycles RAS is high for at least one core cycle (precharge).

![DRAM refresh cycle](timing/dram_refresh.svg)

Refresh cycles assert both `n_ras_a` and `n_ras_b` at once; other cycles assert one of them.

![16-bit non-DRAM access](timing/nram_16bit.svg)

A 16-bit non-DRAM access is two 8-bit cycles, the even byte (`n_cas_0`) first, with a row phase each.

![Non-DRAM cycle, 2 internal wait states](timing/nram_2ws.svg)

![Non-DRAM cycle, 1 internal and 1 external wait state](timing/nram_1ws_1ext.svg)

The external wait state came from a test-bench device holding `n_wait` low across the E0 at which it is first
sampled.

## Memory map

The top 4 bits of the 4 GB physical address space select the wait states (above), which leaves 256 MB, in four 64 MB
regions by address bits 27..26:

| Bits 27..26 | Range | Usage | Qualifier |
|---|---|---|---|
| `nram_base` (default 0) | 0x000_0000 - 0x3ff_ffff | non-DRAM (ROM, I/O) | n_nren |
| any other value | 0x400_0000 - 0xfff_ffff | DRAM (16 MB decoded, aliased over the regions) | n_ras_a/b |

The Anachron system uses 0x800_0000 for DRAM (the ISS's `espresso` model and the test system: DRAM at 0x0800_0000,
ROM at 0). Of the non-DRAM region the external bus decodes 8 MB (`addr[22:0]`).

## Address translation and protection

In TASK mode Ristretto translates logical addresses by an offset:

    <physical address> = <logical address> + <base register>

with one base register for instruction fetches (`csr_pmem_base`) and one for loads and stores (`csr_dmem_base`). Each
TASK-mode logical address is also compared with a limit register (`csr_pmem_limit`, `csr_dmem_limit`): if its bits
27..10 exceed the limit, the access raises an access violation (`exc_inst_av`, `exc_mem_av`). The exact arithmetic is
in `spec.md`, "Memory and protection".

In SCHEDULER mode logical and physical addresses are the same and there is no protection.

The registers keep bits 27..10; the low 10 bits read 0, so base and limit are 1 KB aligned. A limit of 0 still gives a
TASK-mode process 1 KB: there is no way to deny it all memory. To give a task the whole physical address space, set the
bases to 0 and the limits to 0xffff_fc00.

This enables basic process isolation, with obvious limits: a task reaches two contiguous regions (code and data),
which in practice means DRAM only, so I/O goes through SCHEDULER mode (or a fully trusted task); fragmentation needs
defragmentation by copying; shared memory between processes is impractical, and so are virtual memory and
memory-mapped files. A paging MMU doesn't fit the 1.5 µm silicon budget. Separate code and data registers allow
shared code: a library or program loaded several times shares its code segment and only needs new data segments.

## Exceptions and interrupts

**Cause.** `csr_ecause` holds the cause of the last exception, also in SCHEDULER mode (useful for polling interrupts
and for telling a reset from a SCHEDULER-mode exception, both of which start at address 0). It clears when read. The
cause of a restart can be lost: a TASK-mode exception moves to SCHEDULER mode, and a second, SCHEDULER-mode exception
before software read `csr_ecause` restarts at 0 with only the second cause recorded.

| Value | Name | Description |
|---|---|---|
| 0x0000 | `exc_reset` | Hardware reset (also the value after a read) |
| 0x0010 | `exc_hwi` | Hardware interrupt (taken only in TASK mode) |
| 0x0020 | `exc_swi_0` | SWI 0 (FILL) |
| 0x0021 | `exc_swi_1` | SWI 1 (BREAK) |
| 0x0022 | `exc_swi_2` | SWI 2 (SYSCALL) |
| 0x0023 - 0x0027 | `exc_swi_3` - `exc_swi_7` | SWI 3 - 7 |
| 0x0030 | `exc_unknown_inst` | Undefined instruction |
| 0x0031 | `exc_type` | Type error (never raised) |
| 0x0032 | `exc_unaligned` | Unaligned memory access |
| 0x0040 | `exc_inst_av` | Instruction fetch access violation |
| 0x0041 | `exc_mem_av` | Memory access violation |

**Address.** `csr_eaddr` holds the logical address of the operation that caused the last exception: the instruction's
address (fetch violation, `swi`, interrupt: the next instruction to execute) or the memory address (unaligned access,
read/write violation). It doesn't clear on read.

**Interrupts.** The interrupt input `n_int` is level-sensitive, active low, and synchronized by two flip-flops; each
source needs its own clear logic, and the handler clears the request at its source. Several sources can share
`n_int` through a wired AND. The DMA controller's and the timer's interrupts are ORed into the same request. In TASK
mode an interrupt is taken between instructions as `exc_hwi` (switching to SCHEDULER mode); in SCHEDULER mode
execution continues and only `csr_ecause` is set to `exc_hwi`, so SCHEDULER-mode code polls for interrupts. `woi`
waits for an interrupt.

What each exception does to the registers and modes is in `spec.md`, "Exceptions, interrupts and modes".

## CSRs

The CSRs are Ristretto's internal registers and peripherals, accessed with the CSR instructions; there are 65536 CSR
addresses, most unused. Addresses from 0x8000 are reachable from both modes; those below only from SCHEDULER mode (in
TASK mode an access to `x` goes to `x | 0x8000`). Reads of unused addresses return 0 and writes to them are ignored.

| Address | Name | Access | Reset | Description |
|---|---|---|---|---|
| 0x0000 | `csr_ecause` | R, clears on read | 0 | Exception cause |
| 0x0001 | `csr_eaddr` | R | undefined | Exception address |
| 0x0080 | `csr_pmem_base` | R/W | 0 | Base address for code (fetches) |
| 0x0081 | `csr_pmem_limit` | R/W | 0 | Limit address for code |
| 0x0082 | `csr_dmem_base` | R/W | 0 | Base address for data (loads and stores) |
| 0x0083 | `csr_dmem_limit` | R/W | 0 | Limit address for data |
| 0x0200 | `bus_if_cfg_reg` | R/W | 0x0000_0080 | Bus interface configuration |
| 0x0300 + 4i | `dma_cha_i_addr` | R/W | 0 | DMA channel i address (i = 0 - 3) |
| 0x0301 + 4i | `dma_cha_i_limit` | R/W | 0 | DMA channel i limit |
| 0x0302 + 4i | `dma_cha_i_config` | R/W | 0 | DMA channel i configuration |
| 0x0303 + 4i | `dma_cha_i_status` | R | 0 | DMA channel i status |
| 0x0310 | `dma_int_stat` | R/W1C | 0 | DMA interrupt status (all channels) |
| 0x0400 | `timer_val_limit` | R/W | 0 | Timer limit when written (every write also restarts the counter at 0), current count when read |
| 0x0401 | `timer_int_status` | R/W1C | 0 | Bit 0: timer interrupt pending |
| 0x0402 | `timer_ctrl` | R/W | 0 | Bit 0: timer interrupt enabled (the counter runs regardless) |
| 0x0500 | `spltbus_cfg` | R/W | 0 | Split-bus configuration |
| 0x8000 | `csr_mach_arch` | R | 0 | Machine architecture and version |
| 0x8001 | `csr_capability` | R | | Bit 0 `FP_SUPPORT` (clear), bit 1 `MUL_SUPPORT`, bit 2 `SHIFT_SUPPORT` (from the build options) |

Without a DMA controller, timer or split-bus logic (build options) their addresses are unused.

## Bus interface

The bus interface serves, in decreasing priority: the refresh generator, the DMA controller, the CPU's data port and
its fetch port. It arbitrates in its idle state only, and the winner keeps the bus until its burst (or bus-master
grant) ends; the state machine returns to idle between requests. In split-bus operation the external master's bank
and I/O window are blocked for the CPU (see "Split-bus support").

The bus strobes are glitch-free: RAS, `n_nren` and `n_we` come straight from flip-flops, and each CAS from one gate
whose inputs change one at a time. A reset during a DRAM burst lets the beat in flight complete, precharges and goes
idle (no shortened CAS pulse).

`bus_if_cfg_reg` (CSR 0x0200):

| Bits | Name | Reset | Description |
|---|---|---|---|
| 7..0 | `refresh_counter` | 0x80 | Refresh period divider, in core cycles (0 means 256) |
| 8 | `refresh_disable` | 0 | 1 disables DRAM refresh |
| 10..9 | `dram_bank_size` | 0 | DRAM bank size: 0 128 KB, 1 512 KB, 2 2 MB, 3 8 MB |
| 11 | `dram_bank_swap` | 0 | 1 swaps the two banks in the memory map |
| 12 | `dram_single_bank` | 0 | 1: both `n_ras` pins select the same bank |

### Refresh

A timer counts `refresh_counter` core cycles, and each period another refresh is owed. The bus interface serves owed
refreshes between its other cycles at the highest priority, as RAS-only cycles on both banks, and the 11-bit refresh
row counter advances after each (wrapping after 2047). Up to three owed refreshes are kept, so a long burst or
bus-master grant loses none. The default, every 128 cycles, refreshes most DRAMs at 8.3 MHz or faster: it meets
2 ms/128 rows, 4 ms/256, 8 ms/512, 16 ms/1024 and 32 ms/2048 (check the DRAM's data sheet). Other clock rates or DRAMs
need another setting. Reading `refresh_counter` returns the divider as written.

## DMA

A DMA controller of four channels (a build option: 0 to 4) with independent request/grant pins and a terminal-count
output. It transfers I/O to memory, memory to I/O, and I/O to I/O (a transfer whose memory side nobody uses);
memory-to-memory transfers are not supported.

| Pin | Direction | Description |
|---|---|---|
| drq_0 - drq_3 | Input | DMA request, programmable polarity |
| n_dack_0 - n_dack_3 | Output | DMA acknowledge, active low |
| dma_tc | Output | Terminal count, active high |

**Requests.** Single mode: each assertion of `drq_x` gives one transfer (one per rising edge of the request,
remembered until served). Burst mode: transfers continue as long as `drq_x` is asserted. The polarity of each request
is programmable, and the clock-domain crossing (two flip-flops) can be turned off for lower latency; then the
requester must meet setup and hold against Ristretto's clock (a synchronous peripheral).

**Transfers.** One byte per transfer, on the lane of address bit 0; the address counts up by one. A channel is active
from the write of its address register until its last transfer, the one at which the address reaches the limit: that
transfer asserts `dma_tc` together with `n_dack_x`, the channel goes inactive and, with its interrupt enabled, sets its
pending bit. Software re-activates the channel for more transfers.

**Priority.** Channels are high or low priority; round-robin arbitration within each group, high before low. A
burst-mode channel whose request stays up holds the CPU off the bus until its block is done.

### Registers

The DMA registers are CSRs, SCHEDULER mode only, all reset to 0:

| CSR address | Name | Access | Description |
|---|---|---|---|
| 0x0300 + 4i | `dma_cha_i_addr` | R/W | First/current address of the transfer (wait states in bits 31..28); writing it activates the channel |
| 0x0301 + 4i | `dma_cha_i_limit` | R/W | Address of the last transfer |
| 0x0302 + 4i | `dma_cha_i_config` | R/W | Configuration; writing it deactivates the channel |
| 0x0303 + 4i | `dma_cha_i_status` | R | Status |
| 0x0310 | `dma_int_stat` | R/W1C | Interrupt pending bits of all channels |

Configuration register (the same for all channels):

| Bit | Name | Description |
|---|---|---|
| 0 | `dma_cfg_bit_single` | 1: single request mode; 0: burst mode |
| 1 | `dma_cfg_bit_read_not_write` | 1: transfers from memory; 0: to memory |
| 2 | `dma_cfg_bit_int_enable` | 1: the channel raises an interrupt after its last transfer |
| 3 | `dma_cfg_bit_is_master` | 1: the channel is a bus-master requester; 0: a normal DMA channel |
| 4 | `dma_cfg_bit_high_priority` | 1: high arbitration priority; 0: low |
| 5 | `dma_cfg_bit_req_polarity` | 1: the request pin is active high; 0: active low (the reset value) |
| 6 | `dma_cfg_bit_req_no_cdc` | 1: synchronous requester (no clock-domain crossing); 0: asynchronous |

Status register:

| Bit | Name | Description |
|---|---|---|
| 0 | `dma_stat_bit_ch_active` | The channel is active and responds to requests |
| 1 | `dma_stat_bit_ch_req_pending` | The channel is requesting the bus |
| 2 | `dma_stat_bit_ch_int_pending` | The channel requests an interrupt (a copy of its `dma_int_stat` bit) |

`dma_int_stat` has bit i for channel i: set when the channel starts requesting an interrupt, cleared (with the
request) by writing 1 to it. The OR of the pending bits is ORed into the CPU's interrupt request.

A transfer is programmed by writing the configuration, then the limit, then the address register, which activates
the channel. The configuration reads back as written. Since the request polarity resets to active low, a channel with
an active-high requester must be configured before it is activated.

### Data transfer during DMA cycles

The controller generates the bus control signals and the memory address, never the data. For an I/O to memory
transfer it generates a DRAM write cycle while asserting `n_dack_x`: the peripheral puts the data on the bus and the
DRAM latches it. For memory to I/O it generates a DRAM read cycle, and the peripheral latches the data the DRAM puts on
the bus.

A DMA cycle is a DRAM cycle with non-DRAM timing, one byte, no bursts: the row with RAS, then the column; RAS,
`n_dack_x` and `n_we` for the whole cycle; the data bus isn't driven by Ristretto. For a read, CAS falls after the
first cycle, so the DRAM's data is on the bus well before the peripheral takes it as `n_dack_x` rises; for a write,
CAS falls only in the last cycle, after the wait states that gave the peripheral time to drive the data, which the
DRAM latches as CAS falls. Read and write cycles take the same number of cycles. A DMA cycle under reset runs to its end, but
`n_dack_x` and `dma_tc` drop at once.

### Wait states and DMA

The wait states for the I/O device to respond come from the top four bits of the transfer address; the programmed
wait states are always used, even for DRAM targets. `n_wait` can extend the transfer further; it is sampled at the
end of each `dma_wait` cycle once the internal wait states are over.

![DMA cycles, no wait states](timing/dma_0ws.svg)

![DMA cycles with wait states](timing/dma_ws.svg)

The column address comes at Q1 of the first cycle, so t_ASC is three quarters of a cycle. On a read the DRAM drives
its data t_CAC after CAS falls; the peripheral takes it as `n_dack_x` rises. On a write the peripheral's data must be
valid t_DS before CAS falls at the start of the last cycle and held until `n_dack_x` rises.

### Bus-master support

Any channel can serve an external bus master. The master requests the bus by asserting `drq_x`. Ristretto, after
completing any running burst and its own arbitration, turns off the drivers of all external bus pins and acknowledges
by asserting `n_dack_x` (the bus grant).

Ristretto grants the bus only from its idle state. At the clock edge where `n_dack_x` and `bus_en` go low, `n_ras`,
`n_cas` and `n_nren` have been inactive for at least one full core cycle, so the master may start a RAS cycle at once
if the DRAM's precharge time is less than one cycle; `n_we` is inactive too. The data drivers turn off at the same
edge.

The master then controls the bus. It keeps `drq_x` asserted as long as it needs the bus and de-asserts it to give the
bus back; Ristretto then de-asserts `n_dack_x`. A grant isn't taken back when software deactivates the channel, only
when the master drops its request, and it ends at reset (the master must release the bus on the same reset). Refresh
waits during a grant (up to three owed refreshes are kept).

![Bus-master grant and release](timing/bus_master.svg)

The request went through the channel's synchronizer (no-CDC bit clear) in this example, which is why `n_dack_x`
rises a few cycles after `drq_x` fell.

### Split-bus support

Channel 0's pins can be switched to split-bus operation. Then an external master requests one of the RAS banks of the
bus by asserting `drq_0`. Ristretto breaks any burst in progress, finishes its bus activity and vacates the
pre-programmed RAS bank, then asserts `n_dack_0`. It continues to work on the other bank and stalls only when code,
instruction fetch or a DMA operation needs the vacated bank.

Ristretto asserts `n_dack_0` at most one core cycle after the latest of: the request being registered, the selected
bank being idle, and no matching I/O access running. It doesn't guarantee that the DRAM's precharge time has passed
when it asserts `n_dack_0`: the master ensures that by monitoring `n_ras`.

Ristretto suspends DRAM refresh on both banks for the duration of the request. Since it can only hold back up to three
refreshes, the bus should not be held for more than two refresh periods (most DRAMs need a refresh every 15.5 µs on
average).

Ristretto resumes when `drq_0` is de-asserted: it first de-asserts `n_dack_0`, and one core cycle later it may drive
the bus fully.

The cooperating devices monitor the bank's RAS and honour the DRAM precharge time when they take over the bus. In
particular: when Ristretto releases the bus, it turns off the driver of the bank's RAS pin and starts monitoring it.
When it sees the external device let go, it drives `n_ras` low no earlier than one core cycle after it saw the
external master's RAS go high.

While split-bus operation is enabled, DMA channel 0 is disconnected from its request and grant pins: it sees no
requests. Its configuration registers (including whether it is active) are unchanged.

`n_dack_0` can control bus isolation devices between the two masters.

**I/O interlock.** Besides the DRAM bank, I/O register accesses to the external master are coordinated: while
split-bus operation is enabled and the external master requests the bus, every non-DRAM access is tested against
`spltbus_cfg_io_mask` and `spltbus_cfg_io_test`. Non-DRAM addresses are 0x000_0000 - 0x3ff_ffff, aliased for every
wait-state setting; of these 64 MB the external bus decodes 8 MB. Physical address bits A9 - A22 are compared: a bit
whose mask bit is clear is ignored, one whose mask bit is set must equal its test bit. Bit 4 of `spltbus_cfg` (the
mask's lowest bit) compares A9, bit 17 A22; bits 18 - 31 hold the test values for A9 - A22. If every bit is ignored or
matches, the access matches: the CPU stalls until the external master releases the bus, then completes the access.

If Ristretto registers a split-bus request during a conflicting operation (an access to the bank or a matching I/O
transfer), it holds off `n_dack_0` until that operation completes (an instruction fetch burst is cut).

**Bus-master channels and split-bus operation.** Split-bus operation doesn't mix with bus mastering unless the split-bus
requester monitors `n_dack_0`: a bus master can't detect split-bus requests, and Ristretto can't vacate the bus in time.
Software must not enable both at once unless the split-bus requester is known to monitor `n_dack_0`. Ristretto never
asserts `n_dack_0` in split-bus mode while the bus is granted to a bus master, nor grants a bus-master channel while a
split-bus grant is active.

**`spltbus_cfg`** (CSR 0x0500):

| Bits | Name | Description |
|---|---|---|
| 0 | `spltbus_cfg_enable` | 1: `drq_0` and `n_dack_0` operate in split-bus mode; 0: DMA mode (the reset value) |
| 1 | `spltbus_cfg_bit_req_polarity` | 1: `drq_0` is active high; 0: active low (the reset value) |
| 2 | `spltbus_cfg_bit_req_no_cdc` | 1: synchronous requester; 0: asynchronous |
| 3 | `spltbus_cfg_bit_bank_sel` | 1: the shared bank is `n_ras_a`; 0: `n_ras_b` |
| 17..4 | `spltbus_cfg_io_mask` | A bit set enables the comparison of the corresponding address bit |
| 31..18 | `spltbus_cfg_io_test` | The value each enabled address bit must have |

**RAS connection.** The shared bank's RAS line is tri-stated by Ristretto, so it can be wired directly to the external
master, which also tri-states its RAS when it has no bus operation. An external pull-up keeps the line inactive; each
side tri-states only after driving the line high (otherwise the rising edge of RAS would depend on the pull-up and the
wire capacitance). Both parties can monitor each other's activity. The external master may enable its bus drivers no
earlier than two (four with the clock-domain crossing) core cycles after asserting `drq_0` and at least one core cycle
after it saw `n_ras` and the register-access chip select inactive.

**Handshake from the external master's side.** The master either monitors `n_dack_0`, or infers the grant from: it
requested the bus (`drq_0` asserted), the bank's RAS is inactive, and the register-access chip select is inactive.
It must allow Ristretto time to register the request: at least one core cycle without the clock-domain crossing, three
with it. If the CPU and the master share the clock, the crossing can be turned off.

**Reset.** An external master must power up in a state where it never requests the bus without software action:
software first programs `spltbus_cfg`, otherwise the bus can conflict.

**Single-bank operation.** With one DRAM bank every DRAM access stalls the CPU during a grant: `spltbus_cfg_bit_bank_sel`
is ignored, since every cycle drives both RAS pins, and Ristretto releases and monitors both `n_ras` pins.

**Activation.** Split-bus operation starts when `spltbus_cfg` is written with `spltbus_cfg_enable` set and stops when it
is written with the bit clear. System design and software ensure that no request is active on `drq_0` (nor its
response) when the pins switch between DMA and split-bus mode; Ristretto ensures that the pin multiplexer itself
doesn't glitch `n_dack_0`.

**Isolation switches.** For efficient bus sharing, isolation switches between Ristretto and the shared DRAM bank sever
the address and data buses and the `n_cas_x` and `n_we` lines while engaged.

### Pin drivers and bus-interface signals

Ristretto is a core: the tri-state drivers of its bus pins are outside it, in the pad ring of an ASIC or the RTL
wrapper of an FPGA build. It provides the driver enables and, where it needs them, the pin inputs:

| Pins | Enable | Released (driver off) |
|---|---|---|
| address, `n_cas_x`, `n_we`, `n_nren` | `bus_en` | during a bus-master grant (`bus_en` low) |
| data out | `data_out_en` | outside write cycles, and during a bus-master grant |
| `n_ras_a`, `n_ras_b` | `n_ras_x_en` | during a bus-master grant (both) and a split-bus grant (the selected bank; both in single-bank operation) |
| `n_dack_x`, `dma_tc`, `bus_en` | (none) | never: always driven |

The pad ring or wrapper turns off the drivers of the address, `n_cas_x`, `n_we` and `n_nren` while `bus_en` is low, of
the data pins while `data_out_en` is low, and of each `n_ras_x` while its `n_ras_x_en` is low. `data_out_en` is always
low while `bus_en` is low. While its drivers are off, Ristretto still drives every strobe output to its inactive level.

The two `n_ras_x` pins are bidirectional: `n_ras_a_in` and `n_ras_b_in` bring the levels at the pins (after the pad's
input buffer) back into Ristretto, which uses them to time the DRAM precharge when it takes a bank back after a
split-bus grant. They are sampled on Ristretto's clock without synchronization, which assumes the external master runs
on the same clock (as the no-CDC request does). Each line needs a pull-up on the board. Ristretto turns off an
`n_ras_x` driver only after driving the pin high for at least one core cycle, and turns it back on with the pin already
driven high, so the pull-up never has to make a RAS edge; then it drives `n_ras_x` low no earlier than one core cycle
after it saw the pin (through `n_ras_x_in`) go high.

In a system without split-bus operation the RAS enables are equal to `bus_en`, and the inputs can be left unused (tied
high).

## Timer

A 32-bit counter (a build option) counts up every core cycle from 0 to the limit and starts again at 0, so it reaches
the limit every limit + 1 cycles. Every write of `timer_val_limit` sets the limit and restarts the count at 0, also a
write of an unchanged value; a read returns the current count. While `timer_ctrl` bit 0 is set, reaching the limit
sets the interrupt pending bit (`timer_int_status` bit 0, write 1 to clear), which is ORed into the CPU's interrupt
request; the counter runs whether or not the interrupt is enabled. With the reset limit of 0 the count stays 0 and an
enabled timer interrupts every cycle, so software sets the limit before enabling the interrupt. The registers are at
exactly 0x0400 - 0x0402 (SCHEDULER mode only); other 0x04xx addresses are unused.
