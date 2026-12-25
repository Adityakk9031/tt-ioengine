# SPDX-License-Identifier: Apache-2.0
"""Bit-exact integer model of the voice block (voice/rtl/). numpy only.

Sound in (16-bit samples, 16 kHz) -> which word was said (0 = nothing, 1 = "yes", 2 = "no").

Part 1, features: 16 band-pass filters split the sound into pitch ranges, like the bars of a
    music equalizer. Every 512 samples (32 ms) each band gives its loudness as an 8-bit log2.
Part 2, network: a tiny recurrent neural network (32 "neurons" that remember a little)
    looks at the 16 numbers and scores: other / yes / no.
Part 3, decision: a word must win clearly for HOLD frames in a row to be reported.

All shifts are arithmetic (round down), exactly as >>> in Verilog.
"""

import json
import math
import os

import numpy as np

BANDS = 16
FRAME = 512
HIDDEN = 32
CLASSES = 3
FEAT_OFFSET = 128   # log2 loudness is 0..223; the network sees (loudness - 128)
H_FRAC = 4          # extra fraction bits kept in the neuron state
T_SHIFT = 5         # scale of the neuron input sum
HOLD = 3            # frames in a row a word must win
QUIET = 16          # frames ignored after a detection (0.5 s)


def band_coeffs(rate=16000):
    """Filter tuning numbers: f = 2 sin(pi * fc / rate), times 512. Centers from 150 Hz to 4 kHz."""
    mel = lambda hz: 2595 * math.log10(1 + hz / 700)
    lo, hi = mel(150), mel(4000)
    centers = [700 * (10 ** ((lo + (hi - lo) * k / (BANDS - 1)) / 2595) - 1) for k in range(BANDS)]
    return [round(512 * 2 * math.sin(math.pi * fc / rate)) for fc in centers]


COEFF = band_coeffs()


def log2_q3(e):
    """8 * log2(e), rounded down, by looking at the top bit and the 3 bits after it."""
    e = np.asarray(e, dtype=np.int64)
    msb = np.zeros_like(e)
    for s in (16, 8, 4, 2, 1):
        big = (e >> msb) >= (1 << s)
        msb = np.where(big, msb + s, msb)
    frac = np.where(msb >= 3, e >> np.maximum(msb - 3, 0), e << np.maximum(3 - msb, 0)) & 7
    return np.where(e == 0, 0, msb * 8 + frac)


def features(x):
    """x: int samples [clips, time]. Returns loudness [clips, frames, BANDS], 0..223."""
    x = np.atleast_2d(np.asarray(x)).astype(np.int64)
    n, t = x.shape
    f = np.array(COEFF, dtype=np.int64)
    low = np.zeros((n, BANDS), np.int64)
    band = np.zeros((n, BANDS), np.int64)
    acc = np.zeros((n, BANDS), np.int64)
    x1 = np.zeros(n, np.int64)
    out = []
    for i in range(t):
        p = (x[:, i] - x1 + (x1 >> 4)) >> 1     # pre-emphasis: boost high pitches
        x1 = x[:, i]
        low += (f * band) >> 9
        high = p[:, None] - low - (band >> 2)
        band += (f * high) >> 9
        acc += np.abs(band)
        if i % FRAME == FRAME - 1:
            out.append(log2_q3(acc))
            acc[:] = 0
    assert np.abs(low).max() < 1 << 19 and np.abs(band).max() < 1 << 19, "filter overflow"
    return np.stack(out, 1)


class Net:
    """The trained network, integers only."""

    def __init__(self, path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "weights.json")):
        with open(path) as fh:
            w = json.load(fh)
        self.wx = np.array(w["wx"], np.int64)      # [HIDDEN, BANDS]
        self.wh = np.array(w["wh"], np.int64)      # [HIDDEN, HIDDEN]
        self.bh = np.array(w["bh"], np.int64)      # [HIDDEN]
        self.leak = np.array(w["leak"], np.int64)  # [HIDDEN], shift 0..3: how slowly a neuron changes
        self.wo = np.array(w["wo"], np.int64)      # [CLASSES, HIDDEN]
        self.bo = np.array(w["bo"], np.int64)      # [CLASSES]
        self.margin = w["margin"]

    def scores(self, feat):
        """feat [clips, frames, BANDS] -> scores [clips, frames, CLASSES]"""
        n, t, _ = feat.shape
        h = np.zeros((n, HIDDEN), np.int64)        # state with H_FRAC extra bits
        out = []
        for i in range(t):
            x = feat[:, i] - FEAT_OFFSET
            u = x @ self.wx.T + (h >> H_FRAC) @ self.wh.T + self.bh * 64
            target = np.clip(u >> T_SHIFT, -128, 127)
            h = h + (((target << H_FRAC) - h) >> self.leak)
            out.append((h >> H_FRAC) @ self.wo.T + self.bo * 64)
        return np.stack(out, 1)

    def detect(self, scores, margin=None, hold=HOLD):
        """Streaming decision for ONE stream: scores [frames, CLASSES] -> list of (frame, word)."""
        margin = self.margin if margin is None else margin
        run, last, quiet, found = 0, 0, 0, []
        for i, (other, yes, no) in enumerate(scores):
            best, s, rival = (1, yes, max(no, other)) if yes >= no else (2, no, max(yes, other))
            win = best if s - rival > margin else 0
            if quiet:
                quiet -= 1
                run = 0
            elif win and win == last:
                run += 1
                if run == hold - 1:
                    found.append((i, int(win)))
                    quiet, run = QUIET, 0
            else:
                run = 0
            last = win
        return found
