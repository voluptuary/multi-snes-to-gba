"""65C816 translation helpers for the collection prototype."""

import collections

RET = ("RTS", "RTL", "RTI")
STOP = RET + ("BRA", "BRL", "JMP", "JML", "STP")
CALL = ("JSR", "JSL")
COND = {"BEQ": "!Z", "BNE": "Z", "BCC": "!CF", "BCS": "CF",
        "BPL": "!N", "BMI": "N", "BVC": "!V", "BVS": "V"}
XY = ("LDX", "LDY", "STX", "STY", "CPX", "CPY", "INX", "INY", "DEX", "DEY",
      "PHX", "PHY", "PLX", "PLY", "TAX", "TAY", "TXY", "TYX", "TSX")
RMW = ("INC", "DEC", "ASL", "LSR", "ROL", "ROR", "TSB", "TRB")
WRITE = ("STA", "STX", "STY", "STZ")
DPMODES = ("dp", "dpx", "dpy", "dpind", "dpindx", "dpindy", "dpindl", "dpindly")


def width(i):
    """Data width of an instruction in bits."""
    return 8 if (i.x if i.mnem in XY else i.m) else 16


def access_speed(i):
    """Master cycles per data byte."""
    if i.mode in ("abs", "absx", "absy", "absl", "abslx"):
        a, bank = i.operand & 0xFFFF, i.operand >> 16
        if (i.mode in ("abs", "absx", "absy") or bank & 0x7F < 0x40) and 0x2000 <= a < 0x6000:
            return 12 if 0x4000 <= a < 0x4200 else 6
    return 8


def cycles(i):
    """Master cycles, without branch-taken and page-crossing extras."""
    n, m, by = i.mnem, i.mode, width(i) // 8
    t = i.size * 8                      # opcode and operand bytes, slow ROM
    if n in COND:
        return t
    if n in ("BRA", "BRL"):
        return t + 6
    if n in ("JMP", "JML"):
        return t + {"absind": 16, "absindx": 22, "absindl": 24}.get(m, 0)
    if n == "JSR":
        return t + 6 + 16 + (16 if m == "absindx" else 0)
    if n == "JSL":
        return t + 6 + 24
    if n in RET:
        return t + {"RTS": 18 + 16, "RTL": 12 + 24, "RTI": 12 + 32}[n]
    if n in ("PHA", "PHX", "PHY"):
        return t + 6 + 8 * by
    if n in ("PLA", "PLX", "PLY"):
        return t + 12 + 8 * by
    fixed = {"PHB": 14, "PHK": 14, "PHP": 14, "PLB": 20, "PLP": 20, "PHD": 22, "PLD": 28,
             "PEA": 16, "PER": 22, "PEI": 32, "XBA": 12, "SEP": 6, "REP": 6,
             "MVN": -24, "MVP": -24}   # block_move() counts everything
    if n in fixed:
        return t + fixed[n]
    if m.startswith("imm"):
        return t
    if m == "imp":
        return t + 6
    t += by * access_speed(i) * (2 if n in RMW else 1) + (6 if n in RMW else 0)
    t += {"dpx": 6, "dpy": 6, "dpind": 16, "dpindx": 22, "dpindy": 16, "dpindl": 24,
          "dpindly": 24, "sr": 6, "sriy": 28}.get(m, 0)
    if m in ("absx", "absy", "dpindy") and (n in WRITE or n in RMW or not i.x):
        t += 6
    return t

def page_cross(i):
    """Reads through an 8-bit index take 6 cycles more across a page."""
    if not i.x or i.mnem in WRITE or i.mnem in RMW:
        return ""
    if i.mode in ("absx", "absy"):
        return "c->cyc+=(%d+%s>>8)*6;" % (i.operand & 255, i.mode[-1].upper())
    if i.mode == "dpindy":
        return "c->cyc+=(rd8z((D+%d&0xffff))+Y>>8)*6;" % i.operand
    return ""


def address(i):
    o = i.operand
    dp = "(D+%d&0xffff)" % o if o is not None else ""
    return {
        "dp": dp, "dpx": "(D+%s+X&0xffff)" % o, "dpy": "(D+%s+Y&0xffff)" % o,
        "abs": "DB+%s" % o, "absx": "DB+%s+X" % o, "absy": "DB+%s+Y" % o,
        "absl": "%s" % o, "abslx": "%s+X" % o,
        "dpind": "DB+rd16z(%s)" % dp, "dpindx": "DB+rd16z((D+%s+X&0xffff))" % o,
        "dpindy": "DB+rd16z(%s)+Y" % dp, "dpindl": "rd24z(%s)" % dp,
        "dpindly": "rd24z(%s)+Y" % dp, "sr": "(S+%s&0xffff)" % o,
        "sriy": "DB+rd16z((S+%s&0xffff))+Y" % o,
    }.get(i.mode)


def translate(i, jump):
    """C statements for one instruction; jump(pc, back) gives the goto."""
    n, m, o, w = i.mnem, i.mode, i.operand, width(i)
    k, s = (1 << w) - 1, w - 1
    z = "z" if m in DPMODES[:3] or m == "sr" else ""
    acc = "A" if w == 16 else "(A&255)"
    ea = address(i)
    reg = n[2:]

    def nz(e):
        return "Z=(%s)&%d;N=Z>>%d;" % (e, k, s)

    def seta(e):
        return "v=(%s)&%d;" % (e, k) + ("A=v;" if w == 16 else "A=(A&0xff00)|v;") + nz("v")

    val = str(o & k) if m.startswith("imm") else "rd%d%s(%s)" % (w, z, ea) if ea else acc
    if n == "LDA":
        return seta(val)
    if n in ("LDX", "LDY"):
        return "%s=%s;" % (reg, val) + nz(reg)
    if n in WRITE:
        return "wr%d%s(%s,%s);" % (w, z, ea, "0" if reg == "Z" else reg)
    if n in ("AND", "ORA", "EOR"):
        return seta("%s%s%s" % (acc, {"AND": "&", "ORA": "|", "EOR": "^"}[n], val))
    if n in ("ADC", "SBC"):
        return ("q=%s%s;t=%s+q+CF;V=((~(%s^q)&(%s^t))>>%d)&1;CF=t>>%d;"
                % (val, "^%d" % k if n == "SBC" else "", acc, acc, acc, s, w)) + seta("t")
    if n in ("CMP", "CPX", "CPY"):
        return "t=%s-%s;CF=!(t>>31);" % (acc if n == "CMP" else reg, val) + nz("t")
    if n == "BIT":
        flags = "" if m.startswith("imm") else "N=(v>>%d)&1;V=(v>>%d)&1;" % (s, s - 1)
        return "v=%s;Z=%s&v;" % (val, acc) + flags
    if n in ("TSB", "TRB"):
        new = "q|%s" % acc if n == "TSB" else "q&~%s" % acc
        return "e=%s;q=rd%d%s(e);Z=q&%s;wr%d%s(e,%s);" % (ea, w, z, acc, w, z, new)
    if n in RMW:
        new = {"INC": "q+1", "DEC": "q-1", "ASL": "q<<1", "LSR": "q>>1",
               "ROL": "(q<<1)|CF", "ROR": "(q>>1)|(CF<<%d)" % s}[n]
        carry = {"ASL": "CF=q>>%d;" % s, "ROL": "CF=q>>%d;" % s,
                 "LSR": "CF=q&1;", "ROR": "CF=q&1;"}.get(n, "")
        if ea:
            return ("e=%s;q=rd%d%s(e);v=(%s)&%d;%swr%d%s(e,v);"
                    % (ea, w, z, new, k, carry, w, z)) + nz("v")
        return "q=%s;v=(%s)&%d;%s" % (acc, new, k, carry) + \
            ("A=v;" if w == 16 else "A=(A&0xff00)|v;") + nz("v")
    if n in ("INX", "INY", "DEX", "DEY"):
        return "%s=(%s%s1)&%d;" % (reg, reg, "+" if n[0] == "I" else "-", k) + nz(reg)
    if n in ("TAX", "TAY"):
        return "%s=A&%d;" % (reg, k) + nz(reg)
    if n in ("TXA", "TYA"):
        return seta(n[1])
    if n in ("TXY", "TYX"):
        return "%s=%s;" % (reg, n[1]) + nz(reg)
    if n in ("PHA", "PHX", "PHY"):
        return "push%d(%s);" % (w, reg)
    if n == "PLA":
        return "v=pull%d();" % w + ("A=v;" if w == 16 else "A=(A&0xff00)|v;") + nz("v")
    if n in ("PLX", "PLY"):
        return "%s=pull%d();" % (reg, w) + nz(reg)
    if n in ("SEP", "REP"):
        on = n == "SEP"
        r = "".join("%s=%d;" % (f, v) for b, f, v in
                    ((1, "CF", on), (2, "Z", not on), (0x40, "V", on), (0x80, "N", on)) if o & b)
        if o & 4:
            r += "c->I=%d;c->next=0;" % on
        if o & 0x30:
            r += "c->mx%s;" % ("|=%d" % (o >> 4 & 3) if on else "&=%d" % (~(o >> 4) & 3))
        if on and o & 0x10:
            r += "X&=255;Y&=255;"
        return r or ";"
    simple = {
        "XBA": "A=((A<<8)|(A>>8))&0xffff;Z=A&255;N=Z>>7;",
        "CLC": "CF=0;", "SEC": "CF=1;", "CLV": "V=0;", "NOP": ";", "CLD": ";", "WDM": ";",
        "XCE": "CF=1;",     # only at reset: leaves emulation mode, whose flag goes to C
        "CLI": "c->I=0;c->next=0;", "SEI": "c->I=1;",
        "TCD": "D=A;Z=D;N=D>>15;", "TDC": "A=D;Z=A;N=A>>15;",
        "TCS": "S=A;", "TSC": "A=S;Z=A;N=A>>15;", "TXS": "S=X;", "TSX": "X=S&%d;" % k + nz("X"),
        "PHB": "push8(DB>>16);", "PHK": "push8(%d);" % i.k,
        "PLB": "v=pull8();DB=v<<16;Z=v;N=v>>7;",
        "PHD": "push16(D);", "PLD": "D=pull16();Z=D;N=D>>15;",
        "PHP": "push8(packp(N,V,Z,CF,c->I,c->mx));",
        "PLP": "v=pull8();N=v>>7;V=(v>>6)&1;Z=!(v&2);CF=v&1;c->I=(v>>2)&1;c->mx=(v>>4)&3;"
               "c->next=0;if(v&16){X&=255;Y&=255;}",
    }
    if n in simple:
        return simple[n]
    if n == "PEA":
        return "push16(%d);" % o
    if n == "PER":                      # an address relative to the next instruction
        return "push16(%d);" % (snes(i) + 3 + o & 0xFFFF)
    if n == "PEI":
        return "push16(rd16z(%s));" % address_dp(o)
    if n in ("MVN", "MVP"):
        return "SAVE if(block_move(c,%d,%d)){c->pc=%d;return;} LOAD" % (o, n == "MVN", snes(i))
    if n in COND:
        return "if(%s){c->cyc+=6;%s}" % (COND[n], jump(i.target, i))
    if n in ("BRA", "BRL"):
        return jump(i.target, i)
    if n in ("JMP", "JML"):
        if m in ("abs", "absl"):
            return jump(i.target, i) if i.target is not None else "c->pc=%d;goto out;" % full(o, i)
        ptr = {"absind": "%d|rd16z(%d)" % (i.k << 16, o),
               "absindx": "%d|rd16(%d|(%d+X&0xffff))" % (i.k << 16, i.k << 16, o),
               "absindl": "rd24z(%d)" % o}[m]
        return "c->pc=%s;goto out;" % ptr
    back = (snes(i) + i.size - 1) & 0xFFFF
    if n == "JSR":
        dest = "%d|rd16(%d|(%d+X&0xffff))" % (i.k << 16, i.k << 16, o) if m == "absindx" \
            else "%d" % full(o, i)
        return "c->pc=%s;push16(%d);goto out;" % (dest, back)
    if n == "JSL":
        return "push8(%d);push16(%d);c->pc=%d;goto out;" % (i.k, back, o)
    if n == "RTS":
        return "v=pull16();c->pc=%d|((v+1)&0xffff);goto out;" % (i.k << 16)
    if n == "RTL":
        return "v=pull16();c->pc=((v+1)&0xffff)|(pull8()<<16);goto out;"
    if n == "RTI":
        return "SAVE return_from_interrupt(c);return;"
    raise SystemExit("%06X: no translation for %s %s" % (snes(i), n, m))


def address_dp(o):
    return "(D+%d&0xffff)" % o


def snes(i):
    if hasattr(i, "hirom_addr"):
        return i.hirom_addr
    return i.k << 16 | 0x8000 | i.pc & 0x7FFF


def full(o, i):
    return o if o > 0xFFFF else i.k << 16 | o


M_USERS = set("LDA STA STZ AND ORA EOR ADC SBC CMP BIT PHA PLA TXA TYA".split()) | set(RMW)


def widths_needed(insns):
    """Which width flags (2: A, 1: X/Y) the code from each address on relies on
    before it sets them.  Calls and returns end the search: the main loop
    checks again on the other side."""
    use, kill, back = {}, {}, collections.defaultdict(list)
    for p, i in insns.items():
        use[p] = 1 if i.mnem in XY else 2 if i.mnem in M_USERS else 0
        kill[p] = i.operand >> 4 & 3 if i.mnem in ("SEP", "REP") else 3 if i.mnem == "PLP" else 0
        if i.mnem not in STOP and i.mnem not in CALL:
            back[p + i.size].append(p)
        if i.target is not None and i.mnem not in CALL:
            back[i.target].append(p)
    need = dict(use)
    todo = list(insns)
    while todo:
        p = todo.pop()
        for q in back[p]:
            new = need[q] | need[p] & ~kill[q]
            if new != need[q]:
                need[q] = new
                todo.append(q)
    return need


def flags(i):
    return (2 if i.m else 0) | (1 if i.x else 0)
