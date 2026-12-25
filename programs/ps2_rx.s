; PS/2 keyboard receiver. The keyboard drives both wires (open-drain, pull-ups on the board).
; 11 bits, read when CLK falls: start (0), 8 data bits lowest first, odd parity, stop (1).
; Each frame is pushed as one word: bit 0 = start, 8..1 = data, 9 = parity, 10 = stop.
; Pins: DATA = uio[2], CLK = uio[3].

.config in_base=IO2 in_msb=0

next:
        SET X, 10
bitloop:
        WAIT FALL, 1            ; CLK falls
        IN PINS, 1              ; read DATA
        JMP X--, bitloop
        IN ZERO, 5              ; move the 11 bits down to 10..0
        PUSH
        JMP next
