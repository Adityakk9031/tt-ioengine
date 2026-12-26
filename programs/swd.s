; SWD (Serial Wire Debug): programs and debugs ARM chips with 2 wires. The host decides what the bits mean.
; Each command word: bits 3..0 = number of bits - 1, bit 4 = 1 write / 0 read.
;   write: the next word holds the bits, lowest first.
;   read:  the bits come back as one word, first bit lowest, pushed to the top (n bits: shift right by 16 - n).
; To turn the line around, read 1 bit more than needed: that extra clock is the "turnaround".
;   HALF = clock cycles per half SWCLK period (at least 4). HALF=8 -> 3.75 MHz.
; Pins: SWDIO = uio[0], SWCLK = uio[1]. SET pins: bit 0 = SWDIO, bit 1 = SWCLK.

.define HALF 8
.config set_base=IO0 out_base=IO0 in_base=IO0 out_msb=0 in_msb=0

        SET PINS, 1, 3          ; SWDIO 1, SWCLK 0
        SET PINDIRS, 3, 3
next:
        PULL
        OUT X, 4                ; number of bits - 1
        OUT Y, 1
        JMP Y--, write
        SET PINDIRS, 0, 1       ; read: let SWDIO go
readbit:
        DELAY HALF-4
        IN PINS, 1              ; read just before the clock rises
        SET PINS, 2, 2          ; SWCLK rises: the target puts out its next bit
        DELAY HALF-2
        SET PINS, 0, 2
        JMP X--, readbit
        PUSH
        JMP next
write:
        PULL
        SET PINDIRS, 1, 1
writebit:
        OUT PINS, 1             ; SWDIO changes while SWCLK is low
        DELAY HALF-4
        SET PINS, 2, 2          ; SWCLK rises: the target reads SWDIO
        DELAY HALF-2
        SET PINS, 0, 2
        JMP X--, writebit
        JMP next
