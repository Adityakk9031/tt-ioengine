# How AI was used

The competition asks entrants to describe how they used AI tools. This is a running log.

Tool: Claude Code (Claude Opus 5.5, later Opus 5.6), used as a pair programmer. The owner gives each
step as a prompt, reviews the explanation and the code, and runs/reads the tests and waveforms.

| Date       | Step | What the AI did | What the human did |
|------------|------|-----------------|--------------------|
| 2026-12-18 | 0 | Read the competition rules. Created the GitHub repo from the Tiny Tapeout IHP template, installed Icarus Verilog + cocotb, ran the template test. Wrote CLAUDE.md, ISA.md (v0 draft), DECISIONS.md, this file. Set info.yaml (8x4, 60 MHz, top module). | Wrote the project plan, the ISA list, and the rules for the AI. Chose repo name and visibility. |
| 2026-12-18 | 1 | Wrote the UART TX test (Python receiver) first, then `src/uart_tx.v` and wired it to the top module. Ran tests until they passed (5/5). Checked the tests are real by breaking the design on purpose 3 ways (wrong divider, rotated bits, TX not reset); every break was caught. | Reviewing the code, the test results and the waveform. |
| 2026-12-18 | 2-5 | Designed the engine, ISA v1, host link, FIFOs and recorder; wrote the assembler (`asm/ioasm.py`) with its unit tests, the protocol programs (`programs/*.s`), the Python device models (SPI peripheral, fake I2C sensor, UART), all cocotb tests and the RTL. Ran Yosys for an area estimate. Broke the design on purpose 12 ways to check the tests catch bugs. | Asked for all steps at once ("complete all steps"); reviewing. |
| 2026-12-23 | Voice, protocols, chip build | Wrote four new protocol programs and their device models, the stream port, and the voice part (Python model, training, Verilog, tests). Ran the official Tiny Tapeout build locally in Docker, found why it missed 60 MHz, rewrote the engine's instruction fetch and tuned the build settings until the worst case passed. | Asked for everything to be completed, built and tested, and for an explanation of how the voice part plugs in; reviewing. |
| 2026-12-25 | Handover | Wrote `CONTEXT.md`, `AGENTS.md` and the local chip-build scripts in `tools/`. | Decided to continue the project with a new AI session (Claude Fable). |
| 2026-12-25 | Area study, SRAM trial (Claude Fable 5.2) | Read the handover and all sources, re-ran the tests. Studied how to use more area: measured each block's share with Yosys, read the competition rules, the IHP SRAM macro sizes and timing, and Tiny Tapeout's SRAM example. Rebuilt the old layout locally to check the tools (same timing as documented). Wrote the tests for a deep recorder buffer first, then `rec_buffer.v` (SRAM macro behind the recorder's FIFO), then put 18 bugs in on purpose. Then added the macro to the build settings (position, power stripes), built the layout and checked it. Then, for the voice demo: installed Verilator, downloaded two public speech sets, wrote `voice/model/stress.py` (harder tests), `voice/sim/` (fast simulation, 2.95 hours of speech compared with the model), `programs/i2s_rx_gain.s` and a trial layout script. A sub-agent read the competition page and FAQ and reported with quotes. | Chose the next step at each stop ("study the area options", "start the SRAM trial", "go"); reviewing. |

- Dec 26, 2026: after the owner chose the chip with the memory block as the entry, the AI moved the local build scripts to LibreLane 3.1.0, rebuilt the layout and ran precheck and all 47 gate-level tests on it.

## Problems found while building (honest log)

- Assembler: a label `bit:` silently replaced `.define BIT` (names are not case-sensitive), so DELAYs got the wrong length. Found by checking the assembled words by hand; the assembler now rejects such clashes.
- `uart_rx.s` at 9600 baud needed a DELAY of 9372, above the 8191 limit. The assembler caught it; the program now uses two DELAYs.
- Test bench: cancelling a cocotb task that waits on `First(...)` of two signals failed in cocotb 2.1. Fixed by giving each bus one 2-bit wire in `tb.v`.
- Recorder test decoder (Python) took the time from arming to the first edge as a bit width. Fixed in the test; the RTL was right.
- Engine: two instructions in a row with the same MOV source could use a stale value in simulation (see VERIFICATION.md). Found while re-reading the code, not by the tests; a test was added.
- `i2s_rx.s`: the first sample was one bit off, because the first WS change came without a clock edge. Found by the microphone test.
- Voice training: the first network reached only 65% (it was graded at the end of the clip, after it had forgotten the word).
- Chip build: the default settings left the router stuck; gate-level simulation showed X values after reset; worst-case timing missed by up to 4.6 ns. The AI first tried several settings that did not help (one, a wire-length limit, made it worse) before it compared the tool's wire estimates with the finished layout and found them half as large as the real loads. All explained in DECISIONS.md and VERIFICATION.md.
- Local build: the download of the process files failed twice, because one of the four addresses of GitHub's download server could not be reached from the owner's network. Fetching them directly with `ciel` worked.
- Voice tests: the AI's harder tests showed that the detector fails on quiet speech (a real microphone at arm's length is about 36 dB quieter than the training recordings). The first version of the voice work had not tested this. Fix: the program `i2s_rx_gain.s`.
- `i2s_rx_gain.s`: the first version did not assemble (a label had the same name as a setting), and the AI's test wrongly expected zeros after the microphone's 24th bit; the pin carries no data there.
- Layout with the SRAM macro: the first build met timing but stopped at the IR drop report with 17 "shorts" at the macro. The AI found the same failure reported by other entrants on Tiny Tapeout's SRAM example (issues 1 and 4, no answer from the maintainers yet), then checked the macro's real layout itself: no metal where the shorts are reported. It switched off that one report and did not edit the macro's files.
- Deep recorder tests: two new tests failed with one or two entries too many. The design was right: reading 300 entries over the host link takes longer than 65535 cycles, so the recorder added its "long gap" marker entries. The tests now stop the recorder before a long read-out.
- The AI first planned the SRAM as on by default with a bit to switch it off, then turned this around (off by default), so that the old recorder tests stay valid without any change.
- The AI first said the design had 8 ns to spare. That was at typical conditions only; the worst-case report corrected it.
