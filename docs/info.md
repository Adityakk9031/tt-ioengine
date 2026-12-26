<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

IO Engine is a programmable I/O chip ("protocol emulator"). Two small engines run short programs
(16-bit instructions, one per clock at 60 MHz) from their own 64-word program memories. The programs
set, read and wait on pins with exact timing, so the same chip can speak UART, SPI (all 4 modes)
and I2C (open-drain, 100/400 kHz). New protocols can be added after fabrication: I2S microphones,
WS2812 LEDs, PS/2 keyboards, JTAG, SWD, 1-Wire and CAN were added as programs only, without a new instruction. The chip can
also be the device on the bus: there are programs for an SPI target and an I2C target.

A recorder logs pin changes with timestamps (8 pins, 16-bit time per entry, prescaler, trigger
pattern; 32 entries, or 1056 with its SRAM buffer switched on), so an unknown signal can be captured and decoded, then emulated.

The chip remembers nothing when powered off. The board's microcontroller loads programs and
settings over a 4-pin SPI host link (ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO, mode 0,
up to about 6 MHz) and moves data through small FIFOs.

Details: `docs/ARCHITECTURE.md` (pins, host link commands, registers) and `docs/ISA.md`.

## How to test

1. From the RP2350, read register 0x00 over the host link: it must return 0x1E01.
2. Assemble `programs/uart_tx.s` (`python asm/ioasm.py programs/uart_tx.s`), write it with command
   0x01 at address 0, set engine 0 registers (pin settings from the program's `.config`), then write
   1 to CTRL (0x01).
3. Write bytes to engine 0 with command 0x05: they come out of uo[1] at 115200 baud.

## External hardware

- I2C: pull-up resistors (e.g. 4.7 kΩ to 3.3 V) on the uio pins used for SDA and SCL.
- CAN: a CAN transceiver with 3.3 V logic pins, on uo[1] (TX) and ui[3] (RX).
- 1-Wire: a pull-up resistor (4.7 kΩ to 3.3 V) on the data pin.
- Any UART / SPI / I2C device to talk to, on a Pmod.
