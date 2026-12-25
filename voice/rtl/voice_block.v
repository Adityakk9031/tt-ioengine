/*
 * Voice block: sound samples in, "which word was said" out. Plugs into the stream port.
 * SPDX-License-Identifier: Apache-2.0
 *
 * voice_features (ear) -> voice_net (brain) -> the decision below (judge).
 * A word is reported when it beats the other scores by more than the margin in 3 frames in a
 * row (about 0.1 s). Then the judge rests for 16 frames, so one word is not reported twice.
 *
 * ctrl[0] = 1: clear (forget everything).
 * result = {number of words heard (8 bits), 6'd0, last word (0 none, 1 "yes", 2 "no")}.
 * The host compares the number with the last one it read: if it changed, there is a new word.
 */

`default_nettype none

module voice_block (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        in_valid,
    input  wire [15:0] in_data,
    output wire        in_ready,
    input  wire [7:0]  ctrl,
    output wire [15:0] result
);

  wire        clear = ctrl[0];
  wire [3:0]  band_sel;
  wire [9:0]  coeff;
  wire        feat_valid;
  wire [3:0]  feat_idx;
  wire [7:0]  feat;
  wire [10:0] rom_addr;
  wire signed [5:0] weight;
  wire [5:0]  bias_addr;
  wire signed [7:0] bias;
  wire [15:0] margin;
  wire        done;
  wire signed [18:0] s_other, s_yes, s_no;

  voice_rom u_rom (
      .addr(rom_addr), .weight(weight), .baddr(bias_addr), .bias(bias),
      .band(band_sel), .coeff(coeff), .margin(margin)
  );

  voice_features u_ear (
      .clk(clk), .rst_n(rst_n), .clear(clear),
      .in_valid(in_valid), .in_data(in_data), .in_ready(in_ready),
      .band_sel(band_sel), .coeff(coeff),
      .feat_valid(feat_valid), .feat_idx(feat_idx), .feat(feat)
  );

  voice_net u_brain (
      .clk(clk), .rst_n(rst_n), .clear(clear),
      .feat_valid(feat_valid), .feat_idx(feat_idx), .feat(feat),
      .rom_addr(rom_addr), .weight(weight), .bias_addr(bias_addr), .bias(bias),
      .done(done), .s_other(s_other), .s_yes(s_yes), .s_no(s_no)
  );

  // ---------------- the judge ----------------
  wire yes_best = (s_yes >= s_no);
  wire signed [18:0] best  = yes_best ? s_yes : s_no;
  wire signed [18:0] loser = yes_best ? s_no : s_yes;
  wire signed [18:0] rival = (loser > s_other) ? loser : s_other;
  wire signed [19:0] lead  = best - rival;
  wire [1:0] winner = (lead > $signed({4'd0, margin})) ? (yes_best ? 2'd1 : 2'd2) : 2'd0;

  reg [1:0] last;    // winner of the last frame
  reg       run;     // 1 = the same word already won 2 frames in a row
  reg [4:0] quiet;   // frames left to rest
  reg [7:0] heard;   // number of words reported
  reg [1:0] word;    // the last word reported

  wire again = (winner != 2'd0) && (winner == last);

  always @(posedge clk) begin
    if (!rst_n || clear) begin
      last  <= 2'd0;
      run   <= 1'b0;
      quiet <= 5'd0;
      heard <= 8'd0;
      word  <= 2'd0;
    end else if (done) begin
      last <= winner;
      run  <= 1'b0;
      if (quiet != 5'd0) quiet <= quiet - 5'd1;
      else if (again && run) begin
        heard <= heard + 8'd1;
        word  <= winner;
        quiet <= 5'd16;
      end else run <= again;
    end
  end

  assign result = {heard, 6'd0, word};

  wire _unused = &{ctrl[7:1], 1'b0};

endmodule
