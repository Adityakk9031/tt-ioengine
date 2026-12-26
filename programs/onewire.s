; 1-Wire controller (for example the DS18B20 thermometer), one open-drain wire with a pull-up.
; Words from the host:
;   0x100 = reset pulse. Answer: 0 = a device is there, 1 = nobody answered.
;   0x0dd = send the byte dd, lowest bit first. Answer: the 8 bits seen on the wire.
; To read a byte, send 0xFF: the device then pulls the wire low for its 0 bits.
; Pin: DQ = uio[0].

.define US 60                   ; clock cycles per microsecond
.config set_base=IO0 in_base=IO0 out_msb=0 in_msb=0

; The pin value stays 0 all the time: direction 1 = pull low, 0 = let go.
next:
        PULL
        OUT Y, 8                ; the byte
        OUT X, 1                ; the reset flag
        JMP X--, reset
        MOV OSR, Y
        SET X, 7
slot:
        OUT Y, 1                ; next bit
        SET PINDIRS, 1, 1       ; every bit starts with a low pulse
        DELAY 6*US
        JMP Y--, one
        JMP sample              ; 0: stay low
one:
        SET PINDIRS, 0, 1       ; 1 (or reading): let go after 6 us
sample:
        DELAY 8*US
        IN PINS, 1              ; read the wire 14 us after the start
        DELAY 48*US
        SET PINDIRS, 0, 1       ; end of the low pulse of a 0
        DELAY 8*US              ; pause until the next bit
        JMP X--, slot
        IN ZERO, 8              ; move the byte down to bits 7..0
        PUSH
        JMP next
reset:
        SET X, 3
        SET PINDIRS, 1, 1
low:
        DELAY 125*US            ; 4 times 125 us low
        JMP X--, low
        SET PINDIRS, 0, 1
        DELAY 70*US
        IN PINS, 1              ; a device pulls the wire low now
        IN ZERO, 15
        SET X, 3
wait:
        DELAY 105*US            ; let the device finish
        JMP X--, wait
        PUSH
        JMP next
