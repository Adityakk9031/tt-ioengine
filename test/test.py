# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0
# Smoke test: after reset, every output pin is at its known idle value,
# and the host link answers with the chip ID.

import cocotb
from cocotb.triggers import ClockCycles

from common import CHIP_ID, REG_ID, Host, start


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_reset_values(dut):
    await start(dut)
    await ClockCycles(dut.clk, 5)
    # Engines are stopped after reset: they drive nothing.
    assert dut.uo_out.value == 0
    assert dut.uio_oe.value == 0
    assert dut.uio_out.value == 0


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_chip_id(dut):
    await start(dut)
    host = Host(dut)
    assert await host.read_reg(REG_ID) == CHIP_ID
