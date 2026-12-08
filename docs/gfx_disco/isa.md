Disco as a GPU
===================

Let's say we wanted Disco to be a fully programmable GPU. What would the instruction-set look like?

I think the main data-type would be FP16 (IEEE half-float). This is:

```
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| S | EXPONENT (5 bits) |           FRACTION (10 bits)          |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
```

Whether we we can make 4-lane vectors out of these, is TBD, but I would like to say yes. We only support float formats: the 10-bit fractional part allows for exact representation of 10-bit integers, plenty for RGB triplets.

So, for now, let's assume the register set is 64-bits wide and to make it similar in silicon area to Brew, we only have 8 of them. These registers are $V0...$V7

We need special, scalar registers though, so we have the following:

$R0: all zer0
$R1: 16-bit - this can be $SP as well
$R2: 16-bit
$R3: 16-bit
$R4: 16-bit
$R5: 16-bit
$R6: 16-bit
$PC: 16-bit

The instruction-set is vectorized and 16-bit wide. This time around, I don't think I want variable instruction set, instead every instruction is 16-bit wide. Fixed. This potentially means literal pools.

Branches follow the TDM approach: skip the following instruction, if match, not otherwise.

Memory is 16-bit words, no byte-addressing; vectors also only 16-bit aligned. Addressable memory: 128kByte. This is not enough for large frame buffers, let alone texture memory and such. So, a special offset-register is used.

Addressing modes:

Instructions:

VLD  $Vx, [$Rx+imm] - vector load
VST  [$Rx+imm], $Vx - vector store
LEXT $Rx, $Vx, <lane> - lane extract
LDEP $Vx, $Rx, <lane> - lane deposit
VCMP $Rd, $V1, $V2 - element-wise vector compare (each element fills 4 bits: EQ, LT, GT, ZERO, the zero bit being $V1[i] == 0)
VADD
VSUB
VMUL
VRCP - reciprocal
VRSQ - 1/sqrt($Vs[i])
VMOV  $Vd, $Vs - vector move

LD   $Rx, [$Ry+imm] - scalar load
ST   [$Ry+imm], $Rx - scalar store
MOV  $Rd, $Rs - scalar move
MOVI $Rx, $Ry+imm - scalar move with address calculation
ADD
SUB
SL
SRL - logical shift
SRA - arithmetic shift
AND
OR
XOR
NOT
NEG
BEQ
BNE
BGT
BLT
BGE
BLE
BGTS
BLTS
BGES
BLES
LBASE - load base register
SBASE - store base register


special operations:
MCPY [$Rx], [$Ry], $Rz, OP - copy $Rz words from [$Ry] to [$Rx] using blending OP
CPT - compact vector into 8-bit RGB

Instruction encodings

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
|    INS    |            IMM            |    $Rx    |   $Qx     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
VLD/VST/LD/ST/MOVI (3 unused, 2 reused below)

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   1 |      INS      |   $Qd     |   $Q1     |   $Q2     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
VADD/VSUB/VMUL/ADD/SUB/SL/SRL/SRA/AND/OR/XOR/VCMP (4 unused, 2 reused below)

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   1 | 0   0   0   0 |INS| lane  |    $Rx    |   $Vx     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
LEXT/LDEP

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   1 | 0   0   0  1  |    INS    |   $Qd     |   $Qs     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
VRCP/VRSQ/VMOV/NOT/NEG/CPT (2 unused)

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   0 | 0   0   0 |      INS      |   $Qd     |   $Qs     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
BEQ/BNE/BGT/BLT/BGE/BLE/BGTS/BLTS/BGES/BLES (6 unused)

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   0 | 0   1 |   OP  |   $Qd     |   $Q1     |   $Q2     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
VCMP (OP has two bits: ADDS; ZERO-mask)

+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| 1   1   0 | 1   0 | 0   0   0   0   0   0   0 |OP |   $Rd     |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
LBASE/SBASE

MISSING: RGB to palette lookup; byte-oriented addressing (for pixel ops)


Claude rough area estimates:

    ┌────────────┬──────────────────────────────────────────────────────────┬───────────────┬───────────┬─────────────┐
    │    Unit    │                        Main parts                        │     Gate      │   Area    │ Transistors │
    │            │                                                          │  equivalents  │           │             │
    ├────────────┼──────────────────────────────────────────────────────────┼───────────────┼───────────┼─────────────┤
    │            │ exponent compare, swap, 14-bit alignment shifter with    │               │ ~1.5–2    │             │
    │ Adder      │ sticky, 13-bit add/subtract, leading-zero count,         │ ~1,000–1,400  │ mm²       │ ~5–7k       │
    │            │ normalize shifter, rounding, special cases               │               │           │             │
    ├────────────┼──────────────────────────────────────────────────────────┼───────────────┼───────────┼─────────────┤
    │            │ 11 × 11 partial-product array (121 ANDs, ~110 full       │               │ ~2–2.8    │             │
    │ Multiplier │ adders), final add, exponent add with bias, 1-bit        │ ~1,400–1,900  │ mm²       │ ~6–9k       │
    │            │ normalize, rounding, special cases                       │               │           │             │
    ├────────────┼──────────────────────────────────────────────────────────┼───────────────┼───────────┼─────────────┤
    │            │ the multiplier array, plus a ~35-bit addend alignment, a │               │ ~4.5–5.5  │             │
    │ Fused MAC  │  3:2 merge, a ~35-bit adder, leading-zero anticipation,  │ ~3,000–3,600  │ mm²       │ ~12–16k     │
    │            │ a ~35-bit normalize shifter, one rounding, special cases │               │           │             │
    └────────────┴──────────────────────────────────────────────────────────┴───────────────┴───────────┴─────────────┘

Timing-wise the FMA probably won't close at 8MHz.

So, with an FMA implementation, one could get the vector-unit done in about 64k transistors: roughly the size of the CPU. That ain't going to be spiffy. So, we would need to do vector ops split into two clock cycles and have the FMA only for two lanes. Even that might be tight. Still: since instruction fetch competes for bus cycles, having iterative instructions pays off