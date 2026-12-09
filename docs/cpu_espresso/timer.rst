Timer
=====

A 32-bit counter (a build option) counts up every core cycle from 0 to the limit and starts again at 0, so it reaches
the limit every limit + 1 cycles. Every write of :code:`timer_val_limit` sets the limit and restarts the count at 0, also a
write of an unchanged value; a read returns the current count. While :code:`timer_ctrl` bit 0 is set, reaching the limit
sets the interrupt pending bit (:code:`timer_int_status` bit 0, write 1 to clear), which is ORed into the CPU's interrupt
request; the counter runs whether or not the interrupt is enabled. With the reset limit of 0 the count stays 0 and an
enabled timer interrupts every cycle, so software sets the limit before enabling the interrupt. The registers are at
exactly 0x0400 - 0x0402 (SCHEDULER mode only); other 0x04xx addresses are unused.
