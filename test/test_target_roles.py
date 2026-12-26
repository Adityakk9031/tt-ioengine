# SPDX-License-Identifier: Apache-2.0
# The chip as the DEVICE on the bus, not the controller: spi_target.s and i2c_target.s.
# The controller is a Python model, so it decides when things happen and the chip has to follow.

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import Host, assemble_file, load, start
from test_i2c import SPEEDS, read_words, write_words
from test_two_protocols import serve_both


# ---------------------------------------------------------------- SPI
async def spi_controller(dut, data, half):
    """One SPI mode 0 transaction: CS low, all bytes, CS high. Returns the bytes read from the chip.
    MOSI = ui[3], SCK = ui[4], CS = ui[5], MISO = uo[1]."""
    got = []
    dut.in5.value = 0
    await ClockCycles(dut.clk, half)
    for byte in data:
        value = 0
        for i in range(7, -1, -1):
            dut.in3.value = (byte >> i) & 1
            await ClockCycles(dut.clk, half)
            value = value << 1 | int(dut.uo1.value)  # sample just before the rising edge
            dut.in4.value = 1
            await ClockCycles(dut.clk, half)
            dut.in4.value = 0
        got.append(value)
    await ClockCycles(dut.clk, half)
    dut.in5.value = 1
    await ClockCycles(dut.clk, half)
    return got


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_spi_target(dut):
    """Random bytes both ways, in transactions of 1 to 4 bytes, at 1 MHz and at the 2 MHz limit."""
    for half in (30, 15):
        await start(dut)
        dut.in4.value = 0  # SCK idles low
        host = Host(dut)
        await load(host, 0, assemble_file("spi_target.s"))
        await host.enable(1)
        for n in (1, 4, 2, 3):
            replies = [random.randrange(256) for _ in range(n)]
            data = [random.randrange(256) for _ in range(n)]
            await host.send(0, replies)
            await ClockCycles(dut.clk, 50)
            assert await spi_controller(dut, data, half) == replies, f"half={half}: controller read wrong bytes"
            assert await host.receive(0, n) == data, f"half={half}: host got wrong bytes"
        # The host has no reply ready: the controller must read 0, and its byte must still arrive.
        assert await spi_controller(dut, [0xA7], half) == [0]
        assert await host.receive(0, 1) == [0xA7]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_spi_target_broken_byte(dut):
    """The controller stops in the middle of a byte (CS goes high after 3 bits).
    The next transaction must be read correctly again."""
    await start(dut)
    dut.in4.value = 0
    host = Host(dut)
    await load(host, 0, assemble_file("spi_target.s"))
    await host.enable(1)
    dut.in5.value = 0
    for _ in range(3):
        await ClockCycles(dut.clk, 30)
        dut.in4.value = 1
        await ClockCycles(dut.clk, 30)
        dut.in4.value = 0
    await ClockCycles(dut.clk, 30)
    dut.in5.value = 1
    await ClockCycles(dut.clk, 60)
    data = [random.randrange(256) for _ in range(3)]
    await spi_controller(dut, data, 30)
    assert await host.receive(0, 3) == data


# ---------------------------------------------------------------- I2C
class I2cController:
    """Open-drain I2C controller in Python. SDA = uio[0], SCL = uio[1]. Waits when the device stretches SCL."""

    def __init__(self, dut, quarter, quick=False):
        self.dut, self.q = dut, quarter  # quarter = clock cycles per quarter SCL period
        self.quick = quick               # True: SDA changes right after SCL falls (the rules allow 0 ns)
        self.stretched = 0               # longest time the device held SCL low

    def sda(self, level):
        self.dut.uio_low0.value = 1 - level

    async def scl(self, level):
        self.dut.uio_low1.value = 1 - level
        await ClockCycles(self.dut.clk, 1)
        waited = 0
        while level and int(self.dut.io1.value) == 0:
            await ClockCycles(self.dut.clk, 1)
            waited += 1
        self.stretched = max(self.stretched, waited)

    async def wait(self, quarters=1):
        await ClockCycles(self.dut.clk, self.q * quarters)

    async def start(self):
        """START, or repeated START when SCL is low now."""
        self.sda(1)
        await self.wait()
        await self.scl(1)
        await self.wait(2)
        self.sda(0)
        await self.wait(2)
        await self.scl(0)

    async def stop(self):
        self.sda(0)
        await self.wait(2)
        await self.scl(1)
        await self.wait(2)
        self.sda(1)
        await self.wait(2)

    async def bit(self, level):
        if self.quick:
            self.sda(level)
            await self.wait()
        else:
            await self.wait()
            self.sda(level)
        await self.wait()
        await self.scl(1)
        await self.wait()
        seen = int(self.dut.io0.value)
        await self.wait()
        assert int(self.dut.io0.value) == seen, "SDA changed while SCL was high"
        await self.scl(0)
        return seen

    async def write(self, byte):
        """Returns True if the device answered with ACK."""
        for i in range(7, -1, -1):
            await self.bit(byte >> i & 1)
        return await self.bit(1) == 0

    async def read(self, ack):
        value = 0
        for _ in range(8):
            value = value << 1 | await self.bit(1)
        await self.bit(0 if ack else 1)
        return value


ADDR = 0x42


class I2cDevice:
    """The host's side of i2c_target.s: a device with 16 registers.
    Words from the chip: 0xFF00 | address byte at each START, else one written byte."""

    def __init__(self, host):
        self.host, self.regs, self.ptr, self.first, self.log = host, [0] * 16, 0, False, []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        reading = False
        while True:
            tx_level, rx_level, _ = await self.host.status(0)
            for w in await self.host.fifo_read(0, rx_level) if rx_level else []:
                self.log.append(w)
                if w >> 8 == 0xFF:
                    reading, self.first = bool(w & 1), True
                    tx_level = 0
                elif self.first:
                    self.ptr, self.first = w, False
                else:
                    self.regs[self.ptr % 16] = w
                    self.ptr += 1
            if reading and tx_level == 0:  # one byte at a time: the chip holds SCL until it comes
                await self.host.fifo_write(0, [self.regs[self.ptr % 16]])
                self.ptr += 1
                reading = self.more_to_read()

    def more_to_read(self):
        self.want -= 1
        return self.want > 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2c_target(dut):
    """The chip plays a sensor at address 0x42, at 100 and 400 kHz: writes, reads with a repeated START,
    another address on the same bus, and a write that ends right after the register number."""
    for quarter, quick in ((150, False), (38, False), (38, True)):
        await start(dut)
        host = Host(dut)
        prog = assemble_file("i2c_target.s", ADDR=ADDR)
        await load(host, 0, prog)
        await host.enable(1)
        dev = I2cDevice(host)
        bus = I2cController(dut, quarter, quick)
        await ClockCycles(dut.clk, 100)

        # Somebody else's device: no ACK, and its data must not reach our host.
        await bus.start()
        assert not await bus.write(0x55 << 1), "answered to a wrong address"
        await bus.write(ADDR << 1)  # looks like our address, but it is data for the other device
        await bus.stop()

        data = [0x00, 0xFF, 0xA5] + [random.randrange(256) for _ in range(2)]
        await bus.start()
        for b in [ADDR << 1, 3] + data:
            assert await bus.write(b), "no ACK"
        await bus.stop()

        # Read back: write the register number, repeated START, read, NACK the last byte.
        dev.want = len(data)
        await bus.start()
        assert await bus.write(ADDR << 1) and await bus.write(3)
        await bus.start()
        assert await bus.write(ADDR << 1 | 1)
        got = [await bus.read(ack=i < len(data) - 1) for i in range(len(data))]
        await bus.stop()
        assert got == data, f"read {got}, expected {data}"
        assert bus.stretched > 0, "the chip should hold SCL while the host prepares a byte"

        # A different neighbour (only the last address bit differs), then our device once more.
        await bus.start()
        assert not await bus.write((ADDR ^ 1) << 1)
        await bus.stop()
        await bus.start()
        assert await bus.write(ADDR << 1) and await bus.write(9) and await bus.write(0x5A)
        await bus.stop()
        await ClockCycles(dut.clk, 2000)
        dev.task.cancel()
        assert dev.regs[3:8] == data and dev.regs[9] == 0x5A
        w, r = 0xFF00 | ADDR << 1, 0xFF01 | ADDR << 1
        assert dev.log == [w, 3] + data + [w, 3, r] + [w, 9, 0x5A], [hex(x) for x in dev.log]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_chip_talks_to_itself(dut):
    """Both ends of one I2C bus are our own programs: engine 0 is the controller (i2c.s, 41 words),
    engine 1 the device (i2c_target.s, 60 words). Each engine has its own 64 words of program memory."""
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("i2c.s", **SPEEDS[400_000]))
    await load(host, 1, assemble_file("i2c_target.s", ADDR=ADDR))
    await host.enable(0b11)
    await ClockCycles(dut.clk, 100)
    data = [random.randrange(256) for _ in range(3)]
    got = await serve_both(host, {0: write_words(ADDR, 5, data)}, {0: 5, 1: 5})
    assert [w & 1 for w in got[0]] == [0] * 5, "not acknowledged"
    assert got[1] == [0xFF00 | ADDR << 1, 5] + data
    # Read: the device's answers wait in its FIFO before the controller asks.
    answer = [random.randrange(256) for _ in range(2)]
    got = await serve_both(host, {0: read_words(ADDR, 5, 2), 1: answer}, {0: 5, 1: 3})
    assert [w >> 1 for w in got[0][3:]] == answer
    assert got[1] == [0xFF00 | ADDR << 1, 5, 0xFF01 | ADDR << 1]
