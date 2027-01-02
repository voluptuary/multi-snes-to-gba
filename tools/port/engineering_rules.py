"""Bounded proposals for previously rejected routines, never executable worker scripts."""
import ast
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import random
from struct import unpack
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.port.native_calls import CallGraph
from tools.port import action_contracts, action_returns, actor_alloc, actor_lists, cell_contracts
from tools.port import field_contracts, math_contracts, palette_contracts, spawn_contracts
from tools.port import (poll_contracts, queue_contracts, record_contracts, record_open, sprite_contracts, stream_contracts,
                        stride_contracts, terrain_contracts, window_calls)
from tools.port.native_leaf import UnsupportedLeaf, lower, scalar_code
from tools.port.routine_probe import ProbeError, PROBE_D, source_calls
from tools.port.recompile import native_result
from tools.port.snes_to_gba import compile_objects


BASE = 0xc00000
PRIORITY = {"compiler": 0xc01a86, "hardware": 0xc08d92}
REGS = ("a", "x", "y", "p")
OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.BitAnd: "&", ast.BitOr: "|",
       ast.BitXor: "^", ast.LShift: "<<", ast.RShift: ">>"}
CMP = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">="}


def expression(text, names):
    """Re-emit only unsigned, side-effect-free, total 32-bit expressions."""
    if not isinstance(text, str) or not text.isascii() or len(text) > 512 or "#" in text or "\n" in text:
        raise ValueError("expected short expression strings")
    try:
        node = ast.parse(text, mode="eval").body
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise ValueError("invalid expression syntax") from exc
    if sum(1 for _ in ast.walk(node)) > 120:
        raise ValueError("expression too large")

    def emit(n):
        if isinstance(n, ast.Name) and n.id in names:
            return n.id
        if isinstance(n, ast.Constant) and type(n.value) is int and 0 <= n.value <= 0xffffffff:
            return f"{n.value}u"
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            if isinstance(n.op, (ast.LShift, ast.RShift)) and not (
                    isinstance(n.right, ast.Constant) and type(n.right.value) is int and 0 <= n.right.value < 32):
                raise ValueError("shift count must be a literal 0..31")
            return f"({emit(n.left)} {OPS[type(n.op)]} {emit(n.right)})"
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in CMP:
            return f"((uint32_t)({emit(n.left)} {CMP[type(n.ops[0])]} {emit(n.comparators[0])}))"
        if isinstance(n, ast.IfExp):
            return f"({emit(n.test)} ? {emit(n.body)} : {emit(n.orelse)})"
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.Invert, ast.USub)):
            return f"({'~' if isinstance(n.op, ast.Invert) else '-'}{emit(n.operand)})"
        raise ValueError("unknown name or unsupported operator")

    return emit(node)


@dataclass(frozen=True)
class Rule:
    start: int
    ret: str
    m8: bool
    instructions: tuple
    words: tuple = ()      # (address, indexed by proven entry expression)
    effects: tuple = ()    # ordered (source PC, destination) byte writes
    index: str = ""
    fill: tuple = ()       # first address, byte count, immediate
    countdown: bool = False

    @property
    def exit_m8(self):
        return self.m8 and len(self.instructions) > 1 and all(
            ins[1:3] == ("STZ", "absx") for ins in self.instructions[:-1])

    def local_answer(self):
        ops = tuple(row[1:] for row in self.instructions)
        if not self.m8 and ops == (("SEP","imm8",32), ("LDA","immm",87),
                ("STA","absl",0x2143), ("REP","imm8",48), ("RTL","imp",0)):
            return dict(a="(a&65280)|87", x="x", y="y", p="p&65", e0="87")
        if not self.m8 and ops == (("SEP","imm8",32), ("ORA","abs",0x1acb),
                ("STA","absl",0x2141), ("LDA","immm",128), ("EOR","abs",0x1acb),
                ("STA","abs",0x1acb), ("REP","imm8",48), ("RTL","imp",0)):
            return dict(a="(a&65280)|((w0^128)&255)", x="x", y="y",
                        p="(p&65)|((w0^128)&128)|(2 if (w0&255)==128 else 0)",
                        w0="w0^128", e0="(a|w0)&255")
        local = register_summary(self, ops)
        if local is not None:
            return local
        if self.exit_m8:
            stores = len(self.instructions)-1
            words = {f"w{i}": "0" if 2*i+1 < stores else f"w{i}&65280"
                     for i in range(len(self.words))}
            return dict(a="a", x="x", y="y", p="p", **words)
        if (len(self.instructions) == 8 and len(self.words) == 1 and
                tuple(ins[1] for ins in self.instructions) ==
                ("SEP", "LDA", "STA", "LDA", "ORA", "STA", "REP", self.ret) and
                self.instructions[5][3] == self.instructions[2][3]+1):
            lo, hi, mask = (self.instructions[i][3] for i in (1, 3, 4))
            value = hi | mask
            flags = (value & 128) | (2 if not value else 0)
            return dict(a=f"(a&65280)|{value}", x="x", y="y", p=f"(p&65)|{flags}",
                        w0=str(lo | value << 8))

    @property
    def lane(self):
        return "hardware" if self.effects else "compiler"

    @property
    def index_limit(self):
        """Largest admitted raw index; verification covers the entire range."""
        if not self.index:
            return None
        return {"a*4": 7, "a*2": 15}.get(self.index, 31)

    @property
    def signature(self):
        return (f"uint16_t rule_{self.start:06x}(uint16_t first, uint16_t second, "
                "uint16_t third, uint16_t *out)")

    @property
    def inputs(self):
        return REGS + tuple(f"w{i}" for i in range(len(self.words)))

    @property
    def outputs(self):
        return self.inputs + tuple(f"e{i}" for i in range(len(self.effects))) + (("fill",) if self.fill else ())

    def prompt(self, diagnostic):
        lines = [
            f"Assignment {self.lane}: derive an ahead-of-time 65816 summary for ${self.start:06X}.",
            "Return only a JSON object mapping EVERY output name to a Python-style expression STRING.",
            "All outputs simultaneous, names mean entry values. Use unsigned uint32 operations only:",
            "+ - * & | ^ ~ << >> (literal shifts 0..31), comparisons and 'v if cond else w'.",
            "No functions, subscripts, helpers or tools. Registers and words truncate to 16 bits.",
            f"Entry M{8 if self.m8 else 16}/X16 DBR=7E decimal off. a is full B:A. x,y are indices.",
            "p contains ONLY N=128,V=64,Z=2,C=1. Preserve unaffected flags. REP #31 clears carry.",
            "M8 operations preserve high B. Memory slots are little endian; preserve adjacent bytes.",
            f"Inputs: {self.inputs}. Required outputs: {self.outputs}. Return p masked by 0xC3.",
        ]
        if self.index:
            lines.append(f"Indexed words use {self.index} with raw input 0..{self.index_limit}; "
                         "this bounded proof checks that entire range, not arbitrary indices.")
        if self.countdown:
            lines.append("Only the early RTS with w0 bit 14 set and w1 != 1. D+$7B and D+$81.")
        for j, (address, indexed) in enumerate(self.words):
            lines.append(f"w{j}: WRAM word at ${address:04X}" + (f" + ({self.index})" if indexed else ""))
        if any(mode == "dp" for _, _, mode, _ in self.instructions):
            lines.append(f"Direct page D=${PROBE_D:04X}. Add D to dp operands.")
        if any(op == "BIT" and mode == "immm" for _, op, mode, _ in self.instructions):
            lines.append("Immediate BIT changes only Z. Z is set when the masked value is zero.")
        for j, (pc, addr) in enumerate(self.effects):
            lines.append(f"e{j}: ordered output byte to ${addr:04X} by ${pc:06X}.")
        if self.fill:
            lines.append(f"fill: repeated byte for {self.fill[1]} stores. CPX first runs with X=0, "
                         "then with M8/X16. Final CPX sets N/Z/C, leaves V unchanged.")
        for pc, op, mode, arg in self.instructions:
            lines.append(f"${pc:06X} {op} {mode} ${arg:X}")
        if diagnostic:
            lines.append("Correct this previous diagnostic: " + diagnostic[:500])
        return "\n".join(lines)

    def proposal(self, answer):
        if len(answer) > 8192:
            raise ValueError("oversize answer")
        try:
            proposal = json.loads(answer.strip().removeprefix("```json").removesuffix("```"))
        except (ValueError, RecursionError) as exc:
            raise ValueError("return a single JSON object") from exc
        if not isinstance(proposal, dict) or set(proposal) != set(self.outputs):
            raise ValueError(f"expected exactly {self.outputs}")
        return proposal

    def render(self, answer):
        return self._render(answer, complement=False)

    def negative(self, answer):
        """Complement every output after validating the unchanged proposal."""
        return self._render(answer, complement=True)

    def _render(self, answer, *, complement):
        proposal = self.proposal(answer)
        expr = {name: expression(proposal[name], self.inputs) for name in self.outputs}
        if complement:
            # Trusted control code must not consume the worker's AST or text budget.
            expr = {name: f"({value} ^ 65535u)" for name, value in expr.items()}
        lines = [self.signature, "{", "    const uint32_t a=first, x=second, y=third, p=out[2];"]
        for i, name in enumerate(self.inputs[4:], 3):
            lines.append(f"    const uint32_t {name}=out[{i}];")
        for name in self.inputs:
            lines.append(f"    (void){name};")
        if isinstance(self, ListRule):
            lines.append("    if (w0 < 32768u && (w0 > 31u || w2 < 32768u)) return 65535u;")
        if self.countdown:
            lines.append("    if (!(w0 & 16384u) || w1 == 1u) return 65535u;")
        for i, name in enumerate(self.outputs[1:]):
            if name == "fill":
                # out[3] and the last word are adjacent guards.
                lines.append(f"    for (uint16_t i=0; i<{self.fill[1]}u; ++i)")
                lines.append(f"        ((volatile uint8_t *)(out+4))[i]=(uint8_t)({expr[name]});")
            else:
                lines.append(f"    out[{i}]=(uint16_t)({expr[name]});")
        return "\n".join(lines + [f"    return (uint16_t)({expr['a']});", "}", ""])


def register_summary(rule, ops):
    if rule.m8:
        if ops == (("REP","imm8",32), ("LDA","immm",255), ("STA","absl",0x2126),
                   ("STA","absl",0x2128), ("RTL","imp",0)):
            return dict(a="255", x="x", y="y", p="p&65", e0="255", e1="0", e2="255", e3="0")
        return None
    if (rule.index == "x" and len(rule.words) == 4 and len(ops) == 5
            and ops[:-1] == tuple(("STZ", "absx", addr) for addr, indexed in rule.words if indexed)
            and ops[-1] == ("RTL","imp",0)):
        return dict(a="a", x="x", y="y", p="p", w0="0", w1="0", w2="0", w3="0")
    if (rule.index == "a" and len(rule.words) == 1 and ops == (
            ("TAX","imp",0), ("SEP","imm8",32), ("LDA","immm",255),
            ("STA","absx",rule.words[0][0]), ("REP","imm8",32), ("RTL","imp",0))):
        return dict(a="a|255", x="a", y="y", p="(p&65)|128", w0="w0|255")
    if (rule.index == "a*4" and len(rule.words) == 2 and ops == (
            ("REP","imm8",49), ("LDY","immx",0), ("ASL","imp",0), ("ASL","imp",0),
            ("TAX","imp",0), ("LDA","absx",rule.words[0][0]), ("AND","immm",255),
            ("BNE","rel8",8), ("LDA","absx",rule.words[1][0]), ("AND","immm",255),
            ("BEQ","rel8",3), ("LDY","immx",1), ("TYA","imp",0), ("RTL","imp",0))):
        present = "1 if (w0|w1)&255 else 0"
        return dict(a=present, x="a*4", y=present, p="(p&64)|(0 if (w0|w1)&255 else 2)",
                    w0="w0", w1="w1")
    if ops == (("SEP","imm8",32), ("STZ","abs",31), ("LDA","immm",128),
               ("STA","absl",0x2126), ("DEC","imp",0), ("STA","absl",0x2127),
               ("REP","imm8",32), ("RTL","imp",0)):
        return dict(a="(a&65280)|127", x="x", y="y", p="p&65", w0="w0&65280", e0="128", e1="127")
    if ops == (("REP","imm8",48), ("LDA","dp",14), ("STA","abs",133),
               ("LDA","dp",16), ("STA","abs",135), ("LDA","abs",101),
               ("STA","abs",139), ("LDA","immm",1), ("STA","abs",137),
               ("LDA","immm",32768), ("ORA","abs",123), ("STA","abs",123), ("RTL","imp",0)):
        return dict(a="w7|32768", x="x", y="y", p="(p&65)|128", w0="w0", w1="w0",
                    w2="w2", w3="w2", w4="w4", w5="w4", w6="1", w7="w7|32768")
    if len(rule.words) == 4 and len(rule.effects) == 2:
        screen, tiles, h, v = (pos for pos, _ in rule.words)
        port, base = (pos for _, pos in rule.effects)
        if ops == (("PHP","imp",0), ("SEP","imm8",32), ("REP","imm8",16), ("AND","immm",3),
                   ("STA","abs",screen), ("REP","imm8",32), ("TXA","imp",0), ("XBA","imp",0),
                   ("SEP","imm8",32), ("AND","immm",252), ("ORA","abs",screen), ("STA","abs",screen),
                   ("STA","absl",port), ("LDA","abs",tiles), ("AND","immm",15), ("STA","abs",tiles),
                   ("REP","imm8",32), ("STZ","abs",h), ("STZ","abs",v), ("TYA","imp",0),
                   ("XBA","imp",0), ("SEP","imm8",32), ("AND","immm",240), ("ORA","abs",tiles),
                   ("STA","abs",tiles), ("STA","absl",base), ("PLP","imp",0), ("RTL","imp",0)):
            e0, e1 = "(a&3)|((x>>8)&252)", "(w1&15)|((y>>8)&240)"
            return dict(a="((y&255)<<8)|"+e1, x="x", y="y", p="p",
                        w0="(w0&65280)|"+e0, w1="(w1&65280)|"+e1,
                        w2="0", w3="0", e0=e0, e1=e1)
    return None


@dataclass(frozen=True)
class ListRule(Rule):
    """One bounded iteration, with all other list shapes rejected before writes."""
    preconditions = ("Negative head (empty), or head 0..31 and negative next word. "
                     "Indexed slots use offset zero when empty. Otherwise reject with $FFFF.")

    def local_answer(self):
        result = dict(a="a", x="x", y="y", p="p", w0="w0", w1="w1", w2="w2")
        if self.instructions[0][1] == "LDX":
            _, op, _, mask = self.instructions[3]
            operator = {"AND": "&", "ORA": "|"}[op]
            result.update(a="a if w0&32768 else w2", x="w0 if w0&32768 else w2",
                          p="(p&65)|128", w1=f"w1 if w0&32768 else w1{operator}{mask}")
        else:
            result.update(a="0 if w0&32768 else (a if a==w1 else 0)",
                          x="x if w0&32768 else w0",
                          y="w0 if (w0&32768)|(a==w1) else w2",
                          p="(p&64)|2|((p&1) if w0&32768 else (a>=w1))")
        return result


def list_rule(address, code):
    if len(code) != 9:
        return None
    head, data, link = (code[i][3] for i in (0, 3, 5))
    if code[0][1] == "LDX":
        data, op, mask = code[2][3], code[3][1], code[3][3]
        if op not in ("AND", "ORA"):
            return None
        expected = ((0,"LDX","abs",head), (3,"BMI","rel8",15), (5,"LDA","absx",data),
                    (8,op,"immm",mask), (11,"STA","absx",data), (14,"LDA","absx",link),
                    (17,"TAX","imp",0), (18,"BPL","rel8",241), (20,"RTL","imp",0))
    else:
        expected = ((0,"LDY","abs",head), (3,"BMI","rel8",11), (5,"TYX","imp",0),
                    (6,"CMP","absx",data), (9,"BEQ","rel8",8), (11,"LDY","absx",link),
                    (14,"BPL","rel8",245), (16,"LDA","immm",0), (19,"RTL","imp",0))
    if tuple((pc-address, op, mode, v) for pc, op, mode, v in code) != expected:
        return None
    # Reserve both bytes at every possible offset; exclude probe stack and shim.
    spans = sorted(((head, head+1), (data, data+32), (link, link+32)))
    if not all(8 <= lo <= hi < 0x1c00 or 0x2000 <= lo <= hi < 65536 for lo, hi in spans):
        return None
    if any(left[1] >= right[0] for left, right in zip(spans, spans[1:])):
        return None
    return ListRule(address, "RTL", False, code, ((head, False), (data, True), (link, True)), index="w0")


@dataclass(frozen=True)
class SelectorRule(Rule):
    @property
    def exit_m8(self):
        return True

    def local_answer(self):
        # REP #31 clears C. Nonzero selectors compare against 1..3;
        # unmatched bytes retain NZ from the final 16-bit compare.
        value, nz = "a&255", "0"
        for i in reversed(range(4)):
            byte = self.instructions[11+3*i][3]
            value = f"{byte} if (a&255)=={i} else {value}"
            nz = f"{(byte&128) | (2 if not byte else 0)} if (a&255)=={i} else {nz}"
        return dict(a=value, x="x", y="y", p=f"(p&64)|((a&255)!=0)|({nz})")


def selector_rule(address, code, m8):
    if len(code) != 23:
        return None
    expected = [(0,"REP","imm8",49), (2,"AND","immm",255), (5,"BEQ","rel8",17)]
    for i in range(1, 4):
        expected.extend([(2+5*i,"CMP","immm",i), (5+5*i,"BEQ","rel8",17+i)])
    expected.append((22,"BRA","rel8",22))
    for i in range(4):
        byte = code[11+3*i][3]
        if not 0 <= byte <= 255:
            return None
        expected.extend([(24+6*i,"SEP","imm8",32), (26+6*i,"LDA","immm",byte)])
        if i < 3:
            expected.append((28+6*i,"BRA","rel8",16-6*i))
    expected.extend([(46,"SEP","imm8",32), (48,"RTL","imp",0)])
    if [(pc-address, op, mode, v) for pc, op, mode, v in code] == expected:
        return SelectorRule(address, "RTL", m8, code)


@dataclass(frozen=True)
class FieldBranch(Rule):
    def prompt(self, diagnostic):
        text = super().prompt(diagnostic)
        if self.index == "a*2":
            text += ("\nPHD saves D. TDC copies D to A and TCD installs the adjusted D. "
                     "PLD restores $1D00 and sets N=Z=0. D+$0E in the frame is w0. "
                     "The word at $0000,X after TAX is w1.")
        if self.index == "x" and self.ret == "RTS":
            text += "\nTXY copies entry X into Y. Both Y-indexed reads therefore use entry X."
        return text

    def sample(self, n, a, x, words):
        arm = n//512
        if self.ret == "RTS":
            a = 0 if arm < 2 else a or 1
            words = tuple((w&65280 if arm&1 else w|1) for w in words)
        elif self.index == "a*2":
            x = (x & ~128) | ((n//256 & 1) << 7)
        elif self.index == "x":
            words = (words[0], (words[1]&~128) | (128 if arm == 0 else 0),
                     (3, 3, 4, 65535)[arm], 0 if arm == 3 else words[3])
        else:
            words = (words[0]&65280 if not arm else words[0]|1, words[1])
        return a, x, words


def field_branch(address, code):
    ops = tuple(row[1:] for row in code)
    if ops == (("REP","imm8",49), ("TXY","imp",0), ("TAX","imp",0), ("BNE","rel8",7),
               ("SEP","imm8",32), ("LDA","absy",0xad5a), ("BRA","rel8",5),
               ("SEP","imm8",32), ("LDA","absy",0xad6a), ("REP","imm8",32),
               ("AND","immm",255), ("RTS","imp",0)):
        return FieldBranch(address, "RTS", False, code, ((0xad5a,True),(0xad6a,True)), index="x")
    if ops == (("REP","imm8",49), ("PHD","imp",0), ("PHA","imp",0), ("TDC","imp",0),
               ("ADC","immm",0xfff0), ("TCD","imp",0), ("PLA","imp",0), ("STA","dp",14),
               ("TXA","imp",0), ("AND","immm",128), ("BEQ","rel8",17), ("LDA","dp",14),
               ("ASL","imp",0), ("CLC","imp",0), ("ADC","immm",0x2e7a), ("TAX","imp",0),
               ("LDA","absx",0), ("ORA","immm",0x4000), ("STA","absx",0), ("PLD","imp",0),
               ("RTL","imp",0)):
        return FieldBranch(address, "RTL", False, code, ((PROBE_D-2,False),(0x2e7a,True)), index="a*2")
    entry = address & 65535
    if ops == (("LDA","abs",0x3fcf), ("AND","immm",255), ("BNE","rel8",3),
               ("JMP","abs",entry+17), ("LDX","immx",32), ("JMP","abs",entry+20),
               ("LDX","immx",0), ("LDA","immm",0), ("STA","dp",46), ("RTL","imp",0)):
        return FieldBranch(address, "RTL", False, code, ((0x3fcf,False),(PROBE_D+46,False)))
    if ops == (("STZ","absx",0x2e7a), ("LDA","abs",0x3251), ("AND","immm",128),
               ("BEQ","rel8",3), ("JMP","abs",entry+34), ("LDA","absx",0xe5e),
               ("CMP","immm",4), ("BCC","rel8",3), ("JMP","abs",entry+34),
               ("LDA","absx",0x2e7a), ("ORA","immm",0x8000), ("STA","absx",0x2e7a),
               ("LDA","abs",0x9840), ("RTL","imp",0)):
        return FieldBranch(address, "RTL", False, code,
                           ((0x2e7a,True),(0x3251,False),(0xe5e,True),(0x9840,False)), index="x")


def recognize(address, code, m8):
    ret = code[-1][1]
    if ret not in ("RTL", "RTS"):
        return None
    special = selector_rule(address, code, m8) or (not m8 and (
        field_branch(address, code) or list_rule(address, code)))
    if special:
        return special
    # Adjacent byte stores alias as word slots. Pack only proven contiguous
    # runs, keeping the untouched high byte of an odd final slot as a guard.
    stores = code[:-1]
    if m8 and stores and all(ins[1:3] == ("STZ", "absx") for ins in stores):
        base = stores[0][3]
        if (8 <= base and base+len(stores)+32 <= 0x1c00 and
                all(v == base+i for i, (_, _, _, v) in enumerate(stores))):
            return Rule(address, ret, True, code,
                        words=tuple((base+i, True) for i in range(0, len(stores), 2)), index="x")
        return None
    if not m8 and len(code) == 8:
        lo, hi, mask, dest = (code[j][3] for j in (1, 3, 4, 2))
        if (0x2000 <= dest < 0xffff and max(lo, hi, mask) <= 255 and
                tuple(ins[1:] for ins in stores) == (
                    ("SEP", "imm8", 32), ("LDA", "immm", lo), ("STA", "abs", dest),
                    ("LDA", "immm", hi), ("ORA", "immm", mask), ("STA", "abs", dest+1),
                    ("REP", "imm8", 32))):
            return Rule(address, ret, False, code, words=((dest, False),))
    if (m8 and ret == "RTS" and code[-1][0] == address+58 and
            tuple((pc-address, op, mode, v) for pc, op, mode, v in code[:7]) == (
                (0, "REP", "imm8", 48), (2, "LDA", "dp", 123), (4, "BEQ", "rel8", 42),
                (6, "AND", "immm", 16384), (9, "BEQ", "rel8", 37),
                (11, "DEC", "dp", 129), (13, "BNE", "rel8", 43))):
        return Rule(address, ret, m8, code[:7]+code[-1:],
                    words=((PROBE_D+123, False), (PROBE_D+129, False)), countdown=True)
    # One structurally proven mixed-width back edge. X starts at zero, the
    # first CPX always enters the body, then INX reaches a nonzero bound.
    if len(code) == 11 and not m8:
        byte, base, count = (code[j][3] for j in (4, 5, 7))
        if (tuple(r[1:] for r in code[:-1]) == (
                ("REP", "imm8", 0x31), ("LDX", "immx", 0), ("BRA", "rel8", 8),
                ("SEP", "imm8", 0x20), ("LDA", "immm", byte), ("STA", "absx", base),
                ("INX", "imp", 0), ("CPX", "immx", count), ("BCC", "rel8", 0xf3),
                ("REP", "imm8", 0x20))
                and code[7][0] == code[3][0]+8 and code[9][0] == code[3][0]+13
                and 0x2000 < base and base+count <= 0xfffe and 0 < count <= 1024 and byte <= 255):
            return Rule(address, ret, m8, code, fill=(base, count, byte))

    words, events = [], []
    entry = m8
    index = "x"
    saved = False
    for j, (pc, op, mode, value) in enumerate(code[:-1]):
        if op == "REP" and value == 0x10:
            continue
        if op in ("SEP", "REP") and value in (0x20, 0x30, 0x31):
            if op == "SEP" and value != 0x20:
                return None
            m8 = op == "SEP"
        elif op == "PHP" and not j:
            saved = True
        elif op == "PLP" and saved:
            m8, saved = entry, False
        elif op == "TAX" and (not j or (j == 1 and code[0][1] == "ASL" and not entry)):
            index = "a" if not j else "a*2"
        elif op == "TAX" and not entry and j == 4 and tuple(ins[1:] for ins in code[:4]) == (
                ("REP", "imm8", 49), ("LDY", "immx", 0), ("ASL", "imp", 0), ("ASL", "imp", 0)):
            index = "a*4"
        elif mode in ("abs", "absx", "dp") and op in (
                "LDA", "ORA", "AND", "STA", "STX", "STY", "STZ", "SBC", "EOR", "ADC", "CMP", "BIT",
                "ASL", "LSR", "ROL", "ROR", "INC", "DEC", "TRB", "TSB", "CPX", "CPY", "LDY"):
            if mode == "dp" and 0 <= value <= 255:
                value += PROBE_D
            elif mode == "dp" or not (8 <= value <= 0x1bdd or 0x2000 <= value <= 0xffde):
                return None
            key = (value, mode == "absx")
            if key not in words:
                # Prove disjointness over the entire admitted index range.
                if any(abs(value-old) <= 1 if idx == key[1] else
                       value <= old+1+31*idx and old <= value+1+31*key[1] for old, idx in words):
                    return None
                words.append(key)
        elif mode == "absl" and op == "STA" and 0x2100 <= value <= 0x2143-int(not m8):
            events.append((pc, value))
            if not m8:
                events.append((pc, value+1))
        elif mode == "rel8" and op in ("BEQ", "BNE", "BCC", "BCS", "BMI", "BPL"):
            target = pc+2+value
            if not 0 < value < 128 or target not in {ins[0] for ins in code[j+1:]}:
                return None
            if any(ins[2] not in ("immm", "imp", "immx", "abs", "absx", "dp", "rel8")
                   or ins[1] in ("PHP", "PLP", "TAX")
                   for ins in code[j+1:] if ins[0] < target):
                return None
        elif not ((mode == "immx" and op in ("LDY", "CPX", "CPY"))
                  or (mode == "immm" and op in ("LDA", "AND", "ORA", "EOR", "SBC", "BIT", "CMP", "ADC"))
                  or (mode == "imp" and op in ("ASL", "XBA", "TXA", "TYA", "SEC", "DEC", "INC",
                                                "CLC", "LSR", "ROL", "ROR", "CLV"))):
            return None
    if saved or m8 or not (words or events):
        return None
    if not any(indexed for _, indexed in words):
        index = ""
    return Rule(address, ret, entry, code, tuple(words), tuple(events), index)


@dataclass(frozen=True)
class ComposedRule(Rule):
    """Local-only probe. The recipe identifies trusted regenerated code, never supplies it."""
    sites: tuple = ()
    exit_m8: bool = False
    digest: str = ""
    body: str = field(default="", repr=False)

    def local_answer(self):
        return {"composition": self.digest}

    def render(self, answer):
        if json.loads(answer) != self.local_answer() or not self.body:
            raise ValueError("stale or invalid composition")
        return self.body

    def negative(self, answer):
        # Corrupt the caller's returned A, not the nested helper or source.
        code = self.render(answer)
        name = f"rule_{self.start:06x}"
        return (code.replace(self.signature, "static "+self.signature.replace(name, name+"_control"))
                + self.signature + "\n{\n    return "+name+"_control(first, second, third, out) ^ 65535u;\n}\n")


@dataclass(frozen=True)
class RecordRule(ComposedRule):
    layout: record_contracts.Layout = None

    def negative(self, answer):
        # Corrupt the successful result only; invalid inputs must still reject atomically.
        return self.render(answer).replace("out[0]=", "out[0]=65535u ^ ")


@dataclass(frozen=True)
class StrideRule(ComposedRule):
    layout: stride_contracts.Stride = None

    def negative(self, answer):
        # Flip the returned carry only after all guards have succeeded.
        return self.render(answer).replace("\n    return ", "\n    out[2] ^= 1u; return ")


@dataclass(frozen=True)
class WindowRule(ComposedRule):
    layout: window_calls.Plan = None

    def negative(self, answer):
        code = self.render(answer)
        helpers, signature, caller = code.partition(self.signature)
        if not signature or "return a;" not in caller:
            raise ValueError("no window return to corrupt")
        return helpers+signature+caller.replace("return a;", "return a^65535u;")


@dataclass(frozen=True)
class DualWindowRule(WindowRule):
    """Both incoming accumulator widths, normalized before the first read."""


@dataclass(frozen=True)
class DualIndexRule(WindowRule):
    """Both index widths, with REP normalizing X and Y at entry."""


@dataclass(frozen=True)
class PortPlan(window_calls.Plan):
    @property
    def columns(self):
        if self.kind == "color_ports":
            return tuple((base,10,0,10,1) for base in (0xc0aff1,0xc0affc,0xc0b006,0xc0b010))
        return ()

    def sample(self, n, a, x, inputs):
        if self.kind == "color_ports":
            return n//16, x, inputs
        row = n//16
        cursor, command = divmod(row, 256)
        return (a&0xff00)|command, x, ((inputs[0]&0xff00)|cursor, *inputs[1:])

    def invalid(self):
        if self.kind == "color_ports":
            yield 10, 0, (0,)
        else:
            yield 1, 0, (8,0,0,0,0,0)


def port_rule(calls, address, size):
    if calls.contracts[address] != {("JSL",False,False)}:
        raise UnsupportedLeaf("port entry")
    if address == 0xc0afcd:
        plan = PortPlan("color_ports",(0x1a,),False,False,160,((0,9),))
        ops = [("TAX","imp",0), ("SEP","imm8",32)]
        for col, dest in zip(plan.columns, (0x1a,0x1b,0x2130,0x2131)):
            ops.extend([("LDA","abslx",col[0]), ("STA","abs" if dest<256 else "absl",dest)])
        ops.extend([("REP","imm8",32), ("RTL","imp",0)])
        body = """
{
    if (first>9u) return 65535u;
    (void)second;
    const uint8_t *t=(const uint8_t*)(out+4)+first;
    uint16_t a=t[30];
    out[0]=first; out[1]=third;
    out[2]=(out[2]&65u)|(a&128u)|(!a<<1);
    out[3]=t[0]|(t[10]<<8);
    out[24]=t[20]; out[25]=a;
    return a;
}
"""
    else:
        plan = PortPlan("command_ring",(0xca,0x1ac2,0x1ac4,0x1ac6,0x1ac8,0x1aca),
                        False,False,8*256*16,())
        ops = [("SEP","imm8",48), ("CMP","immm",0), ("BEQ","rel8",27),
               ("LDX","abs",0xca), ("ORA","abs",0x1aca), ("STA","absx",0x1ac2),
               ("TXA","imp",0), ("INC","imp",0), ("AND","immm",7), ("STA","abs",0xca),
               ("LDA","immm",128), ("EOR","abs",0x1aca), ("STA","abs",0x1aca),
               ("REP","imm8",48), ("RTL","imp",0), ("SEP","imm8",32),
               ("LDA","immm",87), ("STA","absl",0x2143), ("REP","imm8",48), ("RTL","imp",0)]
        body = """
{
    uint16_t x=second&255u, a=87;
    if (first&255u) {
        x=out[3]&255u;
        if (x>7u) return 65535u;
        ((uint8_t*)(out+4))[x]=first|out[8];
        out[3]=(out[3]&65280u)|((x+1)&7u);
        out[8]^=128u; a=out[8]&255u;
    } else out[9]=87;
    out[0]=x; out[1]=third&255u;
    out[2]=(out[2]&64u)|1u|(a&128u)|(!a<<1);
    a|=first&65280u;
    return a;
}
"""
    code,end = queue_contracts.path(calls,address,ops)
    if end != address+size:
        raise UnsupportedLeaf("port extent")
    effects = tuple((pc,v) for pc,op,mode,v in code if (op,mode)==("STA","absl"))
    rule = WindowRule(address,"RTL",False,tuple(code),tuple((v,False) for v in plan.slots),
                      effects,layout=plan)
    body = rule.signature+body
    return replace(rule,digest=sha256(body.encode()).hexdigest(),body=body)


def sprite_rule(calls, address, size, edges):
    plan, code, sites = sprite_contracts.recognize(calls,address,size,edges)
    cls = {sprite_contracts.CLEAR:DualWindowRule,
           sprite_contracts.PUBLISH:DualIndexRule}.get(address,WindowRule)
    rule = cls(address, code[-1][1], False, code, tuple((v,False) for v in plan.slots),
               sites=sites, layout=plan)
    body = sprite_contracts.emit(address,rule.signature)
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def open_rule(calls,address,size,edges):
    plan, code, sites = record_open.recognize(calls,address,size,edges)
    rule = WindowRule(address, "RTS", False, code, tuple((v,False) for v in plan.slots),
                      sites=sites, layout=plan)
    body = record_open.emit(plan,rule.signature)
    return replace(rule,digest=sha256(body.encode()).hexdigest(),body=body)


def stream_rule(calls,address,size,edges):
    plan, code = stream_contracts.recognize(calls,address,size,edges)
    rule = WindowRule(address, "RTL", False, code, tuple((v,False) for v in plan.slots),layout=plan)
    body = stream_contracts.emit(rule.signature)
    return replace(rule,digest=sha256(body.encode()).hexdigest(),body=body)


def shift_rule(calls, address):
    if calls.contracts[address] != {("JSL",False,True), ("JSL",True,True)}:
        raise UnsupportedLeaf("shift entry widths")
    if (address-1)>>16 != (address+3)>>16 or 0x813e <= address & 65535 < 0x8171:
        raise UnsupportedLeaf("shift bank")
    shift = calls.insns.get(address-1-BASE)
    if not shift or shift.mnem not in ("ASL","LSR"):
        raise UnsupportedLeaf("unknown shift")
    code, _ = queue_contracts.path(calls,address-1,[
        (shift.mnem,"imp",0), ("DEY","imp",0), ("BPL","rel8",252), ("RTL","imp",0)],x8=True)
    plan = window_calls.Plan("shift_x8", (), False, False, 4096, ())
    rule = DualWindowRule(address, "RTL", False, tuple(code), layout=plan)
    # Y is eight bits. The high byte of the host argument carries only
    # the entry accumulator-width tag, never a simulated status register.
    operation = ("c=a&1u; a=(a&~mask)|((a&mask)>>1);" if shift.mnem == "LSR" else
                 "c=((a&mask)>(mask>>1)); a=(a&~mask)|((a<<1)&mask);")
    body = rule.signature+"""
{
    uint16_t a=first, y=third&255u, c=out[2]&1u;
    uint16_t mask=(third&256u) ? 255u : 65535u;
    if (second>255u || third>511u) return 65535u;
    while ((y=(y-1u)&255u)<128u) {
        """+operation+"""
    }
    out[0]=second; out[1]=y; out[2]=128u|(out[2]&64u)|c;
    return a;
}
"""
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def action_rule(calls, address, edges):
    """Prove the indexed short-call ABI without inventing a direct JSR site."""
    if address >> 16 != 0xc0 or calls.contracts.get(address) or len(edges) != 1:
        raise UnsupportedLeaf("action root")
    action_contracts.dispatch(calls,address)
    child, = edges
    if child >> 16 != address >> 16:
        raise UnsupportedLeaf("action child bank")
    code, _ = queue_contracts.path(calls, address, [
        ("LDX","dp",136), ("JSR","abs",child & 65535), ("RTS","imp",0)])
    target = calls.scan(child)
    helper = window_calls.decode(calls.image, target)
    if (not target.bare or target.ret != "RTS" or target.entry_m != (16,) or len(helper) != 5
            or any(helper[i][1:3] != ("LDA","immm") for i in (0,2))
            or helper[1][1:] != ("STA","absx",0x107a) or helper[3][1:] != ("STA","absx",0x10b6)):
        raise UnsupportedLeaf("action stores")
    slots = (*range(0x107a,0x10f2,2), PROBE_D+136)
    plan = window_calls.Plan("action", slots, False, False, 30*16, ())
    rule = WindowRule(address, "RTS", False, tuple(code), tuple((v,False) for v in slots),
                      sites=((address+2,child),), layout=plan)
    lo, bank = helper[0][3], helper[2][3]
    body = rule.signature+f"""
{{
    (void)first; (void)second;
    uint16_t x=out[63], a={bank};
    if (x>=60u || (x&1u)) return 65535u;
    out[3+x/2]={lo}; out[33+x/2]=a;
    out[0]=x; out[1]=third; out[2]=(out[2]&65u)|((a>>8)&128u)|(!a<<1);
    return a;
}}
"""
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def strlen_rule(calls, address):
    leaf = calls.scan(address)
    code = window_calls.decode(calls.image, leaf)
    if not window_calls.is_strlen(leaf, code):
        raise UnsupportedLeaf("X8 string loop")
    slots = (PROBE_D+14, PROBE_D+16, *range(0x3000,0x3100,2))
    plan = window_calls.Plan("strlen", slots, False, False, 256*16, ())
    rule = WindowRule(address, "RTL", False, tuple(code), tuple((v,False) for v in slots), layout=plan)
    body = rule.signature+"""
{
    (void)first; (void)third;
    if (out[3]!=0x3000u || (out[4]&255u)!=126u) return 65535u;
    const uint8_t *bytes=(const uint8_t*)(out+5);
    uint16_t a=0;
    while (a<256u && bytes[a]) ++a;
    if (a==256u) return 65535u;
    out[0]=second&255u; out[1]=a; out[2]=(out[2]&65u)|(!a<<1);
    return a;
}
"""
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def window_rule(calls, address, size, edges):
    fragments = None
    try:
        leaf = calls.scan(address, index_gates=True)
        if leaf.end != address+size or len(leaf.exits) != 1:
            raise UnsupportedLeaf("window extent")
    except UnsupportedLeaf:
        leaf, fragments = calls.fragments(address,size,edges)
    sites = tuple(sorted(calls.edges[address].items()))
    if {target for _, target in sites} != set(edges):
        raise UnsupportedLeaf("window extent or ABI")
    if size == 7 and leaf.entry_m == (16,) and leaf.ret == "RTL" and len(sites) == 1:
        target = sites[0][1]
        code, _ = queue_contracts.path(calls, address, [
            ("REP","imm8",49), ("JSL","absl",target), ("RTL","imp",0)])
        child = calls.scan(target)
        if child.ret != "RTL" or child.entry_m != (16,) or len(child.exits) != 1:
            raise UnsupportedLeaf("forwarded window ABI")
        queue_contracts.path(calls, target, [("REP","imm8",49)])
        layout, short, body = window_calls.compile_window(calls, child)
        if short or layout.kind not in ("move", "scroll", "erase_current"):
            raise UnsupportedLeaf("forwarded window layout")
        body = body.replace(f"rule_{target:06x}", f"rule_{address:06x}")
        return WindowRule(address, leaf.ret, False, tuple(code),
                          tuple((v, False) for v in layout.slots), sites=sites, layout=layout,
                          digest=sha256(body.encode()).hexdigest(), body=body)
    if fragments is None and not sites and size in (18,30):
        plan, effects, body = poll_contracts.vblank_wait(calls, leaf)
        return DualWindowRule(address, leaf.ret, False, tuple(window_calls.decode(calls.image, leaf)),
                              tuple((v,False) for v in plan.slots), effects, layout=plan,
                              digest=sha256(body.encode()).hexdigest(), body=body)
    if fragments is None and size in (14, 53) and leaf.bare and leaf.ret == "RTL":
        layout, short, body = poll_contracts.compile_poll(calls, leaf)
    else:
        layout, short, body = window_calls.compile_window(calls, leaf, fragments=fragments)
    m8 = layout.kind == "repeat"
    dual = leaf.entry_m == (8, 16) and (not leaf.bare or layout.kind == "poll")
    if (not dual and leaf.entry_m != ((8,) if m8 else (16,))) or (
            not sites and layout.kind not in ("recording", "word_fill", "word_copy", "divide",
                                              "reserve", "flag_read", "tile_mask", "unflag",
                                              "record_run", "character_run")):
        raise UnsupportedLeaf("window caller width or missing dependency")
    cls = DualWindowRule if dual else WindowRule
    return cls(address, leaf.ret, m8, tuple(fragments or window_calls.decode(calls.image, leaf, index_gates=True)),
                      tuple((v, False) for v in layout.slots), sites=sites, layout=layout,
                      exit_m8=short, digest=sha256(body.encode()).hexdigest(), body=body)


def queue_rule(calls, address, size, edges):
    plan, code, sites = queue_contracts.recognize(calls, address, size, edges)
    rule = WindowRule(address, code[-1][1], size in (45,48), code,
                      tuple((v, False) for v in plan.slots), sites=sites, layout=plan)
    body = queue_contracts.emit(plan, rule.signature)
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def remainder_rule(calls, address, edges):
    """A backward BRA shares an earlier routine's RTL, not the intervening bytes."""
    if calls.contracts[address] != {("JSL",False,False)} or len(edges) != 1:
        raise UnsupportedLeaf("remainder entry")
    target = edges[0]
    prefix, end = queue_contracts.path(calls, address, [
        ("JSL","absl",target), ("BRA","rel8",0xe5)])
    tail = end-27
    if tail >> 16 != address >> 16 or tail & 65535 < 0x8170:
        raise UnsupportedLeaf("remainder tail bank or shim")
    suffix, _ = queue_contracts.path(calls, tail, [
        ("LDA","dp",10), ("STA","dp",6), ("LDA","dp",12), ("STA","dp",8), ("RTL","imp",0)])
    child = calls.scan(target)
    if child.entry_m != (16,) or child.ret != "RTL" or not child.bare or len(child.exits) != 1:
        raise UnsupportedLeaf("division entry")
    plan, short, body = window_calls.compile_window(calls, child, private=True)
    if short or plan.kind != "divide" or calls.edges[target]:
        raise UnsupportedLeaf("division contract")
    plan = replace(plan, kind="remainder")
    rule = WindowRule(address, "RTL", False, tuple(prefix+suffix),
                      tuple((v, False) for v in plan.slots), sites=((address,target),), layout=plan)
    lo, hi, rem, high = (3+plan.slots.index(PROBE_D+v) for v in (6,8,10,12))
    body += rule.signature+f"""
{{
    uint16_t h[{len(plan.slots)+3}];
    for (unsigned i=0; i<{len(plan.slots)+3}; ++i) h[i]=out[i];
    rule_{target:06x}(first,second,third,h);
    if (h[2]&256u) return 65535u;
    uint16_t a=h[{high}];
    h[{lo}]=h[{rem}]; h[{hi}]=a;
    h[2]=(h[2]&65u)|((a>>8)&128u)|(!a<<1);
    for (unsigned i=0; i<{len(plan.slots)+3}; ++i) out[i]=h[i];
    return a;
}}
"""
    return replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)


def compose(calls, address, size, edges):
    """Compose bounded record paths or link a straight-line caller to its scalar DAG."""
    leaf = calls.scan(address)
    if (leaf.end != address+size or leaf.entry_m != (16,)
            or len(leaf.exits) != 1 or not edges or set(calls.edges[address].values()) != set(edges)):
        raise UnsupportedLeaf("caller extent or ABI")
    code = scalar_code(calls.image, leaf)
    stride = stride_contracts.recognize(calls, leaf, code)
    if stride:
        body = stride.emit(leaf.signature.replace("leaf_", "rule_"))
        return StrideRule(address, leaf.ret, False, tuple(code),
                          tuple((v, False) for v in stride.slots),
                          sites=tuple(sorted(calls.edges[address].items())), layout=stride,
                          exit_m8=stride.kind == "add",
                          digest=sha256(body.encode()).hexdigest(), body=body)
    if size in (10, 22, 35, 107):
        layout = record_contracts.recognize(calls, leaf, code)
        if layout:
            body = layout.emit(leaf.signature.replace("leaf_", "rule_"))
            return RecordRule(address, leaf.ret, False, tuple(code),
                              tuple((v, False) for v in layout.slots),
                              sites=tuple(sorted(calls.edges[address].items())), layout=layout,
                              digest=sha256(body.encode()).hexdigest(), body=body)
    if not leaf.frameless or size > 64:
        raise UnsupportedLeaf("unsupported caller frame or size")
    slots, children, definitions = set(), {}, {}

    def include(child):
        if child.start in definitions:
            return
        if child.start == address or child.dp_args or child.frame_bytes > 0x100:
            raise UnsupportedLeaf("recursive or external DP callee")
        for nested in child.callees.values():
            include(nested)
        text = calls.compiled[child.start][1]
        if "static const" in text:
            raise UnsupportedLeaf("embedded table")
        definitions[child.start] = "static "+text

    for pc, op, mode, value in code:
        if op in ("JSR", "JSL"):
            target = calls.edges[address][pc]
            child, _, cells = calls.resolve(target, (address,))
            include(child)
            children[target] = child
            slots.update(cells)
        elif op == "SIGNED_BYTE_CALL":
            # scalar_code proves the constant index and full helper byte pattern.
            helper = calls.scan(calls.edges[address][pc])
            if helper.end-helper.start != 16 or helper.entry_m != (16,) or helper.ret != "RTL":
                raise UnsupportedLeaf("inconsistent indexed helper")
            slots.add(value)
        elif mode in ("abs", "dp") and op in ("LDA", "LDY", "LDX", "STA", "STX", "STY", "STZ",
                                              "ADC", "SBC", "AND", "ORA", "EOR", "CMP"):
            if mode == "abs" and not (8 <= value < 0x1bff or 0x2000 <= value < 0xffff):
                raise UnsupportedLeaf("reserved scalar")
            slots.add(value if mode == "abs" else PROBE_D+value)
        elif (mode not in ("imp", "immm", "immx", "imm8") or
              op not in ("LDA", "LDX", "LDY", "ADC", "SBC", "CLC", "SEC", "TAX", "TXA",
                         "TYA", "TAY", "NOP", "AND", "ORA", "EOR", "DEC", "INC", "REP",
                         "SEP", leaf.ret)):
            raise UnsupportedLeaf("unsupported caller operation")
    if len(slots) > 32 or any(v+1 in slots for v in slots):
        raise UnsupportedLeaf("overlapping or excessive composition slots")
    ordered = tuple(sorted(slots))
    reads = {v: f"out[{i}]" for i, v in enumerate(ordered, 3)}
    leaf = replace(leaf, reads=reads, writes={v: ref+" = {value};" for v, ref in reads.items()},
                   callees=children)
    short = bool(calls.insns[leaf.end-1-BASE].m)
    caller = lower(calls.image, leaf, probe_dp=PROBE_D, probe_exit_m8=short)
    caller = caller.replace(f"leaf_{address:06x}", f"rule_{address:06x}")
    body = ("".join(definitions.values())+caller).replace("leaf_", f"nested_{address:06x}_")
    return ComposedRule(address, leaf.ret, False, tuple(code), tuple((v, False) for v in ordered),
                        sites=tuple(sorted(calls.edges[address].items())), exit_m8=short,
                        digest=sha256(body.encode()).hexdigest(), body=body)


def cell_rule(calls, size, edges):
    rule = WindowRule(cell_contracts.CELLS, "RTL", False, (), ())
    code, sites, plan, body = cell_contracts.compile_cells(calls, size, edges, rule.signature)
    return replace(rule, instructions=code, sites=sites, layout=plan,
                   words=tuple((v, False) for v in plan.slots),
                   digest=sha256(body.encode()).hexdigest(), body=body)


def discover(image, graph, rows, rejected=None):
    calls = CallGraph(image, graph.insns)
    for address, size, _, edges, _, status, _ in rows:
        if status not in ("untested", "needs framework"):
            continue
        if address in (cell_contracts.CELLS, spawn_contracts.SPAWN):
            try:
                if address == cell_contracts.CELLS:
                    yield cell_rule(calls, size, json.loads(edges))
                    continue
                cells = cell_rule(calls, 230, (cell_contracts.MULTIPLY, cell_contracts.RESERVE,
                                               cell_contracts.COPY))
                alloc = window_rule(calls, spawn_contracts.RECORDS, 120, [])
                rule = WindowRule(address, "RTL", False, (), ())
                code, sites, plan, body = spawn_contracts.compile_spawn(
                    calls, size, json.loads(edges), rule.signature, cells, alloc)
                yield replace(rule, instructions=code, sites=sites, layout=plan,
                              words=tuple((v, False) for v in plan.slots),
                              digest=sha256(body.encode()).hexdigest(), body=body)
            except UnsupportedLeaf:
                if rejected is not None:
                    rejected[address] = "nested calls"
            continue
        if address in terrain_contracts.ENTRIES or address in actor_alloc.ENTRIES:
            module = actor_alloc if address in actor_alloc.ENTRIES else terrain_contracts
            try:
                leaf, code, plan, body = module.compile_tree(calls, address, size, json.loads(edges))
                yield WindowRule(address, leaf.ret, False, code, tuple((v, False) for v in plan.slots),
                                 sites=tuple(sorted(calls.edges[address].items())), layout=plan,
                                 digest=sha256(body.encode()).hexdigest(), body=body)
            except UnsupportedLeaf:
                if rejected is not None:
                    rejected[address] = "nested calls" if edges != "[]" else "unsupported leaf"
            continue
        if address in math_contracts.KINDS:
            try:
                plan, code, sites, effects = math_contracts.recognize(calls, address, size, json.loads(edges))
                byte = address in (math_contracts.DIVIDE, math_contracts.REMAINDER)
                rule = WindowRule(address, code[-1][1], byte, code, tuple((v, False) for v in plan.slots),
                                  effects, sites=sites, layout=plan, exit_m8=byte)
                body = math_contracts.emit(plan, rule.signature)
                yield replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)
            except UnsupportedLeaf:
                if rejected is not None:
                    rejected[address] = "nested calls" if edges != "[]" else "X8 entry"
            continue
        if address in field_contracts.BODIES or address in actor_lists.ENTRIES or address in action_returns.FRAGMENTS:
            module = (action_returns if address in action_returns.FRAGMENTS else
                      actor_lists if address in actor_lists.ENTRIES else field_contracts)
            try:
                plan, code, sites = module.recognize(calls, address, size, json.loads(edges))
                rule = WindowRule(address, code[-1][1], False, code,
                                  tuple((v, False) for v in plan.slots), sites=sites, layout=plan)
                body = module.emit(plan, rule.signature, calls)
                yield replace(rule, digest=sha256(body.encode()).hexdigest(), body=body)
            except UnsupportedLeaf:
                if rejected is not None:
                    rejected[address] = "nested calls" if edges != "[]" else "unsupported leaf"
            continue
        if address in palette_contracts.SPANS:
            try:
                plan,code,sites = palette_contracts.recognize(calls,address,size,json.loads(edges))
                rule = WindowRule(address,code[-1][1],False,code,tuple((v,False) for v in plan.slots),
                                  sites=sites,layout=plan)
                body = palette_contracts.emit(plan,rule.signature)
                yield replace(rule,digest=sha256(body.encode()).hexdigest(),body=body)
                continue
            except UnsupportedLeaf:
                if rejected is not None:
                    rejected[address] = "nested calls"
                continue
        if size and address in (action_contracts.POP, action_contracts.INSERT, action_contracts.ACTION):
            try:
                plan,code,sites = action_contracts.recognize(calls,address,size,json.loads(edges))
                rule = WindowRule(address,"RTS",False,code,tuple((v,False) for v in plan.slots),
                                  sites=sites,layout=plan)
                body = action_contracts.emit(plan,rule.signature)
                yield replace(rule,digest=sha256(body.encode()).hexdigest(),body=body)
                continue
            except UnsupportedLeaf:
                pass
        if address in (0xc0abe0,0xc0afcd) and edges == "[]":
            try:
                yield port_rule(calls,address,size)
                continue
            except UnsupportedLeaf:
                pass
        if address in record_open.DIGESTS:
            try:
                yield open_rule(calls,address,size,json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if address == stream_contracts.START:
            try:
                yield stream_rule(calls,address,size,json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if address in sprite_contracts.SPANS:
            try:
                yield sprite_rule(calls,address,size,json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if size == 5 and edges == "[]":
            try:
                yield shift_rule(calls,address)
                continue
            except UnsupportedLeaf:
                pass
        if size == 6 and edges != "[]" and not calls.contracts.get(address):
            try:
                yield action_rule(calls, address, json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if size == 13 and edges == "[]":
            try:
                yield strlen_rule(calls, address)
                continue
            except UnsupportedLeaf:
                pass
        if size == 15 and edges != "[]":
            try:
                yield remainder_rule(calls, address, json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if size in (24,45,48,127):
            try:
                yield queue_rule(calls, address, size, json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if edges != "[]" and size and (size <= 68 or size == 107) and len(calls.contracts[address]) == 1:
            try:
                yield compose(calls, address, size, json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if (size and size <= 448 and (edges != "[]" or size in (18,25,27,30,38,47,53,61,64,67,103,120,123))
                and len(calls.contracts[address]) in (1, 2)):
            try:
                yield window_rule(calls, address, size, json.loads(edges))
                continue
            except UnsupportedLeaf:
                pass
        if not size or size > 64 or edges != "[]" or len(calls.contracts[address]) != 1:
            if rejected is not None:
                rejected[address] = ("incomplete CFG" if not size else "nested calls" if edges != "[]"
                                     else "ambiguous or missing caller" if len(calls.contracts[address]) != 1
                                     else "over 64 bytes")
            continue
        kind, m8, x8 = next(iter(calls.contracts[address]))
        if x8 or address >> 16 != (address+size-1) >> 16:
            if rejected is not None:
                rejected[address] = "X8 entry" if x8 else "bank crossing"
            continue
        offset = address-BASE
        code = []
        while offset < address-BASE+size and offset in graph.insns:
            ins = graph.insns[offset]
            if ins.x or ins.size <= 0:
                break
            code.append((offset+BASE, ins.mnem, ins.mode, ins.operand or 0))
            offset += ins.size
        if (offset != address-BASE+size or not code or code[-1][1] != ("RTL" if kind == "JSL" else "RTS")
                or address & 65535 < 0x8170 and (address+size-1) & 65535 >= 0x8141):
            if rejected is not None:
                rejected[address] = "decode, width, return or shim conflict"
            continue
        rule = recognize(address, tuple(code), m8)
        if rule:
            yield rule
        elif rejected is not None:
            rejected[address] = "unsupported leaf"


def verify(folder, game, image, rule, code):
    """Independent source call, including ordered hardware writes and full fill span."""
    result = verify_width(folder, game, image, rule, code)
    if not isinstance(rule, (DualWindowRule, DualIndexRule)) or not result[0]:
        return result
    if isinstance(rule, DualIndexRule):
        other = verify_width(folder, game, image, rule, code, entry_x8=True)
    else:
        preserve = rule.layout.kind == "shift_x8"
        other = verify_width(folder, game, image, replace(rule, m8=True, exit_m8=preserve), code)
    if not other[0]:
        return other
    count, digest, links = result[1]
    if other[1] != (count, digest, links):
        raise ProbeError("inconsistent dual-width comparison")
    return True, (count*2, digest, links)


def verify_width(folder, game, image, rule, code, *, entry_x8=False):
    name = f"rule_{rule.start:06x}"
    machine = compile_objects(folder, {name: (rule, code, ())}, {})
    source = folder / "reference.sfc"
    source.write_bytes(image)
    links = []
    if rule.start == 0xc08d92:
        from tools.port.check_sprite_link import SpriteCartridge, STATE, BUILD, MENU_CART, PROBE_CART
        for path, stem in ((MENU_CART, "menu-cart"), (PROBE_CART, "menu-probe")):
            links.append(SpriteCartridge(path, BUILD / f"{stem}.elf"))
    events = []
    edges = (0, 1, 0x7f, 0x80, 0xff, 0x100, 0x7fff, 0x8000, 0xffff, 0x61, 0x62, 0xa55a)
    cases = 128 if rule.fill else 512
    if isinstance(rule, FieldBranch):
        cases = 2048 if rule.index == "x" else 1024
    constants = ()
    instruction_limit = 10000
    return_frames = 3
    bank_zero = None
    nmi_wait = isinstance(rule, WindowRule) and isinstance(rule.layout, poll_contracts.VBlankPlan)
    shift = isinstance(rule, WindowRule) and rule.layout.kind == "shift_x8"
    math_x8 = isinstance(rule, WindowRule) and isinstance(rule.layout, math_contracts.MathPlan) and (
        rule.layout.kind != "scale_pair")
    entry_x8 = entry_x8 or shift or math_x8
    with_sram = isinstance(rule, WindowRule) and rule.layout.uses_sram
    if isinstance(rule, WindowRule):
        cases = rule.layout.cases
        constants = rule.layout.constants(image)
        if isinstance(rule.layout, cell_contracts.CellPlan):
            bank_zero = (cell_contracts.WRITER, False)
            instruction_limit = 600000 if rule.layout.kind == "spawn" else 120000
        elif isinstance(rule.layout, poll_contracts.PollPlan):
            bank_zero = (rule.layout.pad_entry, True)
        elif isinstance(rule.layout, queue_contracts.QueuePlan) and rule.sites:
            bank_zero = (rule.sites[0][1], False)
        # Host watchdog includes both private-frame copies. These loops are
        # bounded independently of the watchdog; this is not a timing check.
        if rule.layout.kind in ("palette_bank", "palette_mean", "palette_clear"):
            instruction_limit = 32000
        if rule.layout.kind in ("actor_group", "character_run", "record_run", "record_blit"):
            instruction_limit = 100000
        if rule.layout.kind in ("equip_update", "party_inventory", "select", "replace", "move") or (
                rule.layout.kind in ("cap", "party") and rule.ret == "RTL" and len(rule.instructions) <= 24):
            instruction_limit = 100000
        if rule.layout.kind in ("tile_release", "terrain"):
            instruction_limit = 32000
        if rule.layout.kind in ("scroll", "erase_current", "color_ticks"):
            instruction_limit = 240000
        if isinstance(rule.layout, sprite_contracts.SpritePlan):
            instruction_limit = 40000
        if isinstance(rule.layout, stream_contracts.StreamPlan):
            instruction_limit = 160000
            return_frames = 8
        if isinstance(rule.layout, record_open.RecordPlan):
            instruction_limit = 60000
            return_frames = 12
        if with_sram:
            instruction_limit = 400000  # Up to 1,328 iterations of a byte sum.
        if rule.layout.kind in ("gradient", "blend"):
            # 96 colors, including three signed divisions per gradient row.
            # Only return-state probes; no frame alignment or timing claims.
            instruction_limit = 800000
            return_frames = 16
        if rule.layout.kind in ("scale_palette", "palette_steps"):
            # Whole 256-color loops; not a claim about linked frame timing.
            instruction_limit = 800000
            return_frames = 48
        for a, x, frame in rule.layout.invalid():
            words = frame+((0x5aa5,)*4096 if with_sram else ())+constants+((0xbeef,)*len(rule.effects))
            if rule.layout.kind == "save_init" and a == 0:
                # Fail after computing a valid record address and staging
                # the clear. A bad header must not erase even one byte.
                words = words[:-len(constants)]+(0xffff,)*len(constants)
            if native_result(machine, name, a, x, 5, words, PROBE_D, 0xc3,
                             instruction_limit=instruction_limit) != (65535, PROBE_D, 0xbeef, 0xc3, *words):
                raise ProbeError(f"{game} {name}: window guard failed")
    if isinstance(rule, StrideRule):
        cases = rule.layout.cases
        for a, x, words in rule.layout.invalid():
            if native_result(machine, name, a, x, 5, words, PROBE_D, 0xc3) != (65535, PROBE_D, 0xbeef, 0xc3, *words):
                raise ProbeError(f"{game} {name}: stride guard failed")
    if isinstance(rule, RecordRule):
        cases = 1040 if rule.layout.guarded or rule.layout.kind == "chain" else 1024
        for a, words in rule.layout.invalid():
            if native_result(machine, name, a, 4, 5, words, PROBE_D, 0xc3) != (65535, PROBE_D, 0xbeef, 0xc3, *words):
                raise ProbeError(f"{game} {name}: record guard failed")
    if isinstance(rule, ListRule):
        cases = 2048
        for head, link in ((32, 65535), (32767, 65535), (0, 0), (31, 31)):
            words = (head, 123, link)
            if native_result(machine, name, 3, 4, 5, words, PROBE_D, 0xc3) != (65535, PROBE_D, 0xbeef, 0xc3, *words):
                raise ProbeError(f"{game} {name}: list guard failed {words}")
    if rule.countdown:
        for words in ((0, 2), (0x8000, 0), (0x4000, 1)):
            if native_result(machine, name, 3, 4, 5, words, PROBE_D, 0xc3) != (65535, PROBE_D, 0xbeef, 0xc3, *words):
                raise ProbeError(f"{game} {name}: countdown guard failed {words}")
    rng = random.Random(rule.start)
    with source_calls(game, rule.start, rule.ret, set_flags=True, entry_m8=rule.m8,
                      rebuilt=source, writes=events,
                      low_page=isinstance(rule, WindowRule) and 0 in rule.layout.slots,
                      bank_zero=bank_zero, with_sram=with_sram, nmi_wait=nmi_wait,
                      entry_x8=entry_x8, exit_x8=shift or math_x8, repeat_entry=shift,
                      watch_divider=math_x8 and rule.m8) as context:
        ram, invoke = context[:2]
        for n in range(cases):
            a = edges[n] if n < len(edges) else (n*197+0x5100) & 65535
            x, y = rng.randrange(65536), rng.randrange(65536)
            p = (n & 3) | ((n & 12) << 4)
            if isinstance(rule, SelectorRule):
                a = (a & 0xff00) | (n & 255)
            if isinstance(rule, ListRule):
                head = 0xffff if n < 512 else (n // 16) % 32
                offset = head if head < 32 else 0
            elif rule.index == "x":
                x = (n // 16) % (rule.index_limit + 1)
                offset = x
            elif rule.index:
                a = (n // 16) % (rule.index_limit + 1)
                offset = {"a": a, "a*2": a*2, "a*4": a*4}[rule.index]
            else:
                offset = 0
            locations = [base+idx*offset for base, idx in rule.words]
            if rule.fill:
                base, length, _ = rule.fill
                locations = list(range(base-2, base+length+2, 2))
            inputs = tuple(rng.randrange(65536) for _ in locations)
            if isinstance(rule, FieldBranch):
                a, x, inputs = rule.sample(n, a, x, inputs)
            if isinstance(rule, (StrideRule, WindowRule)):
                a, x, inputs = rule.layout.sample(n, a, x, inputs)
            if isinstance(rule, WindowRule) and rule.layout.kind == "search":
                y = n//16 % 64
            if isinstance(rule, WindowRule) and rule.layout.kind == "palette_steps":
                y = 0x3000
            if isinstance(rule, WindowRule) and isinstance(rule.layout, actor_lists.ListPlan):
                y = 2*((n//16) % actor_lists.ACTION_COUNT)
            if isinstance(rule, WindowRule) and rule.layout.kind == "collision":
                y = n//16 % field_contracts.COUNT
            if isinstance(rule, WindowRule) and rule.layout.kind == "spawn":
                y = rule.layout.selector(n)
            if isinstance(rule, WindowRule) and rule.layout.kind == "terrain":
                if rule.start in (terrain_contracts.FACING, terrain_contracts.PAIR):
                    y = n//16 % terrain_contracts.ACTORS
                elif rule.start == terrain_contracts.BOX:
                    y = n//16 % terrain_contracts.SHAPES
            if isinstance(rule, WindowRule) and rule.layout.kind == "fade" and n < cases//2:
                y = 0
            if isinstance(rule, WindowRule) and isinstance(rule.layout, action_contracts.ActionPlan):
                if rule.layout.kind != "action_pop":
                    y = n//16 % 13
            if isinstance(rule, WindowRule) and rule.layout.kind == "sprite_emit":
                y = (0, 32, 224, 240, 65535)[n%5]
            if entry_x8:
                x &= 255
                y = n//16 if shift or math_x8 else y&255
            if isinstance(rule, RecordRule):
                a, inputs = rule.layout.sample(n, a, inputs)
            if isinstance(rule, ListRule):
                inputs = (head, a if 512 <= n < 1024 else inputs[1], inputs[2] | 32768)
            if rule.countdown:
                timer = edges[n] if n < len(edges) else inputs[1]
                inputs = (inputs[0] | 0x4000, timer if timer != 1 else 2)
            for addr, value in zip(locations, inputs):
                ram[addr:addr+2] = value.to_bytes(2, "little")
            if with_sram:
                # Reset the complete private SNES save before each call. In
                # particular, a matching destination cannot hide a write
                # into another record or the unused bytes at the end.
                save = context[2]
                save[:] = rng.randbytes(8192)
                inputs += unpack("<4096H", save)
            visits = a if bank_zero and rule.layout.kind == "delay" else 1
            if bank_zero and isinstance(rule.layout, cell_contracts.CellPlan):
                visits = rule.layout.visits(a, x, inputs)
            if bank_zero and rule.layout.kind == "fade":
                visits = x if (a & 255) < 15 else 0
            if bank_zero and rule.layout.kind == "row_clear":
                visits = int(inputs[rule.layout.slots.index(0x89ca)] != 65535)
            after = invoke(a, x, y, p, visits=visits, return_frames=return_frames)
            effects = rule.effects
            if isinstance(rule, WindowRule) and rule.layout.kind == "command_ring" and a&255:
                effects = ()
            if bool(after["m8"]) != rule.exit_m8 or tuple((pc, addr) for pc, addr, _ in events) != effects:
                raise ProbeError(f"{game} {name}: source contract changed: {after}, events={events}")
            expected = (after["a"], after["x"], after["y"], after["p"] & 0xc3,
                        *(int.from_bytes(ram[pos:pos+2], "little") for pos in locations),
                        *(unpack("<4096H", save) if with_sram else ()),
                        *constants, *(value for _, _, value in events), *((0xbeef,)*(len(rule.effects)-len(events))))
            native_y = y | 256 if shift and rule.m8 else y
            actual = native_result(machine, name, a, x, native_y, inputs+constants+(0xbeef,)*len(rule.effects),
                                   PROBE_D, p, instruction_limit=instruction_limit)
            if actual != expected:
                j = next(k for k, pair in enumerate(zip(expected, actual)) if pair[0] != pair[1])
                return False, (f"{game} {name} case={n} a={a} x={x} y={y} p={p} inputs={inputs[:8]} "
                               f"output[{j}] expected {expected[j]}, got {actual[j]}")
            # Replay the candidate event through both actual adapter links.
            # This is not a caller binding or evidence of pixel publication.
            for link in links:
                byte = actual[-1]
                link.cpu.mem_write(STATE, b"\xa5"*10)
                accepted = link.call("eb_sprite_native_configure", STATE, byte)
                state = bytes(link.cpu.mem_read(STATE, 10))
                if byte in (0x61, 0x62):
                    base = 0x2000 if byte == 0x61 else 0x4000
                    if (accepted != 1 or state[0] != byte or state[2:7] != bytes((0, 1, 0, 2, 0))
                            or state[8:] != base.to_bytes(2, "little")):
                        raise ProbeError(f"{game} {link.digest}: OBJ adapter mismatch {byte}: {state.hex()}")
                elif accepted or state != b"\xa5"*10:
                    raise ProbeError(f"{game} {link.digest}: unsupported OBJ mode {byte} mutated state")
    return True, (cases, machine.digest, [link.digest for link in links])


def verify_with_controls(folder, game, image, rule, code, answer):
    """Require the normal source comparison to pass and a corrupted control to fail."""
    passed, detail = verify(folder, game, image, rule, code)
    if not passed:
        return False, detail
    negative = verify(folder, game, image, rule, rule.negative(answer))
    if negative[0]:
        raise ProbeError(f"{game} rule_{rule.start:06x}: negative control unexpectedly passed: "
                         f"{negative[1]}")
    return True, (*detail, negative[1])


SEEDS = {0xc0841b: dict(a="16384", x="x", y="y", p="(p&65)|(((w1-1)>>8)&128)", w0="w0", w1="w1-1"),
         0xc01a86: dict(a="a|255", x="896", y="y", p="(p&64)|3", fill="255"),
         0xc08d92: dict(a="a", x="x", y="y", p="p", w0="(w0&65280)|(a&255)", e0="a&255")}


def controls(game, image, rules):
    for addr, good in SEEDS.items():
        rule = rules[addr]
        with TemporaryDirectory() as tmp:
            for broken in (False, True):
                answer = good.copy()
                if broken:
                    answer["w1" if rule.countdown else "fill" if rule.fill else "e0"] = "0"
                passed, detail = verify(Path(tmp), game, image, rule, rule.render(json.dumps(answer)))
                if passed == broken:
                    raise ProbeError(f"{game} ${addr:06X} engineering control failed: {detail}")
