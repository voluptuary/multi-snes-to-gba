"""Check recorded 65816 entry states without reading cartridge data."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
ENTRY = re.compile(
    r"// SRC: (\$[0-9A-F]{2}:[0-9A-F]{4}) \| ENTRY M=(8|16) X=(8|16)"
    r" \| DBR=(\$[0-9A-F]{2}) PBR=(\$[0-9A-F]{2})"
)


def check(ledger, sources):
    states = set()
    lines = ledger.read_text().splitlines()
    if not lines or lines[0] != "addr\tsym\tM\tX\tDBR\tPBR\tstatus":
        raise ValueError(f"{ledger}: missing contract header")
    for n, row in enumerate(lines[1:], 2):
        if not row or row.startswith("#"):
            continue
        fields = row.split("\t")
        if len(fields) != 7 or not all(s.strip() for s in fields):
            raise ValueError(f"{ledger}:{n}: expected seven populated fields")
        addr, _, m, x, dbr, pbr, status = fields
        text = f"// SRC: {addr} | ENTRY M={m} X={x} | DBR={dbr} PBR={pbr}"
        if not ENTRY.fullmatch(text) or addr[:3] != pbr:
            raise ValueError(f"{ledger}:{n}: invalid entry state or PBR mismatch")
        if status in ("verified", "lifted"):
            states.add(text)

    for path in sources:
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if line.lstrip().startswith("// SRC:") and line.strip() not in states:
                raise ValueError(f"{path}:{n}: malformed or unrecorded SRC contract")


if __name__ == "__main__":
    port = ROOT / "port"
    try:
        check(ROOT / "docs/flag-ledger.tsv", port.rglob("*.[ch]"))
    except ValueError as error:
        sys.exit(str(error))
