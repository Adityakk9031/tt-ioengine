/*
 * Empty declaration ("black box") of the IHP SRAM macro used by rec_buffer.v.
 * SPDX-License-Identifier: Apache-2.0
 *
 * The chip tools only need to know the macro's pins: the layout of the macro comes
 * ready-made from the PDK (MACROS in src/config.json). The tests use IHP's simulation
 * model in test/sram_model instead, so this file is skipped when SIM is defined.
 * Pin list as in Tiny Tapeout's ttihp-cmos5l-sram-example (there for the 256x16 macro).
 */

`default_nettype none

`ifndef SIM
/* verilator lint_off UNDRIVEN */
/* verilator lint_off UNUSEDSIGNAL */
(* blackbox *)
module RM_IHPSG13_1P_1024x32_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,       // memory enable
    input  wire        A_WEN,       // write enable
    input  wire        A_REN,       // read enable
    input  wire [9:0]  A_ADDR,
    input  wire [31:0] A_DIN,
    input  wire        A_DLY,       // must be tied to 1
    output wire [31:0] A_DOUT,
    input  wire [31:0] A_BM,        // bit mask: 1 = write this bit
    input  wire        A_BIST_CLK,  // built-in self test port (not used)
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [9:0]  A_BIST_ADDR,
    input  wire [31:0] A_BIST_DIN,
    input  wire [31:0] A_BIST_BM
);
endmodule
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on UNDRIVEN */
`endif
