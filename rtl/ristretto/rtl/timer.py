"""
Ristretto's timer (cpu_espresso/csr_summary.rst; Espresso's apb_timer.py consulted where the documentation is
silent, and followed where the two disagree: see doc/design.md, "Timer").

A 32-bit counter that counts up every clock cycle from 0 to the limit and starts again at 0, so it reaches the limit
every limit + 1 cycles; every write of the limit also restarts it at 0. While enabled, reaching the limit sets the
interrupt pending bit (write 1 to clear), which requests a CPU interrupt. The counter runs whether or not the timer is
enabled: the enable bit only gates the interrupt (Espresso's behaviour, and the intended one: csr_summary.rst).

CSRs (SCHEDULER mode only), all reset to 0:
  0x0400  timer_val_limit   R/W   write: the limit (restarts the count); read: the current count
  0x0401  timer_int_status  R/W1C bit 0: interrupt pending
  0x0402  timer_ctrl        R/W   bit 0: enabled (the interrupt)
"""
try:
    from .rt_types import *
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from cells import ClockEnable

CSR_TIMER_VAL_LIMIT = 0x0400
CSR_TIMER_INT_STATUS = 0x0401
CSR_TIMER_CTRL = 0x0402


class Timer(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    csr = Input(CsrPortIf)               # the core's extension CSR port (claimed / rdata are returned)
    interrupt = Output(logic)

    def construct(self, clock_gating: bool = True, latches: bool = False):
        self.clock_gating = clock_gating
        self.latches = latches            # limit and ctrl in latches (cells.ClockEnable.cfg_latch)

    def body(self):
        c = self.csr
        is_val = c.addr == CSR_TIMER_VAL_LIMIT
        is_int = c.addr == CSR_TIMER_INT_STATUS
        is_ctrl = c.addr == CSR_TIMER_CTRL
        wr_limit = c.write & is_val

        def cfg_reg(en, d, w):
            ce = ClockEnable(clk_en=self.clk_en, clk=self.clk, clk_b=self.clk_b, rst=self.rst, en=en, gating=self.clock_gating, latches=self.latches)
            return ce.cfg_latch(d, w) if self.latches else ce.reg(d)
        limit = cfg_reg(wr_limit, c.wdata, 32)
        enabled = Wire(logic)
        enabled <<= cfg_reg(c.write & is_ctrl, c.wdata[0], 1) if self.latches else Reg(c.wdata[0], clock_en=c.write & is_ctrl & self.clk_en)
        count = Wire(Data)
        reached = count == limit
        count <<= Reg(Select(wr_limit | reached, (count + 1)[31:0], 0))
        tick = reached & enabled
        pending = Wire(logic)
        pending <<= Reg(SelectFirst(tick, 1, c.write & is_int & c.wdata[0], 0, default_port=pending))
        self.interrupt <<= pending

        c.rdata <<= (Select(is_val, 0, count) | Select(is_int, 0, concat("31'b0", pending)) |
                     Select(is_ctrl, 0, concat("31'b0", enabled)))
        c.claimed <<= is_val | is_int | is_ctrl
