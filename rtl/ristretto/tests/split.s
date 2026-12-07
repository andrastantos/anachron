# Split-bus test (tb/split_test.py; the bench built with -DRISTRETTO_SPLIT_TEST, see tb/gen_system.py). The program
# runs from bank B (linked at 0x08020000); bank A is the VRAM, shared with the bench's external master ("Disco") on
# channel 0's pins, which also has 16 register bytes at 0x40000 (non-DRAM). SCHEDULER mode throughout; exits with 0
# if every check passes, else with the number of the failed check. split_test.py checks the bench's log as well
# (no contention, no CPU cycle on bank A or in Disco's register window during a grant, precharge, Disco's data).
#
# spltbus_cfg (CSR 0x500): bit 0 enable, 1 request polarity (1: active high), 2 no-CDC, 3 bank (1: n_ras_a),
# 4..17 I/O window mask for address bits 9..22, 18..31 the values: here A22..A12 compared (mask 0x3ff8) against
# 0x40000 (A18: test 0x200), i.e. 0x40000-0x40fff.
	.section .reset,"ax"
	.global _start
_start:
	$pc <- main

	.text
main:
	# ---- 1: the configuration register reads back
	$r14 <- 1
	$r1 <- 0x0803ff8f
	csr[0x500] <- $r1
	$r2 <- csr[0x500]
	if $r2 != $r1 $pc <- fail

	# DMA channel 0 active (single, I/O to memory, request active high): it must see no requests while channel 0's
	# pins belong to split-bus operation (Disco's drq_0 below); checked at the end
	$r1 <- 0x21
	csr[0x302] <- $r1
	$r1 <- 0x1801001f
	csr[0x301] <- $r1
	$r1 <- 0x18010010
	csr[0x300] <- $r1

	# ---- 2: enable Disco (its register 0; address bits 31..28 = 1: no internal wait states) and read it back
	$r14 <- 2
	$r10 <- 0x10040000
	$r1 <- 1
	mem8[$r10] <- $r1
	$r2 <- mem8[$r10]
	if $r2 != $r1 $pc <- fail

	# ---- 3/4: 200 rounds, each writing 32 words of a pattern into the VRAM (bank A, 0x08000000) and reading them
	# back (3), then a byte into each of Disco's scratch registers 2..15 and reading them back (4), while Disco
	# takes bank A at random
	$r9 <- 200
round:
	$r11 <- 0x08000000
	$r8 <- 32
	$r5 <- $r9                    # the pattern: round number, then plus 0x01030507 per word
1:	mem32[$r11] <- $r5
	$r11 <- tiny $r11 + 4
	$r5 <- $r5 + 0x01030507
	$r8 <- tiny $r8 - 1
	if $r8 != 0 $pc <- 1b
	$r14 <- 3
	$r11 <- 0x08000000
	$r8 <- 32
	$r5 <- $r9
1:	$r2 <- mem32[$r11]
	if $r2 != $r5 $pc <- fail
	$r11 <- tiny $r11 + 4
	$r5 <- $r5 + 0x01030507
	$r8 <- tiny $r8 - 1
	if $r8 != 0 $pc <- 1b
	$r14 <- 4
	$r11 <- 0x10040002
	$r8 <- 14
	$r5 <- $r9 + 0x37
1:	mem8[$r11] <- $r5
	$r11 <- tiny $r11 + 1
	$r5 <- tiny $r5 + 3
	$r8 <- tiny $r8 - 1
	if $r8 != 0 $pc <- 1b
	$r11 <- 0x10040002
	$r8 <- 14
	$r5 <- $r9 + 0x37
1:	$r2 <- mem8[$r11]
	$r6 <- 0xff & $r5
	if $r2 != $r6 $pc <- fail
	$r11 <- tiny $r11 + 1
	$r5 <- tiny $r5 + 3
	$r8 <- tiny $r8 - 1
	if $r8 != 0 $pc <- 1b
	$r9 <- tiny $r9 - 1
	if $r9 != 0 $pc <- round

	# ---- 5: stop Disco (register 0) and wait until it neither requests nor owns the bank (register 1)
	$r14 <- 5
	$r1 <- 0
	mem8[$r10] <- $r1
	$r6 <- 10000
1:	$r2 <- mem8[$r10 + 1]
	if $r2 == 0 $pc <- 2f
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$pc <- fail
2:
	# ---- 6: DMA channel 0 made no transfer while its pins belonged to split-bus operation
	$r14 <- 6
	$r2 <- csr[0x300]
	$r1 <- 0x18010010
	if $r2 != $r1 $pc <- fail
	$r1 <- 0
	csr[0x500] <- $r1             # split-bus operation off
	csr[0x302] <- $r1             # channel 0 off

	$r14 <- 0
fail:
	$r0 <- 0x20200
	mem8[$r0] <- $r14
1:	$pc <- 1b
