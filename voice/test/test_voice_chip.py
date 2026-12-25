# SPDX-License-Identifier: Apache-2.0
# The whole path through real pins: I2S microphone model -> engine running programs/i2s_rx.s
# -> stream port -> voice block -> the host reads the answer over the 4-pin link.
import os
import random

import cocotb
import numpy as np
from cocotb.triggers import ClockCycles, Timer

import voice_model as vm
from common import Host, assemble, assemble_file, load, start
from test_more_protocols import I2sMic

REG_STREAM, REG_RESULT = 0x02, 0x03
CLIPS = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "clips.npz"))


async def spy(dut, got):
    """Write down every word the block takes."""
    block = dut.user_project.u_voice
    while True:
        await dut.clk.falling_edge
        if int(block.in_valid.value) and int(block.in_ready.value):
            got.append(int(block.in_data.value))


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_stream(dut):
    """Words reach the block unchanged, from either engine; the other engine still talks to
    the host; switching the port off sends words to the host again."""
    await start(dut)
    host = Host(dut)
    got = []

    cocotb.start_soon(spy(dut, got))
    words = [random.randrange(1 << 16) for _ in range(12)]
    copy = "again: PULL\n MOV ISR, OSR\n PUSH\n JMP again"
    for engine in (0, 1):
        got.clear()
        await load(host, engine, assemble(copy, origin=engine * 8))
        await load(host, 1 - engine, assemble(copy, origin=(1 - engine) * 8))
        await host.write_reg(REG_STREAM, 1 | engine << 1)
        assert await host.read_reg(REG_STREAM) == 1 | engine << 1
        await host.enable(3)
        await host.send(engine, words)
        assert await host.exchange(1 - engine, words[:6], 6) == words[:6]
        await ClockCycles(dut.clk, 500)
        assert got == words
        assert (await host.status(engine))[1] == 0
        await host.enable(0)
    await host.write_reg(REG_STREAM, 0)
    await host.enable(3)
    assert await host.exchange(1, words[:6], 6) == words[:6]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_stream_waits(dut):
    """An engine that pushes much faster than the block works must wait, and lose nothing."""
    await start(dut)
    host = Host(dut)
    got = []
    cocotb.start_soon(spy(dut, got))
    for engine in (0, 1):
        got.clear()
        await load(host, engine, assemble("SET X, 19\nloop: MOV ISR, X\n PUSH\n JMP X--, loop\nend: JMP end"))
        await host.write_reg(REG_STREAM, 1 | engine << 1)
        await host.enable(1 << engine)
        await ClockCycles(dut.clk, 20 * 70)
        await host.enable(0)
        assert got == list(range(19, -1, -1))


async def hear(dut, name, code):
    await start(dut)
    host = Host(dut)
    # HALF=4, PAD=0: the fastest microphone clock, so 1 second of sound takes 0.14 s of simulated time.
    await load(host, 0, assemble_file("i2s_rx.s", HALF=4, PAD=0))
    await host.write_reg(REG_STREAM, 1)
    samples = CLIPS[name]
    mic = I2sMic(dut, samples.tolist())
    await host.enable(1)
    while mic.sent < len(samples):
        await Timer(100, unit="us")   # sleep (cheaper than counting clock cycles)
    await ClockCycles(dut.clk, 3000)
    found = vm.Net().detect(vm.Net().scores(vm.features(samples))[0])
    assert found and found[-1][1] == code, "the model itself must hear the word"
    assert await host.read_reg(REG_RESULT) == len(found) << 8 | code


@cocotb.test()
async def test_hear_yes(dut):
    await hear(dut, "yes", 1)


@cocotb.test()
async def test_hear_no(dut):
    await hear(dut, "no", 2)


@cocotb.test()
async def test_hear_quiet_yes(dut):
    """A quiet microphone (the word 16 times quieter, in the low bits of its 24-bit samples) and
    programs/i2s_rx_gain.s with SKIP=4: the block gets the same sound and hears the word."""
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("i2s_rx_gain.s", HALF=4, PAD=0, SKIP=4))
    await host.write_reg(REG_STREAM, 1)
    samples = CLIPS["yes"]
    quiet = [(int(s) << 4) & 0xFFFFFF for s in samples]        # 24-bit word: the sample 4 bits lower than usual
    mic = I2sMic(dut, [0] * len(samples), words24=quiet)
    await host.enable(1)
    while mic.sent < len(samples):
        await Timer(100, unit="us")
    await ClockCycles(dut.clk, 3000)
    found = vm.Net().detect(vm.Net().scores(vm.features(samples))[0])
    assert await host.read_reg(REG_RESULT) == len(found) << 8 | 1
