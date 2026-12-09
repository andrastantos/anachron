Tried and not kept
==================

**Tri-state multiplexers** (2026-12-01). The wide multiplexers as tri-state buses: every source bit drives a shared
wire through pdk_15's custom tri-state inverter :code:`ivt1v0x05` (4 transistors, 4 tracks; kept in pdk_15), the selects
one-hot. The code is in :code:`rtl/ristretto/doc/experiments/tristate-muxes.diff.txt` (applies to the tree it was reverted to, anachron
:code:`2024330`; :code:`git apply`): :code:`cells.TriBus` (n sources × w bits, optional groups joined by a NAND), a :code:`tristate`
parameter (9th CLI argument), the register file's read ports, the fetch window, and the bus wire load in
:code:`scripts/ristretto.sdc`.

- Where: the register file's two read ports (16 sources × 32 bits; as two half buses of 8 registers plus an idle
  constant-0 driver each, joined by a NAND per bit, index 15 = both idle) and the fetch window (3 × 8 sources × 17
  bits). Not the write-back multiplexer (on the critical path, priority selection to rebuild as one-hot) or the CSR
  read multiplexer (narrow, uneven sources: ~0.1 mm² at best).
- Area: core 21.68 → 20.70 mm², 68,687 → 64,920 transistors typical; 22.26 → 21.35 mm², 69,843 → 65,855 slow (1,560
  tri-state cells). Per module: register file 6.36 → 4.67 mm²; the fetch window 0.32 mm² in the flat synthesis (0.05
  per module).
- Timing (setup slack at flip-flops, 125 ns): typical improved slightly (large wire load +29.7 → +30.9 ns), the slow
  corner didn't close: medium +23.5 → +3.4 ns, **large +15.0 → -7.2 ns**. Register file only: -2.9 ns (one 16-source
  bus per port) and -10.8 ns (two half buses); the spread is mapping noise. The path: fetch window -> decode ->
  register read bus (8-11 ns at the slow corner) -> the 32-bit adder, which ABC mapped as a ripple chain of
  minimum-size NOR/inverter pairs (~60 ns): it sees the logic after a black-box bus cell as a new, short path and
  doesn't speed it up. A structurally fast adder (carry-select) would be needed to keep the buses.
- Lessons: (1) synthesis can't see loads through black-box cells, so a bus's select drivers and its receiver must be
  explicit, sized cells (minimum-size select inverters and a receiver merged into the logic behind it gave a 26 ns
  bus); (2) a bus's load is mostly the other drivers' drains (24.5 fF each, now the cell's output capacitance in
  Liberty): a 16-source bus was 0.70 pF / 6.7 ns slow, a half bus 0.4 pF / 3.6 ns; (3) STA times a tri-state cell's
  disable arc as an arrival on the bus, so it must measure when the cell lets go, not a pull resistor's RC (the first
  characterization gave 13.6 ns); (4) the pdk_15 flow ignores ABC's delay target (no :code:`{D}` in its script; with one,
  the netlists didn't change either), so a tighter target is no remedy.
- Checked: each bus against the logic version gate by gate in iverilog (a model of the cell; random data and selects;
  never undriven or contended); the full test suite passed in both configurations with unchanged cycle counts.

**Multi-cycle shifter** (2026-12-03). A smaller shifter, run several times: :code:`shift_levels` = L, a bidirectional
shifter of L levels shifting by up to 2^L - 1 bits per pass, the first pass in the decode cycle (shifts by less than
2^L stay single-cycle), further passes in an execute state that keeps the partial result in the memory unit's data
register (as the multiplier does) with a 5-bit remaining count; a shift took ceil(amount / (2^L - 1)) cycles. The code
is in :code:`rtl/ristretto/doc/experiments/multicycle-shifter.diff.txt` (applies to anachron :code:`2cc65a3`: CLI arguments 13 :code:`shift_levels`,
14 :code:`shift_bidir`).

.. list-table::
   :header-rows: 1

   * - Shifter
     - Shifter mm²
     - ALU mm²
     - Core (per-module total)
     - Opt kernel cycles, geomean / total
     - Worst kernels
   * - 5 levels (kept: right shifter + bit reversal)
     - 1.03
     - 3.51
     - 30.67 mm², 93,820 transistors
     - -
     - -
   * - 5 levels, bidirectional
     - 1.27
     - 3.84
     - 31.00
     - 0
     - -
   * - 4 levels
     - 1.01
     - 3.65
     - 30.82 (+0.15)
     - +0.07% / +0.06%
     - int64 +0.7%
   * - 3 levels
     - 0.75
     - 3.41
     - 30.58 (-0.09)
     - +0.5% / +0.4%
     - int64 +2.3%, crc32_table +1.8%
   * - 2 levels
     - 0.52
     - 3.16
     - 30.32 (-0.35)
     - +4.5% / +2.5%
     - crc32_bitwise +19%, crc32_table +16%
   * - 1 level
     - 0.24
     - 2.75
     - 29.92 (-0.75)
     - +17% / +10%
     - crc32_bitwise +94%, crc32_table +62%

The loop's control (an input multiplexer on the shifter, the count register, an input on the data register) eats
most of the shifter's savings: only 2 or 1 level saves anything noticeable (1.2% or 2.6% of the core), at 4.5% or 17%
of performance. Per-module totals because the flat totals varied by up to ±0.5 mm² between runs (the bidirectional
5-level shifter, the same size as the kept one, came out +0.87 mm² there). A bidirectional shifter only pays at 3
levels or fewer; at 5 the right shifter with bit reversal is smaller. All variants passed the 48 random programs in
lockstep and the opt kernels, and met timing at both corners.
