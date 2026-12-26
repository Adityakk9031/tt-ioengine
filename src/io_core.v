/*
 * IO Engine core: everything in the chip except the Tiny Tapeout pin wrapper (project.v).
 * SPDX-License-Identifier: Apache-2.0
 *
 * Blocks (docs/ARCHITECTURE.md):
 *   host link   : SPI target on ui[0..2] / uo[0]; loads programs, settings, FIFO data
 *   prog_mem    : 64 x 16-bit program memory, one for each engine
 *   engine 0, 1 : run protocol programs (docs/ISA.md)
 *   FIFOs       : 4 words each way between the host and each engine
 *   recorder    : logs pin changes with timestamps (32 entries, or 1056 with its SRAM macro)
 *   stream port : optional (HAS_STREAM = 1). Sends an engine's PUSH words to a plug-in
 *                 block next to the core instead of to the host, and lets the host read
 *                 the block's 16-bit answer. A word moves when st_valid and st_ready are 1.
 *
 * Pin numbers used by the engines and the recorder:
 *   0..7  = uio[0..7]   (read and write; bidirectional, can be open-drain)
 *   8..14 = uo[1..7] when writing,  8..12 = ui[3..7] when reading
 */

`default_nettype none

module io_core #(
    parameter HAS_STREAM = 0    // 1 = the stream port can be used
) (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       clk,      // clock (60 MHz)
    input  wire       rst_n,    // reset_n - low to reset
    // stream port (docs/ARCHITECTURE.md)
    output wire        st_valid,  // st_data holds a word
    output wire [15:0] st_data,
    input  wire        st_ready,  // the block can take a word
    output wire [7:0]  st_ctrl,   // free settings bits for the block
    input  wire [15:0] st_result  // the block's answer, read by the host
);

  // ---------------- reset ----------------
  // Reset starts at once (even without a clock) but ends on a clock edge, so that all
  // flip-flops leave reset together. Everything below uses rst_sync_n.
  reg rst_s1, rst_sync_n;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      rst_s1     <= 1'b0;
      rst_sync_n <= 1'b0;
    end else begin
      rst_s1     <= 1'b1;
      rst_sync_n <= rst_s1;
    end
  end

  // ---------------- input pins: 2-flop synchronizer ----------------
  wire [15:0] pins_raw = {3'b000, ui_in[7:3], uio_in};
  reg  [15:0] pins_s1, pins_in;

  always @(posedge clk or negedge rst_sync_n) begin
    if (!rst_sync_n) begin
      pins_s1 <= 16'd0;
      pins_in <= 16'd0;
    end else begin
      pins_s1 <= pins_raw;
      pins_in <= pins_s1;
    end
  end

  // ---------------- host link ----------------
  wire [7:0]  rx_byte, tx_byte;
  wire        rx_valid, link_start, host_miso;

  spi_target u_spi (
      .clk     (clk),
      .rst_n   (rst_sync_n),
      .sck_pin (ui_in[0]),
      .cs_n_pin(ui_in[1]),
      .mosi_pin(ui_in[2]),
      .miso    (host_miso),
      .rx_byte (rx_byte),
      .rx_valid(rx_valid),
      .start   (link_start),
      .tx_byte (tx_byte)
  );

  wire        prog_we;
  wire        prog_rd;
  wire [6:0]  prog_waddr, prog_raddr_h;
  wire [15:0] prog_wdata, prog_rdata_h;
  wire [1:0]  run;
  wire [5:0]  e0_start, e1_start;
  wire [15:0] e0_pincfg, e1_pincfg, e0_poly, e1_poly;
  wire [1:0]  e0_shift, e1_shift;
  wire [11:0] rec_ctrl;
  wire [15:0] rec_trig, rec_status;
  wire        rec_arm, rec_pop;
  wire [10:0] rec_count;
  wire [23:0] rec_head;
  wire [1:0]  host_push, host_pop;
  wire [15:0] host_wdata;

  // Engine-side signals (two of everything).
  wire [5:0]  pc0, pc1, fetch0, fetch1;
  wire [15:0] instr0, instr1;
  wire [15:0] out0, out1, dir0, dir1;
  wire [15:0] x0, x1, y0, y1, crc0, crc1;
  wire [15:0] txd0, txd1, rxd0, rxd1, rxh0, rxh1;
  wire        txe0, txe1, txpop0, txpop1, rxf0, rxf1, rxpush0, rxpush1;
  wire [2:0]  txl0, txl1, rxl0, rxl1;

  wire [9:0] stream_cfg;  // [0] on, [1] which engine, [9:2] st_ctrl

  host_link #(.HAS_STREAM(HAS_STREAM)) u_host (
      .clk       (clk),
      .rst_n     (rst_sync_n),
      .rx_byte   (rx_byte),
      .rx_valid  (rx_valid),
      .start     (link_start),
      .tx_byte   (tx_byte),
      .prog_we   (prog_we),
      .prog_waddr(prog_waddr),
      .prog_wdata(prog_wdata),
      .prog_rd   (prog_rd),
      .prog_raddr(prog_raddr_h),
      .prog_rdata(prog_rdata_h),
      .run       (run),
      .e0_start  (e0_start),
      .e0_pincfg (e0_pincfg),
      .e0_shift  (e0_shift),
      .e0_poly   (e0_poly),
      .e1_start  (e1_start),
      .e1_pincfg (e1_pincfg),
      .e1_shift  (e1_shift),
      .e1_poly   (e1_poly),
      .stream_cfg(stream_cfg),
      .st_result (st_result),
      .rec_ctrl  (rec_ctrl),
      .rec_trig  (rec_trig),
      .rec_arm   (rec_arm),
      .e0_status ({2'd0, pc0, 1'b0, rxl0, 1'b0, txl0}),
      .e0_x      (x0),
      .e0_y      (y0),
      .e0_crc    (crc0),
      .e1_status ({2'd0, pc1, 1'b0, rxl1, 1'b0, txl1}),
      .e1_x      (x1),
      .e1_y      (y1),
      .e1_crc    (crc1),
      .rec_status(rec_status),
      .rec_count (rec_count),
      .fifo_push (host_push),
      .fifo_wdata(host_wdata),
      .fifo_pop  (host_pop),
      .fifo0_head(rxh0),
      .fifo1_head(rxh1),
      .rec_pop   (rec_pop),
      .rec_head  (rec_head)
  );

  // ---------------- program memory ----------------
  // Each engine has its own 64 words. For the host they are one list of 128 words:
  // 0..63 = engine 0, 64..127 = engine 1 (address bit 6 chooses).
  prog_mem u_mem0 (
      .clk  (clk),
      .rst_n(rst_sync_n),
      .we   (prog_we && !prog_waddr[6]),
      .waddr(prog_waddr[5:0]),
      .wdata(prog_wdata),
      .raddr(fetch0),
      .rdata(instr0)
  );

  prog_mem u_mem1 (
      .clk  (clk),
      .rst_n(rst_sync_n),
      .we   (prog_we && prog_waddr[6]),
      .waddr(prog_waddr[5:0]),
      .wdata(prog_wdata),
      .raddr(fetch1),
      .rdata(instr1)
  );

  // The host reads a program through the engine's own read port. A stopped engine always looks at its
  // start address, so while the host reads we give it the host's address instead.
  // (This costs a running engine no time.) The host reads 0 from the memory of a running engine.
  wire [5:0] start0 = (prog_rd && !prog_raddr_h[6]) ? prog_raddr_h[5:0] : e0_start;
  wire [5:0] start1 = (prog_rd &&  prog_raddr_h[6]) ? prog_raddr_h[5:0] : e1_start;
  assign prog_rdata_h = prog_raddr_h[6] ? (run[1] ? 16'd0 : instr1)
                                        : (run[0] ? 16'd0 : instr0);

  // ---------------- stream port ----------------
  // The chosen engine sees "full" when the block is not ready, and its words skip the FIFO.
  wire to_st0 = stream_cfg[0] && !stream_cfg[1];
  wire to_st1 = stream_cfg[0] &&  stream_cfg[1];
  assign st_valid = (to_st0 && rxpush0) || (to_st1 && rxpush1);
  assign st_data  = to_st1 ? rxd1 : rxd0;
  assign st_ctrl  = stream_cfg[9:2];

  // ---------------- FIFOs: host -> engine (tx) and engine -> host (rx) ----------------
  fifo #(.WIDTH(16), .ABITS(2)) u_tx0 (.clk(clk), .rst_n(rst_sync_n), .clear(1'b0),
      .push(host_push[0]), .din(host_wdata), .pop(txpop0), .head(txd0), .empty(txe0), .full(), .level(txl0));
  fifo #(.WIDTH(16), .ABITS(2)) u_tx1 (.clk(clk), .rst_n(rst_sync_n), .clear(1'b0),
      .push(host_push[1]), .din(host_wdata), .pop(txpop1), .head(txd1), .empty(txe1), .full(), .level(txl1));
  fifo #(.WIDTH(16), .ABITS(2)) u_rx0 (.clk(clk), .rst_n(rst_sync_n), .clear(1'b0),
      .push(rxpush0 && !to_st0), .din(rxd0), .pop(host_pop[0]), .head(rxh0), .empty(), .full(rxf0), .level(rxl0));
  fifo #(.WIDTH(16), .ABITS(2)) u_rx1 (.clk(clk), .rst_n(rst_sync_n), .clear(1'b0),
      .push(rxpush1 && !to_st1), .din(rxd1), .pop(host_pop[1]), .head(rxh1), .empty(), .full(rxf1), .level(rxl1));

  // ---------------- the two engines ----------------
  engine u_eng0 (
      .clk(clk), .rst_n(rst_sync_n), .run(run[0]),
      .start_addr(start0), .pincfg(e0_pincfg), .shiftcfg(e0_shift), .crc_poly(e0_poly),
      .pc(pc0), .fetch_addr(fetch0), .fetch_data(instr0),
      .pins_in(pins_in), .pins_out(out0), .pins_dir(dir0),
      .txf_empty(txe0), .txf_data(txd0), .txf_pop(txpop0),
      .rxf_full(to_st0 ? !st_ready : rxf0), .rxf_data(rxd0), .rxf_push(rxpush0),
      .x_out(x0), .y_out(y0), .crc_out(crc0)
  );

  engine u_eng1 (
      .clk(clk), .rst_n(rst_sync_n), .run(run[1]),
      .start_addr(start1), .pincfg(e1_pincfg), .shiftcfg(e1_shift), .crc_poly(e1_poly),
      .pc(pc1), .fetch_addr(fetch1), .fetch_data(instr1),
      .pins_in(pins_in), .pins_out(out1), .pins_dir(dir1),
      .txf_empty(txe1), .txf_data(txd1), .txf_pop(txpop1),
      .rxf_full(to_st1 ? !st_ready : rxf1), .rxf_data(rxd1), .rxf_push(rxpush1),
      .x_out(x1), .y_out(y1), .crc_out(crc1)
  );

  // ---------------- output pins ----------------
  // A pin is driven if either engine drives it. Its value is the driving engine's value.
  // (If both drive the same pin, the values are ORed: don't do that.)
  wire [15:0] drive = dir0 | dir1;
  wire [15:0] value = (out0 & dir0) | (out1 & dir1);

  assign uio_oe  = drive[7:0];
  assign uio_out = value[7:0];
  assign uo_out  = {value[14:8], host_miso};

  // ---------------- recorder ----------------
  recorder u_rec (
      .clk     (clk),
      .rst_n   (rst_sync_n),
      .pins_in (pins_in),
      .pins_out(value),
      .ctrl    (rec_ctrl),
      .trig    (rec_trig),
      .arm     (rec_arm),
      .pop     (rec_pop),
      .head    (rec_head),
      .status  (rec_status),
      .count   (rec_count)
  );

  // List all unused inputs to prevent warnings
  wire _unused = &{drive[15], value[15], 1'b0};

endmodule
