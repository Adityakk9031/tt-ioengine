// SPDX-License-Identifier: Apache-2.0
// Live simulation of the voice demo chip (voice/rtl/voice_chip.v) with Verilator.
// The chip is the real Verilog. Around it, three devices are modelled here, clock by clock:
//   - an I2S microphone on SCK = uo[1], WS = uo[2], SD = ui[3] (its sound comes from stdin)
//   - the board's microcontroller on the 4-pin host link (loads the programs, reads the answer)
//   - a fan switch on uo[4] and a red LED on uo[5] (we only watch these pins)
//
//   sim_live <boot file>      stdin: 16-bit samples, 16 kHz      stdout: one JSON line per 512 samples
//
// Boot file lines (written by live.py):  "P <address> <word>..."  program words
//                                        "R <register> <value>"   a register write
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <string>
#include <vector>
#include "Vvoice_chip.h"
#include "verilated.h"

static Vvoice_chip *top;
static uint64_t clocks = 0;

// ---- pins the devices drive ----
static int host_sck = 0, host_cs_n = 1, host_mosi = 0, mic_sd = 0;

// ---- microphone model (same rules as I2sMic in test/test_more_protocols.py) ----
static std::deque<int16_t> sound;       // samples waiting to be "heard"
static std::vector<int> mic_bits;       // bits of the word being sent, highest first
static size_t mic_pos = 0;
static int prev_sck = 1, prev_ws = 1, mic_check_ws = 0;
static uint64_t mic_sent = 0;

// ---- a short recording of the pins, for the picture on the page ----
static std::string wave;
static int wave_left = 0;

static void tick() {
  top->ui_in = host_sck | host_cs_n << 1 | host_mosi << 2 | mic_sd << 3 | 0xF0;
  top->uio_in = 0xFF;                   // pull-ups, nothing connected
  top->clk = 0; top->eval();
  top->clk = 1; top->eval();
  clocks++;
  int uo = top->uo_out, sck = (uo >> 1) & 1, ws = (uo >> 2) & 1;

  // Microphone: one clock after SCK fell, look at WS; a new word starts when WS went 1 -> 0.
  if (mic_check_ws) {
    mic_check_ws = 0;
    if (ws == 0 && prev_ws == 1) {
      int16_t s = 0;
      if (!sound.empty()) { s = sound.front(); sound.pop_front(); mic_sent++; }
      uint32_t word = ((uint32_t)(uint16_t)s) << 8;      // 24-bit word, our 16 bits at the top
      mic_bits.clear();
      for (int i = 23; i >= 0; i--) mic_bits.push_back((word >> i) & 1);
      mic_pos = 0;
    }
    prev_ws = ws;
  }
  if (prev_sck == 1 && sck == 0) {      // SCK fell: the microphone puts out its next bit
    mic_sd = mic_pos < mic_bits.size() ? mic_bits[mic_pos++] : 0;
    mic_check_ws = 1;
  }
  prev_sck = sck;

  if (wave_left) {                      // one hex digit per clock: SCK, WS, SD, fan
    wave += "0123456789abcdef"[sck | ws << 1 | mic_sd << 2 | ((uo >> 4) & 1) << 3];
    wave_left--;
  }
}
static void ticks(int n) { while (n--) tick(); }

// ---- the board's microcontroller: SPI mode 0 on the host link, 3.75 MHz ----
static const int HALF = 8;
static std::vector<int> xfer(const std::vector<int> &bytes) {
  std::vector<int> got;
  host_cs_n = 0; ticks(HALF);
  for (int b : bytes) {
    int v = 0;
    for (int i = 7; i >= 0; i--) {
      host_mosi = (b >> i) & 1; ticks(HALF);
      host_sck = 1; v = v << 1 | (top->uo_out & 1); ticks(HALF);
      host_sck = 0;
    }
    got.push_back(v);
  }
  ticks(HALF); host_cs_n = 1; ticks(2 * HALF);
  return got;
}
static void write_reg(int reg, int value) { xfer({0x03, reg, value >> 8 & 0xFF, value & 0xFF}); }
static int read_reg(int reg) { auto r = xfer({0x04, reg, 0, 0}); return r[2] << 8 | r[3]; }
static void fifo_write(int engine, int word) { xfer({0x05, engine, word >> 8 & 0xFF, word & 0xFF}); }

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  top = new Vvoice_chip;
  top->ena = 1; top->rst_n = 0; ticks(10); top->rst_n = 1; ticks(5);

  // Boot: what the microcontroller does after power-on.
  FILE *f = fopen(argv[1], "r");
  if (!f) { fprintf(stderr, "cannot open %s\n", argv[1]); return 1; }
  char line[4096];
  while (fgets(line, sizeof line, f)) {
    char *p = strtok(line, " \n");
    if (!p) continue;
    char kind = p[0];
    std::vector<int> v;
    while ((p = strtok(nullptr, " \n"))) v.push_back((int)strtol(p, nullptr, 0));
    if (kind == 'R') write_reg(v[0], v[1]);
    if (kind == 'P') {
      std::vector<int> bytes = {0x01, v[0]};
      for (size_t i = 1; i < v.size(); i++) { bytes.push_back(v[i] >> 8 & 0xFF); bytes.push_back(v[i] & 0xFF); }
      xfer(bytes);
    }
  }
  fclose(f);
  int id = read_reg(0x00);
  printf("{\"boot\":1,\"id\":%d,\"clk\":%llu}\n", id, (unsigned long long)clocks);
  fflush(stdout);

  // Run: sound in, 512 samples (32 ms) at a time. The simulation only moves when sound arrives.
  int16_t block[512];
  int last_count = 0;
  uint64_t samples = 0;
  while (fread(block, 2, 512, stdin) == 512) {
    for (int16_t s : block) sound.push_back(s);
    samples += 512;
    wave.clear(); wave_left = 1100;
    int result = read_reg(0x03);        // [15:8] number of words heard so far, [1:0] the last word
    int count = result >> 8, word = result & 3, heard = 0;
    if (count != last_count) {          // a new word: the microcontroller tells engine 1 what to do
      last_count = count; heard = word;
      fifo_write(1, word == 1 ? 1 : 2); // yes -> fan on;  no -> fan off, red LED on
    }
    while (!sound.empty()) tick();
    int uo = top->uo_out;
    printf("{\"clk\":%llu,\"smp\":%llu,\"res\":%d,\"heard\":%d,\"fan\":%d,\"led\":%d,\"wave\":\"%s\"}\n",
           (unsigned long long)clocks, (unsigned long long)samples, result, heard, (uo >> 4) & 1, (uo >> 5) & 1,
           wave.c_str());
    fflush(stdout);
  }
  delete top;
  return 0;
}
