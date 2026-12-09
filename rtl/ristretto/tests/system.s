# TASK mode, exceptions and protection, compared with the ISS in lockstep (run.py --lockstep).
#
# The scheduler (DRAM 0x08000000) sets the protection registers: code base 0x08004000, data base 0x08006000, both
# limits 0x400 (logical pages 0 and 1: 2 KB). Each task snippet (section .task, linked at physical 0x08004000, i.e.
# logical 0) is entered with $tpc <- entry; stm and ends in an exception; the scheduler then reads ecause, eaddr and
# $tpc into registers (the lockstep comparison checks them). Not tested here because the ISS differs: exceptions in
# SCHEDULER mode, TASK-mode access to the protection CSRs, woi, interrupts.
	.section .reset,"ax"
	.global _start
_start:
	$pc <- main

	.text
main:
	$r1 <- 0x08004000
	csr[0x80] <- $r1          # pmem_base
	$r1 <- 0x400
	csr[0x81] <- $r1          # pmem_limit
	$r1 <- 0x08006000
	csr[0x82] <- $r1          # dmem_base
	$r1 <- 0x400
	csr[0x83] <- $r1          # dmem_limit
	$r10 <- csr[0]            # clear ecause (reset value)

	.macro run_task entry
	$r1 <- \entry
	$tpc <- $r1
	stm
	$r10 <- csr[0]            # ecause (clears it)
	$r11 <- csr[1]            # eaddr
	$r9 <- $tpc
	$r8 <- csr[0]             # ecause again: 0 after the read
	.endm

	run_task 0x000            # loads and stores through the data base, then syscall
	$r2 <- 0x08006000
	$r3 <- mem32[$r2 + 0x10]  # what the task stored at logical 0x10
	$r4 <- mem16[$r2 + 0x14]
	$r5 <- mem8[$r2 + 0x17]
	$r1 <- $tpc
	$r1 <- tiny $r1 + 2       # step over the syscall
	$tpc <- $r1
	stm                       # resume the task after its syscall: it ends with break
	$r10 <- csr[0]
	$r11 <- csr[1]
	$r9 <- $tpc
	run_task 0x080            # data access beyond the limit
	run_task 0x0c0            # unaligned 32-bit load
	run_task 0x100            # unaligned 16-bit store
	run_task 0x140            # unknown instruction
	run_task 0x180            # jump beyond the code limit
	run_task 0x1c0            # swi 5
	run_task 0x200            # memll, then syscall; the scheduler's memsc must fail (mode change)
	$r2 <- 0x08006020
	memsc32[$r2] <- $r3
	$r4 <- $r3
	$r2 <- 0x08006020
	$r6 <- memll32[$r2]       # a lock in SCHEDULER mode: memsc succeeds
	memsc32[$r2] <- $r6
	$r7 <- $r6
	run_task 0x240            # $tpc and $pc reads in TASK mode, call and return
	run_task 0x280            # fetch AV in the middle of a 48-bit instruction at the end of the code window

	$r0 <- 0x20200
	$r1 <- 0
	mem8[$r0] <- $r1
1:	$pc <- 1b

	.section .task,"ax"
	# 0x000: loads and stores (logical data addresses), syscall, then break
	.org 0x000
	$r1 <- 0x12345678
	$r2 <- 0x10
	mem32[$r2] <- $r1
	$r3 <- 0xabcd
	mem16[$r2 + 4] <- $r3
	$r4 <- 0x5a
	mem8[$r2 + 7] <- $r4
	$r5 <- smem8[$r2 + 3]
	$r6 <- mem32[$r2]
	syscall
	break
	.org 0x080
	$r2 <- 0x1000             # logical page 4 > limit 1
	$r1 <- mem32[$r2]
	.org 0x0c0
	$r2 <- 0x22
	$r1 <- mem32[$r2]
	.org 0x100
	$r2 <- 0x31
	mem16[$r2] <- $r1
	.org 0x140
	.hword 0xf061, 0x0000     # f06.: no such compare-with-zero, exc_unknown_inst (popcnt would do on Ristretto,
	                          # but the ISS executes it: docs/cpu_espresso/iss_followups.rst 1)
	.org 0x180
	$pc <- 0x1000
	.org 0x1c0
	swi 5
	.org 0x200
	$r2 <- 0x20
	$r3 <- memll32[$r2]
	syscall
	.org 0x240
	$r1 <- $tpc
	$r2 <- $pc
	call 0x260
	syscall
	.org 0x260
	$r3 <- $lr
	$pc <- $lr
	.org 0x280
	$pc <- 0x7fa              # the last 6 bytes of the 2 KB code window
	.org 0x7fa
	$r1 <- 0x11223344         # its last word is at 0x7fe: inside; the next instruction is outside
	$r2 <- 0x55667788         # 0x800: beyond the limit

	.section .note.GNU-stack,"",@progbits
