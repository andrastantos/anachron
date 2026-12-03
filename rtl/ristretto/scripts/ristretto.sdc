# Timing exceptions for Ristretto (OpenSTA, after create_clock).
# Data latches (register file, fetch queue): a latch changes only while being written (the low phase of its write
# cycle; in the register file the cycle after the write), and its new value is first used in the following cycle (a
# same-cycle register read takes the bypass, rtl/regfile.py; a queue word is counted at the next edge), so paths
# from them are two-cycle paths.
# Not the latches inside the clock gates (cells.ClockGate, instances `*u_latch`): the gate's latch output must settle
# before the clock rises, within the low phase it is open in, or the gated clock glitches.
# Nor the configuration-register latches (cells.CfgLatch, instances `*u_cfg`): readers outside the core (the DMA
# controller, the bus interface, the timer, TASK-mode translation) may use a configuration register in the cycle it
# is written (a CSR write's access cycle), so their paths are timed from the latch's opening, like any latch's.
set ristretto_data_latches {}
foreach ristretto_l [all_registers -level_sensitive] {
  set ristretto_n [get_full_name $ristretto_l]
  if {![string match *u_latch $ristretto_n] && ![string match *u_cfg $ristretto_n]} { lappend ristretto_data_latches $ristretto_l }
}
set_multicycle_path 2 -setup -from $ristretto_data_latches
set_multicycle_path 1 -hold -from $ristretto_data_latches
# Configuration latches whose readers can't use them in the cycle they are written: the protection registers
# (ex.csr.*: written in SCHEDULER mode only, read only by TASK-mode translation, which can't start before the next
# cycle) and the DMA controller's limit and config (dma.*: the controller presents nothing new to the bus in that
# cycle, dma.py). The bus interface's and the timer's configuration latches are timed from their opening.
set ristretto_cfg_2cycle {}
foreach ristretto_l [all_registers -level_sensitive] {
  set ristretto_n [get_full_name $ristretto_l]
  if {[string match *u_cfg $ristretto_n] && ([string match ex.csr.* $ristretto_n] || [string match dma.* $ristretto_n])} {
    lappend ristretto_cfg_2cycle $ristretto_l
  }
}
if {[llength $ristretto_cfg_2cycle]} {
  set_multicycle_path 2 -setup -from $ristretto_cfg_2cycle
  set_multicycle_path 1 -hold -from $ristretto_cfg_2cycle
}
