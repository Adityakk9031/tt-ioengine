/*
 * Host link: understands the commands the board's microcontroller sends over SPI,
 * and holds all the settings registers.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Every command is: [command byte] [argument byte] [data bytes ...]  (one CS low per command)
 *   0x01 WRITE_PROG  arg = address   data = 16-bit words (high byte first), address goes up by 1 each word
 *   0x02 READ_PROG   arg = address   send 2 dummy bytes per word, get the words back
 *   0x03 WRITE_REG   arg = register  data = 16-bit values, register number goes up by 1 each value
 *   0x04 READ_REG    arg = register  send 2 dummy bytes per value
 *   0x05 FIFO_WRITE  arg = engine    data = 16-bit words for that engine (dropped if its FIFO is full)
 *   0x06 FIFO_READ   arg = engine    send 2 dummy bytes per word (check the level in STATUS first)
 *   0x07 REC_READ    arg = 0         send 3 dummy bytes per recorder entry: pins, time high, time low
 * The register map is in docs/ARCHITECTURE.md.
 */

`default_nettype none

module host_link #(
    parameter HAS_STREAM = 0         // 1 = registers 0x02 / 0x03 (stream port) exist
) (
    input  wire        clk,
    input  wire        rst_n,
    // from / to the SPI target
    input  wire [7:0]  rx_byte,
    input  wire        rx_valid,
    input  wire        start,
    output reg  [7:0]  tx_byte,
    // program memory
    output wire        prog_we,
    output wire [6:0]  prog_waddr,   // [6] = which engine's memory, [5:0] = word
    output wire [15:0] prog_wdata,
    output wire        prog_rd,      // 1: the host is reading program memory now
    output wire [6:0]  prog_raddr,
    input  wire [15:0] prog_rdata,
    // settings
    output reg  [1:0]  run,          // run[e] = 1: engine e is running
    output reg  [5:0]  e0_start,
    output reg  [15:0] e0_pincfg,
    output reg  [1:0]  e0_shift,
    output reg  [15:0] e0_poly,
    output reg  [5:0]  e1_start,
    output reg  [15:0] e1_pincfg,
    output reg  [1:0]  e1_shift,
    output reg  [15:0] e1_poly,
    output reg  [9:0]  stream_cfg,   // [0] on, [1] engine, [9:2] settings for the plug-in block
    input  wire [15:0] st_result,    // answer of the plug-in block
    output reg  [11:0] rec_ctrl,
    output reg  [15:0] rec_trig,
    output wire        rec_arm,      // 1 for one cycle: clear the recorder and arm it
    // things the host can read
    input  wire [15:0] e0_status,
    input  wire [15:0] e0_x,
    input  wire [15:0] e0_y,
    input  wire [15:0] e0_crc,
    input  wire [15:0] e1_status,
    input  wire [15:0] e1_x,
    input  wire [15:0] e1_y,
    input  wire [15:0] e1_crc,
    input  wire [15:0] rec_status,
    input  wire [10:0] rec_count,    // all recorder entries waiting
    // FIFOs: host -> engines, engines -> host
    output wire [1:0]  fifo_push,
    output wire [15:0] fifo_wdata,
    output wire [1:0]  fifo_pop,
    input  wire [15:0] fifo0_head,
    input  wire [15:0] fifo1_head,
    // recorder buffer
    output wire        rec_pop,
    input  wire [23:0] rec_head
);

  localparam [15:0] CHIP_ID = 16'h1E01;

  localparam [7:0] CMD_WRITE_PROG = 8'h01, CMD_READ_PROG = 8'h02,
                   CMD_WRITE_REG  = 8'h03, CMD_READ_REG  = 8'h04,
                   CMD_FIFO_WRITE = 8'h05, CMD_FIFO_READ = 8'h06,
                   CMD_REC_READ   = 8'h07;

  localparam [1:0] S_CMD = 2'd0, S_ARG = 2'd1, S_DATA = 2'd2;

  reg [1:0] state;
  reg [7:0] cmd;
  reg [7:0] ptr;        // address / register / engine number
  reg [1:0] phase;      // which byte of the current word
  reg [7:0] hi;         // high byte of an incoming word
  reg       load_next;  // load the first byte of the next word into tx_byte

  wire is_write = (cmd == CMD_WRITE_PROG) || (cmd == CMD_WRITE_REG) || (cmd == CMD_FIFO_WRITE);
  wire is_rec   = (cmd == CMD_REC_READ);
  wire [1:0] last_phase = is_rec ? 2'd2 : 2'd1;

  // A whole data word has just arrived (writes) / has just been sent (reads).
  wire word_in   = rx_valid && (state == S_DATA) && is_write && (phase == 2'd1);
  wire word_sent = rx_valid && (state == S_DATA) && !is_write && (phase == last_phase);

  // ---- writes ----
  assign prog_we    = word_in && (cmd == CMD_WRITE_PROG);
  assign prog_waddr = ptr[6:0];
  assign prog_wdata = {hi, rx_byte};
  assign fifo_wdata = {hi, rx_byte};
  assign fifo_push  = (word_in && (cmd == CMD_FIFO_WRITE)) ? (ptr[0] ? 2'b10 : 2'b01) : 2'b00;
  wire   reg_we     = word_in && (cmd == CMD_WRITE_REG);
  assign rec_arm    = reg_we && (ptr == 8'h40) && rx_byte[0];

  // ---- reads ----
  // While the argument byte arrives, read at the argument itself; later, at ptr.
  wire [7:0] raddr = (state == S_ARG) ? rx_byte : ptr;
  assign prog_raddr = raddr[6:0];
  assign prog_rd    = (cmd == CMD_READ_PROG) && (state != S_CMD);
  assign fifo_pop   = (word_sent && (cmd == CMD_FIFO_READ)) ? (ptr[0] ? 2'b10 : 2'b01) : 2'b00;
  assign rec_pop    = word_sent && is_rec;

  reg [15:0] reg_rdata;
  always @(*) begin
    case (raddr)
      8'h00:   reg_rdata = CHIP_ID;
      8'h01:   reg_rdata = {14'd0, run};
      8'h02:   reg_rdata = {stream_cfg[9:2], 6'd0, stream_cfg[1:0]};
      8'h03:   reg_rdata = (HAS_STREAM != 0) ? st_result : 16'h0000;
      8'h10:   reg_rdata = {10'd0, e0_start};
      8'h11:   reg_rdata = e0_pincfg;
      8'h12:   reg_rdata = {14'd0, e0_shift};
      8'h13:   reg_rdata = e0_poly;
      8'h14:   reg_rdata = e0_status;
      8'h15:   reg_rdata = e0_x;
      8'h16:   reg_rdata = e0_y;
      8'h17:   reg_rdata = e0_crc;
      8'h20:   reg_rdata = {10'd0, e1_start};
      8'h21:   reg_rdata = e1_pincfg;
      8'h22:   reg_rdata = {14'd0, e1_shift};
      8'h23:   reg_rdata = e1_poly;
      8'h24:   reg_rdata = e1_status;
      8'h25:   reg_rdata = e1_x;
      8'h26:   reg_rdata = e1_y;
      8'h27:   reg_rdata = e1_crc;
      8'h40:   reg_rdata = {4'd0, rec_ctrl};
      8'h41:   reg_rdata = rec_trig;
      8'h42:   reg_rdata = rec_status;
      8'h43:   reg_rdata = {5'd0, rec_count};
      default: reg_rdata = 16'h0000;
    endcase
  end

  // The value being read, as 3 bytes (only recorder entries use the top byte).
  reg [23:0] rdata;
  always @(*) begin
    case (cmd)
      CMD_READ_PROG: rdata = {8'd0, prog_rdata};
      CMD_READ_REG:  rdata = {8'd0, reg_rdata};
      CMD_FIFO_READ: rdata = {8'd0, raddr[0] ? fifo1_head : fifo0_head};
      CMD_REC_READ:  rdata = rec_head;
      default:       rdata = 24'd0;
    endcase
  end

  // Byte number k of the value (16-bit values skip the top byte).
  function [7:0] byte_of;
    input [23:0] v;
    input [1:0]  k;
    input        three;
    reg   [1:0]  sel;
    begin
      sel = three ? k : k + 2'd1;
      case (sel)
        2'd0:    byte_of = v[23:16];
        2'd1:    byte_of = v[15:8];
        default: byte_of = v[7:0];
      endcase
    end
  endfunction

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state     <= S_CMD;
      cmd       <= 8'd0;
      ptr       <= 8'd0;
      phase     <= 2'd0;
      hi        <= 8'd0;
      load_next <= 1'b0;
      tx_byte   <= 8'd0;
      run       <= 2'b00;
      e0_start  <= 6'd0;
      e0_pincfg <= 16'd0;
      e0_shift  <= 2'd0;
      e0_poly   <= 16'd0;
      e1_start  <= 6'd0;
      e1_pincfg <= 16'd0;
      e1_shift  <= 2'd0;
      e1_poly   <= 16'd0;
      stream_cfg <= 10'd0;
      rec_ctrl  <= 12'd0;
      rec_trig  <= 16'd0;
    end else begin
      if (load_next) begin
        tx_byte   <= byte_of(rdata, 2'd0, is_rec);
        load_next <= 1'b0;
      end

      if (start) begin
        state   <= S_CMD;
        phase   <= 2'd0;
        tx_byte <= 8'd0;
      end else if (rx_valid) begin
        case (state)
          S_CMD: begin
            cmd   <= rx_byte;
            state <= S_ARG;
          end
          S_ARG: begin
            ptr     <= rx_byte;
            state   <= S_DATA;
            phase   <= 2'd0;
            tx_byte <= byte_of(rdata, 2'd0, is_rec);  // first byte of a read
          end
          default: begin  // S_DATA
            if (is_write) begin
              if (phase == 2'd0) begin
                hi    <= rx_byte;
                phase <= 2'd1;
              end else begin
                phase <= 2'd0;
                if (cmd != CMD_FIFO_WRITE) ptr <= ptr + 8'd1;
              end
            end else if (phase == last_phase) begin
              // Whole word sent: move to the next one (FIFO / recorder pop themselves).
              phase     <= 2'd0;
              load_next <= 1'b1;
              if (cmd == CMD_READ_PROG || cmd == CMD_READ_REG) ptr <= ptr + 8'd1;
            end else begin
              phase   <= phase + 2'd1;
              tx_byte <= byte_of(rdata, phase + 2'd1, is_rec);
            end
          end
        endcase
      end

      // Register writes.
      if (reg_we) begin
        case (ptr)
          8'h01: run       <= rx_byte[1:0];
          8'h02: if (HAS_STREAM != 0) stream_cfg <= {hi, rx_byte[1:0]};
          8'h10: e0_start  <= rx_byte[5:0];
          8'h11: e0_pincfg <= {hi, rx_byte};
          8'h12: e0_shift  <= rx_byte[1:0];
          8'h13: e0_poly   <= {hi, rx_byte};
          8'h20: e1_start  <= rx_byte[5:0];
          8'h21: e1_pincfg <= {hi, rx_byte};
          8'h22: e1_shift  <= rx_byte[1:0];
          8'h23: e1_poly   <= {hi, rx_byte};
          8'h40: rec_ctrl  <= {hi[3:0], rx_byte};
          8'h41: rec_trig  <= {hi, rx_byte};
          default: ;
        endcase
      end
    end
  end

endmodule
