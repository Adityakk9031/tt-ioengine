# Instruction set — v1

> **Status: v1.** This file matches `src/engine.v` and `asm/ioasm.py`. Change all three together.
> (v0 draft was the first sketch; the changes from it are listed at the bottom.)

## The machine

Each engine is a tiny processor that runs a program from its own 64-word program memory.
One instruction runs per clock cycle (60 MHz). `WAIT`, `DELAY`, `PULL` (FIFO empty) and
`PUSH` (FIFO full) can hold the engine on the same instruction for more cycles.

Registers in each engine:

| Name | Size   | Use                                                         |
|------|--------|-------------------------------------------------------------|
| PC   | 6 bit  | address of the instruction running now                      |
| X, Y | 16 bit | general use; loop counters for `JMP X--` / `JMP Y--`        |
| OSR  | 16 bit | output shift register: filled by `PULL`, emptied by `OUT`   |
| ISR  | 16 bit | input shift register: filled by `IN`, emptied by `PUSH`     |
| CRC  | 16 bit | CRC accumulator, updated by `CRC`                           |

### Pins

Engines see 16 pin numbers (see `docs/ARCHITECTURE.md`):
`0..7` = uio[0..7] (read and write), `8..14` = uo[1..7] when writing, `8..12` = ui[3..7] when reading.
The assembler knows the names `IO0..IO7`, `UO1..UO7`, `UI3..UI7`.

Each engine has three pin groups, set by the host (assembler: `.config`):

| Group | Set by     | Used by                     | Pin 0 of the group      |
|-------|------------|-----------------------------|--------------------------|
| set   | `set_base` | `SET PINS/PINDIRS` (4 pins) | `set_base`               |
| out   | `out_base` | `OUT PINS/PINDIRS` (n pins), `MOV PINS/PINDIRS` (8 pins) | `out_base` |
| in    | `in_base`  | `IN PINS`, `WAIT`, `JMP PIN` | `in_base`               |

Groups wrap around (pin 15 is followed by pin 0). `jmp_pin` is a pin number counted from `in_base`.

Each engine has an output value and a direction for each pin. A pin is driven only where the
direction is 1. **Open-drain** (I2C): keep the value 0 and switch the direction (1 = pull low, 0 = let go).
Input pins pass a 2-flop synchronizer, so an engine sees a pin change 2 cycles late.

### Start and stop

While an engine is stopped, all its registers are 0, its pins are released, and it waits at its start address (normally 0).
It runs from there when the host sets its bit in CTRL. After word 63 the PC goes on at word 0.
There are no interrupts and no stack.

Shift settings (host, `.config`): `out_msb=1` makes `OUT` take the highest bits of OSR first
(else the lowest); `in_msb=1` makes `IN` shift ISR left and add new bits at the bottom
(else shift right, new bits at the top).

## Instructions (16 bit)

Bits [15:13] are the opcode. "—" = unused, write 0.

| Opcode | Assembler                     | Bits [12:0]                                                                 | Cycles |
|--------|-------------------------------|------------------------------------------------------------------------------|--------|
| 000    | `JMP [cond,] addr`            | [12:10] cond, [9:6] —, [5:0] addr                                            | 1 |
| 001    | `WAIT mode, pin`              | [12] polarity (1 = high/rising), [11] 1 = edge, [10] —, [9:6] pin (from `in_base`), [5:0] — | 1 + wait |
| 010    | `SET PINS\|PINDIRS, v [, m]`  | [12:11] 00 pins / 01 pin directions, [10:8] —, [7:4] mask m (default 15), [3:0] value v | 1 |
| 010    | `SET X\|Y, v`                 | [12:11] 10 X / 11 Y, [10:8] —, [7:0] value (0..255)                          | 1 |
| 011    | `OUT dest, n`                 | [12:11] 00 pins, 01 pin directions, 10 X, 11 Y; [10:4] —; [3:0] n−1 (n = 1..16) | 1 |
| 100    | `IN src, n`                   | [12:11] 00 pins, 01 X, 10 Y, 11 ZERO; [10:4] —; [3:0] n−1 (n = 1..16)        | 1 |
| 101    | `DELAY n`                     | [12:0] n (0..8191)                                                           | n + 1 |
| 110    | `PUSH [BLOCK\|NOBLOCK]`       | [12] 0, [11] 1 = block (default), [10:0] —                                   | 1 + wait |
| 110    | `PULL [BLOCK\|NOBLOCK]`       | [12] 1, [11] 1 = block (default), [10:0] —                                   | 1 + wait |
| 111    | `MOV dest, [~\|::]src`        | [12] 0, [11:9] dest, [8:6] src, [5:4] 00 copy / 01 invert `~` / 10 bit-reverse `::`, [3:0] — | 1 |
| 111    | `CRC src`                     | [12] 1, [11:9] src, [8:0] —                                                  | 1 |

`NOP` is `MOV Y, Y`. The word 0x0000 is `JMP 0` (empty memory is harmless).

### What each instruction does

- **JMP** — conditions: `000` always · `001 X--`: if X ≠ 0 then X = X − 1 and jump, else go on ·
  `010 Y--`: the same with Y · `011 PIN`: jump if pin `jmp_pin` is 1 · `100 OSRE`: jump if OSR is empty
  (all 16 bits used by `OUT`) · `101..111` reserved (never jump).
  A loop `SET X, n` … `JMP X--, loop` runs n + 1 times.
- **WAIT** — `LOW` / `HIGH`: wait until the pin is 0 / 1 (no wait if it already is).
  `FALL` / `RISE`: wait for a change to 0 / 1 that happens while waiting.
- **SET** — `PINS` / `PINDIRS`: for each of the 4 set pins whose mask bit is 1, set its value /
  direction to the matching bit of v. `X` / `Y`: load an 8-bit number (top 8 bits become 0).
- **OUT** — take n bits from OSR (see `out_msb`) and put them on the out pins / pin directions,
  or into X / Y (top bits 0). OSR moves along by n.
- **IN** — shift n bits into ISR (see `in_msb`) from the in pins, X, Y or zeros.
- **DELAY** — do nothing for n + 1 cycles in all.
- **PUSH** — copy ISR into the FIFO to the host, then clear ISR. If the FIFO is full: wait (BLOCK)
  or drop the word (NOBLOCK).
- **PULL** — take a word from the FIFO from the host into OSR. If the FIFO is empty: wait (BLOCK)
  or copy X into OSR (NOBLOCK).
- **MOV** — dest: `000 PINS` (8 out pins) · `001 X` · `010 Y` · `011 PINDIRS` (8 out pins) · `100 ISR` ·
  `101 OSR` (OSR counts as full) · `110 CRC` · `111 PC` (jump to bits 5:0).
  src: `000 PINS` (from `in_base`) · `001 X` · `010 Y` · `011 ZERO` · `100 ISR` · `101 OSR` · `110 CRC` · `111` reserved (0).
- **CRC** — one CRC step with bit 0 of src (same src codes as MOV):
  `fb = CRC[15] xor bit; CRC = (CRC << 1) xor (fb ? crc_poly : 0)`. Highest-bit-first CRC with
  the polynomial set by the host. For an 8-bit CRC, put the polynomial and start value in the top byte.

### A complete program, explained

This is `programs/uart_tx.s`, a UART transmitter. One bit at 115200 baud is 60,000,000 / 115,200 = 521 clocks (rounded, 0.03% off).

```
.define BIT 521
.config out_base=UO1 set_base=UO1 out_msb=0

        SET PINDIRS, 1, 1       ; TX pin is an output
        SET PINS, 1, 1          ; line idle = 1
next:
        PULL                    ; wait for a byte from the host
        SET X, 7                ; 8 data bits (the loop runs X+1 times)
        SET PINS, 0, 1          ; start bit
        DELAY BIT-2             ; 1 (SET) + BIT-1 (DELAY)     = BIT clocks
bitloop:
        OUT PINS, 1             ; next data bit, lowest first
        DELAY BIT-3             ; 1 (OUT) + BIT-2 + 1 (JMP)   = BIT clocks
        JMP X--, bitloop
        SET PINS, 1, 1          ; stop bit
        DELAY BIT-5             ; 1 + BIT-4 + JMP, PULL and SET X = BIT clocks
        JMP next
```

How the timing works: a pin changes when `SET` or `OUT` runs. So count the clocks from one such instruction to the next.
Every instruction is 1 clock, and `DELAY n` is n + 1. In the loop: `OUT` 1, `DELAY 518` 519, `JMP` 1, together 521 = one bit.
The test compares this program's output with a hard-wired UART: every edge comes at the same clock.

**To write your own protocol:** (1) write down the clocks between two pin changes, (2) choose pins and put them in `.config`,
(3) let the host do what is not urgent, (4) wait for outside events with `WAIT` and for time with `DELAY`, (5) check the
result with the recorder, which can watch the chip's own outputs.

### Two tricks used in the programs

- **Compare a value** (there is no compare instruction): set `crc_poly=1` and put the expected bits, first bit at the
  top, into CRC. Each `CRC PINS` then shifts in "was this bit different?". CRC is 0 only if all bits were equal.
  `i2c_target.s` finds its own address this way.
- **Look at several pins at the same moment:** `MOV OSR, ::PINS`, then `OUT X, 1` once per pin (with `out_msb=1`).

## Assembler (`asm/ioasm.py`)

```
; comment (also //)
.define NAME value         ; a constant; can be overridden with -D NAME=value
.config key=value ...      ; out_base set_base in_base jmp_pin out_msb in_msb crc_poly
label:  INSTRUCTION operands
.word value                ; a raw 16-bit word
```
Numbers: decimal, `0x..`, `0b..`. Expressions: `+ - * / % << >> | & ^ ~ ( )` (integer only).
Names are not case-sensitive; a label may not reuse a define or pin name.

```
python asm/ioasm.py programs/uart_tx.s                              # one hexadecimal word per line
python asm/ioasm.py programs/uart_tx.s -D BIT=6250 --format json    # 9600 baud, with the settings
```
The JSON output holds the words and the `.config` values that the host writes into the engine's registers (`docs/ARCHITECTURE.md`).
`--origin` is the word inside the engine's own memory (0..63). For the host, the memory of engine 1 starts at address 64.

## Changes from v0 draft

- `SET PINS/PINDIRS` got a 4-bit mask, so a program can change one pin (e.g. SPI clock) without
  touching the others in the group.
- `OUT` destination `11` is Y (v0: discard); `01` is pin directions (needed for open-drain data).
- PC and jump addresses are 6 bits (64 words). Until Dec 27, 2026 both engines shared one 64-word memory; now each
  engine has its own. The instructions did not change.
- `JMP` condition `100` = OSR empty; `MOV` and `CRC` sources and destinations are now fixed.
