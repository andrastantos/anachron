"""Ristretto's branch condition (part of the execute stage): bit tests, compares with zero, and register compares
(rB - rA from the shared adder)."""
try:
    from .rt_types import *
    from .decode import fields
except ImportError:
    from rt_types import *
    from decode import fields


class BranchCond(Module):
    w0 = Input(Half)
    ra = Input(Data)
    rb = Input(Data)
    sum = Input(Unsigned(33))            # rB - rA
    is_bit = Input(logic)
    is_zcmp = Input(logic)
    taken = Output(logic)

    def body(self):
        fd, fc, fb, fa = fields(self.w0)
        b_f = fb == 0xf
        ra, rb = self.ra, self.rb
        sum33 = self.sum
        s = sum33[31:0]
        zero_a = ra == 0
        neg_a = ra[31]
        eq = rb == ra
        borrow = ~sum33[32]                                        # rB < rA unsigned
        ovf = (rb[31] != ra[31]) & (s[31] != rb[31])
        slt = s[31] ^ ovf                                           # rB < rA signed
        zcond = Select(fb[2:0], zero_a, ~zero_a, neg_a, ~neg_a, ~neg_a & ~zero_a, neg_a | zero_a, 0, 0)
        ccode = Select(fc[3], fc[2:0], (fc - 8)[2:0])               # 1 == 2 != 3 slt 4 sge 5 ult 6 uge
        ccond = Select(ccode, 0, eq, ~eq, slt, ~slt, borrow, ~borrow, 0)
        bit_idx = Select(fc, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 14, 15, 16, 30, 31, 0)
        bit_src = Select(b_f, rb, ra)                                # f.f. tests $rA == 1, f..f tests $rB == 0
        bit_val = Select(bit_idx, *[bit_src[i] for i in range(32)])
        bcond = Select(b_f, ~bit_val, bit_val)
        self.taken <<= SelectFirst(self.is_bit, bcond, self.is_zcmp, zcond, default_port=ccond)
