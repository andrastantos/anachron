# stm, an exception back to SCHEDULER mode (an interrupt or swi), woi
	$r4 <- 1
	$tpc <- 1f
	stm
	$r5 <- $r4 + $r4
	$r5 <- $r4 + $r4
	$r6 <- $tpc
	$r6 <- tiny $r6 + 2
	$tpc <- $r6
	stm
	$r5 <- $r4 + $r4
	$pc <- 3f
1:	$r5 <- $r4 + $r4
	swi 3
2:	$r5 <- $r4 + $r4
	woi
3:	$r5 <- $r4 + $r4
