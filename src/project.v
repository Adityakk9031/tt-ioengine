/*
 * IO Engine: programmable protocol emulator. Tiny Tapeout top module.
 * SPDX-License-Identifier: Apache-2.0
 *
 * This is only the pin wrapper. The design is in io_core.v (docs/ARCHITECTURE.md).
 * The stream port (for a plug-in block, see docs/VOICE.md) is switched off in this chip.
 */

`default_nettype none

module tt_um_adityakk9031_ioengine (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock (60 MHz)
    input  wire       rst_n     // reset_n - low to reset
);

  wire        st_valid;
  wire [15:0] st_data;
  wire [7:0]  st_ctrl;

  io_core #(.HAS_STREAM(0)) u_core (
      .ui_in    (ui_in),
      .uo_out   (uo_out),
      .uio_in   (uio_in),
      .uio_out  (uio_out),
      .uio_oe   (uio_oe),
      .clk      (clk),
      .rst_n    (rst_n),
      .st_valid (st_valid),
      .st_data  (st_data),
      .st_ready (1'b1),
      .st_ctrl  (st_ctrl),
      .st_result(16'h0000)
  );

  // List all unused signals to prevent warnings
  wire _unused = &{ena, st_valid, st_data, st_ctrl, 1'b0};

endmodule
