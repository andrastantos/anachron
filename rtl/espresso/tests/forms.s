# The instruction forms the random programs (gen_random.py) don't generate, in SCHEDULER mode, compared with the ISS in
# lockstep (run.py --lockstep): memory-indirect jumps ($pc, $tpc, call through mem32 with a register, register plus
# offset and absolute address), $tpc <- N / short N, $pc <- short N and call short N (targets in ROM), $r <- $pc + N,
# shifts of an immediate by a register, loads without an offset, absolute loads and stores of every size, memll/memsc
# with an offset and absolute, the tiny $sp/$fp forms, nop, fences, pflush and inv32. Everything that writes no
# register is followed by a read of what it should have changed. tests/allinsn.py runs every encoding in TASK mode.
	.set DATA, 0x08010000

	.section .reset,"ax"
	.global _start
_start:
	$pc <- main
	.org 0x40
rom_jump:                         # $pc <- short rom_jump
	$r5 <- 0x5151
	$pc <- back_short
	.org 0x60
rom_call:                         # call short rom_call
	$r6 <- $lr
	$pc <- $lr

	.text
main:
	$r12 <- DATA + 0x800          # $fp
	$sp <- DATA + 0xc00
	# a jump table and some data
	$r1 <- DATA
	$r2 <- t_pc_r
	mem32[$r1] <- $r2
	$r2 <- t_pc_ro
	mem32[$r1 + 4] <- $r2
	$r2 <- t_pc_abs
	mem32[$r1 + 8] <- $r2
	$r2 <- f_call_r
	mem32[$r1 + 12] <- $r2
	$r2 <- f_call_ro
	mem32[$r1 + 16] <- $r2
	$r2 <- f_call_abs
	mem32[$r1 + 20] <- $r2
	$r2 <- 0x13572468             # $tpc <- mem32 targets (SCHEDULER mode: only $tpc changes)
	mem32[$r1 + 24] <- $r2
	$r2 <- 0x2468ace0
	mem32[$r1 + 28] <- $r2
	$r2 <- 0x0badf00c
	mem32[$r1 + 32] <- $r2
	$r2 <- 0x8091a2b3
	mem32[$r1 + 36] <- $r2
	$r2 <- 0xc4d5e6f7
	mem32[$r1 + 40] <- $r2

	# memory-indirect jumps
	$pc <- mem32[$r1]
	$r0 <- 0xdead                 # never runs
t_pc_r:
	$r3 <- $pc
	$pc <- mem32[$r1 + 4]
	$r0 <- 0xdead
t_pc_ro:
	$r3 <- $pc
	$pc <- mem32[DATA + 8]
	$r0 <- 0xdead
t_pc_abs:
	$r3 <- $pc
	call mem32[$r1 + 12]
	$r4 <- $lr
	call mem32[$r1 + 16]
	$r4 <- $lr
	call mem32[DATA + 20]
	$r4 <- $lr
	$pc <- cont1
f_call_r:
f_call_ro:
f_call_abs:
	$r7 <- $lr
	$pc <- $lr
cont1:
	$r2 <- $r1 + 24
	$tpc <- mem32[$r2]
	$r3 <- $tpc
	$tpc <- mem32[$r1 + 28]
	$r3 <- $tpc
	$tpc <- mem32[DATA + 32]
	$r3 <- $tpc
	$tpc <- mem32[$r1 + 24]       # back to back
	$tpc <- mem32[$r1 + 28]
	$r3 <- $tpc
	$tpc <- 0x12345678
	$r3 <- $tpc
	$tpc <- short 0x1234
	$r3 <- $tpc
	$tpc <- short -2
	$r3 <- $tpc

	# short jumps and calls into ROM
	$pc <- short rom_jump
back_short:
	call short rom_call
	$r7 <- $lr

	# $r <- $pc + N, shifts of an immediate
	$r3 <- $pc + 2
	$r4 <- $pc + 28
	$r5 <- 5
	$r6 <- 0x81234567 << $r5
	$r7 <- 0x81234567 >> $r5
	$r8 <- 0x81234567 >>> $r5
	$r5 <- 31
	$r6 <- 3 << $r5
	$r7 <- -3 >> $r5
	$r8 <- -3 >>> $r5

	# loads without an offset, absolute loads and stores
	$r2 <- $r1 + 36
	$r3 <- mem16[$r2]
	$r4 <- smem8[$r2]
	$r5 <- smem16[$r2]
	$r2 <- tiny $r2 + 2
	$r3 <- mem16[$r2]
	$r4 <- smem8[$r2]
	$r5 <- smem16[$r2]
	$r3 <- mem8[DATA + 39]
	$r4 <- smem8[DATA + 39]
	$r5 <- mem16[DATA + 42]
	$r6 <- smem16[DATA + 42]
	$r7 <- mem32[DATA + 36]
	mem8[DATA + 49] <- $r7
	mem16[DATA + 50] <- $r7
	mem32[DATA + 52] <- $r6
	$r8 <- mem32[DATA + 48]
	$r9 <- mem32[DATA + 52]

	# memll/memsc with an offset and absolute
	$r3 <- memll32[$r1 + 48]
	$r4 <- tiny $r3 + 1
	memsc32[$r1 + 48] <- $r4
	$r5 <- $r4                    # memsc's result
	$r6 <- memll32[DATA + 52]
	memsc32[DATA + 52] <- $r3
	$r7 <- $r3
	memsc32[DATA + 52] <- $r6     # no lock: fails
	$r8 <- $r6
	$r9 <- mem32[DATA + 48]
	$r10 <- mem32[DATA + 52]

	# tiny $sp/$fp forms
	$r2 <- 0x11112222
	mem32[$sp + tiny 8] <- $r2
	mem32[$sp - tiny 8] <- $r2
	mem32[$fp + tiny 60] <- $r2
	mem32[$fp - tiny 4] <- $r2
	$r3 <- mem32[$sp + tiny 8]
	$r4 <- mem32[$sp - tiny 8]
	$r5 <- mem32[$fp + tiny 60]
	$r6 <- mem32[$fp - tiny 4]
	$r7 <- mem32[$fp + tiny 0]

	# no-ops: nop, fences, pflush, inv32
	nop
	fence_rw_rw
	fence_w_rw
	fence_r_rw
	fence__rw
	fence_rw_w
	fence_w_w
	fence_r_w
	fence__w
	fence_rw_r
	fence_w_r
	fence_r_r
	fence__r
	fence_rw_
	fence_w_
	fence_r_
	pflush
	inv[$r1]
	inv[$r1 + 4]
	inv[DATA]
	$r3 <- $pc

	$r0 <- 0x20200
	$r1 <- 0
	mem8[$r0] <- $r1
1:	$pc <- 1b

	.section .note.GNU-stack,"",@progbits
