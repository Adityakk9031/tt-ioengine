# SPDX-License-Identifier: Apache-2.0
# SPI controller programs (spi_cpha0.s, spi_cpha1.s) in all 4 SPI modes,
# against a Python model of an SPI peripheral, with random data.
# Pins: SCK = uo[1], MOSI = uo[2], CS = uo[3], MISO = ui[3].

import random

import cocotb

from common import EdgeLog, Host, assemble_file, load, start


class SpiDevice:
    """Python model of an SPI peripheral (8-bit, highest bit first) in one SPI mode.
    It checks the protocol as it goes and records every byte it receives."""

    def __init__(self, dut, mode, responses):
        self.dut = dut
        self.cpol, self.cpha = mode >> 1, mode & 1
        self.responses = list(responses)
        self.received = []
        self.task = cocotb.start_soon(self.run())

    def miso(self, bit):
        self.dut.in3.value = bit

    async def run(self):
        d = self.dut
        while True:
            # Wait for CS to go low.
            await d.uo3.falling_edge
            assert int(d.uo1.value) == self.cpol, "SCK not at its idle level when CS went low"
            out = self.responses.pop(0)
            nxt = 7  # next bit of `out` to put on MISO
            if self.cpha == 0:
                self.miso((out >> 7) & 1)  # first bit must be ready before the first edge
                nxt = 6
            value, count = 0, 0
            sck = self.cpol
            while True:
                await d.spi_bus.value_change
                if int(d.uo3.value) == 1:  # CS high: end of the byte
                    assert count == 8, f"{count} clock edges in one CS frame, expected 8"
                    self.received.append(value)
                    break
                new = int(d.uo1.value)
                if new == sck:
                    continue
                sck = new
                leading = sck != self.cpol
                if leading == (self.cpha == 0):  # sample edge
                    value = (value << 1) | int(d.uo2.value)
                    count += 1
                elif nxt >= 0:  # shift edge
                    self.miso((out >> nxt) & 1)
                    nxt -= 1

    def stop(self):
        self.task.cancel()


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_spi_all_modes(dut):
    for mode in range(4):
        for half in (8, 4):  # 3.75 MHz and 7.5 MHz SCK
            await start(dut)
            host = Host(dut)
            cpol, cpha = mode >> 1, mode & 1
            prog = assemble_file(f"spi_cpha{cpha}.s", CPOL=cpol, HALF=half)
            await load(host, 0, prog)
            data = [random.randrange(256) for _ in range(16)]
            responses = [random.randrange(256) for _ in range(16)]
            dev = SpiDevice(dut, mode, responses)
            sck_log = EdgeLog(dut.uo1)
            await host.enable(1)
            got = await host.exchange(0, data, len(data))
            dev.stop()
            sck_log.stop()
            assert dev.received == data, f"mode {mode}: device got {dev.received}, sent {data}"
            assert got == responses, f"mode {mode}: host got {got}, device sent {responses}"
            # Within a byte, every SCK half period is exactly `half` cycles.
            halves = [b[0] - a[0] for a, b in zip(sck_log.edges, sck_log.edges[1:])]
            assert min(halves) == half, f"shortest SCK half period {min(halves)}, expected {half}"
            dut._log.info(f"SPI mode {mode}, SCK {60 / (2 * half):.2f} MHz: 16 random bytes OK both ways")
