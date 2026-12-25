# SPDX-License-Identifier: Apache-2.0
# The recorder's deep buffer (src/rec_buffer.v): a 1024-entry SRAM behind the 32-entry buffer.
# REC_CTRL bit 2 = deep (1 = use the SRAM too, 1056 entries; 0 = 32 entries, as before).
# REC_STATUS bits 5..0 = entries the host can read right now (at most 32).
# REC_COUNT (0x43)    = all entries waiting, in both parts.
# The host reads the same way as before; the SRAM refills the small buffer by itself.

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import REG_REC_COUNT, REG_REC_CTRL, REG_REC_TRIG, Host, start
from test_recorder import rec_ctrl, rec_status, set_in

FRONT = 32            # entries in the small buffer (flip-flops)
DEEP = 1024 + FRONT   # entries with the SRAM switched on
UI3 = 8               # pin number of ui[3]
REC_DEEP = 1 << 2     # REC_CTRL bit 2


async def arm_deep(host, deep=True):
    """Start a recording of ui[7:3] at once (no trigger pattern), with or without the SRAM."""
    await host.write_reg(REG_REC_TRIG, 0)  # mask 0: start at once
    await host.write_reg(REG_REC_CTRL, rec_ctrl(UI3) | (REC_DEEP if deep else 0))


def make_changes(n, first, max_gap):
    """n random pin states (each different from the one before) and the gap after each, in cycles."""
    states, gaps, prev = [], [], first
    for _ in range(n):
        st = random.randrange(32)
        if st == prev:
            st ^= 1
        states.append(st)
        gaps.append(random.randint(1, max_gap))
        prev = st
    return states, gaps


async def play(dut, states, gaps):
    for st, gap in zip(states, gaps):
        set_in(dut, st)
        await ClockCycles(dut.clk, gap)


async def read_ready(host, total):
    """Read `total` entries the careful way: ask how many are ready, read that many, repeat."""
    got = []
    for _ in range(4000):
        if len(got) >= total:
            return got
        ready = (await rec_status(host))["count"]
        if ready:
            got += await host.rec_read(min(ready, total - len(got)))
    raise AssertionError(f"timeout: got {len(got)} of {total} entries")


def check_log(entries, first, states, gaps):
    assert entries[0] == (first, 0), "first entry = pin state when the recording started"
    assert [p for p, _ in entries[1:]] == states, "pin states differ, or entries are out of order"
    assert [d for _, d in entries[2:]] == gaps[:-1], "times between changes differ"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_keeps_every_entry(dut):
    """300 changes while the host reads nothing: far more than the 32-entry buffer holds. All come back, in order."""
    await start(dut)
    host = Host(dut, half=5)
    set_in(dut, 0b11111)
    await arm_deep(host)
    states, gaps = make_changes(300, 0b11111, 40)
    await ClockCycles(dut.clk, 20)
    await play(dut, states, gaps)
    await ClockCycles(dut.clk, 20)
    s = await rec_status(host)
    assert s["recording"] and not s["full"]
    assert s["count"] == FRONT, "the small buffer must be full of the oldest entries"
    assert await host.read_reg(REG_REC_COUNT) == 301
    # Stop recording (entries stay readable). Otherwise the recorder adds a "long gap" marker
    # entry every 65535 cycles while the host is busy reading.
    await host.write_reg(REG_REC_CTRL, 0)
    # 100 entries in one long read: the SRAM must refill the small buffer while the host reads.
    entries = await host.rec_read(100)
    assert await host.read_reg(REG_REC_COUNT) == 201
    entries += await read_ready(host, 201)
    check_log(entries, 0b11111, states, gaps)
    assert await host.read_reg(REG_REC_COUNT) == 0
    assert (await rec_status(host))["count"] == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_stops_when_full(dut):
    """The deep buffer holds exactly 1056 entries, then recording stops. Every entry is right."""
    await start(dut)
    host = Host(dut, half=5)
    set_in(dut, 0)
    await arm_deep(host)
    await ClockCycles(dut.clk, 20)
    for i in range(DEEP + 40):  # more changes than fit, one every 2 cycles
        set_in(dut, (i + 1) & 1)
        await ClockCycles(dut.clk, 2)
    await ClockCycles(dut.clk, 20)
    s = await rec_status(host)
    assert s["full"] and not s["recording"] and s["count"] == FRONT
    assert await host.read_reg(REG_REC_COUNT) == DEEP
    entries = await host.rec_read(DEEP)
    assert entries[0] == (0, 0)
    assert [p for p, _ in entries[1:]] == [(i + 1) & 1 for i in range(DEEP - 1)]
    assert all(d == 2 for _, d in entries[2:])
    assert await host.read_reg(REG_REC_COUNT) == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_off_is_the_old_recorder(dut):
    """Without the deep bit the SRAM is not used: 32 entries, then full. The safe mode if the SRAM fails."""
    await start(dut)
    host = Host(dut)
    set_in(dut, 0)
    await arm_deep(host, deep=False)
    assert await host.read_reg(REG_REC_CTRL) == rec_ctrl(UI3)
    states, gaps = make_changes(FRONT + 8, 0, 6)
    await ClockCycles(dut.clk, 20)
    await play(dut, states, gaps)
    s = await rec_status(host)
    assert s["full"] and s["count"] == FRONT
    assert await host.read_reg(REG_REC_COUNT) == FRONT
    entries = await host.rec_read(FRONT)
    check_log(entries, 0, states[:FRONT - 1], gaps[:FRONT - 1])
    assert await host.read_reg(REG_REC_COUNT) == 0
    # The deep bit reads back when set.
    await arm_deep(host, deep=True)
    assert await host.read_reg(REG_REC_CTRL) == rec_ctrl(UI3) | REC_DEEP


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_rearm_clears(dut):
    """A new recording throws away everything that was not read, in the SRAM too."""
    await start(dut)
    host = Host(dut, half=5)
    set_in(dut, 0)
    await arm_deep(host)
    await ClockCycles(dut.clk, 20)
    old_states, old_gaps = make_changes(120, 0, 5)
    await play(dut, old_states, old_gaps)
    assert await host.read_reg(REG_REC_COUNT) == 121
    await host.rec_read(7)  # read a few, so the read side is in the middle of the SRAM
    last = old_states[-1]
    await arm_deep(host)
    await ClockCycles(dut.clk, 20)
    assert await host.read_reg(REG_REC_COUNT) == 1
    states, gaps = make_changes(90, last, 9)
    await play(dut, states, gaps)
    await ClockCycles(dut.clk, 20)
    assert await host.read_reg(REG_REC_COUNT) == 91
    check_log(await read_ready(host, 91), last, states, gaps)
    # Deep recording, then a recording without the SRAM: nothing old may show up.
    await arm_deep(host)
    await ClockCycles(dut.clk, 20)
    states, gaps = make_changes(60, last, 5)
    await play(dut, states, gaps)
    last = states[-1]
    await arm_deep(host, deep=False)
    await ClockCycles(dut.clk, 20)
    states, gaps = make_changes(10, last, 9)
    await play(dut, states, gaps)
    assert await host.read_reg(REG_REC_COUNT) == 11
    check_log(await host.rec_read(11), last, states, gaps)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_read_while_recording(dut):
    """The host reads during the recording, and the pins sometimes change on every single clock.
    The SRAM can do one thing per clock (writes go first), and still no entry is lost or out of order."""
    await start(dut)
    host = Host(dut, half=5)
    set_in(dut, 0)
    await arm_deep(host)
    await ClockCycles(dut.clk, 20)
    states, gaps, prev = [], [], 0
    for _ in range(12):  # bursts of changes on every clock, then calmer parts
        s, g = make_changes(random.randint(20, 70), prev, 1)
        states += s
        gaps += g
        s, g = make_changes(random.randint(5, 25), s[-1], 30)
        states += s
        gaps += g
        prev = s[-1]
    player = cocotb.start_soon(play(dut, states, gaps))
    entries = []
    while not player.done():  # read whatever is ready, while the pins keep changing
        s = await rec_status(host)
        assert s["recording"]
        if s["count"]:
            entries += await host.rec_read(s["count"])
    assert entries, "the host must have read some entries during the recording"
    await host.write_reg(REG_REC_CTRL, 0)  # stop (no long-gap markers while we read the rest)
    left = await host.read_reg(REG_REC_COUNT)
    entries += await read_ready(host, left)
    assert len(entries) == 1 + len(states)
    check_log(entries, 0, states, gaps)
    assert await host.read_reg(REG_REC_COUNT) == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_deep_arm_while_an_entry_is_on_its_way(dut):
    """An entry takes 3 cycles to travel through the SRAM. Starting a new recording at any moment
    of that trip must still give a clean start: nothing from before the start may show up.
    One pin change is placed at 40 different cycles around the moment the new recording starts."""
    await start(dut)
    host = Host(dut, half=5)
    before = after = 0
    for k in range(40):
        st = 1 + (k % 31)
        set_in(dut, 0)
        await arm_deep(host)
        await ClockCycles(dut.clk, 20)

        async def poke():
            await ClockCycles(dut.clk, 300 + k)  # the write below starts the recording at about cycle 323
            set_in(dut, st)

        cocotb.start_soon(poke())
        await host.write_reg(REG_REC_CTRL, rec_ctrl(UI3) | REC_DEEP)
        await ClockCycles(dut.clk, 30)
        n = await host.read_reg(REG_REC_COUNT)
        assert n in (1, 2), f"k={k}: {n} entries"
        entries = await host.rec_read(n)
        if n == 1:  # the change came before the start: only the start entry, with the new pins
            assert entries == [(st, 0)], f"k={k}: {entries}"
            before += 1
        else:       # the change came after the start
            assert entries[0] == (0, 0) and entries[1][0] == st and entries[1][1] < 40, f"k={k}: {entries}"
            after += 1
    assert before >= 5 and after >= 5, "the 40 cases must lie on both sides of the start"
