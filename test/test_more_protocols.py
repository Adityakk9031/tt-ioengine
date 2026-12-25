# SPDX-License-Identifier: Apache-2.0
# Protocols added after the engine was finished, with no RTL change:
# I2S microphone, WS2812 LEDs, PS/2 keyboard, JTAG. Each one talks to a Python device model.

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

from common import EdgeLog, Host, assemble_file, cycles, load, start


async def boot(dut, name, **defines):
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file(name, **defines))
    return host


class I2sMic:
    """I2S microphone, left channel, 24-bit samples. Data changes when SCK falls,
    one SCK clock after WS changes. While WS = 1 the pin is noise (nobody drives it)."""

    def __init__(self, dut, samples16, words24=None):
        self.dut = dut
        self.samples = list(samples16)
        self.words24 = words24          # full 24-bit words, if the test wants to choose the low bits too
        self.sent = 0
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        d = self.dut
        prev_ws, bits = 1, []
        while True:
            await d.uo1.falling_edge
            # bits[] was filled one clock ago, so the first data bit comes one SCK after WS.
            d.in3.value = bits.pop(0) if bits else random.randrange(2)
            await ClockCycles(d.clk, 1)  # let WS settle (it changes together with SCK)
            ws = int(d.uo2.value)
            if ws == 0 and prev_ws == 1 and self.sent < len(self.samples):
                word = ((self.samples[self.sent] & 0xFFFF) << 8) | random.randrange(256)
                if self.words24:
                    word = self.words24[self.sent]
                bits = [(word >> i) & 1 for i in range(23, -1, -1)]
                self.sent += 1
            prev_ws = ws


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2s_microphone_gain(dut):
    """i2s_rx_gain.s skips the first SKIP bits of the 24-bit word and takes the next 16:
    quiet sound comes out 2**SKIP times louder. The sample rate stays exactly 16 kHz."""
    words = [0x000001, 0xFFFFFE, 0x00ABCD, 0xFF1234, 0x7FFFFF, 0x800000] + [random.randrange(1 << 24) for _ in range(6)]
    for skip in (1, 4, 8, 14):
        host = await boot(dut, "i2s_rx_gain.s", SKIP=skip)
        mic = I2sMic(dut, [0] * len(words), words24=words)
        ws = EdgeLog(dut.uo2)
        await host.enable(1)
        # After its 24 bits the microphone lets go of the pin: with SKIP > 8 the lowest bits are not data.
        mask = 0xFFFF if skip <= 8 else 0xFFFF & ~((1 << (skip - 8)) - 1)
        want = [(w >> (8 - skip)) & 0xFFFF if skip <= 8 else (w << (skip - 8)) & 0xFFFF for w in words]
        got = await host.receive(0, len(words))
        assert [g & mask for g in got] == want, f"SKIP={skip}"
        falls = [t for t, v in ws.edges if v == 0]
        periods = {b - a for a, b in zip(falls[1:], falls[2:])}
        assert periods == {3750}, f"SKIP={skip}: cycles per sample {periods}"
        mic.task.cancel()
        await host.enable(0)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2s_microphone(dut):
    """Random samples arrive unchanged; the sample rate is exactly 3750 cycles (16 kHz)."""
    samples = [0x7FFF, 0x8000, 0x0001, 0xFFFE] + [random.randrange(1 << 16) for _ in range(8)]
    host = await boot(dut, "i2s_rx.s")
    mic = I2sMic(dut, samples)
    ws = EdgeLog(dut.uo2)
    await host.enable(1)
    assert await host.receive(0, len(samples)) == samples
    falls = [t for t, v in ws.edges if v == 0]
    periods = {b - a for a, b in zip(falls[1:], falls[2:])}
    assert periods == {3750}, f"cycles per sample {periods}"
    assert mic.sent == len(samples)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_ws2812_leds(dut):
    """Decode the LED waveform by pulse width, and check every pulse against the datasheet limits."""
    host = await boot(dut, "ws2812.s")
    await host.enable(1)
    log = EdgeLog(dut.uo1)
    colors = [random.randrange(256) for _ in range(9)]  # 3 LEDs, G R B
    await host.send(0, colors)
    await ClockCycles(dut.clk, 9 * 8 * 75 + 200)
    e = [x for x in log.edges]
    while e and e[0][1] != 1:
        e.pop(0)
    highs = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 1]
    lows = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 0]
    assert len(highs) == 72 and set(highs) <= {24, 48}, set(highs)
    got = [sum((highs[8 * i + k] == 48) << (7 - k) for k in range(8)) for i in range(9)]
    assert got == colors
    # A low longer than 50 us (3000 cycles) would latch the LEDs too early.
    assert min(lows) >= 27 and max(lows) < 3000, (min(lows), max(lows))


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_ps2_keyboard(dut):
    """A Python keyboard sends random scan codes at 16.7 kHz (the fastest PS/2 allows)."""
    host = await boot(dut, "ps2_rx.s")
    await host.enable(1)
    await ClockCycles(dut.clk, 50)
    codes = [0x1C, 0xF0] + [random.randrange(256) for _ in range(2)]
    half = 1800  # 30 us
    for code in codes:
        parity = 1 - bin(code).count("1") % 2
        for bit in [0] + [(code >> i) & 1 for i in range(8)] + [parity, 1]:
            dut.uio_low2.value = 1 - bit
            await ClockCycles(dut.clk, half // 2)
            dut.uio_low3.value = 1
            await ClockCycles(dut.clk, half)
            dut.uio_low3.value = 0
            await ClockCycles(dut.clk, half // 2)
    for code, word in zip(codes, await host.receive(0, len(codes))):
        assert word & 1 == 0 and (word >> 10) == 1, "start / stop bit"
        assert (word >> 1) & 0xFF == code
        assert bin(word >> 1 & 0x1FF).count("1") % 2 == 1, "odd parity"


class JtagTarget:
    """A JTAG chip: the real 16-state TAP controller, with a 32-bit IDCODE and a 4-bit IR."""

    NEXT = {  # state: (next if TMS=0, next if TMS=1)
        "reset": ("idle", "reset"), "idle": ("idle", "sel_dr"),
        "sel_dr": ("cap_dr", "sel_ir"), "cap_dr": ("sh_dr", "ex1_dr"), "sh_dr": ("sh_dr", "ex1_dr"),
        "ex1_dr": ("pau_dr", "upd_dr"), "pau_dr": ("pau_dr", "ex2_dr"), "ex2_dr": ("sh_dr", "upd_dr"),
        "upd_dr": ("idle", "sel_dr"),
        "sel_ir": ("cap_ir", "reset"), "cap_ir": ("sh_ir", "ex1_ir"), "sh_ir": ("sh_ir", "ex1_ir"),
        "ex1_ir": ("pau_ir", "upd_ir"), "pau_ir": ("pau_ir", "ex2_ir"), "ex2_ir": ("sh_ir", "upd_ir"),
        "upd_ir": ("idle", "sel_dr"),
    }

    def __init__(self, dut, idcode):
        self.dut, self.idcode = dut, idcode
        self.state, self.dr, self.ir_shift, self.ir = "idle", 0, 0, 0
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        d = self.dut
        while True:
            await RisingEdge(d.uo1)
            tms, tdi = int(d.uo2.value), int(d.uo3.value)
            if self.state == "cap_dr":
                self.dr = self.idcode
            elif self.state == "sh_dr":
                self.dr = (self.dr >> 1) | (tdi << 31)
            elif self.state == "cap_ir":
                self.ir_shift = 0b0001
            elif self.state == "sh_ir":
                self.ir_shift = (self.ir_shift >> 1) | (tdi << 3)
            elif self.state == "upd_ir":
                self.ir = self.ir_shift
            self.state = self.NEXT[self.state][tms]
            await FallingEdge(d.uo1)
            d.in3.value = (self.ir_shift if "ir" in self.state else self.dr) & 1


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_jtag_idcode(dut):
    """Reset the TAP, load an instruction, then read the 32-bit IDCODE, all from host bit patterns."""
    host = await boot(dut, "jtag.s")
    idcode = random.randrange(1 << 32) | 1
    target = JtagTarget(dut, idcode)
    await host.enable(1)
    clocks = [(1, 0)] * 5 + [(0, 0)]                                   # reset, then idle
    clocks += [(1, 0), (1, 0), (0, 0), (0, 0)]                         # go to shift-IR
    clocks += [(int(i == 3), (0b1010 >> i) & 1) for i in range(4)]     # shift in IR = 1010
    clocks += [(1, 0), (0, 0)]                                         # update-IR, idle
    clocks += [(1, 0), (0, 0), (0, 0)]                                 # go to shift-DR
    first = len(clocks)
    clocks += [(int(i == 31), 0) for i in range(32)] + [(1, 0), (0, 0)]
    clocks += [(0, 0)] * (-len(clocks) % 8)
    words = [sum((tms | tdi << 1) << (2 * k) for k, (tms, tdi) in enumerate(clocks[i:i + 8]))
             for i in range(0, len(clocks), 8)]
    got = await host.exchange(0, words, len(words))
    tdo = [(w >> (8 + k)) & 1 for w in got for k in range(8)]
    assert sum(b << i for i, b in enumerate(tdo[first:first + 32])) == idcode
    assert target.ir == 0b1010
