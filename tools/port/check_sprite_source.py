"""Trace the first reachable OBSEL update in each verified patched source."""
from hashlib import sha256
import json
from pathlib import Path

from tools.emu.frontend import Emulator
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import ProbeError

EXPECTED = ((0x7e000e, 0xc08d95), (0x002101, 0xc08d98))


def check(game, image):
    source = ROOT / ("build/01 EBBR.sfc" if game == "ebbr" else "build/02 EBGSB.sfc")
    if source.read_bytes() != image:
        raise ProbeError(f"{game}: source watch image differs from verified image")
    emu = Emulator(str(source), render=False)
    events = []
    try:
        for address, _ in EXPECTED:
            emu.watch(address, kind="w")
        for _ in range(2000):
            hit = emu.step()
            if not hit:
                continue
            if any(hit.addr == address and hit.pc == pc for address, pc in EXPECTED):
                regs = emu.regs()
                events.append(dict(address=f"${hit.addr:06X}", pc=f"${hit.pc:06X}",
                                   value=hit.value, a=regs["a"], m8=regs["m8"],
                                   x8=regs["x8"], dbr=regs["db"], pbr=regs["pb"],
                                   vcount=regs["vcount"], frame=hit.frame))
                if len(events) == len(EXPECTED):
                    break
        if len(events) != 2:
            raise ProbeError(f"{game}: expected both watched stores, got {events}")
        wanted = ((0x7e000e, 0xc08d95), (0x002101, 0xc08d98))
        for event, (address, pc) in zip(events, wanted):
            expected = dict(address=f"${address:06X}", pc=f"${pc:06X}",
                            value=0x61, a=0x61, m8=True, x8=False,
                            dbr=0x7e, pbr=0xc0)
            if any(event[key] != value for key, value in expected.items()):
                raise ProbeError(f"{game}: expected {expected}, got {event}")
            if event["vcount"] < 225:
                raise ProbeError(f"{game}: OBSEL write outside NTSC VBlank: {event}")
        if events[0]["frame"] != events[1]["frame"] or events[0]["vcount"] != events[1]["vcount"]:
            raise ProbeError(f"{game}: ordered byte/register stores crossed display checkpoint: {events}")
        return dict(input_sha256=sha256(image).hexdigest(), stores=events,
                    display_checkpoint="NTSC VBlank", status="passed")
    finally:
        emu.close()


def main():
    report = {"status": "running", "games": {}}
    path = ROOT / "build/native/sprite-source-check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    try:
        for game, image in verified_images():
            report["games"][game] = check(game, image)
        report["status"] = "passed"
        return 0
    except Exception as exc:
        report.update(status="failed", error=str(exc))
        raise
    finally:
        path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
