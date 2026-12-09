# Memory interface and memory map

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
DRAM and CSR accesses. For DMA cycles see [Wait states and DMA](dma.md#wait-states-and-dma).

After a non-DRAM cycle's strobes rise (at E0 of `nr_last`, a cycle with no strobe asserted, followed by at least one
idle cycle), the bus holds: the write data at least until Q1 of the cycle after `nr_last` (1¼ cycles), the address
until the next cycle's row appears (at least 1¾ cycles), `n_we` until the next cycle starts (at least two cycles).

## Memory map

The top 4 bits of the 4 GB physical address space select the wait states (above), which leaves 256 MB, in four 64 MB
regions by address bits 27..26:

| Bits 27..26 | Range | Usage | Qualifier |
|---|---|---|---|
| `nram_base` (default 0) | 0x000_0000 - 0x3ff_ffff | non-DRAM (ROM, I/O) | n_nren |
| any other value | 0x400_0000 - 0xfff_ffff | DRAM (16 MB decoded, aliased over the regions) | n_ras_a/b |

The Anachron system uses 0x800_0000 for DRAM (the ISS's `espresso` model and the test system: DRAM at 0x0800_0000,
ROM at 0). Of the non-DRAM region the external bus decodes 8 MB (`addr[22:0]`).
