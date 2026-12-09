# Exceptions and interrupts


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

What each exception does to the registers and modes is in `rtl/ristretto/doc/spec.md`, "Exceptions, interrupts and modes".
