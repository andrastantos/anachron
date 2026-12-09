# Ristretto: what it implements

Ristretto is an implementation of the Brew ISA for the Anachron system, written from scratch to be small. This document is the contract it is built and tested against. It is not an ISA description: the ISA is in
`brew/docs_src`.

**Sources, in order of precedence:**

1. The instruction-set simulator (ISS), `brew-binutils-gdb`: `opcodes/brew-decode.c` (`brew_sim_insn`: every
   instruction's semantics), `sim/brew/interp.c` (`sim_engine_run`, `step`: instruction stepping, exceptions, mode
   changes), `sim/brew/models.c` (the Anachron system model, named `espresso`: memory map, protection, CSRs). The
   reference run is
   `brew-none-elf-run --model espresso --environment operating`.
2. The system interface, the book `docs/cpu_espresso` (pins, clock, memory interface, memory map, exceptions, CSRs, peripherals),
   and the ISA documents in `brew/docs_src`. Where the ISS is silent and the book had to decide, the case is
   listed in `iss_followups.md`: it marks a place where the ISS should say more.

Behaviour is defined at the architectural level: results, memory contents, exceptions and their CSR values, mode
changes. Cycle timing is free (the ISS has none) except for the external bus protocol, which must be what the
Anachron system's memories and devices expect.

## Programmer-visible state

- `$r0` … `$r14` (32 bits; register index 15 is an escape in every field, never a register). Undefined after
  reset (the ISS sets `$sp` to 0x01000000; tests must not depend on it).
- `$spc` (SCHEDULER mode PC) and `$tpc` (TASK mode PC), 32 bits each, bit 0 ignored for fetches. `$pc` is whichever
  belongs to the current mode.
- The mode: SCHEDULER or TASK. Reset: SCHEDULER, `$spc` = 0.
- The load-lock: one address and a valid bit (`memll` sets, `memsc` checks and clears; any mode change and reset
  clear it).
- CSRs (below).

The type-less variant only: every register is INT32. Register types do not exist in Ristretto.

## Instruction length

From the first 16-bit word alone (`brew_insn_len`, mirrored in `brew/docs_src/check_isa.py:get_inst_len`): an
immediate `E` follows if D = f, or C = f and (B ≠ f or A = f), or C = e and A = f, or C < c and (B = f or A = f).
`E` is 16 bits (32-bit instruction) if D = f or A ≠ f, else 32 bits (48-bit instruction); without `E` the
instruction is 16 bits. So: branches and the short forms (B = f) have a 16-bit `E`; the forms with A = f (binary ALU
with a 32-bit constant, `.00f`, `20ef`…, absolute `.e.f`/`.f.f` memory references) a 32-bit `E`. Prefix
instructions and the extension groups (field D = C = 0xf, or the other `UNKNOWN` patterns at the top of
`brew_sim_insn`) raise `exc_unknown_inst`.

## Instructions

Field names: the first word is `D C B A` (bits 15..12, 11..8, 7..4, 3..0); `E` is the 16- or 32-bit immediate after
it (16-bit `E` is sign-extended to 32 bits). `.` in a pattern means any value except 0xf. All arithmetic is 32-bit
two's complement, wrapping.

| Group | Patterns | Semantics (ISS) |
|---|---|---|
| Software interrupts | `0000` … `7000` | `fill`, `break`, `syscall`, `swi 3` … `swi 7`: raise `exc_swi_0` … `exc_swi_7` |
| Mode | `8000` `stm` | switch to TASK mode (fetch continues at `$tpc`) |
| Power | `9000` `woi`, `a000` `pflush` | `pflush`: no effect. `woi`: no effect in the ISS; Ristretto waits for an interrupt (see follow-ups) |
| Fence | `.001` with bits 15..12 as flags | no effect (in-order, single master for the CPU) |
| PC moves | `.002` `$pc <- $rD`, `.003` `$tpc <- $rD`, `.004` `$rD <- $pc`, `.005` `$rD <- $tpc` | `$pc <- …` is a jump; writing `$tpc` is a jump only in TASK mode. `$rD <- $pc` reads the address of this instruction |
| Load immediate | `.00f` (48-bit), `.0f0` (32-bit, E sign-extended) | `$rD <- E` |
| Unary | `.01.` tiny, `.02.` link, `.03.` negate, `.04.` not, `.05.` bse, `.06.` wse | `$rD <- A` as 4-bit ones'-complement (−7 … 7), `$rD <- $pc + 2A`, `-$rA`, `~$rA`, sign-extend byte / halfword of `$rA` |
| Binary ALU, register | `.1..` xor, `.2..` or, `.3..` and, `.4..` add, `.5..` sub, `.6..` `<<`, `.7..` `>>`, `.8..` `>>>`, `.9..` `*` | `$rD <- $rA op $rB`; shift amounts use the low 5 bits; `*` keeps the low 32 bits |
| Binary ALU, 32-bit immediate (field A = f) | `.1.f` … `.9.f` | `$rD <- E op $rB` (shifts: `E << $rB` etc.) |
| Binary ALU, short immediate (field B = f) | `.1f.` … `.9f.` | `$rD <- E op $rA`, except shifts: `$rD <- $rA op E` (`swap_short_ops`) |
| Tiny add | `.b..` | `$rD <- $rB + A` (A as 4-bit ones'-complement) |
| Jumps and calls | `20ef`/`20fe` `$pc <- E`, `30ef`/`30fe` `$tpc <- E`, `40ef`/`40fe` `call E` | `call`: `$lr <- address of the next instruction`, `$pc <- E` |
| CSR | `.0f8` `$rD <- CSR[E]`, `.0f9` `CSR[E] <- $rD` | see CSRs |
| Tiny load/store | `.c..` store, `.d..` load | `mem32[$fp or $sp (A bit 0) + sext(bits 7..1) × 4]`, 32-bit |
| Load/store, `.e..` (no offset) and `.f..` (with E) | field B: 4 `mem8`, 5 `mem16`, 6 `mem32`, 7 `memll32`, 8 `mem8 <-`, 9 `mem16 <-`, a `mem32 <-`, b `memsc32 <-`, c `smem8`, d `smem16` | address `$rA (+ E)`; field A = f means no base register (absolute `E`). Loads zero-extend unless `smem`. `memsc`: store only if the lock is valid for this address, `$rD <- 0` on success, 1 on failure; clears the lock |
| Memory-indirect | field B = e: D = 1 `inv32` (no effect), 2 `$pc <- mem32[…]`, 3 `$tpc <- mem32[…]`, 4 `call mem32[…]` | as the PC moves above, the target loaded from memory |
| Compare with zero | `f00.` … `f05.`, `f08.` … `f0d.` | `if $rA ==, !=, <, >=, >, <= 0` (signed), `$pc <- $pc + offset`. The `f08`–`f0d` forms are the same in the type-less variant |
| Compare | `f1..` `==`, `f2..` `!=`, `f3..` signed `<`, `f4..` signed `>=`, `f5..` `<`, `f6..` `>=`; `f9..` … `fe..` the same | `if $rB op $rA $pc <- $pc + offset` |
| Bit test | `f.f.` `if $rA[bit] == 1`, `f..f` `if $rB[bit] == 0` | bit from field C: 0 1 2 3 4 5 6 7 8 9 14 15 16 30 31 |

Branch offsets: `E` with its LSB moved to bit 16 (`brew_unmunge_address`): range −65536 … +65534, relative to the
branch's own address.

**Not implemented** (raise `exc_unknown_inst`): `popcnt` (`.07.`), `1 /` (`.08.`), `rsqrt`
(`.09.`), every type instruction (`.0c.`, `.0d.`, `.0e.`, `.a..`, `80ef`, `90ef`, bulk type load/store `.e0.` …
`.e3.`, `.f0.` … `.f3.`), and every other `UNKNOWN` encoding of `brew_sim_insn`. Multiply (all `.9..` forms) and
shifts (`.6..` … `.8..`) raise it too when the core is built without them (`has_multiply`, `has_shift`), and
`csr_capability` reports that.

## Exceptions, interrupts and modes

- An exception in TASK mode (`interp.c`, after `brew_sim_insn`): the instruction has no effect (registers, memory and
  `$tpc` unchanged; a faulting load leaves `$rD` unchanged); `csr_ecause` gets the cause; `csr_eaddr` gets the
  logical target address for `exc_unaligned`, `exc_mem_av` and `exc_inst_av`, the instruction's own address
  otherwise; the CPU switches to SCHEDULER mode and continues at `$spc` (which still points after the `stm` that
  entered TASK mode). `$tpc` keeps pointing at the excepting instruction (also for `syscall`: the scheduler steps
  over it).
- An exception in SCHEDULER mode: `csr_ecause` and `csr_eaddr` as above, then execution restarts at address 0 in
  SCHEDULER mode, like a reset (`docs/cpu_espresso/boot.md`, "Reset and boot"; the ISS stops instead: follow-up).
- Interrupt (`n_int`, level-sensitive, active low; `docs/cpu_espresso/exceptions.md`, "Exceptions and interrupts"; not modelled in the ISS):
  in TASK mode, taken between instructions as an exception `exc_hwi` (`csr_eaddr` = the address of the next
  instruction to execute, which is where `$tpc` points); in SCHEDULER mode only `csr_ecause <- exc_hwi`, execution
  continues.
- Causes: `exc_reset` 0x00, `exc_hwi` 0x10, `exc_swi_0` … `exc_swi_7` 0x20 … 0x27, `exc_unknown_inst` 0x30,
  `exc_type` 0x31 (never raised), `exc_unaligned` 0x32, `exc_inst_av` 0x40, `exc_mem_av` 0x41.
- Alignment: 16-bit accesses on even addresses, 32-bit on multiples of 4, else `exc_unaligned` (also in SCHEDULER
  mode). Instruction fetches ignore bit 0 of the PC.
- A mode change in either direction clears the load-lock.

## Memory and protection

- Physical addresses (the ISS's system model): bits 31..28 select wait states and are otherwise ignored; ROM at 0
  (non-DRAM bus), DRAM at 0x0800_0000. The external bus decodes the rest (`docs/cpu_espresso/memory.md`, "Memory map").
- SCHEDULER mode: logical = physical, no checks.
- TASK mode: fetches use `csr_pmem_base`/`csr_pmem_limit`, loads and stores `csr_dmem_base`/`csr_dmem_limit`. With
  `a` = logical address & 0x0fff_ffff: an access violation (`exc_inst_av` / `exc_mem_av`, `csr_eaddr` = the logical
  address) if `a & ~1023 > limit`; otherwise physical = (`a` + base) & 0x0fff_ffff. Base and limit keep bits 27..10.

## CSRs

CSR addresses are 16 bits. In TASK mode an access to address `x` goes to `x | 0x8000` (`brew_model_read_csr`), so
TASK mode only reaches the 0x8000 page.

| Address | Name | Access | Reset | Ristretto |
|---|---|---|---|---|
| 0x0000 | `csr_ecause` | R, clears on read | 0 | yes |
| 0x0001 | `csr_eaddr` | R | undefined | yes |
| 0x0080 … 0x0083 | `csr_pmem_base`, `csr_pmem_limit`, `csr_dmem_base`, `csr_dmem_limit` | R/W, bits 27..10 | 0 | yes |
| 0x0200 | `bus_if_cfg_reg` | R/W | 0x80 | yes (external bus; not in the ISS) |
| 0x0300 … 0x0310 | DMA | | | yes (`docs/cpu_espresso/dma.md`, "DMA"; not in the ISS) |
| 0x0400 … 0x0402 | timer | | | yes (`docs/cpu_espresso/timer.md`, "Timer"; not in the ISS) |
| 0x0500 | `spltbus_cfg` | R/W | 0 | yes (`docs/cpu_espresso/dma.md`, "Split-bus support"; not in the ISS) |
| 0x8000 | `csr_mach_arch` | R | 0 | yes (0, as the ISS) |
| 0x8001 | `csr_capability` | R | | `MUL_SUPPORT` bit 1, `SHIFT_SUPPORT` bit 2 from the build options; `FP_SUPPORT` bit 0 clear |
| 0x8100 … 0x8110 | event counters | | | not implemented (reads 0) |

Reads of unimplemented CSRs return 0 and writes are ignored (the ISS aborts: follow-up).

## External interface

`BrewV1Top`'s ports: `clk`, `rst`, `dram` (`ExternalBusIf`), `drq[3:0]`, `n_int`; build parameters include
`nram_base`, `has_multiply`, `has_shift`. The bus protocol is the one in `docs/cpu_espresso/memory.md`: 8-bit data
on both halves of the core cycle, DRAM row/column multiplexing, two banks, refresh, non-DRAM cycles with internal
(address bits 31..28) and external (`n_wait`) wait states. DMA outputs (`n_dack`, `tc`) are driven inactive while
there is no DMA controller; `drq` is ignored.

## Extension points (for the timer, DMA and event counters later)

- A CSR port: address, read/write strobes, write data, read data with a "claimed" flag, for blocks outside the core.
- A bus-master request port into the bus interface's arbiter, for a DMA controller.
- An interrupt input next to `n_int`, for internal sources.
- Event strobes (instruction retired, fetch, branch taken, …) as named outputs of the core, unused for now.
