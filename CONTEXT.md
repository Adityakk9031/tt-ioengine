# CONTEXT.md: everything a new session needs

Written on Dec 25, 2026, to hand the project over to a new AI session that has not seen the earlier chat.
Last update: Dec 27, 2026. Details live in `docs/`; this file gives the whole picture and says where to look.

**In one paragraph:** we are building an open-source chip that can speak almost any digital protocol, because the
protocols are small programs and not fixed hardware. The chip is designed, tested and laid out, and it is on `main`.
It has two engines with 64 words of program memory each, a recorder with a memory block (SRAM macro), and programs for UART, SPI, I2C,
I2S, WS2812, PS/2, JTAG, SWD, 1-Wire and CAN, some of them in the device role too. The layout meets 60 MHz with 2.24 ns to spare,
and the power report that the competition asks for is clean. GitHub's full build is green. What is left: the submission itself, and
optional extras (real hardware, USB).

## 1. The goal

The [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/).
**Deadline: January 18, 2027, 11:59 pm AoE.** Read on Dec 25, 2026; check the page again for changes. What matters:

- **Submit:** a link to a public repo with RTL, tests and a passing GDS + precheck from the Tiny Tapeout flow; docs of
  the architecture and instruction set; assembler and example programs; a write-up of the verification. A video is
  optional, but they will watch it.
- **The submission form is emailed to people who signed up.** If it did not arrive, the page says to write to them.
- **Judging:** no fixed weights. Flexibility is the main thing: can the chip support protocols it was not designed
  for? Then: protocols shown, anything unique, how it was designed and verified. The write-up is weighed heavily.
- **Area:** 8x4 tiles is the maximum. "We'll favor designs that make the most of the area." SRAM macros are allowed.
- **Protocols:** start with UART, SPI, I2C. Stretch goals: low-speed USB and 10 Mbit Ethernet; the more the chip does
  itself (line coding, CRC, clock recovery), the better. Also named: JTAG, SWD, PS/2, CAN. Running protocols at the
  same time, or both controller and target roles, is a plus.
- **AI tools** are allowed and must be described. Gate-level simulation is strongly recommended.
- **Prize:** about four designs are made on the March 2027 shuttle; winners announced in early February.

## 2. The owner and how to work with them

- New to Verilog. Wants simple words, short code comments, simple code.
- The original plan was step by step: do one step, stop, report, wait for "go". Later they asked to "complete each
  and everything", so steps 2-5 and the voice part were done in one go. Default for new work: `CLAUDE.md` (one step,
  then report), unless they ask for more at once.
- **Report format they asked for:** (1) what each new file does, in simple words, (2) test results, (3) which waveform
  signals to look at and what they should look like, (4) three short questions to check understanding.
- They want everything built and tested, not only described.
- Everything goes into `main` directly. They said no pull requests.
- They often ask "what is going on": give a short status table, what is running, and what they must do.
- They chose the repo name `tt-ioengine` and a public repo.

## 3. Where we are (Dec 27, 2026)

| Part | State |
|------|-------|
| Two engines, host link, FIFOs, recorder (`src/`) | Done, tested |
| Program memory: 64 words **for each engine** (since Dec 27; before, 64 words shared) | Done, tested |
| Deep recorder buffer: SRAM macro 1024 x 32 (`src/rec_buffer.v`) | Done, tested |
| Instruction set v1 and assembler | Done, 48 tests |
| 16 protocol programs (`programs/`, table in `README.md`) | Done, tested against Python device models |
| Device role: SPI target, I2C target | Done. The chip can talk to itself over I2C |
| Chip tests | 60 of 60 pass, on the source code and on the real gates |
| Layout (local build `own64` in `~/tt-work`) | 2.24 ns to spare at 60 MHz in the worst case, hold 0.081 ns, 0 routing errors, LVS match, precheck 10 of 10, 48% of the area |
| IR drop report | **On and clean** since Dec 27: all VPWR and VGND shapes connected, worst drop 0.29 mV |
| GitHub | **All green** for the newest chip commit `91f4d38` ([run 52000871578](https://github.com/Adityakk9031/tt-ioengine/actions/runs/52000871578)): `gds`, `precheck`, `gl_test` (60 of 60) and `viewer` |
| Voice demo (`voice/`, not in the chip) | Works in simulation, 14 tests |
| Demo page and live demo (`demo/`, guide `docs/DEMO.md`) | Work. The live demo was tested with two recordings, not with a live microphone |
| Submission | **Not done.** The form comes by email |
| Real hardware | Nothing tested. No FPGA, no real sensor, no demo board |
| Host code for the RP2350 | Not written |

Draft texts for posts are in `docs/POSTS.local.md`, on the owner's computer only (not in git).

About GitHub:
- `gds` stops with an error if worst-case timing or the IR drop report fails, so "passed" also means that both are fine there.
- GitHub Pages is on since Dec 27, so `viewer` can publish the 3D picture: https://adityakk9031.github.io/tt-ioengine/
- If one job fails for a reason outside the chip, rerun only that job: `gh run rerun <run id> --repo Adityakk9031/tt-ioengine --failed`.
- The `gds` log has about 1000 early "Unconnected shape" warnings (step `GeneratePDN`). They are harmless: the next step joins the
  power wires. The line that counts is "All shapes on net VPWR/VGND are connected" in the last power report.
- Every push that is not marked starts a new run: `gds` takes 45 to 75 minutes, then `gl_test` one to three hours more. For changes to text
  only, put `[skip ci]` in the commit message. **The last commit that changes `src/` or `src/config.json` needs a full run.**

### The entry, and older versions to fall back to

| Commit | Chip | State |
|--------|------|-------|
| `91f4d38` (newer commits change only text) | Own program memory for each engine, SRAM recorder, IR drop report on | **The entry.** Passed everything, also on GitHub (run 52000871578) |
| `95dada1` | One shared 64-word memory, SRAM recorder, IR drop report on | Passed `gds`, `precheck` and `gl_test` on GitHub (run 51994258438) |
| `756d7e6` | No SRAM macro, 29% of the area | Passed everything, also on GitHub (run 51792139116) |

- **The IR drop report.** The competition FAQ asks for it. With an SRAM macro the plain report stops with false shorts, because the macro's
  outline file (LEF) marks an empty Metal4 strip as blocked (issues 1 and 4 of
  https://github.com/TinyTapeout/ttihp-cmos5l-sram-example). `librelane_plugin_irdrop.py` runs the real report on a scratch copy
  with a corrected outline; the chip uses the original files. Details and fault tests: `docs/VERIFICATION.md`. If Tiny Tapeout
  publishes its own fix, use that instead: remove `Project.IRDropReport` from `src/config.json` and the three `irdrop` files.
- **Power for the macro** comes from Tiny Tapeout's step `ExtendPowerStripes` (`librelane_plugin_sram_pdn.py`, `odb_stripes.py`).
- With REC_CTRL bit 2 = 0 the SRAM is never used, so the chip works even if the macro fails on silicon.

### Voice work (Dec 25-26, 2026)

- Tools on this computer: Verilator 5.054 (`brew install verilator`); speech data in `~/tt-work/data` (Mini Speech Commands, official test set v0.02).
- `voice/model/stress.py`: harder tests. New speakers: yes 81%, no 77%, about 5% false alarms on other words. Weak point: quiet speech (36 dB quieter: no 28%, false alarms six times higher).
- `voice/sim/bulk.py`: Verilator run of 2.95 hours of speech through `voice_block.v`; equal to the Python model in every number.
- `programs/i2s_rx_gain.s`: takes lower bits of the microphone's 24-bit sample (setting SKIP), which fixes quiet speech without a chip change. Tested in `test_more_protocols.py` and `voice/test`.
- `tools/build_voice_chip.sh`: trial layout of the chip WITH the voice block (on a copy; `src/` is not touched). Result (build `voice1`): fits (65% of the area) and routes with 0 errors, LVS matches, but 2 paths in the core (`host_wdata` into the program memory) miss 60 MHz in the worst case by 0.72 ns. Not fixed; precheck and gate tests were not run on it. Details: `docs/VOICE.md`, "Layout trial".
- Competition page, read Dec 25: nothing for or against an on-chip voice block; flexibility is the main criterion; designs that use the area are favoured. The AI's advice was to keep the voice block out of the entry.

### Local tools

Everything is in `~/tt-work` (see `tools/README.md`): LibreLane 3.1.0 in `gdsvenv-3.1.0`, the same release as
Tiny Tapeout's `ttihp27a` action since Dec 23. A local build with the macro takes about 20 minutes.

If the process files fail to download ("handshake operation timed out"): one address of GitHub's download server is not
reachable from the owner's network. Fetch them directly, then build again:

```bash
source ~/tt-work/gdsvenv-3.1.0/bin/activate && ciel enable --pdk-root ~/tt-work/pdk --pdk-family ihp-sg13 e73adb4045731ddec21634146d536380057f6a26
```

Git: everything is on **`main`**. The owner wants commits straight to `main`, without pull requests. The session of
Dec 25-26 worked in the worktree branch `claude/folder-docs-analysis-b20690` and pushed it to `main`. Commits use the
owner's GitHub noreply address, set in this clone's git config; **a new clone needs the same setting**, or the owner's
private email becomes public:

```bash
git config user.email 143548997+Adityakk9031@users.noreply.github.com
```

## 4. The chip in five minutes

Top module `tt_um_adityakk9031_ioengine`. Full description: `docs/ARCHITECTURE.md`. Instructions: `docs/ISA.md`.

- **Two engines** (`engine.v`): tiny processors, one 16-bit instruction per 60 MHz clock (16.7 ns). 8 opcodes: JMP, WAIT,
  SET, OUT, IN, DELAY, PUSH/PULL, MOV/CRC. Registers: X, Y, OSR, ISR, CRC (16 bits each).
- **Program memory** (`prog_mem.v`, used twice): 64 words for each engine, flip-flops. For the host: words 0..63 = engine 0,
  64..127 = engine 1. The host can read a program back only while that engine is stopped.
- **Host link** (`spi_target.v`, `host_link.v`): 4-pin SPI, up to about 6 MHz. The demo board's RP2350 loads programs and
  settings. The chip forgets everything without power.
- **FIFOs** (`fifo.v`): 4 words each way per engine.
- **Recorder** (`recorder.v`): saves every pin change with the time since the last one. Trigger, prescaler. 32 entries, or 1056
  with the SRAM buffer (`rec_buffer.v`) switched on.
  This is our main difference from RP2040 PIO: record an unknown signal, work out the protocol, then speak it.
- **Stream port** (in `io_core.v`): a socket for a plug-in block. Switched off in this chip (`HAS_STREAM = 0`).

Program sizes in words (64 per engine): i2c_target 60, i2c 41, i2s_rx_gain 38, can_tx 35, onewire 34, i2s_rx 32, swd 24,
spi_target 19, can_rx 18, spi_cpha1 18, spi_cpha0 17, uart_rx 13, uart_tx 12, ws2812 12, jtag 12, ps2_rx 7.

Things that are easy to get wrong:
- An engine reads the next instruction while it runs the current one. Write programs only while the engine is stopped.
- An engine sees an input change 2 clocks late. WAIT to pin change takes 4 clocks.
- Pins of both engines are ORed together. Never give one pin to both engines.
- Pin numbers 8 and up mean `ui` when reading and `uo` when writing. Only `uio` pins (0-7) can do open-drain.
- DELAY n takes n + 1 clocks, n at most 8191.

## 5. The voice part

A detector for the words "yes" and "no". Guide: `docs/VOICE.md`. Nothing from it is in the competition chip.

```
microphone → engine 0 (i2s_rx.s) → stream port → voice block → register 0x03 → host
```

| Way | Where the AI runs | State |
|-----|-------------------|-------|
| 1 (recommended for the competition) | On the RP2350; the chip only reads the microphone | Chip side tested. RP2350 code not written |
| 2 | On the same chip: `voice/rtl/voice_chip.v` | Works in simulation. Trial layout: 65% of the area, routes, but misses 60 MHz by 0.72 ns in the worst case |
| 3 | On another chip or FPGA | Idea only |

Accuracy with speakers it never heard, small test set: 85% of "yes", 77% of "no", 38 false alarms in 822 one-second clips
of other words. On the larger official test set: 81%, 77%, 95 false alarms in 1,778 clips.
The training data (Google Mini Speech Commands) is not in the repo; the link is in `docs/VOICE.md`.

## 6. How to run things

The folder is called `jane street`; the space breaks `make`. **Always use the link `~/Documents/GitHub/tt-ioengine`.**

| What | Command | Time |
|------|---------|------|
| Chip tests | `cd test && ./run_parallel.sh` (or `make`) | 15-30 s |
| Assembler tests | `python -m pytest asm` | 1 s |
| Voice tests (uses `~/.venvs/tt-voice`) | `voice/test/run.sh` | 4-7 min |
| Local chip build, timing, precheck, gate tests | see `tools/README.md` | about 30-60 min in all |

On a new computer: install Icarus Verilog, then make the two environments (paths without spaces):

```bash
python3 -m venv ~/.venvs/tt-ioengine && ~/.venvs/tt-ioengine/bin/pip install -r test/requirements.txt
```
```bash
python3 -m venv ~/.venvs/tt-voice && ~/.venvs/tt-voice/bin/pip install -r voice/requirements.txt
```
(`train.py` also needs `torch`.) If you clone into a folder without spaces, the link is not needed.

## 7. What went wrong before, so nobody repeats it

**Chip build** (the hardest part; settings in `src/config.json`):
- **Wire load:** the tool assumed half of the real load, because the default leaves out the coupling between wires. So
  it reported "no violations" while the routed layout was up to 4.6 ns too slow. `LAYERS_RC` now holds values measured
  on our own layout. Do not remove it.
- **Only a routed layout tells the truth about speed.** Look at `tools/timing.py`, at the slow condition. Reports from the
  middle of the build show normal conditions only and look much better.
- **Density 45 works.** At 52-56 the placer crashed or the wires were too crowded. At 72 and 80 there were over 2,000 overfull wiring
  spots. 60 placed only with an extra setting (`PL_MAX_PHI_COEFFICIENT` 1.03), and that design was never routed to the end.
- **Settings that did not help:** a wire-length limit (made it slower), `MAX_FANOUT_CONSTRAINT` (the cell library has its
  own limit), a large hold margin (puts delay cells on slow paths), the default synthesis strategy `DELAY 4` (too many
  wires; we use `AREA 0`).
- **Wiring space is the limit, not cell area:** the process has only three metal layers for signals.
- **Small leftovers:** 20 slow signals at 125 °C. Hold is met by only 0.081 ns (on top of 0.25 ns safety). The build accepts these.
- **Read ports cost wires:** one shared program memory of 128 words with three read ports needed 76% more wire and could not be
  routed. Two memories of 64 words with one read port each need less wire than the old single one.
- **SRAM macro:** the normal power step cannot connect it, and the plain IR drop report gives false shorts. Both have their own
  build step now. See section 3.
- **Reading the recorder slowly:** after 65535 ticks without a change it adds a marker entry, so a test that reads
  for a long time must stop the recorder first.

**Verilog and tests:**
- Device models that answer instantly hide bugs. Make them as slow and as awkward as the protocol allows.
- Run `make` and the scripts through the link without a space; inside a worktree use
  `~/Documents/GitHub/tt-ioengine/.claude/worktrees/...`.
- A Verilog *function* that reads outside signals is not re-run when they change. Use `always @(*)`.
- A synchronous reset gave false X values in gate-level simulation. We use the flip-flops' asynchronous reset pin.
- Tests can pass and still miss bugs. We put 87 bugs in on purpose; 9 got through at first and led to better
  tests (table in `docs/VERIFICATION.md`). Do this for every new part: copy the repo, break one line, and check that a test fails.
- After the engine rewrite, the old and new engine were run side by side on random programs (3.6 million cycles, 0
  differences). Do the same after any change that should not alter behaviour.

More: "Problems found" in `docs/AI_USAGE.md`, and `docs/VERIFICATION.md`.

## 8. What is left

**Must do (without these there is no valid entry)**
1. Done (Dec 27): the GitHub run of the newest chip commit passed. Check again after any change in `src/`.
2. Done (Dec 27): GitHub Pages is on and the run is green.
3. Owner: make sure you are signed up and have the submission form by email.
4. Done (Dec 27): all docs read as a judge would, checked against the code and fixed. The owner should read `README.md` and
   `docs/AI_USAGE.md` once: they speak in the owner's name.
5. Submit before the deadline (Jan 18, 2027 AoE), not on the last day.

**Should do (biggest gain for the judges)**

6. **Low-speed USB** (stretch goal; 1.5 Mbit/s = 40 clocks per bit, looks possible as a program with the host's help). 10 Mbit Ethernet
   is only 6 clocks per bit and probably needs helper hardware. Neither has been studied in detail.
7. **Random and formal tests** for the engine. The page names both as methods they like.
8. **Use more of the area.** We use 48%. Wiring went down with the separate memories (37% of the wire space, was 46%), so there is room:
   small helper hardware for USB and Ethernet (bit stuffing, line coding, clock recovery), or two more engines.
   Any change in `src/` needs a new layout, precheck and gate tests.

**Nice to have**

9. **Real hardware.** The design needs more than the 5,280 logic cells of the FPGA used by Tiny Tapeout's `fpga`
    action (UP5K), so **it does not fit**. Use a larger FPGA (for example an ECP5 board), or build a small version
    with one engine for the test. The SRAM macro needs a replacement there (a block RAM).
10. **Host code for the RP2350** (MicroPython): load a program, move data, read the recorder. Then a short demo video.
11. Voice demo, way 1: the integer math of `voice/model/voice_model.py` on the RP2350.
12. Voice chip (way 2): fix the two slow paths, then precheck and gate tests. Only if the owner wants it.

**Suggested plan (a proposal; the owner decides):** items 1-3 now. Freeze `src/` by Jan 8, so there is time for the
layout, gate-level tests and the write-up. Submit by Jan 15.

**Open questions for the owner:** Did the submission form arrive? Is there an FPGA board, and which one? Is anyone else on the team?

**Not verified anywhere:** real silicon or an FPGA; the voltage drop inside the SRAM macro; the macro's timing in
gate-level simulation (the tests use its simple model without delays; timing analysis covers it).

## 9. What happened so far

| Date | What the owner asked | What was done |
|------|----------------------|---------------|
| Dec 18 | Set up the repo from the Tiny Tapeout IHP template; hard-wired UART transmitter (steps 0, 1) | Public repo, rules, first tests |
| Dec 18 | Steps 2-5, then "complete all steps" | Engine, assembler, UART, SPI, I2C, host link, recorder, second engine |
| Dec 23 | "Complete each and everything", and explain how the AI voice part plugs in | Four more protocols, stream port, voice block and training, chip layout that meets 60 MHz, precheck, tests on the real gates |
| Dec 25 | Commit, with the private email hidden | Pushed with the noreply address |
| Dec 25 | A context file and an agents file, to continue with Fable | `CONTEXT.md`, `AGENTS.md`, `tools/`; everything moved to `main` |
| Dec 25 | Study the area options; start the SRAM trial | Deep recorder buffer with an SRAM macro: tests first, then Verilog, then the layout |
| Dec 25 | Research the requirements; test the voice part deeply in simulation | Competition page and FAQ read; harder voice tests, Verilator run, gain program, trial layout of the voice chip |
| Dec 26 | "Memory-block chip" is the entry; commit and push | Rebuilt with LibreLane 3.1.0, precheck, 47 gate tests; pushed as `e4c837e`; GitHub build green except `viewer` |
| Dec 27 | Check the official rules on the IR drop report, fix it, add what the AI had suggested, finish | Report on and clean; SPI and I2C target, SWD, 1-Wire, CAN; own program memory for each engine; new layout |

The owner's original plan, in short:
- Two small engines run tiny programs from shared memory to speak UART, SPI and I2C. (Now each has its own memory.)
- A recorder logs pin changes with timestamps, for reverse engineering: the main difference from RP2040 PIO.
- The demo board's microcontroller loads the programs over a host link.
- Later, a stream port where an AI block can plug in; not in `src/` at first. (The port is now in `src/`, switched off. The
  AI block itself is only in `voice/`.)

How the design changed on the way (reasons in `docs/DECISIONS.md`):
- The hard-wired UART left the chip and became the reference for the tests (`test/ref/uart_tx.v`).
- Synchronous reset became asynchronous reset.
- The engine first did fetch and execute in one clock. Now it fetches the next instruction in parallel.
- `project.v` became a thin wrapper around `io_core.v`, so the voice chip can use the same core.

Not in the repo:
- The finished layout files. They were in a temporary folder on the owner's computer. Get them from the artifacts of a
  GitHub `gds` run (`tt_submission`), or build again with `tools/`.
- The speech recordings for training (link in `docs/VOICE.md`). The trained numbers are in `voice/model/weights.json`.
- The one-off scripts for bugs on purpose and for the old/new engine comparison. Section 7 describes the method.

Three questions the owner has not answered yet (a chance to check understanding):
1. Why does reading the next instruction early let the chip run faster?
2. If the voice block is busy, what does the engine do, and why is no sound data lost?
3. Why is timing checked for a hot chip at low voltage, and not only at room temperature?

## 10. Where to read more

| File | For |
|------|-----|
| `CLAUDE.md` | Rules, pin plan, commands |
| `docs/ARCHITECTURE.md` | Blocks, pins, host link commands, registers, area |
| `docs/ISA.md` | Every instruction, and the assembler |
| `docs/VERIFICATION.md` | All tests, bugs put in on purpose, layout results |
| `docs/DECISIONS.md` | Every design decision and why |
| `docs/AI_USAGE.md` | How AI was used (required by the competition) |
| `docs/VOICE.md` | The voice part |
| `docs/DEMO.md` | Visual demo, how to check everything, video script, the battery question |
| `tools/README.md` | Local chip build |
