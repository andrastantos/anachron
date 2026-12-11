#!/usr/bin/env python3
"""
Espresso: a small implementation of the Brew ISA for the Anachron system (the book docs/cpu_espresso: spec.rst
and the system pages).

BrewV1Top's ports are the Anachron system's CPU interface (docs/cpu_espresso/pinout.rst), so it drops into the Anachron FPGA system
(fpga_top.sv; tb/gen_system.py).
The trace_* wires carry instruction retirement for test benches (tb/trace.sv); they have no pins.

    python3 espresso.py OUT.sv [queue_words] [min_burst] [rf_latches 0/1] [queue_latches 0/1] [clock_gating 0/1]
        [load_latches 0/1] [dma_channels N] [refresh 0/1] [timer 0/1] [csr_latches 0/1] [mul_bits N]
        [gated_clocks 0/1] [split_bus 0/1] [dsp_mul 0/1] [rf_ram 0/1/2] [queue_ram 0/1]   generate SystemVerilog (FPGA builds: rf_latches to load_latches 0 and gated_clocks 0,
        e.g. `8 4 0 0 0 0 4 1 1 0 4 0`; dma_channels 0 leaves the DMA controller out, refresh 0 the refresh
        generator, timer 0 the timer; FPGA builds only: dsp_mul 1 takes the product from the tool's multiplier
        (DSP blocks) with the same multiply timing, rf_ram 1 / 2 puts the register file in LUT RAM / block RAM,
        queue_ram 1 the fetch queue in LUT RAM: fpga_ram.py)

The clk pin carries twice the core clock's frequency: 16 MHz for an 8 MHz core (cells.py, "Clocking").
"""
import sys
try:
    from .rt_types import *
    from .bus_if import BusIf
    from .fetch import Fetch
    from .execute import Execute
    from .dma import Dma
    from .timer import Timer
    from .split_bus import SplitBus
    from .cells import ClockPhase, ClockGate
except ImportError:
    from rt_types import *
    from bus_if import BusIf
    from fetch import Fetch
    from execute import Execute
    from dma import Dma
    from timer import Timer
    from split_bus import SplitBus
    from cells import ClockPhase, ClockGate


class BrewV1Top(GenericModule):
    clk = ClkPort()
    rst = RstPort()

    dram = Output(ExternalBusIf)
    drq = Input(Unsigned(4))             # DMA requests (ignored without the DMA controller)
    n_int = Input(logic)

    def construct(self, nram_base: int = 0x0, has_multiply: bool = True, has_shift: bool = True, page_bits: int = 7,
                  queue_words: int = 8, min_burst: int = 4, rf_latches: bool = True, queue_latches: bool = True,
                  clock_gating: bool = True, load_latches: bool = True,
                  dma_channels: int = 4, refresh: bool = True, timer: bool = True, csr_latches: bool = True,
                  mul_bits: int = 4, gated_clocks: bool = True, split_bus: bool = True,
                  dsp_mul: bool = False, rf_ram: int = 0, queue_ram: bool = False):
        # page_bits is accepted and ignored (an older parameter of the system's CPU); Espresso's bursts stop at
        # 512-byte DRAM pages
        self.nram_base = nram_base
        self.has_multiply = has_multiply
        self.has_shift = has_shift
        self.queue_words = queue_words
        self.min_burst = min_burst
        self.rf_latches = rf_latches        # register file in latches (regfile.py)
        self.queue_latches = queue_latches  # fetch queue in latches (fetch.py)
        self.clock_gating = clock_gating    # clock-gated load registers in the execute stage (cells.ClockEnable)
        self.load_latches = load_latches    # load registers as latches where their timing allows (ClockEnable.latch)
        self.dma_channels = dma_channels    # DMA controller channels (dma.py), 0: no DMA controller
        self.refresh = refresh              # DRAM refresh generator (refresh.py)
        self.timer = timer                  # the timer (timer.py)
        # configuration registers in latches (cells.ClockEnable.cfg_latch), with the other 1.5 um latch structures
        # (load_latches): FPGA builds keep flip-flops. CSR writes are two-phase in both (execute.py)
        self.csr_latches = csr_latches and load_latches
        self.mul_bits = mul_bits            # multiplier bits per step (1: 33-cycle multiplies)
        # gated_clocks: the core's clocks are the pin clock gated to its E0 / E1 pulses (clk_a, clk_b: cells.py,
        # "Clocking"); off (FPGA builds): every register runs on the pin clock itself, the core's with a clock enable
        # in the E0 cycles (clk_en), which FPGAs have in every flip-flop. Needs the latch structures and clock
        # gating off: they need clk_b and gated clocks.
        self.gated_clocks = gated_clocks
        self.split_bus = split_bus          # split-bus operation of channel 0's pins (split_bus.py)
        # FPGA memories and multiplier (fpga_ram.py, mem_unit.py): FPGA builds only (gated_clocks 0)
        self.dsp_mul = dsp_mul
        self.rf_ram = {0: "", 1: "distributed", 2: "block"}[int(rf_ram)]
        self.queue_ram = queue_ram
        assert not (dsp_mul or rf_ram or queue_ram) or not gated_clocks, "dsp_mul, rf_ram and queue_ram need gated_clocks 0"
        assert gated_clocks or not (rf_latches or queue_latches or clock_gating or load_latches), \
            "gated_clocks 0 needs rf_latches, queue_latches, clock_gating and load_latches 0"
        # FPGA builds: rf_latches, queue_latches, clock_gating and load_latches all False (plain flip-flops, no
        # library cells besides the clock wrappers' behaviour)

    def body(self):
        # Reset synchronizer: n_rst may change at any time (button, power-on circuit), but every register resets
        # synchronously, so the reset must meet setup and hold like any data input, and all registers must see it in
        # the same cycle. Two flip-flops (no reset of their own) delay assertion and release by two cycles. The local
        # name rst is what the registers and submodules below bind their reset ports to (Silicon looks up the
        # enclosing body's locals before its ports).
        # Clocks (cells.py, "Clocking"): the pin clock's rising edges alternate between E0 (a core cycle's start)
        # and E1 (its middle), told apart by ClockPhase. With gated clocks, clk_a is the pin clock gated to its E0
        # pulses (E0 to Q1), clk_b to its E1 pulses (E1 to Q3), and clk_en is 1. Without (FPGA builds), the core's
        # registers run on the pin clock with clk_en, the E0 cycles. The local names clk, clk_b and clk_en are what
        # every register and submodule below binds its clock, latch window clock and clock enable to (without gated
        # clocks clk is the pin itself, and there is no clk_b).
        ph = ClockPhase()
        ph.clk <<= self.clk
        clk_en = Wire(logic)
        if self.gated_clocks:
            gate_a = ClockGate(drive=8)
            gate_a.clk <<= self.clk
            gate_a.en <<= ~ph.phase          # sampled while the pin clock is low before E0, where phase is 0
            gate_b = ClockGate(drive=8)
            gate_b.clk <<= self.clk
            gate_b.en <<= ph.phase           # ... before E1, where phase is 1
            clk = Wire(logic)
            clk <<= gate_a.gclk
            clk_b = Wire(logic)
            clk_b <<= gate_b.gclk
            clk_en <<= 1
        else:
            clk_en <<= ~ph.phase             # at a pin clock edge: E0
            clk_b = Wire(logic)              # no latches use it
            clk_b <<= 0
        rst_sync = Wire(logic)
        rst_sync <<= Reg(Reg(self.rst, reset_port=0), reset_port=0)
        # Silicon's synchronous resets take priority over the clock enable, so without gated clocks a reset held
        # through a cycle would also act at its E1 edge, half a cycle early (a DRAM burst's RAS would rise where its
        # CAS1 rises): the core's reset is active only where clk_en is (E0; always with gated clocks)
        rst = Wire(logic)
        rst <<= rst_sync & clk_en
        bus = BusIf(nram_base=self.nram_base, refresh=self.refresh, cfg_latches=self.csr_latches, gating=self.clock_gating)
        bus.clk16 <<= self.clk
        bus.phase <<= ph.phase
        fetch = Fetch(queue_words=self.queue_words, min_burst=self.min_burst, latches=self.queue_latches,
                      ram=self.queue_ram)
        ex = Execute(has_multiply=self.has_multiply, has_shift=self.has_shift, rf_latches=self.rf_latches,
                     clock_gating=self.clock_gating, load_latches=self.load_latches, csr_latches=self.csr_latches,
                     mul_bits=self.mul_bits, dsp_mul=self.dsp_mul, rf_ram=self.rf_ram)

        self.dram <<= bus.dram
        bus.fetch_req <<= fetch.bus_req
        fetch.bus_rsp <<= bus.fetch_rsp
        bus.data_req <<= ex.bus_req
        ex.bus_rsp <<= bus.data_rsp
        bus.cfg_write <<= ex.bus_cfg_write
        bus.cfg_wdata <<= ex.bus_cfg_wdata
        ex.bus_cfg_rdata <<= bus.cfg_rdata

        fetch.redirect <<= ex.redirect
        fetch.redirect_addr <<= ex.redirect_addr
        fetch.redirect_task_mode <<= ex.redirect_task_mode
        fetch.hold <<= ex.hold
        fetch.pmem_base <<= ex.pmem_base
        fetch.pmem_limit <<= ex.pmem_limit
        ex.w0 <<= fetch.w0
        ex.w1 <<= fetch.w1
        ex.w2 <<= fetch.w2
        ex.av0 <<= fetch.av0
        ex.av1 <<= fetch.av1
        ex.av2 <<= fetch.av2
        ex.count <<= fetch.count
        fetch.pop <<= ex.pop

        # extension CSR port: the DMA controller and the timer, if any; each gets the core's address, strobes and
        # data, and their read data and 'claimed' are ORed (they claim different addresses)
        csr_ext = Wire(CsrPortIf)
        csr_ext <<= ex.csr_ext
        def csr_port():
            p = Wire(CsrPortIf)
            p.addr <<= csr_ext.addr
            p.read <<= csr_ext.read
            p.write <<= csr_ext.write
            p.wdata <<= csr_ext.wdata
            return p
        ext_rdata, ext_claimed, ints = 0, 0, []
        if self.split_bus:
            spl = SplitBus(clock_gating=self.clock_gating, latches=self.csr_latches)
            p = csr_port()
            spl.csr <<= p
            ext_rdata, ext_claimed = ext_rdata | p.rdata, ext_claimed | p.claimed
            spl.drq <<= self.drq[0]
            bus.split <<= spl.split
            split_on = spl.split.enable
        else:
            split_off = Wire(SplitBusIf)
            split_off.enable <<= 0
            split_off.request <<= 0
            split_off.bank_a <<= 0
            split_off.io_mask <<= 0
            split_off.io_test <<= 0
            bus.split <<= split_off
            split_on = 0
        # n_int: level-sensitive, active low; two synchronizer flip-flops
        int_sync = Reg(Reg(~self.n_int))
        if self.dma_channels:
            dma = Dma(channels=self.dma_channels, clock_gating=self.clock_gating, latches=self.csr_latches)
            p = csr_port()
            dma.csr <<= p
            ext_rdata, ext_claimed = ext_rdata | p.rdata, ext_claimed | p.claimed
            dma.drq <<= self.drq
            bus.dma_req <<= dma.bus_req
            dma.master_grant <<= bus.master_grant
            dma.ch0_off <<= split_on
            ints.append(dma.interrupt)                   # a finished channel with its interrupt enabled
        else:
            dma_off = Wire(DmaRequestIf)
            dma_off.valid <<= 0
            dma_off.addr <<= 0
            dma_off.read_not_write <<= 0
            dma_off.channel <<= 0
            dma_off.tc <<= 0
            dma_off.is_master <<= 0
            bus.dma_req <<= dma_off
        if self.timer:
            tmr = Timer(clock_gating=self.clock_gating, latches=self.csr_latches)
            p = csr_port()
            tmr.csr <<= p
            ext_rdata, ext_claimed = ext_rdata | p.rdata, ext_claimed | p.claimed
            ints.append(tmr.interrupt)                   # the timer reached its limit while enabled
        csr_ext.rdata <<= ext_rdata
        csr_ext.claimed <<= ext_claimed
        int_req = int_sync
        for i in ints:
            int_req = int_req | i
        ex.int_req <<= int_req

        self.trace_retire = Wire(logic)
        self.trace_rst = Wire(logic)             # the synchronized reset
        self.trace_rst <<= rst_sync
        self.trace_pc = Wire(Addr)
        self.trace_exc = Wire(logic)
        self.trace_wr = Wire(logic)
        self.trace_wr_addr = Wire(RegAddr)
        self.trace_wr_data = Wire(Data)
        self.trace_retire <<= ex.retire
        self.trace_pc <<= ex.retire_pc
        self.trace_exc <<= ex.retire_exc
        self.trace_wr <<= ex.retire_wr
        self.trace_wr_addr <<= ex.retire_wr_addr
        self.trace_wr_data <<= ex.retire_wr_data


def gen(out, **kw):
    def top():
        return BrewV1Top(**kw)
    be = SystemVerilog()
    be.support_unique_case = False
    be.support_always_ff = False     # Silicon writes latches as always_comb otherwise, which Yosys and slang reject
    Build.generate_rtl(top, out, back_end=be, name_prefix="espresso", top_level_prefix=None)


if __name__ == "__main__":
    args = sys.argv[1:]
    kw = {}
    if len(args) > 1:
        kw["queue_words"] = int(args[1])
    if len(args) > 2:
        kw["min_burst"] = int(args[2])
    if len(args) > 3:
        kw["rf_latches"] = args[3] != "0"
    if len(args) > 4:
        kw["queue_latches"] = args[4] != "0"
    if len(args) > 5:
        kw["clock_gating"] = args[5] != "0"
    if len(args) > 6:
        kw["load_latches"] = args[6] != "0"
    names = ["dma_channels", "refresh", "timer", "csr_latches", "mul_bits", "gated_clocks", "split_bus", "dsp_mul",
             "rf_ram", "queue_ram"]
    for k, name in enumerate(names):
        if len(args) > 7 + k:
            kw[name] = int(args[7 + k]) if name in ("dma_channels", "mul_bits", "rf_ram") else args[7 + k] != "0"
    gen(args[0] if args else "espresso.sv", **kw)
