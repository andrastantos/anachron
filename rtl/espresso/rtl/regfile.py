"""Espresso's register file: $r0..$r14, 32 bits; two combinational read ports, one write port. Index 15 reads as 0
(it never names a register; the decoder doesn't use the value).

latches=True (the default): the registers are latches (on the 1.5 um library a latch is 10 tracks against 18 for a
flip-flop, and it needs no enable multiplexer). The execute stage computes the write data in the same cycle from
register reads, so a latch can't be written in that cycle (it would be transparent while read). Instead the write
port is registered at the clock edge (wr_en_r, wr_addr_r, wr_data_r: 37 flip-flops) and the selected latch is
transparent from E1 to Q3 of the next cycle (while clk_b is high, cells.py "Clocking"): its input then comes from
flip-flops only, and its enable is decoded from flip-flops and gated with clk_b by an explicitly instantiated library
AND2 (cells.LatchEnable: clk_b holds it closed while low, so it doesn't glitch). The latches' data is wr_data_r
itself: it changes only after the next E0, a quarter cycle after the latch closed at Q3. A read of the
register being written in that cycle gets wr_data_r (bypass), so the write is invisible to the execute stage: the
file behaves as the flip-flop version does.

latches=False: 15 x 32 flip-flops with an enable each.

ram="distributed" / "block" (FPGA builds only, with latches=False): the storage is an FPGA memory, LUT RAM or block
RAM (fpga_ram.RegFileRam; block RAM reads in the middle of the cycle).
"""
try:
    from .rt_types import *
    from .cells import latch_enable
    from .fpga_ram import RegFileRam
except ImportError:
    from rt_types import *
    from cells import latch_enable
    from fpga_ram import RegFileRam


class RegFile(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    ra_addr = Input(RegAddr)
    ra_data = Output(Data)
    rb_addr = Input(RegAddr)
    rb_data = Output(Data)

    wr_en = Input(logic)
    wr_addr = Input(RegAddr)
    wr_data = Input(Data)

    def construct(self, latches: bool = True, ram: str = ""):
        assert not (latches and ram)
        self.latches = latches
        self.ram = ram

    def body(self):
        if self.ram:
            m = RegFileRam(style=self.ram)
            m.wr_en <<= self.wr_en
            m.wr_addr <<= self.wr_addr
            m.wr_data <<= self.wr_data
            m.ra_addr <<= self.ra_addr
            m.rb_addr <<= self.rb_addr
            self.ra_data <<= m.ra_data
            self.rb_data <<= m.rb_data
            return
        regs = [Wire(Data) for _ in range(15)]
        if not self.latches:
            for i in range(15):
                regs[i] <<= Reg(self.wr_data, clock_en=self.wr_en & (self.wr_addr == i) & self.clk_en)
            self.ra_data <<= Select(self.ra_addr, *regs, 0)
            self.rb_data <<= Select(self.rb_addr, *regs, 0)
            return
        wr_en_r = Wire(logic)
        wr_addr_r = Wire(RegAddr)
        wr_data_r = Wire(Data)
        wr_en_r <<= Reg(self.wr_en)
        wr_addr_r <<= Reg(self.wr_addr)
        wr_data_r <<= Reg(self.wr_data)
        # The latch opens at E1 and closes at Q3; its data, wr_data_r, changes after the next E0, a quarter cycle
        # later. The enable's last gate is an explicit library AND2 with clk_b on one input (cells.LatchEnable): it
        # holds the enable closed while clk_b is low, whatever the decode does. Each drives 32 latches.
        for i in range(15):
            en = latch_enable(self.clk_b, wr_en_r & (wr_addr_r == i), drive=4)
            regs[i] <<= HighLatch(wr_data_r, en, reset_port=0)   # no reset: registers are undefined after reset
        def read(addr):
            return Select(wr_en_r & (wr_addr_r == addr), Select(addr, *regs, 0), wr_data_r)
        self.ra_data <<= read(self.ra_addr)
        self.rb_data <<= read(self.rb_addr)
