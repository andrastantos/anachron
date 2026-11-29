"""Ristretto's register file: $r0..$r14, 32 bits, flip-flops; two combinational read ports, one write port.
Index 15 reads as 0 (it never names a register; the decoder doesn't use the value)."""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *


class RegFile(Module):
    clk = ClkPort()
    rst = RstPort()

    ra_addr = Input(RegAddr)
    ra_data = Output(Data)
    rb_addr = Input(RegAddr)
    rb_data = Output(Data)

    wr_en = Input(logic)
    wr_addr = Input(RegAddr)
    wr_data = Input(Data)

    def body(self):
        regs = [Wire(Data) for _ in range(15)]
        for i in range(15):
            regs[i] <<= Reg(self.wr_data, clock_en=self.wr_en & (self.wr_addr == i))
        self.ra_data <<= Select(self.ra_addr, *regs, 0)
        self.rb_data <<= Select(self.rb_addr, *regs, 0)
