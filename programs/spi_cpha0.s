; SPI controller, CPHA = 0 (SPI modes 0 and 2), 8 bits, highest bit first, full duplex.
; The host writes one byte per FIFO word (bits 7..0); the byte read from MISO is pushed back.
; CS goes low for each byte.
;   CPOL = 0 -> mode 0,  CPOL = 1 -> mode 2
;   HALF = clock cycles per half SCK period (at least 4). SCK = 60 MHz / (2 * HALF).
; Pins: SCK = uo[1], MOSI = uo[2], CS = uo[3], MISO = ui[3].
; SET pins: bit 0 = SCK, bit 1 = MOSI, bit 2 = CS.

.define CPOL 0
.define HALF 8
.config set_base=UO1 out_base=UO2 in_base=UI3 out_msb=1 in_msb=1

        SET PINS, 4|CPOL, 7     ; CS high, MOSI 0, SCK idle
        SET PINDIRS, 7, 7       ; drive SCK, MOSI and CS
next:
        PULL                    ; wait for a byte from the host
        OUT Y, 8                ; drop the empty top 8 bits; the byte is now at the top
        SET X, 7                ; 8 bits
        SET PINS, CPOL, 5       ; CS low (mask 5 = SCK and CS; SCK stays idle)
bitloop:
        OUT PINS, 1             ; MOSI = next bit, before the leading edge
        DELAY HALF-4            ; idle half: SET + JMP + OUT + DELAY = HALF
        SET PINS, 1-CPOL, 1     ; leading edge: both sides sample
        IN PINS, 1              ; read MISO
        DELAY HALF-3            ; active half = HALF
        SET PINS, CPOL, 1       ; trailing edge: the peripheral shifts out its next bit
        JMP X--, bitloop
        PUSH                    ; byte read from MISO -> host
        DELAY HALF-3
        SET PINS, 4|CPOL, 5     ; CS high
        JMP next
