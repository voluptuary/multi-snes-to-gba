"""Branch both host emulators after the continuous cartridge replay passes."""
from ctypes import c_size_t, c_uint8, c_void_p

from tools.port.beginnings_art import AFTER_ROLL, BEDROOM
from tools.port.check_launcher_art import main as replay_cartridge
from tools.port.check_live import ANCHORS
from tools.port.fidelity import Fidelity, picture
from tools.port.menu_art import captures, suggestions
from tools.port.menu_probe import MENU_CART
from tools.port.onett_art import ROOM_SAMPLES, WALK
from tools.port.reset_contracts import verified_images
from tools.port.walk_paths import paths


class WalkFidelity(Fidelity):
    def __init__(self, images):
        super().__init__(MENU_CART, images.items())
        self.starts = {}
        self.report["walk_video"] = {}

    def replay(self, gba, route, advance, preview=()):
        if route in (BEDROOM, WALK):
            if route.game != self.game or self.game in self.starts:
                raise ValueError(f"{self.game}: unexpected walk checkpoint {route.name}")
            gba.gba_state_size.restype = c_size_t
            gba.gba_checkpoint.argtypes = gba.gba_restore.argtypes = (c_void_p, c_size_t)
            size = gba.gba_state_size()
            state = (c_uint8 * size)()
            if not size or not gba.gba_checkpoint(state, size):
                raise ValueError(f"{self.game}: failed to checkpoint mGBA")
            self.starts[self.game] = gba, state, advance
        return super().replay(gba, route, advance, preview)

    def compare_branches(self, emu):
        game = self.game
        gba, state, advance = self.starts[game]
        anchor, expected = ANCHORS[game]
        emu.unwatch()
        emu.watch(anchor)
        for tick in range(expected+1):
            if hit := emu.step("a" if tick == 200 else 0):
                if tick != expected or hit.pc != anchor:
                    raise ValueError(f"{game} review+{tick}: expected ${anchor:06X} at +{expected}")
                break
        else:
            raise ValueError(f"{game}: missing walk anchor ${anchor:06X}")
        emu.unwatch()
        fields = (sum(n for n, _ in AFTER_ROLL.segments) if game == "ebbr" else ROOM_SAMPLES[-1]+1)
        emu.run(fields, 0)
        source = emu.save_state()
        summary = self.report["walk_video"][game] = dict(
            anchor=f"${anchor:06X}", review_tick=expected, idle_fields=fields, fields=0, routes={})
        for route in paths(game):
            if route.name in summary["routes"] or route.game != game:
                raise ValueError(f"{game}: unexpected walk branch {route.name}")
            summary["routes"][route.name] = route.segments
            emu.load_state(source)
            if not gba.gba_restore(state, len(state)):
                raise ValueError(f"{game} {route.name}: failed to restore mGBA")
            for tick, buttons, keys in route.steps():
                emu.step(buttons)
                advance(keys, 1)
                viewport = emu.image().crop((8, 32, 248, 192))
                self.check("walk/"+route.name, tick, picture(gba), viewport, live_source=game)
                summary["fields"] += 1
        if len(summary["routes"]) != 64 or summary["fields"] != 64*18:
            raise ValueError(f"{game}: incomplete generated walk video coverage")
        print(f"{game}: {summary['fields']} generated walk frames matched in mGBA")


def main():
    images = dict(verified_images())
    with WalkFidelity(images) as checks:
        replay_cartridge(checks, images)
        if checks.starts.keys() != images.keys():
            raise ValueError("missing mGBA walk checkpoint")
        for game, image in images.items():
            checks.select(game)
            captures(game, suggestions(game, image), checks.compare_branches)
            if game not in checks.report["walk_video"]:
                raise ValueError(f"{game}: source walk replay did not run")


if __name__ == "__main__":
    main()
