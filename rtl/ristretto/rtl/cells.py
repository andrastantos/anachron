"""
Explicitly instantiated library cells.

ClockGate: a latch-based clock gate (gclk = clk & en, en sampled while clk is low), for registers that keep their
value unless enabled: it replaces the hold multiplexer in front of every flip-flop of the register. See below.

CfgLatch: configuration-register latches (explicit cells), for two-phase CSR writes (ClockEnable.cfg_latch).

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
without these structures (rf_latches, queue_latches, clock_gating, load_latches off, cas_delay 0), so they contain no
wrappers at all.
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


class DramCas(GenericModule):
    """The two DRAM CAS pins, with their falling edges delayed (bus_if.py).

    n_cas_0 = (clk | clk_d | win_a_0 | win_b_0) & nr_n_cas_0: low in the low phase of a column cycle (window flip-flops
    low), or while the non-DRAM strobe is low. n_cas_1 = (~clk | ~clk_d | win_b_1 | win_c_1) & nr_n_cas_1: the same in
    the high phase. clk_d is the clock through `delay` delay cells (dly2v0x05, ~2.3-2.8 ns each typical, 3.3-3.9 ns
    slow), so a CAS falls that much after its clock edge, while it still rises with the clock: the column address
    and the write data, which change at the edge on which their CAS would fall, are set up before it (t_ASC, t_DS),
    and the read data is still sampled where CAS rises. Costs `delay` cells' worth of t_CAC and CAS pulse width.

    Glitch-free: every input reaches its pin through gates of one polarity (clk and clk_d both positive, through
    or4 for CAS0, both negative through nd2 for CAS1), and the window inputs are flip-flops whose RTL invariants keep
    them steady at the clock edge on which the clock input releases the pin (doc/design.md, "Glitch-free strobes").
    Instantiated as cells (same wrapper scheme as LatchEnable: the cells under `PDK15, the plain function otherwise,
    without the delay) so synthesis can't restructure them. FPGA builds don't use it (bus_if.py's cas_delay 0)."""
    clk = Input(logic)
    win_a_0 = Input(logic)
    win_b_0 = Input(logic)
    nr_n_cas_0 = Input(logic)
    win_b_1 = Input(logic)
    win_c_1 = Input(logic)
    nr_n_cas_1 = Input(logic)
    n_cas_0 = Output(logic)
    n_cas_1 = Output(logic)

    def construct(self, delay: int = 3):
        assert delay >= 1
        self.delay = delay

    def body(self):
        # placeholder for Silicon's own simulation (no delay); generate() is what's used
        self.n_cas_0 <<= (self.clk | self.win_a_0 | self.win_b_0) & self.nr_n_cas_0
        self.n_cas_1 <<= (~self.clk | self.win_b_1 | self.win_c_1) & self.nr_n_cas_1

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        chain = "".join(f"\tdly2v0x05 u_dly{i} (.a({'clk' if i == 0 else f'clk_d{i}'}), .z(clk_d{i + 1}));\n"
                        for i in range(self.delay))
        wires = ", ".join(f"clk_d{i + 1}" for i in range(self.delay))
        d = f"clk_d{self.delay}"
        return (f"module {name} (\n"
                f"\tinput logic clk,\n"
                f"\tinput logic win_a_0,\n"
                f"\tinput logic win_b_0,\n"
                f"\tinput logic nr_n_cas_0,\n"
                f"\tinput logic win_b_1,\n"
                f"\tinput logic win_c_1,\n"
                f"\tinput logic nr_n_cas_1,\n"
                f"\toutput logic n_cas_0,\n"
                f"\toutput logic n_cas_1\n"
                f");\n"
                f"`ifdef PDK15\n"
                f"\tlogic {wires}, w0, clk_hi_n, w1;\n"
                f"{chain}"
                f"\tor4v0x1 u_or0 (.a(clk), .b({d}), .c(win_a_0), .d(win_b_0), .z(w0));\n"
                f"\tan2v0x4 u_cas0 (.a(w0), .b(nr_n_cas_0), .z(n_cas_0));\n"
                f"\tnd2v0x1 u_nd1 (.a(clk), .b({d}), .z(clk_hi_n));\n"
                f"\tor3v0x1 u_or1 (.a(clk_hi_n), .b(win_b_1), .c(win_c_1), .z(w1));\n"
                f"\tan2v0x4 u_cas1 (.a(w1), .b(nr_n_cas_1), .z(n_cas_1));\n"
                f"`else\n"
                f"\tassign n_cas_0 = (clk | win_a_0 | win_b_0) & nr_n_cas_0;\n"
                f"\tassign n_cas_1 = (~clk | win_b_1 | win_c_1) & nr_n_cas_1;\n"
                f"`endif\n"
                f"endmodule\n")


class CfgLatch(GenericModule):
    """w latches, transparent while `e` is high: configuration registers written by two-phase CSR writes
    (ClockEnable.cfg_latch). Explicit library cells (lant1v0x05, instances u_cfg) under `PDK15 for one reason: a
    stable instance name, by which scripts/ristretto.sdc tells them from the register file's, the fetch queue's and
    ll_addr's latches (inferred latches get anonymous names in the flattened netlist). Those get a two-cycle
    exception, these don't (their readers outside the core may use them in the cycle they are written), except the
    groups the SDC names. The cell is the one an inferred latch maps to, and glitch safety rests on the enable
    (LatchEnable), not on this. Their behaviour otherwise. Same wrapper scheme as LatchEnable."""
    def construct(self, w: int):
        self.w = w
        self.d = Input(Unsigned(w))
        self.e = Input(logic)
        self.q = Output(Unsigned(w))

    def body(self):
        self.q <<= self.d                    # placeholder for Silicon's own simulation; generate() is what's used

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        w = self.w
        return (f"module {name} (\n"
                f"\tinput logic [{w - 1}:0] d,\n"
                f"\tinput logic e,\n"
                f"\toutput logic [{w - 1}:0] q\n"
                f");\n"
                f"`ifdef PDK15\n"
                f"\tgenvar i;\n"
                f"\tgenerate for (i = 0; i < {w}; i = i + 1) begin : b\n"
                f"\t\tlant1v0x05 u_cfg (.d(d[i]), .e(e), .z(q[i]));\n"
                f"\tend endgenerate\n"
                f"`else\n"
                f"\talways @(*) if (e) q = d;\n"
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

    def cfg_latch(self, d, w, reset_value=0):
        """A configuration register written by a two-phase CSR write: `en` is the access cycle's write strobe for this
        register, which settles early (from the execute stage's CSR state and the address of the instruction held at
        the head of the queue), and `d` (w bits: the CSR write data, from the register file's read port) is stable
        through that cycle and changes only well after it (when the instruction leaves the queue). With `latches`:
        CfgLatch cells, open in the low phase of the access cycle (one LatchEnable per object, the clock on one input)
        and, as the enable includes the reset, through the reset, when the core forces the write data to 0 (the
        execute stage reads register index 15). reset_value's 1 bits are ORed with a falling-edge copy of the reset
        (stable when the latch closes at the reset's release, which a rising-edge signal wouldn't be). Without: a
        register with a clock enable, reset to reset_value."""
        if not self.latches:
            return Reg(d, clock_en=self.en, reset_value_port=reset_value)
        if self.latch_en is None:
            self.latch_en = latch_enable(self.clk, self.en | self.rst, drive=self.drive)
        cl = CfgLatch(w=w)
        if reset_value:
            rst_n = Wire(logic)
            rst_n <<= NegReg(self.rst, reset_port=0)
            cl.d <<= d | Select(rst_n, 0, reset_value)
        else:
            cl.d <<= d
        cl.e <<= self.latch_en
        return cl.q
