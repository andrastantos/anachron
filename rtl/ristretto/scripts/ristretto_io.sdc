# DRAM pin timing for Ristretto (rtl/bus_if.py, "Pin timing"). OpenSTA, after create_clock on the clk pin (the pin
# clock, twice the core clock's frequency) and scripts/ristretto.sdc (which derives the core's clk_a and clk_b), with
# propagated clocks. Used by scripts/io_timing.sh, which reports the largest DRAM parameters each check allows.
#
# Each CAS pin is a clk16 flip-flop (the DRAM window) ANDed with the non-DRAM strobe (a core-clock flip-flop) in an
# explicit gate (cells.CasGate), so each is a generated clock of the pin clock's rising edges: cas0 high from E0, low
# from E1 (edges 1 3 5 of clk), cas1 low from E0, high from E1 (edges 3 5 7). The non-DRAM strobe's input of the gate
# is not part of the DRAM CAS clock (disabled below). The column address and the write data change at the pin
# clock's falling edges, a quarter cycle from each CAS edge; read data is sampled on the pin clock where its CAS rises.
# All delays are at the core's pins; the pad and board parameters move them to the DRAM's pins (0: the core alone).
#
# Parameters (set before sourcing to override; ns):
#   ristretto_t_cac    access time from CAS (data valid after CAS falls)
#   ristretto_t_aa     access time from column address
#   ristretto_t_rac    access time from RAS
#   ristretto_t_asc    column address setup to CAS falling
#   ristretto_t_cah    column address hold after CAS falling
#   ristretto_t_ds     write data setup to CAS falling
#   ristretto_t_dh     write data hold after CAS falling
#   ristretto_t_off    DRAM output hold after CAS rises (min of t_OFF / t_OH)
#   ristretto_t_asr    row address setup to RAS (and the board's row latch: n_nren) falling
#   ristretto_t_rah    row address hold after RAS (n_nren) falling
#   ristretto_din_setup  core delay from the data pins into the sampling flip-flops plus their setup (used only by the
#                      t_AA and t_RAC checks, which go through the DRAM from an output to an input)
# Pad and board delays, from the core's pin to the DRAM's pin (output pad, package, board, the DRAM inputs' load) or
# back (input pad), each as the earliest (_min) and latest (_max) time the DRAM can see the edge: for TTL-level DRAM
# inputs, a rising edge is seen from V_IL (0.8 V, earliest) to V_IH (2.4 V, latest), a falling one from V_IH to V_IL.
#   ristretto_cas_fall_min / _max   CAS falling
#   ristretto_cas_rise_min          CAS rising (the read data's hold, t_OFF, starts there)
#   ristretto_ras_fall_min / _max   RAS falling
#   ristretto_nren_fall_min / _max  n_nren falling (the board's row latch)
#   ristretto_addr_min / _max       address, either edge
#   ristretto_dout_min / _max       write data, either edge
#   ristretto_pad_in                DRAM data pin -> core input pin
# Shorthand (the defaults of the above): ristretto_pad_out for every strobe delay, ristretto_addr_skew for the address
# and write data's extra delay over it (heavier load; may be negative).
foreach {v d} {ristretto_t_cac 50 ristretto_t_aa 100 ristretto_t_rac 100 ristretto_t_asc 0 ristretto_t_cah 15
               ristretto_t_ds 0 ristretto_t_dh 15 ristretto_t_off 0 ristretto_pad_out 0 ristretto_addr_skew 0
               ristretto_pad_in 0 ristretto_din_setup 3.7 ristretto_t_asr 0 ristretto_t_rah 15} {
  if {![info exists $v]} { set $v $d }
}
foreach v {cas_fall_min cas_fall_max cas_rise_min ras_fall_min ras_fall_max nren_fall_min nren_fall_max} {
  if {![info exists ristretto_$v]} { set ristretto_$v $ristretto_pad_out }
}
foreach v {addr_min addr_max dout_min dout_max} {
  if {![info exists ristretto_$v]} { set ristretto_$v [expr {$ristretto_pad_out + $ristretto_addr_skew}] }
}

# ---- row address (a separate analysis, io_timing.sh's second pass, ristretto_row_pass set): RAS and n_nren as clocks
# falling at E0, where a row-phase cycle starts (the row comes at Q3 before, a quarter cycle of setup, and stays until
# Q1, a quarter of hold: rtl/bus_if.py, the address). Their other edges never fall inside a cycle, so a clock that
# falls at every E0 is a safe model. In the other analysis RAS is a data output (t_RAC), which it can't be here.
if {[info exists ristretto_row_pass]} {
  set ristretto_addr [get_ports dram_addr*]
  foreach {c p fmin fmax} [list rasa dram_n_ras_a $ristretto_ras_fall_min $ristretto_ras_fall_max \
                                rasb dram_n_ras_b $ristretto_ras_fall_min $ristretto_ras_fall_max \
                                nren dram_n_nren $ristretto_nren_fall_min $ristretto_nren_fall_max] {
    create_generated_clock -name $c -source [get_ports clk] -edges {3 5 7} [get_ports $p]
    set_output_delay -clock $c -clock_fall -max [expr {$ristretto_t_asr + $ristretto_addr_max - $fmin}] -add_delay $ristretto_addr
    set_output_delay -clock $c -clock_fall -min [expr {-$ristretto_t_rah + $ristretto_addr_min - $fmax}] -add_delay $ristretto_addr
  }
  set_propagated_clock [all_clocks]
  return
}

foreach c {u_cas0 u_cas1} {
  set x [get_cells -quiet -hierarchical *cas.$c]
  if {[llength $x]} { set_disable_timing -from b -to z $x }
}
create_generated_clock -name cas0 -source [get_ports clk] -edges {1 3 5} [get_ports dram_n_cas_0]
create_generated_clock -name cas1 -source [get_ports clk] -edges {3 5 7} [get_ports dram_n_cas_1]
set_propagated_clock [all_clocks]

# ---- read data: valid t_CAC after its CAS falls, sampled where that CAS rises (low byte at E0, high byte at E1; the
# next rising edge of clk after each fall); held t_OFF after the CAS rises, which is the sampling edge.
set ristretto_din [get_ports dram_data_in*]
set ristretto_in_max [expr {$ristretto_cas_fall_max + $ristretto_t_cac + $ristretto_pad_in}]
set ristretto_in_min [expr {$ristretto_cas_rise_min + $ristretto_t_off + $ristretto_pad_in}]
set_input_delay -clock cas0 -clock_fall -max $ristretto_in_max $ristretto_din
set_input_delay -clock cas1 -clock_fall -max $ristretto_in_max -add_delay $ristretto_din
set_input_delay -clock cas0 -min $ristretto_in_min -add_delay $ristretto_din
set_input_delay -clock cas1 -min $ristretto_in_min -add_delay $ristretto_din

# ---- column address: from Q1 (set up a quarter before CAS0 falls at E1, held a quarter after the previous beat's
# CAS1 fell at E0). The row comes from core-clock registers at E0, never while a CAS1 falls there (a row-phase cycle
# follows an idle or precharge cycle). At the DRAM: the latest address against the earliest CAS fall (setup), the
# earliest address change against the latest CAS fall (hold).
set ristretto_addr [get_ports dram_addr*]
foreach c {cas0 cas1} {
  set_output_delay -clock $c -clock_fall -max [expr {$ristretto_t_asc + $ristretto_addr_max - $ristretto_cas_fall_min}] \
    -add_delay $ristretto_addr
  set_output_delay -clock $c -clock_fall -min [expr {-$ristretto_t_cah + $ristretto_addr_min - $ristretto_cas_fall_max}] \
    -add_delay $ristretto_addr
}
set_false_path -hold -from [get_clocks clk_a] -through $ristretto_addr -to [get_clocks cas1]

# t_AA: the column address (Q1) to the low byte's sampling edge (E0 of the next cycle: the second rising edge of clk
# after Q1), as an output delay against that edge; t_RAC: RAS falls at E0, the first beat's low byte is sampled at
# the next E0 (the second rising edge of clk).
set_output_delay -clock clk -max [expr {$ristretto_addr_max + $ristretto_t_aa + $ristretto_pad_in +
                                        $ristretto_din_setup}] -add_delay $ristretto_addr
set_multicycle_path -setup 2 -through $ristretto_addr -to [get_clocks clk]
set ristretto_ras [get_ports {dram_n_ras_a dram_n_ras_b}]
set_output_delay -clock clk -max -fall [expr {$ristretto_ras_fall_max + $ristretto_t_rac + $ristretto_pad_in +
                                              $ristretto_din_setup}] $ristretto_ras
set_multicycle_path -setup 2 -through $ristretto_ras -to [get_clocks clk]

# ---- write data: the low byte from Q1 (CAS0 falls at E1), the high byte from Q3 (CAS1 falls at E0); each held a
# quarter after its CAS fell.
set ristretto_dout [get_ports {dram_data_out[*]}]
foreach c {cas0 cas1} {
  set_output_delay -clock $c -clock_fall -max [expr {$ristretto_t_ds + $ristretto_dout_max - $ristretto_cas_fall_min}] \
    -add_delay $ristretto_dout
  set_output_delay -clock $c -clock_fall -min [expr {-$ristretto_t_dh + $ristretto_dout_min - $ristretto_cas_fall_max}] \
    -add_delay $ristretto_dout
}
