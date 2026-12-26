# SPDX-License-Identifier: Apache-2.0
# Not a test: runs three demo scenes in the chip simulation and saves the pin signals to
# demo/chip.json, for the demo page (demo/make_demo.py).  Run:  ./run_parallel.sh demo_capture
#   1. Two protocols at once: SPI on engine 0, UART on engine 1
#   2. Capture and replay: the recorder logs an unknown signal, the host works out the
#      protocol from the log, then the chip speaks it
#   3. I2C: read a sensor register on open-drain pins

import json
import os

import cocotb
from cocotb.triggers import ClockCycles

from common import ROOT, Host, assemble_file, cycles, load, start
from test_i2c import SENSOR_ADDR, SPEEDS, WHO_AM_I, FakeSensor, read_words
from test_recorder import arm, decode_uart, rec_status
from test_spi import SpiDevice
from test_two_protocols import BIT, UO4, serve_both
from test_uart import py_uart_send

NS = 1e9 / 60e6  # one clock cycle in ns


class Trace:
    """Logs every change of one signal: start value, then (cycle, new value)."""

    def __init__(self, signal, name, label):
        self.signal, self.name, self.label = signal, name, label
        self.t0, self.init, self.edges = cycles(), int(signal.value), []
        self.task = cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            await self.signal.value_change
            self.edges.append((cycles(), int(self.signal.value)))

    def done(self, t0):
        self.task.cancel()
        return {"name": self.name, "label": self.label, "init": self.init,
                "edges": [[round((t - t0) * NS), v] for t, v in self.edges]}


def falls(trace):
    return [t for t, v in trace.edges if v == 0]


def text(byte):
    return f"0x{byte:02X}" + (f" '{chr(byte)}'" if 32 <= byte < 127 else "")


def uart_marks(trace, name, data, bit, t0):
    """One label per UART frame: from its start bit to the end of its stop bit."""
    marks, t_next = [], 0
    for t in falls(trace):
        if t >= t_next and len(marks) < len(data):
            marks.append({"sig": name, "t0": round((t - t0) * NS), "t1": round((t + 10 * bit - t0) * NS),
                          "text": text(data[len(marks)])})
            t_next = t + 9.5 * bit
    return marks


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def capture(dut):
    scenes = []

    # ---------- scene 1: SPI and UART at the same time ----------
    await start(dut)
    host = Host(dut)
    spi = assemble_file("spi_cpha0.s", CPOL=0, HALF=8)
    uart = assemble_file("uart_tx.s", origin=32, BIT=BIT)
    uart.config["out_base"] = uart.config["set_base"] = UO4
    await load(host, 0, spi)
    await load(host, 1, uart)
    spi_out = list(b"IO Engine speaks SPI + UART at once!")
    spi_back = list(b"hello from the SPI device, same time")
    uart_data = list(b"Hi X!")
    dev = SpiDevice(dut, 0, spi_back)
    await host.enable(0b11)
    await ClockCycles(dut.clk, 40)
    t0 = cycles()
    tr = [Trace(dut.uo3, "cs", "SPI CS  uo[3]"), Trace(dut.uo1, "sck", "SPI SCK  uo[1]"),
          Trace(dut.uo2, "mosi", "SPI MOSI  uo[2]"), Trace(dut.in3, "miso", "SPI MISO  ui[3]"),
          Trace(dut.uo4, "tx", "UART TX  uo[4]")]
    got = await serve_both(host, {0: spi_out, 1: uart_data}, {0: len(spi_out)})
    await ClockCycles(dut.clk, 11 * BIT)
    dev.stop()
    assert dev.received == spi_out and got[0] == spi_back
    cs = tr[0]
    lows = falls(cs)
    highs = [t for t, v in cs.edges if v == 1]
    marks = [{"sig": "mosi", "t0": round((a - t0) * NS), "t1": round((b - t0) * NS), "text": text(x)}
             for a, b, x in zip(lows, highs, spi_out)]
    marks += [{"sig": "miso", "t0": round((a - t0) * NS), "t1": round((b - t0) * NS), "text": text(x)}
              for a, b, x in zip(lows, highs, spi_back)]
    marks += uart_marks(tr[4], "tx", uart_data, BIT, t0)
    one = lows[len(lows) // 2]
    scenes.append({
        "id": "two", "title": "Two protocols at the same time",
        "text": "Engine 0 runs the SPI program (17 words), engine 1 runs the UART program (12 words), both from the "
                "same 64-word memory. SPI moves 36 bytes each way at 3.75 MHz while the UART sends \"Hi X!\" at "
                "115200 baud. Zoom in: one UART bit is as long as several SPI bytes.",
        "end": round((cycles() - t0) * NS),
        "views": [{"label": "Whole run", "t0": 0, "t1": round((cycles() - t0) * NS)},
                  {"label": "One UART byte", "t0": marks[-5]["t0"] - 20000, "t1": marks[-5]["t1"] + 20000},
                  {"label": "One SPI byte", "t0": round((one - t0) * NS) - 400, "t1": round((one - t0) * NS) + 3200}],
        "facts": [f"SPI device received: {bytes(dev.received).decode()!r}",
                  f"Host received over SPI: {bytes(got[0]).decode()!r}",
                  f"UART sent: {bytes(uart_data).decode()!r}"],
        "signals": [x.done(t0) for x in tr], "marks": marks})

    # ---------- scene 2: capture an unknown signal, work it out, replay it ----------
    await start(dut)
    host = Host(dut)
    await arm(host)
    secret_bit = 1041  # 57600 baud: the decoder is NOT told this
    msg = list(b"Hi!")
    t0 = cycles()
    tr = [Trace(dut.in3, "rx", "Unknown signal in  ui[3]"), Trace(dut.uo1, "tx", "Chip replays it  uo[1]")]
    await ClockCycles(dut.clk, 500)
    await py_uart_send(dut, msg, secret_bit)
    await ClockCycles(dut.clk, 3000)
    await host.write_reg(0x40, 0)  # stop the recorder before reading
    entries = await host.rec_read((await rec_status(host))["count"])
    data, bit = decode_uart(entries)
    assert data == msg and bit == secret_bit
    t_found = cycles()
    # Now the host loads the UART program with the bit time it just measured.
    await load(host, 0, assemble_file("uart_tx.s", BIT=bit))
    await host.enable(1)
    await host.send(0, data)
    await ClockCycles(dut.clk, 32 * bit)
    marks = uart_marks(tr[0], "rx", msg, secret_bit, t0) + uart_marks(tr[1], "tx", data, bit, t0)
    t_acc, table = 0, []
    for pins, delta in entries:
        t_acc += delta
        table.append([f"{pins & 1}", delta, round(t_acc * NS / 1000, 1)])
    scenes.append({
        "id": "rec", "title": "Capture an unknown signal, then speak it",
        "text": "A device sends something on a pin. Nobody tells the chip the protocol or the speed. The recorder "
                "logs every pin change with its time. From that log alone, the host finds the bit time and the "
                "bytes, loads the UART program with that bit time, and the chip sends the same message back.",
        "end": round((cycles() - t0) * NS),
        "views": [{"label": "Whole run", "t0": 0, "t1": round((cycles() - t0) * NS)},
                  {"label": "The capture", "t0": 0, "t1": round((t_found - t0) * NS * 0.45)}],
        "facts": [f"Recorder log: {len(entries)} entries",
                  f"Shortest pulse: {bit} clocks = {bit * NS / 1000:.2f} us, so {60e6 / bit:.0f} baud",
                  f"Decoded bytes: {bytes(data).decode()!r}",
                  f"Replayed with uart_tx.s, BIT={bit}"],
        "table": {"head": ["pin", "clocks since last change", "time (us)"], "rows": table[:14]},
        "signals": [x.done(t0) for x in tr], "marks": marks})

    # ---------- scene 3: I2C on open-drain pins ----------
    await start(dut)
    host = Host(dut)
    await load(host, 0, assemble_file("i2c.s", **SPEEDS[400_000]))
    sensor = FakeSensor(dut)
    await host.enable(1)
    await ClockCycles(dut.clk, 200)
    t0 = cycles()
    tr = [Trace(dut.io1, "scl", "I2C SCL  uio[1]"), Trace(dut.io0, "sda", "I2C SDA  uio[0]")]
    res = await host.exchange(0, read_words(SENSOR_ADDR, WHO_AM_I, 1), 4)
    await ClockCycles(dut.clk, 400)
    sensor.stop()
    assert res[3] >> 1 == 0xA5
    # One label per byte: 9 SCL pulses each (8 bits + ACK).
    rises = [t for t, v in tr[0].edges if v == 1]
    names = [f"0x{SENSOR_ADDR:02X} write", f"reg 0x{WHO_AM_I:02X}", f"0x{SENSOR_ADDR:02X} read", "data 0xA5"]
    marks, k = [], 0
    for i, nm in enumerate(names):
        if i == 2:
            k += 1  # the repeated START adds one SCL rise before the third byte
        a, b = rises[k], rises[k + 8]
        ack = "ACK" if res[i] & 1 == 0 else "NACK"
        marks.append({"sig": "sda", "t0": round((a - 60 - t0) * NS), "t1": round((b + 60 - t0) * NS),
                      "text": f"{nm}, {ack}"})
        k += 9
    scenes.append({
        "id": "i2c", "title": "I2C: read a sensor register",
        "text": "I2C needs open-drain pins: the chip only pulls a line low or lets it go, and a resistor pulls it "
                "high. The 41-word I2C program reads register 0x0F of a simulated sensor at 400 kHz: "
                "address, register, repeated START, address again, then the sensor's answer.",
        "end": round((cycles() - t0) * NS),
        "views": [{"label": "Whole read", "t0": 0, "t1": round((cycles() - t0) * NS)}],
        "facts": [f"Sensor answered 0x{res[3] >> 1:02X} (expected 0xA5)",
                  "The last byte is NACKed by the chip, as the I2C rules ask"],
        "signals": [x.done(t0) for x in tr], "marks": marks})

    out = os.path.join(ROOT, "demo", "chip.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(scenes, f)
    dut._log.info(f"demo scenes written to {out}")
