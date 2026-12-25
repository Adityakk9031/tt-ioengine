# SPDX-License-Identifier: Apache-2.0
# Checks of the Python model itself: run with pytest, no simulator needed.
import math
import os

import numpy as np

import export_rom
import voice_model as vm


def test_rom_file_is_up_to_date():
    path = os.path.join(os.path.dirname(export_rom.HERE), "rtl", "voice_rom.v")
    with open(path) as fh:
        assert fh.read() == export_rom.rom_text(vm.Net())


def test_weights_fit():
    n = vm.Net()
    for w in (n.wx, n.wh, n.wo):
        assert np.abs(w).max() <= 31           # 6-bit weights
    for b in (n.bh, n.bo):
        assert np.abs(b).max() <= 127          # 8-bit offsets
    assert 0 <= n.margin < 1 << 16


def test_filters_can_never_overflow():
    """Worst possible sound for each filter: every sample pushes in the worst direction.
    The largest value is the sum of |impulse response|, plus rounding (< 1%)."""
    for f in np.array(vm.COEFF) / 512:
        low = band = x1 = 0.0
        g_low = g_band = 0.0
        for i in range(6000):
            x = 1.0 if i == 0 else 0.0
            p = (x - x1 + x1 / 16) / 2
            x1 = x
            low += f * band
            band += f * (p - low - band / 4)
            g_low, g_band = g_low + abs(low), g_band + abs(band)
        assert max(g_low, g_band) * 32768 * 1.01 < 1 << 19


def test_bands_hear_their_own_pitch():
    """A pure tone is loudest in the filter tuned to it. Loudness steps are 1/8 of a doubling."""
    t = np.arange(4096)
    centers = [round(math.asin(f / 1024) * 16000 / math.pi) for f in vm.COEFF]
    x = np.stack([20000 * np.sin(2 * np.pi * hz * t / 16000) for hz in centers]).astype(int)
    loud = vm.features(x)[:, -1]
    for k in range(16):
        # Its own filter is loudest, or nearly: this simple filter peaks a little low at high pitches.
        assert loud[k, k] >= loud[k].max() - 2
        assert abs(int(loud[k].argmax()) - k) <= 1


def test_log2():
    e = np.unique(np.concatenate([np.arange(64), 2 ** np.arange(28), 2 ** np.arange(1, 28) - 1]))
    want = [0 if v == 0 else math.floor(math.log2(v)) * 8 + int((v / 2 ** math.floor(math.log2(v)) - 1) * 8)
            for v in e.tolist()]
    assert vm.log2_q3(e).tolist() == want
