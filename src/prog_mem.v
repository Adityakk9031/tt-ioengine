/*
 * Program memory: 64 words x 16 bits, shared by both engines and the host.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Built from flip-flops for now (simple, and every word resets to 0 = "JMP 0").
 * One write port (the host) and three read ports (engine 0, engine 1, host).
 * Reads are immediate: the word at the address appears in the same cycle.
 */

`default_nettype none

module prog_mem (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        we,        // write enable (from the host)
    input  wire [5:0]  waddr,
    input  wire [15:0] wdata,
    input  wire [5:0]  raddr0,    // engine 0
    output wire [15:0] rdata0,
    input  wire [5:0]  raddr1,    // engine 1
    output wire [15:0] rdata1,
    input  wire [5:0]  raddr_h,   // host (to check a program after loading it)
    output wire [15:0] rdata_h
);

  reg [15:0] mem [0:63];

  assign rdata0  = mem[raddr0];
  assign rdata1  = mem[raddr1];
  assign rdata_h = mem[raddr_h];

  integer i;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (i = 0; i < 64; i = i + 1) mem[i] <= 16'h0000;
    end else if (we) begin
      mem[waddr] <= wdata;
    end
  end

endmodule
