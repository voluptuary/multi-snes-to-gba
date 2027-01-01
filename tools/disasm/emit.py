"""Shared Asar instruction formatter for the HiROM emitters."""

from .opcodes import (IMP, IMM_M, IMM_X, IMM8, DP, DPX, DPY, DPIND, DPINDX,
                      DPINDY, DPINDL, DPINDLY, ABS, ABSX, ABSY, ABSL, ABSLX,
                      ABSIND, ABSINDX, ABSINDL, SR, SRIY, REL8, REL16, BLK)


def _h(v, digits):
    return f"${v:0{digits}X}"


class Emitter:
    def fmt_insn(self, ins):
        L = self.labels
        mn = ins.mnem
        mode = ins.mode
        v = ins.operand
        sz = ins.size - 1
        sfx = {1: ".b", 2: ".w", 3: ".l"}.get(sz, "")
        if mode == IMP:
            return mn
        if mode in (IMM_M, IMM_X, IMM8):
            return f"{mn}{sfx} #{_h(v, sz * 2)}"
        if mode == BLK:
            return f"{mn} {_h(v & 0xFF, 2)},{_h(v >> 8, 2)}"
        if mode in (REL8, REL16):
            if ins.target is not None and ins.target in L.by_pc and ins.target in self.t.insns:
                return f"{mn} {L.by_pc[ins.target]}"
            return None  # raw bytes fallback
        dp = {DP: "{}", DPX: "{},x", DPY: "{},y", DPIND: "({})", DPINDX: "({},x)",
              DPINDY: "({}),y", DPINDL: "[{}]", DPINDLY: "[{}],y", SR: "{},s",
              SRIY: "({},s),y"}
        if mode in dp:
            if mn == "PEI":
                return f"PEI ({_h(v, 2)})"
            return f"{mn}{sfx} " + dp[mode].format(_h(v, 2))
        if mode in (ABS, ABSX, ABSY):
            # Both HiROM frontends resolve direct code labels before this
            # fallback. Preserve the encoded operand for mirrors and data.
            arg = _h(v, 4)
            if mn == "PEA":
                return f"PEA {arg}"
            tail = {ABS: "", ABSX: ",x", ABSY: ",y"}[mode]
            return f"{mn}.w {arg}{tail}"
        if mode in (ABSL, ABSLX):
            arg = _h(v, 6)
            tail = ",x" if mode == ABSLX else ""
            if mn in ("JSL", "JML"):
                return f"{mn} {arg}"
            return f"{mn}.l {arg}{tail}"
        if mode == ABSIND:
            return f"{mn} ({_h(v, 4)})"
        if mode == ABSINDX:
            return f"{mn} ({_h(v, 4)},x)"
        if mode == ABSINDL:
            return f"{mn} [{_h(v, 4)}]"
        raise AssertionError(mode)

    def raw(self, pc, n):
        return "db " + ",".join(_h(b, 2) for b in self.rom[pc:pc + n])
