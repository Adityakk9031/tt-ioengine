// SPDX-License-Identifier: Apache-2.0
// Fast simulation of the voice block (Verilator). Sound in, everything the block computes out.
//
//   voice_sim <samples.i16> <out prefix>
//
// samples.i16: 16-bit samples, 16 kHz. Written: <prefix>.feats (16 bytes per frame: loudness),
// <prefix>.scores (3 x int32 per frame: other, yes, no), <prefix>.results (uint16 per frame: the
// result register after that frame). voice/sim/bulk.py compares them with the Python model.
#include <cstdint>
#include <cstdio>
#include <vector>
#include "Vtb_bulk.h"
#include "verilated.h"

static Vtb_bulk *top;
static std::vector<uint8_t> feats;
static std::vector<int32_t> scores;
static std::vector<uint16_t> results;
static bool result_next = false;   // the judge's answer is ready one clock after "done"
static uint64_t clocks = 0;

static int32_t sign19(uint32_t v) { return (v & 0x40000) ? (int32_t)v - 0x80000 : (int32_t)v; }

// One clock. The outputs are looked at after the rising edge, like a flip-flop would see them.
static void tick() {
  top->clk = 0; top->eval();
  top->clk = 1; top->eval();
  clocks++;
  if (top->feat_valid) feats.push_back(top->feat);
  if (result_next) { results.push_back(top->result); result_next = false; }
  if (top->done) {
    scores.push_back(sign19(top->s_other));
    scores.push_back(sign19(top->s_yes));
    scores.push_back(sign19(top->s_no));
    result_next = true;
  }
}

template <class T> static void save(const char *prefix, const char *ext, const std::vector<T> &v) {
  char name[1024];
  snprintf(name, sizeof name, "%s.%s", prefix, ext);
  FILE *f = fopen(name, "wb");
  if (f) { fwrite(v.data(), sizeof(T), v.size(), f); fclose(f); }
}

int main(int argc, char **argv) {
  if (argc != 3) { fprintf(stderr, "usage: voice_sim <samples.i16> <out prefix>\n"); return 2; }
  FILE *in = fopen(argv[1], "rb");
  if (!in) { perror(argv[1]); return 2; }
  Verilated::commandArgs(argc, argv);
  top = new Vtb_bulk;
  top->rst_n = 0; top->in_valid = 0; top->in_data = 0; top->ctrl = 0;
  for (int i = 0; i < 5; i++) tick();
  top->rst_n = 1;
  for (int i = 0; i < 2; i++) tick();

  int16_t s;
  uint64_t samples = 0;
  while (fread(&s, 2, 1, in) == 1) {       // send samples as fast as the block takes them
    while (!top->in_ready) tick();
    top->in_data = (uint16_t)s; top->in_valid = 1;
    tick();
    top->in_valid = 0;
    samples++;
  }
  fclose(in);
  for (int i = 0; i < 2500; i++) tick();   // let the last frame finish

  save(argv[2], "feats", feats);
  save(argv[2], "scores", scores);
  save(argv[2], "results", results);
  printf("%llu samples, %llu clocks, %zu frames\n", (unsigned long long)samples,
         (unsigned long long)clocks, results.size());
  delete top;
  return 0;
}
