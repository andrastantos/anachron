"""
Ristretto's DRAM refresh generator (docs/cpu_espresso/bus_interface.rst, "Refresh"; bus_if_cfg_reg).

A timer counts the refresh period, `divider` clock cycles (bus_if_cfg_reg bits 7..0, reset value 0x80: every 128
cycles; 0 means 256), and every period another refresh is owed. The bus interface serves owed refreshes as RAS-only
cycles on both banks, at the highest priority (uarch.rst: refresh, DMA, data, fetch), but only between its other
cycles (a running burst or bus-master grant isn't interrupted), so `owed` counts up to 3 refreshes that came due
while the bus was busy: the average rate stays one per period unless the bus is held for more than three periods.
The row counter (11 bits) moves to the next row after every refresh and wraps after 2047.
`off` (bus_if_cfg_reg bit 8, refresh_disable) stops the requests and forgets owed refreshes; the timer and the row counter keep
their values.
"""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *


class Refresh(GenericModule):
    clk = ClkPort()
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking")
    rst = RstPort()

    divider = Input(Byte)
    off = Input(logic)                   # refresh_disable (not `disable`: a Verilog keyword)
    done = Input(logic)                  # the bus interface performs a refresh cycle (one cycle per refresh)
    req = Output(logic)                  # a refresh is owed
    row = Output(Unsigned(11))           # the row to refresh

    def body(self):
        timer = Wire(Byte)
        tick = timer == 0
        timer <<= Reg(Select(tick, (timer - 1)[7:0], (self.divider - 1)[7:0]))
        owed = Wire(Unsigned(2))
        add = tick & (owed != 3)
        owed <<= Reg(Select(self.off, (owed + add - self.done)[1:0], 0))
        self.req <<= (owed != 0) & ~self.off
        row = Wire(Unsigned(11))
        row <<= Reg(Select(self.done, row, (row + 1)[10:0]))
        self.row <<= row
