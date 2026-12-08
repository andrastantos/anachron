Pinout
======

Let's try a new pinout, this time with a fully multiplexed bus. The idea is that we can provide the base CAS address during the
pre-charge cycle, and use an external counter to increment it. For this to work, we need 5 external 74xx chips:

1x 74HC163/193 loadable 4-bit counter (A0-A3)
1x 74HC373 or similar 8-bit register (A4-A11)
3x 2:1 4-bit multiplexers to drive the DRAM address bits.
1x and-gate to generate counting clock for burst counter

the RAS address is passed straight through to the DRAM in one mux setting, the register and the counter provides the CAS address in the other.

Here we have the following timing:


====== ====== ======= ======= ===== ======= ====== ==== ====================
Cycle   adXX  n_ras_X n_cas_X n_ale mux_drv n_nren n_we  activity
====== ====== ======= ======= ===== ======= ====== ==== ====================
1       CAS      1       1      0     X      1     1    DRAM pre-charge, load CAS address into counter/register
2       RAS      0       1      1     0      1     1/0  DRAM RAS cycle
3       data     0     toggle   1     1      1     1/0  DRAM CAS cycle, double-pumped data cycles
====== ====== ======= ======= ===== ======= ====== ==== ====================

We don't have a separate pin to increment the burst counter. It is decoded from (n_cas_1 & n_cas_3), in other words, it increments on the falling edge of the second part of the double-pumped cycle. The problem there is that we violate the 20ns hold time requirements on the address bus, unless we're careful - though probably not: just the counter has a typical propagation delay of 21ns. We also have the AND gate and the multiplexer to go through. If anything, we might have the other problem: is it fast enough?

========== =========== =============== ===========
Pin Number Pin Name    Pin Direction   Description
========== =========== =============== ===========
1          ad0         I/O             Multiplexed address/data bus
2          ad1         I/O             Multiplexed address/data bus
3          ad2         I/O             Multiplexed address/data bus
4          ad3         I/O             Multiplexed address/data bus
5          ad4         I/O             Multiplexed address/data bus
6          ad5         I/O             Multiplexed address/data bus
7          ad6         I/O             Multiplexed address/data bus
8          ad7         I/O             Multiplexed address/data bus
9          ad8         I/O             Multiplexed address/data bus
10         ad9         I/O             Multiplexed address/data bus
11         ad11        I/O             Multiplexed address/data bus
12         ad12        I/O             Multiplexed address/data bus
13         ad13        I/O             Multiplexed address/data bus
14         ad14        I/O             Multiplexed address/data bus
15         ad15        I/O             Multiplexed address/data bus
16         n_ale       Output          Active low address-latch enable
17         n_ras_a     I/O             Active low row-select, bank A
18         n_ras_b     I/O             Active low row-select, bank B
19         mux_drv     O               DRAM mux driver: 0 - pass adxx through 1 - pass counter/register through
20         GND         GND             Ground input
21         n_cas_0     Output          Active low column select, byte 0
22         n_cas_1     Output          Active low column select, byte 1
23         n_cas_2     Output          Active low column select, byte 2
24         n_cas_3     Output          Active low column select, byte 3
25         n_nren      Output          Active low non-DRAM bus cycle qualifier
26         n_we        Output          Active low write-enable
27         n_wait      Input           Active low wait-state input
28         sys_clk     Input           Clock input
29         n_rst       Input           Active low reset input
30         n_int       Input           Active low interrupt input
31         drq_0       Input           DMA channel 0 request input (programmable polarity)
32         n_dack_0    Output          Active low DMA channel 0 grant output
33         drq_1       Input           DMA channel 1 request input (programmable polarity)
34         n_dack_1    Output          Active low DMA channel 1 grant output
35         drq_2       Input           DMA channel 2 request input (programmable polarity)
36         n_dack_2    Output          Active low DMA channel 2 grant output
37         drq_3       Input           DMA channel 3 request input (programmable polarity)
38         n_dack_3    Output          Active low DMA channel 3 grant output
39         dma_tc      Output          Active high DMA terminal count output
40         VCC         5V power        Power input
========== =========== =============== ===========

