"""Bind development coverage to the two verified patches and current links."""
from collections import Counter
from hashlib import sha256
import json

from tools.port.check_live import REQUIRED
from tools.port.menu_probe import BUILD, MENU_CART, PROBE_CART
from tools.port.reset_contracts import verified_images
from tools.port.routine_probe import ProbeError, comparison_report


def require(label, actual, expected):
    if actual != expected:
        raise ProbeError(f"{label}: expected {expected}, got {actual}")


def summarize(report, folder, images, links):
    report["scope"] = "development openings and isolated probes"
    report["release_verified"] = False
    report["inputs"] = inputs = {name: sha256(data).hexdigest() for name, data in images}
    require("source titles", sorted(inputs), ["ebbr", "ebgsb"])
    report["outputs"] = outputs = {name: sha256(path.read_bytes()).hexdigest()
                                   for name, path in links.items()}
    require("native links", sorted(outputs), ["probe", "standalone"])
    require("distinct cartridge hashes", len(set(outputs.values())), 2)

    def passed(name):
        data = json.loads((folder / name).read_bytes())
        require(name, data.get("status"), "passed")
        return data

    compiler = passed("recompile.json")
    field = passed("field-check.json")
    live = passed("live-calls.json")
    manifest = sha256((folder / "scene-assets.json").read_bytes()).hexdigest()
    plays = {}
    for name, path in links.items():
        play = plays[name] = passed(path.with_suffix(".fidelity.json").name)
        require(f"{name} manifest", play["manifest_sha256"], manifest)
        require(f"{name} source", play["patch_sha256"], inputs)
        require(f"{name} replay", play["sha256"], outputs[name])
        require(f"{name} field", field[name], outputs[name])
        require(f"{name} live", live[name], outputs[name])
    audio = passed("audio-probe.json")
    require("synthetic audio probe", audio["sha256"],
            sha256((folder / "audio-probe.gba").read_bytes()).hexdigest())
    report["synthetic_audio_sha256"] = audio["sha256"]
    for game, digest in inputs.items():
        compiled, tested, observed = (data["games"][game] for data in (compiler, field, live))
        for name, row in (("compiler", compiled), ("field", tested), ("live", observed)):
            require(f"{game} {name} source", row["patch_sha256"], digest)
        binary = sha256((folder / f"{game}-routines.bin").read_bytes()).hexdigest()
        require(f"{game} compiled Thumb", compiled["thumb_sha256"], binary)
        require(f"{game} live Thumb", observed["thumb_sha256"], binary)
        for category in ("directions", "surfaces", "objects", "misses", "doors", "resets",
                         "queue", "interactions", "filters", "destinations", "gate_cases", "party"):
            require(f"{game} {category}", tested[category], compiled[category])
        growth = REQUIRED[game][0xc1d08b]
        require(f"{game} source growth", observed["calls"]["$C1D08B"], growth)
        require(f"{game} linked growth", observed.get("linked_growth"),
                {digest: growth for digest in outputs.values()})
        movement = observed["walk_paths"]
        video = plays["standalone"]["walk_video"][game]
        require(f"{game} walk routes", video["routes"], movement["routes"])
        require(f"{game} walk fields", video["fields"], movement["fields"])
        require(f"{game} walk coverage", len(video["routes"]), 64)
        require(f"{game} walk duration", video["fields"], 64*18)
        frames = Counter((r["scene"], r["tick"]) for r in plays["standalone"]["frames"]
                         if r["game"] == game and r["scene"].startswith("walk/"))
        for route, segments in video["routes"].items():
            for tick in range(sum(n for n, _ in segments)):
                require(f"{game} {route}+{tick} comparisons", frames.pop(("walk/"+route, tick), 0), 1)
        require(f"{game} unexpected walk frames", len(frames), 0)
        summary = report["games"][game] = dict(
            automatic_routines=len(compiled["automatic"]),
            automatic_cases=sum(compiled["automatic"].values()),
            excluded_direct_targets=len(compiled["excluded"]),
            disassembly_issues=len(compiled["issues"]),
            destinations=tested["destinations"], gate_cases=tested["gate_cases"], party=tested["party"],
            growth_per_link=growth,
            walk_routes=len(video["routes"]), walk_fields=video["fields"],
            event_fields=observed["event_fields"], comparisons={})
        for name, play in plays.items():
            events = sum(r["fields"] for r in play["event_checks"] if r["game"] == game)
            require(f"{game} {name} event fields", events, observed["event_fields"])
            summary["comparisons"][name] = play["coverage"][game]["comparisons"]


if __name__ == "__main__":
    with comparison_report(BUILD / "collection-check.json") as report:
        summarize(report, BUILD, verified_images(), dict(standalone=MENU_CART, probe=PROBE_CART))
    print("Development reports agree with both patches, Thumb probes and cartridge links")
