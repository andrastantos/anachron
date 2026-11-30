# Timing exceptions for Ristretto (OpenSTA, after create_clock).
# Data latches (register file, fetch queue): a latch changes only while being written (the low phase of its write
# cycle; in the register file the cycle after the write), and its new value is first used in the following cycle (a
# same-cycle register read takes the bypass, rtl/regfile.py; a queue word is counted at the next edge), so paths
# from them are two-cycle paths.
# Not the latches inside the clock gates (cells.ClockGate, instances `*u_latch`): the gate's latch output must settle
# before the clock rises, within the low phase it is open in, or the gated clock glitches.
set ristretto_data_latches {}
foreach ristretto_l [all_registers -level_sensitive] {
  if {![string match *u_latch [get_full_name $ristretto_l]]} { lappend ristretto_data_latches $ristretto_l }
}
set_multicycle_path 2 -setup -from $ristretto_data_latches
set_multicycle_path 1 -hold -from $ristretto_data_latches
