"""
Ristretto's memory unit (part of the execute stage): the address and data registers, the alignment and TASK-mode
protection checks and translation, the bus beats of a load or store (32 bits = two 16-bit beats), load alignment and
sign extension, and the load-lock register of memll/memsc. The iterative multiplier uses the same address and data
registers (accumulator and multiplier) and its step counter is here too.
"""
try:
    from .rt_types import *
    from .decode import DecodeIf, sext, zext, fields
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from decode import DecodeIf, sext, zext, fields
    from cells import ClockEnable


class MemUnit(GenericModule):
    clk = ClkPort()
    rst = RstPort()

    w0 = Input(Half)
    dec = Input(DecodeIf)
    to_mem = Input(logic)                # the decoded instruction goes to the memory unit
    to_mul = Input(logic)                # ... to the multiplier
    in_mem = Input(logic)
    in_mul = Input(logic)
    sum = Input(Data)                    # address (to_mem), next accumulator (multiply steps)
    rb = Input(Data)                     # store data
    op_y = Input(Data)                   # multiplier
    pc_next = Input(Addr)                # return address of call mem32
    task_mode = Input(logic)
    dmem_base = Input(MemBase)
    dmem_limit = Input(MemBase)
    mode_change = Input(logic)           # clears the load lock

    bus_req = Output(BusRequestIf)
    bus_rsp = Input(BusResponseIf)

    maddr = Output(Addr)                 # logical address (MEM), multiply accumulator (MUL)
    mdata = Output(Data)                 # store data / first half of a 32-bit load (MEM), multiplier (MUL)
    mem_fault = Output(logic)
    unaligned = Output(logic)
    sc_fail = Output(logic)
    sc_end = Output(logic)               # memsc writes its result
    store_done = Output(logic)
    load_done = Output(logic)
    load_val = Output(Data)
    load_word = Output(Data)
    mul_done = Output(logic)
    is_ind_r = Output(logic)
    ind_kind = Output(Unsigned(2))       # fd[1:0]: 2 $pc <- mem32, 3 $tpc <- mem32, 0 call mem32
    rd_r = Output(RegAddr)
    pc_next_r = Output(Addr)

    def construct(self, clock_gating: bool = True):
        self.clock_gating = clock_gating

    def body(self):
        d = self.dec
        fd, fc, fb, fa = fields(self.w0)
        in_mem, in_mul, to_mem, to_mul = self.in_mem, self.in_mul, self.to_mem, self.to_mul
        maddr = Wire(Addr)
        mdata = Wire(Data)
        mbeat = Wire(Unsigned(2))     # request beats accepted
        mrsp = Wire(logic)            # responses received
        size_r = Wire(Unsigned(2))    # 0: 8, 1: 16, 2: 32 bits
        sign_r = Wire(logic)
        is_store_r = Wire(logic)
        is_sc_r = Wire(logic)
        is_ll_r = Wire(logic)
        ll_valid = Wire(logic)
        ll_addr = Wire(Unsigned(30))

        unaligned = Select(size_r, 0, maddr[0], maddr[1] | maddr[0], 0)
        mpage = maddr[27:10]
        mem_av = self.task_mode & (mpage > self.dmem_limit)
        phys = Select(self.task_mode, maddr, concat(maddr[31:28], (mpage + self.dmem_base)[17:0], maddr[9:0]))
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
        load_word = Wire(Data)
        load_word <<= concat(rsp, mdata[15:0])
        self.load_val <<= Select(size_r,
                                 Select(sign_r, zext(rsp, 8), sext(rsp, 8)),
                                 Select(sign_r, zext(rsp, 16), sext(rsp, 16)),
                                 load_word,
                                 load_word)

        # multiply: MSB first, acc = 2 acc + (y[31] ? x : 0), y <<= 1, 32 steps
        mul_cnt = Wire(Unsigned(5))
        self.mul_done <<= in_mul & (mul_cnt == 31)

        # Registers that hold their value unless loaded (cells.ClockEnable: clock-gated, no hold multiplexers, with
        # clock_gating; clock enables without).
        clk, rst, gating = self.clk, self.rst, self.clock_gating
        maddr <<= ClockEnable(clk, rst, to_mem | to_mul | in_mul, gating).reg(
            SelectFirst(to_mem, self.sum, to_mul, 0, default_port=self.sum))
        mdata <<= ClockEnable(clk, rst, to_mem | to_mul | in_mul | (in_mem & self.bus_rsp.valid), gating).reg(
            SelectFirst(
                to_mem, self.rb,
                to_mul, self.op_y,
                in_mul, concat(mdata[30:0], "1'b0"),
                default_port=concat(mdata[31:16], rsp)))                 # in_mem & bus_rsp.valid
        mul_cnt <<= Reg(Select(in_mul, 0, (mul_cnt + 1)[4:0]))
        mbeat <<= Reg(Select(to_mem, Select(in_mem, 0, (mbeat + accept)[1:0]), 0))
        mrsp <<= Reg(Select(to_mem, Select(in_mem & self.bus_rsp.valid, mrsp, 1), 0))
        start = ClockEnable(clk, rst, to_mem, gating)                # a memory instruction starts: one shared gate
        size_r <<= start.reg(d.msize)
        sign_r <<= start.reg(d.ld_signed)
        is_store_r <<= start.reg(d.is_store)
        is_sc_r <<= start.reg(d.is_sc)
        is_ll_r <<= start.reg(d.is_ll)
        self.is_ind_r <<= start.reg(d.is_ind)
        self.ind_kind <<= start.reg(fd[1:0])
        self.pc_next_r <<= start.reg(self.pc_next)
        self.rd_r <<= Reg(fd, clock_en=to_mem | to_mul)              # 4 bits: a gate would cost more than the muxes

        # load lock (memll / memsc)
        ll_valid <<= Reg(SelectFirst(
            self.mode_change, 0,
            in_mem & is_ll_r & load_done, 1,
            in_mem & is_sc_r & (store_done | sc_fail), 0,
            default_port=ll_valid))
        ll_addr <<= ClockEnable(clk, rst, in_mem & is_ll_r & load_done, gating).reg(maddr[31:2])

        self.maddr <<= maddr
        self.mdata <<= mdata
        self.mem_fault <<= mem_fault
        self.unaligned <<= unaligned
        self.sc_fail <<= sc_fail
        self.sc_end <<= in_mem & is_sc_r & (store_done | sc_fail)
        self.store_done <<= store_done
        self.load_done <<= load_done
        self.load_word <<= load_word
