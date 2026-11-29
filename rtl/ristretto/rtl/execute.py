"""
Ristretto's execute stage: decode, register read, execution and write-back in one cycle, straight out of the fetch
queue's window (see doc/design.md). Semantics follow the ISS (opcodes/brew-decode.c, brew_sim_insn; doc/spec.md).

States: EXEC (an instruction completes in the cycle it is decoded, unless it needs one of the others),
MEM (loads, stores, memll/memsc, memory-indirect jumps: address registered in EXEC, protection check and bus beats
here), MUL (iterative multiply, 1 bit per cycle, MSB first: the operands are re-read every cycle because the
instruction stays at the head of the queue), WOI (waits for an interrupt).

The instruction leaves the queue (pop) when it completes; a taken branch, a mode change or an exception redirects
fetch instead (the queue is flushed).
"""
try:
    from .rt_types import *
    from .regfile import RegFile
except ImportError:
    from rt_types import *
    from regfile import RegFile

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


def sext(v, bits):
    """Sign-extend the low 'bits' bits of v to 32 bits."""
    return concat(Select(v[bits - 1], Unsigned(32 - bits)(0), Unsigned(32 - bits)((1 << (32 - bits)) - 1)), v[bits - 1:0])

def zext(v, bits):
    return concat(Unsigned(32 - bits)(0), v[bits - 1:0])


class Execute(GenericModule):
    clk = ClkPort()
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

    def construct(self, has_multiply: bool = True, has_shift: bool = True, rf_latches: bool = True):
        self.has_multiply = has_multiply
        self.has_shift = has_shift
        self.rf_latches = rf_latches

    def body(self):
        w0, w1, w2 = self.w0, self.w1, self.w2
        fd, fc, fb, fa = w0[15:12], w0[11:8], w0[7:4], w0[3:0]
        d_f, c_f, b_f, a_f = fd == 0xf, fc == 0xf, fb == 0xf, fa == 0xf

        # ---- architectural state
        spc = Wire(Addr)
        tpc = Wire(Addr)
        task_mode = Wire(logic)
        ecause = Wire(Unsigned(7))
        eaddr = Wire(Addr)
        pmem_base = Wire(MemBase)
        pmem_limit = Wire(MemBase)
        dmem_base = Wire(MemBase)
        dmem_limit = Wire(MemBase)
        ll_valid = Wire(logic)
        ll_addr = Wire(Unsigned(30))
        self.pmem_base <<= pmem_base
        self.pmem_limit <<= pmem_limit
        pc = Select(task_mode, spc, tpc)

        # ---- execute-stage state machine
        class ExState(Enum):
            exec = 0
            mem = 1
            mul = 2
            woi = 3
        fsm = FSM()
        fsm.reset_value <<= ExState.exec
        fsm.default_state <<= ExState.exec
        state = Wire()
        state <<= fsm.state
        in_exec = state == ExState.exec
        in_mem = state == ExState.mem
        in_mul = state == ExState.mul
        in_woi = state == ExState.woi

        # ---- instruction length and immediate
        needs_e = d_f | (c_f & (~b_f | a_f)) | ((fc == 0xe) & a_f) | ((fc < 0xc) & (b_f | a_f))
        e32 = needs_e & ~d_f & a_f
        words = Wire(Unsigned(2))
        words <<= Select(needs_e, 1, Select(e32, 2, 3))
        e16 = sext(w1, 16)
        e = Wire(Data)
        e <<= Select(e32, e16, concat(w2, w1))
        have = self.count >= words
        av_inst = self.av0 | ((words != 1) & self.av1) | ((words == 3) & self.av2)
        av_ofs = Select(self.av0, Select(self.av1, 4, 2), 0)    # byte offset of the first AV word

        # ---- decode (patterns of brew_sim_insn; '.' = anything but f)
        alu = ~d_f & (fc < 0xc)
        c0 = alu & (fc == 0)
        lo12 = w0[11:0]
        is_swi = c0 & (lo12 == 0x000) & (fd < 8)
        is_stm = c0 & (lo12 == 0x000) & (fd == 8)
        is_woi = c0 & (lo12 == 0x000) & (fd == 9)
        is_pflush = c0 & (lo12 == 0x000) & (fd == 0xa)
        is_fence = c0 & (lo12 == 0x001)
        is_pc_from_reg = c0 & (lo12 == 0x002)
        is_tpc_from_reg = c0 & (lo12 == 0x003)
        is_reg_from_pc = c0 & (lo12 == 0x004)
        is_reg_from_tpc = c0 & (lo12 == 0x005)
        is_ldi32 = c0 & (lo12 == 0x00f)
        unary = c0 & ~a_f
        is_tiny = unary & (fb == 1)
        is_link = unary & (fb == 2)
        is_neg = unary & (fb == 3)
        is_not = unary & (fb == 4)
        is_bse = unary & (fb == 5)
        is_wse = unary & (fb == 6)
        is_jmp_e32 = c0 & (fb == 0xe) & a_f & ((fd == 2) | (fd == 3) | (fd == 4))
        is_ldi16 = c0 & b_f & (fa == 0)
        is_jmp_e16 = c0 & b_f & (fa == 0xe) & ((fd == 2) | (fd == 3) | (fd == 4))
        is_csr_rd = c0 & b_f & (fa == 8)
        is_csr_wr = c0 & b_f & (fa == 9)
        is_jmp_e = is_jmp_e32 | is_jmp_e16      # fd: 2 $pc <- E, 3 $tpc <- E, 4 call E

        bin_form_ok = ~(a_f & b_f)
        is_logic = alu & (fc >= 1) & (fc <= 3) & bin_form_ok
        is_addsub = alu & ((fc == 4) | (fc == 5)) & bin_form_ok
        is_shift = alu & (fc >= 6) & (fc <= 8) & bin_form_ok & (1 if self.has_shift else 0)
        is_mul = alu & (fc == 9) & bin_form_ok & (1 if self.has_multiply else 0)
        is_tiny_add = alu & (fc == 0xb) & ~b_f & ~a_f
        short_form = b_f
        imm_form = a_f

        is_tiny_st = ~d_f & (fc == 0xc)
        is_tiny_ld = ~d_f & (fc == 0xd)
        lsg = ~d_f & ((fc == 0xe) | (fc == 0xf)) & (fb >= 4) & ~((fc == 0xe) & a_f)
        mem_op = fb                        # 4 ld8 5 ld16 6 ld32 7 memll 8 st8 9 st16 a st32 b memsc c sld8 d sld16 e indirect
        is_ld = lsg & ((fb == 4) | (fb == 5) | (fb == 6) | (fb == 7) | (fb == 0xc) | (fb == 0xd))
        is_st = lsg & ((fb == 8) | (fb == 9) | (fb == 0xa) | (fb == 0xb))
        is_inv = lsg & (fb == 0xe) & (fd == 1)
        is_ind = lsg & (fb == 0xe) & ((fd == 2) | (fd == 3) | (fd == 4))   # $pc / $tpc <- mem32, call mem32

        br = d_f & ~c_f
        is_bit = br & (b_f ^ a_f)
        is_zcmp = br & (fc == 0) & ~b_f & ~a_f & (fb != 6) & (fb != 7) & (fb != 0xe)
        is_cmp = br & (fc != 0) & ~b_f & ~a_f & (fc != 7) & (fc != 8)
        is_branch = is_bit | is_zcmp | is_cmp

        # top-of-function unknowns of brew_sim_insn that the groups above don't already exclude
        ext_unknown = (d_f & b_f & a_f) | (d_f & c_f & a_f) | (c_f & b_f & a_f) | \
                      (b_f & a_f & (fc != 0xc) & (fc != 0xd)) | (~d_f & (fc == 0xe) & a_f)
        known = (is_swi | is_stm | is_woi | is_pflush | is_fence | is_pc_from_reg | is_tpc_from_reg | is_reg_from_pc |
                 is_reg_from_tpc | is_ldi32 | is_tiny | is_link | is_neg | is_not | is_bse | is_wse | is_jmp_e |
                 is_ldi16 | is_csr_rd | is_csr_wr | is_logic | is_addsub | is_shift | is_mul | is_tiny_add |
                 is_tiny_st | is_tiny_ld | is_ld | is_st | is_inv | is_ind | is_branch) & ~ext_unknown

        # ---- register file
        rf = RegFile(latches=self.rf_latches)
        tiny_base = concat("3'b110", fa[0])                       # $fp (12) or $sp (13)
        reads_d = is_st | is_tiny_st | is_csr_wr | is_pc_from_reg | is_tpc_from_reg
        rf.ra_addr <<= Select(is_tiny_st | is_tiny_ld, fa, tiny_base)
        rf.rb_addr <<= Select(reads_d, fb, fd)
        ra = rf.ra_data
        rb = rf.rb_data

        # ---- operands and ALU
        ones_a = Select(fa[3], zext(fa, 4), (sext(fa, 4) + 1)[31:0])  # 4-bit ones' complement: -7 .. 7
        shift_like = is_shift | is_mul
        op_x = Wire(Data)
        op_y = Wire(Data)
        op_x <<= SelectFirst(
            short_form & ~shift_like, e,
            short_form, ra,
            imm_form, e,
            is_tiny_add, rb,
            default_port=ra)
        op_y <<= SelectFirst(
            short_form & ~shift_like, ra,
            short_form, e,
            is_tiny_add, ones_a,
            default_port=rb)
        xor_res = op_x ^ op_y
        or_res = op_x | op_y
        and_res = op_x & op_y

        # one adder: ALU add/sub, branch compares (rB - rA), memory addresses (base + offset), multiply steps
        mul_acc = Wire(Data)
        mul_y = Wire(Data)
        add_x = Wire(Data)
        add_y = Wire(Data)
        add_sub = Wire(logic)
        mem_base = Select(is_tiny_ld | is_tiny_st, Select(a_f, ra, 0), ra)
        tiny_ofs = concat(sext(w0[7:1], 7)[29:0], "2'b00")
        mem_ofs = Select(is_tiny_ld | is_tiny_st, Select(fc == 0xf, 0, e), tiny_ofs)
        add_x <<= SelectFirst(
            in_mul, concat(mul_acc[30:0], "1'b0"),
            is_ld | is_st | is_ind | is_tiny_ld | is_tiny_st, mem_base,
            is_cmp, rb,
            default_port=op_x)
        add_y <<= SelectFirst(
            in_mul, Select(mul_y[31], 0, op_x),
            is_ld | is_st | is_ind | is_tiny_ld | is_tiny_st, mem_ofs,
            is_cmp, ra,
            default_port=op_y)
        add_sub <<= ~in_mul & (is_cmp | (is_addsub & (fc == 5)))
        sum33 = Wire(Unsigned(33))
        sum33 <<= (add_x + Select(add_sub, add_y, (~add_y)[31:0]) + add_sub)[32:0]   # ~ of an Unsigned is -x-1 in Silicon: mask it
        sum = sum33[31:0]

        # shifter: one right shifter with a fill bit; left shifts reverse the operand and the result
        if self.has_shift:
            amount = op_y[4:0]
            left = fc == 6
            arith = fc == 8
            def rev(v):
                return concat(*[v[i] for i in range(32)])
            sh_in = Select(left, op_x, rev(op_x))
            fill = arith & op_x[31]
            v = sh_in
            for k in range(5):
                n = 1 << k
                fills = Select(fill, Unsigned(n)(0), Unsigned(n)((1 << n) - 1))
                v = Select(amount[k], v, concat(fills, v[31:n]))
            shift_res = Select(left, v, rev(v))
        else:
            shift_res = 0

        # branch conditions
        zero_a = ra == 0
        neg_a = ra[31]
        eq = rb == ra
        borrow = ~sum33[32]                                        # rB < rA unsigned
        ovf = (rb[31] != ra[31]) & (sum[31] != rb[31])
        slt = sum[31] ^ ovf                                         # rB < rA signed
        zcond = Select(fb[2:0], zero_a, ~zero_a, neg_a, ~neg_a, ~neg_a & ~zero_a, neg_a | zero_a, 0, 0)
        ccode = Select(fc[3], fc[2:0], (fc - 8)[2:0])               # 1 == 2 != 3 slt 4 sge 5 ult 6 uge
        ccond = Select(ccode, 0, eq, ~eq, slt, ~slt, borrow, ~borrow, 0)
        bit_idx = Select(fc, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 14, 15, 16, 30, 31, 0)
        bit_src = Select(b_f, rb, ra)                                # f.f. tests $rA == 1, f..f tests $rB == 0
        bit_val = Select(bit_idx, *[bit_src[i] for i in range(32)])
        bcond = Select(b_f, ~bit_val, bit_val)
        taken = SelectFirst(is_bit, bcond, is_zcmp, zcond, default_port=ccond)
        br_ofs = concat(Select(w1[0], Unsigned(15)(0), Unsigned(15)(0x7fff)), w1[0], w1[15:1], "1'b0")
        pc_next = Wire(Addr)
        pc_next <<= (pc + concat(words, "1'b0"))[31:0]
        pc_rel = Wire(Addr)
        pc_rel <<= (pc + Select(is_link, br_ofs, concat("27'b0", fa, "1'b0")))[31:0]

        # ---- CSRs
        csr_addr = Wire(CsrAddr)
        csr_addr <<= w1 | Select(task_mode, 0, 0x8000)
        def page(v):
            return concat("4'b0", v, "10'b0")
        csr_ext_claimed = self.csr_ext.claimed
        csr_rdata = SelectFirst(
            csr_addr == CSR_ECAUSE, zext(ecause, 7),
            csr_addr == CSR_EADDR, eaddr,
            csr_addr == CSR_PMEM_BASE, page(pmem_base),
            csr_addr == CSR_PMEM_LIMIT, page(pmem_limit),
            csr_addr == CSR_DMEM_BASE, page(dmem_base),
            csr_addr == CSR_DMEM_LIMIT, page(dmem_limit),
            csr_addr == CSR_BUS_IF_CFG, self.bus_cfg_rdata,
            csr_addr == CSR_MACH_ARCH, 0,
            csr_addr == CSR_CAPABILITY, (2 if self.has_multiply else 0) | (4 if self.has_shift else 0),
            csr_ext_claimed, self.csr_ext.rdata,
            default_port=0)

        # ---- memory unit
        maddr = Wire(Addr)        # logical address (MEM), multiply accumulator (MUL)
        mdata = Wire(Data)        # store data / first half of a 32-bit load (MEM), multiplier (MUL)
        mbeat = Wire(Unsigned(2)) # request beats accepted
        mrsp = Wire(logic)        # responses received
        size_r = Wire(Unsigned(2))    # 0: 8, 1: 16, 2: 32 bits
        sign_r = Wire(logic)
        is_store_r = Wire(logic)
        is_sc_r = Wire(logic)
        is_ll_r = Wire(logic)
        is_ind_r = Wire(logic)
        ind_kind = Wire(Unsigned(2))  # fd[1:0]: 2 $pc <- mem32, 3 $tpc <- mem32, 0 call mem32
        rd_r = Wire(RegAddr)
        pc_next_r = Wire(Addr)
        # sizes: mem_op 4/8/c 8 bits, 5/9/d 16 bits, 6/7/a/b/e 32 bits; tiny loads and stores 32 bits
        msize = Select(is_tiny_ld | is_tiny_st, Select(mem_op[1:0] == 3, mem_op[1:0], 2), 2)
        unaligned = Select(size_r, 0, maddr[0], maddr[1] | maddr[0], 0)
        mpage = maddr[27:10]
        mem_av = task_mode & (mpage > dmem_limit)
        phys = Select(task_mode, maddr, concat(maddr[31:28], (mpage + dmem_base)[17:0], maddr[9:0]))
        sc_ok = ll_valid & (ll_addr == maddr[31:2])
        mem_fault = in_mem & (unaligned | mem_av)
        sc_fail = in_mem & is_sc_r & ~sc_ok & ~mem_fault
        last_beat = Select(size_r == 2, 0, 1)
        self.bus_req.valid <<= in_mem & ~mem_fault & ~sc_fail & (mbeat <= last_beat)
        self.bus_req.addr <<= (phys[31:1] + mbeat[0])[30:0]
        self.bus_req.read_not_write <<= ~is_store_r
        self.bus_req.byte_en <<= Select(size_r == 0, 3, Select(maddr[0], 1, 2))
        self.bus_req.data <<= Select(mbeat[0], mdata[15:0], mdata[31:16])
        accept = self.bus_req.valid & self.bus_req.ready
        store_done = in_mem & is_store_r & accept & (mbeat == last_beat)
        load_done = in_mem & ~is_store_r & self.bus_rsp.valid & (mrsp == last_beat)
        # the bus returns a byte read in the low byte of its response
        rsp = self.bus_rsp.data
        load_word = concat(rsp, mdata[15:0])
        load_val = Select(size_r,
                          Select(sign_r, zext(rsp, 8), sext(rsp, 8)),
                          Select(sign_r, zext(rsp, 16), sext(rsp, 16)),
                          load_word,
                          load_word)
        self.hold <<= in_mem

        # ---- multiply: MSB first, acc = 2 acc + (y[31] ? x : 0), y <<= 1, 32 steps
        mul_cnt = Wire(Unsigned(5))
        mul_done = in_mul & (mul_cnt == 31)

        # ---- what the instruction at the head does this cycle
        start = in_exec & (self.count != 0)
        ready = start & have
        int_take = in_exec & task_mode & self.int_req
        av_exc = start & (self.av0 | (have & av_inst))
        unk_exc = ready & ~av_exc & ~known
        go = ready & ~av_exc & known & ~int_take      # the decoded instruction proceeds
        swi_exc = go & is_swi
        exc = int_take | av_exc | unk_exc | swi_exc | mem_fault
        exc_cause = Wire(Unsigned(7))
        exc_cause <<= SelectFirst(
            int_take, EXC_HWI,
            mem_fault, Select(unaligned, EXC_MEM_AV, EXC_UNALIGNED),
            av_exc, EXC_INST_AV,
            unk_exc, EXC_UNKNOWN,
            default_port=concat("4'b0100", fd[2:0]))      # swi n: 0x20 + n
        exc_addr = SelectFirst(
            int_take, pc,
            mem_fault, maddr,
            av_exc, (pc + av_ofs)[31:0],
            default_port=pc)

        single = go & ~(is_swi | is_ld | is_st | is_tiny_ld | is_tiny_st | is_ind | is_mul | is_woi)
        to_mem = go & (is_ld | is_st | is_tiny_ld | is_tiny_st | is_ind)
        to_mul = go & is_mul
        to_woi = go & is_woi
        fsm.add_transition(ExState.exec, to_mem, ExState.mem)
        fsm.add_transition(ExState.exec, to_mul, ExState.mul)
        fsm.add_transition(ExState.exec, to_woi, ExState.woi)
        fsm.add_transition(ExState.mem, mem_fault | sc_fail | store_done | load_done, ExState.exec)
        fsm.add_transition(ExState.mul, mul_done, ExState.exec)
        fsm.add_transition(ExState.woi, self.int_req, ExState.exec)

        # memory unit and multiplier registers
        maddr <<= Reg(SelectFirst(to_mem, sum, to_mul, 0, in_mul, sum, default_port=maddr))
        mdata <<= Reg(SelectFirst(
            to_mem, rb,
            to_mul, op_y,
            in_mul, concat(mdata[30:0], "1'b0"),
            in_mem & self.bus_rsp.valid, concat(mdata[31:16], rsp),
            default_port=mdata))
        mul_acc <<= maddr
        mul_y <<= mdata
        mul_cnt <<= Reg(Select(in_mul, 0, (mul_cnt + 1)[4:0]))
        mbeat <<= Reg(Select(to_mem, Select(in_mem, 0, (mbeat + accept)[1:0]), 0))
        mrsp <<= Reg(Select(to_mem, Select(in_mem & self.bus_rsp.valid, mrsp, 1), 0))
        size_r <<= Reg(msize, clock_en=to_mem)
        sign_r <<= Reg(is_ld & (mem_op[3:2] == 3), clock_en=to_mem)
        is_store_r <<= Reg(is_st | is_tiny_st, clock_en=to_mem)
        is_sc_r <<= Reg(is_st & (mem_op == 0xb), clock_en=to_mem)
        is_ll_r <<= Reg(is_ld & (mem_op == 7), clock_en=to_mem)
        is_ind_r <<= Reg(is_ind, clock_en=to_mem)
        ind_kind <<= Reg(fd[1:0], clock_en=to_mem)
        rd_r <<= Reg(fd, clock_en=to_mem | to_mul)
        pc_next_r <<= Reg(pc_next, clock_en=to_mem)

        # ---- completion and register write
        woi_done = in_woi & self.int_req
        done = single | (in_mem & (store_done | load_done | sc_fail)) | mul_done | woi_done
        complete = done & ~exc
        self.pop <<= Select(complete, 0, words)

        wr_ind = load_done & is_ind_r
        sc_end = in_mem & is_sc_r & (store_done | sc_fail)
        wr_en = Wire(logic)
        wr_addr = Wire(RegAddr)
        wr_data = Wire(Data)
        call_e = single & is_jmp_e & (fd == 4)
        writes_single = single & (is_ldi32 | is_ldi16 | is_tiny | is_link | is_neg | is_not | is_bse | is_wse |
                                  is_reg_from_pc | is_reg_from_tpc | is_logic | is_addsub | is_shift | is_tiny_add |
                                  is_csr_rd | call_e)
        wr_en <<= ~exc & (writes_single | (load_done & ~is_ind_r) | (wr_ind & (ind_kind == 0)) | sc_end | mul_done)
        wr_addr <<= SelectFirst(
            call_e, 14,
            single, fd,
            wr_ind, 14,
            default_port=rd_r)
        single_val = SelectFirst(
            is_ldi32 | is_ldi16, e,
            is_tiny, ones_a,
            is_link, pc_rel,
            is_neg, (0 - ra)[31:0],
            is_not, (~ra)[31:0],
            is_bse, sext(ra, 8),
            is_wse, sext(ra, 16),
            is_reg_from_pc, pc,
            is_reg_from_tpc, tpc,
            is_logic, Select(fc[1:0], 0, xor_res, or_res, and_res),
            is_addsub | is_tiny_add, sum,
            is_shift, shift_res,
            is_csr_rd, csr_rdata,
            default_port=pc_next)                              # call: $lr
        wr_data <<= SelectFirst(
            single, single_val,
            mul_done, sum,
            wr_ind, pc_next_r,
            sc_end, Select(sc_fail, 0, 1),
            default_port=load_val)
        rf.wr_en <<= wr_en
        rf.wr_addr <<= wr_addr
        rf.wr_data <<= wr_data

        # ---- PCs, mode, redirect
        jmp_target = SelectFirst(
            is_jmp_e, e,
            is_pc_from_reg | is_tpc_from_reg, rb,
            default_port=pc_rel)                                # branches
        s_jump = single & ((is_branch & taken) | is_pc_from_reg | (is_jmp_e & (fd != 3)) |
                           ((is_tpc_from_reg | (is_jmp_e & (fd == 3))) & task_mode))
        s_set_tpc = single & (is_tpc_from_reg | (is_jmp_e & (fd == 3)))
        ind_jump = wr_ind & ((ind_kind != 3) | task_mode)
        ind_set_tpc = wr_ind & (ind_kind == 3)
        stm_go = single & is_stm & ~task_mode
        new_pc = Select(wr_ind, Select(s_jump, pc_next, jmp_target), load_word)
        advance = complete & ~(stm_go)

        # exceptions: TASK mode -> SCHEDULER at $spc; SCHEDULER mode -> restart at 0
        exc_to_sched = exc & task_mode
        exc_restart = exc & ~task_mode
        spc <<= Reg(SelectFirst(
            exc_restart, 0,
            stm_go, pc_next,
            advance & ~task_mode, new_pc,
            default_port=spc))
        tpc <<= Reg(SelectFirst(
            exc, tpc,
            advance & task_mode, new_pc,
            (s_set_tpc | ind_set_tpc) & ~task_mode, Select(ind_set_tpc, jmp_target, load_word),
            default_port=tpc))
        task_mode <<= Reg(SelectFirst(exc, 0, stm_go, 1, default_port=task_mode))
        jump = (s_jump | ind_jump) & ~exc
        self.redirect <<= exc | jump | stm_go
        self.redirect_addr <<= SelectFirst(
            exc_to_sched, spc,
            exc_restart, 0,
            stm_go, tpc,
            default_port=new_pc)
        self.redirect_task_mode <<= ~exc & (task_mode | stm_go)

        # ---- CSR writes, exception registers, load-lock
        csr_wr = single & is_csr_wr
        def csr_reg(addr, cur):
            return Reg(Select(csr_wr & (csr_addr == addr), cur, rb[27:10]))
        pmem_base <<= csr_reg(CSR_PMEM_BASE, pmem_base)
        pmem_limit <<= csr_reg(CSR_PMEM_LIMIT, pmem_limit)
        dmem_base <<= csr_reg(CSR_DMEM_BASE, dmem_base)
        dmem_limit <<= csr_reg(CSR_DMEM_LIMIT, dmem_limit)
        self.bus_cfg_write <<= csr_wr & (csr_addr == CSR_BUS_IF_CFG)
        self.bus_cfg_wdata <<= rb
        csr_rd_ecause = single & is_csr_rd & (csr_addr == CSR_ECAUSE)
        ecause <<= Reg(SelectFirst(
            exc, exc_cause,
            ~task_mode & self.int_req, EXC_HWI,
            csr_rd_ecause, 0,
            default_port=ecause))
        eaddr <<= Reg(Select(exc, eaddr, exc_addr))
        mode_change = exc | stm_go
        ll_valid <<= Reg(SelectFirst(
            mode_change, 0,
            in_mem & is_ll_r & load_done, 1,
            in_mem & is_sc_r & (store_done | sc_fail), 0,
            default_port=ll_valid))
        ll_addr <<= Reg(Select(in_mem & is_ll_r & load_done, ll_addr, maddr[31:2]))

        self.csr_ext.addr <<= csr_addr
        self.csr_ext.read <<= single & is_csr_rd
        self.csr_ext.write <<= csr_wr
        self.csr_ext.wdata <<= rb

        # ---- retirement
        self.retire <<= complete | exc
        self.retire_pc <<= pc
        self.retire_exc <<= exc
        self.retire_wr <<= wr_en
        self.retire_wr_addr <<= wr_addr
        self.retire_wr_data <<= wr_data
