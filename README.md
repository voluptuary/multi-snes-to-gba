# Multi-SNES to GBA

## Repository goal and policy

**Decompile the patched SNES games and recompile their game logic as native
ARM7TDMI code for the Game Boy Advance.** The current target is *The EarthBound
Collection*, a single GBA cartridge containing *EarthBound Beginnings* and
*EarthBound: Giygas Strikes Back* with an English game selector.

**Planned release: `The EarthBound Collection.bps` only.** Apply it to
your own clean, unheadered North American SNES `EarthBound (USA).sfc`
(3,145,728 bytes, CRC32 `DC9BB451`) and save the output as
`The EarthBound Collection.gba`. The input stays unchanged. No Japanese
GBA ROM or separately patched SNES games should be needed by players.
This patch is not ready yet. Local development cartridges are not releases.

Every port aims for a **one-to-one rebuild** of its SNES source. Change
only what GBA hardware, screen dimensions or controls require. Preserve
the original menus, artwork, gameplay and character progression. Target
the frame pacing and responsiveness of an officially released GBA game.

The patched SNES ROMs define each game's behavior, content and changes. Use
the Mario All-Stars disassembly and verification workflow, and use the supplied
*Mother 1+2* for its launcher and as a reference for native GBA implementation.
Both games must run on GBA hardware without a runtime SNES emulator, CPU
interpreter, or fallback to the Japanese games.

See the [native port policy](AGENTS.md) and [collection build and status](collection/README.md).
The collection is incomplete. The progress figures below apply only to Mario.

### Native launcher artwork

Keep the supplied 240×160 `tebc-start.jpg` in `build/` or set
`TEBC_PASSWORD` and provide `port/tebc.zip` or `build/tebc.zip` locally.
The cartridge references are `build/cart-ref.png` (266×172, Beginnings)
and `build/reference.webp` (600×381, Giygas Strikes Back!). Do not commit
these inputs. `make collection-rom` packs the art after linking the opening.
With the opening already built, `make -C port launcher-art-check` refreshes
the artwork and file-menu cartridge and captures both selections in mGBA
at `build/native/launcher-preview.png`.

### Collection development previews

See [docs/collection-intros.md](docs/collection-intros.md) for the manual smoke checklist, source-to-native map, and gaps.
The local opening input is `build/native/The EarthBound Collection - Opening.gba` (built by the collection flow); the standalone development image is `build/native/The EarthBound Collection - File Menu.gba` (from `make -C port menu-cart`).
That development image is not the reserved release name `The EarthBound Collection.gba`.

Local prerequisites for these checks: Python 3, `arm-none-eabi-gcc`/`arm-none-eabi-objcopy`/`arm-none-eabi-nm`, Pillow, the existing mGBA test library (`make build/test.so`), and the local opening/assets/art inputs above.
Verified commands (repo root):

```sh
make -C port contracts
make -C port menu-check reset-thumb-check menu-probe-check
make -C port menu-cart menu-probe-check
make -C port launcher-art-check
```

Generated local previews (not committed): `build/native/launcher-preview.png`, `build/native/intro-preview.png`, `build/native/onett-preview.png`.

## Super Mario All-Stars + Super Mario World — reference disassembly

A work-in-progress disassembly of the SNES cartridge *Super Mario All-Stars + Super Mario World*,
covering both the **USA** and the **Europe** release. The source rebuilds both ROMs byte for byte.

## Progress

<!-- progress:start -->
| ROM | Overall | Classified bytes | Named routines |
|---|---|---:|---:|
| USA | **100.00%** `██████████████████████████████` | 100.00% | 100.00% (7903/7903; 1561 derived) |
| EUR | **100.00%** `██████████████████████████████` | 100.00% | 100.00% (7916/7916; 1325 derived) |
<!-- progress:end -->

Details per module and per bank: [PROGRESS.md](PROGRESS.md). How the numbers are computed is
explained at the top of that file.

## Playing it

All five games run natively on Linux, and on the Game Boy Advance as one cartridge image. Both are built on your
computer from your own ROM: [how to build and play](port/README.md).

## Supported ROMs

You need your own copies of the cartridges. ROM images are **not** part of this repository and
must never be committed (`.gitignore` blocks `*.sfc` / `*.smc`).

| File to create | Release | Size | SHA-1 |
|---|---|---|---|
| `baserom_usa.sfc` | USA (internal title `ALL_STARS + WORLD`) | 2,621,440 bytes, no copier header | `d245e41a2b590f7d63666b0772cbddfb26f254a2` |
| `baserom_eur.sfc` | Europe (internal title `MARIO_ALLSTARS+WORLD`) | 2,621,440 bytes, no copier header | `be560f0a8de05e432b34be768198ef3defb13cb6` |

## Building

With neither Mario base ROM present, `make` runs `make baseline`. This compiles
the host core to a relocatable object and checks the GBA and generator sources
without game data. It requires a C compiler and Python, not Asar. It does not
build or verify a cartridge. `make all` and `make check` still require both ROMs.

Requirements: Python 3.9+, GNU make, and the [asar](https://github.com/RPGHacker/asar)
assembler v1.91. `make` builds asar into `tools/bin/` automatically the first time
(needs git, cmake and a C++ compiler); or point `ASAR=` at an existing asar 1.91 binary.

```bash
make
```

This assembles `src/usa/main.asm` and `src/eur/main.asm` into `build/smas_smw_usa.sfc` and
`build/smas_smw_eur.sfc` and checks their SHA-1 against the table above.

## How the source is produced

The assembly in `src/` is **generated** — do not edit it by hand. It comes from:

1. the base ROMs, and
2. the hand-written annotations in [`config/<region>/*.cfg`](config/) — entry points, names,
   comments, data declarations, pointer tables, unused-content notes.

```bash
make disasm      # regenerate src/, progress/, docs/generated/ and PROGRESS.md
make             # verify the result still rebuilds both ROMs
```

The generator (`tools/disasm/`) is a recursive-descent 65C816 tracer. It follows every branch,
jump and call from the hardware vectors and the configured entry points, tracks the M/X
register widths (including routines that return in a different width), resolves "jump engine"
routines that are followed by inline pointer tables, recognises pointer tables that feed
`JMP (abs,x)` and `JMP (ptr)` / `JML [ptr]`, and handles the NES-style `BIT abs` skip trick
used by the ported games. Guessed tables are traced speculatively and truncated if they lead
into garbage. Along each path it also tracks constants and table loads, so it can see the
source and size of every DMA and of every call to a data-loading routine; `tools/disasm/data.py`
turns those into exact graphics / sound / data regions. Everything it cannot classify yet is emitted as `incbin` ranges of the base ROM, so
the build is always exact while the disassembly grows.

See [docs/workflow.md](docs/workflow.md) for the annotation syntax and day-to-day workflow.

## Extracting graphics, sprites and samples

`make assets` writes the graphics, palettes, sound samples and assembled sprites of your own ROM
to `build/assets/` as PNG, GIMP palette and WAV files, plus a zip. Nothing extracted is part of this repository.
See [docs/assets.md](docs/assets.md).

## Layout

| Path | What |
|---|---|
| `src/usa/`, `src/eur/` | generated asar source, one file per 32 KiB bank |
| `src/spc/` | generated source of the sound programs, songs and effects, shared by both versions |
| `config/usa/`, `config/eur/` | annotations: the real source of truth |
| `config/spc/` | annotations for the sound programs |
| `config/ram/` | words for RAM addresses, used to name branch targets and tables by rule |
| `tools/disasm/` | tracer, emitter, classifier, unused-code finder |
| `tools/progress.py` | builds `PROGRESS.md` and the table above |
| `port/`, `tools/port/` | the native Linux port ([how to build and play](port/README.md)): hand-written runtime, C generator, comparison with the emulator |
| `tools/romdiff.py` | USA vs EUR comparison report |
| `docs/` | ROM map, unused/hidden content, roadmap; `docs/generated/` is tool output |
| `progress/` | raw per-region statistics (JSON) |

## Documentation

* [ROM map](docs/rom_map.md) — what lives in which bank.
* [Sound](docs/sound.md) — the two sound programs, the song and effect formats, what plays when.
* [Unused and hidden content](docs/unused_and_hidden.md) — findings from the disassembly.
* [Unused-routine candidates (USA)](docs/generated/unused_candidates_usa.md) /
  [(EUR)](docs/generated/unused_candidates_eur.md) — automatic, unverified.
* [Data map (USA)](docs/generated/data_map_usa.md) / [(EUR)](docs/generated/data_map_eur.md) —
  graphics, sound and other data located from the code, with provenance.
* [USA vs EUR differences](docs/generated/region_diff.md).
* [Comparison with the original Super Mario All-Stars](docs/comparison/README.md) —
  what this cartridge changed, bank by bank and game by game.
* [Wiki articles](wiki/README.md) — MediaWiki-style articles about the cartridge, each
  game, save data, debug features, unused content and version differences
* [Emulator harness](docs/emulator.md) — scriptable snes9x for checking findings
  (`make emu`); checks live in `tools/checks/`.
* [Roadmap](docs/roadmap.md) — including the planned MediaWiki articles and ports.
* [Port plan](docs/ports.md) — how the game is being brought to Linux and other platforms.

## License

The tools and documentation in this repository are released under CC0 (see `LICENSE`). The game
itself, and any data derived from it, remain the property of their owners; this project
distributes no ROM data beyond what is needed to describe the code.
