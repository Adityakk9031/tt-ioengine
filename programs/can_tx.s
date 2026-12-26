; CAN 2.0 sender, with arbitration: if another node sends a more important frame, stop at once.
; Needs a CAN transceiver chip outside. The host prepares the bits (CRC and stuff bits included):
;   word 1     = number of bits - 1, from the start bit to the CRC delimiter
;   next words = the bits, highest first (the last word is filled up with 1s)
; One result word comes back:
;   0 = sent, and another node acknowledged it     1 = sent, but nobody acknowledged it
;   0xFFxx = lost or disturbed: ~result = how many bits were left. Send the frame again.
; Before each frame the program waits until the bus was free for 11 bits.
;   BIT = clock cycles per bit (500 kbit/s: 120), SAMPLE = where in the bit the bus is read (75 %).
; Pins: TX = uo[1], RX = ui[3].

.define BIT 120
.define SAMPLE 90
.config set_base=UO1 out_base=UO1 in_base=UI3 jmp_pin=0 out_msb=1 in_msb=1

        SET PINS, 1, 1          ; 1 = "recessive": leaves the bus alone
        SET PINDIRS, 1, 1
next:
        PULL
        OUT Y, 16               ; bits - 1
busy:
        SET X, 10               ; wait for 11 free bits in a row
free:
        DELAY BIT-3
        JMP PIN, isfree
        JMP busy
isfree:
        JMP X--, free
refill:
        PULL
bitloop:                        ; one round takes exactly BIT cycles, with or without "refill"
        OUT X, 1
        MOV PINS, X             ; put the bit on the bus (only pin TX is driven)
        DELAY SAMPLE-2
        JMP X--, sent1          ; is the bus what we sent?
        JMP PIN, lost           ; we sent 0 but the bus is 1: something is broken
        JMP same
sent1:
        NOP                     ; (both ways take 3 cycles)
        JMP PIN, same
lost:                           ; we sent 1 but the bus is 0: another node wins
        SET PINS, 1, 1          ; let go of the bus
        MOV ISR, ~Y             ; result: which bit it was
drop:                           ; throw away the rest of the frame
        JMP Y--, dropbit
        JMP report
dropbit:
        JMP OSRE, dropword
dropout:
        OUT X, 1
        JMP drop
dropword:
        PULL
        JMP dropout
same:
        DELAY BIT-SAMPLE-8
        JMP Y--, more
        DELAY SAMPLE+2          ; all bits sent: read the ACK bit
        IN PINS, 1
report:
        PUSH
        JMP next
more:
        JMP OSRE, refill
        JMP bitloop
