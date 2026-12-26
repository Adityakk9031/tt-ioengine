; Two output pins that the host sets: one FIFO word per change.
;   bit 0 -> uo[4] (the fan's power switch), bit 1 -> uo[5] (a red LED)
; Used by the live demo: the host writes 1 after "yes" and 2 after "no".

.config out_base=UO4 set_base=UO4 out_msb=0

        SET PINS, 0, 3          ; both off
        SET PINDIRS, 3, 3       ; drive both pins
loop:
        PULL                    ; wait for a word from the host
        OUT PINS, 2             ; its two lowest bits go to the pins
        JMP loop
