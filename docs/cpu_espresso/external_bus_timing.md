# Bus cycle timing


The diagrams show each kind of bus cycle as the test system's simulation produced it (the strobes, address, write
data and `n_wait` from its pin log; read data drawn where it is sampled). `rtl/ristretto/doc/timing/extract.sh` regenerates them: it
builds the test system with its pin log, runs `rtl/ristretto/doc/timing/cycles.s` and `rtl/ristretto/tests/dma.s`, finds each example in the logs
(`rtl/ristretto/doc/timing/gen.py`) and renders the SVGs (`rtl/ristretto/doc/timing/render.sh`). `clk` is the pin clock: its rising edges
alternate between E0, where a core cycle starts, and E1, the middle; its falling edges are the quarter points Q1 and
Q3. The `cycle` row names the bus interface state of each core cycle. The timing names are those of the DRAM data
sheets, as the implementation's [bus interface](impl_bus.md) uses them; it gives the values the netlist allows. In core cycles:

- **Row address** (DRAM and non-DRAM): on the pins from Q3 before RAS or `n_nren` falls (E0) to Q1 after it: t_ASR
  and t_RAH a quarter cycle each.
- **Column address**: at Q1, a quarter before `n_cas_0` falls at E1 (t_ASC); it changes at the next Q1, a quarter after
  `n_cas_1` fell at E0 (t_CAH). In a non-DRAM cycle the column comes at Q1 of the row cycle and CAS falls at the next
  E0.
- **DRAM read data** is sampled where its CAS rises: the low byte at E0 (half a cycle after `n_cas_0` fell: t_CAC),
  the high byte at E1. t_AA runs from the column (Q1) to that edge, t_RAC from RAS falling to the first low-byte
  sample, a cycle. The DRAM needs no data hold after CAS rises (t_OFF 0).
- **DRAM write data**: the low byte at Q1, the high byte at Q3, each a quarter before its CAS falls (t_DS) and held a
  quarter after (t_DH). `n_we` falls with RAS.
- **Non-DRAM read data** is sampled at the E0 where its CAS rises.

```{wavedrom} ../../rtl/ristretto/doc/timing/dram_burst_read.json
```

```{wavedrom} ../../rtl/ristretto/doc/timing/dram_burst_write.json
```

Writes come from stores, so a write burst has at most two beats (four bytes); read bursts are fetches, up to a
512-byte page.

```{wavedrom} ../../rtl/ristretto/doc/timing/dram_single.json
```

Between two DRAM cycles RAS is high for at least one core cycle (precharge).

```{wavedrom} ../../rtl/ristretto/doc/timing/dram_refresh.json
```

Refresh cycles assert both `n_ras_a` and `n_ras_b` at once; other cycles assert one of them.

```{wavedrom} ../../rtl/ristretto/doc/timing/nram_16bit.json
```

A 16-bit non-DRAM access is two 8-bit cycles, the even byte (`n_cas_0`) first, with a row phase each.

```{wavedrom} ../../rtl/ristretto/doc/timing/nram_2ws.json
```

```{wavedrom} ../../rtl/ristretto/doc/timing/nram_1ws_1ext.json
```

The external wait state came from a test-bench device holding `n_wait` low across the E0 at which it is first
sampled.
