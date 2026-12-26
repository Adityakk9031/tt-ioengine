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
| `test/test_recorder_deep.py` | 6 | The recorder's SRAM buffer, with IHP's own simulation model of the macro: 300 entries kept with the host not reading; exactly 1056 entries, then full; without the deep bit it is the old 32-entry recorder; a new recording clears the SRAM too; the host reads while the pins change on every clock; a new recording started at each of 40 moments while an entry is on its way through the SRAM |
| `test/test_more_protocols.py` | 5 | Protocols added **after** the engine was finished, with no RTL change: I2S microphone (exact 16 kHz; and with gain: any 16 of the 24 bits), WS2812 LEDs (every pulse width), PS/2 keyboard, JTAG (reads the IDCODE from a model with the full 16-state TAP controller) |
| `test/test_two_protocols.py` | 2 | Two different protocols at the same time, one per engine, from the shared program memory: SPI (40 bytes both ways, exact clock) with a UART transmitter whose frames still equal the hard-wired UART edge for edge; I2C at 400 kHz (write, read back, spec minimum times) with a UART receiver. Both check that the two really overlap in time |

The voice part (`voice/`, not in the chip) has its own tests:

| File | Tests | What it checks |
|------|-------|----------------|
| `voice/test/test_model.py` | 5 | The Python model: the filters can never overflow (proved from the worst possible input), weights fit in 6 bits, the Verilog table matches the trained weights |
| `voice/test/test_voice_block.py` | 4 | Every loudness value and score from the Verilog equals the Python model: loud noise, silence, full-scale steps, real recordings |
| `voice/test/test_voice_chip.py` | 5 | Stream port: nothing lost from either engine, a fast engine waits for a busy block. Whole path through real pins: I2S microphone model, engine, stream port, voice block, answer read over the host link ("yes", "no", and a quiet "yes" with the gain program) |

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

For the recorder's SRAM buffer, 18 bugs were put into `rec_buffer.v`, `recorder.v` and `host_link.v` (full one
entry early, read and write in the same cycle, pointers or entries in flight not cleared by a new recording,
wrong address, wrong enable signals, wrong control bit, wrong register). **All 18 were caught.** Two of them (an
entry in flight survives a new recording) are caught only by the test that starts a recording at 40 different
moments; that test was written for this reason, because such a bug shows only in one exact clock cycle.

For the two-protocol test, 6 bugs were put into the wiring between the engines (engine 1 gets engine 0's pin
settings, shift settings, instruction or FIFO signal; engine 1's pins are not driven; engine 1 loses an
instruction whenever engine 0 pushes a word). **All 6 were caught.** Three of them are caught only by the
SPI + UART test: the I2C + UART receiver test does not check the receiver's timing to the clock edge.

## A bug the first test suite missed

`MOV X, ~X` twice in a row gave a wrong result in simulation. The source multiplexer was written as
a Verilog function that read X, Y, ... without having them as inputs, and a simulator only
re-evaluates a function when its inputs change. Two instructions with the same source field in a row
reused the old value. Synthesis would have built the right logic, so simulation and silicon would
have disagreed. All 30 tests passed because no program did this back to back. Fixed with
`always @(*)`; `test_same_source_twice` now guards it.

## Tests on the real gates

All 49 chip tests also pass on the gate-level netlist of the finished layout (`make GATES=yes`; last run Dec 26, 2026; on GitHub the 47 tests that existed at the last build). This
checks the logic the tools built, not its speed; speed is checked by timing analysis (below). The SRAM macro
is not made of gates: in this run it is still IHP's simulation model, connected to the real gates around it.

The first run failed all 5 recorder tests, although they pass on the source code. One flip-flop (the
top bit of the recorder's write pointer) stayed unknown (X) after reset. The gates in front of it
computed `not (Q or not Q)`: always 0 on silicon, but a simulator says "unknown or not unknown" is
unknown. So the chip would have worked. The cause was the reset style: a synchronous reset is built
from ordinary gates, which the tool may mix with other logic. The design now uses the flip-flops'
own reset pin.

## The layout

Built with the official Tiny Tapeout flow, on GitHub Actions and locally in Docker (the numbers are from the local build; the GitHub jobs `gds`, `precheck` and `gl_test` pass on the same sources). First column: the layout with the SRAM macro
(Dec 26, 2026, LibreLane 3.1.0, the release Tiny Tapeout's GitHub action uses). Second column: the layout before the macro was added (Dec 23, 2026).

| Check | With the SRAM macro | Before |
|-------|--------|--------|
| Routing | 0 errors | 0 errors |
| Antenna rule | 0 violations | 0 violations |
| Setup at 60 MHz (signals arrive in time) | 1.55 ns to spare in the worst case (125 °C, 1.08 V), 7.1 ns at normal conditions | 1.85 ns, 7.3 ns |
| Hold (signals do not arrive too early) | 0.06 ns to spare in the worst case (-40 °C, 1.32 V), after 0.25 ns of safety margin | 0.08 ns |
| Paths at the SRAM macro | (measured on the Dec 25 build, LibreLane 3.1.0rc1) out of it: 4.7 ns to spare in the worst case; into it: hold 0.7 ns to spare at 125 °C, and none of them among the 2,000 slowest or the 2,000 fastest paths in the other conditions | |
| Warnings | 12 gates drive a little more load than recommended; 10 signals switch slower than recommended at 125 °C, 1.08 V | 5 gates, 20 signals |
| Design rules: KLayout with the foundry rules (in the precheck) | 0 errors | 0 errors |
| Design rules: Magic | switched off, it reports false errors inside the macro | 0 errors |
| Layout matches the circuit (LVS) | 0 differences; the macro's two supply pins are on the supply net and its ground pin on ground | 0 differences |
| IR drop report | switched off, see below | passed |
| Official Tiny Tapeout precheck | all 10 checks pass | all 10 checks pass |

**The SRAM macro's power hookup.** The tile has one layer of power stripes, on the same layer as the macro's power
pins, so we use the extra build step from Tiny Tapeout's SRAM example to run the stripes over the macro. The IR drop
report (first seen on LibreLane 3.1.0rc1) then stops with 17 "shorts" between the supply stripes and the macro.
Other entrants report the same on the example itself (its issues 1 and 4). We checked that they are false:

- The macro's outline file blocks a Metal4 strip between its two supply pins. The macro's real layout has Metal4 only
  in its 104 power pins, and no metal in any blocked rectangle. (The check found all 104 pins full of metal, so it does see metal.)
- All 17 shorts lie fully inside that strip.
- The same grid check says all shapes of the ground net are connected. For the supply net it gives the 17 shorts and
  no unconnected shape.
- LVS reads the circuit back from the layout and it matches.

The newer tool release LibreLane 3.1.0 (Tiny Tapeout's action since Dec 23, 2026) gives the same 17 shorts when the
report is switched on. With the report off, it builds the layout in the table above. The competition FAQ asks entrants to check that the IR drop
report says all shapes are connected; today no entrant with this macro can get that report without a workaround.

What this does not prove: how much the supply voltage drops inside the macro. The stripe step itself is "not proven
in silicon yet" (Tiny Tapeout's words). This is why the recorder keeps its 32-entry mode, which never uses the macro.

## Not yet verified

- Magic's design rule check on the layout with the macro: it is switched off, so we cannot show that its errors lie only inside the macro. The foundry's KLayout rules pass on the full layout.
- The SRAM macro on silicon: its power hookup is not yet proven by anyone, and no IR drop number exists for it.
- The macro's timing inside a gate-level simulation: the tests use its simple model without delays. Its timing is covered by timing analysis only.
- Real silicon or an FPGA. The device models are Python; no real sensor, LED or keyboard was connected.
