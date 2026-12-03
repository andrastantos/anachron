"""Ristretto's CSRs (part of the execute stage): csr_ecause, csr_eaddr, the four protection registers, the read
multiplexer (with bus_if_cfg_reg from the bus interface and the extension port for blocks outside the core), and
the CSR addressing (TASK-mode accesses are offset by 0x8000)."""
try:
    from .rt_types import *
    from .decode import zext
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from decode import zext
    from cells import ClockEnable

# exception causes
EXC_HWI = 0x10
EXC_SWI = 0x20
EXC_UNKNOWN = 0x30
EXC_UNALIGNED = 0x32
EXC_INST_AV = 0x40
EXC_MEM_AV = 0x41

CSR_ECAUSE = 0x0000
CSR_EADDR = 0x0001
CSR_PMEM_BASE = 0x0080
CSR_PMEM_LIMIT = 0x0081
CSR_DMEM_BASE = 0x0082
CSR_DMEM_LIMIT = 0x0083
CSR_BUS_IF_CFG = 0x0200
CSR_MACH_ARCH = 0x8000
CSR_CAPABILITY = 0x8001


class CsrUnit(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    w1 = Input(Half)                     # CSR address
    task_mode = Input(logic)
    wdata = Input(Data)
    csr_rd = Input(logic)                # a CSR read completes
    csr_wr = Input(logic)                # a CSR write completes
    exc = Input(logic)
    exc_cause = Input(Unsigned(7))
    exc_addr = Input(Addr)
    int_req = Input(logic)

    rdata = Output(Data)
    pmem_base = Output(MemBase)
    pmem_limit = Output(MemBase)
    dmem_base = Output(MemBase)
    dmem_limit = Output(MemBase)
    bus_cfg_write = Output(logic)
    bus_cfg_rdata = Input(Data)
    ext = Output(CsrPortIf)

    def construct(self, has_multiply: bool = True, has_shift: bool = True, clock_gating: bool = True,
                  latches: bool = True):
        self.has_multiply = has_multiply
        self.has_shift = has_shift
        self.clock_gating = clock_gating
        self.latches = latches            # the protection registers in latches (cells.ClockEnable.cfg_latch)

    def body(self):
        ecause = Wire(Unsigned(7))
        eaddr = Wire(Addr)
        pmem_base = Wire(MemBase)
        pmem_limit = Wire(MemBase)
        dmem_base = Wire(MemBase)
        dmem_limit = Wire(MemBase)
        csr_addr = Wire(CsrAddr)
        csr_addr <<= self.w1 | Select(self.task_mode, 0, 0x8000)
        def page(v):
            return concat("4'b0", v, "10'b0")
        self.rdata <<= SelectFirst(
            csr_addr == CSR_ECAUSE, zext(ecause, 7),
            csr_addr == CSR_EADDR, eaddr,
            csr_addr == CSR_PMEM_BASE, page(pmem_base),
            csr_addr == CSR_PMEM_LIMIT, page(pmem_limit),
            csr_addr == CSR_DMEM_BASE, page(dmem_base),
            csr_addr == CSR_DMEM_LIMIT, page(dmem_limit),
            csr_addr == CSR_BUS_IF_CFG, self.bus_cfg_rdata,
            csr_addr == CSR_MACH_ARCH, 0,
            csr_addr == CSR_CAPABILITY, (2 if self.has_multiply else 0) | (4 if self.has_shift else 0),
            self.ext.claimed, self.ext.rdata,
            default_port=0)

        # The registers load in the cycles their enable is 1 and hold otherwise (cells.ClockEnable: clock-gated, no
        # hold multiplexer, with clock_gating; clock enables without).
        csr_wr = self.csr_wr
        gating = self.clock_gating
        def csr_reg(addr):
            ce = ClockEnable(clk_en=self.clk_en, clk=self.clk, clk_b=self.clk_b, rst=self.rst, en=csr_wr & (csr_addr == addr), gating=gating,
                             latches=self.latches)
            return ce.cfg_latch(self.wdata[27:10], 18) if self.latches else ce.reg(self.wdata[27:10])
        pmem_base <<= csr_reg(CSR_PMEM_BASE)
        pmem_limit <<= csr_reg(CSR_PMEM_LIMIT)
        dmem_base <<= csr_reg(CSR_DMEM_BASE)
        dmem_limit <<= csr_reg(CSR_DMEM_LIMIT)
        self.bus_cfg_write <<= csr_wr & (csr_addr == CSR_BUS_IF_CFG)
        hwi_pending = ~self.task_mode & self.int_req
        ecause_clear = self.csr_rd & (csr_addr == CSR_ECAUSE)
        ecause <<= ClockEnable(clk_en=self.clk_en, clk=self.clk, rst=self.rst, en=self.exc | hwi_pending | ecause_clear,
                              gating=gating, drive=1).reg(
            SelectFirst(self.exc, self.exc_cause, hwi_pending, EXC_HWI, default_port=0))
        eaddr <<= ClockEnable(clk_en=self.clk_en, clk=self.clk, rst=self.rst, en=self.exc, gating=gating).reg(self.exc_addr)

        self.ext.addr <<= csr_addr
        self.ext.read <<= self.csr_rd
        self.ext.write <<= csr_wr
        self.ext.wdata <<= self.wdata

        self.pmem_base <<= pmem_base
        self.pmem_limit <<= pmem_limit
        self.dmem_base <<= dmem_base
        self.dmem_limit <<= dmem_limit
