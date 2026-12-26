/*
 * Program memory of ONE engine: 64 words x 16 bits. The chip has two of these.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Built from flip-flops (simple, and every word resets to 0 = "JMP 0").
 * One write port (the host) and one read port (the engine; the host borrows it while the
 * engine is stopped, see io_core.v). Every extra read port costs a lot of wires: one shared
 * memory of 128 words with three read ports did not fit on the chip.
 * Reads are immediate: the word at the address appears in the same cycle.
 */

`default_nettype none

module prog_mem (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        we,        // write enable (from the host)
    input  wire [5:0]  waddr,
    input  wire [15:0] wdata,
    input  wire [5:0]  raddr,
    output wire [15:0] rdata
);

  reg [15:0] mem [0:63];

  assign rdata = mem[raddr];

  integer i;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (i = 0; i < 64; i = i + 1) mem[i] <= 16'h0000;
    end else if (we) begin
      mem[waddr] <= wdata;
    end
  end

endmodule
