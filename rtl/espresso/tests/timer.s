# Timer test (tb/selftest.py: self-checking, not compared with the ISS, which doesn't know the timer's CSRs).
# Exits with 0 if every check passes, else with the number of the failed check.
#
# CSRs: 0x400 timer_val_limit (write: limit, restarts the count at 0, also with an unchanged value; read: count),
# 0x401 timer_int_status (bit 0, W1C), 0x402 timer_ctrl (bit 0: interrupt enabled). The counter counts 0 ... limit, always; reaching the limit while
# enabled sets the pending bit, which is an interrupt request.
	.section .reset,"ax"
	.global _start
_start:
	$pc <- main

	.text
main:
	# ---- 1: reset values: limit 0 (the count stays 0), nothing pending, disabled
	$r14 <- 1
	$r2 <- csr[0x400]
	if $r2 != 0 $pc <- fail
	$r2 <- csr[0x401]
	if $r2 != 0 $pc <- fail
	$r2 <- csr[0x402]
	if $r2 != 0 $pc <- fail

	# ---- 2: a limit write restarts the count, which then runs up below the limit
	$r14 <- 2
	$r1 <- 100000
	csr[0x400] <- $r1
	$r2 <- csr[0x400]             # a few cycles after the write
	$r3 <- 50
	if $r3 < $r2 $pc <- fail      # unsigned: count > 50
	$r6 <- 20
1:	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$r4 <- csr[0x400]
	if $r2 >= $r4 $pc <- fail     # unsigned: it counted on
	if $r1 < $r4 $pc <- fail      # and stays at or below the limit

	# ---- 11: rewriting the limit restarts the count at 0 even with the same value: let the count run past 200, then
	# write the limit again and read a small count
	$r14 <- 11
	$r6 <- 200
1:	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$r2 <- csr[0x400]
	$r3 <- 200
	if $r2 < $r3 $pc <- fail      # unsigned: the count ran past 200
	csr[0x400] <- $r1             # the same limit again
	$r2 <- csr[0x400]
	$r3 <- 50
	if $r3 < $r2 $pc <- fail      # unsigned: restarted, count <= 50

	# ---- 3: with a small limit the count wraps: it never reads above the limit
	$r14 <- 3
	$r1 <- 37
	csr[0x400] <- $r1
	$r6 <- 200
1:	$r2 <- csr[0x400]
	if $r1 < $r2 $pc <- fail
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b

	# ---- 4: disabled: no interrupt pending though the count passes the limit many times
	$r14 <- 4
	$r2 <- csr[0x401]
	if $r2 != 0 $pc <- fail

	# ---- 5: enabled: woi wakes on the interrupt; the pending bit clears by writing 1
	$r14 <- 5
	$r1 <- 2000
	csr[0x400] <- $r1
	$r1 <- 1
	csr[0x402] <- $r1
	$r2 <- csr[0x402]
	if $r2 != $r1 $pc <- fail
	woi
	$r2 <- csr[0x401]
	if $r2 != $r1 $pc <- fail
	$r2 <- csr[0x400]             # just after the wrap: a small count
	$r3 <- 100
	if $r3 < $r2 $pc <- fail
	$r14 <- 6
	$r1 <- 0
	csr[0x402] <- $r1             # disable, then clear
	$r1 <- 1
	csr[0x401] <- $r1
	$r2 <- csr[0x401]
	if $r2 != 0 $pc <- fail

	# ---- 7: an interrupt in TASK mode: the task (an endless loop) ends with exc_hwi (ecause 0x10)
	$r14 <- 7
	$r1 <- 0x08004000
	csr[0x80] <- $r1              # pmem_base
	$r1 <- 0x400
	csr[0x81] <- $r1              # pmem_limit
	$r1 <- 0x08006000
	csr[0x82] <- $r1              # dmem_base
	$r1 <- 0x400
	csr[0x83] <- $r1              # dmem_limit
	$r10 <- csr[0]                # clear ecause
	$r1 <- 3000
	csr[0x400] <- $r1
	$r1 <- 1
	csr[0x402] <- $r1
	$r1 <- 0
	$tpc <- $r1
	stm                           # the task runs until the timer interrupts it
	$r10 <- csr[0]                # ecause
	$r1 <- 0
	csr[0x402] <- $r1
	$r1 <- 1
	csr[0x401] <- $r1
	$r3 <- 0x10
	if $r10 != $r3 $pc <- fail
	$r14 <- 8
	$r2 <- csr[0x401]
	if $r2 != 0 $pc <- fail

	$r14 <- 0
fail:
	$r0 <- 0x20200
	mem8[$r0] <- $r14
1:	$pc <- 1b

	.section .task,"ax"
	# (a pc-relative branch: `$pc <- 1b` would jump to the absolute link address, outside the task's code window)
1:	if $r0 == $r0 $pc <- 1b
	.section .note.GNU-stack,"",@progbits
