#!/usr/bin/env python3
from __future__ import annotations

from hashlib import sha256
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = ROOT / "HANDOFF.md"
ALLOWED_AGENTS = {"deepseek", "flint", "iceman"}
PROMPT = "Finish your tasks."
DEFAULT_TIMEOUT = 1800


def _field(text: str, name: str) -> str | None:
    match = re.search(r"^\*\*" + re.escape(name) + r":\*\*\s*(.+?)\s*$", text, re.MULTILINE)
    return match.group(1) if match else None


def read_handoff(path: Path = HANDOFF) -> tuple[str | None, str | None]:
    text = path.read_text(encoding="utf-8")
    return _field(text, "Status"), _field(text, "Target Agent")


def dispatch_command(agent: str) -> list[str]:
    return ["opencode", "run", "--agent", agent, PROMPT]


def run_handoff(path: Path = HANDOFF, timeout: int = DEFAULT_TIMEOUT,
                runner=subprocess.run) -> int:
    status, agent = read_handoff(path)
    if status != "PENDING":
        print(f"handoff idle: status={status!r}")
        return 1
    if agent not in ALLOWED_AGENTS:
        print(f"handoff refused: target agent={agent!r}")
        return 1
    claims = path.parent / "build/handoffs"
    claims.mkdir(parents=True, exist_ok=True)
    claim = claims / sha256(path.read_bytes()).hexdigest()
    try:
        claim.touch(exist_ok=False)
    except FileExistsError:
        return 1
    command = dispatch_command(agent)
    try:
        result = runner(command, cwd=ROOT, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"handoff timeout: agent={agent} timeout={timeout}s")
        return 124
    if result.returncode != 0:
        return result.returncode if isinstance(result.returncode, int) else 1
    for gate in (["git", "diff", "--check", "HEAD"], ["make"], ["make", "-C", "port", "contracts"],
                 [sys.executable, "-m", "unittest", "discover", "-s", "tools/port", "-t", "."],
                 ["make", "collection-check"]):
        result = runner(gate, cwd=ROOT, timeout=timeout)
        if result.returncode:
            return result.returncode
    return 0


def main(argv: list[str] | None = None) -> int:
    _ = argv
    return run_handoff()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
