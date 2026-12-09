# Non-DRAM 16-bit stores (posted) and a load after a store
	$r4 <- 1
	$r10 <- 0x10000100
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	mem16[$r10] <- $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	mem8[$r10] <- $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem8[$r10]
	$r10 <- 0x30000100
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	mem16[$r10] <- $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	mem8[$r10] <- $r4
	$r9 <- $r4 * $r4
	$r9 <- $r9 * $r4
	$r9 <- $r9 * $r4
	$r5 <- mem8[$r10]
