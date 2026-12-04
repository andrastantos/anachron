"""
Explicitly instantiated library cells.

ClockGate: a latch-based clock gate (gclk = clk & en, en sampled while clk is low), for registers that keep their
value unless enabled: it replaces the hold multiplexer in front of every flip-flop of the register. See below.

CfgLatch: configuration-register latches (explicit cells), for two-phase CSR writes (ClockEnable.cfg_latch).

Clocking (ristretto.py): the clk pin carries twice the core clock's frequency (16 MHz for an 8 MHz core). ClockPhase
tells its two rising edges apart; two ClockGates make the core's clocks from it: clk_a, a pulse from E0 (the start
of a core cycle) to Q1 (a quarter cycle later), whose rising edge clocks every register, and clk_b, a pulse from E1
(the middle of the cycle) to Q3, which replaces the falling edge of an 8 MHz clock: registers that sample in the
middle of the cycle, and every latch, which is open while clk_b is high.

LatchEnable: the last gate of a latch enable, z = clk_b & en, i.e. open from E1 to Q3 in the cycles en (from
flip-flops on clk_a) is 1. It is an AND2 of the 1.5 um library (pdk_15, vsclib `an2v0x<drive>`, pins a, b, z) with
clk_b on one input: while clk_b is low it holds the enable at 0 whatever en does, so the latch can't open on a
glitch of the decode (en settles before E1 and holds until the next E0, after the window closed at Q3).
Instantiated as the cell itself, not left to ABC, which could restructure the gate (and the clock's place in it).

Silicon writes whatever generate() returns as the module's whole definition, and the parent instantiates the module
under its prefixed class name (name_prefix), so the definition is a wrapper with that name around the cell. Under
`PDK15 (defined by the 1.5 um flow, pdk_15/scripts/synth15.sh and hier15.sh, which also read the library with
`read_liberty -lib`, so the cell is a black box that ABC leaves alone) the wrapper instantiates the cell; otherwise
(iverilog, Verilator) it is the cell's behaviour. Not `SYNTHESIS: FPGA tools define that too. FPGA builds generate
without the latch structures (rf_latches, queue_latches, clock_gating, load_latches off), so they contain only the
clock wrappers (ClockPhase, the two ClockGates), as their behaviour.
"""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *


class LatchEnable(GenericModule):
    clk = Input(logic)       # clk_b
    en = Input(logic)        # the latch opens while clk is high and en is 1
    z = Output(logic)

    def construct(self, drive: int = 2):
        assert drive in (1, 2, 4, 8)
        self.drive = drive

    def body(self):
        self.z <<= self.clk & self.en

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        cell = f"an2v0x{self.drive}"
        return (f"module {name} (\n"
                f"\tinput logic clk,\n"
                f"\tinput logic en,\n"
                f"\toutput logic z\n"
                f");\n"
                f"`ifdef PDK15\n"
                f"\t{cell} u_cell (.a(clk), .b(en), .z(z));\n"
                f"`else\n"
                f"\tassign z = clk & en;    // {cell}\n"
                f"`endif\n"
                f"endmodule\n")


def latch_enable(clk_b, en, drive: int = 2):
    """The enable of a latch that is open while clk_b is high (E1 to Q3) and `en` (from flip-flops on clk_a) is 1."""
    g = LatchEnable(drive=drive)
    g.clk <<= clk_b
    g.en <<= en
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


class ClockPhase(GenericModule):
    """Which rising edge of the pin clock is which: phase toggles at every rising edge of clk (a flip-flop and an
    inverter: dfnt1v0x2 u_ph, iv1v0x1 u_inv), so sampled at a rising edge it is 0 at E0 (where a core cycle starts) and
    1 at E1 (its middle), and it is 1 in the core cycle's first half, 0 in its second. Which edges are E0 is set by the
    flip-flop's power-on value. The behavioural model starts at 1, so with the pin clock starting at 1 its second
    rising edge is E0 (in phase with a test bench clock of half the frequency that also starts at 1). Same wrapper
    scheme as LatchEnable."""
    clk = Input(logic)
    phase = Output(logic)

    def body(self):
        self.phase <<= self.clk      # placeholder for Silicon's own simulation; generate() is what's used

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        return (f"module {name} (\n"
                f"\tinput logic clk,\n"
                f"\toutput logic phase\n"
                f");\n"
                f"`ifdef PDK15\n"
                f"\tlogic phase_n;\n"
                f"\tdfnt1v0x2 u_ph (.d(phase_n), .cp(clk), .z(phase));\n"
                f"\tiv1v0x1 u_inv (.a(phase), .z(phase_n));\n"
                f"`else\n"
                f"\tinitial phase = 1'b1;\n"
                f"\talways @(posedge clk) phase <= ~phase;\n"
                f"`endif\n"
                f"endmodule\n")


class CasGate(GenericModule):
    """The CAS pins (bus_if.py, "Pin timing"): n_cas_k = win_k & nr_k, the
    DRAM window (a flip-flop on the pin clock) ANDed with the non-DRAM strobe (a core-clock flip-flop). Explicit cells
    (an2v0x4, instances u_cas0 / u_cas1: scripts/ristretto_io.sdc disables their b inputs, the non-DRAM strobe, in
    the DRAM CAS clocks) so synthesis can't merge the gate with other logic. Same wrapper scheme as LatchEnable."""
    win_0 = Input(logic)
    nr_0 = Input(logic)
    win_1 = Input(logic)
    nr_1 = Input(logic)
    n_cas_0 = Output(logic)
    n_cas_1 = Output(logic)

    def body(self):
        self.n_cas_0 <<= self.win_0 & self.nr_0
        self.n_cas_1 <<= self.win_1 & self.nr_1

    def generate(self, netlist, back_end):
        name = netlist.get_module_class_name(self)
        return (f"module {name} (\n"
                f"\tinput logic win_0,\n"
                f"\tinput logic nr_0,\n"
                f"\tinput logic win_1,\n"
                f"\tinput logic nr_1,\n"
                f"\toutput logic n_cas_0,\n"
                f"\toutput logic n_cas_1\n"
                f");\n"
                f"`ifdef PDK15\n"
                f"\tan2v0x4 u_cas0 (.a(win_0), .b(nr_0), .z(n_cas_0));\n"
                f"\tan2v0x4 u_cas1 (.a(win_1), .b(nr_1), .z(n_cas_1));\n"
                f"`else\n"
                f"\tassign n_cas_0 = win_0 & nr_0;\n"
                f"\tassign n_cas_1 = win_1 & nr_1;\n"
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
    gating=False: ordinary registers with a clock enable (Reg(d, clock_en=en & clk_en)), no gate (FPGA).

    latch(d): a latch instead (latches=True), see there.

    Sharing is explicit: registers share a gate only through the same ClockEnable object; two objects make two gates
    even for the same enable logic (each gate shows as a ClockGate instance in the per-module area report)."""
    def __init__(self, clk, rst, en, gating: bool = True, latches: bool = False, drive: int = 4, clk_b=None, clk_en=1):
        self.clk = clk
        self.clk_en = clk_en        # the core clock's enable (the FPGA build's E0 pulse; 1 with gated clocks)
        self.clk_b = clk_b          # for latch() and cfg_latch() with latches: the latch window clock
        self.rst = rst
        self.en = en
        self.gating = gating
        self.latches = latches
        self.drive = drive
        self.gclk = None
        self.latch_en = None

    def reg(self, d, **kw):
        """kw: further Reg arguments (reset_port=, reset_value_port=); the reset must be the object's `rst`, as the
        gate opens for it."""
        if not self.gating:
            return Reg(d, clock_en=self.en & self.clk_en, **kw)
        if self.gclk is None:
            g = ClockGate(drive=self.drive)
            g.clk <<= self.clk
            g.en <<= self.en | self.rst
            self.gclk = g.gclk
        return Reg(d, clock_port=self.gclk, **kw)

    def latch(self, d):
        """Like reg(), but a latch where `latches` is set: open from E1 to Q3 of the cycles `en` is 1 (one
        LatchEnable cell, clk_b on one input, shared by this object's latches). Only for registers that no logic reads
        in the cycle they are written (the latch is transparent then), and whose enable settles before E1 (half a
        cycle: the LatchEnable's clock-gating check). The data must be stable from E1 to Q3: a register on clk_a (as
        it changes only after the next E0). The enable includes the reset, as for reg(); a latch has no reset value of
        its own. Without `latches`: reg()."""
        if not self.latches:
            return self.reg(d)
        if self.latch_en is None:
            self.latch_en = latch_enable(self.clk_b, self.en | self.rst, drive=self.drive)
        return HighLatch(d, self.latch_en, reset_port=0)

    def cfg_latch(self, d, w, reset_value=0):
        """A configuration register written by a two-phase CSR write: `en` is the access cycle's write strobe for this
        register, which settles early (from the execute stage's CSR state and the address of the instruction held at
        the head of the queue), and `d` (w bits: the CSR write data, from the register file's read port) is stable
        through that cycle and changes only well after it (when the instruction leaves the queue). With `latches`:
        CfgLatch cells, open from E1 to Q3 of the access cycle (one LatchEnable per object, clk_b on one input)
        and, as the enable includes the reset, through the reset, when the core forces the write data to 0 (the
        execute stage reads register index 15). reset_value's 1 bits are ORed with the reset (a clk_a register:
        stable from E1 to Q3, so also in the last window before its release). Without: a register with a clock
        enable, reset to reset_value."""
        if not self.latches:
            return Reg(d, clock_en=self.en & self.clk_en, reset_value_port=reset_value)
        if self.latch_en is None:
            self.latch_en = latch_enable(self.clk_b, self.en | self.rst, drive=self.drive)
        cl = CfgLatch(w=w)
        if reset_value:
            cl.d <<= d | Select(self.rst, 0, reset_value)
        else:
            cl.d <<= d
        cl.e <<= self.latch_en
        return cl.q


class EnFSM(FSM):
    """Silicon's FSM with the core clock's enable on its state register: the FSM's own clock enable port is named
    clock_en, which isn't among the names Silicon's registers bind their enable to (clk_en, clock_enable, ...), so its
    state register would run at every pin clock edge in builds without gated clocks. Binds clk_en from the enclosing
    module, as registers do."""
    clk_en = ClkEnPort()

    def construct(self):
        super().construct(reg=lambda d: Reg(d, clock_en=self.clk_en))

