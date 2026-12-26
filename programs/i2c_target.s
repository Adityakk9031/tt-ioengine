; I2C target (the chip is the device), 100 and 400 kHz, open-drain, with its own 7-bit address.
; What the host gets, one word each:
;   0xFF00 | address byte   after a START with our address (lowest bit: 0 = write, 1 = read)
;   0x00dd                  each byte the controller writes
; For a read, the host sends one word per byte (bits 7..0). The chip holds SCL low ("clock stretching")
; until the word is there, and also while the FIFO to the host is full. So nothing is ever lost.
; Other addresses are ignored. START and STOP are noticed at any byte border.
;
; How the address is compared: the engine has no "compare" instruction, so we use the CRC register.
; With polynomial 1, each CRC step shifts in (top bit XOR SDA) = "was this bit different?".
; It starts with our address, first bit at the top. After 8 bits it is 0 (our address, write),
; 1 (our address, read) or something else (not for us).
; Pins: SDA = uio[0], SCL = uio[1]. SET pins: bit 0 = SDA, bit 1 = SCL.

.define ADDR 0x42
; the 7 address bits in reverse order (MOV ::X turns them around to the top of the register)
.define RADDR ((ADDR>>6)&1)|((ADDR>>4)&2)|((ADDR>>2)&4)|(ADDR&8)|((ADDR<<2)&16)|((ADDR<<4)&32)|((ADDR<<6)&64)
.config set_base=IO0 out_base=IO0 in_base=IO0 jmp_pin=1 out_msb=1 in_msb=1 crc_poly=1

; Pin values stay 0 all the time (as after reset): direction 1 = pull low, 0 = let go.
idle:
        WAIT FALL, 0            ; SDA falls...
        JMP PIN, start          ; ...while SCL is high: START
        JMP idle
start:
        SET X, RADDR
        MOV CRC, ::X
        MOV ISR, ~ZERO          ; mark: 0xFF above the address byte
        SET Y, 7
addrbit:
        WAIT LOW, 1
        WAIT HIGH, 1            ; SCL rises: read one bit
        CRC PINS                ; compare it
        IN PINS, 1              ; and keep it
        JMP Y--, addrbit
        WAIT LOW, 1
        MOV X, CRC
        JMP X--, notwrite
        JMP ack
notwrite:
        JMP X--, idle           ; more than 1: not our address
ack:                            ; SCL is low now, and one byte is in ISR
        SET PINDIRS, 3, 3       ; SDA low = ACK; hold SCL low
        PUSH                    ; wait until the host has room
        DELAY 5
        SET PINDIRS, 0, 2       ; let SCL go
        WAIT HIGH, 1
        WAIT LOW, 1             ; the ACK clock is over
        MOV X, CRC
        JMP X--, read           ; 1 = the controller wants to read
        SET PINDIRS, 0, 1       ; let SDA go
; First bit of a written byte. It could also be a STOP or a repeated START: then SDA changes while
; SCL is high. Y remembers "SDA was 1 while SCL was high" (Y is 0 here).
        WAIT HIGH, 1
look:
        MOV OSR, ::PINS
        OUT X, 1                ; X = SDA
        JMP PIN, high
        IN Y, 1                 ; SCL is low again: it was a normal bit, and Y is its value
        SET Y, 6
databit:
        WAIT HIGH, 1
        IN PINS, 1
        WAIT LOW, 1
        JMP Y--, databit
        JMP ack
high:
        JMP X--, isone
        JMP Y--, start          ; SDA was 1 and is 0 now: START. (After a STOP we wait here for the next one.)
        JMP look
isone:
        SET Y, 1
        JMP look
read:
        SET PINDIRS, 2, 3       ; let SDA go, hold SCL low
        PULL                    ; wait for the host's byte
        MOV OSR, ~OSR           ; a 1 bit becomes "let go"
        OUT Y, 8                ; drop the empty top 8 bits
        SET Y, 7
readbit:
        OUT PINDIRS, 1
        DELAY 5                 ; SDA must be stable before SCL rises
        SET PINDIRS, 0, 2       ; let SCL go
        WAIT HIGH, 1
        WAIT LOW, 1
        JMP Y--, readbit
        SET PINDIRS, 0, 1       ; now the controller answers
        WAIT HIGH, 1
        MOV OSR, ::PINS
        OUT X, 1
        WAIT LOW, 1
        JMP X--, idle           ; 1 = NACK: it wants no more bytes
        JMP read
