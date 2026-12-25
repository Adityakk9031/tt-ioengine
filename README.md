![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# IO Engine: a programmable protocol emulator

A small chip that can speak almost any slow-to-medium digital protocol, because the protocols are
programs, not hardware. Made for the [Jane Street protocol emulator competition](https://blog.janestreet.com/protocol-emulator-asic-competition/)
on Tiny Tapeout (IHP CMOS5L, 8x4 tiles, 60 MHz).

- **Two engines** run tiny programs, one instruction per clock, so pin timing is exact to 16.7 ns.
- **A recorder** logs pin changes with timestamps: capture an unknown signal, work out the protocol,
  then load a program that speaks it. (RP2040 PIO has no such thing.)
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

The last four were written after the instruction set was finished, without adding anything to the hardware.

## Read more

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
