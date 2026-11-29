#!/usr/bin/env python3
"""gen_random.py SEED [N] > prog.s: a random Brew program for lockstep testing against the ISS.

Layout: a jump at 0 (ROM, .reset) to code at 0x08000000 (DRAM; the test system has 128 KB there); a 4 KB data area at 0x08010000 ($r12 points at
its middle, filled with random words first so loads read defined values); $sp = 0x0801f000. The body is N random
blocks: ALU operations in every encoding (register, 32-bit and short immediates, tiny, unary, shifts, multiply),
loads and stores of every size and signedness at aligned addresses inside the data area, forward branches of every
kind, counted loops, $pc reads, CSR reads, memll/memsc. Registers $r0-$r11 and $r14 are data; $r12/$r13 stay
pointers. The program exits with code 0 through simctl (0x20200).
"""
import random, sys

seed = int(sys.argv[1])
nblocks = int(sys.argv[2]) if len(sys.argv) > 2 else 60
rnd = random.Random(seed)
DATA = ["$r%d" % i for i in range(12)] + ["$lr"]
out = []
labels = [0]

def emit(s):
    out.append("\t" + s)

def new_label():
    labels[0] += 1
    return "L%d" % labels[0]

def reg():
    return rnd.choice(DATA)

def const():
    return rnd.choice([0, 1, 2, 3, 7, -1, -2, -7, 100, -100, 1000, 0x7fff, -0x8000, 0x12345, -70000,
                       0x7fffffff, -0x80000000, rnd.randrange(-2**31, 2**31)])

def small():
    return rnd.choice([1, 2, 3, 4, 5, 6, 7, -1, -2, -3, -7, 0])

def alu():
    d, a, b = reg(), reg(), reg()
    k = rnd.random()
    ops = ["+", "-", "^", "|", "&", "<<", ">>", ">>>", "*"]
    if k < 0.3:
        emit("%s <- %s %s %s" % (d, a, rnd.choice(ops), b))
    elif k < 0.45:                                  # 32-bit immediate first: E op $rB
        emit("%s <- %d %s %s" % (d, const(), rnd.choice(ops[:5] + ["*"]), b))
    elif k < 0.55:                                  # short immediate: E op $rA (reg op E for shifts)
        op = rnd.choice(ops)
        if op in ("<<", ">>", ">>>"):
            emit("%s <- short %s %s %d" % (d, a, op, rnd.randrange(32)))
        else:
            emit("%s <- short %d %s %s" % (d, rnd.randrange(-0x8000, 0x8000), op, a))
    elif k < 0.62:
        emit("%s <- tiny %s + %d" % (d, a, small()))
    elif k < 0.67:
        emit("%s <- tiny %d" % (d, small()))
    elif k < 0.8:
        emit("%s <- %s%s" % (d, rnd.choice(["-", "~", "bse ", "wse "]), a))
    elif k < 0.88:
        emit("%s <- %d" % (d, const()))
    elif k < 0.92:
        emit("%s <- short %d" % (d, rnd.randrange(-0x8000, 0x8000)))
    elif k < 0.95:
        emit("%s <- $pc" % d)
    elif k < 0.97:
        emit("%s <- $tpc" % d)
    else:
        # gas takes the CSR address as a signed 16-bit offset: 0x8000 and 0x8001 are -32768 and -32767
        # not 0x200 (bus_if_cfg_reg): the ISS doesn't implement it
        emit("%s <- csr[%s]" % (d, rnd.choice(["-32768", "-32767", "0x80", "0x81"])))

def mem(in_loop=False):
    size = rnd.choice([8, 16, 32])
    ofs = rnd.randrange(-1024, 1024) & ~(size // 8 - 1)
    d = reg()
    k = rnd.random()
    if k < 0.5:
        kind = rnd.choice(["mem", "smem"]) if size < 32 else "mem"
        emit("%s <- %s%d[$r12 + %d]" % (d, kind, size, ofs))
    elif k < 0.9:
        emit("mem%d[$r12 + %d] <- %s" % (size, ofs, d))
    elif k < 0.95 and not in_loop:          # inside loops $sp ($r13) is the loop counter
        emit("%s <- mem32[$sp + %d]" % (d, rnd.randrange(-16, 16) * 4))
    elif not in_loop:
        emit("mem32[$sp + %d] <- %s" % (rnd.randrange(-16, 16) * 4, d))
    else:
        emit("mem32[$r12 + %d] <- %s" % (ofs & ~3, d))

def llsc():
    ofs = rnd.randrange(-256, 256) * 4
    d, v = reg(), reg()
    emit("$r13 <- $r12 + %d" % ofs)
    emit("%s <- memll32[$r13]" % d)
    if rnd.random() < 0.3:
        emit("$r13 <- tiny $r13 + 4")
    emit("memsc32[$r13] <- %s" % v)
    emit("$r13 <- 0x0801f000")

def branch():
    l = new_label()
    a, b = reg(), reg()
    k = rnd.random()
    if k < 0.4:
        cond = "%s%s %s %s" % (rnd.choice(["", "signed "]), a, rnd.choice(["==", "!=", "<", ">=", ">", "<="]), b)
    elif k < 0.7:
        cond = "%s %s 0" % (a, rnd.choice(["==", "!=", "<", ">=", ">", "<="]))
    else:
        cond = "%s[%d] == %d" % (a, rnd.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 14, 15, 16, 30, 31]), rnd.randrange(2))
    emit("if %s $pc <- %s" % (cond, l))
    for _ in range(rnd.randrange(1, 4)):
        alu()
    out.append(l + ":")

def loop():
    l = new_label()
    n = rnd.randrange(1, 5)
    emit("$r13 <- %d" % n)
    out.append(l + ":")
    for _ in range(rnd.randrange(1, 4)):
        rnd.choice([alu, alu, lambda: mem(True)])()
    emit("$r13 <- tiny $r13 - 1")
    emit("if $r13 != 0 $pc <- %s" % l)
    emit("$r13 <- 0x0801f000")

print("\t.section .reset,\"ax\"\n\t.global _start\n_start:\n\t$pc <- main\n\t.text\nmain:")
emit("$r12 <- 0x08010800")
emit("$r13 <- 0x0801f000")
for i in range(-512, 512, 1):
    if rnd.random() < 0.15:
        emit("$r0 <- %d" % rnd.randrange(-2**31, 2**31))
        emit("mem32[$r12 + %d] <- $r0" % (i * 4))
for r in DATA:
    emit("%s <- %d" % (r, const()))
for _ in range(nblocks):
    rnd.choice([alu, alu, alu, mem, mem, branch, branch, loop, llsc])()
emit("$r0 <- 0x20200")
emit("$r1 <- 0")
emit("mem8[$r0] <- $r1")
out.append("1:\t$pc <- 1b")
print("\n".join(out))
print("\t.section .note.GNU-stack,\"\",@progbits")
