# Timing exceptions for Ristretto (OpenSTA, after create_clock):
# the register file's latches change only while being written (the low phase after the write cycle), and a read
# of that register in the same cycle takes the bypass (rtl/regfile.py), so a latch's new value is first used one
# cycle later: paths from the latches are two-cycle paths.
set_multicycle_path 2 -setup -from [all_registers -level_sensitive]
set_multicycle_path 1 -hold -from [all_registers -level_sensitive]
