; CAN 2.0 listener: records every bit on the bus, from the start bit on. It never sends (no ACK).
; Each word holds 16 bits, first bit highest. After a word of 16 ones (a free bus) it waits for the next frame.
; The host takes out the stuff bits and checks the CRC.
; Every edge from 1 to 0 sets the bit clock again, so a sender with a slightly wrong clock is no problem.
;   BIT = clock cycles per bit (120 = 500 kbit/s; at most 517), SAMPLE = where in the bit it reads (75 %).
; Pin: RX = ui[3].

.define BIT 120
.define SAMPLE 90
.config in_base=UI3 jmp_pin=0 in_msb=1

idle:
        SET X, 15
        WAIT FALL, 0            ; start bit
edge:
        DELAY SAMPLE-5
readbit:
        IN PINS, 1
        JMP X--, wordok
        MOV X, ~ISR             ; 16 bits are full. All ones?
        PUSH NOBLOCK
        JMP X--, newword
        JMP idle
newword:
        SET X, 15
wordok:
        JMP PIN, isone
        DELAY BIT-5             ; the bus is 0: just wait one bit
        JMP readbit
isone:                          ; the bus is 1: wait one bit, but watch for an edge to 0
        SET Y, (BIT-7)/2
watch:
        JMP PIN, still
        JMP edge
still:
        JMP Y--, watch
        JMP readbit
