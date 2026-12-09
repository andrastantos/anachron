#!/usr/bin/env python3
"""gen_system.py OUTDIR: generate the Anachron FPGA system around the CPU (FpgaSystem: ROM, DRAM model, APB; the
UART and GPIOs) from the Anachron system sources (for now in ../../espresso), plus a copy of fpga_top.sv and a
simulation top (sim_top.sv without the waveform dump), into OUTDIR. The CPU (module BrewV1Top) comes from elsewhere:
Ristretto's ristretto.sv. Memory images are read at simulation time from rom.mef, dram.0.mef and dram.1.mef
in the current directory (one hex byte per line; dram.0 holds the even bytes, dram.1 the odd ones).
Sizes: the board's 8 KB ROM (the ISS's system model has 64 KB), 512 KB DRAM (256 KB per byte lane: 9 row and 9 column bits; the ISS has 1 MB)."""
import sys, os, shutil, re
from pathlib import Path
here = Path(__file__).resolve().parent
sysdir = here.parent.parent / "espresso"   # the Anachron system sources (for now beside Ristretto)
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(sysdir))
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
# Ristretto's address and write data change a quarter cycle after the strobes (bus_if.py, "Pin timing"), and the test
# system's models sample the bus too coarsely for that. The DRAM models detect CAS and RAS edges with two samples of
# ~clk2 (at a quarter cycle's spacing) and latch the address and write data at the second: up to 3/8 of a cycle after
# the strobe fell, after the next column has come. Here they sample at ~10 ns spacing instead (a real DRAM latches at
# the strobe's edge). The non-DRAM decoder took the row at the clock edge after n_nren fell, the end of the row-phase
# cycle, which only worked by a zero-delay race with the clock in the CPU's address multiplexer; here it takes it
# when n_nren falls, as a board's latch controlled by n_nren would (the row is on the pins from a quarter cycle
# before; the row-setup check below enforces that).
sysv = (out / "fpga_system.sv").read_text()
for u in ("u27", "u29"):
    a = f"\tassign {u}_output_port =  ~ clk2;\n"
    assert a in sysv
    sysv = sysv.replace(a, f"\tassign {u}_output_port =  ~ dram_sample_clk;\n")
a = "\tassign u27_output_port"
sysv = sysv.replace(a, "\tlogic dram_sample_clk = 1'b1;\n\talways #5 dram_sample_clk = ~dram_sample_clk;\n" + a, 1)
a = "\talways_ff @(posedge clk) row_addr <= ( ~ brew_if_n_nren & prev_n_nren ? brew_if_addr : row_addr);\n"
assert a in sysv
sysv = sysv.replace(a, "\talways @(negedge brew_if_n_nren) row_addr <= brew_if_addr;\n")
# The split-bus bench (RISTRETTO_SPLIT_TEST) puts the system's DRAM on n_ras_b, the program's bank; bank A is the
# VRAM in fpga_top, behind isolation switches (see split_devices below)
for a in ("\t\t.n_ras(brew_if_n_ras_a),\n",):
    assert sysv.count(a) == 2
    sysv = sysv.replace(a, "\t\t.n_ras(dram_n_ras),\n")
a = "\tassign brew_if_data_in = ( ~ ext_if_n_ras_a"      # FpgaSystem's (not the address decoder's)
assert sysv.count(a) == 1
i = sysv.index(a); j = sysv.index("\n", i)
line = sysv[i:j]
assert "ext_if_n_ras_a" in line
sysv = sysv[:i] + line.replace("ext_if_n_ras_a", "ext_if_dram_n_ras") + sysv[j:]
a = "\tlogic ext_if_n_ras_b;\n"
assert sysv.count(a) == 1
sysv = sysv.replace(a, a + "`ifdef RISTRETTO_SPLIT_TEST\n\twire dram_n_ras = brew_if_n_ras_b;\n\twire ext_if_dram_n_ras = ext_if_n_ras_b;\n"
                    "`else\n\twire dram_n_ras = brew_if_n_ras_a;\n\twire ext_if_dram_n_ras = ext_if_n_ras_a;\n`endif\n", 1)
(out / "fpga_system.sv").write_text(sysv)
print(g.generate_uart("apb_uart.sv"))
print(g.generate_gpio("apb_gpio.sv"))
fa = sysdir / "anacron_fpga"
# fpga_top.sv, with DMA test devices under RISTRETTO_DMA_TEST (tb/dma_test.py, tests/dma.s): the system ties drq to 0
# and has no DMA peripherals. One device per channel, each logging into dma_log.txt:
#   0: I/O to memory, single mode: a 2-cycle request pulse every 40 cycles (active high, asynchronous); drives
#      0x40, 0x41, ... onto the data bus (into the DRAM's data input) during its n_dack cycles
#   1: memory to I/O, burst: requests continuously, active low (pin low), synchronous; takes the DRAM's output at the
#      end of each n_dack cycle
#   2: I/O to memory, burst: requests continuously, active high; drives 0xa0, 0xa1, ...; holds n_wait low for the
#      first 3 cycles of each transfer
#   3: bus master: requests (active high), and keeps requesting while it holds the bus: from the grant (n_dack low)
#      30 cycles, checking every cycle
#      that the core has released it (bus_en and the RAS enables low, every strobe inactive, the data bus not
#      driven), then rests 3000
#      cycles and requests again
# Each n_dack cycle ends with a line "x CH DATA TC CYCLES" (time in clocks, data on the bus, tc, length of n_dack);
# a grant with "m START END VIOLATIONS"; the end of the simulation with "refresh N CYCLES" (refresh cycles: both RAS).
top = (fa / "fpga_top.sv").read_text()
dma_devices = """
`ifdef RISTRETTO_DMA_TEST
    logic [7:0] dev0_data = 8'h40, dev2_data = 8'ha0;
    integer live = 0;                   // clocks since reset release: the devices start after 20
    logic [7:0] dev1_seen;
    logic [3:0] prev_dack = 4'hf;
    integer dack_len [0:3];
    logic dack_tc [0:3];
    integer dev0_t = 0, dev3_t = 0, dev3_state = 0, dev3_start = 0, dev3_viol = 0;
    longint clocks = 0, refreshes = 0;
    logic prev_refresh = 0;
    integer dma_fd;
    initial begin
        dma_fd = $fopen("dma_log.txt", "w");
        for (int i = 0; i < 4; i++) begin dack_len[i] = 0; dack_tc[i] = 0; end
    end
    assign dma_drq[0] = live >= 20 && dev0_t < 2;
    assign dma_drq[1] = !(live >= 20);                              // active low: always requesting
    assign dma_drq[2] = live >= 20;
    assign dma_drq[3] = live >= 20 && dev3_state != 2;               // a master holds its request while it has the bus
    // n_wait: the system's (1 when no device is selected: the board's pull-up), except that device 2 holds it low for
    // the first 3 cycles of each of its transfers (external wait states)
`ifdef RISTRETTO_PINLOG
    assign cpu_n_wait = !pinlog_wait && ext_bus_n_wait && !(!ext_bus_n_dack[2] && (prev_dack[2] || dack_len[2] < 3));
`else
    assign cpu_n_wait = ext_bus_n_wait && !(!ext_bus_n_dack[2] && (prev_dack[2] || dack_len[2] < 3));
`endif
    assign sys_data_out = !ext_bus_n_dack[0] ? dev0_data : !ext_bus_n_dack[2] ? dev2_data : ext_bus_data_out;
    always @(posedge clk) if (rst) live <= 0; else if (live < 20) live <= live + 1;
    always @(posedge clk) if (live >= 20) begin
        clocks <= clocks + 1;
        dev0_t <= dev0_t == 39 ? 0 : dev0_t + 1;
        if (!ext_bus_n_dack[1]) dev1_seen <= ext_bus_data_in;
        for (int i = 0; i < 4; i++) begin
            if (!ext_bus_n_dack[i]) begin
                dack_len[i] <= prev_dack[i] ? 1 : dack_len[i] + 1;
                dack_tc[i] <= prev_dack[i] ? ext_bus_tc : (dack_tc[i] | ext_bus_tc);
            end
            if (ext_bus_n_dack[i] && !prev_dack[i] && i != 3)
                $fdisplay(dma_fd, "x %0d %02x %0d %0d %0d", i,
                          i == 0 ? dev0_data : i == 1 ? dev1_seen : dev2_data, dack_tc[i], dack_len[i], clocks);
        end
        if (ext_bus_n_dack[0] && !prev_dack[0]) dev0_data <= dev0_data + 1;
        if (ext_bus_n_dack[2] && !prev_dack[2]) dev2_data <= dev2_data + 1;
        prev_dack <= ext_bus_n_dack;
        // bus master on channel 3
        case (dev3_state)
            0: if (!ext_bus_n_dack[3]) begin dev3_state <= 1; dev3_t <= 0; dev3_start <= clocks; end
            1: begin
                if (ext_bus_bus_en || !ext_bus_n_ras_a || !ext_bus_n_ras_b || !ext_bus_n_cas_0 || !ext_bus_n_cas_1 ||
                    !ext_bus_n_nren || !ext_bus_n_we || ext_bus_data_out_en || cpu_n_ras_a_en || cpu_n_ras_b_en)
                    dev3_viol <= dev3_viol + 1;
                if (dev3_t == 29) begin dev3_state <= 2; dev3_t <= 0; end else dev3_t <= dev3_t + 1;
            end
            2: begin
                if (dev3_t == 0) $fdisplay(dma_fd, "m %0d %0d %0d", dev3_start, clocks, dev3_viol);
                if (dev3_t == 2999) dev3_state <= 0;
                dev3_t <= dev3_t + 1;
            end
        endcase
        prev_refresh <= !ext_bus_n_ras_a && !ext_bus_n_ras_b;
        if (!ext_bus_n_ras_a && !ext_bus_n_ras_b && !prev_refresh) refreshes <= refreshes + 1;
    end
    final begin $fdisplay(dma_fd, "refresh %0d %0d", refreshes, clocks); $fclose(dma_fd); end
`endif
"""
split_devices = r"""
`ifdef RISTRETTO_SPLIT_TEST
    // ---- split-bus bench (tb/split_test.py, tests/split.s). Bank A is the VRAM, shared with an external master
    // ("Disco") on channel 0's pins (docs/cpu_espresso/dma.rst, "Split-bus support"); the program runs from bank B.
    // isolation switches: the CPU's CAS, WE, address and data reach the VRAM side while n_dack_0 is high
    wire sw_closed = ext_bus_n_dack[0];
    wire v_ras = ext_bus_n_ras_a;                        // the shared RAS line (pull-up; see the RAS drivers above)
    wire v_cas0 = sw_closed ? ext_bus_n_cas_0 : (disco_drv ? disco_cas : 1'b1);
    wire v_cas1 = sw_closed ? ext_bus_n_cas_1 : 1'b1;   // Disco uses the low lane only
    wire v_we = sw_closed ? ext_bus_n_we : (disco_drv ? disco_we : 1'b1);
    wire [10:0] v_addr = sw_closed ? ext_bus_addr : disco_addr;
    // the board's decode of Disco's register window from the CPU side: byte addresses 0x40000-0x40fff (the row
    // latched when n_nren falls, as the system's decoder does)
    logic [10:0] sel_row = 0;
    logic sel_valid = 0;
    always @(negedge ext_bus_n_nren) begin sel_row = ext_bus_addr; sel_valid = 1; end
    always @(posedge ext_bus_n_nren) sel_valid = 0;
    wire n_reg_sel = !(sel_valid && sel_row == 11'h040);
    // VRAM: page-mode DRAM, two byte lanes on the 8-bit bus; the row latched when RAS falls, the column and write data
    // when a CAS falls; read data from the CAS falling edge until 10 ns after it rises
    logic [7:0] vram0 [0:262143];
    logic [7:0] vram1 [0:262143];
    logic [8:0] v_row = 0;
    logic [7:0] v_q0 = 0, v_q1 = 0, r_q = 0;
    logic v_oe0 = 0, v_oe1 = 0, r_oe = 0;
    wire cpu_drv = sw_closed && ext_bus_data_out_en;
    wire [7:0] v_data = v_oe0 ? v_q0 : v_oe1 ? v_q1 : r_oe ? r_q : disco_dout_en ? disco_dout : cpu_drv ? ext_bus_data_out : 8'h00;
    assign cpu_data_in = (sw_closed && (v_oe0 || v_oe1 || r_oe)) ? v_data : ext_bus_data_in;
    always @(negedge v_ras) v_row = v_addr[8:0];
    always @(negedge v_cas0) if (!v_ras) begin
        if (!v_we) vram0[{v_row, v_addr[8:0]}] <= v_data; else begin v_q0 <= vram0[{v_row, v_addr[8:0]}]; v_oe0 <= 1; end
    end
    always @(posedge v_cas0) begin #10; v_oe0 <= 0; end
    always @(negedge v_cas1) if (!v_ras) begin
        if (!v_we) vram1[{v_row, v_addr[8:0]}] <= v_data; else begin v_q1 <= vram1[{v_row, v_addr[8:0]}]; v_oe1 <= 1; end
    end
    always @(posedge v_cas1) begin #10; v_oe1 <= 0; end
    // Disco's registers (16 bytes; byte address bit 0 = which CAS): 0 control (bit 0: request the bus), 1 status
    // (read only: bit 0 requesting, bit 1 owning the bank), 2..15 scratch
    logic [7:0] dregs [0:15];
    initial for (int i = 0; i < 16; i++) dregs[i] = 0;
    wire [3:0] reg_idx = {v_addr[2:0], v_cas0};
    always @(negedge v_cas0 or negedge v_cas1) if (!n_reg_sel) begin
        if (!v_we) begin if (reg_idx != 1) dregs[reg_idx] <= v_data; end
        else begin r_q <= reg_idx == 1 ? {6'b0, disco_owned, disco_drq} : dregs[reg_idx]; r_oe <= 1; end
    end
    always @(posedge v_cas0 or posedge v_cas1) begin #10; r_oe <= 0; end

    // Disco: runs on the pin clock, its cycle every other edge, at a random phase against the CPU's. Once enabled
    // (register 0), it requests after a random gap, infers the grant (two cycles after drq, RAS and its register
    // select seen high at two consecutive edges; or, with +disco_watch_dack, n_dack_0 low), drives the VRAM side,
    // runs a page-mode burst of 1..16 beats (random reads and writes) in rows 0x100-0x1ff, raises RAS, releases the
    // lines a cycle later, and drops drq the cycle after that. Address and data change at its cycle edge, the
    // strobes half a cycle later.
    logic dph = 0;
    always @(posedge clk16) dph <= ~dph;
    logic dsel;
    bit watch_dack;
    initial begin dsel = $urandom & 1; watch_dack = $test$plusargs("disco_watch_dack"); end
    integer dst = 0, gap = 50, age = 0, free_n = 0, beats = 0, nbeats = 0, owned_t = 0;
    logic [8:0] d_row = 0, d_col = 0;
    logic d_write = 0, d_strobe = 0, d_ras_fall = 0;
    logic [7:0] shadow [0:131071];
    bit shadow_ok [0:131071];
    longint d_reads = 0, d_writes = 0, d_bad = 0, d_grants = 0, d_max_grant = 0;
    always @(posedge clk16) if (dph == dsel) begin
        d_strobe <= 0;
        d_ras_fall <= 0;
        if (disco_cas == 0) begin                        // a beat ends: CAS rises at this edge
            disco_cas <= 1;
            if (!d_write) begin
                d_reads <= d_reads + 1;
                if (shadow_ok[{d_row[7:0], d_col}] && v_data != shadow[{d_row[7:0], d_col}]) d_bad <= d_bad + 1;
            end
        end
        case (dst)
        0: if (dregs[0][0]) begin
               if (gap > 0) gap <= gap - 1;
               else begin disco_drq <= 1; age <= 0; free_n <= 0; dst <= 1; end
           end
        1: begin
               age <= age + 1;
               free_n <= (v_ras && n_reg_sel) ? free_n + 1 : 0;
               if (watch_dack ? !ext_bus_n_dack[0] : (age >= 1 && free_n >= 1 && v_ras && n_reg_sel)) begin
                   disco_ras_en <= 1; disco_ras <= 1; disco_drv <= 1;   // drive RAS high, the lines, the row
                   d_row <= 9'h100 | ($urandom & 9'hff);
                   disco_addr <= {2'b0, 9'h100 | ($urandom & 9'hff)};
                   disco_owned <= 1; owned_t <= 0; d_grants <= d_grants + 1;
                   nbeats <= 1 + ($urandom % 16); beats <= 0;
                   dst <= 2;
               end
           end
        2: begin disco_addr <= {2'b0, d_row}; d_ras_fall <= 1; dst <= 3; end   // (row latched: RAS falls below)
        3: begin                                         // a beat: column, direction, data; CAS falls below
               d_col <= $urandom & 9'h1ff;
               d_write <= $urandom & 1;
               d_strobe <= 1;
               beats <= beats + 1;
               dst <= (beats + 1 == nbeats) ? 4 : 3;
           end
        4: dst <= 5;                                     // RAS rises below
        5: begin disco_ras_en <= 0; disco_drv <= 0; disco_dout_en <= 0; dst <= 6; end
        6: begin disco_drq <= 0; disco_owned <= 0; gap <= 5 + ($urandom % 200); dst <= 0;
                 if (owned_t > d_max_grant) d_max_grant <= owned_t; end
        endcase
        if (disco_owned) owned_t <= owned_t + 1;
    end
    // the column, direction and write data of a beat follow d_col / d_write at the cycle edge (above: set with
    // nonblocking assignments, so take them here a moment later, still a quarter cycle before CAS falls)
    always @(posedge clk16) if (dph == dsel) begin
        #2;
        if (d_strobe) begin
            disco_addr <= {2'b0, d_col};
            disco_we <= !d_write;
            disco_dout <= d_row[7:0] ^ d_col[7:0] ^ 8'h5a ^ d_writes[7:0];
            disco_dout_en <= d_write;
        end
    end
    // half a cycle later: the strobes
    always @(posedge clk16) if (dph != dsel) begin
        if (d_ras_fall) disco_ras <= 0;
        if (dst == 3 && d_strobe) begin
            disco_cas <= 0;
            if (d_write) begin
                d_writes <= d_writes + 1;
                shadow[{d_row[7:0], d_col}] <= disco_dout;
                shadow_ok[{d_row[7:0], d_col}] <= 1;
            end
        end
        if (dst == 5) disco_ras <= 1;
    end

    // checks, at every pin clock edge (and the RAS line's edges)
    longint s_clocks = 0, v_rasdrv = 0, v_sw = 0, v_bank = 0, v_data_n = 0, v_io = 0, v_trp = 0, v_tras = 0;
    integer split_fd;
    initial split_fd = $fopen("split_log.txt", "w");
    longint s_refresh = 0, min_trp = 1000000, min_tras = 1000000, v_dack = 0;
    time t_sel_rise = 0;
    logic s_prev_refresh = 0;
    time t_rise = 0, t_fall = 0;
    // (not while the system is in reset: until the core's reset has acted, its registers hold random start values)
    always @(posedge clk16 or negedge clk16) if (!rst) begin
        if (cpu_n_ras_a_en && disco_ras_en) v_rasdrv <= v_rasdrv + 1;
        if ((disco_drv || disco_dout_en) && sw_closed) v_sw <= v_sw + 1;
        if (!cpu_n_ras_a && !ext_bus_n_dack[0]) v_bank <= v_bank + 1;
        if (int'(v_oe0) + int'(v_oe1) + int'(r_oe) + int'(disco_dout_en) + int'(cpu_drv) > 1) v_data_n <= v_data_n + 1;
        if (!n_reg_sel && disco_owned) v_io <= v_io + 1;
    end
    always @(posedge clk) begin
        s_clocks <= s_clocks + 1;
        s_prev_refresh <= !cpu_n_ras_a && !cpu_n_ras_b;
        if (!cpu_n_ras_a && !cpu_n_ras_b && !s_prev_refresh) s_refresh <= s_refresh + 1;
    end
    always @(negedge v_ras) begin
        if (t_rise != 0 && $time - t_rise < min_trp) min_trp = $time - t_rise;
        t_fall = $time;
    end
    always @(posedge v_ras) begin
        if (t_fall != 0 && $time - t_fall < min_tras) min_tras = $time - t_fall;
        t_rise = $time;
    end
    // the grant (n_dack_0 falling) comes at least a core cycle (80 ns) after RAS and the register select went
    // inactive (docs/cpu_espresso/dma.rst: what an external master inferring the grant relies on)
    always @(posedge n_reg_sel) t_sel_rise = $time;
    always @(negedge ext_bus_n_dack[0]) if (!rst && (!v_ras || !n_reg_sel || $time - t_rise < 80 || $time - t_sel_rise < 80)) begin
        v_dack <= v_dack + 1;
        if (v_dack < 10) $fdisplay(split_fd, "early grant at %0t: ras %0d (high since %0t), reg_sel %0d (high since %0t)",
                                   $time, v_ras, t_rise, n_reg_sel, t_sel_rise);
    end
    final begin
        $fdisplay(split_fd, "disco grants %0d reads %0d writes %0d bad %0d max_grant %0d phase %0d watch_dack %0d",
                  d_grants, d_reads, d_writes, d_bad, d_max_grant, dsel, watch_dack);
        $fdisplay(split_fd, "violations rasdrv %0d switch %0d bank %0d data %0d io %0d dack %0d", v_rasdrv, v_sw, v_bank,
                  v_data_n, v_io, v_dack);
        $fdisplay(split_fd, "ras min_trp %0d min_tras %0d", min_trp, min_tras);
        $fdisplay(split_fd, "refresh %0d %0d", s_refresh, s_clocks);
        $fclose(split_fd);
    end
`endif
"""
a = "    logic [3:0] drq;\n"
assert a in top
top = top.replace(a, a + "`ifdef RISTRETTO_DMA_TEST\n    logic [3:0] dma_drq;\n    logic [7:0] sys_data_out;\n    logic cpu_n_wait;\n`endif\n", 1)
a = ".dram_n_wait(ext_bus_n_wait),"
assert a in top
top = top.replace(a, "`ifdef RISTRETTO_DMA_TEST\n        .dram_n_wait(cpu_n_wait),\n`else\n        .dram_n_wait(ext_bus_n_wait),\n`endif")
a = "    assign drq = 1'h0;\n"
assert a in top
top = top.replace(a, "`ifdef RISTRETTO_DMA_TEST\n    assign drq = dma_drq;\n`elsif RISTRETTO_SPLIT_TEST\n"
                    "    assign drq = {3'b0, disco_drq};\n`else\n    assign drq = 1'h0;\n`endif\n")
a = "        .dram_data_in(ext_bus_data_in),\n"
assert a in top
top = top.replace(a, "`ifdef RISTRETTO_SPLIT_TEST\n        .dram_data_in(cpu_data_in),\n`else\n" + a + "`endif\n", 1)
a = "    BrewV1Top brew ("
assert a in top
# Row-address setup, in every bench: the address pins must have been stable for 15 ns (three quarters of the bench's
# 20 ns quarter cycle) when RAS or n_nren falls; the DRAM and the board's row latch take the row there. A violation
# ends the simulation (the runners then see no exit code).
row_setup = """
    // The address pins and the strobes change only at pin clock edges: an address change is detected 1 ns after an
    // edge (against the value 1 ns after the previous one), and a strobe checked 2 ns after it falls, so that changes
    // in the same time step are seen whatever their order. (An always block sensitive to the address bus itself
    // isn't evaluated by Verilator here.)
    time t_addr_change = 0, t_strobe = 0, t_edge = 0;
    logic [10:0] prev_addr = 0;
    always @(posedge clk16 or negedge clk16) begin
        t_edge = $time;
        #1;
        if (ext_bus_addr != prev_addr) t_addr_change = t_edge;
        prev_addr = ext_bus_addr;
    end
    always @(negedge ext_bus_n_ras_a or negedge ext_bus_n_ras_b or negedge ext_bus_n_nren) begin
        t_strobe = $time;
        #2;
        if (!rst && t_strobe > 1000 && t_addr_change + 15 > t_strobe) begin
            $display("ROW ADDRESS SETUP VIOLATION at %0t: the address changed at %0t", t_strobe, t_addr_change);
            $finish;
        end
    end
"""
# Pin log for the timing diagrams (doc/timing/extract.sh; with RISTRETTO_DMA_TEST): every external bus pin into
# pins.txt in the middle of each quarter core cycle (10 ns after each pin clock edge), one line per sample: time, clk16,
# n_ras_a, n_ras_b, n_nren, n_cas_0, n_cas_1, address (hex), n_we, data_out_en, data out, data in (hex), n_wait (as the
# CPU sees it), tc,
# bus_en, n_dack[3:0], drq[3:0]. Plus a device that makes an external wait state: in a non-DRAM cycle whose row is
# 0x080 (byte address bits 22..12, e.g. 0x2008_0000), it holds n_wait low from E1 of the third cycle (the cycle after
# one internal wait state) through the E0 that ends it.
pinlog = """
`ifdef RISTRETTO_PINLOG
    integer pinlog_fd;
    initial pinlog_fd = $fopen("pins.txt", "w");
    always @(clk16) begin
        #10;
        $fwrite(pinlog_fd, "%0d %b %b %b %b %b %b %03x %b %b %02x %02x %b %b %b %04b %04b\\n", $time, clk16,
                ext_bus_n_ras_a, ext_bus_n_ras_b, ext_bus_n_nren, ext_bus_n_cas_0, ext_bus_n_cas_1, ext_bus_addr,
                ext_bus_n_we, ext_bus_data_out_en, ext_bus_data_out, ext_bus_data_in, cpu_n_wait, ext_bus_tc,
                ext_bus_bus_en, ext_bus_n_dack, drq);
    end
    logic [10:0] pinlog_row;
    integer pinlog_cnt = 0;
    logic pinlog_wait = 0;
    always @(negedge ext_bus_n_nren) pinlog_row = ext_bus_addr;
    always @(posedge clk16) begin
        pinlog_cnt <= ext_bus_n_nren ? 0 : pinlog_cnt + 1;
        pinlog_wait <= !ext_bus_n_nren && pinlog_row == 11'h080 && pinlog_cnt == 4;
    end
`endif
"""
top = top.replace(a, pinlog + dma_devices + split_devices + row_setup + a, 1)
a = ".brew_if_data_out(ext_bus_data_out),"
assert a in top
top = top.replace(a, "`ifdef RISTRETTO_DMA_TEST\n        .brew_if_data_out(sys_data_out),\n`else\n        .brew_if_data_out(ext_bus_data_out),\n`endif")
a = "    input logic clk2,\n"
assert a in top
top = top.replace(a, a + "    input logic clk16,\n", 1)      # Ristretto's pin clock: twice clk
a = "    BrewV1Top brew (\n        .clk(clk),\n"
assert a in top
top = top.replace(a, "    BrewV1Top brew (\n        .clk(clk16),\n", 1)
# The RAS pins as the board has them: each a line with a pull-up, driven by the CPU while its n_ras_X_en is high, and
# read back into n_ras_X_in.
for x in "ab":
    a = f"        .dram_n_ras_{x}(ext_bus_n_ras_{x}),\n"
    assert a in top
    top = top.replace(a, f"        .dram_n_ras_{x}(cpu_n_ras_{x}),\n        .dram_n_ras_{x}_en(cpu_n_ras_{x}_en),\n"
                         f"        .dram_n_ras_{x}_in(ext_bus_n_ras_{x}),\n", 1)
a = "    logic        ext_bus_n_ras_b;\n"
assert a in top
top = top.replace(a, a + "    logic        cpu_n_ras_a, cpu_n_ras_a_en, cpu_n_ras_b, cpu_n_ras_b_en;\n"
                  "`ifdef RISTRETTO_SPLIT_TEST\n"
                  "    logic        disco_drq = 0, disco_ras = 1, disco_ras_en = 0, disco_drv = 0, disco_cas = 1, disco_we = 1;\n"
                  "    logic        disco_dout_en = 0, disco_owned = 0;\n"
                  "    logic [10:0] disco_addr = 0;\n"
                  "    logic [7:0]  disco_dout = 0, cpu_data_in;\n"
                  "    assign ext_bus_n_ras_a = (cpu_n_ras_a_en ? cpu_n_ras_a : 1'b1) & (disco_ras_en ? disco_ras : 1'b1);\n"
                  "`else\n"
                  "    assign ext_bus_n_ras_a = cpu_n_ras_a_en ? cpu_n_ras_a : 1'b1;    // pull-up\n"
                  "`endif\n"
                  "    assign ext_bus_n_ras_b = cpu_n_ras_b_en ? cpu_n_ras_b : 1'b1;\n", 1)
(out / "fpga_top.sv").write_text(top)
top = (fa / "sim_top.sv").read_text()
a = "    logic clk2;\n"
assert a in top
# clk16 in phase with clk (both start at 1; with cells.ClockPhase starting at 1 the core's clk_a rises with clk)
top = top.replace(a, a + "    logic clk16 = 1'b1;\n    always #20 clk16 = ~clk16;\n", 1)
top = re.sub(r"\$dumpfile\([^)]*\);", "", top)
top = re.sub(r"\$dumpvars\([^)]*\);", "", top)
# Run length from +timeout_ns=N (default 1 s); report the cycle count (clk period 80 ns) with the exit code
top = top.replace("#(1000*1000*1000);", "begin longint t; if (!$value$plusargs(\"timeout_ns=%d\", t)) t = 1000*1000*1000; #(t); end")
top = top.replace('$display("==================== TERMINATING WITH EXIT CODE %d =============", output_pins4);',
                  '$display("==================== TERMINATING WITH EXIT CODE %d =============", output_pins4);\n'
                  '        $display("CYCLES %0d", $time / 80);')
assert "timeout_ns" in top and "CYCLES" in top
# Instruction trace for lockstep comparison with the ISS (Ristretto's trace_* wires; build with -DRISTRETTO_TRACE):
# one line per retired instruction: pc, exception flag, register write (flag, index, value), the cycle (clk periods
# since the start; tb/itime.py), into trace.txt
trace = """
`ifdef RISTRETTO_TRACE
    integer trace_fd;
    initial trace_fd = $fopen("trace.txt", "w");
    // only once the core's synchronized reset has been seen, and not during it: before and during the power-on
    // reset the registers still hold their random start values
    bit trace_seen_rst = 0;
    always @(posedge clk) if (dut.brew.trace_rst) trace_seen_rst <= 1;
    always @(posedge clk) if (dut.brew.trace_retire && !dut.brew.trace_rst && trace_seen_rst)
        $fdisplay(trace_fd, "%08x %0d %0d %0d %08x %0d", dut.brew.trace_pc, dut.brew.trace_exc, dut.brew.trace_wr,
                  dut.brew.trace_wr_addr, dut.brew.trace_wr_data, $time / 80);
`endif
"""
# Reset injection (Ristretto; build with -DRISTRETTO_RESET_TEST, run by tb/reset_test.py). For each of 7 bus states
# (DRAM write burst first / middle cycle, read burst first / middle, precharge, non-DRAM wait, refresh: bus_if.py's
# BusState numbers), at a random point of the (restarted) program, wait for a cycle in that state and force the
# core's reset during it (sampled at the edge ending it), for 1 cycle, then all 7 again for 4 cycles. The reset is
# forced on the output of the core's reset synchronizer (rst_sync in the generated BrewV1Top; a reset at the pin would
# land two cycles later, in another state), so every unit sees it as it would a pin reset. inject.txt logs the
# injections; pins.txt has, after every clock edge (the first 100,000 cycles, then from each injection to 30 cycles
# after it; "gap" between the stretches), the core's reset, n_cas_0/1, n_ras_a/b, n_we, data_out_en, n_nren and the
# bus state.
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
                    force dut.brew.rst_sync = 1;
                    $fdisplay(inj_fd, "%0t cond %0d len %0d", $time, k, rep ? 4 : 1);
                    repeat (rep ? 4 : 1) @(posedge clk);
                    #1 release dut.brew.rst_sync;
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
    // the CAS pins are flip-flops (no gate inputs to log): the pins themselves
    always @(posedge clk or negedge clk) if (log_init || log_on)
        #2 $fdisplay(pins_fd, "%s %b %b%b %b%b %b %b %b %0d", clk ? "r" : "f", dut.brew.trace_rst,
                     dut.brew.dram_n_cas_0, dut.brew.dram_n_cas_1,
                     dut.brew.dram_n_ras_a, dut.brew.dram_n_ras_b, dut.brew.dram_n_we, dut.brew.dram_data_out_en,
                     dut.brew.dram_n_nren, dut.brew.bus1.state);
`endif
"""
top = top.replace("endmodule", trace + reset_test + "endmodule")
(out / "sim_top.sv").write_text(top)
