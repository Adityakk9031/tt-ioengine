# SPDX-License-Identifier: Apache-2.0
# UART programs running on the engine:
#   - uart_tx.s must give EXACTLY the same waveform as the hard-wired UART from step 1
#   - uart_rx.s must receive random bytes from a Python UART transmitter

import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from common import EdgeLog, Host, assemble_file, load, start

CLKS = {9600: 6250, 115200: 521}


def frames(edges, bit):
    """Cut a TX edge list into frames. Each frame = edge offsets (cycles, value) from its start bit,
    up to and including the start of the stop bit. Also returns the frame start times."""
    out, starts = [], []
    i = 0
    while i < len(edges):
        t0, v = edges[i]
        assert v == 0, f"expected a start bit (falling edge) at cycle {t0}"
        if starts:
            assert t0 - starts[-1] >= 10 * bit, "stop bit too short"
        frame = []
        i += 1
        while i < len(edges) and edges[i][0] - t0 <= 9 * bit:
            frame.append((edges[i][0] - t0, edges[i][1]))
            i += 1
        # The line must be high from the start of the stop bit until the next start bit.
        if i < len(edges):
            assert edges[i][1] == 0
        out.append(tuple(frame))
        starts.append(t0)
    return out, starts


def decode(frame, bit):
    """Byte value of one frame (edge offsets from the start bit)."""
    level, value, k = 0, 0, 0
    for i in range(8):
        t = int((i + 1.5) * bit)
        while k < len(frame) and frame[k][0] <= t:
            level = frame[k][1]
            k += 1
        value |= level << i
    return value


async def ref_send(dut, data):
    """Send bytes back-to-back through the hard-wired reference UART."""
    for b in data:
        dut.ref_data.value = b
        dut.ref_start.value = 1
        prev = int(dut.ref_busy.value)
        while True:
            await RisingEdge(dut.clk)
            now = int(dut.ref_busy.value)
            if prev == 0 and now == 1:
                break
            prev = now
        dut.ref_start.value = 0
    while int(dut.ref_busy.value):
        await RisingEdge(dut.clk)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_tx_program_matches_hardwired(dut):
    """Step 2 proof: the engine running uart_tx.s and the hard-wired UART make identical frames."""
    for baud, n in ((115200, 12), (9600, 3)):
        bit = CLKS[baud]
        await start(dut)
        host = Host(dut)
        dut.ref_clks.value = bit
        await load(host, 0, assemble_file("uart_tx.s", BIT=bit))
        await host.enable(1)
        data = [0x00, 0xFF, 0x55][: min(n, 3)] + [random.randrange(256) for _ in range(n - 3)]

        eng_log, ref_log = EdgeLog(dut.uo1), EdgeLog(dut.ref_tx)
        ref_task = cocotb.start_soon(ref_send(dut, data))
        await host.send(0, data)
        await ref_task
        await ClockCycles(dut.clk, 11 * bit)  # let the engine finish its last byte
        eng_log.stop()
        ref_log.stop()

        eng_edges = eng_log.edges
        while eng_edges and eng_edges[0][1] == 1:  # skip the line going idle-high at start
            eng_edges = eng_edges[1:]
        eng_frames, _ = frames(eng_edges, bit)
        ref_frames, _ = frames(ref_log.edges, bit)
        assert [decode(f, bit) for f in eng_frames] == data
        assert eng_frames == ref_frames, "engine and hard-wired UART waveforms differ"
        dut._log.info(f"{baud} baud: {n} frames identical to the hard-wired UART, edge for edge")


async def py_uart_send(dut, data, bit, stop_bits=None):
    """Python UART transmitter on ui[3]. bit = clock cycles per bit (may be off on purpose)."""
    stop_bits = stop_bits or [1] * len(data)
    for b, stop in zip(data, stop_bits):
        for level in [0] + [(b >> i) & 1 for i in range(8)] + [stop]:
            dut.in3.value = level
            await ClockCycles(dut.clk, bit)
        dut.in3.value = 1
        if stop == 0:
            await ClockCycles(dut.clk, 2 * bit)  # let the receiver resync after a framing error


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_uart_rx_program(dut):
    """uart_rx.s receives random back-to-back bytes, also with the sender 2% fast or slow,
    and drops a byte with a bad stop bit."""
    for baud, n, error in ((115200, 12, 1.0), (115200, 8, 1.02), (115200, 8, 0.98), (9600, 3, 1.0)):
        bit = CLKS[baud]
        await start(dut)
        host = Host(dut)
        await load(host, 0, assemble_file("uart_rx.s", BIT=bit))
        await host.enable(1)
        await ClockCycles(dut.clk, 20)
        data = [random.randrange(256) for _ in range(n)]
        sender = cocotb.start_soon(py_uart_send(dut, data, round(bit * error)))
        got = await host.receive(0, n)
        await sender
        assert got == data, f"{baud} baud x{error}: sent {data}, got {got}"

    # Framing error: the middle byte has stop bit 0 and must be dropped.
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("uart_rx.s", BIT=521))
    await host.enable(1)
    await ClockCycles(dut.clk, 20)
    await py_uart_send(dut, [0x12, 0x34, 0x56], 521, stop_bits=[1, 0, 1])
    await ClockCycles(dut.clk, 2000)
    assert await host.receive(0, 2) == [0x12, 0x56]
    assert (await host.status(0))[1] == 0
