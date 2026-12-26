#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""make_demo.py: builds demo/demo.html, one page that shows the simulation results as pictures.

  1. cd test && ./run_parallel.sh demo_capture      (chip simulation -> demo/chip.json)
  2. python demo/make_demo.py                       (needs numpy: use ~/.venvs/tt-voice)

The voice part of the page comes from the bit-exact Python model (voice/model/voice_model.py),
which the tests prove equal to the Verilog. Everything on the page is simulation, not hardware.
"""
import base64, io, json, os, sys, wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "voice", "model"))
import voice_model as vm  # noqa: E402

chip = json.load(open(os.path.join(HERE, "chip.json")))

# ---- voice: run the model on the test recording ("up", "yes", silence, "no") ----
x = np.load(os.path.join(ROOT, "voice", "test", "clips.npz"))["stream"]
net = vm.Net()
feat = vm.features(x)[0]                    # [frames, 16] loudness per band
scores = net.scores(feat[None])[0]          # [frames, 3]  other / yes / no
found = net.detect(scores)                  # [(frame, word)]
buf = io.BytesIO()
with wave.open(buf, "wb") as w:             # the same samples as a WAV file, so the page can play them
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(x.astype("<i2").tobytes())
step = 64                                   # envelope for drawing: min/max of every 64 samples
env = [[int(x[i:i + step].min()), int(x[i:i + step].max())] for i in range(0, len(x), step)]
voice = {"rate": 16000, "samples": int(len(x)), "frame": vm.FRAME, "env": env, "step": step,
         "feat": feat.tolist(), "scores": scores.tolist(), "found": [[int(f), int(wd)] for f, wd in found],
         "margin": int(net.margin), "wav": base64.b64encode(buf.getvalue()).decode(),
         "params": int(sum(np.size(a) for a in (net.wx, net.wh, net.bh, net.leak, net.wo, net.bo)))}

page = open(os.path.join(HERE, "template.html")).read()
page = page.replace("/*CHIP*/null", json.dumps(chip)).replace("/*VOICE*/null", json.dumps(voice))
out = os.path.join(HERE, "demo.html")
open(out, "w").write(page)
print(f"wrote {out} ({len(page) // 1024} KB); words heard: {found}; network numbers: {voice['params']}")
