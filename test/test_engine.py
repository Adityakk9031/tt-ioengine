# SPDX-License-Identifier: Apache-2.0
# Instruction-by-instruction tests of the engines (docs/ISA.md).
# Programs are loaded through the real host link and observed on the real pins.

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer

from common import E_CRC, E_X, E_Y, EdgeLog, Host, cycles, eng_reg, load, start
from ioasm import assemble


async def run(dut, src, engine=0, origin=0, defines=None):
    """Reset, load a program into one engine and start it. Returns the Host."""
    await start(dut)
    host = Host(dut)
    prog = assemble(src, origin, defines)
    await load(host, engine, prog)
    await host.enable(1 << engine)
    return host


def durations(edges):
    """Cycles between consecutive edges."""
    return [b[0] - a[0] for a, b in zip(edges, edges[1:])]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_set_delay_jmp_timing(dut):
    """Step 2 core: SET, DELAY and JMP take exactly the documented number of cycles."""
    log = EdgeLog(dut.uo1)
    await run(dut, """
        .config set_base=UO1
                SET PINDIRS, 1, 1
        loop:   SET PINS, 1, 1      ; high for SET + DELAY 5 (6 cycles) = 7
                DELAY 5
                SET PINS, 0, 1      ; low for SET + DELAY 9 (10) + JMP = 12
                DELAY 9
                JMP loop
    """)
    await ClockCycles(dut.clk, 200)
    log.stop()
    first_high = next(i for i, e in enumerate(log.edges) if e[1] == 1)
    d = durations(log.edges[first_high:])  # skip the power-up edge (unknown -> 0)
    assert len(d) > 10
    assert d[:10] == [7, 12] * 5, d


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_xy_loops(dut):
    """JMP X-- / Y-- loops run (X+1) * (Y+1) times."""
    log = EdgeLog(dut.uo1)
    await run(dut, """
        .config set_base=UO1
                SET PINDIRS, 1, 1
                SET Y, 2
        outer:  SET X, 3
        inner:  SET PINS, 1, 1
                SET PINS, 0, 1
                JMP X--, inner
                JMP Y--, outer
        done:   JMP done
    """)
    await ClockCycles(dut.clk, 300)
    log.stop()
    pulses = sum(1 for _, v in log.edges if v == 1)
    assert pulses == 4 * 3


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_wait_level_and_edge(dut):
    """WAIT RISE/FALL follow the input with a fixed delay; WAIT HIGH passes at once if already high."""
    log = EdgeLog(dut.uo1)
    dut.in3.value = 0
    await run(dut, """
        .config set_base=UO1 in_base=UI3
                SET PINDIRS, 1, 1
        loop:   WAIT RISE, 0
                SET PINS, 1, 1
                WAIT FALL, 0
                SET PINS, 0, 1
                JMP loop
    """)
    dut.in3.value = 0
    await ClockCycles(dut.clk, 20)
    starts = []
    for gap in (30, 7, 50, 12, 9):
        dut.in3.value = 1
        starts.append(("rise", cycles()))
        await ClockCycles(dut.clk, gap)
        dut.in3.value = 0
        starts.append(("fall", cycles()))
        await ClockCycles(dut.clk, gap)
    log.stop()
    assert len(log.edges) == len(starts)
    lat = [e[0] - s[1] for e, s in zip(log.edges, starts)]
    assert len(set(lat)) == 1 and 3 <= lat[0] <= 6, f"latencies {lat}"
    dut._log.info(f"input-to-output latency: {lat[0]} cycles")

    # Level wait: the pin is already high, so WAIT HIGH passes at once; WAIT RISE does not.
    for mode, expect_high in (("HIGH", True), ("RISE", False)):
        log = EdgeLog(dut.uo1)
        dut.in3.value = 1
        await run(dut, f"""
            .config set_base=UO1 in_base=UI3
                    SET PINDIRS, 1, 1
                    WAIT {mode}, 0
                    SET PINS, 1, 1
            done:   JMP done
        """)
        await ClockCycles(dut.clk, 50)
        assert int(dut.uo1.value) == int(expect_high), mode
        log.stop()


def model_shift(word, out_msb, in_msb):
    """Python model of the OUT/IN loopback program below."""
    osr, isr = word, 0

    def out(n):
        nonlocal osr
        mask = (1 << n) - 1
        if out_msb:
            bits = (osr >> (16 - n)) & mask
            osr = (osr << n) & 0xFFFF
        else:
            bits = osr & mask
            osr >>= n
        return bits

    def inn(data, n):
        nonlocal isr
        if in_msb:
            isr = ((isr << n) | data) & 0xFFFF
        else:
            isr = (isr >> n) | ((data << (16 - n)) & 0xFFFF)

    inn(out(4), 4)  # through the pins
    inn(out(6), 6)  # through X
    inn(out(6), 6)  # through Y
    return isr


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_out_in_shift(dut):
    """OUT and IN in both shift directions, through pins (uio loopback), X and Y."""
    for out_msb in (0, 1):
        for in_msb in (0, 1):
            host = await run(dut, f"""
                .config out_base=IO0 set_base=IO0 in_base=IO0 out_msb={out_msb} in_msb={in_msb}
                        SET PINDIRS, 15, 15
                loop:   PULL
                        OUT PINS, 4
                        DELAY 3             ; let the pins pass the input synchronizer
                        IN PINS, 4
                        OUT X, 6
                        IN X, 6
                        OUT Y, 6
                        IN Y, 6
                        PUSH
                        JMP loop
            """)
            data = [random.randrange(1 << 16) for _ in range(6)] + [0x0000, 0xFFFF, 0x8001]
            got = await host.exchange(0, data, len(data))
            want = [model_shift(w, out_msb, in_msb) for w in data]
            assert got == want, f"out_msb={out_msb} in_msb={in_msb}"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_push_pull_blocking(dut):
    """PULL waits for data; PUSH waits for room; the NOBLOCK forms do not wait."""
    host = await run(dut, "loop: PULL\n MOV ISR, OSR\n PUSH\n JMP loop")
    await ClockCycles(dut.clk, 50)
    assert (await host.status(0))[2] == 0, "PULL with an empty FIFO must wait"
    data = [random.randrange(1 << 16) for _ in range(6)]
    await host.send(0, data)
    await ClockCycles(dut.clk, 50)
    tx_level, rx_level, pc = await host.status(0)
    assert (tx_level, rx_level, pc) == (1, 4, 2), "PUSH with a full FIFO must wait"
    assert await host.receive(0, 6) == data

    # PULL NOBLOCK on an empty FIFO copies X; PUSH NOBLOCK on a full FIFO drops the word.
    host = await run(dut, """
                SET X, 0x5A
                PULL NOBLOCK
                MOV ISR, OSR
                PUSH
                SET X, 9
        loop:   MOV ISR, X
                PUSH NOBLOCK
                JMP X--, loop
        done:   JMP done
    """)
    await ClockCycles(dut.clk, 100)
    assert await host.receive(0, 4) == [0x5A, 9, 8, 7]


def bitrev16(v):
    return int(f"{v:016b}"[::-1], 2)


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_mov(dut):
    """MOV with invert and bit-reverse, MOV to pins / pin directions, MOV PC."""
    host = await run(dut, """
        .config out_base=UO1
                SET X, 0x35
                MOV Y, ::X          ; bit-reverse
                MOV ISR, Y
                PUSH
                MOV ISR, ~X         ; invert
                PUSH
                SET X, 0x0F
                MOV PINDIRS, X      ; uo[1..4] outputs
                MOV PINS, X         ; uo[1..4] high
                SET X, target
                MOV PC, X           ; jump to the address in X
                SET Y, 0x11         ; skipped
        target: SET Y, 0x77
        done:   JMP done
    """)
    await ClockCycles(dut.clk, 50)
    assert await host.receive(0, 2) == [bitrev16(0x35), 0x35 ^ 0xFFFF]
    assert int(dut.uo_out.value) == 0b0001_1110
    assert await host.read_reg(eng_reg(0, E_Y)) == 0x77
    assert await host.read_reg(eng_reg(0, E_X)) == 12  # address of target


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_jmp_pin_and_osre(dut):
    """JMP PIN follows an input; JMP OSRE jumps once OUT has used all 16 bits."""
    host = await run(dut, """
        .config set_base=UO1 in_base=UI3 jmp_pin=0
                SET PINDIRS, 1, 1
        loop:   JMP PIN, high
                SET PINS, 0, 1
                JMP loop
        high:   SET PINS, 1, 1
                JMP loop
    """)
    for v in (0, 1, 0, 1, 1, 0):
        dut.in3.value = v
        await ClockCycles(dut.clk, 15)
        assert int(dut.uo1.value) == v

    host = await run(dut, """
        loop:   PULL
        nib:    OUT X, 4
                JMP OSRE, done
                JMP nib
        done:   MOV ISR, X
                PUSH
                JMP loop
    """)
    data = [random.randrange(1 << 16) for _ in range(5)]
    assert await host.exchange(0, data, 5) == [w >> 12 for w in data]


def crc16_ccitt(data, crc=0xFFFF):
    for byte in data:
        for i in range(7, -1, -1):
            bit = (byte >> i) & 1
            fb = ((crc >> 15) & 1) ^ bit
            crc = (crc << 1) & 0xFFFF
            if fb:
                crc ^= 0x1021
        crc &= 0xFFFF
    return crc


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_crc(dut):
    """CRC-16/CCITT-FALSE (poly 0x1021, start 0xFFFF) over random bytes, one bit per CRC step."""
    data = [random.randrange(256) for _ in range(12)]
    host = await run(dut, """
        .config out_msb=1 crc_poly=0x1021
                SET X, 0
                MOV CRC, ~X         ; CRC = 0xFFFF
        next:   PULL
                OUT Y, 8            ; drop the empty top byte
                SET Y, 7
        bits:   OUT X, 1
                CRC X
                JMP Y--, bits
                JMP next
    """)
    await host.send(0, data)
    await ClockCycles(dut.clk, 100)
    assert await host.read_reg(eng_reg(0, E_CRC)) == crc16_ccitt(data)
    assert crc16_ccitt(b"123456789") == 0x29B1  # the standard check value for this CRC


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_disable_releases_pins(dut):
    """Stopping an engine releases its pins and sends it back to its start address."""
    host = await run(dut, """
        .config set_base=IO0
                SET PINDIRS, 15, 15
                SET PINS, 5, 15
        done:   JMP done
    """, origin=30)
    await ClockCycles(dut.clk, 20)
    assert int(dut.uio_oe.value) == 0x0F and int(dut.uio_out.value) == 0x05
    await host.enable(0)
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) == 0 and int(dut.uio_out.value) == 0
    assert (await host.status(0))[2] == 30


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_two_engines(dut):
    """Both engines run at the same time from different addresses."""
    await start(dut)
    host = Host(dut)
    toggle = """
        .config set_base={pin}
                SET PINDIRS, 1, 1
        loop:   SET PINS, 1, 1
                DELAY {d}
                SET PINS, 0, 1
                DELAY {d}
                JMP loop
    """
    p0 = assemble(toggle.format(pin="UO1", d=4), origin=0)
    p1 = assemble(toggle.format(pin="UO2", d=10), origin=32)
    await load(host, 0, p0)
    await load(host, 1, p1)
    log0, log1 = EdgeLog(dut.uo1), EdgeLog(dut.uo2)
    await host.enable(0b11)
    await ClockCycles(dut.clk, 300)
    log0.stop()
    log1.stop()
    assert durations(log0.edges)[:6] == [6, 7] * 3
    assert durations(log1.edges)[:6] == [12, 13] * 3


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_same_source_twice(dut):
    """Two instructions in a row that read the same register must each see its newest value.
    (Regression test: the first RTL reused a stale value here in simulation.)"""
    host = await run(dut, """
        .config crc_poly=0x1021
                SET X, 0x35
                MOV X, ~X           ; 0xFFCA
                MOV X, ~X           ; back to 0x0035
                MOV ISR, X
                PUSH
                SET Y, 1
                MOV CRC, ZERO
                CRC Y               ; bit 1 -> 0x1021
                MOV Y, ZERO
                CRC Y               ; bit 0 -> 0x2042
                MOV CRC, ~CRC
                MOV CRC, ~CRC
                MOV ISR, CRC
                PUSH
        done:   JMP done
    """)
    await ClockCycles(dut.clk, 60)
    assert await host.receive(0, 2) == [0x0035, 0x2042]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_reset_is_immediate(dut):
    """Reset releases the pins at once, without waiting for a clock edge (asynchronous reset)."""
    await run(dut, """
        .config set_base=IO0
                SET PINDIRS, 15, 15
        done:   JMP done
    """)
    await ClockCycles(dut.clk, 20)
    assert int(dut.uio_oe.value) == 0x0F
    await RisingEdge(dut.clk)
    await Timer(2, unit="ns")       # just after a clock edge: the next one is 14 ns away
    dut.rst_n.value = 0
    await Timer(5, unit="ns")
    assert int(dut.uio_oe.value) == 0
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) == 0, "stays off until the host starts the engine again"


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_computed_jump(dut):
    """MOV PC jumps to a calculated address, forwards and backwards."""
    host = await run(dut, """
                SET X, there
                MOV PC, X
                SET Y, 1            ; must be skipped
        back:   MOV ISR, Y
                PUSH
        done:   JMP done
                NOP
        there:  SET Y, 42
                SET X, back
                MOV PC, X
                SET Y, 2            ; must be skipped
    """)
    await ClockCycles(dut.clk, 60)
    assert await host.receive(0, 1) == [42]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_jmp_pin_other_than_first(dut):
    """JMP PIN looks at pin in_base + jmp_pin, not just the first pin of the group."""
    for level in (0, 1):
        host = await run(dut, """
            .config in_base=UI3 jmp_pin=3
                    SET Y, 100
                    PULL                ; wait until the test has set the pins
                    JMP PIN, high
                    SET Y, 200
            high:   MOV ISR, Y
                    PUSH
            done:   JMP done
        """)
        for i in range(3, 8):                      # pin 3 of the group (ui[6]) differs from all others
            getattr(dut, f"in{i}").value = level if i == 6 else 1 - level
        await ClockCycles(dut.clk, 5)
        await host.send(0, [0])
        assert await host.receive(0, 1) == [100 if level else 200]


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_each_engine_has_its_own_memory(dut):
    """Both engines run different programs from the same addresses 0..63, up to the very last word."""
    await start(dut)
    host = Host(dut)
    source = ["SET X, %d" % v for v in range(63)] + ["end: JMP end"]
    for e in (0, 1):
        await load(host, e, assemble("\n".join(source[e:] if e == 0 else ["SET Y, 200"] * 62 + ["SET X, 99", "end: JMP end"])))
    await host.enable(0b11)
    await ClockCycles(dut.clk, 100)
    assert await host.read_reg(eng_reg(0, E_X)) == 62 and await host.read_reg(eng_reg(0, E_Y)) == 0
    assert await host.read_reg(eng_reg(1, E_X)) == 99 and await host.read_reg(eng_reg(1, E_Y)) == 200
    for e in (0, 1):
        assert (await host.status(e))[2] == 63


@cocotb.test(timeout_time=15, timeout_unit="ms")
async def test_program_read_back_while_running(dut):
    """The host reads a program through the stopped engine's own memory port. A running engine keeps its
    port: the host then reads 0, the engine is not disturbed, and the other engine's memory is readable."""
    log = EdgeLog(dut.uo1)
    await start(dut)
    host = Host(dut)
    prog = assemble("""
        .config set_base=UO1
                SET PINDIRS, 1, 1
        loop:   SET PINS, 1, 1
                DELAY 5
                SET PINS, 0, 1
                DELAY 9
                JMP loop
    """)
    other = [random.randrange(1 << 16) for _ in range(64)]
    for e in (0, 1):  # engine e runs, the other one is stopped
        await host.enable(0)
        await load(host, e, prog)
        await host.write_prog(64 * (1 - e), other)
        await host.enable(1 << e)
        await ClockCycles(dut.clk, 50)
        t0 = cycles()
        assert await host.read_prog(64 * e, 6) == [0] * 6
        assert await host.read_prog(64 * (1 - e), 64) == other
        d = durations([x for x in log.edges if x[0] > t0])
        assert len(d) > 100 and set(d) == {7, 12}, "the running engine was disturbed"
        await host.enable(0)
        assert await host.read_prog(64 * e, len(prog.words)) == prog.words
    # Reading must not leave the engine at a wrong place: it still starts at its start address.
    await host.enable(0b10)
    await ClockCycles(dut.clk, 60)
    assert int(dut.uio_oe.value) == 0 and (await host.status(1))[2] in range(6)
