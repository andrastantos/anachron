#!/usr/bin/env python3
"""
Ristretto: a small implementation of the Brew ISA for the Anachron system (doc/spec.md, doc/design.md).

BrewV1Top has Espresso's ports and parameters, so it drops into the same system (anachron/rtl/espresso/fpga_top.sv).
The trace_* wires carry instruction retirement for test benches (tb/trace.sv); they have no pins.

    python3 ristretto.py OUT.sv [queue_words] [min_burst] [rf_latches 0/1] [queue_latches 0/1] [clock_gating 0/1]
        [load_latches 0/1] [cas_delay N] [dma_channels N] [refresh 0/1] [timer 0/1] [csr_latches 0/1]   generate SystemVerilog
        (load_latches to cas_delay 0 for FPGA builds; dma_channels 0 leaves the DMA controller out, refresh 0 the
        refresh generator, timer 0 the timer)
"""
import sys
try:
    from .rt_types import *
    from .bus_if import BusIf
    from .fetch import Fetch
    from .execute import Execute
    from .dma import Dma
    from .timer import Timer
except ImportError:
    from rt_types import *
    from bus_if import BusIf
    from fetch import Fetch
    from execute import Execute
    from dma import Dma
    from timer import Timer


class BrewV1Top(GenericModule):
    clk = ClkPort()
    rst = RstPort()

    dram = Output(ExternalBusIf)
    drq = Input(Unsigned(4))             # DMA requests (ignored without the DMA controller)
    n_int = Input(logic)

    def construct(self, nram_base: int = 0x0, has_multiply: bool = True, has_shift: bool = True, page_bits: int = 7,
                  queue_words: int = 8, min_burst: int = 4, rf_latches: bool = True, queue_latches: bool = True,
                  clock_gating: bool = True, load_latches: bool = True, cas_delay: int = 3,
                  dma_channels: int = 4, refresh: bool = True, timer: bool = True, csr_latches: bool = True,
                  mul_bits: int = 4):
        # page_bits is accepted for compatibility with Espresso's parameters; Ristretto's bursts stop at 512-byte
        # DRAM pages
        self.nram_base = nram_base
        self.has_multiply = has_multiply
        self.has_shift = has_shift
        self.queue_words = queue_words
        self.min_burst = min_burst
        self.rf_latches = rf_latches        # register file in latches (regfile.py)
        self.queue_latches = queue_latches  # fetch queue in latches (fetch.py)
        self.clock_gating = clock_gating    # clock-gated load registers in the execute stage (cells.ClockEnable)
        self.load_latches = load_latches    # load registers as latches where their timing allows (ClockEnable.latch)
        self.cas_delay = cas_delay          # delay cells in front of the CAS pins' falling edges (cells.DramCas)
        self.dma_channels = dma_channels    # DMA controller channels (dma.py), 0: no DMA controller
        self.refresh = refresh              # DRAM refresh generator (refresh.py)
        self.timer = timer                  # the timer (timer.py)
        # configuration registers in latches (cells.ClockEnable.cfg_latch), with the other 1.5 um latch structures
        # (load_latches): FPGA builds keep flip-flops. CSR writes are two-phase in both (execute.py)
        self.csr_latches = csr_latches and load_latches
        self.mul_bits = mul_bits            # multiplier bits per step (1: 33-cycle multiplies)
        # FPGA builds: rf_latches, queue_latches, clock_gating and load_latches all False, cas_delay 0 (plain
        # flip-flops, no library cells)

    def body(self):
        # Reset synchronizer: n_rst may change at any time (button, power-on circuit), but every register resets
        # synchronously, so the reset must meet setup and hold like any data input, and all registers must see it in
        # the same cycle. Two flip-flops (no reset of their own) delay assertion and release by two cycles. The local
        # name rst is what the registers and submodules below bind their reset ports to (Silicon looks up the
        # enclosing body's locals before its ports).
        rst = Wire(logic)
        rst <<= Reg(Reg(self.rst, reset_port=0), reset_port=0)
        bus = BusIf(nram_base=self.nram_base, cas_delay=self.cas_delay, refresh=self.refresh,
                    cfg_latches=self.csr_latches)
        fetch = Fetch(queue_words=self.queue_words, min_burst=self.min_burst, latches=self.queue_latches)
        ex = Execute(has_multiply=self.has_multiply, has_shift=self.has_shift, rf_latches=self.rf_latches,
                     clock_gating=self.clock_gating, load_latches=self.load_latches, csr_latches=self.csr_latches,
                     mul_bits=self.mul_bits)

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
        self.trace_rst <<= rst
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
    Build.generate_rtl(top, out, back_end=be, name_prefix="ristretto", top_level_prefix=None)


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
    if len(args) > 7:
        kw["cas_delay"] = int(args[7])
    if len(args) > 8:
        kw["dma_channels"] = int(args[8])
    if len(args) > 9:
        kw["refresh"] = args[9] != "0"
    if len(args) > 10:
        kw["timer"] = args[10] != "0"
    if len(args) > 11:
        kw["csr_latches"] = args[11] != "0"
    if len(args) > 12:
        kw["mul_bits"] = int(args[12])
    gen(args[0] if args else "ristretto.sv", **kw)
