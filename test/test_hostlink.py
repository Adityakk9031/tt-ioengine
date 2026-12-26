# SPDX-License-Identifier: Apache-2.0
# Tests for the host link: the 4-pin SPI port the board's RP2350 uses to load programs,
# write settings and move data to and from the engines.

import random

import cocotb
from cocotb.triggers import ClockCycles

from common import (
    CHIP_ID, E_CRCPOLY, E_PINCFG, E_SHIFT, E_START, REG_CTRL, REG_ID, REG_REC_TRIG,
    Host, eng_reg, load, start,
)
from ioasm import assemble


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_registers_read_back(dut):
    """Every writable register reads back what was written, at several host speeds."""
    await start(dut)
    for half in (5, 8, 20):  # 6 MHz, 3.75 MHz, 1.5 MHz SCK
        host = Host(dut, half)
        assert await host.read_reg(REG_ID) == CHIP_ID
        for e in (0, 1):
            vals = {
                E_START: random.randrange(64),
                E_PINCFG: random.randrange(1 << 16),
                E_SHIFT: random.randrange(4),
                E_CRCPOLY: random.randrange(1 << 16),
            }
            for off, v in vals.items():
                await host.write_reg(eng_reg(e, off), v)
            for off, v in vals.items():
                assert await host.read_reg(eng_reg(e, off)) == v, f"half={half} engine {e} reg {off}"
        trig = random.randrange(1 << 16)
        await host.write_reg(REG_REC_TRIG, trig)
        assert await host.read_reg(REG_REC_TRIG) == trig
        await host.write_reg(REG_CTRL, 0)
        assert await host.read_reg(REG_CTRL) == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_program_memory(dut):
    """Fill all 128 words with random data in one transaction, read back, then rewrite a few."""
    await start(dut)
    host = Host(dut)
    words = [random.randrange(1 << 16) for _ in range(128)]
    await host.write_prog(0, words)
    assert await host.read_prog(0, 128) == words
    # Write in the middle: only those words change.
    patch = [random.randrange(1 << 16) for _ in range(5)]
    await host.write_prog(20, patch)
    words[20:25] = patch
    assert await host.read_prog(0, 128) == words
    assert await host.read_prog(22, 3) == words[22:25]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_reset_clears_everything(dut):
    """After reset, program memory and registers are back to 0 (every flop resets)."""
    await start(dut)
    host = Host(dut)
    await host.write_prog(0, [0xFFFF] * 128)
    await host.write_reg(eng_reg(1, E_PINCFG), 0x1234)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    assert await host.read_prog(0, 128) == [0] * 128
    assert await host.read_reg(eng_reg(1, E_PINCFG)) == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_fifos(dut):
    """Host -> engine -> host through both FIFOs. The engine inverts each word."""
    await start(dut)
    host = Host(dut)
    for e, origin in ((0, 0), (1, 40)):
        prog = assemble("loop: PULL\n MOV ISR, ~OSR\n PUSH\n JMP loop", origin)
        await load(host, e, prog)
        # Engine stopped: the FIFO to the engine fills up to 4 words; extra words are dropped.
        await host.fifo_write(e, [1, 2, 3, 4, 5])
        tx_level, rx_level, pc = await host.status(e)
        assert (tx_level, rx_level, pc) == (4, 0, origin)
        await host.enable(1 << e)
        data = [random.randrange(1 << 16) for _ in range(12)]
        got = await host.exchange(e, data, 4 + len(data))
        assert got == [w ^ 0xFFFF for w in [1, 2, 3, 4] + data]
        await host.enable(0)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_stream_port_is_off(dut):
    """The submitted chip has no plug-in block: the stream registers read 0 and cannot be turned on,
    so engine data always goes to the host. (The port itself is tested in voice/test/.)"""
    await start(dut)
    host = Host(dut)
    await host.write_reg(0x02, 0xFF03)
    assert await host.read_reg(0x02) == 0
    assert await host.read_reg(0x03) == 0
    await load(host, 1, assemble("SET X, 0x5A\n MOV ISR, X\n PUSH\nend: JMP end"))
    await host.enable(2)
    assert await host.receive(1, 1) == [0x5A]
