# Demo: see it work, check it yourself, record a video

Everything here is **simulation**. Nothing has run on real hardware yet; say so in any video or post.

## 1. The visual demo

Open [`demo/demo.html`](../demo/demo.html) in any browser (double-click it). It needs no internet.

| Scene | What you see | Where the data comes from |
|-------|--------------|---------------------------|
| 1. Two protocols at once | SPI clock and data in fast bursts while a UART line sends "Hi X!" | Chip Verilog in simulation |
| 2. Capture, then speak | A serial signal of unknown speed arrives; the recorder's log; the chip sends the same bytes back | Chip Verilog in simulation |
| 3. I2C | Clock and data on open-drain pins, each byte labelled | Chip Verilog in simulation |
| 4. Voice | Sound, 16 loudness bands, the model's scores; YES and NO lamps; it plays the sound | Python model (proved equal to the Verilog by the voice tests) |

Buttons: **Play** sweeps a cursor through the scene. The view buttons zoom to one byte. Drag to move, double-click to zoom in.

To build the page again after a change:

```bash
cd test && ./run_parallel.sh demo_capture && cd ..    # environment of the chip tests, see the README
python demo/make_demo.py                              # environment of the voice part, see VOICE.md
```

`test/demo_capture.py` is not a test: it runs the three chip scenes and saves the pin signals to `demo/chip.json`.

## 1b. The live demo: speak, and the simulated chip switches a fan

```bash
python demo/live/live.py        # environment of the voice part, see VOICE.md
```

Then open http://localhost:8765 in Chrome, press **Start microphone**, allow the microphone, and say "yes" or "no".
Needs Verilator (`brew install verilator`). The first start builds the simulator (about a minute).

| Part | Real or simulated |
|------|-------------------|
| The chip: IO Engine core + voice block (`voice/rtl/voice_chip.v`) | **The real Verilog**, compiled by Verilator and run clock by clock |
| Programs: `programs/i2s_rx.s` on engine 0, `demo/live/switch.s` on engine 1 | Real, assembled by `asm/ioasm.py`, loaded over the host link |
| I2S microphone, board microcontroller, fan, LED | Simulated devices (`demo/live/sim_live.cpp`) on the chip's real pins |
| The sound | Your own voice from the browser, or the two test recordings |

What happens: your voice → virtual I2S microphone → engine 0 reads it → voice block decides → the microcontroller reads
register 0x03 and writes one word to engine 1 → engine 1 sets pin `uo[4]` → the fan turns. "No" switches it off and lights the LED on `uo[5]`.

Honest limits:
- Tested with the two recordings in the browser (yes: fan on, no: fan off). **A live microphone was not tested by the AI**; set the gain so the level bar reaches the marked zone.
- The model hears about 8 of 10 words on new speakers and can mishear other words.
- The simulator runs about 10 million chip clocks per second. A real microphone clock needs 60 million, so this demo uses the fastest microphone clock the program allows (516 clocks per sample, not 3,750). The chip logic is the same.
- It is the demo chip with the voice block, not the competition chip.

Why this way: Verilator turns Verilog into a fast C++ program, the usual tool for running a whole chip design at
near real time on a laptop. Device simulators for microcontrollers (for example Wokwi or Renode) simulate bought parts,
not a new chip's own logic.

## 2. Check each thing yourself

Run these from the top folder of the repo. Setup: [README](../README.md) for the chip, [VOICE.md](VOICE.md) for the voice part,
[tools/README.md](../tools/README.md) for the layout.

| What | Command | Good result |
|------|---------|-------------|
| Chip, 60 tests | `test/run_parallel.sh` | every line ends with `FAIL=0` |
| Assembler, 48 tests | `python -m pytest asm` | `48 passed` |
| Voice, 14 tests | `voice/test/run.sh` | every line `FAIL=0`, `5 passed` |
| Layout (about 20 min) | `tools/build_chip.sh try1` then `tools/timing.py try1` | `BUILD EXIT 0`, `timing OK` |
| Precheck | `tools/precheck.sh try1` | `PRECHECK EXIT 0` |
| Tests on the real gates | `tools/gate_tests.sh try1` | every line `FAIL=0` |
| GitHub | the Actions tab of the repo | `gds`, `precheck`, `gl_test` green |

Raw waveforms of any test: `test/par/<test file>/tb.fst`. Open with Surfer (`brew install surfer`) or GTKWave.

## 3. What is built and what is not

| Part | State |
|------|-------|
| Chip design, 16 protocol programs, assembler | Built and tested in simulation |
| Layout with the SRAM macro | Built; 60 MHz in the worst case; precheck passes; green on GitHub |
| Voice model and its Verilog block | Built and tested in simulation; **not in the competition chip** |
| Voice block on the same chip | Trial layout only: fits, but misses 60 MHz by 0.72 ns |
| Real hardware (FPGA, silicon, real microphone) | Not done |
| Host software for the board's RP2350 | Not written |

## 4. The voice model in plain words

- **What it is:** a keyword detector for two words, "yes" and "no". It is not a language model and cannot understand sentences.
- **Size:** 1,699 small integer numbers (6 bits each). 16 filters, then 32 neurons that feed back into themselves (a small recurrent network), then 3 outputs: other, yes, no.
- **Math:** integers only, one multiplier, no floating point. A frame of sound is 32 ms.
- **How good:** on speakers it never heard, 81% of "yes" and 77% of "no" (official test set); about 5% false alarms on other words. A demo, not a product.
- **How it meets the chip:** an engine program reads the microphone (I2S). The samples go through the stream port to the voice block. That port is switched off in the competition chip.

## 5. Can it run without a battery?

Not as it is today. Honest numbers (tool estimates from the layout, typical conditions, not measured):

| | Power at 60 MHz |
|---|---|
| Competition chip | about 19 mW |
| Trial chip with the voice block (Dec 25, with the older, smaller core) | about 24 mW |

The chip is powered by the Tiny Tapeout demo board (USB). To run from harvested energy (a small solar cell indoors gives
roughly 0.01 to 0.1 mW per cm²; an NFC reader's field can give a few mW), a design would need:

1. **A slow clock.** The voice block needs only 64 clocks per sound sample: about 1 MHz, not 60. Power falls roughly in
   step with the clock, so about 0.4 mW by simple scaling. This was not built or measured.
2. **A low-power microphone.** A normal digital microphone alone draws a few mW (check the datasheet of the one you pick), more than the slowed-down logic.
3. **Sleep and wake-up.** Stay off until a sound is loud enough, then run the model.
4. **A process and cells chosen for low leakage**, and a chip made for this purpose.

So: the model is small enough for such a device, but this chip is a protocol tool for a powered board. A battery-free
version is an idea for later, not something we have.

## 6. Video (60 to 90 seconds, screen recording of the demo page)

Record with QuickTime (File → New Screen Recording), browser in full screen, sound on for scene 4.

| Time | On screen | Say |
|------|-----------|-----|
| 0-10 s | Top of the page | "This is IO Engine, my entry for the Jane Street chip competition. One small chip that can speak almost any digital protocol, because protocols are programs, not hardware." |
| 10-25 s | Scene 1, press Play, then "One SPI byte" | "Two tiny processors run one instruction per clock. Here one speaks SPI while the other sends UART, at the same time, each from its own 64-word memory." |
| 25-45 s | Scene 2, press Play; point at the log table | "This is the part I like most. A serial signal of unknown speed comes in. The chip records every pin change with its time. From that log the host finds the speed and the bytes, and the chip sends the same message back." |
| 45-55 s | Scene 3 | "I2C on open-drain pins. I2S, LEDs, PS/2, JTAG, SWD, 1-Wire and CAN were all added later as programs, with no new instruction." |
| 55-75 s | The live demo (`demo/live`), microphone on; say "yes", then "no" | "And this is live. The chip's real design is running in a simulator. I say yes... the fan starts. No... it stops. A voice model of 1,699 numbers, fed by a microphone program." |
| 75-90 s | Status table | "The layout meets 60 MHz and passes Tiny Tapeout's checks. All of this is simulation; real hardware is next. It is open source, and I built it with an AI assistant, which the repo documents." |
