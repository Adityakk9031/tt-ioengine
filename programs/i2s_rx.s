; I2S microphone reader (e.g. INMP441, ICS-43434), left channel, top 16 bits of each sample.
; The engine makes the clocks; the microphone answers on SD.
; Each sample is pushed as one 16-bit word (two's complement).
;   64 SCK clocks per sample: 32 with WS = 0 (left, our microphone), 32 with WS = 1 (unused).
;   After WS changes, the microphone waits one SCK clock, then sends the highest bit first.
;   Cycles per sample = 128 * HALF + PAD + 4.
;   HALF=29, PAD=34 -> 3750 cycles = exactly 16000 samples per second at 60 MHz.
; PUSH NOBLOCK: if nobody reads the samples, they are dropped and the clocks keep going.
; Pins: SCK = uo[1], WS = uo[2], SD = ui[3]. SET pins: bit 0 = SCK, bit 1 = WS.

.define HALF 29
.define PAD 34
.config set_base=UO1 in_base=UI3 in_msb=1

        SET PINS, 3, 3          ; SCK 1, WS 1 (so the first frame starts with a falling SCK)
        SET PINDIRS, 3, 3
frame:
        SET PINS, 0, 3          ; SCK low, WS 0: the left slot starts
        DELAY HALF-2
        SET PINS, 1, 1          ; clock 1: the microphone's one-clock wait
        DELAY HALF-3
        SET X, 15               ; clocks 2..17: 16 data bits
left:
        SET PINS, 0, 1          ; SCK low: the microphone puts out the next bit
        DELAY HALF-2
        SET PINS, 1, 1          ; SCK high: read it
        IN PINS, 1
        DELAY HALF-4
        JMP X--, left
        PUSH NOBLOCK
        SET X, 14               ; clocks 18..32: low bits we do not need
skip:
        SET PINS, 0, 1
        DELAY HALF-2
        SET PINS, 1, 1
        DELAY HALF-3
        JMP X--, skip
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
