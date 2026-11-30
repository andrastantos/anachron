"""
Explicitly instantiated library cells.

LatchEnable: the last gate of a latch enable, z = ~(clk | en_n), i.e. open (1) while the clock is low and en_n is 0.
It is a NOR2 of the 1.5 um library (pdk_15, vsclib `nr2v1x<drive>`, pins a, b, z) with the clock on one input:
while the clock is high it holds the enable at 0 whatever en_n does, so the latch can't open on a glitch of the
decode. Instantiated as the cell itself, not left to ABC, which could restructure the gate (and the clock's place
in it).

Silicon writes whatever generate() returns as the module's whole definition, and the parent instantiates the module
under its prefixed class name (name_prefix), so the definition is a wrapper with that name around the cell. Under
`SYNTHESIS (predefined by yosys-slang; the flow reads the library with `read_liberty -lib`, so the cell is a black
box that ABC leaves alone) the wrapper instantiates the cell; otherwise (iverilog, Verilator) it is the cell's
behaviour.
"""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *


class LatchEnable(GenericModule):
    clk = Input(logic)
    en_n = Input(logic)      # active low: the latch opens while clk is low and en_n is 0
    z = Output(logic)

    def construct(self, drive: int = 2):
        assert drive in (1, 2, 3, 4, 6, 8)
        self.drive = drive

    def body(self):
        self.z <<= ~(self.clk | self.en_n)

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        cell = f"nr2v1x{self.drive}"
        return (f"module {name} (\n"
                f"\tinput logic clk,\n"
                f"\tinput logic en_n,\n"
                f"\toutput logic z\n"
                f");\n"
                f"`ifdef SYNTHESIS\n"
                f"\t{cell} u_cell (.a(clk), .b(en_n), .z(z));\n"
                f"`else\n"
                f"\tassign z = ~(clk | en_n);    // {cell}\n"
                f"`endif\n"
                f"endmodule\n")


def latch_enable(clk, en, drive: int = 2):
    """The enable of a latch that is open while the clock is low and `en` (from flip-flops) is 1."""
    g = LatchEnable(drive=drive)
    g.clk <<= clk
    g.en_n <<= ~en
    return g.z
