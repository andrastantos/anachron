"""
FPGA memories for Espresso's FPGA configuration (gated_clocks 0: every register on the pin clock, the core's with the
clock enable clk_en, set in the E0 cycles; cells.py, "Clocking"), built from Silicon's SimpleDualPortMemory (one write
and one read port each; its ports are assigned as attributes: the read()/write() helpers look them up before they
exist), which writes them in the form FPGA tools infer memories from.

RegFileRam: the register file's storage, one write port and two read ports, as two memories written together (one
per read port). Index 15 is never written and reads 0 (initial content 0).
  style "distributed": asynchronous reads (LUT RAM, GoWin SSRAM): behaves as the flip-flop register file.
  style "block": synchronous reads (block RAM, GoWin BSRAM). The core cycle is two pin cycles: the write happens at
    E0 (with the core's registers, from the same data), the read at E1, the middle of the cycle, with the read address
    of that cycle (read clock enable ~clk_en); the read data then holds until the next E1. A read sees a write of the
    E0 before it, so no bypass is needed. Timing: the read addresses must settle one pin cycle after E0, and the read
    data reaches the core's registers one pin cycle after E1 (fpga/gowin_synth.sh constrains both).

QueueRam: the fetch queue's storage, one write port and three asynchronous read ports (three memories).

The memories carry no style attribute: the synthesis tool picks LUT or block RAM (GowinSynthesis: by size and read
style; fpga/gowin_synth.sh can force it).
"""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *
from silicon.memory import SimpleDualPortMemory


def _zeros(width, depth):
    for _ in range(depth):
        yield 0


class RegFileRam(GenericModule):
    clk = ClkPort()
    clk_en = ClkEnPort()
    wr_en = Input(logic)
    wr_addr = Input(RegAddr)
    wr_data = Input(Data)
    ra_addr = Input(RegAddr)
    ra_data = Output(Data)
    rb_addr = Input(RegAddr)
    rb_data = Output(Data)

    def construct(self, style: str = "distributed"):
        assert style in ("distributed", "block")
        self.style = style

    def body(self):
        block = self.style == "block"
        we = Wire(logic)
        we <<= self.clk_en & self.wr_en & (self.wr_addr != 15)

        def mem(addr):
            m = SimpleDualPortMemory(addr_type=RegAddr, data_type=Data, registered_input_a=True,
                                     registered_output_a=False, registered_input_b=False,
                                     registered_output_b=block, init_content=_zeros)
            m.port1_addr <<= self.wr_addr
            m.port1_data_in <<= self.wr_data
            m.port1_write_en <<= we
            m.port2_addr <<= addr
            if block:
                m.port2_clk_en <<= ~self.clk_en
            return m
        mem_a = mem(self.ra_addr)
        mem_b = mem(self.rb_addr)
        self.ra_data <<= mem_a.port2_data_out
        self.rb_data <<= mem_b.port2_data_out


class QueueRam(GenericModule):
    clk = ClkPort()
    clk_en = ClkEnPort()
    wr_en = Input(logic)
    wr_addr = Input(Unsigned(3))
    wr_data = Input(Unsigned(17))
    rd_addr_0 = Input(Unsigned(3))
    rd_addr_1 = Input(Unsigned(3))
    rd_addr_2 = Input(Unsigned(3))
    rd_data_0 = Output(Unsigned(17))
    rd_data_1 = Output(Unsigned(17))
    rd_data_2 = Output(Unsigned(17))

    def body(self):
        we = Wire(logic)
        we <<= self.clk_en & self.wr_en

        def mem(addr):
            m = SimpleDualPortMemory(addr_type=Unsigned(3), data_type=Unsigned(17), registered_input_a=True,
                                     registered_output_a=False, registered_input_b=False,
                                     registered_output_b=False)
            m.port1_addr <<= self.wr_addr
            m.port1_data_in <<= self.wr_data
            m.port1_write_en <<= we
            m.port2_addr <<= addr
            return m
        mem_0 = mem(self.rd_addr_0)
        mem_1 = mem(self.rd_addr_1)
        mem_2 = mem(self.rd_addr_2)
        self.rd_data_0 <<= mem_0.port2_data_out
        self.rd_data_1 <<= mem_1.port2_data_out
        self.rd_data_2 <<= mem_2.port2_data_out
