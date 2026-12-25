/*
 * Engine: a tiny processor that runs protocol programs. See docs/ISA.md.
 * SPDX-License-Identifier: Apache-2.0
 *
 * Every clock cycle it runs one instruction, and at the same time reads the next one from
 * the program memory into `instr` (doing both one after the other is too slow for 60 MHz).
 * Most instructions take 1 cycle. WAIT, DELAY, PULL (FIFO empty) and PUSH (FIFO full) can hold the
 * engine on the same instruction for more cycles.
 *
 * Pins are numbered 0..15 (docs/ARCHITECTURE.md). The engine keeps its own
 * output value and direction for all 16 pins; the top module combines engines.
 * Pin groups, set by the host:
 *   SET  writes 4 pins starting at set_base (with a mask)
 *   OUT  writes n pins starting at out_base
 *   IN, WAIT and JMP PIN read pins counted from in_base
 */

`default_nettype none

module engine (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        run,          // 0 = stopped: held at start_addr, all pins released
    // settings from the host
    input  wire [5:0]  start_addr,
    input  wire [15:0] pincfg,       // [3:0] out_base, [7:4] set_base, [11:8] in_base, [15:12] jmp_pin
    input  wire [1:0]  shiftcfg,     // [0] OUT takes the highest bits first, [1] IN shifts left
    input  wire [15:0] crc_poly,
    // program memory
    output wire [5:0]  pc,           // the instruction running now (for the host)
    output reg  [5:0]  fetch_addr,   // the instruction to run next
    input  wire [15:0] fetch_data,
    // pins
    input  wire [15:0] pins_in,      // already synchronized
    output reg  [15:0] pins_out,
    output reg  [15:0] pins_dir,     // 1 = this engine drives the pin
    // FIFO from the host
    input  wire        txf_empty,
    input  wire [15:0] txf_data,
    output wire        txf_pop,
    // FIFO to the host
    input  wire        rxf_full,
    output wire [15:0] rxf_data,
    output wire        rxf_push,
    // for the host to read (debug)
    output wire [15:0] x_out,
    output wire [15:0] y_out,
    output wire [15:0] crc_out
);

  // ---------------- registers ----------------
  reg [5:0]  pc_r;
  reg [15:0] instr;      // the instruction running now = program memory at pc_r
  reg [15:0] x, y;
  reg [15:0] osr;        // output shift register
  reg [15:0] isr;        // input shift register
  reg [15:0] crc;
  reg [4:0]  osr_cnt;    // bits left in OSR (0..16)
  reg        delaying;   // in the middle of a DELAY
  reg [12:0] delay_cnt;  // cycles left in the DELAY
  reg [15:0] prev_in;    // pins one cycle ago (for WAIT RISE / FALL)

  assign pc       = pc_r;
  assign x_out    = x;
  assign y_out    = y;
  assign crc_out  = crc;
  assign rxf_data = isr;

  wire [3:0] out_base = pincfg[3:0];
  wire [3:0] set_base = pincfg[7:4];
  wire [3:0] in_base  = pincfg[11:8];
  wire [3:0] jmp_pin  = pincfg[15:12];
  wire       out_msb  = shiftcfg[0];
  wire       in_msb   = shiftcfg[1];

  // ---------------- helpers ----------------
  // Rotate left / right: moves pin 0 of a group to pin `s` and back.
  function [15:0] rotl;
    input [15:0] v;
    input [3:0]  s;
    reg   [31:0] t;
    begin
      t    = {v, v} << s;
      rotl = t[31:16];
    end
  endfunction

  function [15:0] rotr;
    input [15:0] v;
    input [3:0]  s;
    reg   [31:0] t;
    begin
      t    = {v, v} >> s;
      rotr = t[15:0];
    end
  endfunction

  function [15:0] bitrev;
    input [15:0] v;
    integer i;
    begin
      for (i = 0; i < 16; i = i + 1) bitrev[i] = v[15 - i];
    end
  endfunction

  // ---------------- decode ----------------
  wire [2:0] op = instr[15:13];
  localparam [2:0] OP_JMP = 3'd0, OP_WAIT = 3'd1, OP_SET = 3'd2, OP_OUT = 3'd3,
                   OP_IN  = 3'd4, OP_DELAY = 3'd5, OP_FIFO = 3'd6, OP_MOV = 3'd7;

  wire [5:0]  pc_next = pc_r + 6'd1;
  wire [15:0] in_rel   = rotr(pins_in, in_base);  // input pins counted from in_base
  wire [15:0] prev_rel = rotr(prev_in, in_base);

  // Bit count for OUT and IN: 1..16, and a mask with that many 1s.
  wire [4:0]  n     = {1'b0, instr[3:0]} + 5'd1;
  wire [15:0] nmask = (n == 5'd16) ? 16'hFFFF : ((16'd1 << n) - 16'd1);

  // OUT: the bits that leave OSR, and what is left in OSR.
  wire [15:0] out_bits = (out_msb ? (osr >> (5'd16 - n)) : osr) & nmask;
  wire [15:0] osr_left = out_msb ? (osr << n) : (osr >> n);
  wire [4:0]  osr_cnt_left = (osr_cnt > n) ? (osr_cnt - n) : 5'd0;

  // Source for MOV (bits 8:6). Written as always @(*), not as a function: a function
  // that reads x, y, ... inside is not re-evaluated by the simulator when they change.
  reg [15:0] mov_src;
  always @(*) begin
    case (instr[8:6])
      3'd0:    mov_src = in_rel;
      3'd1:    mov_src = x;
      3'd2:    mov_src = y;
      3'd4:    mov_src = isr;
      3'd5:    mov_src = osr;
      3'd6:    mov_src = crc;
      default: mov_src = 16'h0000;  // 3 = ZERO, 7 = reserved
    endcase
  end

  // Source bit for CRC (bits 11:9, same codes): only bit 0 is used.
  reg crc_bit;
  always @(*) begin
    case (instr[11:9])
      3'd0:    crc_bit = in_rel[0];
      3'd1:    crc_bit = x[0];
      3'd2:    crc_bit = y[0];
      3'd4:    crc_bit = isr[0];
      3'd5:    crc_bit = osr[0];
      3'd6:    crc_bit = crc[0];
      default: crc_bit = 1'b0;
    endcase
  end

  wire [15:0] mov_val = (instr[5:4] == 2'd1) ? ~mov_src :
                        (instr[5:4] == 2'd2) ? bitrev(mov_src) : mov_src;

  // IN: the new bits, and the new ISR.
  wire [15:0] in_src  = (instr[12:11] == 2'd0) ? in_rel :
                        (instr[12:11] == 2'd1) ? x :
                        (instr[12:11] == 2'd2) ? y : 16'h0000;
  wire [15:0] in_bits = in_src & nmask;
  wire [15:0] isr_new = in_msb ? ((isr << n) | in_bits) : ((isr >> n) | (in_bits << (5'd16 - n)));

  // SET PINS / PINDIRS: 4-bit value [3:0] and mask [7:4], placed at set_base.
  wire [15:0] set_mask = rotl({12'd0, instr[7:4]}, set_base);
  wire [15:0] set_val  = rotl({12'd0, instr[3:0]}, set_base);

  // OUT PINS / PINDIRS: n bits placed at out_base.
  wire [15:0] outp_mask = rotl(nmask, out_base);
  wire [15:0] outp_val  = rotl(out_bits, out_base);

  // MOV PINS / PINDIRS: 8 bits placed at out_base.
  wire [15:0] movp_mask = rotl(16'h00FF, out_base);
  wire [15:0] movp_val  = rotl({8'd0, mov_val[7:0]}, out_base);

  // WAIT: is the condition true now?
  wire wait_now  = in_rel[instr[9:6]];
  wire wait_prev = prev_rel[instr[9:6]];
  wire wait_pol  = instr[12];
  wire wait_ok   = instr[11] ? (wait_now == wait_pol && wait_prev != wait_pol)  // edge
                             : (wait_now == wait_pol);                         // level

  // CRC: one step with bit 0 of the source.
  wire        crc_fb  = crc[15] ^ crc_bit;
  wire [15:0] crc_new = {crc[14:0], 1'b0} ^ (crc_fb ? crc_poly : 16'h0000);

  // FIFO handshakes (they happen in the same cycle as the instruction).
  wire is_pull = run && (op == OP_FIFO) && instr[12];
  wire is_push = run && (op == OP_FIFO) && !instr[12];
  assign txf_pop  = is_pull && !txf_empty;
  assign rxf_push = is_push && !rxf_full;

  // ---------------- next instruction ----------------
  // Where to go next. The slow question "stay here?" is answered separately (`stay`),
  // so the memory can already look up the next instruction.
  always @(*) begin
    fetch_addr = pc_next;
    if (!run) fetch_addr = start_addr;
    else if (op == OP_JMP) begin
      case (instr[12:10])
        3'd0: fetch_addr = instr[5:0];                                 // always
        3'd1: if (x != 16'd0) fetch_addr = instr[5:0];                 // X--
        3'd2: if (y != 16'd0) fetch_addr = instr[5:0];                 // Y--
        3'd3: if (in_rel[jmp_pin]) fetch_addr = instr[5:0];            // PIN
        3'd4: if (osr_cnt == 5'd0) fetch_addr = instr[5:0];            // OSRE
        default: fetch_addr = pc_next;
      endcase
    end else if (op == OP_MOV && !instr[12] && instr[11:9] == 3'd7)
      fetch_addr = mov_val[5:0];                                       // MOV PC: jump
  end

  // Stay on this instruction for another cycle?
  wire delay_done = delaying ? (delay_cnt == 13'd1) : (instr[12:0] == 13'd0);
  reg  stay;
  always @(*) begin
    case (op)
      OP_WAIT:  stay = !wait_ok;
      OP_DELAY: stay = !delay_done;
      // PULL waits for a word, PUSH waits for room, unless NOBLOCK (bit 11 = 0).
      OP_FIFO:  stay = instr[11] && (instr[12] ? txf_empty : rxf_full);
      default:  stay = 1'b0;
    endcase
  end

  // ---------------- execute ----------------
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      // Chip reset: everything cleared, pins released.
      pc_r      <= 6'd0;
      instr     <= 16'd0;
      x         <= 16'd0;
      y         <= 16'd0;
      osr       <= 16'd0;
      isr       <= 16'd0;
      crc       <= 16'd0;
      osr_cnt   <= 5'd0;
      delaying  <= 1'b0;
      delay_cnt <= 13'd0;
      prev_in   <= 16'd0;
      pins_out  <= 16'd0;
      pins_dir  <= 16'd0;
    end else if (!run) begin
      // Stopped by the host: the same, and back to the start of the program.
      pc_r      <= start_addr;
      instr     <= fetch_data;
      x         <= 16'd0;
      y         <= 16'd0;
      osr       <= 16'd0;
      isr       <= 16'd0;
      crc       <= 16'd0;
      osr_cnt   <= 5'd0;
      delaying  <= 1'b0;
      delay_cnt <= 13'd0;
      prev_in   <= 16'd0;
      pins_out  <= 16'd0;
      pins_dir  <= 16'd0;
    end else begin
      prev_in <= pins_in;
      if (!stay) begin
        pc_r  <= fetch_addr;
        instr <= fetch_data;
      end

      case (op)
        OP_JMP: begin
          if (instr[12:10] == 3'd1 && x != 16'd0) x <= x - 16'd1;      // X--
          if (instr[12:10] == 3'd2 && y != 16'd0) y <= y - 16'd1;      // Y--
        end

        OP_WAIT: ;  // nothing to do but stay or go on

        OP_SET: begin
          case (instr[12:11])
            2'd0: pins_out <= (pins_out & ~set_mask) | (set_val & set_mask);
            2'd1: pins_dir <= (pins_dir & ~set_mask) | (set_val & set_mask);
            2'd2: x <= {8'd0, instr[7:0]};
            default: y <= {8'd0, instr[7:0]};
          endcase
        end

        OP_OUT: begin
          case (instr[12:11])
            2'd0: pins_out <= (pins_out & ~outp_mask) | (outp_val & outp_mask);
            2'd1: pins_dir <= (pins_dir & ~outp_mask) | (outp_val & outp_mask);
            2'd2: x <= out_bits;
            default: y <= out_bits;
          endcase
          osr     <= osr_left;
          osr_cnt <= osr_cnt_left;
        end

        OP_IN: isr <= isr_new;

        OP_DELAY: begin
          // Takes n+1 cycles: this one plus n more.
          delaying  <= !delay_done;
          delay_cnt <= delaying ? (delay_cnt - 13'd1) : instr[12:0];
        end

        OP_FIFO: begin
          if (instr[12]) begin  // PULL
            if (!txf_empty) begin
              osr     <= txf_data;
              osr_cnt <= 5'd16;
            end else if (!instr[11]) begin  // NOBLOCK: take X instead
              osr     <= x;
              osr_cnt <= 5'd16;
            end
          end else begin        // PUSH
            if (!rxf_full || !instr[11]) isr <= 16'd0;  // (NOBLOCK and full: the word is dropped)
          end
        end

        default: begin  // OP_MOV
          if (instr[12]) crc <= crc_new;  // CRC step
          else begin
            case (instr[11:9])
              3'd0: pins_out <= (pins_out & ~movp_mask) | (movp_val & movp_mask);
              3'd1: x <= mov_val;
              3'd2: y <= mov_val;
              3'd3: pins_dir <= (pins_dir & ~movp_mask) | (movp_val & movp_mask);
              3'd4: isr <= mov_val;
              3'd5: begin osr <= mov_val; osr_cnt <= 5'd16; end
              3'd6: crc <= mov_val;
              default: ;  // MOV PC: see fetch_addr
            endcase
          end
        end
      endcase
    end
  end

endmodule
