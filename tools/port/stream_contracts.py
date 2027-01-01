"""Bounded, native byte-stream expansion over private WRAM fields."""
from dataclasses import dataclass
from hashlib import sha256

from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


START = 0xc41a9e
LENGTH = 300
DIGEST = "205d94347053d6292477a163568f025d117500984bc8138e8b37afefa6150b1d"
SIZES = (1,2,31,32,33,255,256,257,512,768,1024)
SLOTS = (*range(204,212,2), *range(PROBE_D+14,PROBE_D+22,2),
         *range(0x3000,0x3500,2), *range(0x4000,0x4800,2))


def header(kind, length, long=False):
    if length <= 32 and not long and kind < 7:
        return bytes((kind*32+length-1,))
    first = 224+4*kind+((length-1)>>8)
    if first == 255:
        raise ValueError("extended command overlaps terminator")
    return bytes((first,(length-1)&255))


@dataclass(frozen=True)
class StreamPlan(Plan):
    def bind(self, inputs, data):
        w = list(inputs)
        w[4:8] = [0x3000,0x7e,0x4000,0x7e]
        if len(data)>1280:
            raise ValueError("stream overflow")
        for i,value in enumerate(data):
            j = 8+i//2
            shift = 8*(i&1)
            w[j] = (w[j]&~(255<<shift)) | value<<shift
        return tuple(w)

    def sample(self,n,a,x,inputs):
        row = n//16
        if row == 0:
            return a,x,self.bind(inputs,b"\xff")
        kind = (row-1)%8
        length = SIZES[(row-1)//8 % len(SIZES)]
        if kind == 7:
            length = min(length,768)
        prefix = b""
        if kind >= 4:
            # Exercise forward overlap, bit reversal and decrementing
            # offsets. The prefix is always produced by earlier commands.
            prefix = header(3,1024)+bytes((n&255,))
            source = 1023 if kind == 6 else (1023-n%7)
            payload = source.to_bytes(2,"big")
        else:
            payload = bytes((n+i*17)&255 for i in range((length,1,2,1)[kind]))
        cmd = header(kind,length,row>8*len(SIZES))
        return a,x,self.bind(inputs,prefix+cmd+payload+b"\xff")

    def invalid(self):
        w = [0x5aa5]*len(self.slots)
        yield 0,0,tuple(w)
        for data in (b"\x20\x01\x80\x00\x01\xff", b"\x20\x01\xc1\x00\x00\xff",
                     header(2,1024)+b"\x01\x02\x20\x55\xff",
                     header(0,1024)+bytes(1024)+header(0,1024)):
            yield 0,0,self.bind(w,data)


def recognize(calls, address, size, edges):
    if (address != START or size != LENGTH or edges
            or calls.contracts[address] != {("JSL",False,False)}):
        raise UnsupportedLeaf("stream entry")
    start = address-0xc00000
    if sha256(calls.image[start:start+size]).hexdigest()!=DIGEST:
        raise UnsupportedLeaf("stream instructions")
    code = []
    pc = start
    while pc < start+size:
        ins = calls.insns.get(pc)
        if not ins or ins.size<=0 or calls.image[pc]!=ins.op:
            raise UnsupportedLeaf("stream boundary")
        code.append((pc+0xc00000,ins.mnem,ins.mode,ins.operand or 0))
        pc += ins.size
    if pc != start+size:
        raise UnsupportedLeaf("stream extent")
    return StreamPlan("expand",SLOTS,False,False,16*(1+16*len(SIZES)),()),tuple(code)


def emit(signature):
    return signature+"""
{
    (void)first; (void)second; (void)third;
    uint16_t *w=out+3;
    if (w[4]!=0x3000 || (w[5]&255)!=126 || w[6]!=0x4000 || (w[7]&255)!=126)
        return 65535u;
    const uint8_t *src=(const uint8_t*)(w+8);
    uint8_t *dst=(uint8_t*)(w+648), data[2048];
    uint16_t y=0, x=0, a=w[5], count=w[2]>>8, tag=w[3]>>8;
    count|=(w[3]&255)<<8;
    while (y<1280 && src[y]!=255) {
        uint16_t cmd=src[y++], op=cmd>>5;
        count=(cmd&31)+1;
        if (op==7) {
            if (y>=1280) return 65535u;
            op=(cmd>>2)&7; count=((cmd&3)<<8)+src[y++]+1;
        }
        uint16_t bytes=(op==2 ? count*2 : count);
        uint16_t take=(!op ? count : (op==2 || op>=4 ? 2 : 1));
        if (y+take>=1280 || x+bytes>2048) return 65535u;
        if (op>=4) {
            uint16_t pos=(src[y]<<8)|src[y+1];
            if (pos>=x || (op==6 && count>pos+1)) return 65535u;
            a=0x4000+pos;
            tag=op==5 ? 0 : op<<5;
            for (uint16_t i=0;i<count;++i) {
                uint8_t v=data[op==6 ? pos-i : pos+i];
                if (op==5) {
                    v=((v&85)<<1)|((v&170)>>1);
                    v=((v&51)<<2)|((v&204)>>2);
                    v=(v<<4)|(v>>4);
                }
                data[x++]=v;
            }
            count=0;
        } else {
            if (op==2) a=src[y]|(src[y+1]<<8);
            for (uint16_t i=0;i<bytes;++i)
                data[x++]=!op ? src[y+i] : op==2 ? src[y+(i&1)] : src[y]+(op==3 ? i : 0);
            if (!op) count=0;
        }
        y+=take;
    }
    if (y>=1280) return 65535u;
    for (uint16_t i=0;i<x;++i) dst[i]=data[i];
    w[0]=w[4]; w[1]=(w[5]&255)|(w[6]<<8);
    w[2]=(w[6]>>8)|(count<<8); w[3]=(count>>8)|(tag<<8);
    a|=255; out[0]=0x4000+x; out[1]=y; out[2]&=65u;
    return a;
}
"""
