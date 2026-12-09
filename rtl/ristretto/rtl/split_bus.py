"""
Split-bus operation of channel 0's pins (docs/cpu_espresso/dma.rst, "Split-bus support"): the configuration register
and the request input. The protocol itself (vacating the bank, the grant, the I/O interlock) is in the bus interface
(bus_if.py), which gets this block's outputs through SplitBusIf.

CSR (SCHEDULER mode only), reset to 0, reads back as written:
  0x0500  spltbus_cfg  R/W  bit 0: enable (drq_0 / n_dack_0 belong to split-bus operation, DMA channel 0 sees no
                            requests), 1: request polarity (1: active high), 2: no-CDC (the requester shares the
                            clock: no synchronizer), 3: bank (1: n_ras_a, 0: n_ras_b), 4..17: I/O window mask for
                            address bits 9..22, 18..31: the values those bits must have
"""
try:
    from .rt_types import *
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from cells import ClockEnable

CSR_SPLTBUS_CFG = 0x0500


class SplitBus(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    csr = Input(CsrPortIf)               # the core's extension CSR port (claimed / rdata are returned)
    drq = Input(logic)                   # the drq_0 pin
    split = Output(SplitBusIf)           # to the bus interface

    def construct(self, clock_gating: bool = True, latches: bool = False):
        self.clock_gating = clock_gating
        self.latches = latches            # the register in latches (cells.ClockEnable.cfg_latch)

    def body(self):
        c = self.csr
        is_cfg = c.addr == CSR_SPLTBUS_CFG
        ce = ClockEnable(clk_en=self.clk_en, clk=self.clk, clk_b=self.clk_b, rst=self.rst, en=c.write & is_cfg,
                         gating=self.clock_gating, latches=self.latches)
        cfg = Wire(Data)
        cfg <<= ce.cfg_latch(c.wdata, 32) if self.latches else ce.reg(c.wdata)
        enable = cfg[0]
        polarity = cfg[1]
        no_cdc = cfg[2]

        # the request: synchronized (or not), polarity applied, and only while enabled (as in dma.py)
        pin = Wire(logic)
        pin <<= self.drq
        raw = Wire(logic)
        raw <<= Select(no_cdc, Reg(Reg(pin, reset_port=0), reset_port=0), pin)
        level = Select(polarity, ~raw, raw)

        self.split.enable <<= enable
        self.split.request <<= level & enable
        self.split.bank_a <<= cfg[3]
        self.split.io_mask <<= cfg[17:4]
        self.split.io_test <<= cfg[31:18]

        c.rdata <<= Select(is_cfg, 0, cfg)
        c.claimed <<= is_cfg
