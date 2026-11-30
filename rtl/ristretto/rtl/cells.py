"""
Explicitly instantiated library cells.

ClockGate: a latch-based clock gate (gclk = clk & en, en sampled while clk is low), for registers that keep their
value unless enabled: it replaces the hold multiplexer in front of every flip-flop of the register. See below.

LatchEnable: the last gate of a latch enable, z = ~(clk | en_n), i.e. open (1) while the clock is low and en_n is 0.
It is a NOR2 of the 1.5 um library (pdk_15, vsclib `nr2v1x<drive>`, pins a, b, z) with the clock on one input:
while the clock is high it holds the enable at 0 whatever en_n does, so the latch can't open on a glitch of the
decode. Instantiated as the cell itself, not left to ABC, which could restructure the gate (and the clock's place
in it).

Silicon writes whatever generate() returns as the module's whole definition, and the parent instantiates the module
under its prefixed class name (name_prefix), so the definition is a wrapper with that name around the cell. Under
`PDK15 (defined by the 1.5 um flow, pdk_15/scripts/synth15.sh and hier15.sh, which also read the library with
`read_liberty -lib`, so the cell is a black box that ABC leaves alone) the wrapper instantiates the cell; otherwise
(iverilog, Verilator) it is the cell's behaviour. Not `SYNTHESIS: FPGA tools define that too. FPGA builds generate
without these structures (rf_latches, queue_latches, clock_gating, load_latches off), so they contain no wrappers at all.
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
                f"`ifdef PDK15\n"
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


class ClockGate(GenericModule):
    """gclk = clk & en_l, where en_l is `en` through a latch that is open while the clock is low: the enable only has
    to settle before the rising edge (like a flip-flop's data), and the latch holds it while the clock is high, so
    gclk can't glitch. Cells: an inverter for the latch enable, `lant1v0x05`, and `an2v0x<drive>` driving the
    register's flip-flops. Same wrapper scheme as LatchEnable (the cells under `PDK15, their behaviour
    otherwise). Silicon's registers reset synchronously, so `en` must include the reset."""
    clk = Input(logic)
    en = Input(logic)
    gclk = Output(logic)

    def construct(self, drive: int = 4):
        assert drive in (1, 2, 4, 8)
        self.drive = drive

    def body(self):
        self.gclk <<= self.clk & self.en       # placeholder for Silicon's own simulation; generate() is what's used

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        return (f"module {name} (\n"
                f"\tinput logic clk,\n"
                f"\tinput logic en,\n"
                f"\toutput logic gclk\n"
                f");\n"
                f"\tlogic en_l;\n"
                f"`ifdef PDK15\n"
                f"\tlogic clk_n;\n"
                f"\tiv1v0x1 u_inv (.a(clk), .z(clk_n));\n"
                f"\tlant1v0x05 u_latch (.d(en), .e(clk_n), .z(en_l));\n"
                f"\tan2v0x{self.drive} u_and (.a(clk), .b(en_l), .z(gclk));\n"
                f"`else\n"
                f"\talways @(*) if (!clk) en_l = en;\n"
                f"\tassign gclk = clk & en_l;\n"
                f"`endif\n"
                f"endmodule\n")


class ClockEnable:
    """One load enable shared by registers: `ce = ClockEnable(clk=clk, rst=rst, en=en, gating=gating)`, then `q <<= ce.reg(d)` for each
    register that loads `d` in the cycles `en` is 1 and holds its value otherwise.

    gating=True: one ClockGate for all of this object's registers (created at the first reg() call), clocked through
    it, with no hold multiplexer; the gate's enable includes the reset, as Silicon's registers reset synchronously.
    gating=False: ordinary registers with a clock enable (Reg(d, clock_en=en)), no gate (FPGA).

    latch(d): a latch instead (latches=True), see there.

    Sharing is explicit: registers share a gate only through the same ClockEnable object; two objects make two gates
    even for the same enable logic (each gate shows as a ClockGate instance in the per-module area report)."""
    def __init__(self, clk, rst, en, gating: bool = True, latches: bool = False, drive: int = 4):
        self.clk = clk
        self.rst = rst
        self.en = en
        self.gating = gating
        self.latches = latches
        self.drive = drive
        self.gclk = None
        self.latch_en = None

    def reg(self, d):
        if not self.gating:
            return Reg(d, clock_en=self.en)
        if self.gclk is None:
            g = ClockGate(drive=self.drive)
            g.clk <<= self.clk
            g.en <<= self.en | self.rst
            self.gclk = g.gclk
        return Reg(d, clock_port=self.gclk)

    def latch(self, d):
        """Like reg(), but a latch where `latches` is set: open in the low phase of the cycles `en` is 1 (one
        LatchEnable cell, the clock on one input, shared by this object's latches), closing at the rising edge.
        Only for registers that no logic reads in the cycle they are written (the latch is transparent then), and
        whose enable settles before the clock falls (half a cycle: the LatchEnable's clock-gating check). The enable
        includes the reset, as for reg(); a latch has no reset value of its own. Without `latches`: reg()."""
        if not self.latches:
            return self.reg(d)
        if self.latch_en is None:
            self.latch_en = latch_enable(self.clk, self.en | self.rst, drive=self.drive)
        return HighLatch(d, self.latch_en, reset_port=0)
