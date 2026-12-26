# SPDX-License-Identifier: Apache-2.0
# More protocols as programs, with no RTL change: SWD (ARM debug), 1-Wire, CAN (send and receive).

import random

import cocotb
from cocotb.triggers import ClockCycles, First, Timer

from common import Host, assemble_file, cycles, load, start


# ---------------------------------------------------------------- SWD
class SwdTarget:
    """An ARM debug port: SWDIO = uio[0], SWCLK = uio[1]. It reads SWDIO on the rising clock edge
    and changes it after the rising edge. Knows IDCODE (read, address 0) and one register (address 4)."""

    def __init__(self, dut, idcode, delay):
        self.dut, self.idcode, self.reg, self.errors = dut, idcode, 0, []
        self.delay = delay  # clock cycles from the clock edge until SWDIO changes
        self.task = cocotb.start_soon(self.run())

    async def edge(self):
        """Wait for a rising clock edge, return SWDIO at that moment."""
        await self.dut.io1.rising_edge
        return int(self.dut.io0.value)

    async def drive(self, bits):
        """Send bits: each one is put on the wire after a clock edge, and read by the chip at the next."""
        for b in bits:
            await ClockCycles(self.dut.clk, self.delay)
            if int(self.dut.uio_oe.value) & 1:
                self.errors.append("chip and target drive SWDIO at the same time")
            self.dut.uio_low0.value = 1 - b
            await self.edge()
        await ClockCycles(self.dut.clk, self.delay)
        self.dut.uio_low0.value = 0  # let go

    async def run(self):
        ones, awake = 0, False
        while True:
            bit = await self.edge()
            ones = ones + 1 if bit else 0
            if ones >= 50:
                awake, ones = True, 50  # line reset
                continue
            if not awake or not bit:
                continue
            req = [await self.edge() for _ in range(7)]  # APnDP RnW A2 A3 parity stop park
            ones = 0
            if req[4] != sum(req[:4]) % 2 or req[5] != 0 or req[6] != 1:
                self.errors.append(f"bad request {req}")
                awake = False
                continue
            read, addr = req[1], req[2] << 2 | req[3] << 3
            await self.edge()                           # turnaround
            await self.drive([1, 0, 0])                 # ACK = OK, lowest bit first
            if read:
                value = self.idcode if addr == 0 else self.reg
                bits = [value >> i & 1 for i in range(32)]
                await self.drive(bits + [sum(bits) % 2])
                await self.edge()                       # turnaround
            else:
                await self.edge()                       # turnaround
                bits = [await self.edge() for _ in range(32)]
                if await self.edge() != sum(bits) % 2:
                    self.errors.append("bad data parity")
                self.reg = sum(b << i for i, b in enumerate(bits))


class SwdHost:
    """The host's side of swd.s: turns register accesses into FIFO words."""

    def __init__(self, host):
        self.host = host

    @staticmethod
    def write_bits(value, n):
        return [0x10 | (n - 1), value]

    @staticmethod
    def request(read, addr):
        a2, a3 = addr >> 2 & 1, addr >> 3 & 1
        return 0x81 | read << 2 | a2 << 3 | a3 << 4 | (read ^ a2 ^ a3) << 5

    async def reset(self):
        w = []
        for _ in range(4):
            w += self.write_bits(0xFFFF, 16)
        await self.host.send(0, w + self.write_bits(0, 8))

    async def access(self, read, addr, value=0):
        """Returns (ack, data)."""
        w = self.write_bits(self.request(read, addr), 8) + [3]          # request, then read 4 bits
        if read:
            w += [15, 15, 1] + self.write_bits(0, 8)                    # 32 data bits, parity + turnaround
            r = await self.host.exchange(0, w, 4)
            data = r[1] | r[2] << 16
            assert r[3] >> 14 & 1 == bin(data).count("1") % 2, "parity from the target"
        else:
            parity = bin(value).count("1") % 2
            w += [0] + self.write_bits(value & 0xFFFF, 16) + self.write_bits(value >> 16, 16) + self.write_bits(parity, 9)
            r = await self.host.exchange(0, w, 2)
            data = None
        return r[0] >> 13 & 7, data


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_swd(dut):
    """Line reset, read the IDCODE, write a random register value and read it back, at 3.75 and 6 MHz."""
    for half in (8, 5):
        await start(dut)
        host = Host(dut)
        await load(host, 0, assemble_file("swd.s", HALF=half))
        idcode, value = random.randrange(1 << 32), random.randrange(1 << 32)
        target = SwdTarget(dut, idcode, delay=half + 1)  # a slow target: ready only in the second half
        await host.enable(1)
        swd = SwdHost(host)
        await swd.reset()
        assert await swd.access(1, 0) == (1, idcode)
        assert (await swd.access(0, 4, value))[0] == 1
        assert await swd.access(1, 4) == (1, value)
        assert target.reg == value and target.errors == [], target.errors
        target.task.cancel()


# ---------------------------------------------------------------- 1-Wire
US = 60  # clock cycles per microsecond


def crc8(data):
    """The Dallas/Maxim CRC used by all 1-Wire devices."""
    crc = 0
    for byte in data:
        for i in range(8):
            fb = (crc ^ byte >> i) & 1
            crc = crc >> 1 ^ (0x8C if fb else 0)
    return crc


class OneWireDevice:
    """A 1-Wire device on uio[0] that knows the command 0x33 (read ROM). Checks the slot times."""

    def __init__(self, dut, rom):
        self.dut, self.rom, self.errors, self.resets = dut, rom, [], 0
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        d = self.dut
        bits, out, last_fall = [], [], None
        while True:
            await d.io0.falling_edge
            t = cycles()
            if last_fall is not None and t - last_fall < 61 * US:
                self.errors.append(f"slot of only {(t - last_fall) / US:.1f} us")
            last_fall = t
            if out:                                     # read slot: a 0 is held low for 30 us
                if out.pop(0) == 0:
                    d.uio_low0.value = 1
                    await ClockCycles(d.clk, 30 * US)
                    d.uio_low0.value = 0
                continue
            await First(d.io0.rising_edge, Timer(481 * US * 16666, "ps"))
            low = cycles() - t
            if low >= 480 * US:                         # reset pulse: answer with a presence pulse
                if int(d.io0.value) == 0:
                    await d.io0.rising_edge
                self.resets += 1
                await ClockCycles(d.clk, 30 * US)
                d.uio_low0.value = 1
                await ClockCycles(d.clk, 120 * US)
                d.uio_low0.value = 0
                bits, last_fall = [], None
                continue
            if not (1 * US <= low <= 15 * US or 60 * US <= low <= 120 * US):
                self.errors.append(f"low pulse of {low / US:.1f} us")
            bits.append(int(low <= 15 * US))
            if len(bits) == 8:
                if sum(b << i for i, b in enumerate(bits)) == 0x33:
                    out = [byte >> i & 1 for byte in self.rom for i in range(8)]
                bits = []


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_onewire(dut):
    """Reset with nobody there, then with a device: presence, and its 8-byte serial number with a correct CRC."""
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("onewire.s"))
    await host.enable(1)
    assert await host.exchange(0, [0x100], 1) == [1], "nobody is there: no presence pulse"
    rom = [0x28] + [random.randrange(256) for _ in range(6)]
    rom.append(crc8(rom))
    dev = OneWireDevice(dut, rom)
    got = await host.exchange(0, [0x100, 0x33] + [0xFF] * 8, 10)
    assert got[0] == 0, "presence pulse not seen"
    assert got[1] == 0x33, "a written byte must read back as itself"
    assert got[2:] == rom and crc8(got[2:]) == 0
    assert dev.errors == [] and dev.resets == 1, dev.errors


# ---------------------------------------------------------------- CAN
BIT, SAMPLE = 120, 90  # 500 kbit/s at 60 MHz; every bit is read at 75 % of its length


def can_bits(ident, data):
    """A CAN 2.0 data frame from start bit to CRC, with stuff bits, then the CRC delimiter."""
    raw = [0] + [ident >> i & 1 for i in range(10, -1, -1)] + [0, 0, 0] + [len(data) >> i & 1 for i in range(3, -1, -1)]
    raw += [byte >> i & 1 for byte in data for i in range(7, -1, -1)]
    crc = 0
    for b in raw:
        fb = b ^ crc >> 14 & 1
        crc = (crc << 1 & 0x7FFF) ^ (0x4599 if fb else 0)
    raw += [crc >> i & 1 for i in range(14, -1, -1)]
    out = []
    for b in raw:
        out.append(b)
        if out[-5:] == [b] * 5 and stuffed_run(out) == 5:
            out.append(1 - b)
    return out + [1]


def stuffed_run(bits):
    """Length of the run of equal bits at the end."""
    n = 0
    while n < len(bits) and bits[-1 - n] == bits[-1]:
        n += 1
    return n


def can_decode(bits):
    """Find the frame at the start of a raw bit list. Returns (ident, data, bits used up to the CRC)."""
    raw, run, last, used = [], 0, None, 0
    need = 19 + 15
    skip = False
    for b in bits:
        used += 1
        if skip:
            assert b != last, "six equal bits: stuffing error"
            skip, run, last = False, 1, b
        else:
            raw.append(b)
            run = run + 1 if b == last else 1
            last = b
            skip = run == 5
        if len(raw) == 19:
            need = 19 + 8 * int("".join(map(str, raw[15:19])), 2) + 15
        if len(raw) == need and not skip:
            break
    ident = int("".join(map(str, raw[1:12])), 2)
    data = [int("".join(map(str, raw[19 + 8 * i:27 + 8 * i])), 2) for i in range((need - 34) // 8)]
    assert can_bits(ident, data)[:-1] == bits[:used], "CRC or stuffing wrong"
    return ident, data, used


class CanBus:
    """The CAN wire: 0 wins. TX = uo[1], RX = ui[3]. The transceiver delays every change by 10 clocks (170 ns)."""

    def __init__(self, dut):
        self.dut, self.other = dut, 1
        self.task = cocotb.start_soon(self.watch())

    async def watch(self):
        while True:
            await self.dut.uo1.value_change
            self.update()

    def update(self):
        cocotb.start_soon(self._late(int(self.dut.uo1.value) & self.other))

    async def _late(self, level):
        await ClockCycles(self.dut.clk, 10)
        self.dut.in3.value = level

    def drive(self, level):
        self.other = level
        self.update()

    async def receive(self, n_bits, ack, late=0, chip_only=False):
        """Another node: reads n_bits after the start edge, then answers in the ACK slot
        (`late` clock cycles after its start, as at the far end of a long cable)."""
        await (self.dut.uo1 if chip_only else self.dut.in3).falling_edge
        await ClockCycles(self.dut.clk, SAMPLE + 10 * chip_only)
        bits = [int(self.dut.in3.value)]
        for _ in range(n_bits - 1):
            await ClockCycles(self.dut.clk, BIT)
            bits.append(int(self.dut.in3.value))
        await ClockCycles(self.dut.clk, BIT - SAMPLE + late)  # start of the ACK slot
        if ack:
            self.drive(0)
            await ClockCycles(self.dut.clk, BIT)
            self.drive(1)
        return bits

    async def send(self, bits, wait_for_sof):
        """Another node sends a frame, if asked at the same moment as the chip."""
        if wait_for_sof:
            await self.dut.uo1.falling_edge
        for b in bits:
            self.drive(b)
            await ClockCycles(self.dut.clk, BIT)
        self.drive(1)


def can_words(bits):
    """FIFO words for can_tx.s: number of bits - 1, then the bits, highest first."""
    padded = bits + [1] * (-len(bits) % 16)
    return [len(bits) - 1] + [int("".join(map(str, padded[i:i + 16])), 2) for i in range(0, len(padded), 16)]


def words_to_bits(words):
    return [w >> i & 1 for w in words for i in range(15, -1, -1)]


async def can_setup(dut):
    """Engine 0 sends, engine 1 listens on the same pin."""
    await start(dut)
    host = Host(dut)
    tx = assemble_file("can_tx.s", BIT=BIT, SAMPLE=SAMPLE)
    await load(host, 0, tx)
    await load(host, 1, assemble_file("can_rx.s", BIT=BIT, SAMPLE=SAMPLE))
    bus = CanBus(dut)
    await host.enable(0b11)
    return host, bus


class Listener:
    """Reads the words of can_rx.s and feeds the transmitter: both FIFOs are only 4 words deep."""

    def __init__(self, host):
        self.host, self.tx, self.result, self.heard = host, [], [], []
        self.task = cocotb.start_soon(self.run())

    async def run(self):
        while True:
            room_used, res, _ = await self.host.status(0)
            if res:
                self.result += await self.host.fifo_read(0, res)
            if self.tx and room_used < 4:
                n = 4 - room_used
                await self.host.fifo_write(0, self.tx[:n])
                self.tx = self.tx[n:]
            _, rx, _ = await self.host.status(1)
            if rx:
                self.heard += await self.host.fifo_read(1, rx)

    async def wait_result(self, dut, n=1):
        while len(self.result) < n:
            await ClockCycles(dut.clk, 100)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_can_send_and_receive(dut):
    """Frames with 0 to 8 bytes (and with many stuff bits): another node reads them and answers,
    and our own second engine hears the same frame. Then a frame that nobody answers."""
    host, bus = await can_setup(dut)
    io = Listener(host)
    frames = [(0x555, []), (0x000, [0x00] * 3), (0x7F0, [0xFF, 0x00]), (random.randrange(1 << 11), [random.randrange(256) for _ in range(8)])]
    for k, (ident, data) in enumerate(frames + [(0x123, [1])]):
        bits = can_bits(ident, data)
        ack = k < len(frames)
        node = cocotb.start_soon(bus.receive(len(bits), ack, late=45 * (k % 2)))
        io.result, io.heard = [], []
        io.tx = can_words(bits)
        assert await node == bits, "the other node read wrong bits"
        await io.wait_result(dut)
        assert io.result == [0 if ack else 1], f"result {io.result}, acknowledged: {ack}"
        await ClockCycles(dut.clk, 40 * BIT)  # until the listener has seen 16 idle bits
        heard = words_to_bits(io.heard)
        got_id, got_data, used = can_decode(heard)
        assert (got_id, got_data) == (ident, data)
        assert heard[used + 1] == (0 if ack else 1), "ACK bit in the recording"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_can_arbitration(dut):
    """Two nodes start at the same moment. The lower number wins; the chip must let go of the bus at once,
    not disturb the winner's frame, hear it, and send its own frame correctly afterwards."""
    host, bus = await can_setup(dut)
    io = Listener(host)
    mine, winner = can_bits(0x2A5, [1, 2, 3]), can_bits(0x2A1, [0xC0, 0xDE])
    first_diff = next(i for i, (a, b) in enumerate(zip(mine, winner)) if a != b)
    other = cocotb.start_soon(bus.send(winner, wait_for_sof=True))
    io.tx = can_words(mine)
    await io.wait_result(dut)
    assert io.result[0] >> 8 == 0xFF, "the chip did not notice that it lost"
    left = ~io.result[0] & 0xFFFF
    assert len(mine) - 1 - left == first_diff, f"noticed at bit {len(mine) - 1 - left}, expected {first_diff}"
    await other
    await ClockCycles(dut.clk, 40 * BIT)
    assert can_decode(words_to_bits(io.heard))[:2] == (0x2A1, [0xC0, 0xDE]), "the winner's frame was disturbed"

    node = cocotb.start_soon(bus.receive(len(mine), True, chip_only=True))
    io.result, io.heard = [], []
    io.tx = can_words(mine)
    # The bus is busy: short 0 pulses with 8 free bits in between. The chip must wait for 11 free bits.
    for _ in range(4):
        bus.drive(0)
        await ClockCycles(dut.clk, 2 * BIT)
        bus.drive(1)
        t_free = cycles()
        await ClockCycles(dut.clk, 8 * BIT)
        assert int(dut.uo1.value) == 1, "the chip started on a busy bus"
    await dut.uo1.falling_edge
    assert cycles() - t_free >= 10 * BIT, "the chip did not wait for 11 free bits"
    assert await node == mine
    await io.wait_result(dut)
    assert io.result == [0]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_can_receive_clock_error(dut):
    """A sender whose clock is 1 % off: the receiver must re-synchronize on the edges of the frame."""
    host, bus = await can_setup(dut)
    io = Listener(host)
    ident, data = 0x3C3, [random.randrange(256) for _ in range(8)]
    for error in (-0.01, 0.01):
        io.heard = []
        await ClockCycles(dut.clk, 30 * BIT)
        t0, bits = cycles(), can_bits(ident, data)
        for i, b in enumerate(bits):
            bus.drive(b)
            await ClockCycles(dut.clk, t0 + round((i + 1) * BIT * (1 + error)) - cycles())
        bus.drive(1)
        await ClockCycles(dut.clk, 40 * BIT)
        assert can_decode(words_to_bits(io.heard))[:2] == (ident, data), f"clock error {error}"
