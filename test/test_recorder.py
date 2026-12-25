# SPDX-License-Identifier: Apache-2.0
# The recorder: on every change of 8 watched pins, it saves (pin state, time since the last entry).
# REC_CTRL: bit 0 = run (writing 1 clears the buffer and arms), bit 1 = watch outputs instead of inputs,
#           bits 7..4 = prescale (one time tick every 2^prescale cycles), bits 11..8 = first pin.
# REC_TRIG: bits 7..0 = trigger mask, bits 15..8 = trigger value. Mask 0 = start at once.

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import REG_REC_CTRL, REG_REC_STATUS, REG_REC_TRIG, Host, assemble_file, load, start
from test_uart import py_uart_send

DEPTH = 32
UI3 = 8  # pin number of ui[3]
UO1 = 8  # pin number of uo[1] (when watching outputs)


def rec_ctrl(base, prescale=0, outputs=False, run=True):
    return int(run) | (int(outputs) << 1) | (prescale << 4) | (base << 8)


async def rec_status(host):
    s = await host.read_reg(REG_REC_STATUS)
    return {"count": s & 0x3F, "armed": (s >> 8) & 1, "recording": (s >> 9) & 1, "full": (s >> 10) & 1}


async def arm(host, base=UI3, prescale=0, outputs=False, mask=0, value=0):
    await host.write_reg(REG_REC_TRIG, (value << 8) | mask)
    await host.write_reg(REG_REC_CTRL, rec_ctrl(base, prescale, outputs))


def set_in(dut, pins):
    """Drive ui[7:3] from a 5-bit value (bit 0 = ui[3])."""
    for i in range(5):
        getattr(dut, f"in{i + 3}").value = (pins >> i) & 1


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_deltas(dut):
    """Each entry has the new pin state and the exact number of cycles since the previous entry."""
    await start(dut)
    host = Host(dut)
    set_in(dut, 0b11111)
    await arm(host)
    gaps = [10, 3, 100, 1, 7000, 2, 55]
    states = [random.randrange(32) for _ in gaps]
    for i in range(len(states)):  # every step must really change the pins
        prev = states[i - 1] if i else 0b11111
        if states[i] == prev:
            states[i] ^= 1
    await ClockCycles(dut.clk, 40)
    for st, gap in zip(states, gaps):
        set_in(dut, st)
        await ClockCycles(dut.clk, gap)
    s = await rec_status(host)
    assert s["count"] == 1 + len(states) and s["recording"]
    entries = await host.rec_read(s["count"])
    assert entries[0] == (0b11111, 0), "first entry = pin state when the trigger fired"
    assert [p for p, _ in entries[1:]] == states
    assert [d for _, d in entries[2:]] == gaps[:-1], "deltas must equal the gaps between changes"
    assert (await rec_status(host))["count"] == 0, "reading removes entries"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_prescale_and_overflow(dut):
    await start(dut)
    host = Host(dut)
    set_in(dut, 0)
    # Prescale 4: one tick every 16 cycles. Gaps of 160 and 800 cycles -> deltas of 10 and 50.
    await arm(host, prescale=4)
    await ClockCycles(dut.clk, 37)
    for st, gap in ((1, 160), (0, 800), (1, 10)):
        set_in(dut, st)
        await ClockCycles(dut.clk, gap)
    entries = await host.rec_read(4)
    assert [d for _, d in entries[2:]] == [10, 50]

    # No change for more than 65535 ticks: an extra entry with the same pins and delta 0xFFFF.
    await arm(host, prescale=0)
    await ClockCycles(dut.clk, 65535 + 1000)
    set_in(dut, 0b10)
    await ClockCycles(dut.clk, 10)
    entries = await host.rec_read((await rec_status(host))["count"])
    assert entries[0] == (1, 0) and entries[1] == (1, 0xFFFF)
    assert entries[2][0] == 0b10 and 1000 <= entries[2][1] <= 1100  # 1000 + host link time


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_trigger_and_full(dut):
    """Changes before the trigger are ignored. When the buffer is full, recording stops."""
    await start(dut)
    host = Host(dut)
    set_in(dut, 0)
    # Trigger when ui[3] = 0 and ui[4] = 1 (mask 0b11, value 0b10).
    await arm(host, mask=0b11, value=0b10)
    for st in (0b01, 0b00, 0b101, 0b11):
        set_in(dut, st)
        await ClockCycles(dut.clk, 20)
        assert (await rec_status(host))["armed"], "must not trigger yet"
    set_in(dut, 0b110)  # trigger
    await ClockCycles(dut.clk, 20)
    s = await rec_status(host)
    assert s["recording"] and s["count"] == 1
    for i in range(DEPTH + 5):
        set_in(dut, i & 1)
        await ClockCycles(dut.clk, 5)
    s = await rec_status(host)
    assert s["full"] and not s["recording"] and s["count"] == DEPTH
    entries = await host.rec_read(DEPTH)
    assert entries[0] == (0b110, 0)


def decode_uart(entries, prescale=0):
    """Reverse engineering: from recorder entries only, find the bit time and decode UART bytes."""
    times, levels, t = [], [], 0
    for pins, delta in entries:
        t += delta << prescale
        times.append(t)
        levels.append(pins & 1)
    # Entry 0 is the trigger, so its time to the first edge means nothing: skip it.
    widths = [b - a for a, b in zip(times[1:], times[2:])]
    bit = min(widths)  # the shortest pulse is one bit

    def level_at(x):
        lv = levels[0]
        for tt, lvl in zip(times, levels):
            if tt <= x:
                lv = lvl
        return lv

    out, i = [], 1
    while i < len(times):
        if levels[i] == 0 and levels[i - 1] == 1:  # falling edge = start bit
            t0 = times[i]
            out.append(sum(level_at(t0 + (k + 1.5) * bit) << k for k in range(8)))
            while i < len(times) and times[i] < t0 + 9.5 * bit:
                i += 1
        else:
            i += 1
    return out, bit


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_reverse_engineer_uart(dut):
    """Record an unknown serial signal, then work out its baud rate and bytes from the log alone."""
    await start(dut)
    host = Host(dut)
    await arm(host)
    unknown_bit = 1041  # 57600 baud; the decoder is not told this
    await ClockCycles(dut.clk, 500)
    await py_uart_send(dut, list(b"Hi!"), unknown_bit)
    await ClockCycles(dut.clk, 3000)
    entries = await host.rec_read((await rec_status(host))["count"])
    data, bit = decode_uart(entries)
    assert bytes(data) == b"Hi!" and bit == unknown_bit
    dut._log.info(f"recorder: found {60e6 / bit:.0f} baud and the bytes {bytes(data)!r}")


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_watches_engine_outputs(dut):
    """Watch the chip's own outputs: record what uart_tx.s sends, decode it with the prescaler on."""
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("uart_tx.s", BIT=521))
    await host.enable(1)
    await ClockCycles(dut.clk, 50)
    await arm(host, base=UO1, prescale=2, outputs=True)
    await host.send(0, list(b"OK"))
    await ClockCycles(dut.clk, 25 * 521)
    entries = await host.rec_read((await rec_status(host))["count"])
    data, _ = decode_uart(entries, prescale=2)
    assert bytes(data) == b"OK"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_recorder_rearm_clears(dut):
    """Starting a new recording throws away entries that were not read."""
    await start(dut)
    host = Host(dut)
    set_in(dut, 0)
    await arm(host)
    for v in (1, 2, 3, 4, 5):
        await ClockCycles(dut.clk, 20)
        set_in(dut, v)
    await ClockCycles(dut.clk, 20)
    assert (await rec_status(host))["count"] == 6
    await arm(host)
    await ClockCycles(dut.clk, 20)
    assert (await rec_status(host))["count"] == 1
    assert await host.rec_read(1) == [(5, 0)]
