from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port import action_contracts
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan

FIND, UNLINK, PUSH, RELEASE = 0xc09cb5, 0xc09c73, 0xc09c8f, 0xc09c99
RESET, REMOVE, STOP = 0xc09da1, 0xc09c3b, 0xc095f2
LOCATE, DETACH, RECYCLE = 0xc09d3e, 0xc09d1f, 0xc09d12
ROUTINES = {
    FIND: ("find_actor", 34, (), "cefd2df025d578d2c96ccd8e28081a43aba25739ed6630403a8827be368145c8"),
    UNLINK: ("unlink_actor", 28, (FIND,), "9caac4e76297a46998fdeb0451df6a1d89b5d61c2084947f275e4e8f6bef8e0c"),
    PUSH: ("push_actor", 10, (), "fa644d957f995df581c8fdae9ccb4f28b441dc1b68a69174e8301d5b0f3fc6c4"),
    RELEASE: ("release_actions", 28, (), "7c9c2d9d6dc5b2baf23e4189155a0f9708b92f272de0c57d2f664a3214ac9486"),
    RESET: ("reset_actor", 13, (), "2e0702326beff3da3d70d47d56e229297d0f351aa954229116a977427a272116"),
    REMOVE: ("remove_actor", 28, (RESET, RELEASE, UNLINK, PUSH), "a10d58ca7ac801d0dd908a489d094341fbda75cea4b05044e552ca7fa520ddb5"),
    STOP: ("stop_actor", 17, (REMOVE,), "c606d3f9b4f524e14933c634dc287141cca3b7fa6b3201d4aab6b27a52a43cf0"),
    LOCATE: ("find_action", 34, (), "e48adde52d69b36f3d39a1f03ab388b5f934f722e97315d457f1218d68948054"),
    DETACH: ("detach_action", 31, (LOCATE,), "f0c9e13f2a44dba2dc3e5a9c85d601b93b8ffd8e8599ae3f612b2e4c60c79369"),
    RECYCLE: ("recycle_action", 13, (DETACH,), "675b581f2e9a6bb6b100af485110ebdbfa6b37f0f4278d5bee1c27f988c39be6"),
}
REMOVE_INDEX = 0xc09c35
ENTRIES = (ROUTINES.keys() - {PUSH, RESET}) | {REMOVE_INDEX}
ACTOR_COUNT, ACTION_COUNT = 30, 70
SLOTS = (PROBE_D-2, PROBE_D+136, PROBE_D+138, 0xa50, 0xa52, 0xa54, 0xa56, 0xa58,
         *range(0xa62, 0xb16, 2), *range(0x107a, 0x10f2, 2),
         *action_contracts.LINKS, *range(0x1372, 0x13fe, 2))


@dataclass(frozen=True)
class ListPlan(Plan):
    def sample(self, n, a, x, inputs):
        row = n//16
        w = list(inputs)
        actor = row % ACTOR_COUNT
        action = row % ACTION_COUNT

        def chain(pos, count, index, length):
            head = (index-length+1) % count
            if length < count and row % 2:
                length += 1
            for j in range(length):
                node = (head+j) % count
                w[self.slots.index(pos+2*node)] = 2*((node+1) % count) if j+1 < length else 65535
            return head*2

        w[1], w[2] = 2*actor, 2*action
        w[3] = chain(0xa9e, ACTOR_COUNT, actor, (1, 2, 8, 30)[(row//30)%4])
        w[6] = 2*actor if row & 1 else 2*((actor+1)%ACTOR_COUNT)
        w[7] = 2*action if row & 2 else 65535
        head = chain(0x125a, ACTION_COUNT, action, (1, 2, 8, 70)[row//70])
        if self.kind not in ("find_action", "detach_action", "recycle_action") and row % 5 == 0:
            head = 65535
        w[self.slots.index(0xada+2*actor)] = head
        w[self.slots.index(0xa62+2*actor)] = 65535 if row%7 == 0 else 0
        if self.kind == "remove_index":
            return actor, x, tuple(w)
        return a, actor*2, tuple(w)

    def invalid(self):
        a, _, words = self.sample(1, 0, 0, [0]*len(self.slots))
        if self.kind == "remove_index":
            yield 30, 0, words
            yield 65535, 0, words
            return
        for bad in (1, 60, 65535):
            w = list(words)
            w[1] = bad
            yield a, bad, tuple(w)
        if self.kind == "stop_actor":
            yield a, 0, (*words[:2], 140, *words[3:])
        if self.kind in ("find_actor", "unlink_actor", "remove_actor", "stop_actor"):
            w = list(words)
            w[3] = 2
            w[self.slots.index(0xa62)] = 1
            w[self.slots.index(0xaa0)] = 2
            yield a, 0, tuple(w)
        if self.kind in ("release_actions", "remove_actor", "stop_actor"):
            w = list(words)
            w[self.slots.index(0xa62)] = 1
            w[self.slots.index(0xada)] = 0
            w[self.slots.index(0x125a)] = 0
            yield a, 0, tuple(w)


def recognize(calls, address, size, edges):
    if address == REMOVE_INDEX:
        from tools.port.queue_contracts import path
        if size != 6 or set(edges) != {REMOVE} or calls.contracts[address] != {("JSL",False,False)}:
            raise UnsupportedLeaf("indexed removal ABI")
        code, _ = path(calls, address, [("ASL","imp",0), ("TAX","imp",0),
                                       ("JSR","abs",REMOVE&65535), ("RTL","imp",0)])
        _, length, children, _ = ROUTINES[REMOVE]
        recognize(calls, REMOVE, length, children)
        return ListPlan("remove_index", SLOTS, False, True, 280*16, ((0,29),)), tuple(code), ((address+2,REMOVE),)
    kind, length, children, digest = ROUTINES[address]
    if address == STOP:
        action_contracts.dispatch(calls, address)
    if (calls.contracts[address] != (set() if address == STOP else {("JSR", False, False)})
            or size != length or set(children) != set(edges)):
        raise UnsupportedLeaf("list entry or dependency")
    offset = address-0xc00000
    if sha256(calls.image[offset:offset+length]).hexdigest() != digest:
        raise UnsupportedLeaf("list body")
    for child in children:
        _, span, targets, _ = ROUTINES[child]
        recognize(calls, child, span, targets)
    pc = offset
    code, sites = [], []
    while pc < offset+length:
        i = calls.insns.get(pc)
        if (not i or i.m or i.x or calls.image[pc] != i.op or OPCODES[i.op] != (i.mnem, i.mode)
                or operand_size(i.mode, i.m, i.x)+1 != i.size
                or int.from_bytes(calls.image[pc+1:pc+i.size], "little") != (i.operand or 0)):
            raise UnsupportedLeaf("list decode")
        code.append((pc+0xc00000, i.mnem, i.mode, i.operand or 0))
        if i.mnem == "JSR":
            if i.target != i.operand:
                raise UnsupportedLeaf("list target")
            sites.append((pc+0xc00000, 0xc00000+i.operand))
        pc += i.size
    if pc != offset+length or code[-1][1] != "RTS" or tuple(t for _,t in sites) != children:
        raise UnsupportedLeaf("list extent")
    return ListPlan(kind, SLOTS, False, True, 280*16, ()), tuple(code), tuple(sites)

def emit(plan, signature, calls):
    if plan.kind == "remove_index":
        # ASL clears C for every valid actor ID. Stage P so a rejected
        # traversal cannot publish even this flag change.
        child = ListPlan("remove_actor", SLOTS, False, True, 0, ())
        sig = "static uint16_t remove_by_offset(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        return emit(child, sig, calls)+signature+"""
{
    (void)second;
    if (first>=30u) return 65535u;
    uint16_t flags=out[2];
    out[2]&=64u;
    uint16_t a=remove_by_offset(2*first,2*first,third,out);
    if (a==65535u) out[2]=flags;
    return a;
}
"""
    slot = plan.slots.index
    modes = [item[0] for item in ROUTINES.values()]
    return signature+f"""
{{
    enum {{ {', '.join(modes)} }};
    const unsigned op={plan.kind};
    uint16_t *w=out+3, *active=w+{slot(0xa62)}, *next=w+{slot(0xa9e)};
    uint16_t *head=w+{slot(0xada)}, *link=w+{slot(0x125a)};
    uint16_t x=op==stop_actor ? w[1] : second, y=third, a=first;
    uint16_t flags=out[2]&65u, nz=a, previous=65535;
    if (x>=60 || (x&1u)) return 65535u;
    unsigned index=x/2;
    if (op==stop_actor && (w[2]>=140 || (w[2]&1u))) return 65535u;
    if (op>=find_action) {{
        if (y>=140 || (y&1u)) return 65535u;
        uint16_t node=head[index];
        for (unsigned i=0; node!=y; ++i) {{
            if (i>=69 || node>=140 || (node&1u)) return 65535u;
            previous=node;
            node=a=link[node/2];
        }}
        w[0]=y;
        if (op==find_action) {{
            x=previous; flags=1; nz=1;
        }} else {{
            a=link[y/2];
            if (previous==65535) head[index]=a;
            else link[previous/2]=a;
            flags=y>=w[7]; nz=y-w[7];
            if (y==w[7]) w[7]=a;
            if (op==recycle_action) {{
                nz=a=w[5]; link[y/2]=a; w[5]=y;
            }}
        }}
    }} else if ((op!=remove_actor && op!=stop_actor) || !(active[index]&32768u)) {{
        uint16_t tail=head[index];
        if (op==release_actions || op==remove_actor || op==stop_actor) {{
            if (!(tail&32768u)) {{
                for (unsigned i=0; ; ++i) {{
                    if (i>=70 || tail>=140 || (tail&1u)) return 65535u;
                    if (link[tail/2]&32768u) break;
                    tail=link[tail/2];
                }}
            }}
        }}
        if (op==find_actor || op==unlink_actor || op==remove_actor || op==stop_actor) {{
            uint16_t actor=w[3];
            for (unsigned i=0; actor!=x; ++i) {{
                if (i>=29 || actor>=60 || (actor&1u)) return 65535u;
                previous=actor;
                actor=a=next[actor/2];
            }}
            w[0]=x;
            flags=1; nz=1;
            if (op==find_actor || op==unlink_actor) y=previous;
            if (op!=find_actor) {{
                a=next[index];
                if (previous==65535) w[3]=a;
                else next[previous/2]=a;
                flags=x>=w[6]; nz=x-w[6];
                if (x==w[6]) w[6]=a;
            }}
        }}
        if (op==remove_actor || op==stop_actor) active[index]=65535;
        if (op==remove_actor || op==stop_actor) {{
            w[{slot(0x107a)}+index]=0x943b;
            w[{slot(0x10b6)}+index]=nz=a=0xc0;
        }}
        if (op==release_actions || op==remove_actor || op==stop_actor) {{
            a=head[index];
            if (!(a&32768u)) {{
                link[tail/2]=w[5]; w[5]=a; a=link[tail/2];
            }}
            nz=op==release_actions && !(head[index]&32768u) ? x : a;
        }}
        if (op==remove_actor || op==stop_actor) {{
            next[index]=nz=a=w[4]; w[4]=x;
        }}
        if (op==remove_actor) nz=a=first;
    }}
    if (op==stop_actor) {{
        x=w[2];
        w[{slot(0x1372)}+x/2]=w[7]=nz=a=65535;
    }}
    out[0]=x; out[1]=y; out[2]=flags|((nz>>8)&128u)|(!nz<<1);
    return a;
}}
"""
