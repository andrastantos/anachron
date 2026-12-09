# Where the ISS should say more

Found while writing Ristretto's specification (`spec.md`) with the ISS (`brew-binutils-gdb`, `--model espresso
--environment operating`, its Anachron system model) as the primary source. Each item had to be decided from the
system documents (now the book `docs/cpu_espresso`) instead.

1. **Unimplemented instructions execute.** The ISS executes `popcnt`, `1 /`, `rsqrt` and the type instructions
   (`.07.`, `.08.`, `.09.`, `.0c.`–`.0e.`, `.a..`, `80ef`/`90ef`, bulk type load/store), even under
   the Anachron system model, while Ristretto raises `exc_unknown_inst` and `csr_capability` reports no FP
   support. The system model should reject them.
2. **`woi`** is a no-op in the ISS; Ristretto waits for an interrupt. The ISS has no interrupts (item 4), so it
   can't model it yet.
3. **Exceptions in SCHEDULER mode** stop the ISS (`brew_model_handle_exception`: SIGTRAP); the hardware restarts
   at address 0 (`docs/cpu_espresso/boot.md`, "Reset and boot"). (CLAUDE.md lists an optional
   `--scheduler-exceptions=reset`.)
4. **Interrupts** are not modelled (`*_handle_interrupt` are empty): `n_int`, `exc_hwi` in TASK mode, `csr_ecause`
   polling in SCHEDULER mode.
5. **CSR access from TASK mode.** `brew_model_read_csr` ORs 0x8000 into the address in TASK mode, but the system
   model's CSR handlers (`espresso_model_read_csr`/`write_csr`) check the protection registers (0x0080 … 0x0083)
   before that, and `write_csr` never ORs 0x8000: a TASK-mode program can read and rewrite its own base and limit
   registers in the ISS. The book (`csr_summary.md`) says addresses below 0x8000 are SCHEDULER-only.
6. **Unknown CSRs** abort the simulation (`sim_engine_abort`); the hardware's behaviour should be defined (Ristretto:
   reads return 0, writes are ignored).
7. **`bus_if_cfg_reg` (0x0200)** is not implemented (also noted in CLAUDE.md for `anachron/sw_new`).
8. **Clear-on-read**: the ISS clears `csr_ecause` on read and not `csr_eaddr`; the older system documents said the
   opposite or both. Ristretto follows the ISS (`docs/cpu_espresso/exceptions.md`, "Exceptions and interrupts").
9. **The ROM is writable** in the ISS (`access_read_write_exec`, with a comment questioning it).
10. **Reset state**: the ISS sets `$sp` to 0x01000000; the hardware leaves registers undefined. Harmless for
    lockstep tests that don't read uninitialized registers.

## Toolchain (found the same way)

11. **gas parses a CSR address as a signed 16-bit offset**: `$r1 <- csr[0x8001]` fails with "offset out of range";
    the 0x8000 page (`csr_mach_arch`, `csr_capability`, the event counters) must be written `csr[-32767]` etc. The
    encoding holds 16 unsigned bits.
