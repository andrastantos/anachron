# Bus cycles for the timing diagrams (doc/timing/extract.sh): not a test. Runs on the test system built with
# RISTRETTO_DMA_TEST and RISTRETTO_PINLOG, whose pin log gen.py reads. Program in DRAM, so every load and store is
# surrounded by fetch bursts (the 8-byte burst read and the refresh cycles come from those).
	.section .reset,"ax"
	.global _start
_start:
	$pc <- main
	.text
main:
	$r2 <- 0x08010000
	$r3 <- 0x08010004
	$r1 <- 0x1234
	mem32[$r2] <- $r1          # DRAM, 4-byte burst write
	$r4 <- mem32[$r2]          # DRAM, 4-byte burst read
	$r4 <- mem16[$r2]          # DRAM, single-beat reads
	$r5 <- mem16[$r3]
	mem16[$r2] <- $r1          # DRAM, two back-to-back single-beat writes
	mem16[$r3] <- $r1
	$r1 <- 0x5aa5
	$r6 <- 0x10040000          # non-DRAM (no device there), no wait states
	$r4 <- mem16[$r6]          # 16-bit read: even, then odd byte
	mem16[$r6] <- $r1          # 16-bit write
	$r6 <- 0x30040000          # 2 internal wait states
	$r4 <- mem8[$r6]
	mem8[$r6] <- $r1
	$r6 <- 0x20080000          # 1 internal wait state; row 0x080: the pin log's device adds an external one
	$r4 <- mem8[$r6]
	mem8[$r6] <- $r1
	$r2 <- 0x20200             # exit code 0 through GPIO4
	$r3 <- 0
	mem8[$r2] <- $r3
1:	$pc <- 1b
	.section .note.GNU-stack,"",@progbits
