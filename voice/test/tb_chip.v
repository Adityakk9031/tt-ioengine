`default_nettype none
`timescale 1ns / 1ps

/* Testbench: the chip plus a model of the board around it.

   Each input pin has its own 1-bit reg, so different Python models
   (host, UART, SPI device, I2C sensor) never overwrite each other's pins.

   uio pins: each has a pull-up resistor. The chip drives a pin when uio_oe=1.
   A Python device can pull a pin low with uio_lowN = 1 (open-drain, like I2C).
*/
module tb_chip ();

  // Dump the signals to a FST file. You can view it with gtkwave or surfer.
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(1, tb_chip);
    $dumpvars(1, tb_chip.user_project);  // pins and stream port only: these runs are long
    #1;
  end

  reg clk;
  reg rst_n;
  reg ena;

  // Host link pins, driven by the Python host model (the board's RP2350).
  reg host_sck;
  reg host_cs_n;
  reg host_mosi;

  // Dedicated input pins ui[7:3], driven by Python device models.
  reg in3, in4, in5, in6, in7;

  // External devices pulling uio pins low.
  reg uio_low0, uio_low1, uio_low2, uio_low3, uio_low4, uio_low5, uio_low6, uio_low7;

  wire [7:0] ui_in = {in7, in6, in5, in4, in3, host_mosi, host_cs_n, host_sck};
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  // What each uio pin really is: driven by the chip, or pulled up (1); a device pulling low wins.
  wire [7:0] uio_ext_low = {uio_low7, uio_low6, uio_low5, uio_low4, uio_low3, uio_low2, uio_low1, uio_low0};
  wire [7:0] uio_in = ((uio_oe & uio_out) | ~uio_oe) & ~uio_ext_low;

  // 1-bit names, so Python can wait for edges on single pins.
  wire host_miso = uo_out[0];
  wire uo1 = uo_out[1];
  wire uo2 = uo_out[2];
  wire uo3 = uo_out[3];
  wire uo4 = uo_out[4];
  wire io0 = uio_in[0];
  wire io1 = uio_in[1];
  // Buses as one signal, so a Python model can wait for "any change" with a single trigger.
  wire [1:0] i2c_bus = {io1, io0};  // {SCL, SDA}
  wire [1:0] spi_bus = {uo3, uo1};  // {CS, SCK}

  // The chip top module:
  voice_chip user_project (
      .ui_in  (ui_in),    // Dedicated inputs
      .uo_out (uo_out),   // Dedicated outputs
      .uio_in (uio_in),   // IOs: Input path
      .uio_out(uio_out),  // IOs: Output path
      .uio_oe (uio_oe),   // IOs: Enable path (active high: 0=input, 1=output)
      .ena    (ena),      // enable - goes high when design is selected
      .clk    (clk),      // clock
      .rst_n  (rst_n)     // not reset
  );

  // Golden reference: the hard-wired UART transmitter from step 1.
  // It is NOT in the chip any more; the tests compare the engine's UART against it.
  reg        ref_start;
  reg [7:0]  ref_data;
  reg [15:0] ref_clks;
  wire       ref_tx;
  wire       ref_busy;

  uart_tx ref_uart (
      .clk         (clk),
      .rst_n       (rst_n),
      .clks_per_bit(ref_clks),
      .start       (ref_start),
      .data_in     (ref_data),
      .tx          (ref_tx),
      .busy        (ref_busy)
  );

endmodule
