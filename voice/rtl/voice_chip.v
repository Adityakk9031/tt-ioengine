/*
 * Demo chip: the IO Engine core with the voice block plugged into its stream port.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Same pins as src/project.v. This is NOT the competition chip; it shows how a block plugs in:
 *   microphone -> engine running i2s_rx.s -> stream port -> voice block -> host reads register 0x03
 */

`default_nettype none

module voice_chip (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  wire        st_valid, st_ready;
  wire [15:0] st_data, st_result;
  wire [7:0]  st_ctrl;

  io_core #(.HAS_STREAM(1)) u_core (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .clk(clk), .rst_n(rst_n),
      .st_valid(st_valid), .st_data(st_data), .st_ready(st_ready),
      .st_ctrl(st_ctrl), .st_result(st_result)
  );

  voice_block u_voice (
      .clk(clk), .rst_n(rst_n),
      .in_valid(st_valid), .in_data(st_data), .in_ready(st_ready),
      .ctrl(st_ctrl), .result(st_result)
  );

  wire _unused = &{ena, 1'b0};

endmodule
