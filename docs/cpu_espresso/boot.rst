Reset and boot
==============

Ristretto boots on power-on or an external reset (:code:`n_rst`; the core's :code:`rst` port is active high). The reset input is
synchronized by two flip-flops, so it acts two core cycles after it is asserted and releases two cycles after it is
removed; every register resets synchronously.

Reset makes the processor start executing from address 0 in SCHEDULER mode. CSRs take their reset values; processor
registers are undefined.

When a SCHEDULER-mode exception occurs, Ristretto also starts executing from address 0. System software tells the two
apart by :code:`csr_ecause`: it reads 0 after a reset and the exception's cause after a SCHEDULER-mode exception.
