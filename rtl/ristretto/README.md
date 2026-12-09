# Ristretto

An implementation of the Brew ISA for the Anachron system, written from scratch to be small: the Anachron system
interface (`docs/cpu_espresso`: the DRAM / non-DRAM bus, DMA with split-bus operation, refresh, timer, `n_int`;
`BrewV1Top` with parameters `nram_base`, `has_multiply`, `has_shift` and more) in about 29 mm² of cells on the 1.5 µm
library (`../../../pdk_15`), for an 8 MHz core clock (the `clk` pin carries 16 MHz: `docs/cpu_espresso/impl_clocking.rst`).
Two pipeline stages: a fetch unit that bursts instruction words into an 8-word queue, and an execute stage that
decodes, reads registers, computes and writes back in one cycle straight out of the queue. No event counters.

| Path | Contents |
|---|---|
| `../../docs/cpu_espresso/` | the documentation book (Sphinx): what Ristretto implements (`spec.rst`, with the ISS as the primary source, and `iss_followups.rst`, where the ISS should say more), the system interface (pins, clock, memory interface and bus cycles, memory map, exceptions, CSRs, DMA, refresh, timer), instruction timing, the microarchitecture and results |
| `doc/timing/` | the tools behind the bus timing diagrams of the book's `external_bus_timing.rst` and `dma.rst` (which hold the WaveDrom sources inline): `extract.sh` regenerates the sources from a simulation into `build/timing/json` (`cycles.s`, `gen.py`; the pin log is `-DRISTRETTO_PINLOG` in `tb/gen_system.py`) |
| `rtl/` | Silicon sources: `ristretto.py` (top, `python3 ristretto.py OUT.sv` generates SystemVerilog for the 1.5 µm library, `python3 ristretto.py OUT.sv 8 4 0 0 0 0 4 1 1 0 4 0` for FPGAs: no latches, clock gates or library cells, clock enables instead of gated clocks), `execute.py` (the execute stage's control and write-back) with its units `decode.py`, `alu.py` (operands, logic, `Adder`, `Shifter`), `branch.py`, `pc_unit.py`, `mem_unit.py` (also the multiplier's registers; `mul_bits`, 11th CLI argument after the output file, default 4), `csr_unit.py`, `regfile.py`; `fetch.py`, `bus_if.py`, `dma.py` (DMA controller, `dma_channels`: 7th CLI argument, 0 for none), `refresh.py` (refresh generator, `refresh`: 8th), `timer.py` (timer, `timer`: 9th), `split_bus.py` (split-bus operation of channel 0's pins: `spltbus_cfg`, CSR 0x0500, and the request input; `split_bus`: 13th, default on), `cells.py` (explicit library cells), `rt_types.py` |
| `system/` | the Anachron FPGA system's sources (ROM, DRAM model, APB bus, UART, GPIO; `fpga_top.sv`, `sim_top.sv`), copied from Espresso's RTL (now `rtl/espresso_v0`): see `system/README.md` |
| `tb/` | test bench: `gen_system.py` (generates the Anachron FPGA system from `system/`), `build_sim.sh` (Verilator), `elf2mef.py` (memory images), `run.py` (runs programs against the ISS, `--lockstep` compares every instruction), `reset_test.py` (resets injected in every bus state: the RAS/CAS/WE protocol), `dma_test.py` (DMA controller and refresh: `tests/dma.s` against test-bench DMA devices, `-DRISTRETTO_DMA_TEST`), `selftest.py` (self-checking programs the ISS can't run: `tests/timer.s`), `itime.py` (instruction timing: the retirement cycle of every instruction of a short sequence, for the book's `instruction_timing.rst`) |
| `tests/` | `hello.s`, `system.s` (TASK mode, exceptions, protection), `gen_random.py` (random programs), `build_opt.sh` + `system.ld` (the C kernels of `brew/benchmarks/opt`), `itime/` (the sequences behind the book's instruction timing, run with `tb/itime.py`) |
| `scripts/` | `run_tests.sh` (everything), `synth15.sh` (area and timing on the 1.5 µm library), `io_timing.sh` + `ristretto_io.sdc` (DRAM pin timing of a synthesized netlist), `dram_margins.sh` (the same with estimated pad and board delays), `check_strobes.py` (glitch-free structure of the DRAM strobes); `synth15.sh` runs both |
| `build/` | generated files and results (not sources) |

## Using it

    scripts/run_tests.sh            # generate, build the test benches, run all tests on both configurations (~20 min)
    scripts/synth15.sh              # area and timing at 1.5 um (~30 s)
    python3 tb/run.py PROG.elf      # run a program against the ISS (--lockstep: every instruction)

The test bench runs the CPU inside the real Anachron FPGA system (ROM, DRAM model, UART, GPIO) as Verilated
SystemVerilog, with random initial register values. Programs print through GPIO3 (0x20100) and exit through
GPIO4 / simctl (0x20200), which both the system and the ISS understand. Requirements: Verilator (OSS CAD Suite in
`/opt/asic_tools`), the Brew toolchain in `~/brew-toolset`.

Test system limits: 8 KB of ROM at 0; 128 KB of DRAM at 0x0800_0000 usable without reconfiguring the bus (the model
only connects bank A, and the default bank size puts word-address bit 16 in bank B); the model's DRAM array is
indexed by the latched row and column, so `elf2mef.py` lays out the images accordingly.

## Status

See `docs/cpu_espresso` (from `uarch.rst` on) for the design and the results there and in CLAUDE.md.
