from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.collection_report import summarize
from tools.port.routine_probe import ProbeError


class ReportTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.sources = {"ebbr": b"one", "ebgsb": b"two"}
        self.links = {name: self.folder / (name+".gba") for name in ("standalone", "probe")}
        for name, path in self.links.items():
            path.write_bytes(name.encode())
        links = {name: sha256(path.read_bytes()).hexdigest() for name, path in self.links.items()}
        patches = {name: sha256(data).hexdigest() for name, data in self.sources.items()}
        (self.folder / "scene-assets.json").write_bytes(b"{}")
        (self.folder / "audio-probe.gba").write_bytes(b"pcm")
        self.write("audio-probe", sha256=sha256(b"pcm").hexdigest())
        paths = dict(fields=1152, routes={str(i): [[18, "up"]] for i in range(64)})
        games = {}
        for game, digest in patches.items():
            (self.folder / (game+"-routines.bin")).write_bytes(game.encode())
            growth = 164 if game == "ebbr" else 80
            games[game] = dict(patch_sha256=digest, thumb_sha256=sha256(game.encode()).hexdigest(),
                               walk_paths=paths, event_fields=4, automatic={"test": 2},
                               excluded={}, issues=[], directions=1, surfaces=2, objects=3,
                               misses=4, doors=5, resets=6, queue=7, interactions=8, filters=9,
                               destinations=10, gate_cases=11, party=4730, calls={"$C1D08B": growth},
                               linked_growth=dict.fromkeys(links.values(), growth))
        for name in ("field-check", "live-calls", "recompile"):
            self.write(name, games=games, **links)
        for name in self.links:
            self.write(name+".fidelity", sha256=links[name], patch_sha256=patches,
                       manifest_sha256=sha256(b"{}").hexdigest(),
                       coverage={g: dict(comparisons=1152) for g in games},
                       event_checks=[dict(game=g, fields=4) for g in games],
                       walk_video={g: paths for g in games},
                       frames=[dict(game=g, scene="walk/"+route, tick=tick)
                               for g in games for route in paths["routes"] for tick in range(18)])

    def write(self, name, **data):
        (self.folder / (name+".json")).write_text(json.dumps(dict(status="passed", **data)))

    def check(self):
        report = {"games": {}}
        summarize(report, self.folder, self.sources.items(), self.links)
        return report

    def test_changed_link_fails_even_with_passing_reports(self):
        self.assertFalse(self.check()["release_verified"])
        self.links["probe"].write_bytes(b"other")
        with self.assertRaisesRegex(ProbeError, "probe replay"):
            self.check()

    def test_missing_frame_cannot_be_replaced_by_duplicate(self):
        path = self.folder / "standalone.fidelity.json"
        data = json.loads(path.read_bytes())
        data["frames"][0] = data["frames"][1]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, r"ebbr 0\+0 comparisons"):
            self.check()

    def test_wrong_routine_binary_and_incomplete_run(self):
        (self.folder / "ebbr-routines.bin").write_bytes(b"wrong")
        with self.assertRaisesRegex(ProbeError, "ebbr compiled Thumb"):
            self.check()
        (self.folder / "field-check.json").write_text('{"status":"running"}')
        with self.assertRaisesRegex(ProbeError, "field-check.json"):
            self.check()

    def test_growth_must_match_both_current_links(self):
        path = self.folder / "live-calls.json"
        data = json.loads(path.read_bytes())
        data["games"]["ebgsb"]["linked_growth"].popitem()
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, "ebgsb linked growth"):
            self.check()
