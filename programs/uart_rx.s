; UART receiver, 8N1, lowest bit first.
; Each byte received is pushed to the host as one FIFO word (in bits 7..0).
; A byte with a bad stop bit (framing error) is dropped.
;   BIT = 60 MHz / baud:  115200 -> 521,  9600 -> 6250
; Pins: RX = ui[3].

.define BIT 521
.config in_base=UI3 jmp_pin=0 in_msb=0

start:
        WAIT LOW, 0             ; wait for the start bit
        DELAY BIT/2 - 2         ; go to the middle of data bit 0: 1.5 bits in all
        DELAY BIT - 2           ; (two DELAYs, because one DELAY is at most 8191 cycles)
        SET X, 7                ; 8 data bits
bitloop:
        IN PINS, 1              ; sample one bit (it enters ISR at the top)
        DELAY BIT-3             ; IN + DELAY + JMP = BIT cycles
        JMP X--, bitloop
        JMP PIN, good           ; middle of the stop bit: it must be 1
        WAIT HIGH, 0            ; framing error: wait for the line to go idle
        JMP start
good:
        IN ZERO, 8              ; shift the byte down to bits 7..0
        PUSH
        JMP start
