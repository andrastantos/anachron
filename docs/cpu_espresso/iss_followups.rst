Where the ISS should say more
=============================

Found while writing Espresso's specification (:doc:`spec`) with the ISS (:code:`brew-binutils-gdb`, :code:`--model espresso --environment operating`, its Anachron system model) as the primary source. Each item had to be decided from the system documents (now this book) instead.

Since 2026-12-09 the ISS's :code:`--model espresso` follows this book (brew-binutils-gdb :code:`bcd83660181`): items 1 to 7 are done, as marked; 8 and 11 stand as described, 9 and 10 are open. Its cycle model (:code:`--timing=espresso`) is a port of Espresso's RTL (fetch unit, execute stage, bus interface, refresh) and gives every instruction's retirement cycle as the test bench's trace does (9 cycles earlier: it counts from reset).

1. **Unimplemented instructions execute.** The ISS executes :code:`popcnt`, :code:`1 /`, :code:`rsqrt` and the type instructions (:code:`.07.`, :code:`.08.`, :code:`.09.`, :code:`.0c.`–:code:`.0e.`, :code:`.a..`, :code:`80ef`/:code:`90ef`, bulk type load/store), even under the Anachron system model, while Espresso raises :code:`exc_unknown_inst` and :code:`csr_capability` reports no FP support. The system model should reject them. *Done: they raise* :code:`exc_unknown_inst`.
2. **woi** is a no-op in the ISS; Espresso waits for an interrupt. The ISS has no interrupts (item 4), so it can't model it yet. *Done: it waits for the timer's interrupt (the only source in the ISS); with the timer's interrupt disabled the simulation stops with a message.*
3. **Exceptions in SCHEDULER mode** stop the ISS (:code:`brew_model_handle_exception`: SIGTRAP); the hardware restarts at address 0 (:doc:`boot`). (CLAUDE.md lists an optional :code:`--scheduler-exceptions=reset`.) *Done: the ISS still stops by default (such an exception is usually a bug in the program); with* :code:`--scheduler-exceptions=reset` *it restarts at 0, keeping the CSRs, as the hardware does. The test bench's scripts pass that option.*
4. **Interrupts** are not modelled (:code:`*_handle_interrupt` are empty): :code:`n_int`, :code:`exc_hwi` in TASK mode, :code:`csr_ecause` polling in SCHEDULER mode. *Done for the timer (:doc:`timer`), cycle-exact with the cycle model; nothing drives* :code:`n_int` *and the DMA controller never transfers (no peripherals).*
5. **CSR access from TASK mode.** :code:`brew_model_read_csr` ORs 0x8000 into the address in TASK mode, but the system model's CSR handlers (:code:`espresso_model_read_csr`/:code:`write_csr`) check the protection registers (0x0080 … 0x0083) before that, and :code:`write_csr` never ORs 0x8000: a TASK-mode program can read and rewrite its own base and limit registers in the ISS. The book (:doc:`csr_summary`) says addresses below 0x8000 are SCHEDULER-only. *Done: in TASK mode every access goes to x | 0x8000.*
6. **Unknown CSRs** abort the simulation (:code:`sim_engine_abort`); the hardware's behaviour should be defined (Espresso: reads return 0, writes are ignored). *Done: as Espresso.*
7. **bus_if_cfg_reg (0x0200)** is not implemented (also noted in CLAUDE.md for :code:`anachron/sw_new`). *Done, with the DMA, timer and split-bus registers (:doc:`csr_summary`); the cycle model follows its refresh settings.*
8. **Clear-on-read**: the ISS clears :code:`csr_ecause` on read and not :code:`csr_eaddr`; the older system documents said the opposite or both. Espresso follows the ISS (:doc:`exceptions`).
9. **The ROM is writable** in the ISS (:code:`access_read_write_exec`, with a comment questioning it).
10. **Reset state**: the ISS sets :code:`$sp` to 0x01000000; the hardware leaves registers undefined. Harmless for lockstep tests that don't read uninitialized registers.

Toolchain (found the same way)
------------------------------

11. **gas parses a CSR address as a signed 16-bit offset**: :code:`$r1 <- csr[0x8001]` fails with "offset out of range"; the 0x8000 page (:code:`csr_mach_arch`, :code:`csr_capability`, the event counters) must be written :code:`csr[-32767]` etc. The encoding holds 16 unsigned bits.
