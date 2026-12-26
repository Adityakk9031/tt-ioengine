# Tools: build and check the chip on your own computer

GitHub does all of this after every push. Locally it is quicker to try things. Needs Docker (running),
`uv`, `git` and Icarus Verilog. Tested on an Apple Silicon Mac. Files go to `~/tt-work`
(change it with `TT_WORK=/some/folder`; no spaces in the path).

```bash
tools/setup.sh                 # once
tools/build_chip.sh try1       # about 20 minutes; the last line must be BUILD EXIT 0
tools/timing.py try1           # must say "timing OK"
tools/precheck.sh try1         # last line must be PRECHECK EXIT 0
tools/gate_tests.sh try1       # all chip tests on the real gates, about 20 minutes
```

`tools/build_voice_chip.sh voice1 60` builds a trial layout of the demo chip with the voice block inside
(on a copy; the repo is not changed). A build with the SRAM macro takes about 20 minutes.

To compare settings quickly, stop a build early:
`tools/build_chip.sh try2 OpenROAD.ResizerTimingPostCTS` (a few minutes). Early results do not show
the real speed: only a routed layout does.
