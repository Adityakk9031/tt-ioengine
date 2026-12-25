# SPDX-License-Identifier: Apache-2.0
# The voice block alone, compared with the Python model number by number.
import os
import random

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

import voice_model as vm

CLIPS = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "clips.npz"))
NET = vm.Net()


async def boot(dut):
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start())
    dut.in_valid.value = 0
    dut.in_data.value = 0
    dut.ctrl.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def feed(dut, samples):
    """Send samples as fast as the block takes them (the real microphone is 50x slower)."""
    for s in samples:
        await FallingEdge(dut.clk)
        if not int(dut.in_ready.value):
            await RisingEdge(dut.in_ready)
            await FallingEdge(dut.clk)
        dut.in_data.value = int(s) & 0xFFFF
        dut.in_valid.value = 1
        await FallingEdge(dut.clk)
        dut.in_valid.value = 0


class Watch:
    """Collects every loudness value and every set of scores."""

    def __init__(self, dut):
        self.feats, self.scores, self.results = [], [], []
        self.block = dut.dut
        cocotb.start_soon(self.watch_feats(dut))
        cocotb.start_soon(self.watch_scores(dut))

    async def watch_feats(self, dut):
        while True:
            await RisingEdge(self.block.feat_valid)
            for i in range(16):
                await FallingEdge(dut.clk)
                assert int(self.block.feat_idx.value) == i
                self.feats.append(int(self.block.feat.value))

    async def watch_scores(self, dut):
        while True:
            await RisingEdge(self.block.done)
            await ReadOnly()
            b = self.block
            self.scores.append([s.value.to_signed() for s in (b.s_other, b.s_yes, b.s_no)])
            await FallingEdge(dut.clk)
            await FallingEdge(dut.clk)
            self.results.append(int(dut.result.value))   # the judge's answer after this frame


async def compare(dut, x):
    w = Watch(dut)
    await feed(dut, x)
    await ClockCycles(dut.clk, 2500)
    feats = vm.features(x)
    scores = NET.scores(feats)[0]
    assert np.array_equal(np.array(w.feats).reshape(-1, 16), feats[0]), "loudness differs"
    assert np.array_equal(np.array(w.scores), scores), "scores differ"
    found = NET.detect(scores)
    for i, result in enumerate(w.results):                  # right answer, in the right frame
        so_far = [word for frame, word in found if frame <= i]
        assert result == len(so_far) << 8 | (so_far[-1] if so_far else 0), f"judge, frame {i}"
    return found


@cocotb.test()
async def test_exact(dut):
    """Loudness and scores equal the Python model for nasty sound: loud noise, silence, full-scale steps."""
    await boot(dut)
    r = np.random.default_rng(random.randrange(1 << 30))
    x = np.concatenate([r.integers(-32768, 32768, 1536), np.zeros(1024, int),
                        np.where((np.arange(1536) // r.integers(2, 40)) % 2, 32767, -32768),
                        r.integers(-60, 60, 1024)])
    await compare(dut, x)


@cocotb.test()
async def test_words(dut):
    """Real recordings (speakers never used in training) in one stream: other word, yes, quiet noise, no."""
    await boot(dut)
    assert [w for _, w in await compare(dut, CLIPS["stream"].astype(int))] == [1, 2]


@cocotb.test()
async def test_clear(dut):
    """ctrl[0] forgets everything: after it, the same sound gives the same answer as after reset."""
    await boot(dut)
    r = np.random.default_rng(3)
    await feed(dut, r.integers(-30000, 30000, 700))
    dut.ctrl.value = 1
    await ClockCycles(dut.clk, 3)
    assert int(dut.result.value) == 0
    dut.ctrl.value = 0
    await ClockCycles(dut.clk, 2)
    await compare(dut, r.integers(-3000, 3000, 1024))


@cocotb.test()
async def test_loudest(dut):
    """The worst sound for each filter (full-scale square wave at its own pitch) does not overflow."""
    await boot(dut)
    t = np.arange(512)
    x = np.concatenate([np.where(np.sin(2 * np.pi * np.arcsin(f / 1024) / np.pi * t) >= 0, 32767, -32768)
                        for f in vm.COEFF[::3]])
    await compare(dut, x)
