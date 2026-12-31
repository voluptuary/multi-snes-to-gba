"""Generate single-instruction dispatch for indirect paths absent from the trace.

Control transfers use the current program bank, including HiROM mirrors. Data
instructions share arithmetic and addressing semantics with the static compiler.
"""
from tools.disasm.opcodes import OPCODES, operand_size
from tools.disasm.tracer import Insn
from tools.port import gen


def operation(i):
    n, mode = i.mnem, i.mode
    if n in ("BRK", "COP", "WAI", "STP", "SED", "XCE"):
        return "unsupported(c,pc);"
    if n in ("REP", "SEP"):
        op = "|" if n == "SEP" else "&~"
        return f"""v=packp(N,V,Z,CF,c->I,c->mx){op}arg;
            N=v>>7;V=(v>>6)&1;Z=!(v&2);CF=v&1;c->I=(v>>2)&1;
            c->mx=(v>>4)&3;if(c->mx&1){{X&=255;Y&=255;}}"""
    if n in gen.COND or n in ("BRA","BRL","PER"):
        delta = "(int8_t)arg" if i.size==2 else "(s16)arg"
        dest = f"((next+{delta})&65535)"
        if n == "PER":
            return f"push16({dest});"
        action = f"c->pc=bank|{dest};"
        return f"if({gen.COND[n]}){{c->cyc+=6;{action}}}" if n in gen.COND else action
    if n in ("JSR","JSL","JMP","JML"):
        target = {"abs":"bank|arg", "absl":"arg", "absind":"bank|rd16z(arg)",
                  "absindx":"bank|rd16(bank|((arg+X)&65535))", "absindl":"rd24z(arg)"}[mode]
        push = "push8(bank>>16);" if n=="JSL" else ""
        if n in gen.CALL:
            push += "push16((next-1)&65535);"
        return f"c->pc={target};{push}"
    if n=="RTS":
        return "v=pull16();c->pc=bank|((v+1)&65535);"
    if n=="PHK":
        return "push8(bank>>16);"
    if n in ("MVN","MVP"):
        return f"SAVE if(block_move(c,arg,{int(n=='MVN')})) c->pc=pc;return;"
    # Pass a unique integer outside all literal register masks. Immediate
    # operands are truncated by gen.translate, so use a byte-sized marker.
    marker = 173 if mode.startswith("imm") else 123457
    i.operand = marker
    text = gen.translate(i, None)
    if i.size>1 and n!="WDM":
        if str(marker) not in text:
            raise ValueError((n,mode,text))
        text = text.replace(str(marker),"arg")
    return text


def write(path):
    with path.open("w") as out:
        print('''#include "gen.h"
void unsupported(Cpu*,u32);
void interpret(Cpu *c) {
    REGS LOAD
    u32 pc=c->pc,bank=pc&0xff0000,op=mem_read(pc);
    u32 arg=0,next=pc;
    switch ((c->mx<<8)|op) {''',file=out)
        for mx in range(4):
            for opcode,(n,mode) in enumerate(OPCODES):
                m,x=bool(mx&2),bool(mx&1)
                size=1+operand_size(mode,m,x)
                i=Insn(0,0,opcode,n,mode,size,m,x,0)
                print(f"case {mx*256+opcode}: /* {n} {mode} */",file=out)
                for j in range(1,size):
                    print(f"arg|=mem_read(bank|((pc+{j})&65535))<<{8*(j-1)};",file=out)
                print(f"next=bank|((pc+{size})&65535);c->pc=next;c->cyc+={gen.cycles(i)};",
                      operation(i),"break;",file=out)
        print("}\nout: SAVE\n}",file=out)
