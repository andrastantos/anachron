# The Anachron test system

The Anachron FPGA system Espresso's test bench runs in (`../tb/gen_system.py` generates it, `../tb/build_sim.sh`
Verilates it with the CPU): ROM, DRAM model, APB bus, UART and GPIOs. Copied on 2026-12-09 from Espresso V0's RTL
(`rtl/espresso_v0`), so that Espresso doesn't depend on the old core's directory:

| File | Contents |
|---|---|
| `gen_anacron_fpga.py` | generators of `fpga_system.sv`, `apb_uart.sv`, `apb_gpio.sv` (without Espresso V0's CPU generator and Quartus project) |
| `fpga_system.py` | `FpgaSystem`: ROM, DRAM emulation, APB decode |
| `apb_uart.py`, `apb_gpio.py` | the peripherals |
| `brew_types.py`, `brew_utils.py`, `scan.py`, `synth.py` | the helpers they import |
| `fpga_top.sv`, `sim_top.sv` | the board top and the simulation top, which `gen_system.py` patches for the test bench |

Changes against the copies in `rtl/espresso_v0` (both used to be the same files): the trimmed generator, and the
Silicon search path one directory level deeper.
