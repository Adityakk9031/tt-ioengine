<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

IO Engine is a programmable I/O chip ("protocol emulator"). Two small engines run short programs
(16-bit instructions, one per clock at 60 MHz), each from its own 64-word program memory. The programs
set, read and wait on pins with exact timing, so the same chip can speak many protocols.

Programs exist for UART, SPI (all 4 modes), I2C (100 and 400 kHz), I2S microphones, WS2812 LEDs, PS/2 keyboards,
JTAG, SWD, 1-Wire and CAN. The chip can also be the device on the bus: there are programs for an SPI target and an
I2C target. New protocols can be added after fabrication, because they are programs.

A recorder logs pin changes with timestamps, so an unknown signal can be captured, decoded and then emulated. It
watches 8 pins, with a 16-bit time per entry, a prescaler and a trigger pattern. It holds 32 entries, or 1056 with its SRAM
buffer switched on.

The chip remembers nothing when powered off, and a reset clears everything. The board's microcontroller loads programs
and settings over a 4-pin SPI host link (ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO, mode 0, highest bit first,
up to about 6 MHz) and moves data through small FIFOs.

Full documentation is in the project's repository: `docs/ARCHITECTURE.md` (pins, host link commands, registers) and
`docs/ISA.md` (instructions and assembler).

## How to test

This first test needs no extra hardware: the chip sends one UART byte and records its own output pin.
Set the project clock to 60 MHz and reset the chip. Then send these bytes from the RP2350 over the host link.
All numbers are hexadecimal. Each line is one SPI transaction: CS_N goes low before it and high after it.

1. Read the chip ID. The last two bytes that come back must be `1E 01`.

        04 00 00 00

2. Load the UART transmitter (`programs/uart_tx.s`, 115200 baud) into engine 0.

        01 00 48 11 40 11 D8 00 50 07 40 10 A2 07 60 00 A2 06 04 06 40 11 A2 04 00 02

3. Set its pins (output on uo[1]) and its shift direction, then start engine 0.

        03 11 00 88
        03 12 00 00
        03 01 00 01

4. Arm the recorder: watch the outputs from pin 8 (uo[1]) on, start when uo[1] goes low.

        03 41 00 01
        03 40 08 03

5. Send the byte 55 (the letter U). It comes out of uo[1] at 115200 baud.

        05 00 00 55

6. Wait at least 0.1 ms, then read 10 recorder entries: send `07 00` and 30 more bytes of `00`.
   After the first two bytes, this must come back:

        00 00 00   01 02 09   00 02 09   01 02 09   00 02 09
        01 02 09   00 02 09   01 02 09   00 02 09   01 02 09

Each entry is the state of the pins (one byte) and the time since the entry before (two bytes). `02 09` is 521 clock cycles:
one bit at 115200 baud. The pin changes at every bit, because 55 is 01010101 in binary.

For another program, assemble it with `python asm/ioasm.py programs/<name>.s`. The comments at the top of each
program say which pins it uses and what the data words mean.

## External hardware

None for the test above. For the protocols:

- I2C: pull-up resistors (e.g. 4.7 kOhm to 3.3 V) on SDA (uio[0]) and SCL (uio[1]).
- 1-Wire: a pull-up resistor (4.7 kOhm to 3.3 V) on the data pin (uio[0]).
- PS/2: pull-up resistors to 3.3 V on DATA (uio[2]) and CLK (uio[3]). Do not connect 5 V to the chip.
- CAN: a CAN transceiver with 3.3 V logic pins, on uo[1] (TX) and ui[3] (RX).
- UART, SPI, I2S, WS2812, JTAG, SWD: the device itself, on a Pmod or with wires.
