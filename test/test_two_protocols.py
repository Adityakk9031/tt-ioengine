# SPDX-License-Identifier: Apache-2.0
# Two DIFFERENT protocols at the same time, one on each engine, from the one shared program memory.
#   1. SPI controller (engine 0) + UART transmitter (engine 1)
#   2. I2C controller (engine 0) + UART receiver (engine 1)
# The programs are the same files as in the single-protocol tests. Only the pin settings of the
# UART programs change (a register write, no new program): TX moves to uo[4], RX to ui[4].

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import EdgeLog, Host, assemble_file, load, start
from test_i2c import SENSOR_ADDR, SPEEDS, WHO_AM_I, FakeSensor, read_words, write_words
from test_spi import SpiDevice
from test_uart import decode, frames, ref_send

BIT = 521  # 115200 baud
UO4, UI4 = 11, 9  # engine pin numbers of uo[4] (writing) and ui[4] (reading)


async def serve_both(host, tx, n_back, max_polls=5000):
    """One host, two engines: send the words in tx[e] to engine e and collect n_back[e] words
    from it, taking turns, because every FIFO is only 4 words deep."""
    tx = {e: list(w) for e, w in tx.items()}
    got = {e: [] for e in n_back}
    for _ in range(max_polls):
        if not any(tx.values()) and all(len(got[e]) >= n_back[e] for e in n_back):
            return got
        for e in (0, 1):
            tx_level, rx_level, _ = await host.status(e)
            want = n_back.get(e, 0) - len(got.get(e, []))
            if rx_level and want > 0:
                got[e] += await host.fifo_read(e, min(rx_level, want))
            room = 4 - tx_level
            if tx.get(e) and room:
                await host.fifo_write(e, tx[e][:room])
                tx[e] = tx[e][room:]
    raise AssertionError("timeout: the two engines did not finish")


def edges_between(edges, t0, t1):
    """How many edges of a log fall inside the time window t0..t1 (clock cycles)."""
    return sum(1 for t, _ in edges if t0 <= t <= t1)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_spi_and_uart_tx_together(dut):
    """Engine 0 speaks SPI while engine 1 sends UART frames. Neither disturbs the other:
    the SPI data and clock are right, and the UART frames still equal the hard-wired UART edge for edge."""
    await start(dut)
    host = Host(dut)
    dut.ref_clks.value = BIT

    spi = assemble_file("spi_cpha0.s", CPOL=0, HALF=8)            # words 0..16
    uart = assemble_file("uart_tx.s", origin=32, BIT=BIT)         # words 32..43
    uart.config["out_base"] = uart.config["set_base"] = UO4       # TX on uo[4]: uo[1] is the SPI clock
    await load(host, 0, spi)
    await load(host, 1, uart)

    spi_out = [random.randrange(256) for _ in range(40)]
    spi_back = [random.randrange(256) for _ in range(40)]
    uart_data = [0x00, 0xFF, 0x55] + [random.randrange(256) for _ in range(5)]
    dev = SpiDevice(dut, 0, spi_back)
    sck_log, tx_log, ref_log = EdgeLog(dut.uo1), EdgeLog(dut.uo4), EdgeLog(dut.ref_tx)

    await host.enable(0b11)
    ref_task = cocotb.start_soon(ref_send(dut, uart_data))
    got = await serve_both(host, {0: spi_out, 1: uart_data}, {0: len(spi_out)})
    await ref_task
    await ClockCycles(dut.clk, 11 * BIT)  # let the engine finish its last UART byte
    for x in (dev, sck_log, tx_log, ref_log):
        x.stop()

    # SPI: data both ways, and every SCK half period inside a byte is exactly 8 cycles.
    assert dev.received == spi_out, "SPI device got wrong bytes"
    assert got[0] == spi_back, "host got wrong bytes from the SPI device"
    halves = [b[0] - a[0] for a, b in zip(sck_log.edges, sck_log.edges[1:])]
    assert min(halves) == 8, f"shortest SCK half period {min(halves)}, expected 8"

    # UART: the same frames as the hard-wired UART, edge for edge.
    tx_edges = tx_log.edges
    while tx_edges and tx_edges[0][1] == 1:  # skip the line going idle-high at the start
        tx_edges = tx_edges[1:]
    eng_frames, _ = frames(tx_edges, BIT)
    ref_frames, _ = frames(ref_log.edges, BIT)
    assert [decode(f, BIT) for f in eng_frames] == uart_data
    assert eng_frames == ref_frames, "UART waveform changed while SPI was running"

    # They really ran at the same time: many SPI clock edges fall inside the UART frames.
    inside = edges_between(sck_log.edges, tx_edges[0][0], tx_edges[-1][0])
    assert inside >= 16 * 8, f"only {inside} SPI clock edges while the UART was sending"
    dut._log.info(f"SPI 3.75 MHz (40 bytes both ways) + UART 115200 (8 frames, edge-exact): "
                  f"{inside} SPI clock edges inside the UART frames")


async def uart_send_ui4(dut, data):
    """Python UART transmitter on ui[4]."""
    for b in data:
        for level in [0] + [(b >> i) & 1 for i in range(8)] + [1]:
            dut.in4.value = level
            await ClockCycles(dut.clk, BIT)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_i2c_and_uart_rx_together(dut):
    """Engine 0 talks to an I2C sensor (open-drain uio pins) while engine 1 receives UART bytes."""
    await start(dut)
    host = Host(dut)

    i2c = assemble_file("i2c.s", **SPEEDS[400_000])               # words 0..40
    rx = assemble_file("uart_rx.s", origin=len(i2c.words), BIT=BIT)  # words 41..53
    rx.config["in_base"] = UI4                                    # RX on ui[4]
    await load(host, 0, i2c)
    await load(host, 1, rx)
    sensor = FakeSensor(dut)
    scl_log = EdgeLog(dut.io1)
    await host.enable(0b11)
    await ClockCycles(dut.clk, 20)

    uart_data = [random.randrange(256) for _ in range(8)]
    t0 = cocotb.utils.get_sim_time(unit="ps") // 16666
    sender = cocotb.start_soon(uart_send_ui4(dut, uart_data))

    # I2C: write 3 bytes, read them back, read WHO_AM_I. The UART bytes arrive meanwhile.
    data = [random.randrange(256) for _ in range(3)]
    words = write_words(SENSOR_ADDR, 4, data) + read_words(SENSOR_ADDR, 4, 3) + read_words(SENSOR_ADDR, WHO_AM_I, 1)
    got = await serve_both(host, {0: words}, {0: len(words), 1: len(uart_data)})
    await sender
    t1 = cocotb.utils.get_sim_time(unit="ps") // 16666
    scl_log.stop()
    sensor.stop()

    res = got[0]
    assert all(r & 1 == 0 for r in res[:5]), "I2C write not ACKed"
    assert sensor.regs[4:7] == data, "sensor did not get the written bytes"
    assert [r >> 1 for r in res[8:11]] == data, "I2C read-back wrong"
    assert res[14] >> 1 == 0xA5, "WHO_AM_I wrong"
    assert got[1] == uart_data, f"UART: sent {uart_data}, got {got[1]}"

    # SCL still keeps the I2C minimum times (78 low, 36 high at 400 kHz), and it ran during the UART bytes.
    e = scl_log.edges
    lows = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 0]
    highs = [b[0] - a[0] for a, b in zip(e, e[1:]) if a[1] == 1]
    assert min(lows) >= 78 and min(highs) >= 36, f"SCL low {min(lows)} high {min(highs)}"
    inside = edges_between(e, t0, t1)
    assert inside >= 100, f"only {inside} SCL edges while the UART bytes arrived"
    dut._log.info(f"I2C 400 kHz ({len(words)} bytes) + UART RX 115200 (8 bytes): {inside} SCL edges meanwhile")
