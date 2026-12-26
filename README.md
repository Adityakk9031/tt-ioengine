![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# IO Engine: a programmable protocol emulator

A small chip that can speak almost any slow-to-medium digital protocol, because the protocols are
programs, not hardware. Made for the [Jane Street protocol emulator competition](https://blog.janestreet.com/protocol-emulator-asic-competition/)
on Tiny Tapeout (IHP CMOS5L, 8x4 tiles, 60 MHz).

- **Two engines** run tiny programs, one instruction per clock, so pin timing is exact to 16.7 ns.
- **A recorder** logs pin changes with timestamps: capture an unknown signal, work out the protocol,
  then load a program that speaks it. (RP2040 PIO has no such thing.) It holds 32 entries, or 1056 with
  its SRAM macro switched on.
- **A 4-pin host link** loads programs and moves data. New protocols need no new chip.

## Protocols so far

| Program | Protocol | Words | Tested against |
|---------|----------|-------|----------------|
| `uart_tx.s`, `uart_rx.s` | UART, 9600 and 115200 baud | 12, 13 | A hard-wired UART, edge for edge; senders 2% fast and slow |
| `spi_cpha0.s`, `spi_cpha1.s` | SPI modes 0-3, up to 7.5 MHz | 17, 18 | Python SPI device |
| `i2c.s` | I2C 100 / 400 kHz, clock stretching | 41 | Fake I2C sensor, spec timing limits |
| `i2s_rx.s` | I2S microphone, 16 kHz | 32 | Python microphone |
| `i2s_rx_gain.s` | The same, 2 to 16,384 times louder (for quiet speech) | 38 | Python microphone |
| `ws2812.s` | WS2812 / NeoPixel LEDs | 12 | Datasheet pulse widths |
| `ps2_rx.s` | PS/2 keyboard | 7 | Python keyboard |
| `jtag.s` | JTAG controller, 3.75 MHz | 12 | Python chip with the full TAP state machine |
| `swd.s` | SWD (ARM debug), up to 6 MHz | 24 | Python debug port: line reset, IDCODE, register write and read, parity |
| `onewire.s` | 1-Wire (for example DS18B20) | 34 | Python device that checks every slot time; serial number with CRC |
| `can_tx.s` | CAN 2.0 sender, 500 kbit/s, with arbitration and ACK check | 35 | Python CAN nodes: bit stuffing, CRC, losing arbitration, a busy bus |
| `can_rx.s` | CAN 2.0 listener that follows the sender's clock | 18 | Senders 1% fast and slow |
| `spi_target.s` | **SPI device** (the chip is the target), mode 0, up to 2 MHz | 19 | Python SPI controller, also one that stops in the middle of a byte |
| `i2c_target.s` | **I2C device** with its own address, 100 / 400 kHz | 60 | Python I2C controller, and our own `i2c.s` on the other engine |

Everything from `i2s_rx.s` down was written after the instruction set was finished, without a new instruction.

**Two protocols at once:** the two engines run different programs, each from its own 64-word memory. Tested:
SPI together with a UART transmitter (the UART frames stay exact to the clock edge), and I2C together with a
UART receiver. The UART programs are the same files; only their pin setting changes.

**Both ends of a bus:** the chip can be the controller or the device. In one test it is both: engine 0 runs the I2C
controller, engine 1 the I2C device, on the same two pins. In the CAN tests one engine sends while the other listens.

## Status (Dec 27, 2026)

| | |
|---|---|
| Layout (Tiny Tapeout flow) | Routing, LVS, precheck and the IR drop report are clean. The `gds` badge is red only because of the 3D viewer job (GitHub Pages is off) |
| Speed | 60 MHz with 2.24 ns to spare in the worst case (125 °C, 1.08 V) |
| Area | 48% of the 8x4 tiles, with one SRAM macro (1024 x 32) |
| Tests | 60 chip tests, on the source code and on the gates of the layout; 48 assembler tests |
| Not done | Nothing has run on real hardware |

## Read more

- [Demo: see the simulation as pictures, check everything yourself](docs/DEMO.md) (open `demo/demo.html` in a browser)
- [How it works: blocks, pins, host link, registers](docs/ARCHITECTURE.md)
- [Instruction set](docs/ISA.md) and the assembler, `asm/ioasm.py`
- [Verification: what is tested, and which bugs the tests catch](docs/VERIFICATION.md)
- [Design decisions and why](docs/DECISIONS.md)
- [Voice demo: a word detector that plugs into the chip's stream port](docs/VOICE.md) (not in the chip)
- [How AI was used](docs/AI_USAGE.md)
- [Datasheet text](docs/info.md)

## Run the tests

Needs Icarus Verilog and Python 3.11 or newer. The path must not contain spaces.

```bash
pip install -r test/requirements.txt
cd test && make            # or ./run_parallel.sh
python -m pytest ../asm
```

License: Apache 2.0, see [LICENSE](LICENSE).
