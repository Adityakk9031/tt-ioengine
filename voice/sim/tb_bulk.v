// SPDX-License-Identifier: Apache-2.0
// The voice block with its inner results brought out, for the fast simulation (voice/sim/bulk.py).
`default_nettype none

module tb_bulk (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        in_valid,
    input  wire [15:0] in_data,
    output wire        in_ready,
    input  wire [7:0]  ctrl,
    output wire [15:0] result,
    output wire        feat_valid,   // one loudness value (16 in a row per frame)
    output wire [3:0]  feat_idx,
    output wire [7:0]  feat,
    output wire        done,         // 1 for one clock: new scores
    output wire signed [18:0] s_other,
    output wire signed [18:0] s_yes,
    output wire signed [18:0] s_no
);

  voice_block dut (
      .clk(clk), .rst_n(rst_n),
      .in_valid(in_valid), .in_data(in_data), .in_ready(in_ready),
      .ctrl(ctrl), .result(result)
  );

  assign feat_valid = dut.feat_valid;
  assign feat_idx   = dut.feat_idx;
  assign feat       = dut.feat;
  assign done       = dut.done;
  assign s_other    = dut.s_other;
  assign s_yes      = dut.s_yes;
  assign s_no       = dut.s_no;

endmodule
