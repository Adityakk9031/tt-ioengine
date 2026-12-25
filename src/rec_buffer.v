/*
 * Recorder buffer: where the recorder keeps its entries until the host reads them.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Two parts:
 *   small buffer : 32 entries in flip-flops (fifo.v). The host always reads from here.
 *   SRAM         : 1024 entries in a memory macro, behind the small buffer.
 *
 * deep = 0: only the small buffer is used (32 entries). The SRAM is never touched.
 *           This is the safe mode: it works even if the SRAM does not.
 * deep = 1: new entries go into the SRAM, and the SRAM moves its oldest entry forward
 *           into the small buffer whenever there is room. 1056 entries in all.
 *
 * The SRAM can do only one thing per clock cycle: write OR read. A new entry cannot wait,
 * so writing goes first. Moving an entry forward happens in a cycle without a write.
 *
 * Timing of the SRAM (it is slower than flip-flops):
 *   - a write or read starts on a clock edge, from the address given just before that edge
 *   - the word that was read appears on A_DOUT during the next cycle; we save it into the
 *     small buffer at the end of that cycle
 */

`default_nettype none

module rec_buffer (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,    // 1: empty both parts (a new recording starts)
    input  wire        deep,     // 1: use the SRAM too
    input  wire        push,     // save `din` (ignored when full)
    input  wire [23:0] din,
    input  wire        pop,      // the host has read the oldest entry
    output wire [23:0] head,     // the oldest entry
    output wire        full,     // no room for another entry
    output wire [5:0]  ready,    // entries the host can read right now (0..32)
    output wire [10:0] count     // all entries waiting, in both parts (0..1056)
);

  // ---------------- small buffer ----------------
  wire        f_push;
  wire [23:0] f_din;
  wire        f_full;
  wire [5:0]  f_level;

  fifo #(.WIDTH(24), .ABITS(5)) u_front (
      .clk  (clk),
      .rst_n(rst_n),
      .clear(clear),
      .push (f_push),
      .din  (f_din),
      .pop  (pop),
      .head (head),
      .empty(),
      .full (f_full),
      .level(f_level)
  );

  // ---------------- SRAM bookkeeping ----------------
  reg [10:0] wr_ptr;      // where the next entry is written (one extra bit tells "full" from "empty")
  reg [10:0] rd_ptr;      // where the oldest entry is
  reg        wr_q;        // 1: wr_data_q is being written into the SRAM in this cycle
  reg [23:0] wr_data_q;   // the entry on its way into the SRAM
  reg        rd_q;        // 1: the SRAM was read in the last cycle, A_DOUT holds that entry now

  wire [31:0] dout;

  wire [10:0] in_sram = wr_ptr - rd_ptr;                             // entries stored in the SRAM
  wire        s_full  = (in_sram + {10'd0, wr_q}) == 11'd1024;       // counting the one on its way in

  // A new entry is taken into the SRAM path.
  wire s_push = deep && push && !s_full;

  // Move the oldest entry forward: only in a cycle without a write, and only if the small
  // buffer has room (counting the entry that arrives there in this cycle).
  wire front_room = ({1'b0, f_level} + {6'd0, rd_q}) < 7'd32;
  wire s_read     = !wr_q && (in_sram != 11'd0) && front_room;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_ptr    <= 11'd0;
      rd_ptr    <= 11'd0;
      wr_q      <= 1'b0;
      wr_data_q <= 24'd0;
      rd_q      <= 1'b0;
    end else if (clear) begin
      wr_ptr <= 11'd0;
      rd_ptr <= 11'd0;
      wr_q   <= 1'b0;
      rd_q   <= 1'b0;
    end else begin
      wr_q <= s_push;
      if (s_push) wr_data_q <= din;
      if (wr_q)   wr_ptr <= wr_ptr + 11'd1;
      rd_q <= s_read;
      if (s_read) rd_ptr <= rd_ptr + 11'd1;
    end
  end

  // ---------------- what goes into the small buffer ----------------
  // deep = 1: entries arriving from the SRAM.  deep = 0: new entries directly.
  // (rd_q can still be 1 with deep = 0 when the host stopped a deep recording and reads the rest.)
  assign f_push = rd_q || (!deep && push);
  assign f_din  = rd_q ? dout[23:0] : din;

  assign full  = deep ? s_full : f_full;
  assign ready = f_level;
  assign count = in_sram + {10'd0, wr_q} + {10'd0, rd_q} + {5'd0, f_level};

  // ---------------- the SRAM macro: 1024 words x 32 bits (24 used) ----------------
  // The instance name (u_sram) is used by MACROS and PDN_MACRO_CONNECTIONS in src/config.json.
  RM_IHPSG13_1P_1024x32_c2_bm_bist u_sram (
      .A_CLK      (clk),
      .A_MEN      (wr_q | s_read),                       // memory enable: something to do
      .A_WEN      (wr_q),                                // write
      .A_REN      (s_read),                              // read (never together with a write)
      .A_ADDR     (wr_q ? wr_ptr[9:0] : rd_ptr[9:0]),
      .A_DIN      ({8'd0, wr_data_q}),
      .A_DLY      (1'b1),                                // must be 1 (macro datasheet)
      .A_DOUT     (dout),
      .A_BM       (32'hFFFFFFFF),                        // write all bits
      // Built-in self test port: not used.
      .A_BIST_CLK (1'b0),
      .A_BIST_EN  (1'b0),
      .A_BIST_MEN (1'b0),
      .A_BIST_WEN (1'b0),
      .A_BIST_REN (1'b0),
      .A_BIST_ADDR(10'd0),
      .A_BIST_DIN (32'd0),
      .A_BIST_BM  (32'd0)
  );

  // List all unused signals to prevent warnings
  wire _unused = &{dout[31:24], 1'b0};

endmodule
