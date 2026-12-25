/*
 * UART transmitter, 8N1 (8 data bits, no parity, 1 stop bit).
 * SPDX-License-Identifier: Apache-2.0
 *
 * A frame is 10 bits, each `clks_per_bit` clock cycles long:
 *   start bit (0), data bit 0 ... data bit 7 (lowest first), stop bit (1).
 * The line is 1 when nothing is being sent.
 *
 * clks_per_bit = clock frequency / baud. At 60 MHz: 9600 baud -> 6250, 115200 -> 521.
 * Must be at least 2.
 */

`default_nettype none

module uart_tx (
    input  wire        clk,
    input  wire        rst_n,         // low = reset
    input  wire [15:0] clks_per_bit,  // length of one bit in clock cycles
    input  wire        start,         // 1 = send data_in (ignored while busy)
    input  wire [7:0]  data_in,       // byte to send
    output reg         tx,            // the UART line
    output wire        busy           // 1 while a frame is being sent
);

  reg [8:0]  shift;       // bits still to send after the current one (data, then stop)
  reg [3:0]  bits_left;   // how many bits of the frame are left, counting the current one
  reg [15:0] bit_timer;   // counts down the clock cycles of the current bit

  // We are busy whenever some bits are left to send.
  assign busy = (bits_left != 4'd0);

  always @(posedge clk) begin
    if (!rst_n) begin
      // Reset: line idle (1), nothing to send.
      tx        <= 1'b1;
      shift     <= 9'h1FF;
      bits_left <= 4'd0;
      bit_timer <= 16'd0;
    end else if (bits_left == 4'd0) begin
      // Idle: wait for start.
      tx <= 1'b1;
      if (start) begin
        tx        <= 1'b0;                  // send the start bit now
        shift     <= {1'b1, data_in};       // then data bits, then the stop bit (1)
        bits_left <= 4'd10;                 // start + 8 data + stop
        bit_timer <= clks_per_bit - 16'd1;  // this bit lasts clks_per_bit cycles
      end
    end else if (bit_timer != 16'd0) begin
      // Still inside the current bit: just count down.
      bit_timer <= bit_timer - 16'd1;
    end else begin
      // Current bit is done: move to the next bit.
      tx        <= shift[0];                // next bit goes on the line
      shift     <= {1'b1, shift[8:1]};      // shift right, fill with 1s (idle level)
      bits_left <= bits_left - 4'd1;
      bit_timer <= clks_per_bit - 16'd1;
    end
  end

endmodule
