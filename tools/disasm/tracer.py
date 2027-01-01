"""Decoded instruction record used by both HiROM frontends."""

from dataclasses import dataclass


@dataclass
class Insn:
    pc: int
    k: int          # program bank as executed (may be a $80+ mirror)
    op: int
    mnem: str
    mode: str
    size: int       # total size including opcode
    m: bool
    x: bool
    operand: int
    target: int = None      # pc of a code target (jump / branch / call)
    dataref: int = None     # pc of a ROM data reference
    skip: bool = False      # BIT opcode used only to skip the next 2 bytes
    seed: tuple = None      # guessed table entry that led here (None = trusted)
