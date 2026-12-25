; I2S microphone reader with gain: like i2s_rx.s, but it skips the first SKIP bits of each
; 24-bit sample and takes the next 16. Quiet sound comes out 2^SKIP times louder.
;   SKIP = 4: 16 times louder (+24 dB), good for speech at arm's length from an INMP441.
;   SKIP must be 1..14 (for SKIP = 0 use i2s_rx.s). With SKIP > 8 the lowest bits are not data
;   (the microphone has let go of the pin by then).
;   A sound too loud for the 16 bits wraps around (the skipped top bits are lost): pick SKIP
;   so that the loudest expected sound still fits.
;   64 SCK clocks per sample, as in i2s_rx.s. Cycles per sample = 128 * HALF + PAD + 5.
;   HALF=29, PAD=33 -> 3750 cycles = exactly 16000 samples per second at 60 MHz.
; Pins: SCK = uo[1], WS = uo[2], SD = ui[3]. SET pins: bit 0 = SCK, bit 1 = WS.

.define HALF 29
.define PAD 33
.define SKIP 4
.config set_base=UO1 in_base=UI3 in_msb=1

        SET PINS, 3, 3          ; SCK 1, WS 1 (so the first frame starts with a falling SCK)
        SET PINDIRS, 3, 3
frame:
        SET PINS, 0, 3          ; SCK low, WS 0: the left slot starts
        DELAY HALF-2
        SET PINS, 1, 1          ; clock 1: the microphone's one-clock wait
        DELAY HALF-3
        SET X, SKIP-1           ; SKIP clocks: the top bits we do not take
top:
        SET PINS, 0, 1
        DELAY HALF-2
        SET PINS, 1, 1
        DELAY HALF-3
        JMP X--, top
        SET X, 15               ; 16 clocks: the 16 data bits
left:
        SET PINS, 0, 1          ; SCK low: the microphone puts out the next bit
        DELAY HALF-2
        SET PINS, 1, 1          ; SCK high: read it
        IN PINS, 1
        DELAY HALF-4
        JMP X--, left
        PUSH NOBLOCK
        SET X, 14-SKIP          ; the rest of the 32 clocks of the left slot
rest:
        SET PINS, 0, 1
        DELAY HALF-2
        SET PINS, 1, 1
        DELAY HALF-3
        JMP X--, rest
        SET PINS, 2, 3          ; SCK low, WS 1: the right slot (no microphone there)
        DELAY HALF-2
        SET PINS, 1, 1
        DELAY HALF-3
        SET X, 30               ; 31 more clocks
right:
        SET PINS, 0, 1
        DELAY HALF-2
        SET PINS, 1, 1
        DELAY HALF-3
        JMP X--, right
        DELAY PAD               ; fine-tune the sample rate
        JMP frame
