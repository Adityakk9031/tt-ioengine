; JTAG controller: sends TMS and TDI, reads TDO. The host decides what the bits mean.
; Each FIFO word holds 8 clocks: bits 1..0 = {TDI, TMS} of the first clock, 3..2 the second, ...
; For each word, the 8 TDO bits are pushed back in bits 15..8, first clock in bit 8.
;   HALF = clock cycles per half TCK period (at least 4). HALF=8 -> 3.75 MHz.
; Pins: TCK = uo[1], TMS = uo[2], TDI = uo[3], TDO = ui[3].

.define HALF 8
.config set_base=UO1 out_base=UO2 in_base=UI3 out_msb=0 in_msb=0

        SET PINDIRS, 7, 7
next:
        PULL
        SET X, 7
bitloop:
        OUT PINS, 2             ; TMS and TDI change while TCK is low
        DELAY HALF-4
        SET PINS, 1, 1          ; TCK rises: the target reads TMS and TDI
        IN PINS, 1              ; read TDO (it changes only when TCK falls)
        DELAY HALF-3
        SET PINS, 0, 1          ; TCK falls
        JMP X--, bitloop
        PUSH
        JMP next
