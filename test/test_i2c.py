# SPDX-License-Identifier: Apache-2.0
# I2C controller program (i2c.s) at 100 kHz and 400 kHz on open-drain uio pins,
# against a fake I2C temperature sensor written in Python.
# Pins: SDA = uio[0], SCL = uio[1], both with pull-ups (modelled in tb.v).

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import EdgeLog, Host, assemble_file, load, start

SPEEDS = {
    100_000: dict(LOW_A=155, LOW_B=150, HIGH_A=140, HIGH_B=143),
    400_000: dict(LOW_A=40, LOW_B=35, HIGH_A=30, HIGH_B=33),
}
# I2C spec minimums, in clock cycles at 60 MHz: (SCL low, SCL high)
SPEC_MIN = {100_000: (282, 240), 400_000: (78, 36)}

SENSOR_ADDR = 0x48
WHO_AM_I = 0x0F


class FakeSensor:
    """A Python I2C target with 16 registers.
    Write: [addr+W] [reg] [data...]   Read: [addr+W] [reg] (repeated START) [addr+R] -> data...
    It can stretch the clock (hold SCL low) after each ACK it sends."""

    def __init__(self, dut, addr=SENSOR_ADDR, stretch=0):
        self.dut = dut
        self.addr = addr
        self.stretch = stretch
        self.regs = [random.randrange(256) for _ in range(16)]
        self.regs[WHO_AM_I] = 0xA5
        self.ptr = 0
        self.state = "idle"
        self.starts = 0
        self.stops = 0
        self.task = cocotb.start_soon(self.run())

    def sda(self, level):
        """Open-drain: 0 = pull SDA low, 1 = let go."""
        self.dut.uio_low0.value = 0 if level else 1

    async def hold_scl(self):
        self.dut.uio_low1.value = 1
        await ClockCycles(self.dut.clk, self.stretch)
        self.dut.uio_low1.value = 0

    async def run(self):
        d = self.dut
        prev_scl, prev_sda = 1, 1
        while True:
            await d.i2c_bus.value_change
            scl, sda = int(d.io1.value), int(d.io0.value)
            if scl and prev_scl and sda != prev_sda:
                if sda == 0:
                    self.on_start()
                else:
                    self.on_stop()
            elif scl and not prev_scl:
                self.on_rise(sda)
            elif not scl and prev_scl:
                self.on_fall()
            prev_scl, prev_sda = scl, sda

    def on_start(self):
        self.starts += 1
        self.sda(1)
        self.state, self.bits, self.byte, self.first_write = "addr", 0, 0, True

    def on_stop(self):
        self.stops += 1
        self.sda(1)
        self.state = "idle"

    def on_rise(self, sda):
        if self.state in ("addr", "write"):
            self.byte = (self.byte << 1) | sda
            self.bits += 1
        elif self.state == "ack_check":
            self.master_ack = sda == 0

    def next_read_byte(self):
        self.out = self.regs[self.ptr % 16]
        self.ptr += 1
        self.sda((self.out >> 7) & 1)
        self.bits = 1

    def on_fall(self):
        if self.state in ("addr", "write") and self.bits == 8:
            if self.state == "addr":
                if self.byte >> 1 != self.addr:
                    self.state = "idle"  # not for us: no ACK
                    return
                self.after_ack = "read" if self.byte & 1 else "write"
            else:
                if self.first_write:
                    self.ptr = self.byte
                    self.first_write = False
                else:
                    self.regs[self.ptr % 16] = self.byte
                    self.ptr += 1
                self.after_ack = "write"
            self.sda(0)  # ACK
            self.state = "ack"
        elif self.state == "ack":  # end of our ACK bit
            self.sda(1)
            if self.stretch:
                cocotb.start_soon(self.hold_scl())
            if self.after_ack == "read":
                self.next_read_byte()
                self.state = "read"
            else:
                self.state, self.bits, self.byte = "write", 0, 0
        elif self.state == "read":
            if self.bits < 8:
                self.sda((self.out >> (7 - self.bits)) & 1)
                self.bits += 1
            else:
                self.sda(1)  # let the controller send ACK / NACK
                self.state = "ack_check"
        elif self.state == "ack_check":
            if self.master_ack:
                self.next_read_byte()
                self.state = "read"
            else:
                self.state = "idle"  # NACK: wait for STOP

    def stop(self):
        self.task.cancel()


def word(byte, start=False, stop=False, ack=1):
    """One FIFO word for i2c.s (see the comment at the top of programs/i2c.s)."""
    return (int(start) << 15) | (byte << 7) | (ack << 6) | (int(stop) << 5)


def write_words(addr, reg, data):
    w = [word(addr << 1, start=True), word(reg)]
    w += [word(b, stop=(i == len(data) - 1)) for i, b in enumerate(data)]
    return w


def read_words(addr, reg, n):
    w = [word(addr << 1, start=True), word(reg), word((addr << 1) | 1, start=True)]
    w += [word(0xFF, ack=int(i == n - 1), stop=(i == n - 1)) for i in range(n)]  # NACK the last byte
    return w


async def setup(dut, speed, stretch=0):
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("i2c.s", **SPEEDS[speed]))
    sensor = FakeSensor(dut, stretch=stretch)
    await host.enable(1)
    return host, sensor


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2c_sensor(dut):
    for speed in (100_000, 400_000):
        host, sensor = await setup(dut, speed)
        scl_log = EdgeLog(dut.io1)

        # Read WHO_AM_I.
        res = await host.exchange(0, read_words(SENSOR_ADDR, WHO_AM_I, 1), 4)
        assert [r & 1 for r in res[:3]] == [0, 0, 0], "address / register / address+R not ACKed"
        assert res[3] >> 1 == 0xA5 and res[3] & 1 == 1, "WHO_AM_I wrong (or last byte not NACKed)"

        # Write 3 random bytes to registers 4..6, then read them back with one read.
        data = [random.randrange(256) for _ in range(3)]
        res = await host.exchange(0, write_words(SENSOR_ADDR, 4, data), 5)
        assert all(r & 1 == 0 for r in res), "write not ACKed"
        assert sensor.regs[4:7] == data
        res = await host.exchange(0, read_words(SENSOR_ADDR, 4, 3), 6)
        assert [r >> 1 for r in res[3:]] == data

        # Wrong address: no ACK.
        res = await host.exchange(0, [word(0x50 << 1, start=True, stop=True)], 1)
        assert res[0] & 1 == 1, "a missing device must NACK"
        await ClockCycles(dut.clk, 1000)
        scl_log.stop()
        sensor.stop()
        assert sensor.starts == sensor.stops + 2  # two repeated STARTs, every transaction STOPped

        # SCL timing: frequency and the I2C spec minimum low / high times.
        e = scl_log.edges
        lows = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 0]
        highs = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 1]
        period = min(lows) + min(highs)
        assert abs(60e6 / period - speed) < 0.05 * speed, f"SCL {60e6 / period:.0f} Hz"
        assert min(lows) >= SPEC_MIN[speed][0] and min(highs) >= SPEC_MIN[speed][1]
        dut._log.info(f"I2C {speed // 1000} kHz: SCL {60e6 / period / 1000:.1f} kHz, "
                      f"low {min(lows)} high {min(highs)} cycles; sensor read/write OK")


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2c_clock_stretching(dut):
    """The sensor holds SCL low for 2000 cycles after each ACK; the program must wait."""
    host, sensor = await setup(dut, 400_000, stretch=2000)
    res = await host.exchange(0, read_words(SENSOR_ADDR, WHO_AM_I, 1), 4)
    assert res[3] >> 1 == 0xA5
    sensor.stop()
