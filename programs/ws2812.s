; WS2812 / NeoPixel LED strip driver, 800 kHz, one wire.
; The host writes one byte per FIFO word (bits 7..0). Send G, R, B for each LED.
; A bit is a pulse: short high = 0, long high = 1. After the last byte, leave the
; line low for 300 us and the LEDs show the new colors.
;   Clock cycles at 60 MHz: T0H = 24 (0.4 us), T1H = 48 (0.8 us), PERIOD = 75 (1.25 us).
; Pins: DATA = uo[1].

.define T0H 24
.define T1H 48
.define PERIOD 75
.config set_base=UO1 out_base=UO1 out_msb=1

        SET PINDIRS, 1, 1       ; output, low
next:
        PULL
        OUT Y, 8                ; drop the empty top 8 bits
        SET X, 7
bitloop:
        SET PINS, 1, 1          ; every bit starts high
        DELAY T0H-2
        OUT PINS, 1             ; a 0 goes low now, a 1 stays high
        DELAY T1H-T0H-2
        SET PINS, 0, 1          ; a 1 goes low now
        DELAY PERIOD-T1H-3
        JMP X--, bitloop
        JMP next
