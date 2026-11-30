# DRAM pin timing for Ristretto (OpenSTA; after create_clock, with propagated clocks: set_propagated_clock [all_clocks]).
# Used by scripts/io_timing.sh, which reports the largest DRAM parameters each check allows.
#
# The CAS pins carry the clock through gates (bus_if.py: n_cas_0 = win_a_0 | win_b_0 | clk, n_cas_1 = win_b_1 |
# win_c_1 | ~clk, each ANDed with the non-DRAM strobe), so each is a generated clock: cas0 follows clk (falls in the
# low phase), cas1 is inverted (falls in the high phase). With propagated clocks their latency is the core's delay
# from the clock pin to the CAS pin, the worst CAS fall included (the first beat of a burst, where win_b_0 / win_c_1
# switch at the same edge). All delays are at the core's pins; the pad and board parameters below move them to the
# DRAM's pins (pdk_15 has no pad cells: 0 = the core alone).
#
# Parameters (set before sourcing to override; ns):
#   ristretto_t_cac    access time from CAS (data valid after CAS falls)
#   ristretto_t_aa     access time from column address
#   ristretto_t_rac    access time from RAS
#   ristretto_t_asc    column address setup to CAS falling
#   ristretto_t_cah    column address hold after CAS falling
#   ristretto_t_ds     write data setup to CAS falling
#   ristretto_t_off    DRAM output hold after CAS rises (min of t_OFF / t_OH)
#   ristretto_pad_out  core output pin -> DRAM pin (output pad + board), for CAS and RAS
#   ristretto_addr_skew  extra delay of the address and data-out pins over CAS (heavier load), may be negative
#   ristretto_pad_in   DRAM pin -> core input pin (board + input pad)
#   ristretto_din_setup  core delay from the data pins into the sampling flip-flops plus their setup (used only by the
#                      t_AA and t_RAC checks, which go through the DRAM from an output to an input; measured at the
#                      slow corner, large wire load: 3.7)
#   ristretto_cas_fall_pass  1: the pass for the checks against the earliest CAS fall (t_ASC, t_DS); see the end
foreach {v d} {ristretto_t_cac 50 ristretto_t_aa 100 ristretto_t_rac 100 ristretto_t_asc 0 ristretto_t_cah 15
               ristretto_t_ds 0 ristretto_t_off 0 ristretto_pad_out 0 ristretto_addr_skew 0 ristretto_pad_in 0
               ristretto_din_setup 3.7 ristretto_cas_fall_pass 0} {
  if {![info exists $v]} { set $v $d }
}

create_generated_clock -name cas0 -source [get_ports clk] -divide_by 1 [get_ports dram_n_cas_0]
create_generated_clock -name cas1 -source [get_ports clk] -divide_by 1 -invert [get_ports dram_n_cas_1]
set_propagated_clock [all_clocks]

# ---- read data. Low byte: CAS0 falls in the middle of the column cycle, sampled at its end (rising edge: din_low;
# the non-DRAM sampling registers share these inputs and are checked the same way, though wait states govern them).
# High byte: CAS1 falls at the next rising edge, sampled at the falling edge. Hold: the DRAM keeps driving t_OFF after
# its CAS rises, which is the sampling edge.
set ristretto_din [get_ports dram_data_in*]
set ristretto_in_max [expr {$ristretto_pad_out + $ristretto_t_cac + $ristretto_pad_in}]
set ristretto_in_min [expr {$ristretto_pad_out + $ristretto_t_off + $ristretto_pad_in}]
set_input_delay -clock cas0 -clock_fall -max $ristretto_in_max $ristretto_din
set_input_delay -clock cas1 -clock_fall -max $ristretto_in_max -add_delay $ristretto_din
set_input_delay -clock cas0 -min $ristretto_in_min -add_delay $ristretto_din
set_input_delay -clock cas1 -min $ristretto_in_min -add_delay $ristretto_din
set_false_path -from [get_clocks cas0] -fall_to [get_clocks clk]
set_false_path -from [get_clocks cas1] -rise_to [get_clocks clk]

# ---- column address. It changes at the falling edge (col_neg, and on a burst's first beat the row/column mux,
# selected by the clock), the same edge on which CAS0 falls: a same-edge setup check (multicycle 0), whose hold
# check is then against the previous CAS0 (a cycle earlier). CAS1 falls half a cycle later (setup) and half a cycle
# earlier (hold: the previous beat's CAS1).
set ristretto_addr [get_ports dram_addr*]
set_output_delay -clock cas0 -clock_fall -max [expr {$ristretto_t_asc + $ristretto_addr_skew}] $ristretto_addr
set_output_delay -clock cas0 -clock_fall -min [expr {-$ristretto_t_cah + $ristretto_addr_skew}] -add_delay $ristretto_addr
set_output_delay -clock cas1 -clock_fall -max [expr {$ristretto_t_asc + $ristretto_addr_skew}] -add_delay $ristretto_addr
set_output_delay -clock cas1 -clock_fall -min [expr {-$ristretto_t_cah + $ristretto_addr_skew}] -add_delay $ristretto_addr
set_multicycle_path -setup 0 -fall_from [get_clocks clk] -to [get_clocks cas0]
# At a rising edge the address only changes when a burst or refresh starts (the row, while row_phase is high), never
# while a CAS1 is falling at that edge (the cycle before is idle or precharge).
set_false_path -hold -rise_from [get_clocks clk] -through $ristretto_addr -to [get_clocks cas1]

# t_AA: the column address of the low byte to its sampling edge (the high byte has half a cycle more), as an output
# delay against that edge: the path out to the DRAM and back in is outside STA's reach.
set_output_delay -clock clk -max [expr {$ristretto_pad_out + $ristretto_addr_skew + $ristretto_t_aa +
                                        $ristretto_pad_in + $ristretto_din_setup}] -add_delay $ristretto_addr
# t_RAC: RAS falls at the start of a burst's first cycle; its low byte is sampled at the end of that cycle.
set_output_delay -clock clk -max -fall [expr {$ristretto_pad_out + $ristretto_t_rac + $ristretto_pad_in +
                                              $ristretto_din_setup}] [get_ports {dram_n_ras_a dram_n_ras_b}]

# ---- write data: the data pins switch with the clock (low byte while it is low, high byte while it is high), so
# each byte appears at the edge on which its CAS falls (same-edge checks); write data hold (half a cycle) not checked.
set ristretto_dout [get_ports dram_data_out*]
set_output_delay -clock cas0 -clock_fall -max [expr {$ristretto_t_ds + $ristretto_addr_skew}] $ristretto_dout
set_output_delay -clock cas1 -clock_fall -max [expr {$ristretto_t_ds + $ristretto_addr_skew}] -add_delay $ristretto_dout
set_multicycle_path -setup 0 -rise_from [get_clocks clk] -through $ristretto_dout -to [get_clocks cas1]
set_false_path -setup -rise_from [get_clocks clk] -through $ristretto_dout -to [get_clocks cas0]
set_false_path -setup -fall_from [get_clocks clk] -through $ristretto_dout -to [get_clocks cas1]
set_false_path -hold -through $ristretto_dout

# ---- the earliest CAS fall (cells.DramCas, cas_delay > 0). A CAS pin falls through an OR, which falls when its last
# input falls: the delayed clock. STA's early (minimum) clock arrival takes the earliest input instead, the direct
# clock input, which can't make CAS fall on its own, so the setup checks against CAS falling (t_ASC, t_DS) would be
# measured against an edge that doesn't exist. They run in a pass of their own (io_timing.sh) with the inputs that
# can't end a CAS fall disabled: the direct clock, the window flip-flops and the non-DRAM strobe. Everything else
# runs with all arcs, where STA's choice is right (the latest fall for t_CAC) or conservative (the earliest rise for
# the data hold).
if {$ristretto_cas_fall_pass} {
  foreach {cell from} {u_or0 a u_or0 c u_or0 d u_nd1 a u_or1 b u_or1 c u_cas0 b u_cas1 b} {
    set c [get_cells -quiet -hierarchical *cas.$cell]
    if {[llength $c]} { set_disable_timing -from $from -to z $c }
  }
}
