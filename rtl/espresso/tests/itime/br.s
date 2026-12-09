# Branches, jumps, calls, returns, register jumps with a fetch burst running
	$r3 <- 0
	$r4 <- 1
	if $r3 == $r4 $pc <- 1f
	$r5 <- $r3 + $r4
1:	$r5 <- $r3 + $r4
	if $r3 != $r4 $pc <- 2f
	$r5 <- $r3 + $r4
2:	$r5 <- $r3 + $r4
	$pc <- 3f
	$r5 <- $r3 + $r4
3:	$r5 <- $r3 + $r4
	call 4f
	$r5 <- $r3 + $r4
	$r5 <- $r3 + $r4
	$r6 <- 5f
	$pc <- $r6
	$r5 <- $r3 + $r4
5:	$r5 <- $r3 + $r4
	$pc <- 6f
4:	$r5 <- $r3 + $r4
	$pc <- $lr
6:	$r5 <- $r3 + $r4
	$r5 <- $r3 + $r4
