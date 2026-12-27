; UART transmitter, 8N1, lowest bit first.
; The host writes one byte per FIFO word (in bits 7..0).
; Each bit lasts exactly BIT clock cycles, the same as the hard-wired UART in test/ref/uart_tx.v.
;   BIT = 60 MHz / baud:  115200 -> 521,  9600 -> 6250
; Pins: TX = uo[1].

.define BIT 521
.config out_base=UO1 set_base=UO1 out_msb=0

        SET PINDIRS, 1, 1       ; TX pin is an output (mask 1 = only the first set pin)
        SET PINS, 1, 1          ; line idle = 1
next:
        PULL                    ; wait for a byte from the host
        SET X, 7                ; 8 data bits (loop runs X+1 times)
        SET PINS, 0, 1          ; start bit
        DELAY BIT-2             ; start bit = SET + DELAY = BIT cycles
bitloop:
        OUT PINS, 1             ; next data bit, lowest first
        DELAY BIT-3             ; OUT + DELAY + JMP = BIT cycles
        JMP X--, bitloop
        SET PINS, 1, 1          ; stop bit
        DELAY BIT-5             ; SET + DELAY + JMP + PULL + SET X = BIT cycles
        JMP next
