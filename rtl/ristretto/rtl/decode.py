"""
Ristretto's decoder (part of the execute stage): instruction length, immediate and instruction classes from the
fetch queue's window, following the patterns of brew_sim_insn (docs/cpu_espresso/spec.rst; '.' = anything but f), and the register
file's read addresses.
"""
try:
    from .rt_types import *
except ImportError:
    from rt_types import *


def sext(v, bits):
    """Sign-extend the low 'bits' bits of v to 32 bits."""
    return concat(Select(v[bits - 1], Unsigned(32 - bits)(0), Unsigned(32 - bits)((1 << (32 - bits)) - 1)), v[bits - 1:0])

def zext(v, bits):
    return concat(Unsigned(32 - bits)(0), v[bits - 1:0])

def fields(w0):
    """The four 4-bit fields of the first instruction word: D, C, B, A (bits 15..12 .. 3..0)."""
    return w0[15:12], w0[11:8], w0[7:4], w0[3:0]


class DecodeIf(Interface):
    """The decoded instruction at the head of the queue."""
    words = Unsigned(2)          # length in 16-bit words
    e = Data                     # immediate (16 bits sign-extended, or 32)
    have = logic                 # all its words are in the queue
    av_inst = logic              # one of its words was fetched with an access violation
    av_ofs = Unsigned(3)         # byte offset of the first AV word
    known = logic                # a valid instruction
    ra_addr = RegAddr
    rb_addr = RegAddr
    # instruction classes
    is_swi = logic
    is_stm = logic
    is_woi = logic
    is_pc_from_reg = logic
    is_tpc_from_reg = logic
    is_reg_from_pc = logic
    is_reg_from_tpc = logic
    is_ldi = logic               # $rD <- E (16 or 32 bits)
    is_tiny = logic
    is_link = logic
    is_neg = logic
    is_not = logic
    is_bse = logic
    is_wse = logic
    is_jmp_e = logic             # D: 2 $pc <- E, 3 $tpc <- E, 4 call E
    is_call_e = logic
    is_csr_rd = logic
    is_csr_wr = logic
    is_logic = logic
    is_addsub = logic
    is_shift = logic
    is_mul = logic
    is_tiny_add = logic
    is_tiny_ld = logic
    is_tiny_st = logic
    is_ld = logic
    is_st = logic
    is_ind = logic               # $pc / $tpc <- mem32, call mem32
    is_mem = logic               # anything the memory unit executes
    is_bit = logic
    is_zcmp = logic
    is_cmp = logic
    is_branch = logic
    multi = logic                # needs more than the decode cycle (or raises an exception: swi)
    writes_reg = logic           # a single-cycle instruction that writes a register
    # memory access
    msize = Unsigned(2)          # 0: 8, 1: 16, 2: 32 bits
    ld_signed = logic
    is_store = logic
    is_sc = logic
    is_ll = logic


class Decode(GenericModule):
    w0 = Input(Half)
    w1 = Input(Half)
    w2 = Input(Half)
    av0 = Input(logic)
    av1 = Input(logic)
    av2 = Input(logic)
    count = Input(Unsigned(4))
    dec = Output(DecodeIf)

    def construct(self, has_multiply: bool = True, has_shift: bool = True):
        self.has_multiply = has_multiply
        self.has_shift = has_shift

    def body(self):
        w0, w1, w2 = self.w0, self.w1, self.w2
        fd, fc, fb, fa = fields(w0)
        d_f, c_f, b_f, a_f = fd == 0xf, fc == 0xf, fb == 0xf, fa == 0xf
        o = self.dec

        # ---- instruction length and immediate
        needs_e = d_f | (c_f & (~b_f | a_f)) | ((fc == 0xe) & a_f) | ((fc < 0xc) & (b_f | a_f))
        e32 = needs_e & ~d_f & a_f
        words = Wire(Unsigned(2))
        words <<= Select(needs_e, 1, Select(e32, 2, 3))
        o.words <<= words
        o.e <<= Select(e32, sext(w1, 16), concat(w2, w1))
        o.have <<= self.count >= words
        o.av_inst <<= self.av0 | ((words != 1) & self.av1) | ((words == 3) & self.av2)
        o.av_ofs <<= Select(self.av0, Select(self.av1, 4, 2), 0)

        # ---- instruction classes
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
        is_jmp_e = is_jmp_e32 | is_jmp_e16
        is_call_e = is_jmp_e & (fd == 4)

        bin_form_ok = ~(a_f & b_f)
        is_logic = alu & (fc >= 1) & (fc <= 3) & bin_form_ok
        is_addsub = alu & ((fc == 4) | (fc == 5)) & bin_form_ok
        is_shift = alu & (fc >= 6) & (fc <= 8) & bin_form_ok & (1 if self.has_shift else 0)
        is_mul = alu & (fc == 9) & bin_form_ok & (1 if self.has_multiply else 0)
        is_tiny_add = alu & (fc == 0xb) & ~b_f & ~a_f

        is_tiny_st = ~d_f & (fc == 0xc)
        is_tiny_ld = ~d_f & (fc == 0xd)
        lsg = ~d_f & ((fc == 0xe) | (fc == 0xf)) & (fb >= 4) & ~((fc == 0xe) & a_f)
        mem_op = fb                        # 4 ld8 5 ld16 6 ld32 7 memll 8 st8 9 st16 a st32 b memsc c sld8 d sld16 e indirect
        is_ld = lsg & ((fb == 4) | (fb == 5) | (fb == 6) | (fb == 7) | (fb == 0xc) | (fb == 0xd))
        is_st = lsg & ((fb == 8) | (fb == 9) | (fb == 0xa) | (fb == 0xb))
        is_inv = lsg & (fb == 0xe) & (fd == 1)
        is_ind = lsg & (fb == 0xe) & ((fd == 2) | (fd == 3) | (fd == 4))
        is_mem = is_ld | is_st | is_tiny_ld | is_tiny_st | is_ind

        br = d_f & ~c_f
        is_bit = br & (b_f ^ a_f)
        is_zcmp = br & (fc == 0) & ~b_f & ~a_f & (fb != 6) & (fb != 7) & (fb != 0xe)
        is_cmp = br & (fc != 0) & ~b_f & ~a_f & (fc != 7) & (fc != 8)
        is_branch = is_bit | is_zcmp | is_cmp

        # top-of-function unknowns of brew_sim_insn that the groups above don't already exclude
        ext_unknown = (d_f & b_f & a_f) | (d_f & c_f & a_f) | (c_f & b_f & a_f) | \
                      (b_f & a_f & (fc != 0xc) & (fc != 0xd)) | (~d_f & (fc == 0xe) & a_f)
        o.known <<= (is_swi | is_stm | is_woi | is_pflush | is_fence | is_pc_from_reg | is_tpc_from_reg |
                     is_reg_from_pc | is_reg_from_tpc | is_ldi32 | is_tiny | is_link | is_neg | is_not | is_bse |
                     is_wse | is_jmp_e | is_ldi16 | is_csr_rd | is_csr_wr | is_logic | is_addsub | is_shift | is_mul |
                     is_tiny_add | is_tiny_st | is_tiny_ld | is_ld | is_st | is_inv | is_ind | is_branch) & ~ext_unknown

        # ---- register file read addresses
        tiny_base = concat("3'b110", fa[0])                       # $fp (12) or $sp (13)
        reads_d = is_st | is_tiny_st | is_csr_wr | is_pc_from_reg | is_tpc_from_reg
        o.ra_addr <<= Select(is_tiny_st | is_tiny_ld, fa, tiny_base)
        o.rb_addr <<= Select(reads_d, fb, fd)

        o.is_swi <<= is_swi
        o.is_stm <<= is_stm
        o.is_woi <<= is_woi
        o.is_pc_from_reg <<= is_pc_from_reg
        o.is_tpc_from_reg <<= is_tpc_from_reg
        o.is_reg_from_pc <<= is_reg_from_pc
        o.is_reg_from_tpc <<= is_reg_from_tpc
        o.is_ldi <<= is_ldi32 | is_ldi16
        o.is_tiny <<= is_tiny
        o.is_link <<= is_link
        o.is_neg <<= is_neg
        o.is_not <<= is_not
        o.is_bse <<= is_bse
        o.is_wse <<= is_wse
        o.is_jmp_e <<= is_jmp_e
        o.is_call_e <<= is_call_e
        o.is_csr_rd <<= is_csr_rd
        o.is_csr_wr <<= is_csr_wr
        o.is_logic <<= is_logic
        o.is_addsub <<= is_addsub
        o.is_shift <<= is_shift
        o.is_mul <<= is_mul
        o.is_tiny_add <<= is_tiny_add
        o.is_tiny_ld <<= is_tiny_ld
        o.is_tiny_st <<= is_tiny_st
        o.is_ld <<= is_ld
        o.is_st <<= is_st
        o.is_ind <<= is_ind
        o.is_mem <<= is_mem
        o.is_bit <<= is_bit
        o.is_zcmp <<= is_zcmp
        o.is_cmp <<= is_cmp
        o.is_branch <<= is_branch
        o.multi <<= is_swi | is_mem | is_mul | is_woi
        o.writes_reg <<= (is_ldi32 | is_ldi16 | is_tiny | is_link | is_neg | is_not | is_bse | is_wse |
                          is_reg_from_pc | is_reg_from_tpc | is_logic | is_addsub | is_shift | is_tiny_add |
                          is_csr_rd | is_call_e)

        # ---- memory access: sizes mem_op 4/8/c 8 bits, 5/9/d 16 bits, 6/7/a/b/e 32 bits; tiny loads and stores 32 bits
        o.msize <<= Select(is_tiny_ld | is_tiny_st, Select(mem_op[1:0] == 3, mem_op[1:0], 2), 2)
        o.ld_signed <<= is_ld & (mem_op[3:2] == 3)
        o.is_store <<= is_st | is_tiny_st
        o.is_sc <<= is_st & (mem_op == 0xb)
        o.is_ll <<= is_ld & (mem_op == 7)
