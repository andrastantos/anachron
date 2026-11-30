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
# Reset injection (Ristretto; build with -DRISTRETTO_RESET_TEST, run by tb/reset_test.py). For each of 7 bus states
# (DRAM write burst first / middle cycle, read burst first / middle, precharge, non-DRAM wait, refresh: bus_if.py's
# BusState numbers), at a random point of the (restarted) program, wait for a cycle in that state and force the
# core's reset during it (sampled at the edge ending it), for 1 cycle, then all 7 again for 4 cycles. The reset is
# forced on the output of the core's reset synchronizer (rst_1 in the generated BrewV1Top; a reset at the pin would
# land two cycles later, in another state), so every unit sees it as it would a pin reset. inject.txt logs the
# injections; pins.txt has, after every clock edge (the first 100,000 cycles, then from each injection to 30 cycles
# after it; "gap" between the stretches), the core's reset, the CAS gates' flip-flop inputs (win_a_0 win_b_0
# nr_n_cas_0, win_b_1 win_c_1 nr_n_cas_1), n_ras_a/b, n_we, data_out_en, n_nren and the bus state.
reset_test = """
`ifdef RISTRETTO_RESET_TEST
    integer inj_fd, pins_fd;
    bit log_init = 1, log_on = 0;
    int log_hold = 0;
    function automatic bit inj_cond(int k);
        logic [3:0] st;
        st = dut.brew.bus1.state;
        case (k)
            0: return st == 1 && !dut.brew.bus1.rnw;      // first, write
            1: return st == 2 && !dut.brew.bus1.rnw;      // middle, write
            2: return st == 1 && dut.brew.bus1.rnw;       // first, read
            3: return st == 2 && dut.brew.bus1.rnw;       // middle, read
            4: return st == 3;                            // precharge
            5: return st == 5;                            // nr_wait
            6: return st == 10;                           // refresh
            default: return 0;
        endcase
    endfunction
    initial begin
        int waited;
        inj_fd = $fopen("inject.txt", "w");
        #2000;
        for (int rep = 0; rep < 2; rep++)
            for (int k = 0; k < 7; k++) begin
                waited = 0;
                repeat (300 + $urandom % 5000) @(posedge clk);  // a random point in the restarted program
                do begin @(posedge clk); #1; waited++; end while (!inj_cond(k) && waited < 200000);
                if (inj_cond(k)) begin
                    log_on = 1;
                    force dut.brew.rst_1 = 1;
                    $fdisplay(inj_fd, "%0t cond %0d len %0d", $time, k, rep ? 4 : 1);
                    repeat (rep ? 4 : 1) @(posedge clk);
                    #1 release dut.brew.rst_1;
                    log_hold = 30;
                end else
                    $fdisplay(inj_fd, "%0t cond %0d not found", $time, k);
            end
        $fdisplay(inj_fd, "done");
        $fflush(inj_fd);
    end
    initial begin pins_fd = $fopen("pins.txt", "w"); repeat (100000) @(posedge clk); log_init = 0; end
    always @(posedge clk) if (log_hold > 0) begin
        log_hold--;
        if (log_hold == 0) log_on = 0;
    end
    bit was_logging = 1;
    always @(posedge clk or negedge clk) begin
        if (was_logging && !(log_init || log_on)) $fdisplay(pins_fd, "gap");
        was_logging = log_init || log_on;
    end
    always @(posedge clk or negedge clk) if (log_init || log_on)
        #2 $fdisplay(pins_fd, "%s %b %b%b%b %b%b%b %b%b %b %b %b %0d", clk ? "r" : "f", dut.brew.trace_rst,
                     dut.brew.bus1.win_a_0, dut.brew.bus1.win_b_0, dut.brew.bus1.nr_n_cas_0,
                     dut.brew.bus1.win_b_1, dut.brew.bus1.win_c_1, dut.brew.bus1.nr_n_cas_1,
                     dut.brew.dram_n_ras_a, dut.brew.dram_n_ras_b, dut.brew.dram_n_we, dut.brew.dram_data_out_en,
                     dut.brew.dram_n_nren, dut.brew.bus1.state);
`endif
"""
top = top.replace("endmodule", trace + reset_test + "endmodule")
(out / "sim_top.sv").write_text(top)
