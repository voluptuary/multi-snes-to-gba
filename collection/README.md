# Historical collection prototype

This directory preserves the earlier experimental build. The commands and
milestones below describe that prototype, not today's native cartridge.
Use the [root README](../README.md) for current build and verification steps.

**Goal:** decompile both patched SNES games and compile their game logic
to native GBA ARM7TDMI code. See [repository policy](../AGENTS.md).

`make collection-rom` builds `build/native/The EarthBound Collection - Opening.gba`.
This milestone runs the supplied Mother 1+2 launcher with localized selection
art and routes both choices to the respective patch's opening credits.
After the wait, press A or Start to fade back to startup. **Gameplay has
not been ported to this build.** The original Japanese games are not launch
targets. Physical hardware is unverified.

`native.py` extracts the two pictures, wait lengths and input masks from
the verified patches. `native.c` implements the opening and controller
routines in C. `native.s` enters the compiled code from the original
launcher at `$08013750`. `mother2.cfg` gives gbadisasm and Luvdis the
known GBA function entry points. `make collection-check` tests the native
image in mGBA on the host.

From the repository root, with Python 3, Pillow, DejaVu Sans, GNU Arm
Embedded GCC/binutils, newlib headers, git, cmake, C/C++ compilers, unzip
and libmgba-dev:

```sh
sh tools/setup_asar.sh
unzip port/games.zip 'Mother 1+2 (Japan).gba' -d build/inputs
python3 collection/prepare.py port/game.zip build/Patches070326.zip
make collection-rom
```

Supply the local archives and enter the ZIP password at the prompt. Re-run
all subsequent steps after changing either input. Keep all generated game
content under `build/` and out of version control.

`build/collection/{ebbr,ebgsb}/` contains 64 bank files per game, an issue
list and an independently assembled image. The byte comparison tests
reversibility only. Unknown regions, including data and unreached code,
are preserved in `unclassified.bin`. Indirect calls, bank aliases and
width changes across calls require further tracing. The static pass assumes
calls preserve M/X except for annotated return widths, and uses one
decoding per ROM offset.

## Historical emulator prototype

The following applies only to `make collection-prototype`. This separate
experiment cannot be used for release or as a fallback in the native build.
The recompiler uses `tools/port/gen.py` and shares identical block bodies.
The menu uses `port/gba/crt0.s` and `gba.ld`. In
`build/The EarthBound Collection - Emulator Prototype.gba`, select with the D-pad,
press A to launch, and press L + R + Start + Select together to return.
If the diagnostic screen appears press B to return.
The animated menu uses mGBA captures of the original background with the
cartridge layers disabled. On launch it fades to white, shows a startup
message, then switches to the SNES display. GBA SRAM is mapped in separate
8 KiB ranges per game. Full game saves have not been verified.
`collection/checkpoint.py` runs each reset path in mGBA and embeds a snapshot
at the credits wait loop to avoid spending minutes in setup on every launch.
Snapshots are tied to one exact build and cannot be reused across builds.
Run `python3 collection/build.py` to regenerate the uncached image, then
`python3 collection/checkpoint.py` to recreate the snapshots.
The two original pixel illustrations use the North American shell shape
and label colors from the [EBBR](https://ebbr.neocities.org/downloads)
and [MobyGames](https://cdn.mobygames.com/526cef3c-ab75-11ed-b042-02420a00019f.webp)
references. No artwork download is required.

Press Select on the selector for a live controller test. Start + Select exits
the test. D-pad, Start, Select, A, B, L and R map directly. Hold R with A
for SNES X or with B for Y. The combination replaces both component inputs
while held; pressing R first still sends R before the second button arrives.
Both patches read player one at $C08450. The probe samples on $4218 reads
and holds the high byte for $4219; frame-based auto-read timing is pending.

With a host C compiler and libmgba-dev:

```sh
gcc -shared -fPIC port/gba/emulate.c -lmgba -o build/test.so
python3 collection/test_boot.py
```

`make collection-prototype-check` runs the prototype build and smoke test together. The test
checks controls and both startup routes. The probe runs the repository's
SPC700 on port accesses. To include DSP ticks for debugging, set
`COLLECTION_DSP=1` when building. Only the launcher outputs sound.
It models the vertical blank interrupt, normal forward DMA, and writes to
tile, palette and sprite memory. It can display the central 240x160 pixels
of the opening 8-bit tile layer. The experimental mode 1 path draws
three scrolling backgrounds and sprites, without windows or color math.
The probe uses a generated instruction interpreter for indirect branches
and mismatched register widths. It stops on unsupported instructions,
unimplemented accesses or a test-only block limit. The `report` symbol
stores completion, game index, PC, block index,
fault address and the last DMA source, length and control word. These
diagnostics do not verify execution against a SNES emulator. Missing work
includes trace coverage, timing, IRQ, HDMA, video rendering and save storage.

Reference: [Yoshifanatic1/EarthBound-Disassembly](https://github.com/Yoshifanatic1/EarthBound-Disassembly/tree/313657d1f74888b4d8c619c602581673883bd15a/EB)
`Routine_Macros_EB.asm`. Both patched images retain the `JMP ($0020)`
callback at $C08518 and the default RTS at $C0851B. Verify reference
addresses against each patched image before adding trace entries.
