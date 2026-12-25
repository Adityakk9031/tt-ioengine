/*
 * FIFO: a small first-in, first-out queue.
 * SPDX-License-Identifier: Apache-2.0
 *
 * push: add `din` at the back (ignored when full).
 * pop:  remove the word at the front (ignored when empty). `head` always shows the front word.
 * clear: empty the queue.
 * DEPTH must be 2^ABITS.
 */

`default_nettype none

module fifo #(
    parameter WIDTH = 16,
    parameter ABITS = 2               // DEPTH = 2^ABITS words
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             clear,
    input  wire             push,
    input  wire [WIDTH-1:0] din,
    input  wire             pop,
    output wire [WIDTH-1:0] head,     // the word at the front
    output wire             empty,
    output wire             full,
    output wire [ABITS:0]   level     // how many words are inside
);

  localparam DEPTH = 1 << ABITS;

  reg [WIDTH-1:0] mem [0:DEPTH-1];
  reg [ABITS:0]   wr_ptr;  // one extra bit tells "full" from "empty"
  reg [ABITS:0]   rd_ptr;

  assign level = wr_ptr - rd_ptr;
  assign empty = (level == 0);
  assign full  = (level == DEPTH);
  assign head  = mem[rd_ptr[ABITS-1:0]];

  wire do_push = push && !full;
  wire do_pop  = pop && !empty;

  integer i;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_ptr <= 0;
      rd_ptr <= 0;
      for (i = 0; i < DEPTH; i = i + 1) mem[i] <= 0;
    end else if (clear) begin
      wr_ptr <= 0;
      rd_ptr <= 0;
    end else begin
      if (do_push) begin
        mem[wr_ptr[ABITS-1:0]] <= din;
        wr_ptr <= wr_ptr + 1'b1;
      end
      if (do_pop) rd_ptr <= rd_ptr + 1'b1;
    end
  end

endmodule
