# Back-to-back loads, non-DRAM loads at 15 wait states, shifts, multiply, CSRs, memll/memsc, a memory-indirect jump
	$r3 <- data
	$r4 <- 1
	$r10 <- 0x100
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem32[$r3]
	$r6 <- mem32[$r3]
	$r7 <- mem32[$r3]
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem32[$r10]
	$r6 <- $r5 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem16[$r10]
	$r6 <- $r5 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem8[$r10]
	$r6 <- $r5 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r5 <- $r4 << $r4
	$r6 <- $r5 >>> $r4
	$r6 <- $r5 * $r4
	$r7 <- $r6 + $r4
	$r7 <- csr[0]
	$r7 <- $r7 + $r4
	csr[0x401] <- $r4
	$r7 <- $r7 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r7 <- memll[$r3]
	memsc[$r3] <- $r7
	$r7 <- $r7 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r11 <- jt
	$pc <- mem32[$r11]
	$r7 <- $r7 + $r4
1:	$r7 <- $r7 + $r4
	$r7 <- $r7 + $r4
	.data
jt:	.long 1b
	.text
