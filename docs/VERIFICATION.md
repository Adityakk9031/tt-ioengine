# Verification

## In short

| Question | Answer |
|----------|--------|
| How is the chip tested? | Only through its real pins, the way the board will use it. A Python "host" loads every program over the 4-pin host link. Python models play the devices on the other side |
| How many tests? | 60 in simulation: 56 test the chip, 4 test the hard-wired UART that serves as a reference. Plus 48 for the assembler |
| Do they pass on the finished layout? | Yes, all 60, on the gate-level netlist, on our computer and [on GitHub](https://github.com/Adityakk9031/tt-ioengine/actions/runs/52000871578) |
| Would they notice a bug? | 87 bugs were put in on purpose, in the design, the programs and the voice demo. 85 are caught; the other 2 have no effect that can be seen from outside. 9 of the 85 got through at first and led to better tests |
| Is the layout sound? | Timing, routing, LVS, IR drop report and precheck are clean |
| What is missing? | Real hardware, formal proofs, and random programs as a standing test. See the end of this page |

Run the tests (setup: see the [README](../README.md)):
```bash
cd test && make            # one after another, waveform in test/tb.fst
./run_parallel.sh          # the same tests, all files at once (faster), waveforms in test/par/<file>/tb.fst
python -m pytest ../asm    # the assembler
```

## What is tested

| File | Tests | What it checks |
|------|-------|----------------|
| `asm/test_ioasm.py` | 48 | Every instruction encoding (by hand from ISA.md), labels, defines, range errors, name clashes, all example programs assemble |
| `test/test.py` | 2 | Outputs idle after reset; chip ID over the host link |
| `test/test_uart_tx.py` | 4 | The hard-wired UART that serves as the golden reference (`test/ref/uart_tx.v`; it is not in the chip): random bytes at 9600/115200, back-to-back, reset mid-byte |
| `test/test_hostlink.py` | 5 | All registers read back at 1.5 / 3.75 / 6 MHz host SCK; full program memory write/read; reset clears every flop; FIFOs both ways on both engines; the stream port is off and cannot be turned on |
| `test/test_engine.py` | 16 | Exact cycle timing of SET/DELAY/JMP; X/Y loops; WAIT level/edge and its latency; OUT/IN in all 4 shift modes against a Python model; PUSH/PULL blocking and NOBLOCK; MOV invert/reverse/pins/PC; JMP PIN/OSRE; CRC-16/CCITT against Python; stop releases pins; two engines at once; two reads of the same register in a row (a bug found this way, see below); reset acts without waiting for a clock edge; `MOV PC` really jumps; `JMP PIN` with any pin of the group; each engine has its own 64 words, up to the last one; the host can read a program back, but not from a running engine, and does not disturb it |
| `test/test_uart.py` | 2 | `uart_tx.s` gives **edge-for-edge the same frames** as the hard-wired UART, at 115200 and 9600; `uart_rx.s` receives random bytes, with the sender 2% fast and slow, and drops a byte with a bad stop bit |
| `test/test_spi.py` | 1 | SPI modes 0, 1, 2, 3 at 3.75 and 7.5 MHz: 16 random bytes each way against a Python SPI peripheral that checks clock idle level and edge count |
| `test/test_i2c.py` | 2 | 100 kHz and 400 kHz against a fake I2C sensor: register read, multi-byte write and read-back, repeated START, NACK from a missing address, SCL frequency and the spec minimum low/high times; clock stretching by the sensor |
| `test/test_recorder.py` | 6 | Exact deltas; a new recording throws away old entries; prescaler; 0xFFFF marker on long gaps; trigger pattern; stop when full; works out a UART signal of unknown speed (finds 57600 baud and the bytes from the log alone); watches the chip's own outputs |
| `test/test_recorder_deep.py` | 6 | The recorder's SRAM buffer, with IHP's own simulation model of the macro: 300 entries kept with the host not reading; exactly 1056 entries, then full; without the deep bit it is the old 32-entry recorder; a new recording clears the SRAM too; the host reads while the pins change on every clock; a new recording started at each of 40 moments while an entry is on its way through the SRAM |
| `test/test_more_protocols.py` | 5 | Protocols added **after** the engine was finished, with no RTL change: I2S microphone (exact 16 kHz; and with gain: any 16 of the 24 bits), WS2812 LEDs (every pulse width), PS/2 keyboard, JTAG (reads the IDCODE from a model with the full 16-state TAP controller) |
| `test/test_two_protocols.py` | 2 | Two different protocols at the same time, one per engine: SPI (40 bytes both ways, exact clock) with a UART transmitter whose frames still equal the hard-wired UART edge for edge; I2C at 400 kHz (write, read back, spec minimum times) with a UART receiver. Both check that the two really overlap in time |
| `test/test_target_roles.py` | 4 | The chip as the **device** on the bus. SPI target: random bytes both ways at 1 and 2 MHz, no reply ready, a controller that stops in the middle of a byte. I2C target at 100 and 400 kHz: other addresses ignored, writes, reads with a repeated START, NACK, SCL held while the host prepares a byte, SDA changing right after SCL. **The chip talks to itself:** engine 0 is the I2C controller, engine 1 the device |
| `test/test_bus_protocols.py` | 5 | SWD: line reset, IDCODE, register write and read-back, parity, never two drivers on the wire, a slow target. 1-Wire: presence, 8-byte serial number with CRC, every slot time. CAN at 500 kbit/s: frames of 0 to 8 bytes with stuff bits, ACK and no ACK (also a late one), losing arbitration at the exact bit without disturbing the winner, waiting for 11 free bits, a sender 1% fast and slow |

The voice part (`voice/`, not in the chip) has its own tests:

| File | Tests | What it checks |
|------|-------|----------------|
| `voice/test/test_model.py` | 5 | The Python model: the filters can never overflow (proved from the worst possible input), weights fit in 6 bits, the Verilog table matches the trained weights |
| `voice/test/test_voice_block.py` | 4 | Every loudness value and score from the Verilog equals the Python model: loud noise, silence, full-scale steps, real recordings |
| `voice/test/test_voice_chip.py` | 5 | Stream port: nothing lost from either engine, a fast engine waits for a busy block. Whole path through real pins: I2S microphone model, engine, stream port, voice block, answer read over the host link ("yes", "no", and a quiet "yes" with the gain program) |

Run them with `voice/test/run.sh` (setup: [VOICE.md](VOICE.md), about 4 minutes).

Every chip test has a 15 ms simulated-time limit, so a broken design fails instead of hanging.

## Do the tests catch bugs?

A test suite that has never failed proves little. So bugs were put into a scratch copy on purpose, one at a time, and the
tests were run on it.

| Part | Bugs | Caught at first | Caught now |
|------|------|-----------------|------------|
| Engine, FIFO, host link, recorder | 12 | 12 | 12 |
| Stream port, voice part, I2S, WS2812 | 12 | 10 | 12 |
| The engine's new instruction fetch | 8 | 5 | 8 |
| Recorder's SRAM buffer | 18 | 18 | 18 |
| Wiring between the two engines | 6 | 6 | 6 |
| The six protocol programs of Dec 27 | 20 | 16 | 20 |
| Separate program memories | 11 | 9 | 9 (the other 2 cannot be seen from outside) |
| **Total** | **87** | **76** | **85** |

The first 12, one by one:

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

The next 12, in the stream port, the voice part and two programs (**all 12 caught** after two fixes):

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

**The six protocol programs of Dec 27.** 20 faults were put into the programs. 16 were caught at once. The other four showed
that the device models were too kind: they answered instantly, and the bus was never busy. The models are now stricter
(slow SWD target, late CAN ACK, SDA changing right after SCL, a busy CAN bus), and **all 20 are caught**.

**The separate program memories.** 11 faults in the wiring (writes into both memories, wrong engine's address, no protection for
a running engine, wrong memory read back, ...). 9 were caught. The other two change nothing that can be seen from outside:
a *stopped* engine looks at another address for a moment, and is back at its start address before it can be started.

## A bug the first test suite missed

`MOV X, ~X` twice in a row gave a wrong result in simulation. The source multiplexer was written as
a Verilog function that read X, Y, ... without having them as inputs, and a simulator only
re-evaluates a function when its inputs change. Two instructions with the same source field in a row
reused the old value. Synthesis would have built the right logic, so simulation and silicon would
have disagreed. All 30 tests passed because no program did this back to back. Fixed with
`always @(*)`; `test_same_source_twice` now guards it.

## Tests on the real gates

All 60 chip tests also pass on the gate-level netlist of the finished layout (`make GATES=yes`; last run Dec 27, 2026). This
checks the logic the tools built, not its speed; speed is checked by timing analysis (below). The SRAM macro
is not made of gates: in this run it is still IHP's simulation model, connected to the real gates around it.

The first run failed all 5 recorder tests, although they pass on the source code. One flip-flop (the
top bit of the recorder's write pointer) stayed unknown (X) after reset. The gates in front of it
computed `not (Q or not Q)`: always 0 on silicon, but a simulator says "unknown or not unknown" is
unknown. So the chip would have worked. The cause was the reset style: a synchronous reset is built
from ordinary gates, which the tool may mix with other logic. The design now uses the flip-flops'
own reset pin.

## The layout

Built with the official Tiny Tapeout flow, LibreLane 3.1.0 (the release Tiny Tapeout's GitHub action uses). The numbers are
from the local build in Docker. "Now": each engine has its own program memory (Dec 27, 2026). "Before": one shared
memory (Dec 26). "No macro": the layout before the SRAM was added (Dec 23).

| Check | Now | Before | No macro |
|-------|-----|--------|----------|
| Routing | 0 errors | 0 errors | 0 errors |
| Antenna rule | 0 violations | 0 violations | 0 violations |
| Setup at 60 MHz (signals arrive in time), worst case (125 °C, 1.08 V) | 2.24 ns to spare | 1.55 ns | 1.85 ns |
| Setup at normal conditions | 7.5 ns to spare | 7.1 ns | 7.3 ns |
| Hold (signals do not arrive too early), worst case (-40 °C, 1.32 V), after 0.25 ns of safety margin | 0.08 ns to spare | 0.06 ns | 0.08 ns |
| Gates with a little more load than recommended / signals that switch slower than recommended (at 125 °C, 1.08 V) | 0 / 20 | 12 / 10 | 5 / 20 |
| Design rules: KLayout with the foundry rules (in the precheck) | 0 errors | 0 errors | 0 errors |
| Design rules: Magic | off: false errors inside the macro (the competition FAQ allows this) | off | 0 errors |
| Layout matches the circuit (LVS) | 0 differences | 0 differences | 0 differences |
| IR drop report | **all VPWR and VGND shapes are connected**, worst drop 0.29 mV (0.02%) | the same, 0.28 mV | passed |
| Official Tiny Tapeout precheck | all 10 checks pass | all 10 checks pass | all 10 checks pass |

## The IR drop report and the SRAM macro

The competition FAQ asks entrants to check "that the IR-drop report says all VPWR/VGND shapes are connected". With an SRAM
macro, the plain report stops with false "shorts" (17 in our chip). Other entrants see the same on Tiny Tapeout's own
[SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example) (issues 1 and 4, open on Dec 27, 2026).

**The cause.** The tile has one layer of power stripes (Metal4), on the same layer as the macro's power pins. Tiny Tapeout's step
`ExtendPowerStripes` runs the stripes straight over the macro. The macro's outline file (LEF) marks a strip between its
two supply pins as "blocked by metal", although the macro's real layout (GDS) has no metal there. Since LibreLane 3.1.0.dev8
the report counts a supply stripe over a blocked area as a short.

**What we do** (`librelane_plugin_irdrop.py`, part of every build):
1. Compare the outline with the real layout. All 104 Metal4 pins must be full of metal (this proves that the check looks at
   the right layer and place). A blocked area is left out only if it holds no metal at all: today 105 of 105.
2. Make a scratch copy of the finished design that uses this corrected outline.
3. Run LibreLane's own report, unchanged, on the scratch copy. It still stops the build on any error.

The chip itself never uses the corrected outline: routing, LVS, GDS, LEF and precheck work with the original files, and
no pin is changed. (The FAQ warns against editing the macro's outline to get past the precheck. This is not that.)

**Does the check still find real faults?** Four faults on purpose, all found: a 0.5 x 0.5 um piece of real metal in a blocked
area under a stripe (reported as a short), a macro layout shifted by 3 um (step 1 refuses), the macro not connected (the design before
`ExtendPowerStripes`), and one power stripe cut off from the rest.

What this does not prove: how much the voltage drops *inside* the macro. The stripe step itself is "not proven in silicon yet"
(Tiny Tapeout's words). This is why the recorder keeps its 32-entry mode, which never uses the macro, and why the
program memory is made of flip-flops.

## Not yet verified

- Magic's design rule check on the layout with the macro: it is switched off, so we cannot show that its errors lie only inside the macro. The foundry's KLayout rules pass on the full layout.
- The SRAM macro on silicon: its power hookup is not yet proven by anyone, and no number exists for the voltage drop inside it.
- The macro's timing inside a gate-level simulation: the tests use its simple model without delays. Its timing is covered by timing analysis only.
- Real silicon or an FPGA. The device models are Python; no real sensor, LED, keyboard or CAN node was connected. We wrote the models
  ourselves from the protocol rules, so a rule we misunderstood would be wrong on both sides.
- Formal proofs: none were made. Random programs were used once, to compare the old and the new engine (above); they are not part
  of the test suite.
