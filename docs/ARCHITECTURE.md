# Architecture

IO Engine is a programmable I/O chip. Two small engines run short programs that toggle and read
pins with exact timing, so the same chip can speak UART, SPI, I2C, or a protocol it was never
designed for. A recorder logs pin changes with timestamps, for reverse engineering unknown signals.

Tiny Tapeout IHP CMOS5L, 8x4 tiles, 60 MHz clock. All state is lost at power-off: the board's
microcontroller (RP2350) loads programs over the host link after every reset.

```
 board's RP2350                                               the outside world
       │ SPI: ui[0..2], uo[0]                    ui[3..7], uo[1..7], uio[0..7] │
       ▼                                                                       │
 ┌────────────┐  programs   ┌───────────────┐ instructions ┌──────────┐ pins   ▼
 │ host link  │────────────►│ prog_mem 0, 1 │─────────────►│ engine 0 │──►┌─────────┐
 │ spi_target │             │ 64 words each │              │ engine 1 │◄──│ pins,   │
 │ host_link  │  data       ├───────────────┤  PULL, PUSH  │          │   │ inputs  │
 │            │◄───────────►│ 4 FIFOs,      │◄────────────►│          │   │ synchro-│
 │ settings   │             │ 4 words each  │              └──────────┘   │ nized   │
 │ registers  │  entries    ├───────────────┤   every pin change          │         │
 │            │◄────────────│ recorder      │◄────────────────────────────│         │
 └────────────┘             │ 32 + 1024     │   (inputs or outputs)       └─────────┘
                            └───────────────┘
```

A normal session: the host loads a program into an engine's memory, writes that engine's settings (which pins, which
shift direction), starts it, and then only moves data words through the FIFOs. The engine does the pins.

## Blocks

| File | What it is |
|------|------------|
| `src/project.v` | Tiny Tapeout top module: only the pin wrapper |
| `src/io_core.v` | The whole design: input synchronizer, wiring, combines the two engines' pins, stream port |
| `src/spi_target.v` | Byte-level SPI target (mode 0) for the host link, with input synchronizers |
| `src/host_link.v` | Command decoder and all settings registers |
| `src/prog_mem.v` | Program memory of one engine (used twice): 64 x 16 bit, flip-flops, 1 write port, 1 read port |
| `src/engine.v` | The engine (instruction set: `docs/ISA.md`) |
| `src/fifo.v` | Small FIFO: 4 x 16 bit between host and engines, 32 x 24 bit in the recorder |
| `src/recorder.v` | Pin-change recorder with trigger and prescaler |
| `src/rec_buffer.v` | The recorder's buffer: the 32-entry FIFO, and behind it a 1024-entry SRAM macro |
| `src/sram_bb.v` | Pin list of the SRAM macro for the chip tools (the macro itself comes from the PDK) |
| `test/ref/uart_tx.v` | Step 1 hard-wired UART. Not in the chip: a golden reference for the tests |

## Pins

| Pin       | Use |
|-----------|-----|
| ui[0]     | HOST_SCK  (host link, SPI mode 0, up to ~6 MHz) |
| ui[1]     | HOST_CS_N |
| ui[2]     | HOST_MOSI |
| uo[0]     | HOST_MISO |
| ui[3..7]  | engine pins 8..12 when reading |
| uo[1..7]  | engine pins 8..14 when writing |
| uio[0..7] | engine pins 0..7, read and write (direction set by the engines; open-drain possible) |

So "pin 8" means ui[3] for `IN`/`WAIT` and uo[1] for `SET`/`OUT`. This lets a program use the same
group number for a receive pin and a transmit pin. Only uio pins can be both, and only uio pins
have an output enable, so I2C (open-drain) must use uio pins with pull-ups on the board.

Example placements used by the programs in `programs/`:
UART TX uo[1], RX ui[3]; SPI SCK uo[1], MOSI uo[2], CS uo[3], MISO ui[3]; I2C SDA uio[0], SCL uio[1];
I2S microphone SCK uo[1], WS uo[2], SD ui[3]; WS2812 LEDs uo[1]; PS/2 DATA uio[2], CLK uio[3];
JTAG TCK uo[1], TMS uo[2], TDI uo[3], TDO ui[3]; SWD SWDIO uio[0], SWCLK uio[1]; 1-Wire uio[0]; CAN TX uo[1], RX ui[3];
SPI target MOSI ui[3], SCK ui[4], CS ui[5], MISO uo[1]; I2C target SDA uio[0], SCL uio[1].
The host can move a program to other pins of the same kind with one settings register (E*n*_PINCFG).

## Host link protocol

SPI mode 0, highest bit first, one command per CS-low. Byte 1 = command, byte 2 = argument,
then data. 16-bit words go high byte first.

| Cmd  | Name       | Argument | Data |
|------|------------|----------|------|
| 0x01 | WRITE_PROG | address  | words to write (address goes up by 1). Address 0..63 = memory of engine 0, 64..127 = engine 1 |
| 0x02 | READ_PROG  | address  | send 2 dummy bytes per word to read. Stop the engine first: the memory of a running engine reads as 0 |
| 0x03 | WRITE_REG  | register | values to write (register goes up by 1) |
| 0x04 | READ_REG   | register | send 2 dummy bytes per value |
| 0x05 | FIFO_WRITE | engine   | words for that engine (dropped if its FIFO is full) |
| 0x06 | FIFO_READ  | engine   | send 2 dummy bytes per word (check STATUS first) |
| 0x07 | REC_READ   | 0        | send 3 dummy bytes per entry: pins, time high, time low |

Inputs are synchronized, so the reply byte for a read is prepared within a few 60 MHz cycles;
SCK up to about 6 MHz works (tested at 1.5, 3.75 and 6 MHz).

Example: `03 11 00 88` writes 0x0088 to register 0x11 (engine 0: `OUT` and `SET` start at pin 8 = uo[1]).
`docs/info.md` has a complete session, byte by byte.

## Registers

| Addr | Name | Bits |
|------|------|------|
| 0x00 | ID (r) | 0x1E01 |
| 0x01 | CTRL | [0] run engine 0, [1] run engine 1. Stopping an engine resets it to its start address and releases its pins |
| 0x02 | STREAM_CTRL | Reads 0 in this chip. With a plug-in block: [0] on, [1] which engine, [15:8] settings for the block |
| 0x03 | STREAM_RESULT (r) | Reads 0 in this chip. With a plug-in block: its answer |
| 0x10 / 0x20 | E*n*_START | [5:0] start address |
| 0x11 / 0x21 | E*n*_PINCFG | [3:0] out_base, [7:4] set_base, [11:8] in_base, [15:12] jmp_pin |
| 0x12 / 0x22 | E*n*_SHIFT | [0] out_msb, [1] in_msb |
| 0x13 / 0x23 | E*n*_CRCPOLY | CRC polynomial |
| 0x14 / 0x24 | E*n*_STATUS (r) | [2:0] words waiting for the engine, [6:4] words waiting for the host, [13:8] PC |
| 0x15–0x17 / 0x25–0x27 | E*n*_X, _Y, _CRC (r) | debug view of the registers |
| 0x40 | REC_CTRL | [0] run (writing 1 clears and arms), [1] watch outputs (1) or inputs (0), [2] deep: use the SRAM too (1056 entries, not 32), [7:4] prescale, [11:8] first watched pin |
| 0x41 | REC_TRIG | [7:0] mask, [15:8] value |
| 0x42 | REC_STATUS (r) | [5:0] entries the host can read now (0..32), [8] armed, [9] recording, [10] full (stopped) |
| 0x43 | REC_COUNT (r) | [10:0] all entries waiting (0..1056) |

## Recorder

Watches 8 consecutive pins (inputs, or the chip's own outputs). After arming, it waits until
`(pins & mask) == value`, saves the pin state with time 0, then saves one entry per change:
the new pin state and the number of ticks since the previous entry (a tick = 2^prescale cycles,
so 16.7 ns up to 546 µs). If nothing changes for 65535 ticks it saves a marker entry with the same
pins and time 0xFFFF, so long gaps are kept. The host reads entries while it records; if the
buffer fills, recording stops and REC_STATUS shows "full".

**Deep buffer** (`rec_buffer.v`). With REC_CTRL bit 2 = 0 the buffer is 32 entries of flip-flops. With bit 2 = 1
new entries go into a 1024-entry SRAM macro, and the SRAM moves its oldest entry forward into the
32-entry buffer whenever that has room: 1056 entries in all. The host reads the same way in both
modes. The SRAM can do one thing per clock, so a new entry is written first and an old one moves
forward in a cycle without a write. An entry needs 3 cycles to pass through. Tips for the host:
read at most the number of entries REC_STATUS shows as ready (during a long read the SRAM refills
the small buffer far faster than the host link empties it), and write 0 to REC_CTRL before a long
read-out, or marker entries for the time spent reading are added. Entries stay readable after a stop.
Bit 2 = 0 never touches the SRAM, so the recorder still works if the macro does not.

With this, the host can capture an unknown signal without writing any program, work out the protocol (for example the
baud rate), and then load a program that speaks it. The recorder can also watch the chip's own outputs, to check a new program.

## What the engine does, and what the host does

The engine does everything that must happen at an exact time. Work that can wait is left to the host's software.

| Protocol | In the engine | In the host |
|----------|---------------|-------------|
| UART, SPI, I2S, WS2812 | All of it | Only the data |
| I2C controller | START, STOP, bits, ACK, clock stretching | Which byte is the address, when to START and STOP |
| I2C target | Finding its own address, ACK, clock stretching | The data |
| SPI target | Bits, and dropping a byte that was cut off | The data |
| PS/2 | Bits | Parity, key codes |
| JTAG, SWD | Bits, turning the SWD line around | TAP states, SWD packets, parity |
| 1-Wire | Reset pulse, presence, time slots | Commands, CRC |
| CAN sender | Waiting for a free bus, arbitration, reading the ACK, bit timing | CRC and stuff bits |
| CAN listener | Following the sender's clock, bits | Removing stuff bits, checking the CRC. It never sends an ACK |

The engines also have a `CRC` instruction (any polynomial up to 16 bits, highest bit first) for programs that need it.

## Compared with RP2040 PIO

PIO, the programmable I/O of the Raspberry Pi RP2040, is the best known design of this kind. The main differences:

| | IO Engine | RP2040 PIO |
|---|---|---|
| Engines | 2 | 8 (two blocks of 4) |
| Program memory | 64 words for each engine | 32 words shared by 4 engines |
| Recording a signal | Own hardware: one entry per pin change, with its time | Usually an engine plus DMA, saving plain samples at a fixed rate |
| CRC | An instruction | In software, or in the DMA unit |
| Changing one pin of a group | Mask in `SET` | "Side-set": a second pin change in the same instruction |
| Shift registers | 16 bits, moved to the FIFO by `PUSH` and `PULL` | 32 bits, can move by themselves (autopush, autopull) |
| Slowing down | `DELAY` up to 8,192 clocks, and loops | Clock divider per engine, and short delays in each instruction |

So PIO has more engines and denser programs. IO Engine has longer programs, a recorder and a CRC step.

## Limits

- **Speed:** one instruction per 16.7 ns clock, and an input change is seen 2 clocks late. The fastest tested programs are the SPI
  controller (7.5 MHz), SWD (6 MHz) and the SPI target (2 MHz).
- **Not supported: USB and Ethernet.** Low-speed USB has 40 clocks per bit and may be possible with the host's help; it was not
  tried. 10 Mbit Ethernet has only 6 clocks per bit and would probably need extra hardware.
- **Program length:** 64 words per engine. The longest program (I2C target) uses 60.
- **FIFOs hold 4 words.** The host must keep up. If it is late, most programs simply wait; `i2s_rx.s` drops samples instead, so that
  its clock keeps running.
- **Pins:** 5 input-only, 7 output-only and 8 two-way pins. Only the two-way pins can be open-drain.
- **No memory without power:** the host must load everything again after a reset.

## Stream port (socket for a plug-in block)

`io_core.v` has a small valid/ready port: an engine's `PUSH` words can go to a block next to the
core instead of to the host, and the host can read the block's 16-bit answer. In the competition
chip it is switched off (`HAS_STREAM = 0`), so the synthesizer removes it. `docs/VOICE.md` shows
it in use: a microphone program feeds a small voice detector.

## Timing notes

- Inputs: 2-cycle synchronizer delay (33 ns). WAIT to pin change: 4 cycles.
- While an engine runs one instruction, it already reads the next one from program memory. So write
  programs only while the engine is stopped.
- Reset (`rst_n`) acts at once, without a clock, and ends on a clock edge.
- Each engine instruction takes 1 cycle; protocol timing is set with DELAY and counted exactly
  in the programs (see the comments in `programs/*.s`).
- Engines write their pins from registers, so all pin changes line up with clock edges.

## Area and speed

From the finished Tiny Tapeout layout (local build, Dec 27, 2026). The SRAM macro is 417 x 336 um, in the bottom left
corner ([picture](images/layout.png)). In brackets: the build before, when both engines shared one 64-word program memory.

| | |
|---|---|
| Area used | 48% of the 8x4 tiles: logic 0.44 mm², SRAM macro 0.14 mm², of 1.21 mm² (41%) |
| Flip-flops | 3,741 (2,718) |
| Logic gates | about 12,300, plus about 7,800 buffers added by the tools for timing and the clock (11,900 and 6,400) |
| Total wire length | 1.62 m (1.97 m) |
| Spare time at 60 MHz | 2.24 ns in the worst case (125 °C, 1.08 V); 7.5 ns at normal conditions (1.55 ns; 7.1 ns) |
| Power | about 19 mW (tool estimate; 14 mW) |

The largest parts are the two program memories (2,048 flip-flops) and the recorder buffer (768). The area
is not the limit: the process has only three metal layers for signals, so wiring space is. That is why each
program memory has only one read port. One shared memory of 128 words with three read ports did not fit.
