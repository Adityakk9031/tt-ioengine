# SPDX-License-Identifier: Apache-2.0
# Tests for the hard-wired UART transmitter from step 1 (test/ref/uart_tx.v).
# It now lives only in the testbench, as the golden reference for the engine's uart_tx.s.
# Testbench signals: ref_start, ref_data, ref_clks (clocks per bit) -> ref_tx, ref_busy.

import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge, Timer
from cocotb.utils import get_sim_time

from common import CLK_PS, start

CLKS = {9600: 6250, 115200: 521}


async def setup(dut, baud):
    await start(dut)
    dut.ref_clks.value = CLKS[baud]
    await ClockCycles(dut.clk, 2)
    assert int(dut.ref_tx.value) == 1, "TX must idle high after reset"
    assert int(dut.ref_busy.value) == 0


async def uart_receive(signal, clk, baud, max_wait_bits=30):
    """Python UART receiver. Returns (byte, start_time_ns). Uses real time (1/baud per bit)."""
    bit_ns = 1e9 / baud
    for _ in range(int(max_wait_bits * bit_ns / (CLK_PS / 1000))):
        if int(signal.value) == 0:
            break
        await RisingEdge(clk)
    else:
        raise AssertionError("timeout: no start bit")
    start_ns = get_sim_time(unit="ns")
    await Timer(bit_ns / 2, unit="ns", round_mode="round")
    assert int(signal.value) == 0, "start bit is not 0 in its middle"
    value = 0
    for i in range(8):
        await Timer(bit_ns, unit="ns", round_mode="round")
        value |= int(signal.value) << i
    await Timer(bit_ns, unit="ns", round_mode="round")
    assert int(signal.value) == 1, "stop bit is not 1 (framing error)"
    return value, start_ns


async def send_byte(dut, value):
    """Hold start high until the transmitter takes the byte (busy goes 0 -> 1)."""
    dut.ref_data.value = value
    dut.ref_start.value = 1
    prev = int(dut.ref_busy.value)
    for _ in range(200_000):
        await RisingEdge(dut.clk)
        now = int(dut.ref_busy.value)
        if prev == 0 and now == 1:
            break
        prev = now
    else:
        raise AssertionError("transmitter never started")
    dut.ref_start.value = 0


async def send_and_check(dut, baud, data):
    results = []

    async def rx():
        for _ in data:
            results.append(await uart_receive(dut.ref_tx, dut.clk, baud))

    task = cocotb.start_soon(rx())
    for b in data:
        await send_byte(dut, b)
    await task
    got = [r[0] for r in results]
    assert got == data, f"sent {[hex(x) for x in data]}, received {[hex(x) for x in got]}"
    return results


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_tx_9600_random(dut):
    await setup(dut, 9600)
    await send_and_check(dut, 9600, [random.randrange(256) for _ in range(4)])


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_tx_115200_random(dut):
    await setup(dut, 115200)
    await send_and_check(dut, 115200, [0x00, 0xFF, 0x55, 0xAA] + [random.randrange(256) for _ in range(16)])


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_tx_back_to_back(dut):
    for baud, n in ((115200, 8), (9600, 3)):
        await setup(dut, baud)
        results = await send_and_check(dut, baud, [random.randrange(256) for _ in range(n)])
        frame_ns = 10 * 1e9 / baud
        for (_, t0), (_, t1) in zip(results, results[1:]):
            assert abs((t1 - t0) - frame_ns) < frame_ns * 0.001 + 5 * CLK_PS / 1000


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_tx_reset_mid_byte(dut):
    for baud in (9600, 115200):
        await setup(dut, baud)
        bit_ns = 1e9 / baud
        await send_byte(dut, 0x00)
        await Timer(4.5 * bit_ns, unit="ns", round_mode="round")
        assert int(dut.ref_tx.value) == 0
        dut.rst_n.value = 0
        await ClockCycles(dut.clk, 3)
        assert int(dut.ref_tx.value) == 1, "TX must be 1 (idle) during reset"
        assert int(dut.ref_busy.value) == 0
        await ClockCycles(dut.clk, 7)
        dut.rst_n.value = 1
        for _ in range(int(12 * bit_ns / (CLK_PS / 1000))):
            await RisingEdge(dut.clk)
            assert int(dut.ref_tx.value) == 1, "TX left idle after reset without a send"
        await send_and_check(dut, baud, [0xA5])
