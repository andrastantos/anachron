"""Ristretto's register file: $r0..$r14, 32 bits; two combinational read ports, one write port. Index 15 reads as 0
(it never names a register; the decoder doesn't use the value).

latches=True (the default): the registers are latches (on the 1.5 um library a latch is 10 tracks against 18 for a
flip-flop, and it needs no enable multiplexer). The execute stage computes the write data in the same cycle from
register reads, so a latch can't be written in that cycle (it would be transparent while read). Instead the write
port is registered at the clock edge (wr_en_r, wr_addr_r, wr_data_r: 37 flip-flops) and the selected latch is
transparent while the clock is low in the next cycle: its input then comes from flip-flops only, and its enable is
decoded from flip-flops and gated with the clock by an explicitly instantiated library NOR2 (cells.LatchEnable: it
falls with the rising edge, before the decode changes, and the clock holds it closed while high, so it doesn't
glitch). The latches' data is a falling-edge copy of wr_data_r (wr_data_n: 32 more flip-flops), stable
from the latch opening until half a cycle after it closes: the closing is late (it comes through the gating gate and
the enable's buffer tree), so data taken straight from the rising-edge register would violate hold. A read of the
register being written in that cycle gets wr_data_r (bypass), so the write is invisible to the execute stage: the
file behaves as the flip-flop version does.

latches=False: 15 x 32 flip-flops with an enable each.
"""
try:
    from .rt_types import *
    from .cells import latch_enable
except ImportError:
    from rt_types import *
    from cells import latch_enable


class RegFile(GenericModule):
    clk = ClkPort()
    rst = RstPort()

    ra_addr = Input(RegAddr)
    ra_data = Output(Data)
    rb_addr = Input(RegAddr)
    rb_data = Output(Data)

    wr_en = Input(logic)
    wr_addr = Input(RegAddr)
    wr_data = Input(Data)

    def construct(self, latches: bool = True):
        self.latches = latches

    def body(self):
        regs = [Wire(Data) for _ in range(15)]
        if not self.latches:
            for i in range(15):
                regs[i] <<= Reg(self.wr_data, clock_en=self.wr_en & (self.wr_addr == i))
            self.ra_data <<= Select(self.ra_addr, *regs, 0)
            self.rb_data <<= Select(self.rb_addr, *regs, 0)
            return
        wr_en_r = Wire(logic)
        wr_addr_r = Wire(RegAddr)
        wr_data_r = Wire(Data)
        wr_en_r <<= Reg(self.wr_en)
        wr_addr_r <<= Reg(self.wr_addr)
        wr_data_r <<= Reg(self.wr_data)
        # The latches' data is a copy of wr_data_r taken at the falling edge, as the selected latch opens: it then
        # stays stable until the next falling edge, half a cycle after the latch closes. Taken straight from
        # wr_data_r, it would change right after the rising edge, before the latch has closed (the enable reaches
        # it through the gating gate and a buffer tree): a hold violation.
        wr_data_n = Wire(Data)
        wr_data_n <<= NegReg(wr_data_r)
        # The enable's last gate is an explicit library NOR2 with the clock on one input (cells.LatchEnable): it
        # holds the enable closed while the clock is high, whatever the decode does. Each drives 32 latches.
        for i in range(15):
            en = latch_enable(self.clk, wr_en_r & (wr_addr_r == i), drive=4)
            regs[i] <<= HighLatch(wr_data_n, en, reset_port=0)   # no reset: registers are undefined after reset
        def read(addr):
            return Select(wr_en_r & (wr_addr_r == addr), Select(addr, *regs, 0), wr_data_r)
        self.ra_data <<= read(self.ra_addr)
        self.rb_data <<= read(self.rb_addr)
