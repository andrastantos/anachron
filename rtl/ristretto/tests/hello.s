# Prints a string through GPIO3 (0x20100) and exits with code 0 through GPIO4 / simctl (0x20200).
	.section .reset,"ax"
	.global _start
_start:
	$r1 <- msg
	$r2 <- 0x20100
1:
	$r3 <- mem8[$r1]
	if $r3 == 0 $pc <- 2f
	mem8[$r2] <- $r3
	$r1 <- tiny $r1 + 1
	$pc <- 1b
2:
	$r2 <- 0x20200
	$r3 <- 0
	mem8[$r2] <- $r3
3:	$pc <- 3b
msg:
	.asciz "hello\n"
	.section .note.GNU-stack,"",@progbits
