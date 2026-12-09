# Taken branches with fetch idle (multiplies let the queue fill) and to another 512-byte page
	$r4 <- 1
	$r9 <- $r4 * $r4
	$r9 <- $r4 * $r4
	$lr <- 4f
	$pc <- $lr
4:
	$r9 <- $r4 * $r4
	$r9 <- $r4 * $r4
	if $r4 != 0 $pc <- 1f
	$r5 <- $r4 + $r4
1:	$r5 <- $r4 + $r4
	$r9 <- $r4 * $r4
	$r9 <- $r4 * $r4
	$pc <- 2f
	.p2align 9
2:	$r5 <- $r4 + $r4
	$r5 <- $r4 + $r4
	if $r4 != 0 $pc <- 3f
	$r5 <- $r4 + $r4
	.p2align 9
3:	$r5 <- $r4 + $r4
