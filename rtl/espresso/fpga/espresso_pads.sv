// Espresso's pins with their tri-state drivers (docs/cpu_espresso/dma.rst, "Pin drivers"), around the FPGA
// configuration's BrewV1Top: address, n_cas_x, n_we and n_nren are released during a bus-master grant (bus_en low),
// the data drivers are on only while data_out_en, n_ras_a/b while their enables (split-bus and bus-master grants);
// n_dack_x and dma_tc are always driven. bus_en is only the drivers' enable, not a pin (a bus master learns of its grant
// from its channel's n_dack_x). The 40-pin package's 37 signal pins and the clock, named as in pinout.rst (a, d, drq
// and n_dack as vectors); n_rst is active low, as on the package.
module espresso_pads (
  input  logic        sys_clk,
  input  logic        n_rst,
  output tri   [10:0] a,
  inout  tri   [7:0]  d,
  output tri          n_cas_0,
  output tri          n_cas_1,
  output tri          n_we,
  output tri          n_nren,
  inout  tri          n_ras_a,
  inout  tri          n_ras_b,
  output logic [3:0]  n_dack,
  output logic        dma_tc,
  input  logic        n_wait,
  input  logic [3:0]  drq,
  input  logic        n_int
);
  logic [10:0] addr_o; logic [7:0] d_o; logic d_oe;
  logic cas0_o, cas1_o, we_o, nren_o, ras_a_o, ras_a_oe, ras_b_o, ras_b_oe, bus_en;

  BrewV1Top u_core (
    .clk(sys_clk), .rst(~n_rst),
    .dram_addr(addr_o), .dram_bus_en(bus_en), .dram_data_in(d), .dram_data_out(d_o), .dram_data_out_en(d_oe),
    .dram_n_cas_0(cas0_o), .dram_n_cas_1(cas1_o), .dram_n_dack(n_dack), .dram_n_nren(nren_o),
    .dram_n_ras_a(ras_a_o), .dram_n_ras_a_en(ras_a_oe), .dram_n_ras_a_in(n_ras_a),
    .dram_n_ras_b(ras_b_o), .dram_n_ras_b_en(ras_b_oe), .dram_n_ras_b_in(n_ras_b),
    .dram_n_wait(n_wait), .dram_n_we(we_o), .dram_tc(dma_tc), .drq(drq), .n_int(n_int));

  assign a       = bus_en ? addr_o : 11'bz;
  assign n_cas_0 = bus_en ? cas0_o : 1'bz;
  assign n_cas_1 = bus_en ? cas1_o : 1'bz;
  assign n_we    = bus_en ? we_o : 1'bz;
  assign n_nren  = bus_en ? nren_o : 1'bz;
  assign d       = d_oe ? d_o : 8'bz;
  assign n_ras_a = ras_a_oe ? ras_a_o : 1'bz;
  assign n_ras_b = ras_b_oe ? ras_b_o : 1'bz;
endmodule
