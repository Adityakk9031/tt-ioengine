/*
 * SPI target (mode 0, 8-bit bytes, highest bit first) for the host link.
 * SPDX-License-Identifier: Apache-2.0
 *
 * The host's pins are not in step with our clock, so each one goes through
 * 2 flip-flops first (synchronizer). A third flop keeps the previous value,
 * so we can see edges. This means SCK must be at most about 6 MHz (60 MHz / 10).
 *
 * - On each SCK rising edge we read one MOSI bit. After 8 bits, rx_byte is
 *   ready and rx_valid is 1 for one cycle.
 * - On each SCK falling edge we move MISO to the next bit. After a byte ends,
 *   the next reply byte is taken from tx_byte (it must be ready by then).
 * - start is 1 for one cycle when CS goes low (a new command begins).
 */

`default_nettype none

module spi_target (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       sck_pin,
    input  wire       cs_n_pin,
    input  wire       mosi_pin,
    output wire       miso,
    output reg  [7:0] rx_byte,
    output reg        rx_valid,
    output reg        start,
    input  wire [7:0] tx_byte
);

  reg [2:0] sck_s;   // [1:0] synchronizer, [2] previous value
  reg [2:0] cs_s;
  reg [1:0] mosi_s;

  wire sck_rise = sck_s[1] & ~sck_s[2];
  wire sck_fall = ~sck_s[1] & sck_s[2];
  wire cs_fall  = ~cs_s[1] & cs_s[2];
  wire selected = ~cs_s[1];

  reg [2:0] bit_cnt;    // bits received in the current byte
  reg [6:0] shift_in;   // bits received so far
  reg [7:0] shift_out;  // MISO is the top bit

  assign miso = shift_out[7];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sck_s     <= 3'b000;
      cs_s      <= 3'b111;
      mosi_s    <= 2'b00;
      bit_cnt   <= 3'd0;
      shift_in  <= 7'd0;
      shift_out <= 8'd0;
      rx_byte   <= 8'd0;
      rx_valid  <= 1'b0;
      start     <= 1'b0;
    end else begin
      sck_s    <= {sck_s[1:0], sck_pin};
      cs_s     <= {cs_s[1:0], cs_n_pin};
      mosi_s   <= {mosi_s[0], mosi_pin};
      rx_valid <= 1'b0;
      start    <= 1'b0;

      if (cs_fall) begin
        // New command: start counting bits from 0.
        start     <= 1'b1;
        bit_cnt   <= 3'd0;
        shift_out <= 8'd0;
      end else if (selected && sck_rise) begin
        // Read one MOSI bit.
        shift_in <= {shift_in[5:0], mosi_s[1]};
        bit_cnt  <= bit_cnt + 3'd1;
        if (bit_cnt == 3'd7) begin
          rx_byte  <= {shift_in, mosi_s[1]};
          rx_valid <= 1'b1;
        end
      end else if (selected && sck_fall) begin
        // Next MISO bit. At the start of a byte (bit_cnt wrapped to 0), load the reply byte.
        if (bit_cnt == 3'd0) shift_out <= tx_byte;
        else                 shift_out <= {shift_out[6:0], 1'b0};
      end
    end
  end

endmodule
