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
        self.sources = {"ebbr": b"one"*0x4000, "ebgsb": b"two"*0x4000}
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
            transfers = {f"${0xc00000+pc:06X}": dict(cases=count,
                         source_sha256=sha256(self.sources[game][pc:pc+size]).hexdigest())
                         for pc, size, count in ((0x8eed, 15, 64), (0x8f15, 13, 68))}
            games[game] = dict(patch_sha256=digest, thumb_sha256=sha256(game.encode()).hexdigest(),
                               reset_projection=dict(entry="$008141", next_call="$C088B1", checkpoints=4, fields=9),
                               transfers=transfers,
                               walk_paths=paths, event_fields=4, automatic={"test": 2},
                               excluded={}, issues=[], directions=1, surfaces=2, objects=3,
                               misses=4, doors=5, resets=6, queue=7, interactions=8, filters=9,
                               destinations=10, gate_cases=11, party=4730, calls={"$C1D08B": growth},
                               linked_growth=dict.fromkeys(links.values(), growth))
        for name in ("field-check", "live-calls", "recompile"):
            self.write(name, games=games, **links)
        saves = {g: dict(patch_sha256=digest, links=dict.fromkeys(links.values(), 129),
                         copies=492, fills=398, lost_masks=dict(zip("01234567", (92, 9, 9, 3, 9, 3, 3, 1))))
                 for g, digest in patches.items()}
        actions = [[0, None], [0, 1], [1, None], [1, 2], [2, None], [2, 0]]
        self.write("save-check", games=saves, **links, replay=dict(
            cartridge=links["standalone"], hold=3, period=60, launches=[dict.fromkeys(patches, actions)]*2,
            retained=sha256(b"retained").hexdigest()))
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

    def test_same_short_transfer_run_on_both_links_cannot_pass(self):
        for name in ("field-check", "recompile"):
            path = self.folder / (name+".json")
            data = json.loads(path.read_bytes())
            data["games"]["ebbr"]["transfers"]["$C08F15"]["cases"] -= 1
            path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, "ebbr transfer coverage"):
            self.check()

    def test_save_restart_must_exercise_every_slot_again(self):
        path = self.folder / "save-check.json"
        data = json.loads(path.read_bytes())
        data["replay"]["launches"][1]["ebbr"][-1] = [1, 2]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, "save replay launches"):
            self.check()

    def test_save_recovery_requires_both_current_links(self):
        path = self.folder / "save-check.json"
        data = json.loads(path.read_bytes())
        data["games"]["ebgsb"]["links"].popitem()
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, "ebgsb save links"):
            self.check()

    def test_missing_reset_checkpoint_on_both_links(self):
        for name in ("field-check", "recompile"):
            path = self.folder / (name+".json")
            data = json.loads(path.read_bytes())
            data["games"]["ebbr"]["reset_projection"]["checkpoints"] = 3
            path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ProbeError, "ebbr reset coverage"):
            self.check()
