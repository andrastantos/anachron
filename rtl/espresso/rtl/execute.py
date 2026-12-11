"""
Espresso's execute stage: decode, register read, execution and write-back in one cycle, straight out of the fetch
queue's window (see docs/cpu_espresso/uarch.rst). Semantics follow the ISS (opcodes/brew-decode.c, brew_sim_insn; docs/cpu_espresso/spec.rst).

States: EXEC (an instruction completes in the cycle it is decoded, unless it needs one of the others),
MEM (loads, stores, memll/memsc, memory-indirect jumps: address registered in EXEC, protection check and bus beats
here), MUL (iterative multiply, 1 bit per cycle, MSB first: the operands are re-read every cycle because the
instruction stays at the head of the queue), WOI (waits for an interrupt).

The instruction leaves the queue (pop) when it completes; a taken branch, a mode change or an exception redirects
fetch instead (the queue is flushed).

Submodules: Decode (decode.py), Alu with the Adder and Shifter (alu.py), BranchCond (branch.py), PcUnit
(pc_unit.py), MemUnit with the multiplier's registers (mem_unit.py), CsrUnit (csr_unit.py), RegFile (regfile.py).
This module has the state machine, exceptions and completion, and the write-back multiplexer.
"""
try:
    from .rt_types import *
    from .regfile import RegFile
    from .decode import Decode, fields, sext
    from .alu import Alu
    from .branch import BranchCond
    from .pc_unit import PcUnit
    from .mem_unit import MemUnit
    from .csr_unit import *
    from .cells import EnFSM
except ImportError:
    from rt_types import *
    from regfile import RegFile
    from decode import Decode, fields, sext
    from alu import Alu
    from branch import BranchCond
    from pc_unit import PcUnit
    from mem_unit import MemUnit
    from csr_unit import *
    from cells import EnFSM

class Execute(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    # fetch queue window
    w0 = Input(Half)
    w1 = Input(Half)
    w2 = Input(Half)
    av0 = Input(logic)
    av1 = Input(logic)
    av2 = Input(logic)
    count = Input(Unsigned(4))
    pop = Output(Unsigned(2))

    redirect = Output(logic)
    redirect_addr = Output(Addr)
    redirect_task_mode = Output(logic)
    hold = Output(logic)
    pmem_base = Output(MemBase)
    pmem_limit = Output(MemBase)

    # data port of the bus interface
    bus_req = Output(BusRequestIf)
    bus_rsp = Input(BusResponseIf)

    # bus_if_cfg_reg lives in the bus interface
    bus_cfg_write = Output(logic)
    bus_cfg_wdata = Output(Data)
    bus_cfg_rdata = Input(Data)

    # CSRs of blocks outside the core (extension port)
    csr_ext = Output(CsrPortIf)

    int_req = Input(logic)               # synchronized, active high

    # retirement, for test benches (and event counters later)
    retire = Output(logic)
    retire_pc = Output(Addr)
    retire_exc = Output(logic)
    retire_wr = Output(logic)
    retire_wr_addr = Output(RegAddr)
    retire_wr_data = Output(Data)

    def construct(self, has_multiply: bool = True, has_shift: bool = True, rf_latches: bool = True,
                  clock_gating: bool = True, load_latches: bool = True, csr_latches: bool = True,
                  mul_bits: int = 1, dsp_mul: bool = False, rf_ram: str = ""):
        self.has_multiply = has_multiply
        self.has_shift = has_shift
        self.rf_latches = rf_latches
        self.clock_gating = clock_gating
        self.load_latches = load_latches
        self.csr_latches = csr_latches      # configuration registers in latches (two-phase CSR writes always)
        self.mul_bits = mul_bits            # multiplier bits per step: 32 / mul_bits steps (alu.py, mem_unit.py)
        self.dsp_mul = dsp_mul              # FPGA builds: the product from the tool's multiplier, same steps (mem_unit.py)
        self.rf_ram = rf_ram                # FPGA builds: register file in LUT RAM or block RAM (regfile.py)

    def body(self):
        fd, fc, fb, fa = fields(self.w0)

        # ---- execute-stage state machine
        class ExState(Enum):
            exec = 0
            mem = 1
            mul = 2
            woi = 3
            csrw = 4        # a CSR write's access cycle (the instruction stays at the head of the queue)
        fsm = EnFSM()
        fsm.reset_value <<= ExState.exec
        fsm.default_state <<= ExState.exec
        state = Wire()
        state <<= fsm.state
        in_exec = state == ExState.exec
        in_mem = state == ExState.mem
        in_mul = state == ExState.mul
        in_woi = state == ExState.woi
        in_csrw = state == ExState.csrw

        # ---- decode
        dc = Decode(has_multiply=self.has_multiply, has_shift=self.has_shift)
        dc.w0 <<= self.w0
        dc.w1 <<= self.w1
        dc.w2 <<= self.w2
        dc.av0 <<= self.av0
        dc.av1 <<= self.av1
        dc.av2 <<= self.av2
        dc.count <<= self.count
        d = dc.dec

        # ---- register file
        rf = RegFile(latches=self.rf_latches, ram=self.rf_ram)
        rf.ra_addr <<= d.ra_addr
        # with configuration latches the reset writes them through the CSR write data ($rB): index 15 reads 0
        rf.rb_addr <<= Select(self.rst, d.rb_addr, 15) if self.csr_latches else d.rb_addr
        ra = rf.ra_data
        rb = rf.rb_data

        # ---- units
        mem = MemUnit(clock_gating=self.clock_gating, load_latches=self.load_latches, mul_bits=self.mul_bits,
                      dsp_mul=self.dsp_mul)
        alu = Alu(has_shift=self.has_shift, mul_bits=self.mul_bits, dsp_mul=self.dsp_mul)
        alu.w0 <<= self.w0
        alu.dec <<= d
        alu.ra <<= ra
        alu.rb <<= rb
        alu.in_mul <<= in_mul
        alu.mul_acc <<= mem.maddr
        alu.mul_y <<= mem.mdata
        sum33 = alu.sum
        sum = sum33[31:0]

        bc = BranchCond()
        bc.w0 <<= self.w0
        bc.ra <<= ra
        bc.rb <<= rb
        bc.sum <<= sum33
        bc.is_bit <<= d.is_bit
        bc.is_zcmp <<= d.is_zcmp
        taken = bc.taken

        pcu = PcUnit()
        pc = pcu.pc
        task_mode = pcu.task_mode
        csr = CsrUnit(has_multiply=self.has_multiply, has_shift=self.has_shift, clock_gating=self.clock_gating,
                      latches=self.csr_latches)

        # ---- what the instruction at the head does this cycle
        start = in_exec & (self.count != 0)
        ready = start & d.have
        int_take = in_exec & task_mode & self.int_req
        av_exc = start & (self.av0 | (d.have & d.av_inst))
        unk_exc = ready & ~av_exc & ~d.known
        go = ready & ~av_exc & d.known & ~int_take      # the decoded instruction proceeds
        swi_exc = go & d.is_swi
        mem_fault = mem.mem_fault
        exc = Wire(logic)
        exc <<= int_take | av_exc | unk_exc | swi_exc | mem_fault
        exc_cause = Wire(Unsigned(7))
        exc_cause <<= SelectFirst(
            int_take, EXC_HWI,
            mem_fault, Select(mem.unaligned, EXC_MEM_AV, EXC_UNALIGNED),
            av_exc, EXC_INST_AV,
            unk_exc, EXC_UNKNOWN,
            default_port=concat("4'b0100", fd[2:0]))      # swi n: 0x20 + n
        exc_addr = SelectFirst(
            int_take, pc,
            mem_fault, mem.maddr,
            av_exc, (pc + d.av_ofs)[31:0],
            default_port=pc)

        single = Wire(logic)
        # CSR writes are two-phase (as an APB access): the decode cycle (setup), then csrw (access), in which the
        # write strobes come from the state register and the address of the held instruction, early in the cycle,
        # so that configuration latches can be opened by them (cells.ClockEnable.cfg_latch)
        single <<= go & ~d.multi & ~d.is_csr_wr
        to_csrw = go & d.is_csr_wr
        to_mem = go & d.is_mem
        to_mul = go & d.is_mul
        to_woi = go & d.is_woi
        fsm.add_transition(ExState.exec, to_mem, ExState.mem)
        fsm.add_transition(ExState.exec, to_mul, ExState.mul)
        fsm.add_transition(ExState.exec, to_woi, ExState.woi)
        fsm.add_transition(ExState.mem, mem_fault | mem.sc_fail | mem.store_done | mem.load_done, ExState.exec)
        fsm.add_transition(ExState.mul, mem.mul_done, ExState.exec)
        fsm.add_transition(ExState.woi, self.int_req, ExState.exec)
        fsm.add_transition(ExState.exec, to_csrw, ExState.csrw)
        fsm.add_transition(ExState.csrw, 1, ExState.exec)

        stm_go = single & d.is_stm & ~task_mode
        mode_change = exc | stm_go

        # ---- memory unit and multiplier
        mem.w0 <<= self.w0
        mem.dec <<= d
        mem.to_mem <<= to_mem
        mem.to_mul <<= to_mul
        mem.in_mem <<= in_mem
        mem.in_mul <<= in_mul
        mem.sum <<= sum
        mem.rb <<= rb
        mem.op_x <<= alu.op_x
        mem.op_y <<= alu.op_y
        mem.task_mode <<= task_mode
        mem.dmem_base <<= csr.dmem_base
        mem.dmem_limit <<= csr.dmem_limit
        mem.mode_change <<= mode_change
        self.bus_req <<= mem.bus_req
        mem.bus_rsp <<= self.bus_rsp
        self.hold <<= in_mem

        # ---- completion and register write
        woi_done = in_woi & self.int_req
        done = single | (in_mem & (mem.store_done | mem.load_done | mem.sc_fail)) | mem.mul_done | woi_done | in_csrw
        complete = done & ~exc
        self.pop <<= Select(complete, 0, d.words)

        wr_ind = mem.load_done & d.is_ind
        sc_end = mem.sc_end
        wr_en = Wire(logic)
        wr_addr = Wire(RegAddr)
        wr_data = Wire(Data)
        call_e = single & d.is_call_e
        wr_en <<= ~exc & ((single & d.writes_reg) | (mem.load_done & ~d.is_ind) | (wr_ind & (fd[1:0] == 0)) |
                          sc_end | mem.mul_done)
        wr_addr <<= SelectFirst(
            call_e, 14,
            single, fd,
            wr_ind, 14,
            default_port=fd)
        single_val = SelectFirst(
            d.is_ldi, d.e,
            d.is_tiny, alu.ones_a,
            d.is_link, pcu.pc_rel,
            d.is_neg, (0 - ra)[31:0],
            d.is_not, (~ra)[31:0],
            d.is_bse, sext(ra, 8),
            d.is_wse, sext(ra, 16),
            d.is_reg_from_pc, pc,
            d.is_reg_from_tpc, pcu.tpc,
            d.is_logic, alu.logic_res,
            d.is_addsub | d.is_tiny_add, sum,
            d.is_shift, alu.shift_res,
            d.is_csr_rd, csr.rdata,
            default_port=pcu.pc_next)                          # call: $lr
        wr_data <<= SelectFirst(
            single, single_val,
            mem.mul_done, mem.mul_res,
            wr_ind, pcu.pc_next,
            sc_end, Select(mem.sc_fail, 0, 1),
            default_port=mem.load_val)
        rf.wr_en <<= wr_en
        rf.wr_addr <<= wr_addr
        rf.wr_data <<= wr_data

        # ---- PCs, mode, redirect
        s_jump = single & ((d.is_branch & taken) | d.is_pc_from_reg | (d.is_jmp_e & (fd != 3)) |
                           ((d.is_tpc_from_reg | (d.is_jmp_e & (fd == 3))) & task_mode))
        s_set_tpc = single & (d.is_tpc_from_reg | (d.is_jmp_e & (fd == 3)))
        ind_jump = wr_ind & ((fd[1:0] != 3) | task_mode)   # fd: 2 $pc, 3 $tpc, 4 call
        ind_set_tpc = wr_ind & (fd[1:0] == 3)
        pcu.w0 <<= self.w0
        pcu.w1 <<= self.w1
        pcu.words <<= d.words
        pcu.e <<= d.e
        pcu.rb <<= rb
        pcu.load_word <<= mem.load_word
        pcu.is_link <<= d.is_link
        pcu.is_jmp_e <<= d.is_jmp_e
        pcu.is_reg_target <<= d.is_pc_from_reg | d.is_tpc_from_reg
        pcu.s_jump <<= s_jump
        pcu.wr_ind <<= wr_ind
        pcu.set_tpc <<= s_set_tpc | ind_set_tpc
        pcu.exc <<= exc
        pcu.stm_go <<= stm_go
        pcu.advance <<= complete & ~stm_go
        jump = (s_jump | ind_jump) & ~exc
        self.redirect <<= exc | jump | stm_go
        self.redirect_addr <<= pcu.redirect_addr
        self.redirect_task_mode <<= ~exc & (task_mode | stm_go)

        # ---- CSRs
        csr.w1 <<= self.w1
        csr.task_mode <<= task_mode
        csr.wdata <<= rb
        csr.csr_rd <<= single & d.is_csr_rd
        csr.csr_wr <<= in_csrw                          # the access cycle of a CSR write
        csr.exc <<= exc
        csr.exc_cause <<= exc_cause
        csr.exc_addr <<= exc_addr
        csr.int_req <<= self.int_req
        csr.bus_cfg_rdata <<= self.bus_cfg_rdata
        self.bus_cfg_write <<= csr.bus_cfg_write
        self.bus_cfg_wdata <<= rb
        self.csr_ext <<= csr.ext
        self.pmem_base <<= csr.pmem_base
        self.pmem_limit <<= csr.pmem_limit

        # ---- retirement
        self.retire <<= complete | exc
        self.retire_pc <<= pc
        self.retire_exc <<= exc
        self.retire_wr <<= wr_en
        self.retire_wr_addr <<= wr_addr
        self.retire_wr_data <<= wr_data
