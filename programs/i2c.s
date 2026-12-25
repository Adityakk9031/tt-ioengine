; I2C controller (open-drain), 100 kHz or 400 kHz.
; Open-drain: the pin value is always 0. "Drive low" = direction output, "release" = direction input.
; The pull-up resistors on the board make a released line high.
;
; The host sends one FIFO word per byte:
;   bit 15     = 1: send a START (or repeated START) first
;   bits 14..7 = the 8 data bits (send 0xFF when reading, to release SDA)
;   bit 6      = the ACK bit to send: 1 (release) when writing, 0 = ACK / 1 = NACK when reading
;   bit 5      = 1: send a STOP after the byte
; For each byte, the 9 bits seen on SDA (8 data + ACK) are pushed back to the host.
; SCL is checked after each release, so a target may stretch the clock.
;
; Timing defines (clock cycles at 60 MHz). SCL low = LOW_A + LOW_B + 5, high = HIGH_A + HIGH_B + 7.
;   100 kHz: LOW_A=155 LOW_B=150 HIGH_A=140 HIGH_B=143  (600 cycles, low 310, high 290)
;   400 kHz: LOW_A=40  LOW_B=35  HIGH_A=30  HIGH_B=33   (150 cycles, low 80, high 70)
; Pins: SDA = uio[0], SCL = uio[1]. SET pins: bit 0 = SDA, bit 1 = SCL. Input offset 1 = SCL.

.define LOW_A 155
.define LOW_B 150
.define HIGH_A 140
.define HIGH_B 143
.config set_base=IO0 out_base=IO0 in_base=IO0 out_msb=1 in_msb=1

        SET PINS, 0, 3          ; pin values are always 0 (open-drain)
        SET PINDIRS, 0, 3       ; release SDA and SCL
next:
        PULL                    ; wait for the next byte from the host
        MOV OSR, ~OSR           ; invert, so a 1 bit becomes "release" (direction 0)
        OUT X, 1                ; X = inverted START flag
        JMP X--, byte           ; no START wanted: go straight to the byte
        ; ---- START (or repeated START) ----
        SET PINDIRS, 0, 1       ; release SDA (SCL may be low)
        DELAY LOW_A
        SET PINDIRS, 0, 2       ; release SCL
        WAIT HIGH, 1            ; wait until SCL is really high
        DELAY HIGH_A
        DELAY HIGH_B
        SET PINDIRS, 1, 1       ; SDA low while SCL is high = START
        DELAY HIGH_A
        DELAY HIGH_B
        SET PINDIRS, 2, 2       ; SCL low
        DELAY LOW_B
byte:
        SET Y, 8                ; 9 bits: 8 data + ACK
bitloop:
        OUT PINDIRS, 1          ; SDA = next bit (while SCL is low)
        DELAY LOW_A
        SET PINDIRS, 0, 2       ; release SCL (rising edge)
        WAIT HIGH, 1            ; clock stretching
        DELAY HIGH_A
        IN PINS, 1              ; sample SDA in the middle of SCL high
        DELAY HIGH_B
        SET PINDIRS, 2, 2       ; SCL low (falling edge)
        DELAY LOW_B
        JMP Y--, bitloop
        PUSH                    ; 9 bits seen on SDA -> host
        OUT X, 1                ; X = inverted STOP flag
        JMP X--, next           ; no STOP wanted: next byte
        ; ---- STOP ----
        SET PINDIRS, 1, 1       ; SDA low (SCL is low)
        DELAY LOW_A
        SET PINDIRS, 0, 2       ; release SCL
        WAIT HIGH, 1
        DELAY HIGH_A
        DELAY HIGH_B
        SET PINDIRS, 0, 1       ; release SDA while SCL is high = STOP
        DELAY HIGH_A            ; bus free time before the next START
        DELAY HIGH_B
        JMP next
