"""
Ristretto's ALU (part of the execute stage): operand selection, the logic operations, the shared adder (ALU add and
subtract, branch compares, memory addresses, multiply steps) and the shifter.
"""
try:
    from .rt_types import *
    from .decode import DecodeIf, sext, zext, fields
except ImportError:
    from rt_types import *
    from decode import DecodeIf, sext, zext, fields


class Adder(Module):
    """sum = x + y, or x - y (sub): one 32-bit adder with carry out (33 bits; for a subtraction bit 32 is the
    inverted borrow)."""
    x = Input(Data)
    y = Input(Data)
    sub = Input(logic)
    sum = Output(Unsigned(33))

    def body(self):
        self.sum <<= (self.x + Select(self.sub, self.y, (~self.y)[31:0]) + self.sub)[32:0]   # ~ of an Unsigned is -x-1 in Silicon: mask it


class Shifter(Module):
    """One right shifter with a fill bit; left shifts reverse the operand and the result."""
    x = Input(Data)
    amount = Input(Unsigned(5))
    left = Input(logic)
    arith = Input(logic)
    result = Output(Data)

    def body(self):
        def rev(v):
            return concat(*[v[i] for i in range(32)])
        v = Select(self.left, self.x, rev(self.x))
        fill = self.arith & self.x[31]
        for k in range(5):
            n = 1 << k
            fills = Select(fill, Unsigned(n)(0), Unsigned(n)((1 << n) - 1))
            v = Select(self.amount[k], v, concat(fills, v[31:n]))
        self.result <<= Select(self.left, v, rev(v))


class Alu(GenericModule):
    w0 = Input(Half)
    dec = Input(DecodeIf)
    ra = Input(Data)
    rb = Input(Data)
    in_mul = Input(logic)                # multiply step: acc = 2 acc + (y[31] ? x : 0)
    mul_acc = Input(Data)
    mul_y = Input(Data)

    op_y = Output(Data)
    ones_a = Output(Data)                # the A field as a 4-bit ones' complement immediate: -7 .. 7
    sum = Output(Unsigned(33))
    logic_res = Output(Data)
    shift_res = Output(Data)

    def construct(self, has_shift: bool = True):
        self.has_shift = has_shift

    def body(self):
        d = self.dec
        fd, fc, fb, fa = fields(self.w0)
        a_f = fa == 0xf
        ra, rb, e = self.ra, self.rb, d.e
        short_form = fb == 0xf
        imm_form = a_f

        ones_a = Wire(Data)
        ones_a <<= Select(fa[3], zext(fa, 4), (sext(fa, 4) + 1)[31:0])
        self.ones_a <<= ones_a
        shift_like = d.is_shift | d.is_mul
        op_x = Wire(Data)
        op_y = Wire(Data)
        op_x <<= SelectFirst(
            short_form & ~shift_like, e,
            short_form, ra,
            imm_form, e,
            d.is_tiny_add, rb,
            default_port=ra)
        op_y <<= SelectFirst(
            short_form & ~shift_like, ra,
            short_form, e,
            d.is_tiny_add, ones_a,
            default_port=rb)
        self.op_y <<= op_y
        self.logic_res <<= Select(fc[1:0], 0, op_x ^ op_y, op_x | op_y, op_x & op_y)

        tiny_mem = d.is_tiny_ld | d.is_tiny_st
        mem_base = Select(tiny_mem, Select(a_f, ra, 0), ra)
        tiny_ofs = concat(sext(self.w0[7:1], 7)[29:0], "2'b00")
        mem_ofs = Select(tiny_mem, Select(fc == 0xf, 0, e), tiny_ofs)
        adder = Adder()
        adder.x <<= SelectFirst(
            self.in_mul, concat(self.mul_acc[30:0], "1'b0"),
            d.is_mem, mem_base,
            d.is_cmp, rb,
            default_port=op_x)
        adder.y <<= SelectFirst(
            self.in_mul, Select(self.mul_y[31], 0, op_x),
            d.is_mem, mem_ofs,
            d.is_cmp, ra,
            default_port=op_y)
        adder.sub <<= ~self.in_mul & (d.is_cmp | (d.is_addsub & (fc == 5)))
        self.sum <<= adder.sum

        if self.has_shift:
            sh = Shifter()
            sh.x <<= op_x
            sh.amount <<= op_y[4:0]
            sh.left <<= fc == 6
            sh.arith <<= fc == 8
            self.shift_res <<= sh.result
        else:
            self.shift_res <<= 0
