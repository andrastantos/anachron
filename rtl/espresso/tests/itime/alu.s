# Dependent ALU instructions: one per cycle (tb/itime.py; docs/cpu_espresso/instruction_timing.rst)
	$r3 <- 1
	$r4 <- 2
	$r5 <- $r3 + $r4
	$r6 <- $r5 + $r4
	$r7 <- $r6 ^ $r5
	$r8 <- $r7 - $r6
	$r5 <- $r3 + $r4
	$r6 <- $r5 + $r4
	$r7 <- $r6 ^ $r5
	$r8 <- $r7 - $r6
	$r5 <- $r3 + $r4
	$r6 <- $r5 + $r4
	$r7 <- $r6 ^ $r5
	$r8 <- $r7 - $r6
	$r5 <- $r3 + $r4
	$r6 <- $r5 + $r4
	$r7 <- $r6 ^ $r5
	$r8 <- $r7 - $r6
	$r5 <- $r3 + $r4
	$r6 <- $r5 + $r4
	$r7 <- $r6 ^ $r5
	$r8 <- $r7 - $r6
