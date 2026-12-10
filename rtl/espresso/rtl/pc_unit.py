"""Espresso's program counters (part of the execute stage): $spc, $tpc and the mode, the next-instruction and
pc-relative adders, jump targets and the redirect towards fetch. The control (which of these happens) comes from
the execute stage."""
try:
    from .rt_types import *
    from .decode import fields
except ImportError:
    from rt_types import *
    from decode import fields


class PcUnit(Module):
    clk = ClkPort()
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking")
    rst = RstPort()

    w0 = Input(Half)
    w1 = Input(Half)
    words = Input(Unsigned(2))
    e = Input(Data)
    rb = Input(Data)
    load_word = Input(Data)              # memory-indirect jump target
    is_link = Input(logic)
    is_jmp_e = Input(logic)
    is_reg_target = Input(logic)         # $pc <- $rD, $tpc <- $rD
    s_jump = Input(logic)                # the single-cycle instruction jumps
    wr_ind = Input(logic)                # a memory-indirect jump completes
    set_tpc = Input(logic)               # $tpc <- target in SCHEDULER mode
    exc = Input(logic)
    stm_go = Input(logic)
    advance = Input(logic)               # the instruction completes (not stm)

    pc = Output(Addr)
    tpc = Output(Addr)
    task_mode = Output(logic)
    pc_next = Output(Addr)
    pc_rel = Output(Addr)
    redirect_addr = Output(Addr)

    def body(self):
        fd, fc, fb, fa = fields(self.w0)
        w1 = self.w1
        spc = Wire(Addr)
        tpc = Wire(Addr)
        task_mode = Wire(logic)
        pc = Wire(Addr)
        pc <<= Select(task_mode, spc, tpc)

        br_ofs = concat(Select(w1[0], Unsigned(15)(0), Unsigned(15)(0x7fff)), w1[0], w1[15:1], "1'b0")
        pc_next = Wire(Addr)
        pc_next <<= (pc + concat(self.words, "1'b0"))[31:0]
        pc_rel = Wire(Addr)
        pc_rel <<= (pc + Select(self.is_link, br_ofs, concat("27'b0", fa, "1'b0")))[31:0]
        jmp_target = SelectFirst(
            self.is_jmp_e, self.e,
            self.is_reg_target, self.rb,
            default_port=pc_rel)                                # branches
        # a memory-indirect jump takes the loaded word, except `$tpc <- mem32` in SCHEDULER mode, which only loads $tpc
        # (below) and continues with the next instruction
        ind_to_pc = self.wr_ind & ~(self.set_tpc & ~task_mode)
        new_pc = Select(ind_to_pc, Select(self.s_jump, pc_next, jmp_target), self.load_word)

        # exceptions: TASK mode -> SCHEDULER at $spc; SCHEDULER mode -> restart at 0
        exc = self.exc
        exc_to_sched = exc & task_mode
        exc_restart = exc & ~task_mode
        spc <<= Reg(SelectFirst(
            exc_restart, 0,
            self.stm_go, pc_next,
            self.advance & ~task_mode, new_pc,
            default_port=spc))
        tpc <<= Reg(SelectFirst(
            exc, tpc,
            self.advance & task_mode, new_pc,
            self.set_tpc & ~task_mode, Select(self.wr_ind, jmp_target, self.load_word),
            default_port=tpc))
        task_mode <<= Reg(SelectFirst(exc, 0, self.stm_go, 1, default_port=task_mode))
        self.redirect_addr <<= SelectFirst(
            exc_to_sched, spc,
            exc_restart, 0,
            self.stm_go, tpc,
            default_port=new_pc)

        self.pc <<= pc
        self.tpc <<= tpc
        self.task_mode <<= task_mode
        self.pc_next <<= pc_next
        self.pc_rel <<= pc_rel
