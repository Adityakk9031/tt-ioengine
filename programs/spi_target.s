; SPI target (the chip is the device, not the controller), SPI mode 0, 8 bits, highest bit first.
; Each byte from the controller is pushed to the host. The host may put reply bytes into the FIFO
; before the transaction starts; without a reply the controller reads 0.
; If CS goes high in the middle of a byte, that byte is thrown away and the next transaction starts clean.
; SCK up to 2 MHz (at least 15 clock cycles per half period).
; Pins: MOSI = ui[3], SCK = ui[4], CS = ui[5], MISO = uo[1]. Input offsets: 0 = MOSI, 1 = SCK, 2 = CS.
; MISO is always driven, so the chip must be the only device on its MISO wire.
; ISR is the shift register for both directions: replies leave at the top, new bits enter at the bottom.

.config in_base=UI3 out_base=UO1 set_base=UO1 jmp_pin=2 out_msb=1 in_msb=1

        SET PINDIRS, 1, 1       ; drive MISO
idle:
        WAIT LOW, 2             ; CS low: a transaction starts
        JMP byte
rise:
        IN PINS, 1              ; SCK has risen: read MOSI
        WAIT LOW, 1             ; SCK falls
        JMP Y--, bitloop
        PUSH NOBLOCK            ; 8 bits done (never wait here: the controller does not wait for us)
byte:
        PULL NOBLOCK            ; the reply byte, or X (always 0 here) if the host has none
        OUT Y, 8                ; drop the empty top 8 bits
        MOV ISR, OSR
        SET Y, 7
bitloop:
        MOV OSR, ISR
        OUT PINS, 1             ; MISO = top bit
poll:
        MOV OSR, ::PINS         ; look at all pins at once: pin 0 is now the top bit
        OUT X, 1                ; (MOSI, not used here)
        OUT X, 1                ; X = SCK
        JMP X--, rise           ; SCK is high; X is 0 again after this
        JMP PIN, idle           ; CS went high: the transaction is over
        JMP poll
