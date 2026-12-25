/*
 * Voice features ("the ear"): how loud is the sound at 16 different pitches?
 * SPDX-License-Identifier: Apache-2.0
 *
 * For every sound sample, 16 band-pass filters are updated one after another with ONE
 * shared multiplier (4 clocks per filter, 64 clocks per sample; a sample comes every 3750).
 * Every 512 samples (32 ms) the 16 loudness values are sent out as 8-bit logarithms.
 *
 * Filter ("state variable filter"), f = tuning number from the table:
 *     low  = low  + f * band / 512
 *     high = p - low - band / 4
 *     band = band + f * high / 512        <- the output of the filter
 * Bit-exact Python version: voice/model/voice_model.py, features().
 */

`default_nettype none

module voice_features (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               clear,       // 1 = forget everything
    input  wire               in_valid,    // a sample is here
    input  wire signed [15:0] in_data,
    output wire               in_ready,    // 1 = we can take a sample
    output wire [3:0]         band_sel,    // filter number, to the table
    input  wire [9:0]         coeff,       // its tuning number, from the table
    output reg                feat_valid,  // one loudness value (16 in a row per frame)
    output reg  [3:0]         feat_idx,
    output reg  [7:0]         feat
);

  localparam IDLE = 3'd0, LOW = 3'd1, HIGH = 3'd2, BAND = 3'd3, ACC = 3'd4, OUT = 3'd5;

  reg [2:0] state;
  reg [3:0] k;                    // which filter
  reg [8:0] count;                // samples in this frame
  reg signed [15:0] x1;           // previous sample
  reg signed [16:0] p;            // sample with the high pitches boosted
  reg signed [21:0] high;
  reg signed [19:0] low  [0:15];
  reg signed [19:0] band [0:15];
  reg        [27:0] acc  [0:15];  // sum of |band| over the frame

  assign in_ready = (state == IDLE);
  assign band_sel = k;

  // Boost high pitches: (x - x1 + x1/16) / 2
  wire signed [17:0] diff = in_data - x1 + (x1 >>> 4);

  // The one multiplier: f * band (state LOW) or f * high (state BAND), divided by 512.
  wire signed [19:0] band_k = band[k];
  wire signed [19:0] low_k  = low[k];
  wire signed [21:0] mul_in = (state == LOW) ? band_k : high;
  wire signed [10:0] f      = {1'b0, coeff};
  wire signed [32:0] prod   = f * mul_in;
  wire signed [23:0] step   = prod >>> 9;

  wire [19:0] band_abs = band_k[19] ? -band_k : band_k;

  // log2: position of the highest 1 bit, then the 3 bits below it.
  wire [27:0] acc_k = acc[k];
  reg  [4:0]  msb;
  integer i;
  always @(*) begin
    msb = 5'd0;
    for (i = 0; i < 28; i = i + 1)
      if (acc_k[i]) msb = i[4:0];
  end
  wire [30:0] below = {acc_k, 3'd0} >> msb;

  integer j;
  always @(posedge clk) begin
    if (!rst_n || clear) begin
      state      <= IDLE;
      k          <= 4'd0;
      count      <= 9'd0;
      x1         <= 16'sd0;
      p          <= 17'sd0;
      high       <= 22'sd0;
      feat_valid <= 1'b0;
      feat_idx   <= 4'd0;
      feat       <= 8'd0;
      for (j = 0; j < 16; j = j + 1) begin
        low[j]  <= 20'sd0;
        band[j] <= 20'sd0;
        acc[j]  <= 28'd0;
      end
    end else begin
      feat_valid <= 1'b0;
      case (state)
        IDLE:
          if (in_valid) begin
            p     <= diff >>> 1;
            x1    <= in_data;
            k     <= 4'd0;
            state <= LOW;
          end
        LOW: begin
          low[k] <= low_k + step;
          state  <= HIGH;
        end
        HIGH: begin
          high  <= p - low_k - (band_k >>> 2);
          state <= BAND;
        end
        BAND: begin
          band[k] <= band_k + step;
          state   <= ACC;
        end
        ACC: begin
          acc[k] <= acc_k + band_abs;
          k      <= k + 4'd1;                    // wraps to 0 after filter 15
          if (k != 4'd15)            state <= LOW;
          else begin
            count <= count + 9'd1;               // wraps to 0 after 512 samples
            state <= (count == 9'd511) ? OUT : IDLE;
          end
        end
        OUT: begin                               // end of a frame: send 16 loudness values
          feat_valid <= 1'b1;
          feat_idx   <= k;
          feat       <= (acc_k == 28'd0) ? 8'd0 : {msb, below[2:0]};
          acc[k]     <= 28'd0;
          k          <= k + 4'd1;
          if (k == 4'd15) state <= IDLE;
        end
        default: state <= IDLE;
      endcase
    end
  end

endmodule
