# The EarthBound Collection

The EarthBound Collection is a work in progress to build one selectable
Game Boy Advance cartridge containing two patched SNES games:

- EarthBound Beginnings (EBBR)
- EarthBound: Giygas Strikes Back (EBGSB)

This repository began from the upstream Super Mario All-Stars and Super Mario
World recompilation framework. Those games are not part of this collection.

## Goals

The two verified BPS patches are the source of truth. The port must preserve
their maps, scripts, rules, text, graphics, sound, and behavior. Recovered
game logic is compiled ahead of time for ARM7TDMI. A release must use native
GBA hardware and must not run a SNES CPU or sound processor interpreter.

The finished cartridge is intended to have an English launcher, North American
cartridge artwork, and three independent save slots for each game. Saving,
copying, or erasing a slot must leave the other slots and the other title
untouched. The project must compare both games with their own patched SNES
images and report verified coverage separately from remaining work.

## Current status

This repository does not yet produce a playable-game release. Development
cartridges cover the launcher, file operations, setup, and selected opening
routes. Beginnings reaches Haunted Lamp targeting. Giygas Strikes Back reaches
the upstairs landing and lit bedroom return. Full gameplay and combat,
in-game saving, audio integration, physical cartridge timing, and power-cycle
save persistence remain incomplete or unverified.

Read [PROGRESS.md](PROGRESS.md) for the evidence log and outstanding gaps.
The [collection intro guide](docs/collection-intros.md) describes implemented
opening routes. [STATUS.md](STATUS.md) in the automation checkout is an
operational snapshot of the single worker scheduler. Its results do not
certify linked gameplay.

## Build and use

The repository is intended for WSL2 Ubuntu 24.04. A plain `make` always
runs the ROM-free baseline. It checks native port contracts, builds a
host HAL smoke test, syntax-checks selected GBA sources, and compiles the
generator. It does not build a cartridge or prove gameplay.

### Reproduce the main branch from a fork

Clone the fork with Git. Create `build/inputs/` and put these five **local**
files there, with the names shown. No private archive or password is needed.

| File | Required input |
| --- | --- |
| `EarthBound (USA).sfc` | Unheadered 3 MiB image, CRC32 `DC9BB451` |
| `01 EBBR.bps` | US patch producing CRC32 `51BC901B` |
| `02 EBGSB.bps` | US patch producing CRC32 `F096A9AD` |
| `Mother 1+2 (Japan).gba` | Selector artwork and packaging only, CRC32 `0A44569C` |
| `start.png` | Your own 240×160 RGB splash, converted to GBA BGR555 |

The loose patches take precedence over `build/Patches070326.zip`; do not
mix them. `EARTHBOUND` and `TEBC_PATCHES` can override the source and patch
directory or ZIP. `build/tebc-start.jpg` still works if `start.png` is absent.

System dependencies (WSL2 Ubuntu 24.04):

- Git with a configured commit identity, build-essential, CMake and Python
  3.12 with `pip` packages: `Pillow` (launcher art), `numpy` and
  `unicorn` (ARM/GBA test harnesses used by some port checks).
- Asar (`tools/bin/asar` is used by the build when present).
- ARM GNU toolchain: `gcc-arm-none-eabi`, `binutils-arm-none-eabi`, and
  `libnewlib-arm-none-eabi` (provides `arm-none-eabi-gcc`/`objcopy`).
- mGBA development libraries/headers (`libmgba-dev`, providing
  `mgba/core/core.h` and `libmgba`) for `build/test.so` and mGBA harnesses.
- The instrumented SNES9x libretro core at `tools/bin/snes9x_libretro.so`
  for source-side comparisons. Setup builds this and Asar from their pinned
  upstream sources if missing, requiring network access on the first build.

From a clean clone, after installing the dependencies:

```sh
python3 -m tools.port.automation setup
```

This runs the full development gate, rebuilds the isolated comparison queue
from `port/recipes.json`, checks the required entries and creates a local
`auto/integration` branch. Expect a long first run. It needs no model login,
does not start workers or push anything, and refuses to reset deployed state.
The initial checkpoint covers 471/1,929 isolated entries, 38 linked entries
and 92/235 fixed nested-call cards. Counts overlap; they are not game completion.
The audit can improve as new recipes land. Account logins, reservations,
work history and caches are **not** copied. See [automation](docs/routine-batch.md)
before using the optional live lanes (tmux, OpenCode and Codex).

Keep all ROM images, extracted game content, generated cartridges, passwords,
and login data out of version control.

Basic checks and the complete development gate are:

```sh
export PATH="$PWD/build/usr/bin:$PATH"
make
make -C port contracts
make collection-check
```

`make collection-check` rebuilds both patches, recompiles eligible routines,
runs unit and native contract checks, links development cartridges, and
replays implemented routes in mGBA. It can take several minutes. Reports and
generated files are under `build/native/`. The output image name
`The EarthBound Collection.gba` is reserved for a finished port.

The single model-driven engineering runner is:

```sh
python3 -m tools.port.automation start
python3 -m tools.port.automation status
python3 -m tools.port.automation stop
```

Run `python3 -m tools.port.automation doctor` before resuming after tooling
changes. See
[native-port automation](docs/routine-batch.md) for queue, quota and recovery
details. `routine_batch.py` is an offline discovery and verification engine,
not a second scheduler.

Other useful commands:

```sh
make collection-rom
make collection-dev-patch
make collection-audio-check
make collection-hardware-test
make snes-native ROM="path/to/patched.sfc"
```

`collection-rom` links a development cartridge from the verified inputs.
`collection-dev-patch` checks a private BPS round trip to that development
image. `collection-audio-check` runs a synthetic PCM timing test.
`collection-hardware-test` builds and checks local flashcart test images.
These targets do not make the project a release.

`snes-native` compiles one patched image into host-callable Thumb objects.
Use `REQUIRE="C00000 C01A69"` to require addresses. An isolated object pass
does not prove linked gameplay. See the
[native compiler guide](docs/native-compiler.md) for its inputs, contracts,
reports, and limits.

## Repository map

- `AGENTS.md` is the concise agent orientation and shared-checkout guide.
- `Makefile` and `port/Makefile` define builds and checks.
- `PROGRESS.md` is the EarthBound native-port evidence log.
- `HANDOFF.md` holds one active manual worker assignment, or IDLE.
- `STATUS.md` is generated by native-port automation and offline replay.
- `tools/port/` contains port generation, compilation, comparisons, checks,
  and the unified automation runner.
- `port/` contains native GBA code and HAL bindings.
- `docs/` contains focused workflow, compiler, hardware, and fidelity guides.
- `tools/disasm/` contains the HiROM frontend and instruction formatter.
- `tools/emu/` provides the host-only source comparison harness.
- [Historical material](docs/historical/README.md) includes the old Mario
  sources, regional configs, tools and build rules. They are not build inputs.

Tools and documentation are CC0 under [LICENSE](LICENSE). The games and
derived game data belong to their respective owners. The repository does not
distribute game ROMs or extracted content.
