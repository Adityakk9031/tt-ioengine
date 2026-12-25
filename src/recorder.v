/*
 * Recorder: logs pin changes with timestamps, for watching and reverse engineering signals.
 * SPDX-License-Identifier: Apache-2.0
 *
 * It watches 8 pins (inputs, or the chip's own outputs). Each time any of them
 * changes, it saves one 24-bit entry:  [23:16] the new pin state,
 *                                      [15:0]  time ticks since the previous entry.
 * A tick is 2^prescale clock cycles (prescale 0..15).
 * If nothing changes for 65535 ticks, it saves an entry with the same pins and
 * time 0xFFFF, so long gaps are never lost.
 *
 * Trigger: after arming, recording starts when (pins & mask) == value.
 * The first entry is the pin state at the trigger, with time 0. Mask 0 = start at once.
 * The host reads entries out while recording; if the buffer fills up, recording stops.
 * The buffer (rec_buffer.v) holds 32 entries, or 1056 with the SRAM switched on (ctrl[2]).
 *
 * ctrl: [0] run, [1] watch outputs (1) or inputs (0), [2] deep (1 = use the SRAM too),
 *       [7:4] prescale, [11:8] first watched pin
 * trig: [7:0] mask, [15:8] value
 */

`default_nettype none

module recorder (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] pins_in,    // input pins (synchronized)
    input  wire [15:0] pins_out,   // the chip's own output pins
    input  wire [11:0] ctrl,
    input  wire [15:0] trig,
    input  wire        arm,        // 1 for one cycle: clear the buffer and wait for the trigger
    input  wire        pop,        // the host has read the oldest entry
    output wire [23:0] head,       // the oldest entry
    output wire [15:0] status,     // [5:0] entries the host can read now, [8] armed, [9] recording, [10] full
    output wire [10:0] count       // all entries waiting (0..1056)
);

  localparam [1:0] IDLE = 2'd0, ARMED = 2'd1, RECORDING = 2'd2, FULL = 2'd3;

  reg [1:0]  state;
  reg [7:0]  last;       // pin state in the newest entry
  reg [15:0] delta;      // ticks since the newest entry
  reg [14:0] div;        // free-running counter for the prescaler

  // The 8 watched pins, starting at pin ctrl[11:8].
  wire [15:0] src = ctrl[1] ? pins_out : pins_in;
  wire [31:0] rot = {src, src} >> ctrl[11:8];
  wire [7:0]  pins = rot[7:0];

  // One tick every 2^prescale cycles: when the low `prescale` bits of div are all 1.
  wire [15:0] pmask = (16'd1 << ctrl[7:4]) - 16'd1;
  wire        tick  = (({1'b0, div} & pmask) == pmask);

  wire triggered = ((pins & trig[7:0]) == trig[15:8]);
  wire changed   = (pins != last);

  // Write an entry this cycle?
  reg        wr;
  reg [23:0] wr_data;
  wire       buf_full;
  wire [5:0] level;  // entries the host can read right now (0..32)

  always @(*) begin
    wr      = 1'b0;
    wr_data = {pins, delta};
    if (state == ARMED && triggered) begin
      wr      = 1'b1;
      wr_data = {pins, 16'd0};
    end else if (state == RECORDING) begin
      if (changed)                       wr = 1'b1;  // a pin changed
      else if (tick && delta == 16'hFFFF) wr = 1'b1;  // long gap: save a marker entry
    end
  end

  rec_buffer u_buf (
      .clk  (clk),
      .rst_n(rst_n),
      .clear(arm),
      .deep (ctrl[2]),
      .push (wr && !buf_full),
      .din  (wr_data),
      .pop  (pop),
      .head (head),
      .full (buf_full),
      .ready(level),
      .count(count)
  );

  assign status = {5'd0, state == FULL, state == RECORDING, state == ARMED, 2'd0, level};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      last  <= 8'd0;
      delta <= 16'd0;
      div   <= 15'd0;
    end else if (arm) begin
      state <= ARMED;
      div   <= 15'd0;
      delta <= 16'd0;
    end else if (!ctrl[0]) begin
      state <= IDLE;  // stopped by the host (entries stay readable)
    end else begin
      div <= div + 15'd1;
      if (wr) begin
        if (buf_full) begin
          state <= FULL;                   // no room: stop recording
        end else begin
          state <= RECORDING;
          last  <= pins;
          delta <= tick ? 16'd1 : 16'd0;   // count this cycle's tick for the next entry
        end
      end else if (state == RECORDING && tick) begin
        delta <= delta + 16'd1;
      end
    end
  end

endmodule
