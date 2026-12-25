/*
 * Voice network ("the brain"): 16 loudness values in, 3 scores out (other, yes, no).
 * SPDX-License-Identifier: Apache-2.0
 *
 * 32 neurons. Each one adds up: loudness * weight + (all neurons' last values) * weight.
 * It then moves part of the way towards that sum. Neurons that move slowly remember longer.
 * One multiplication per clock, about 1700 clocks per frame (a frame is 1.9 million clocks).
 * Bit-exact Python version: voice/model/voice_model.py, class Net.
 */

`default_nettype none

module voice_net (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               clear,
    input  wire               feat_valid,   // loudness values 0..15 arrive one by one
    input  wire [3:0]         feat_idx,
    input  wire [7:0]         feat,
    output reg  [10:0]        rom_addr,     // which weight we need
    input  wire signed [5:0]  weight,
    output wire [5:0]         bias_addr,
    input  wire signed [7:0]  bias,
    output reg                done,         // 1 for one clock: new scores
    output reg  signed [18:0] s_other,
    output reg  signed [18:0] s_yes,
    output reg  signed [18:0] s_no
);

  localparam IDLE = 3'd0, SUM_X = 3'd1, SUM_H = 3'd2, UPDATE = 3'd3, SUM_O = 3'd4, SCORE = 3'd5;

  reg [2:0] state;
  reg [4:0] n;                     // which neuron (or which score)
  reg [4:0] i;                     // which input of it
  reg signed [18:0] sum;
  reg signed [7:0]  x     [0:15];  // loudness - 128
  reg signed [11:0] h     [0:31];  // neuron values, with 4 extra fraction bits
  reg signed [7:0]  h_old [0:31];  // their values in the last frame

  // The weight table is laid out as in voice/model/export_rom.py.
  always @(*) begin
    case (state)
      SUM_X:   rom_addr = {2'b00, n, i[3:0]};
      SUM_H:   rom_addr = {1'b1, n, i};
      default: rom_addr = {4'b0100, n[1:0], i};
    endcase
  end
  assign bias_addr = (state == SCORE) ? {4'b1000, n[1:0]} : {1'b0, n};

  // The one multiplier.
  wire signed [11:0] h_i   = h[i];
  wire signed [7:0]  h_new = h_i[11:4];
  reg  signed [7:0]  value;
  always @(*) begin
    case (state)
      SUM_X:   value = x[i[3:0]];
      SUM_H:   value = h_old[i];
      default: value = h_new;
    endcase
  end
  wire signed [13:0] prod = weight * value;

  // New neuron value: limit the sum to -128..127, then move part of the way there.
  wire signed [18:0] total = sum + (bias <<< 6);
  wire signed [18:0] u     = total >>> 5;
  reg  signed [7:0]  target;
  always @(*) begin
    if (u > 19'sd127)       target = 8'sd127;
    else if (u < -19'sd128) target = -8'sd128;
    else                    target = u[7:0];
  end
  wire signed [11:0] h_n    = h[n];
  wire signed [12:0] gap    = $signed({target, 4'b0000}) - h_n;
  wire signed [12:0] move   = gap >>> n[1:0];   // neurons 0, 4, 8.. jump; 3, 7, 11.. are slow

  integer j;
  always @(posedge clk) begin
    if (!rst_n || clear) begin
      state   <= IDLE;
      n       <= 5'd0;
      i       <= 5'd0;
      sum     <= 19'sd0;
      done    <= 1'b0;
      s_other <= 19'sd0;
      s_yes   <= 19'sd0;
      s_no    <= 19'sd0;
      for (j = 0; j < 16; j = j + 1) x[j] <= 8'sd0;
      for (j = 0; j < 32; j = j + 1) begin
        h[j]     <= 12'sd0;
        h_old[j] <= 8'sd0;
      end
    end else begin
      done <= 1'b0;
      case (state)
        IDLE:
          if (feat_valid) begin
            x[feat_idx] <= {~feat[7], feat[6:0]};   // subtract 128 = flip the top bit
            if (feat_idx == 4'd15) begin
              for (j = 0; j < 32; j = j + 1) h_old[j] <= h[j][11:4];  // remember the last frame
              n     <= 5'd0;
              i     <= 5'd0;
              sum   <= 19'sd0;
              state <= SUM_X;
            end
          end
        SUM_X: begin                       // add 16 loudness values * weights
          sum <= sum + prod;
          i   <= (i == 5'd15) ? 5'd0 : i + 5'd1;
          if (i == 5'd15) state <= SUM_H;
        end
        SUM_H: begin                       // add 32 old neuron values * weights
          sum <= sum + prod;
          i   <= i + 5'd1;                 // wraps to 0
          if (i == 5'd31) state <= UPDATE;
        end
        UPDATE: begin
          h[n]  <= h_n + move;
          sum   <= 19'sd0;
          n     <= n + 5'd1;               // wraps to 0 after neuron 31
          state <= (n == 5'd31) ? SUM_O : SUM_X;
        end
        SUM_O: begin                       // a score: 32 new neuron values * weights
          sum <= sum + prod;
          i   <= i + 5'd1;
          if (i == 5'd31) state <= SCORE;
        end
        SCORE: begin
          if (n == 5'd0) s_other <= total;
          if (n == 5'd1) s_yes   <= total;
          if (n == 5'd2) s_no    <= total;
          done  <= (n == 5'd2);
          sum   <= 19'sd0;
          n     <= n + 5'd1;
          state <= (n == 5'd2) ? IDLE : SUM_O;
        end
        default: state <= IDLE;
      endcase
    end
  end

endmodule
