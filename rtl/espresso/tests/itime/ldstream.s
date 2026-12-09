# Loads and stores in straight-line code (fetch bursting)
	$r3 <- data
	$r4 <- 1
	$r5 <- mem32[$r3]
	$r6 <- $r4 + $r4
	$r5 <- mem32[$r3]
	$r6 <- $r5 + $r4
	$r5 <- mem16[$r3]
	$r6 <- $r5 + $r4
	$r5 <- mem8[$r3]
	$r6 <- $r5 + $r4
	$r5 <- mem32[$r3]
	$r6 <- mem32[$r3]
	$r7 <- mem32[$r3]
	$r6 <- $r5 + $r4
	mem32[$r3] <- $r4
	$r6 <- $r5 + $r4
	mem16[$r3] <- $r4
	$r6 <- $r5 + $r4
	mem8[$r3] <- $r4
	$r6 <- $r5 + $r4
	mem32[$r3] <- $r4
	mem32[$r3] <- $r4
	mem32[$r3] <- $r4
	mem16[$r3] <- $r4
	mem16[$r3] <- $r4
	$r5 <- mem32[$r3 + 4]
	$r6 <- $r5 + $r4
	$r5 <- mem32[$r3 + 400]
	$r6 <- $r5 + $r4
	$r6 <- $r5 + $r4
	$r6 <- $r5 + $r4
	$r6 <- $r5 + $r4
	$r6 <- $r5 + $r4
