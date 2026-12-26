# SPDX-License-Identifier: Apache-2.0
# Shared helpers for the cocotb tests:
#   - start(): clock + reset, every input pin at a known value
#   - Host: a model of the board's RP2350 talking to the chip over the 4-pin host link
#   - assemble_file() / load(): assemble a program and load it into an engine
#   - EdgeLog: records every change of a 1-bit signal with its clock-cycle time

import os
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles
from cocotb.utils import get_sim_time

HERE = os.path.dirname(os.path.realpath(__file__))  # realpath: run_parallel.sh uses links
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "asm"))
from ioasm import assemble  # noqa: E402

CLK_PS = 16666  # 60 MHz

# ---- host link commands (docs/ARCHITECTURE.md) ----
CMD_WRITE_PROG = 0x01
CMD_READ_PROG = 0x02
CMD_WRITE_REG = 0x03
CMD_READ_REG = 0x04
CMD_FIFO_WRITE = 0x05
CMD_FIFO_READ = 0x06
CMD_REC_READ = 0x07

# ---- registers ----
REG_ID = 0x00
REG_CTRL = 0x01
CHIP_ID = 0x1E01


def eng_reg(engine, offset):
    """Address of an engine register: 0x10 + 0x10*engine + offset."""
    return 0x10 + 0x10 * engine + offset


E_START, E_PINCFG, E_SHIFT, E_CRCPOLY, E_STATUS, E_X, E_Y, E_CRC = range(8)
REG_REC_CTRL = 0x40
REG_REC_TRIG = 0x41
REG_REC_STATUS = 0x42
REG_REC_COUNT = 0x43


def cycles():
    """Current simulation time in clock cycles."""
    return round(get_sim_time(unit="ps") / CLK_PS)


_clock = {"task": None}


async def start(dut):
    """Start the 60 MHz clock, put every input pin at a known value, reset the chip."""
    # Start the clock only once per test (tests may call start() again to reset).
    if _clock["task"] is None or _clock["task"].done():
        _clock["task"] = cocotb.start_soon(Clock(dut.clk, CLK_PS, unit="ps").start())
    dut.ena.value = 1
    dut.host_sck.value = 0
    dut.host_cs_n.value = 1
    dut.host_mosi.value = 0
    for i in range(3, 8):
        getattr(dut, f"in{i}").value = 1  # idle high (like a UART line)
    for i in range(8):
        getattr(dut, f"uio_low{i}").value = 0
    dut.ref_start.value = 0
    dut.ref_data.value = 0
    dut.ref_clks.value = 521
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


class Host:
    """The board's microcontroller. Speaks SPI mode 0 on host_sck / host_cs_n / host_mosi / host_miso.

    half = clock cycles per half SCK period. 8 -> 3.75 MHz.
    """

    def __init__(self, dut, half=8):
        self.dut = dut
        self.half = half

    async def xfer(self, data):
        """One SPI transaction: CS low, send the bytes, return the bytes read, CS high."""
        d = self.dut
        got = []
        d.host_cs_n.value = 0
        await ClockCycles(d.clk, self.half)
        for byte in data:
            value = 0
            for i in range(7, -1, -1):
                d.host_mosi.value = (byte >> i) & 1
                await ClockCycles(d.clk, self.half)
                d.host_sck.value = 1  # rising edge: both sides sample
                value = (value << 1) | int(d.host_miso.value)
                await ClockCycles(d.clk, self.half)
                d.host_sck.value = 0
            got.append(value)
        await ClockCycles(d.clk, self.half)
        d.host_cs_n.value = 1
        await ClockCycles(d.clk, 2 * self.half)
        return got

    @staticmethod
    def _words_to_bytes(words):
        out = []
        for w in words:
            out += [(w >> 8) & 0xFF, w & 0xFF]
        return out

    @staticmethod
    def _bytes_to_words(b):
        return [(b[i] << 8) | b[i + 1] for i in range(0, len(b), 2)]

    async def write_prog(self, addr, words):
        await self.xfer([CMD_WRITE_PROG, addr] + self._words_to_bytes(words))

    async def read_prog(self, addr, n):
        r = await self.xfer([CMD_READ_PROG, addr] + [0] * (2 * n))
        return self._bytes_to_words(r[2:])

    async def write_reg(self, reg, value):
        await self.xfer([CMD_WRITE_REG, reg, (value >> 8) & 0xFF, value & 0xFF])

    async def read_reg(self, reg):
        r = await self.xfer([CMD_READ_REG, reg, 0, 0])
        return (r[2] << 8) | r[3]

    async def fifo_write(self, engine, words):
        await self.xfer([CMD_FIFO_WRITE, engine] + self._words_to_bytes(words))

    async def fifo_read(self, engine, n):
        r = await self.xfer([CMD_FIFO_READ, engine] + [0] * (2 * n))
        return self._bytes_to_words(r[2:])

    async def status(self, engine):
        """Returns (words waiting for the engine, words waiting for the host, pc)."""
        s = await self.read_reg(eng_reg(engine, E_STATUS))
        return s & 7, (s >> 4) & 7, (s >> 8) & 0x3F

    async def send(self, engine, words):
        """Write words to an engine, waiting whenever its 4-word FIFO is full."""
        words = list(words)
        while words:
            tx_level, _, _ = await self.status(engine)
            room = 4 - tx_level
            if room:
                await self.fifo_write(engine, words[:room])
                words = words[room:]

    async def receive(self, engine, n, max_polls=5000):
        """Read n words from an engine, waiting until they arrive."""
        out = []
        for _ in range(max_polls):
            if len(out) >= n:
                return out
            _, rx_level, _ = await self.status(engine)
            if rx_level:
                out += await self.fifo_read(engine, min(rx_level, n - len(out)))
        raise AssertionError(f"timeout: got {len(out)} of {n} words")

    async def exchange(self, engine, words, n_back, max_polls=5000):
        """Send words to an engine and collect n_back words from it, in one loop
        (both FIFOs are only 4 deep, so sending and receiving must take turns)."""
        words = list(words)
        got = []
        for _ in range(max_polls):
            if not words and len(got) >= n_back:
                return got
            tx_level, rx_level, _ = await self.status(engine)
            if rx_level and len(got) < n_back:
                got += await self.fifo_read(engine, min(rx_level, n_back - len(got)))
            room = 4 - tx_level
            if words and room:
                await self.fifo_write(engine, words[:room])
                words = words[room:]
        raise AssertionError(f"timeout: got {len(got)} of {n_back} words, {len(words)} not sent")

    async def rec_read(self, n):
        """Read n recorder entries. Each is (pins, delta)."""
        r = await self.xfer([CMD_REC_READ, 0] + [0] * (3 * n))
        r = r[2:]
        return [(r[i], (r[i + 1] << 8) | r[i + 2]) for i in range(0, len(r), 3)]

    async def enable(self, mask):
        await self.write_reg(REG_CTRL, mask)


def assemble_file(name, origin=0, **defines):
    with open(os.path.join(ROOT, "programs", name)) as f:
        return assemble(f.read(), origin, defines)


async def load(host, engine, prog, check=True):
    """Load a program into the engine's own memory and configure the engine for it (it stays stopped).
    For the host, words 0..63 belong to engine 0 and words 64..127 to engine 1."""
    c = prog.config
    addr = 64 * engine + prog.origin
    await host.write_prog(addr, prog.words)
    if check:
        assert await host.read_prog(addr, len(prog.words)) == prog.words, "program read-back differs"
    pincfg = c.get("out_base", 0) | (c.get("set_base", 0) << 4) | (c.get("in_base", 0) << 8) | (c.get("jmp_pin", 0) << 12)
    await host.write_reg(eng_reg(engine, E_START), c["start"])
    await host.write_reg(eng_reg(engine, E_PINCFG), pincfg)
    await host.write_reg(eng_reg(engine, E_SHIFT), c.get("out_msb", 0) | (c.get("in_msb", 0) << 1))
    await host.write_reg(eng_reg(engine, E_CRCPOLY), c.get("crc_poly", 0))


class EdgeLog:
    """Records (cycle, new value) for every change of a 1-bit signal."""

    def __init__(self, signal):
        self.signal = signal
        self.edges = []
        self.task = cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            await self.signal.value_change
            self.edges.append((cycles(), int(self.signal.value)))

    def stop(self):
        self.task.cancel()
