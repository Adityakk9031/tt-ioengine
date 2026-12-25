`default_nettype none
`timescale 1ns / 1ps
// Testbench for the voice block alone.
module tb_block ();
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb_block);
    #1;
  end
  reg         clk, rst_n, in_valid;
  reg  [15:0] in_data;
  reg  [7:0]  ctrl;
  wire        in_ready;
  wire [15:0] result;
  voice_block dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .in_data(in_data),
                   .in_ready(in_ready), .ctrl(ctrl), .result(result));
endmodule
