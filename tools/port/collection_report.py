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
    source_images = dict(images)
    report["inputs"] = inputs = {name: sha256(data).hexdigest() for name, data in source_images.items()}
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
    saves = passed("save-check.json")
    replay = saves["replay"]
    require("save replay cartridge", replay["cartridge"], outputs["standalone"])
    require("save replay hold/period", (replay["hold"], replay["period"]), (3, 60))
    actions = [[0, None], [0, 1], [1, None], [1, 2], [2, None], [2, 0]]
    require("save replay launches", replay["launches"], [dict.fromkeys(inputs, actions)]*2)
    report["retained_sram_sha256"] = replay["retained"]
    manifest = sha256((folder / "scene-assets.json").read_bytes()).hexdigest()
    plays = {}
    for name, path in links.items():
        play = plays[name] = passed(path.with_suffix(".fidelity.json").name)
        require(f"{name} manifest", play["manifest_sha256"], manifest)
        require(f"{name} source", play["patch_sha256"], inputs)
        require(f"{name} replay", play["sha256"], outputs[name])
        require(f"{name} field", field[name], outputs[name])
        require(f"{name} live", live[name], outputs[name])
        require(f"{name} saves", saves[name], outputs[name])
    audio = passed("audio-probe.json")
    require("synthetic audio probe", audio["sha256"],
            sha256((folder / "audio-probe.gba").read_bytes()).hexdigest())
    report["synthetic_audio_sha256"] = audio["sha256"]
    for game, digest in inputs.items():
        compiled, tested, observed = (data["games"][game] for data in (compiler, field, live))
        boot = saves["games"][game]
        require(f"{game} save source", boot["patch_sha256"], digest)
        require(f"{game} save links", boot["links"], dict.fromkeys(outputs.values(), 129))
        require(f"{game} save copies/fills", (boot["copies"], boot["fills"]), (492, 398))
        require(f"{game} lost slots", boot["lost_masks"],
                dict(zip("01234567", (92, 9, 9, 3, 9, 3, 3, 1))))
        for name, row in (("compiler", compiled), ("field", tested), ("live", observed)):
            require(f"{game} {name} source", row["patch_sha256"], digest)
        binary = sha256((folder / f"{game}-routines.bin").read_bytes()).hexdigest()
        require(f"{game} compiled Thumb", compiled["thumb_sha256"], binary)
        require(f"{game} live Thumb", observed["thumb_sha256"], binary)
        projection = compiled.get("reset_projection", {})
        require(f"{game} reset projection", tested.get("reset_projection"), projection)
        require(f"{game} reset coverage",
                [projection.get(key) for key in ("entry", "next_call", "checkpoints", "fields")],
                ["$008141", "$C088B1", 4, 9])
        require(f"{game} transfer links", tested.get("transfers"), compiled.get("transfers"))
        counts = {name: row["cases"] for name, row in compiled.get("transfers", {}).items()}
        require(f"{game} transfer coverage", counts, {"$C08EED": 64, "$C08F15": 68})
        for name, row in compiled["transfers"].items():
            pc = int(name[1:], 16) - 0xc00000
            size = 15 if name == "$C08EED" else 13
            require(f"{game} {name} transfer source", row["source_sha256"],
                    sha256(source_images[game][pc:pc+size]).hexdigest())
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
            transfer_cases=counts,
            reset_projection=projection,
            save_startups=boot["links"][outputs["standalone"]],
            save_actions=sum(len(step[game]) for step in replay["launches"]),
            excluded_direct_targets=len(compiled["excluded"].keys()-counts.keys()),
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
