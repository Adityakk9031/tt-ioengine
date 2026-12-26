#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""ioasm: the assembler for the IO Engine.

Turns a text program (.s file) into 16-bit instruction words.
The instruction set is described in docs/ISA.md. Keep the two in sync.

Use from Python:
    from ioasm import assemble
    prog = assemble(open("programs/uart_tx.s").read(), origin=0, defines={"BIT": 521})
    prog.words   -> list of 16-bit ints
    prog.config  -> dict of engine settings from .config lines
    prog.labels  -> dict of label name -> address

Use from the command line:
    python asm/ioasm.py programs/uart_tx.s -D BIT=521 --origin 0 --format json
"""

import argparse
import ast
import json
import re
import sys

PROG_WORDS = 64  # size of one engine's program memory

# ---------- pin names ----------
# Pin numbers 0..15 used by the engines (see docs/ARCHITECTURE.md):
#   0..7  = uio[0..7] (read and write)
#   8..14 = uo[1..7] when writing, 8..12 = ui[3..7] when reading
PIN_NAMES = {}
for _i in range(8):
    PIN_NAMES[f"IO{_i}"] = _i
for _i in range(1, 8):
    PIN_NAMES[f"UO{_i}"] = _i + 7
for _i in range(3, 8):
    PIN_NAMES[f"UI{_i}"] = _i + 5

# ---------- encoding tables (must match docs/ISA.md and src/engine.v) ----------
OP_JMP, OP_WAIT, OP_SET, OP_OUT, OP_IN, OP_DELAY, OP_FIFO, OP_MOV = range(8)

JMP_CONDS = {"ALWAYS": 0, "X--": 1, "Y--": 2, "PIN": 3, "OSRE": 4}
WAIT_MODES = {"LOW": (0, 0), "HIGH": (1, 0), "FALL": (0, 1), "RISE": (1, 1)}  # (polarity, edge)
SET_DESTS = {"PINS": 0, "PINDIRS": 1, "X": 2, "Y": 3}
OUT_DESTS = {"PINS": 0, "PINDIRS": 1, "X": 2, "Y": 3}
IN_SRCS = {"PINS": 0, "X": 1, "Y": 2, "ZERO": 3}
MOV_DESTS = {"PINS": 0, "X": 1, "Y": 2, "PINDIRS": 3, "ISR": 4, "OSR": 5, "CRC": 6, "PC": 7}
MOV_SRCS = {"PINS": 0, "X": 1, "Y": 2, "ZERO": 3, "ISR": 4, "OSR": 5, "CRC": 6}
MOV_OPS = {"": 0, "~": 1, "::": 2}  # none, invert, bit-reverse

CONFIG_KEYS = ("out_base", "set_base", "in_base", "jmp_pin", "out_msb", "in_msb", "crc_poly")


class AsmError(Exception):
    pass


class Program:
    def __init__(self, words, labels, config, origin):
        self.words = words
        self.labels = labels
        self.config = config
        self.origin = origin

    def to_json(self):
        return json.dumps(
            {"origin": self.origin, "words": self.words, "labels": self.labels, "config": self.config},
            indent=2,
        )


# ---------- safe expression evaluation ----------
# Allows numbers, names (defines, labels, pin names) and + - * / % << >> | & ^ ~ ( ).
# Division always rounds down (integers only).

_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Div: lambda a, b: a // b,  # '/' is integer division too
    ast.Mod: lambda a, b: a % b,
    ast.LShift: lambda a, b: a << b,
    ast.RShift: lambda a, b: a >> b,
    ast.BitOr: lambda a, b: a | b,
    ast.BitAnd: lambda a, b: a & b,
    ast.BitXor: lambda a, b: a ^ b,
}


def eval_expr(text, names):
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError:
        raise AsmError(f"bad expression: {text!r}")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            key = node.id.upper()
            if key in names:
                return names[key]
            raise AsmError(f"unknown name: {node.id}")
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _BINOPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return ~ev(node.operand)
        raise AsmError(f"not allowed in expression: {text!r}")

    return ev(tree)


def _check(value, lo, hi, what):
    if not lo <= value <= hi:
        raise AsmError(f"{what} = {value} is out of range {lo}..{hi}")
    return value


def _split_operands(text):
    return [p.strip() for p in text.split(",")] if text.strip() else []


def _strip_comment(line):
    for mark in (";", "//"):
        pos = line.find(mark)
        if pos >= 0:
            line = line[:pos]
    return line.strip()


# ---------- one instruction ----------

def encode(mnemonic, ops, names):
    """Return the 16-bit word for one instruction."""
    m = mnemonic.upper()
    up = [o.upper() for o in ops]

    def num(i, lo, hi, what):
        return _check(eval_expr(ops[i], names), lo, hi, what)

    def need(n):
        if len(ops) != n:
            raise AsmError(f"{m} needs {n} operand(s), got {len(ops)}")

    if m == "JMP":
        if len(ops) == 1:
            cond, target = 0, 0
        else:
            need(2)
            if up[0] not in JMP_CONDS:
                raise AsmError(f"unknown JMP condition {ops[0]!r}")
            cond, target = JMP_CONDS[up[0]], 1
        addr = num(target, 0, PROG_WORDS - 1, "jump address")
        return (OP_JMP << 13) | (cond << 10) | addr

    if m == "WAIT":
        need(2)
        if up[0] not in WAIT_MODES:
            raise AsmError("WAIT mode must be LOW, HIGH, FALL or RISE")
        pol, edge = WAIT_MODES[up[0]]
        pin = num(1, 0, 15, "WAIT pin offset")
        return (OP_WAIT << 13) | (pol << 12) | (edge << 11) | (pin << 6)

    if m == "SET":
        if up[0] not in SET_DESTS:
            raise AsmError(f"unknown SET destination {ops[0]!r}")
        dest = SET_DESTS[up[0]]
        if dest in (0, 1):  # PINS / PINDIRS: 4-bit value and 4-bit mask
            if len(ops) not in (2, 3):
                raise AsmError("SET PINS/PINDIRS, value [, mask]")
            value = num(1, 0, 15, "SET pin value")
            mask = num(2, 0, 15, "SET mask") if len(ops) == 3 else 15
            imm = (mask << 4) | value
        else:
            need(2)
            imm = num(1, 0, 255, "SET X/Y value")
        return (OP_SET << 13) | (dest << 11) | imm

    if m == "OUT":
        need(2)
        if up[0] not in OUT_DESTS:
            raise AsmError(f"unknown OUT destination {ops[0]!r}")
        n = num(1, 1, 16, "bit count")
        return (OP_OUT << 13) | (OUT_DESTS[up[0]] << 11) | (n - 1)

    if m == "IN":
        need(2)
        if up[0] not in IN_SRCS:
            raise AsmError(f"unknown IN source {ops[0]!r}")
        n = num(1, 1, 16, "bit count")
        return (OP_IN << 13) | (IN_SRCS[up[0]] << 11) | (n - 1)

    if m == "DELAY":
        need(1)
        return (OP_DELAY << 13) | num(0, 0, 8191, "DELAY")

    if m in ("PUSH", "PULL"):
        block = 1
        if len(ops) == 1:
            if up[0] not in ("BLOCK", "NOBLOCK"):
                raise AsmError(f"{m} option must be BLOCK or NOBLOCK")
            block = 1 if up[0] == "BLOCK" else 0
        elif len(ops) > 1:
            raise AsmError(f"too many operands for {m}")
        pull = 1 if m == "PULL" else 0
        return (OP_FIFO << 13) | (pull << 12) | (block << 11)

    if m == "MOV":
        need(2)
        if up[0] not in MOV_DESTS:
            raise AsmError(f"unknown MOV destination {ops[0]!r}")
        src = up[1]
        op = ""
        for prefix in ("::", "~"):
            if src.startswith(prefix):
                op, src = prefix, src[len(prefix):].strip()
        if src not in MOV_SRCS:
            raise AsmError(f"unknown MOV source {ops[1]!r}")
        return (OP_MOV << 13) | (MOV_DESTS[up[0]] << 9) | (MOV_SRCS[src] << 6) | (MOV_OPS[op] << 4)

    if m == "CRC":
        need(1)
        if up[0] not in MOV_SRCS:
            raise AsmError(f"unknown CRC source {ops[0]!r}")
        return (OP_MOV << 13) | (1 << 12) | (MOV_SRCS[up[0]] << 9)

    if m == "NOP":
        need(0)
        return (OP_MOV << 13) | (MOV_DESTS["Y"] << 9) | (MOV_SRCS["Y"] << 6)  # MOV Y, Y

    raise AsmError(f"unknown instruction {mnemonic!r}")


# ---------- whole program ----------

def assemble(source, origin=0, defines=None):
    """Assemble a program. `defines` override .define lines with the same name."""
    overrides = {k.upper(): v for k, v in (defines or {}).items()}
    names = dict(PIN_NAMES)
    lines = []  # (line number, mnemonic, operands)
    labels = {}
    config = {}

    # Pass 1: labels, defines, config. Count instruction addresses.
    addr = origin
    for no, raw in enumerate(source.splitlines(), 1):
        line = _strip_comment(raw)
        try:
            while True:
                mt = re.match(r"^([A-Za-z_]\w*)\s*:(.*)$", line)
                if not mt:
                    break
                name = mt.group(1).upper()
                if name in labels:
                    raise AsmError(f"label {mt.group(1)} defined twice")
                labels[name] = addr
                line = mt.group(2).strip()
            if not line:
                continue
            parts = line.split(None, 1)
            word = parts[0].upper()
            rest = parts[1] if len(parts) > 1 else ""
            if word == ".DEFINE":
                dparts = rest.split(None, 1)
                if len(dparts) != 2:
                    raise AsmError(".define NAME value")
                name, expr = dparts
                key = name.upper()
                names[key] = overrides[key] if key in overrides else eval_expr(expr, {**names, **labels})
            elif word == ".CONFIG":
                for item in rest.split():
                    k, _, v = item.partition("=")
                    if k.lower() not in CONFIG_KEYS:
                        raise AsmError(f"unknown .config key {k!r}")
                    config[k.lower()] = eval_expr(v, names)
            elif word == ".WORD":
                lines.append((no, ".WORD", [rest]))
                addr += 1
            else:
                lines.append((no, word, _split_operands(rest)))
                addr += 1
        except AsmError as e:
            raise AsmError(f"line {no}: {e}") from None

    for k, v in overrides.items():  # defines given only from outside
        names.setdefault(k, v)
    if addr > PROG_WORDS:
        raise AsmError(f"program does not fit: ends at {addr}, memory has {PROG_WORDS} words")

    # Names are not case-sensitive, so a label must not reuse a define or pin name.
    for name in labels:
        if name in names:
            raise AsmError(f"label {name} has the same name as a define or pin")

    # Pass 2: encode.
    all_names = {**names, **labels}
    words = []
    for no, mnemonic, ops in lines:
        try:
            if mnemonic == ".WORD":
                words.append(_check(eval_expr(ops[0], all_names), 0, 0xFFFF, ".word"))
            else:
                words.append(encode(mnemonic, ops, all_names))
        except AsmError as e:
            raise AsmError(f"line {no}: {e}") from None

    config.setdefault("start", origin)
    return Program(words, labels, config, origin)


def main(argv=None):
    p = argparse.ArgumentParser(description="IO Engine assembler")
    p.add_argument("source")
    p.add_argument("-D", action="append", default=[], metavar="NAME=VALUE", help="override a .define")
    p.add_argument("--origin", type=lambda s: int(s, 0), default=0, help="load address")
    p.add_argument("--format", choices=("hex", "json"), default="hex")
    p.add_argument("-o", "--output")
    args = p.parse_args(argv)

    defines = {}
    for d in args.D:
        k, _, v = d.partition("=")
        defines[k] = int(v, 0)
    with open(args.source) as f:
        prog = assemble(f.read(), args.origin, defines)
    text = prog.to_json() if args.format == "json" else "\n".join(f"{w:04x}" for w in prog.words)
    if args.output:
        with open(args.output, "w") as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    try:
        main()
    except AsmError as e:
        sys.exit(f"error: {e}")
