# Timing exceptions for Ristretto (OpenSTA, after create_clock).
# Clocks (rtl/cells.py, "Clocking"): the clock created on the clk pin is the pin clock, twice the core clock's
# frequency (62.5 ns for an 8 MHz core). The core's clocks are the pin clock gated by the clock gates gate_a and
# gate_b (cells.ClockGate), generated clocks at their AND gates: clk_a rises at E0 and falls at Q1 (edges 1 2 5 of
# the pin clock), clk_b rises at E1 and falls at Q3 (edges 3 4 7). Each gate drives the clock pins of its domain
# itself (clk_a ~1,300 of them; no clock tree synthesis in this flow), and its delay into that load (tens of ns)
# would stand for a clock tree that isn't there, so the gate's clock arc is assigned the delay and slew of a buffered
# tree (ristretto_clk_insertion / _slew, ns), after which the net delivers it as a port's net does (OpenSTA drives a
# port ideally).
# The pin clock's registers that clk_a's registers read (the read response, rtl/bus_if.py) change only at E1, so the
# same-edge hold checks from the pin clock to clk_a (a launch at E0, where they hold) are not real paths.
if {![info exists ristretto_clk_insertion]} { set ristretto_clk_insertion 2.5 }
if {![info exists ristretto_clk_slew]} { set ristretto_clk_slew 1.0 }
foreach {ristretto_g ristretto_c ristretto_e} {gate_a clk_a {1 2 5} gate_b clk_b {3 4 7}} {
  set ristretto_z [get_pins $ristretto_g.u_and/z]
  create_generated_clock -name $ristretto_c -source [get_ports clk] -edges $ristretto_e $ristretto_z
  set_assigned_delay -cell -from [get_pins $ristretto_g.u_and/a] -to $ristretto_z $ristretto_clk_insertion
  set_assigned_transition $ristretto_clk_slew $ristretto_z
}
# A clock gate's latch output is its enable, not a clock: without this, OpenSTA also propagates the clock through the
# latch (clock -> inverter -> latch -> the AND's enable input) and, for setup, takes that as the latest arrival of the
# gated clock at its registers, with the AND's real delay into its unbuffered load (gate_a: ~25 ns at the slow corner)
# instead of the assigned one: clk_a-launched paths (RAS for t_RAC, hold checks) then start that much late.
set_sense -type clock -stop_propagation [get_pins -hierarchical *u_latch/z]
# Generated after the caller's set_propagated_clock [all_clocks] (pdk_15/scripts/synth15.sh's hold run): propagate
# them too when the pin clock is.
if {[get_property [get_clocks clk] is_propagated]} { set_propagated_clock [get_clocks {clk_a clk_b}] }
set_false_path -hold -from [get_clocks clk] -to [get_clocks clk_a]
# Data latches (register file, fetch queue): a latch changes only while being written (from E1 to Q3 of its write
# cycle, while clk_b is high; in the register file the cycle after the write), and its new value is first used in the following cycle (a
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
# ... including into latch enables (the execute stage decodes them from the instruction at the head of the fetch queue):
# a data latch opens with clk_b at E1, inside the window of the enables it feeds (cells.LatchEnable: clk_b & en), but
# a word written in a window is used from the next cycle on, and a word in use is not written, so no enable changes
# in its window from a data latch's write.
set_false_path -hold -from $ristretto_data_latches -through [get_pins -hierarchical *u_cell/b]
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
  # ... including into latch enables (the fetch queue's AV flag from the protection registers): written in a window
  # (clk_b), read only from the next cycle on, as above
  set_false_path -hold -from $ristretto_cfg_2cycle -through [get_pins -hierarchical *u_cell/b]
}
