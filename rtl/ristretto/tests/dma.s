# DMA controller test (tb/dma_test.py; the bench built with -DRISTRETTO_DMA_TEST, whose devices are described in
# tb/gen_system.py). SCHEDULER mode throughout; exits with 0 if every check here passes, else with the number of the
# failed check. dma_test.py checks the device log as well (data received, tc, arbitration order, bus-master grants).
#
# CSRs: channel i at 0x300 + 4i: +0 addr, +1 limit, +2 config, +3 status; 0x310 interrupt status (W1C).
# Config bits: 0 single, 1 read_not_write (from memory), 2 int_enable, 3 is_master, 4 high_priority,
# 5 req_polarity (1: active high), 6 req_no_cdc. DMA addresses carry wait states in bits 31..28 (minus one): 0x1...
# none, 0x3... two. The CPU sees the same DRAM at 0x08......
	.section .reset,"ax"
	.global _start
_start:
	$pc <- main

	.text
main:
	$r14 <- 0                     # check number

	# ---- 1: channel 0, single mode, I/O to memory, 16 bytes, interrupt: woi wakes on it
	$r1 <- 0x25                   # single, int_enable, active high
	csr[0x302] <- $r1
	$r14 <- 1
	$r2 <- csr[0x302]             # config reads back as written
	if $r2 != $r1 $pc <- fail
	$r1 <- 0x1801000f
	csr[0x301] <- $r1
	$r1 <- 0x18010000
	csr[0x300] <- $r1             # activates the channel
	$r14 <- 2
	$r2 <- csr[0x303]
	$r3 <- 1 & $r2                # active
	if $r3 == 0 $pc <- fail
	woi                           # the channel's interrupt at its last transfer
	$r14 <- 3
	$r2 <- csr[0x310]
	$r3 <- 1
	if $r2 != $r3 $pc <- fail
	$r2 <- csr[0x303]
	$r3 <- 4
	if $r2 != $r3 $pc <- fail     # inactive, no request, interrupt pending
	$r2 <- csr[0x300]
	$r1 <- 0x18010010             # one past the limit
	if $r2 != $r1 $pc <- fail
	$r1 <- 1
	csr[0x310] <- $r1             # clear the interrupt
	$r14 <- 4
	$r2 <- csr[0x310]
	if $r2 != 0 $pc <- fail
	# the device supplied 0x40, 0x41, ...
	$r14 <- 5
	$r4 <- 0x08010000
	$r5 <- 0x40
	$r6 <- 16
1:	$r2 <- mem8[$r4]
	if $r2 != $r5 $pc <- fail
	$r4 <- tiny $r4 + 1
	$r5 <- tiny $r5 + 1
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b

	# ---- 2: channel 1, burst, memory to I/O, active low, no CDC, two wait states, 16 bytes (no interrupt: poll)
	$r4 <- 0x08010100             # pattern: 7i + 3
	$r5 <- 3
	$r6 <- 16
1:	mem8[$r4] <- $r5
	$r4 <- tiny $r4 + 1
	$r5 <- tiny $r5 + 7
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$r1 <- 0x42                   # read_not_write, no CDC; burst, active low
	csr[0x306] <- $r1
	$r1 <- 0x3801010f
	csr[0x305] <- $r1
	$r1 <- 0x38010100
	csr[0x304] <- $r1
	$r14 <- 6
	$r6 <- 100000
1:	$r2 <- csr[0x307]
	$r3 <- 1 & $r2
	if $r3 == 0 $pc <- 2f
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$pc <- fail
2:	if $r2 != 0 $pc <- fail       # no interrupt pending (not enabled)
	$r2 <- csr[0x310]
	if $r2 != 0 $pc <- fail

	# ---- 3: channels 1 and 2 at once, both low priority: round robin (dma_test.py checks the order)
	$r1 <- 0x20                   # channel 2: burst, I/O to memory, active high
	csr[0x30a] <- $r1
	$r1 <- 0x1801020f
	csr[0x309] <- $r1
	$r1 <- 0x42
	csr[0x306] <- $r1
	$r1 <- 0x1801010f
	csr[0x305] <- $r1
	$r1 <- 0x18010100
	$r7 <- 0x18010200
	csr[0x304] <- $r1
	csr[0x308] <- $r7
	$r14 <- 7
	$pc <- wait12
3:
	# ---- 4: the same with channel 2 high priority, started after channel 1: channel 2 goes first once started
	$r1 <- 0x30                   # channel 2: high priority
	csr[0x30a] <- $r1
	$r1 <- 0x1801021f
	csr[0x309] <- $r1
	$r1 <- 0x42
	csr[0x306] <- $r1
	$r1 <- 0x1801010f
	csr[0x305] <- $r1
	$r1 <- 0x18010100
	$r7 <- 0x18010210
	csr[0x304] <- $r1
	csr[0x308] <- $r7
	$r14 <- 8
	$pc <- wait12
4:
	# channel 2 wrote 0xa0 ... 0xbf into 0x08010200 ... 0x0801021f over checks 3 and 4
	$r14 <- 9
	$r4 <- 0x08010200
	$r5 <- 0xa0
	$r6 <- 32
1:	$r2 <- mem8[$r4]
	if $r2 != $r5 $pc <- fail
	$r4 <- tiny $r4 + 1
	$r5 <- tiny $r5 + 1
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b

	# ---- 5: channel 3 as bus master: activate, run ~20000 cycles (the device takes the bus every ~3000), stop
	$r1 <- 0x28                   # is_master, active high
	csr[0x30e] <- $r1
	$r1 <- 0
	csr[0x30c] <- $r1             # activates
	$r6 <- 5000
1:	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$r1 <- 0x28
	csr[0x30e] <- $r1             # writing the config deactivates the channel
	$r14 <- 10
	$r2 <- csr[0x30f]
	$r3 <- 1 & $r2
	if $r3 != 0 $pc <- fail

	# ---- 6: a status register is read-only: writing it changes nothing (channel 0 is idle: status 0)
	$r14 <- 11
	$r1 <- 7
	csr[0x303] <- $r1
	$r2 <- csr[0x303]
	if $r2 != 0 $pc <- fail

	# ---- 7: split-bus operation of channel 0's pins (spltbus_cfg, CSR 0x500): the register reads back as written;
	# while it is enabled, channel 0 sees no requests (its device keeps pulsing drq_0), and once it is disabled the
	# channel completes its block (dma_test.py expects a second block of 16 on channel 0)
	$r14 <- 12
	$r1 <- 0xa5a55a5b
	csr[0x500] <- $r1
	$r2 <- csr[0x500]
	if $r2 != $r1 $pc <- fail
	$r1 <- 3                      # enabled, request active high
	csr[0x500] <- $r1
	$r1 <- 0x25                   # channel 0: single, int_enable, active high (as in check 1)
	csr[0x302] <- $r1
	$r1 <- 0x1801001f
	csr[0x301] <- $r1
	$r1 <- 0x18010010
	csr[0x300] <- $r1             # activates the channel
	$r6 <- 1000                   # ~3000 cycles: the device requests every 40
1:	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$r14 <- 13
	$r2 <- csr[0x300]
	$r1 <- 0x18010010
	if $r2 != $r1 $pc <- fail     # no transfer
	$r2 <- csr[0x303]
	$r3 <- 1 & $r2
	if $r3 == 0 $pc <- fail       # still active
	$r1 <- 0
	csr[0x500] <- $r1             # disabled: channel 0 gets its requests again
	$r14 <- 14
	$r6 <- 100000
1:	$r2 <- csr[0x303]
	$r3 <- 1 & $r2
	if $r3 == 0 $pc <- 2f
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$pc <- fail
2:	$r1 <- 1
	csr[0x310] <- $r1             # clear the channel's interrupt

	$r14 <- 0
fail:
	$r0 <- 0x20200
	mem8[$r0] <- $r14
1:	$pc <- 1b

	# wait for channels 1 and 2 to go inactive, then return to 3f (after check 7) or 4f (after check 8)
wait12:
	$r6 <- 100000
1:	$r2 <- csr[0x307]
	$r3 <- csr[0x30b]
	$r2 <- $r2 | $r3
	$r3 <- 1 & $r2
	if $r3 == 0 $pc <- 2f
	$r6 <- tiny $r6 - 1
	if $r6 != 0 $pc <- 1b
	$pc <- fail
2:	$r3 <- 8
	if $r14 == $r3 $pc <- 4b
	$pc <- 3b
	.section .note.GNU-stack,"",@progbits
