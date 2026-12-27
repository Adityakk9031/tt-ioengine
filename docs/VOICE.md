# The voice part: how it works and how it plugs in

The voice part listens to a microphone and says which word it heard: "yes", "no", or nothing.
It lives in `voice/`. **Nothing from `voice/` is in the competition chip (`src/`)**: the chip has a
small "socket" (the stream port), which is switched off there.

## The idea in one picture

```
microphone ──I2S──► engine 0 ──PUSH──► stream port ──► voice block ──► result register
                    i2s_rx.s           (the socket)    ear→brain→judge       │
                                                                             ▼
                                                      host reads register 0x03 over the host link
```

The microphone speaks I2S. No I2S hardware was ever designed into this chip: it is just a
32-word program (`programs/i2s_rx.s`). That is the point of a programmable I/O chip.

## Three ways to use it

| Way | What runs the AI | Needs | State |
|-----|------------------|-------|-------|
| 1. Host runs the AI | The board's RP2350 | The competition chip as it is. Engine 0 runs `i2s_rx.s`; the host reads the samples from the FIFO and runs `voice_model.py`'s integer math in C | Microphone path tested. C version for the RP2350 not written |
| 2. AI on the same chip | `voice_block.v` in the stream port | A different chip build: `voice/rtl/voice_chip.v` as the top module | Built and tested in simulation |
| 3. AI on another chip or FPGA | A copy of `voice_block.v` elsewhere | A program that sends the samples on, e.g. over SPI | Idea only |

For the competition, use way 1 as the demo: it needs no change to the chip.

## The stream port (the socket)

Five signals between `src/io_core.v` and a plug-in block:

| Signal | Direction | Meaning |
|--------|-----------|---------|
| `st_valid` | chip → block | a word is ready |
| `st_data[15:0]` | chip → block | the word |
| `st_ready` | block → chip | the block can take it. The word moves when valid and ready are both 1 |
| `st_ctrl[7:0]` | chip → block | free settings bits (voice block: bit 0 = forget everything) |
| `st_result[15:0]` | block → chip | the answer |

If the block is busy, the engine simply waits in `PUSH`, exactly as it does for a full FIFO.
The host uses two registers (they read 0 when the port is off, `HAS_STREAM = 0`):

| Addr | Name | Bits |
|------|------|------|
| 0x02 | STREAM_CTRL | [0] on, [1] which engine feeds the block, [15:8] `st_ctrl` |
| 0x03 | STREAM_RESULT (r) | `st_result`. Voice block: [15:8] number of words heard, [1:0] last word (1 yes, 2 no) |

Any other block with these five signals can use the same socket.

## Inside the voice block

| File | Part | What it does |
|------|------|--------------|
| `voice_features.v` | ear | 16 filters from 150 Hz to 4 kHz, like the bars of a music equalizer. Every 32 ms: 16 loudness numbers |
| `voice_net.v` | brain | 32 small neurons that remember the last fraction of a second. Scores "other", "yes", "no". One multiplier |
| `voice_block.v` | judge | A word must win for 3 frames in a row (0.1 s). Then it rests for half a second |
| `voice_rom.v` | memory | The trained numbers. Written by `export_rom.py`, do not edit |

## How to use it from the host

1. Load `i2s_rx.s` into engine 0 (with its `.config` settings). For speech from a distance: `i2s_rx_gain.s`.
2. Write 1 to register 0x02 (port on, engine 0).
3. Write 1 to CTRL (0x01). The microphone clock starts.
4. Read register 0x03 now and then. If the top byte changed, there is a new word in the low bits.

Microphone wiring (e.g. INMP441 or ICS-43434): SCK uo[1], WS uo[2], SD ui[3], L/R pin to GND, 3.3 V.

## How good is it?

Trained on Google's Mini Speech Commands (8 words, 8000 one-second clips). Measured with
`evaluate.py`: clips glued into long streams, speakers never heard in training.

| Test speakers | Result |
|---------------|--------|
| "yes" heard | 104 of 122 (85%) |
| "no" heard | 111 of 144 (77%) |
| yes/no mixed up | 7 of 266 |
| False alarms while 6 other words are spoken | 38 in 822 one-second clips (4.6%) |
| False alarms in plain noise | 1 in 320 seconds |

This is a demo, not a product. "No" sounds like "go", which is one of the other words.
The test speakers were looked at twice: once for a first version, once for this one. All choices
between versions were made with separate validation speakers.

## Harder tests (Dec 25, 2026)

`voice/model/stress.py` measures the same model on a second set of recordings: the official
Speech Commands test set v0.02 (12 folders, 4,482 clips). 2,278 clips were left out because their
speakers also appear in our training data; 2,204 clips are used. The model was not changed.

| Condition | "yes" heard | "no" heard | Mixed up | False alarms on 1,778 other words |
|-----------|-------------|------------|----------|-----------------------------------|
| As recorded | 160 of 198 (81%) | 154 of 200 (77%) | 14 | 95 (5.3%) |
| 12 dB quieter | 78% | 72% | 22 | 176 |
| 24 dB quieter | 71% | 49% | 46 | 387 |
| 36 dB quieter | 65% | 28% | 74 | 572 |
| 12 dB louder | 79% | 62% | 12 | 79 |
| 18 dB louder (the sound clips) | 73% | 47% | 11 | 59 |
| Real background noise added, speech 20 dB above it | 72% | 73% | 14 | 50 |
| Speech 10 dB above the noise | 55% | 56% | 6 | 25 |
| Speech 5 dB above the noise | 34% | 34% | 2 | 13 |
| Constant offset of 3000 added | 82% | 76% | 12 | 105 |
| 416 clips of background noise only | | | | 0 |

What this says:

- On new speakers and new recordings the model does what the table above promised (85% / 77% there).
- **Quiet speech is the weak point.** The model was trained on loudness from -18 to +6 dB. Below that it misses
  words and, worse, hears words that were not said.
- False alarms come from words that sound alike: "down" (25 of 192), "go" (23 of 205), "left" (20 of 192).
  Other words spoken one after another give about 190 false alarms per hour. A product needs fewer than 1
  per hour; this is a demo.
- Noise makes it deaf, not jumpy: fewer words heard, fewer false alarms.

### A real microphone is quiet

An INMP441 gives 24-bit samples; full scale is 120 dB SPL (very loud), and a tone of 94 dB SPL gives -26 dB of
full scale (datasheet). Normal speech at arm's length is about 60 to 65 dB SPL (our assumption), which is about
36 dB quieter than the recordings the model was trained on. `i2s_rx.s` takes the top 16 of the 24 bits, so
that speech arrives with a loudness of only 30 to 60 units.

Tried in the model only (microphone noise included):

| Speech level | Top 16 bits, as today | Bits taken 4 lower (16 times louder) |
|--------------|-----------------------|--------------------------------------|
| 24 dB quieter than the recordings | yes 76%, no 74% | yes 80%, no 74% |
| 36 dB quieter (arm's length) | yes 71%, no 50% | yes 77%, no 78% |
| 48 dB quieter (across a room) | yes 34%, no 14% | yes 71%, no 72% at 64 times louder |

So a gain setting fixes it, and it needs no change to the chip: the I2S program can skip the first bits
of each sample and take the next 16. This is `programs/i2s_rx_gain.s` (38 words, setting `SKIP`; `SKIP=4` is
16 times louder). Tested: the right 16 bits arrive at exactly 16 kHz for SKIP 1, 4, 8 and 14, and the voice chip
hears "yes" from a 16 times quieter microphone (`test_hear_quiet_yes`). The price: a very loud sound no
longer fits and wraps around. (In the table above such sounds were limited, not wrapped: a small difference.)

## The fast simulation (Verilator)

The tests in `voice/test` use Icarus Verilog: exact, but too slow for more than a few seconds of sound.
`voice/sim/bulk.py` uses Verilator, which turns the Verilog into a C++ program: 2 seconds of sound take
0.1 seconds. It sends whole test sets through `voice_block.v` and compares every loudness value, every
score and the result register after every frame with the Python model.

| Sound | Length | Result |
|-------|--------|--------|
| Both test sets as recorded | 56 minutes | equal |
| Official set 36 dB quieter, 18 dB louder (clipping), with noise | 111 minutes | equal |
| Background noise, made-up worst-case sound (full-scale noise, only extreme values, silence) | 10 minutes | equal |
| **Total** | **2.95 hours, 331,776 frames, 11 billion clocks, 2,105 words heard** | **equal in every number** |

```bash
brew install verilator      # or your system's package
python voice/model/stress.py <folder>/mini_speech_commands <folder>/testset     # about 1 minute
python voice/sim/bulk.py     <folder>/mini_speech_commands <folder>/testset     # about 2 minutes
```
Second data set: http://download.tensorflow.org/data/speech_commands_test_set_v0.02.tar.gz (107 MB, CC BY 4.0).

## Layout trial: the voice block on the same chip (Dec 25, 2026)

`tools/build_voice_chip.sh voice1 60` builds way 2 as a real layout: the IO Engine core, the SRAM macro and the
voice block (about 11,400 gates, 2,070 flip-flops: 60% as much logic again). It works on a copy; `src/` is not changed.
This trial used the core as it was on Dec 25, with one shared program memory. It was not repeated with today's core.

| Check | Result |
|-------|--------|
| Area used | 65% of the 8x4 tiles (the competition chip of that day: 41%) |
| Routing | all wires routed, 0 errors |
| Antenna rule, layout matches the circuit (LVS) | 0 violations, 0 differences |
| Hold | 0.056 ns to spare |
| Setup at 60 MHz, normal conditions | 5.8 ns to spare |
| Setup at 60 MHz, worst case (125 °C, 1.08 V) | **fails: 2 paths are 0.72 ns and 0.27 ns too slow** |
| Power | about 24 mW (tool estimate) |

So it fits and it routes, but it is not a finished chip. The two slow paths are not in the voice block: they
are in the core (the host's write data on its way into the program memory), slowed down by the fuller chip.
Not tried yet: other tool settings, or one more flip-flop stage on that path. Precheck and tests on the real
gates were not run on this layout.

## Set up

```bash
python3 -m venv ~/.venvs/tt-voice && source ~/.venvs/tt-voice/bin/activate
pip install -r voice/requirements.txt     # for the tests and the demos
pip install torch                         # only for training
```

## Rebuild it

```bash
python voice/model/train.py    <folder>/mini_speech_commands    # about 3 minutes
python voice/model/evaluate.py <folder>/mini_speech_commands    # sets the margin, prints the table
python voice/model/export_rom.py
python voice/model/make_clips.py <folder>/mini_speech_commands
voice/test/run.sh                                               # about 4 minutes
```
Data: http://storage.googleapis.com/download.tensorflow.org/data/mini_speech_commands.zip

To teach it other words, change `LABEL` in `train.py` and run the same steps.

The three short recordings in `voice/test/clips.npz` come from Speech Commands by Pete Warden /
Google, licensed CC BY 4.0 (https://arxiv.org/abs/1804.03209); they were cut and joined.
