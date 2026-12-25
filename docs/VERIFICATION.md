# Verification

All tests drive the chip only through its real pins, the way the board will. The Python "host"
loads every program over the 4-pin host link, so the link is tested in every test.
Device models (UART, SPI peripheral, I2C sensor) run in Python next to the simulation.

Run them:
```bash
cd ~/Documents/GitHub/tt-ioengine/test && source ~/.venvs/tt-ioengine/bin/activate && make
python -m pytest ../asm
./run_parallel.sh          # the same chip tests, all files at once (12 s instead of 30 s)
../voice/test/run.sh       # the voice part (needs ~/.venvs/tt-voice, about 4 minutes)
```
Waveform of the last run: `test/tb.fst`.

## What is tested

| File | Tests | What it checks |
|------|-------|----------------|
| `asm/test_ioasm.py` | 48 | Every instruction encoding (by hand from ISA.md), labels, defines, range errors, name clashes, all example programs assemble |
| `test/test.py` | 2 | Outputs idle after reset; chip ID over the host link |
| `test/test_uart_tx.py` | 4 | Step 1 hard-wired UART (now the golden reference): random bytes at 9600/115200, back-to-back, reset mid-byte |
| `test/test_hostlink.py` | 5 | All registers read back at 1.5 / 3.75 / 6 MHz host SCK; full program memory write/read; reset clears every flop; FIFOs both ways on both engines; the stream port is off and cannot be turned on |
| `test/test_engine.py` | 14 | Exact cycle timing of SET/DELAY/JMP; X/Y loops; WAIT level/edge and its latency; OUT/IN in all 4 shift modes against a Python model; PUSH/PULL blocking and NOBLOCK; MOV invert/reverse/pins/PC; JMP PIN/OSRE; CRC-16/CCITT against Python; stop releases pins; two engines at once; two reads of the same register in a row (a bug found this way, see below); reset acts without waiting for a clock edge; `MOV PC` really jumps; `JMP PIN` with any pin of the group |
| `test/test_uart.py` | 2 | `uart_tx.s` gives **edge-for-edge the same frames** as the hard-wired UART (step 2 proof), at 115200 and 9600; `uart_rx.s` receives random bytes, with the sender 2% fast and slow, and drops a byte with a bad stop bit |
| `test/test_spi.py` | 1 | SPI modes 0, 1, 2, 3 at 3.75 and 7.5 MHz: 16 random bytes each way against a Python SPI peripheral that checks clock idle level and edge count |
| `test/test_i2c.py` | 2 | 100 kHz and 400 kHz against a fake I2C sensor: register read, multi-byte write and read-back, repeated START, NACK from a missing address, SCL frequency and the spec minimum low/high times; clock stretching by the sensor |
| `test/test_recorder.py` | 6 | Exact deltas; a new recording throws away old entries; prescaler; 0xFFFF marker on long gaps; trigger pattern; stop when full; reverse-engineers an unknown UART (finds 57600 baud and the bytes from the log alone); watches the chip's own outputs |
| `test/test_more_protocols.py` | 4 | Protocols added **after** the engine was finished, with no RTL change: I2S microphone (exact 16 kHz), WS2812 LEDs (every pulse width), PS/2 keyboard, JTAG (reads the IDCODE from a model with the full 16-state TAP controller) |

The voice part (`voice/`, not in the chip) has its own tests:

| File | Tests | What it checks |
|------|-------|----------------|
| `voice/test/test_model.py` | 5 | The Python model: the filters can never overflow (proved from the worst possible input), weights fit in 6 bits, the Verilog table matches the trained weights |
| `voice/test/test_voice_block.py` | 4 | Every loudness value and score from the Verilog equals the Python model: loud noise, silence, full-scale steps, real recordings |
| `voice/test/test_voice_chip.py` | 4 | Stream port: nothing lost from either engine, a fast engine waits for a busy block. Whole path through real pins: I2S microphone model, engine, stream port, voice block, answer read over the host link |

Every chip test has a 15 ms simulated-time limit, so a broken design fails instead of hanging.

## Do the tests catch bugs?

A test suite that has never failed proves little. Each of these bugs was put into a copy of the
RTL by hand (in a scratch copy), and the full suite was run. **All 12 were caught.**

| Bug put in on purpose | File | Tests that failed |
|-----------------------|------|-------------------|
| DELAY one cycle too long | engine.v | 4 (cycle timing, two engines, UART match, SPI) |
| `JMP X--` does not decrement X | engine.v | 7 |
| `WAIT RISE/FALL` behaves like `WAIT HIGH/LOW` | engine.v | 1 (WAIT test) |
| IN shift direction swapped | engine.v | 5 (shift model, UART RX, SPI) |
| SET mask ignored | engine.v | 3 (SPI) |
| CRC polynomial never applied | engine.v | 1 (CRC) |
| `PULL NOBLOCK` loads 0 instead of X | engine.v | 1 |
| FIFO says "full" one word early | fifo.v | 5 |
| Host link address does not go up | host_link.v | 18 |
| uio pins always driven (no open-drain) | project.v | 4 |
| Recorder time starts at 0 instead of counting the current tick | recorder.v | 2 (exact deltas, reverse engineering) |
| Recorder trigger ignored | recorder.v | 1 |

The same was done for the parts added later (12 more bugs, **all 12 caught** after two fixes):

| Bug put in on purpose | Tests that failed |
|-----------------------|-------------------|
| Stream words also go to the host FIFO | stream |
| Engine 0 / engine 1 does not wait for a busy block (2 bugs) | stream waits |
| Stream always takes engine 0's word | stream |
| Stream port can be turned on in the competition chip | stream port is off |
| Voice filter shift, neuron limit, neuron speed wrong (3 bugs) | exact |
| Judge decides one frame too early | words |
| Clear does not reset the filters | clear |
| I2S first frame without a clock edge | I2S microphone |
| WS2812 long pulse one cycle short | WS2812 |

The first round let two of these through: no test made the engine wait for a busy block, and no test
checked *when* the judge decides. Both tests were added, and the bugs are now caught.

When the engine's instruction fetch was rewritten, 8 more bugs were put into the new code. Three got
through at first: `MOV PC` not jumping (the old test gave the same result either way), `JMP PIN` always
looking at the first pin, and a new recording keeping old entries. Three tests were added; all 8
are now caught.

The rewrite itself was checked by running the old and the new engine side by side on random programs,
pins and FIFO states, comparing every output in every clock cycle: 3.6 million cycles, 0 differences.

## A bug the first test suite missed

`MOV X, ~X` twice in a row gave a wrong result in simulation. The source multiplexer was written as
a Verilog function that read X, Y, ... without having them as inputs, and a simulator only
re-evaluates a function when its inputs change. Two instructions with the same source field in a row
reused the old value. Synthesis would have built the right logic, so simulation and silicon would
have disagreed. All 30 tests passed because no program did this back to back. Fixed with
`always @(*)`; `test_same_source_twice` now guards it.

## Tests on the real gates

All 40 chip tests also pass on the gate-level netlist of the finished layout (`make GATES=yes`). This
checks the logic the tools built, not its speed; speed is checked by timing analysis (below).

The first run failed all 5 recorder tests, although they pass on the source code. One flip-flop (the
top bit of the recorder's write pointer) stayed unknown (X) after reset. The gates in front of it
computed `not (Q or not Q)`: always 0 on silicon, but a simulator says "unknown or not unknown" is
unknown. So the chip would have worked. The cause was the reset style: a synchronous reset is built
from ordinary gates, which the tool may mix with other logic. The design now uses the flip-flops'
own reset pin.

## The layout

Built with the official Tiny Tapeout flow, run locally in Docker on Dec 23, 2026.

| Check | Result |
|-------|--------|
| Routing | 0 errors |
| Antenna rule | 0 violations |
| Setup at 60 MHz (signals arrive in time) | 1.85 ns to spare in the worst case (125 °C, 1.08 V), 7.3 ns at normal conditions |
| Hold (signals do not arrive too early) | 0.08 ns to spare in the worst case (-40 °C, 1.32 V), after 0.25 ns of safety margin |
| Warnings | 5 gates drive a little more load than recommended; 20 signals switch slower than recommended at 125 °C, 1.08 V |
| Design rules (Magic, and KLayout with the foundry rules) | 0 errors |
| Layout matches the circuit (LVS) | 0 differences |
| Official Tiny Tapeout precheck | all 10 checks pass |

## Not yet verified

- The same build on GitHub Actions (needed for the submission).
- Real silicon or an FPGA. The device models are Python; no real sensor, LED or keyboard was connected.
