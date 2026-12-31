"""Link a standalone cartridge from the two verified US EarthBound builds."""
import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from os import environ
from pathlib import Path, PurePosixPath
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo

from tools.port.contracts import ROOT
from tools.port.fidelity import FRAME_CACHE

BUILD = ROOT / "build/native"
MENU_CART = BUILD / "The EarthBound Collection - File Menu.gba"
PROBE_CART = BUILD / "menu-probe.gba"

SCENE_GAMES = ("ebbr", "ebgsb")
SCENE_HEADERS = frozenset({"eb_menu_art.h", "eb_intro_art.h", "eb_onett.h"})
SCENE_REQUIRED = frozenset((
    *SCENE_HEADERS,
    "ebbr/intro-timing.txt",
    "ebgsb/onett-palette-ref.bin",
    "ebbr/lamp-events.bin", "ebbr/swirl-events.bin",
    "ebbr/lamp-battle-events.bin", "ebbr/lamp-target-events.bin",
    "ebgsb/door-events.bin", "ebgsb/lit-exit-events.bin",
    "ebbr/beginnings-title-0.png",
    "ebgsb/giygas-title-0.png",
))
SCENE_TITLE_PREFIXES = {"ebbr": "beginnings-title-", "ebgsb": "giygas-title-"}
# Only these converters can be refreshed independently. The menu, titles,
# core, base libraries and the two verified source hashes are shared gates.
OPENING_MODULES = {
    "ebbr": ("port/intro_art", "port/beginnings_art", "port/lamp_battle"),
    "ebgsb": ("port/onett_art",),
}


def canonical_scene_output(name):
    """Return a canonical relative output path, or None for malformed names."""
    if not isinstance(name, str) or not name or "\\" in name:
        return None
    path = PurePosixPath(name)
    if path.is_absolute() or "." in path.parts or ".." in path.parts:
        return None
    if path.as_posix() != name or path.name != path.parts[-1]:
        return None
    if len(path.parts) == 1:
        return path if name in SCENE_HEADERS else None
    if len(path.parts) != 2 or path.parts[0] not in SCENE_GAMES:
        return None
    return path


def valid_scene_outputs(outputs, archive, digest):
    """Require a complete canonical resource set and verify every digest."""
    if not isinstance(outputs, dict) or not SCENE_REQUIRED <= outputs.keys():
        return False
    non_title = {game: False for game in SCENE_GAMES}
    frames = set()
    for name, expected in outputs.items():
        path = canonical_scene_output(name)
        if path is None or not isinstance(expected, str):
            return False
        if len(path.parts) == 2 and path.suffix == ".png":
            game = path.parts[0]
            if not path.name.startswith(SCENE_TITLE_PREFIXES[game]):
                non_title[game] = True
            frames.add(expected)
            continue
        try:
            if digest(BUILD / path) != expected:
                return False
        except OSError:
            return False
    if not all(non_title.values()):
        return False
    try:
        with ZipFile(archive) as cache:
            return (sorted(cache.namelist()) == sorted(frames)
                    and all(sha256(cache.read(key)).hexdigest() == key for key in frames))
    except (OSError, BadZipFile, RuntimeError, ValueError):
        return False


def pack_frames(folder, outputs, fresh, previous):
    """Keep only live, distinct PNG payloads. Never extract old cache members."""
    with (ZipFile(folder / FRAME_CACHE, "w") as packed,
          ZipFile(previous) if previous else nullcontext() as prior):
        seen = set()
        for name, key in outputs.items():
            if not name.endswith(".png") or key in seen:
                continue
            data = (folder / name).read_bytes() if name in fresh else prior.read(key)
            # PNG is already compressed. Fixed timestamps keep repeat builds identical.
            packed.writestr(ZipInfo(key), data)
            seen.add(key)


def remove_loose_frames(outputs):
    """Migrate pre-pack caches only; never glob or remove modified files."""
    if not isinstance(outputs, dict):
        return
    for name, key in outputs.items():
        path = canonical_scene_output(name)
        if path is None or path.suffix != ".png":
            continue
        file = BUILD / path
        if file.parent.is_symlink() or file.is_symlink():
            continue
        if file.is_file() and sha256(file.read_bytes()).hexdigest() == key:
            file.unlink()


def growth_data(image):
    # $D5:EA5B + 3*7, $C3:F2B1, $D5:8F49 + 3*$190 + 4*(level+1).
    level = int.from_bytes(image[0x15f637:0x15f639], "little")
    threshold = 0x158f49 + 3*400 + 4*(level+1)
    return image[0x15ea70:0x15ea77] + image[0x3f2b1:0x3f2b5] + image[threshold:threshold+4]


def prefix_header():
    from tools.port.reset_contracts import verified_images

    images = dict(verified_images())
    def table(name, offset, size):
        rows = ["{" + ",".join(map(str, images[game][offset:offset+size])) + "}"
                for game in ("ebbr", "ebgsb")]
        return f"static const uint8_t {name}[2][{size}] = {{" + ",".join(rows) + "};\n"
    growth = ["{" + ",".join(map(str, growth_data(images[g]))) + "}" for g in ("ebbr", "ebgsb")]
    (BUILD / "eb_menu_prefix.h").write_text(
        table("eb_prefix", 0x2f0591, 20) + table("eb_marker", 0x2f0ba7, 2)
        + table("eb_seed_table", 0x15f5f5, 80)
        + "static const uint8_t eb_growth[2][15] = {" + ",".join(growth) + "};\n")


def package(elf, engine, logo, output):
    symbols = check_output(["arm-none-eabi-nm", elf], text=True).splitlines()
    names = {line.split()[-1] for line in symbols if line.strip()}
    if "08000000 T _start" not in symbols or not {
            "main", "eb_open_game", "eb_menu_keys", "eb_save_startup", "eb_load_slot",
            "eb_party_init", "eb_random_draw", "eb_bounded_roll", "eb_stat_growth",
            "transfer_c08eed", "transfer_c08f15", "eb_reset_seed",
            "eb_intro_prepare", "eb_intro_video", "eb_intro_scroll"} <= names:
        raise ValueError("missing native menu handoff")
    if names & {"opening", "pictures", "probe", "interpret", "mem_read", "apu_run_to", "video_write", "cart_rom", "checkpoints"}:
        raise ValueError("legacy symbols in file menu link")
    if not 192 < len(engine) <= 0x2000000 or engine[0xb2] != 0x96 or len(logo) != 156:
        raise ValueError("invalid GBA link or boot header")
    # No donor program or unused SNES ROM. Only linked native code and
    # converted resources, with a standard GBA header and erased padding.
    rom = bytearray(engine.ljust(1 << (len(engine)-1).bit_length(), b"\xff"))
    rom[4:160] = logo
    rom[160:178] = b"EARTHBOUND  BECE00"
    rom[189] = -(sum(rom[160:189])+25) & 255
    temp = output.with_suffix(".gba.tmp")
    temp.write_bytes(rom)
    temp.replace(output)
    print(output, len(rom), "bytes")


def scene_assets(refresh=False):
    """Cache only host-derived resources, never the native code or test result."""
    from PIL import __version__ as pillow
    from tools.emu.frontend import DEFAULT_CORE
    from tools.port.menu_art import OPENING_HEADERS, menu_header, recapture_opening
    from tools.port.reset_contracts import verified_images

    def digest(path):
        return sha256(path.read_bytes()).hexdigest()

    # Always check the patched images against Asar, even on a cache hit.
    images = dict(verified_images())
    inputs = {game: sha256(image).hexdigest() for game, image in images.items()}
    inputs.update(pillow=pillow, core=digest(Path(environ.get("SNES9X_CORE") or DEFAULT_CORE)))
    converters = [m for modules in OPENING_MODULES.values() for m in modules]
    for module in ("emu/frontend", "port/menu_art", "port/fidelity", "port/event_trace", *converters):
        inputs[module] = digest(ROOT / f"tools/{module}.py")
    manifest = BUILD / "scene-assets.json"
    archive = BUILD / FRAME_CACHE
    opening = None
    loose = None
    if manifest.exists():
        try:
            cached = json.loads(manifest.read_text())
            prior = cached.get("inputs")
            if "frame_cache" not in cached:
                loose = cached.get("outputs")
            if (not refresh and cached.get("frame_cache") == FRAME_CACHE
                    and isinstance(prior, dict) and prior.keys() == inputs.keys()
                    and valid_scene_outputs(cached.get("outputs"), archive, digest)):
                changed = {key for key in inputs if inputs[key] != prior[key]}
                if not changed:
                    print(f"Reusing {len(cached['outputs'])} verified scene resources")
                    return
                for game, modules in OPENING_MODULES.items():
                    if changed.issubset(modules):
                        opening = game
                        break
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # Missing or damaged local cache: regenerate from both patches.

    # Never publish a partially captured set as valid. No stale PNGs from
    # previous runs may be counted as outputs of the current converters.
    with TemporaryDirectory(dir=BUILD) as tmp:
        folder = Path(tmp)
        retained = {}
        if opening:
            def owned(name):
                return (name == OPENING_HEADERS[opening] or
                        (name.startswith(opening+"/") and
                         not Path(name).name.startswith(SCENE_TITLE_PREFIXES[opening])))

            retained = {k: v for k, v in cached["outputs"].items() if not owned(k)}
            recapture_opening(opening, images[opening], folder)
        else:
            menu_header(folder / "eb_menu_art.h")
        fresh = {str(p.relative_to(folder)): digest(p)
                 for p in sorted(folder.rglob("*")) if p.is_file()}
        if opening and not all(owned(name) for name in fresh):
            raise ValueError(f"{opening} converter wrote outside its opening")
        outputs = dict(sorted((retained | fresh).items()))
        def staged_digest(path):
            name = path.relative_to(BUILD).as_posix()
            return digest(folder / name if name in fresh else path)

        pack_frames(folder, outputs, fresh, archive if opening else None)
        if not valid_scene_outputs(outputs, folder / FRAME_CACHE, staged_digest):
            raise ValueError("incomplete scene capture; previous cache left intact")
        manifest.unlink(missing_ok=True)
        for name in fresh:
            if name.endswith(".png"):
                continue  # loose captures die with the staging directory
            (BUILD / name).parent.mkdir(exist_ok=True)
            (folder / name).replace(BUILD / name)
        (folder / FRAME_CACHE).replace(archive)
        stamp = folder / manifest.name
        stamp.write_text(json.dumps(dict(inputs=inputs, outputs=outputs, frame_cache=FRAME_CACHE),
                                    indent=2)+"\n")
        stamp.replace(manifest)
        remove_loose_frames(loose)
        if opening:
            print(f"Recaptured {len(fresh)} {opening} resources; retained {len(retained)} verified resources")
        else:
            print(f"Captured {len(outputs)} scene resources from both verified rebuilds")


def link(cart, logo, *, party=None):
    from tools.port.compile_field import compile_field

    compile_field(party=party)
    name = "menu-cart" if cart else "menu-probe"
    elf, binary = BUILD / (name+".elf"), BUILD / (name+".bin")
    if cart:
        prefix_header()
    run(["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding",
         *(["-DEB_MENU_CART"] if cart else []),
         "-nostdlib", "-fno-jump-tables", "-Wall", "-Wextra", "-Werror", "-Ibuild/native",
         "-DEB_COMPILED_FIELD",
         "-Wl,-T,port/gba/gba.ld", "port/gba/crt0.s", "port/gba/eb_launcher.c",
         "port/gba/eb_menu_probe.c", "port/eb_sprite.c", "port/eb_file_menu.c", "port/eb_reset_state.c",
         "port/eb_save.c", "port/eb_party.c", "port/eb_intro.c", "port/gba/eb_intro_video.c",
         "port/gba/eb_lamp_battle.c", "-lgcc", "-o", elf],
        cwd=ROOT, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", elf, binary], check=True)
    package(elf, binary.read_bytes(), logo, MENU_CART if cart else PROBE_CART)


if __name__ == "__main__":
    from tools.port.launcher_art import launcher_header

    parser = argparse.ArgumentParser()
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--cart", action="store_true")
    target.add_argument("--both", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    logo = launcher_header()
    scene_assets(args.refresh)
    for cart in ((True, False) if args.both else (args.cart,)):
        link(cart, logo)
