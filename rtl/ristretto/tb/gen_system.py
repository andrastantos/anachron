#!/usr/bin/env python3
"""gen_system.py OUTDIR: generate the Anachron FPGA system around the CPU (FpgaSystem: ROM, DRAM model, APB; the
UART and GPIOs) from anachron/rtl/espresso's system sources, plus a copy of fpga_top.sv and a simulation top
(sim_top.sv without the waveform dump), into OUTDIR. The CPU (module BrewV1Top) comes from elsewhere: Espresso's
brew.sv or Ristretto's ristretto.sv. Memory images are read at simulation time from rom.mef, dram.0.mef and dram.1.mef
in the current directory (one hex byte per line; dram.0 holds the even bytes, dram.1 the odd ones).
Sizes: the board's 8 KB ROM (the ISS's espresso model has 64 KB), 512 KB DRAM (256 KB per byte lane: 9 row and 9 column bits; the ISS has 1 MB)."""
import sys, os, shutil, re
from pathlib import Path
here = Path(__file__).resolve().parent
espresso = here.parent.parent / "espresso"
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(espresso))
os.chdir(out)                  # importing gen_anacron_fpga creates its target directory in the current directory
import gen_anacron_fpga as g
g.target_dir = str(out)
init = out / "init"            # placeholder images: the generator copies them into OUTDIR
init.mkdir(exist_ok=True)
for f in ("rom.mef", "dram.0.mef", "dram.1.mef"):
    (init / f).write_text("00\n")
os.chdir(out)
print(g.generate_system("fpga_system.sv", rom_content=str(init / "rom.mef"), dram0_content=str(init / "dram.0.mef"),
                        dram1_content=str(init / "dram.1.mef"),
                        dram_size=512 * 1024))
print(g.generate_uart("apb_uart.sv"))
print(g.generate_gpio("apb_gpio.sv"))
fa = espresso / "anacron_fpga"
shutil.copy(fa / "fpga_top.sv", out / "fpga_top.sv")
top = (fa / "sim_top.sv").read_text()
top = re.sub(r"\$dumpfile\([^)]*\);", "", top)
top = re.sub(r"\$dumpvars\([^)]*\);", "", top)
# Run length from +timeout_ns=N (default 1 s); report the cycle count (clk period 80 ns) with the exit code
top = top.replace("#(1000*1000*1000);", "begin longint t; if (!$value$plusargs(\"timeout_ns=%d\", t)) t = 1000*1000*1000; #(t); end")
top = top.replace('$display("==================== TERMINATING WITH EXIT CODE %d =============", output_pins4);',
                  '$display("==================== TERMINATING WITH EXIT CODE %d =============", output_pins4);\n'
                  '        $display("CYCLES %0d", $time / 80);')
assert "timeout_ns" in top and "CYCLES" in top
# Instruction trace for lockstep comparison with the ISS (Ristretto's trace_* wires; build with -DRISTRETTO_TRACE):
# one line per retired instruction: pc, exception flag, register write (flag, index, value), into trace.txt
trace = """
`ifdef RISTRETTO_TRACE
    integer trace_fd;
    initial trace_fd = $fopen("trace.txt", "w");
    always @(posedge clk) if (dut.brew.trace_retire && !dut.brew.trace_rst)     // not during reset (the core's synchronized reset): the registers still hold random start values
        $fdisplay(trace_fd, "%08x %0d %0d %0d %08x", dut.brew.trace_pc, dut.brew.trace_exc, dut.brew.trace_wr,
                  dut.brew.trace_wr_addr, dut.brew.trace_wr_data);
`endif
"""
top = top.replace("endmodule", trace + "endmodule")
(out / "sim_top.sv").write_text(top)
