# SPDX-License-Identifier: Apache-2.0
# Unit tests for the assembler. Run: python -m pytest asm/
# The expected words are written by hand from docs/ISA.md.

import os

import pytest

from ioasm import AsmError, assemble, encode, PIN_NAMES

HERE = os.path.dirname(__file__)


def one(line):
    return assemble(line).words[0]


@pytest.mark.parametrize(
    "src, word",
    [
        ("JMP 5", 0x0005),
        ("JMP X--, 5", 0x0405),
        ("JMP Y--, 63", 0x083F),
        ("JMP PIN, 1", 0x0C01),
        ("JMP OSRE, 2", 0x1002),
        ("WAIT LOW, 0", 0x2000),
        ("WAIT HIGH, 1", 0x3040),
        ("WAIT FALL, 15", 0x2BC0),
        ("WAIT RISE, 2", 0x3880),
        ("SET PINS, 5", 0x40F5),  # default mask = all 4 pins
        ("SET PINS, 1, 3", 0x4031),
        ("SET PINDIRS, 7, 7", 0x4877),
        ("SET X, 255", 0x50FF),
        ("SET Y, 8", 0x5808),
        ("OUT PINS, 1", 0x6000),
        ("OUT PINDIRS, 16", 0x680F),
        ("OUT X, 4", 0x7003),
        ("OUT Y, 8", 0x7807),
        ("IN PINS, 1", 0x8000),
        ("IN ZERO, 8", 0x9807),
        ("DELAY 0", 0xA000),
        ("DELAY 8191", 0xBFFF),
        ("PUSH", 0xC800),
        ("PUSH NOBLOCK", 0xC000),
        ("PULL", 0xD800),
        ("PULL NOBLOCK", 0xD000),
        ("MOV X, Y", 0xE280),
        ("MOV OSR, ~OSR", 0xEB50),
        ("MOV ISR, ::X", 0xE860),
        ("MOV PC, X", 0xEE40),
        ("CRC X", 0xF200),
        ("NOP", 0xE480),
    ],
)
def test_encodings(src, word):
    assert one(src) == word


def test_labels_defines_and_origin():
    p = assemble(
        """
        .define N 3
        start:  SET X, N*2      ; comment
        loop:   JMP X--, loop
                JMP start
        """,
        origin=10,
    )
    assert p.words == [0x5006, 0x040B, 0x000A]
    assert p.labels == {"START": 10, "LOOP": 11}
    assert p.config["start"] == 10


def test_define_override_and_config():
    p = assemble(".define BIT 521\n.config out_base=UO1 in_base=UI3 crc_poly=0x1021\nDELAY BIT-2", defines={"BIT": 6250})
    assert p.words == [0xA000 | 6248]
    assert p.config["out_base"] == 8 and p.config["in_base"] == 8 and p.config["crc_poly"] == 0x1021


def test_pin_names():
    assert PIN_NAMES["IO0"] == 0 and PIN_NAMES["IO7"] == 7
    assert PIN_NAMES["UO1"] == 8 and PIN_NAMES["UO7"] == 14
    assert PIN_NAMES["UI3"] == 8 and PIN_NAMES["UI7"] == 12


@pytest.mark.parametrize(
    "src",
    [
        "DELAY 8192",
        "SET X, 256",
        "SET PINS, 16",
        "OUT PINS, 0",
        "OUT PINS, 17",
        "JMP 64",
        "JMP MAYBE, 1",
        "FOO",
        "bit: NOP\n.define BIT 1",
        ".define BIT 1\nbit: NOP",
        "a: NOP\na: NOP",
        "DELAY __import__('os')",
    ],
)
def test_errors(src):
    with pytest.raises(AsmError):
        assemble(src)


def test_all_example_programs_assemble():
    folder = os.path.join(HERE, "..", "programs")
    for name in os.listdir(folder):
        if name.endswith(".s"):
            with open(os.path.join(folder, name)) as f:
                assert assemble(f.read()).words, name
