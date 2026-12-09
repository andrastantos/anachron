# A load loop and a count-down loop: cycles per iteration
	$r3 <- data
	$r4 <- 100
	$r6 <- 0
1:	$r5 <- mem32[$r3]
	$r6 <- $r6 + $r5
	$r4 <- tiny $r4 + -1
	if $r4 != 0 $pc <- 1b
	$r4 <- 100
2:	$r4 <- tiny $r4 + -1
	if $r4 != 0 $pc <- 2b
