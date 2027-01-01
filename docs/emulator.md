# Emulator harness

`tools/emu` runs verified patch rebuilds headless in the snes9x libretro core so findings can be checked
from scripts: feed joypad input frame by frame, read and write WRAM/SRAM, stop on execute, read
or write watchpoints, save states, and take PNG screenshots.

## Building

```bash
make emu      # = sh tools/setup_emu.sh
```

This fetches snes9x (libretro/snes9x at a pinned commit) into `build/snes9x-src`, applies
`tools/emu/snes9x_hooks.patch` and builds `tools/bin/snes9x_libretro.so`. Needs git, make and a
C++ compiler; Python needs Pillow and numpy. The patch adds a coverage map and watchpoints to
the CPU core (`s9xhooks.h`); with no watch or coverage active it costs one branch per access.

## Python

```python
from tools.emu import Emulator

emu = Emulator("build/collection/ebbr/rebuilt.sfc")  # one Emulator per process
try:
    emu.watch(0xC08000)                  # native reset entry
    hit = emu.run(3)
    print(hit, hex(emu.regs()["pbpc"]))
    state = emu.save_state()
    emu.unwatch()
    emu.run(600)
    emu.load_state(state)
finally:
    emu.close()
```

For these HiROM images, use `emu.rom` with file offsets and `emu.sram`
with physical save offsets. The frontend's `read()` and `write()` shortcuts
outside WRAM assume LoROM.

* `run(n, buttons=None, until=None)` runs `n` frames holding `buttons` (`"a+start"`, a list,
  or a bit mask). It returns early with a `Hit` when a breaking watch fires, or `True` when
  `until(emu)` (checked after each frame) is true. `step()` runs one frame; `press(btn, n)`
  holds for `n` frames then releases for 2; `run_until(cond, max_frames)` returns the number of
  frames it took. `reset()` is a soft reset (SRAM is kept).
* `frame` counts frames completed by this object; `load_state` does not change it.
* After a hit the CPU is stopped **mid-frame**: `regs()` (PB, PC, A, X, Y, S, D, DB, P, E,
  V counter) and memory are as of that moment. For execute watches the instruction at
  `hit.pc` has not run yet; for read/write watches `hit.pc` is the accessing instruction and
  the CPU stops right after it. The next `step()`/`run()` continues; stopping does not change
  the emulation.
* `watch(lo, hi=None, kind="x"|"r"|"w"|"rw"..., brk=True)` returns an index for
  `unwatch(i)` (`unwatch()` clears all; up to 64). Addresses fold mirrors: banks `$80-$FD`
  equal `$00-$7D`, and `$0000-$1FFF` of banks `$00-$3F` equal `$7E`. Read watches also see
  the source block of a CPU-to-PPU DMA (one record per DMA: `value = count << 8 | $21xx`,
  `hit.pc` is the `STA $420B`).
* `log_start(capacity)` records every hit of every watch, including `brk=False` ones;
  `log()` returns `Hit` objects, `log_array()` a numpy array (pc, addr, kind | watch << 8,
  value).
* `coverage_start()` records flags per address while the game runs; `rom_coverage()` gives a
  uint16 numpy array per ROM file offset. Flags (`tools.emu.COV_*`): `EXEC` 0x1 (opcode),
  `OPERAND` 0x2, `READ` 0x4, `WRITE` 0x8, `DMAREAD` 0x10, `M8` 0x20 / `M16` 0x40 /
  `X8` 0x80 / `X16` 0x100 (register widths the opcode ran with), `EMU` 0x200.
* `render=False` (constructor or attribute) skips drawing the picture: about 40 % faster, and
  `screenshot()` then shows the last frame that was drawn.
* `options={"snes9x_region": "pal"}` sets libretro core options; defaults are used otherwise.

Joypad bits are the libretro ids: B 0, Y 1, Select 2, Start 3, Up 4, Down 5, Left 6,
Right 7, A 8, X 9, L 10, R 11 (`tools.emu.BUTTONS`). `buttons2` is joypad 2.

## Command line

```bash
rom=build/collection/ebbr/rebuilt.sfc
python3 -m tools.emu "$rom" --frames 3 --break x:C08000
python3 -m tools.emu "$rom" --frames 1000 --press start@600 \
    --shot build/end.png --dump 7E0100:16 --dump-sram 0:16
```

`--press BTN@F` holds for 2 frames (`@F+N` for N frames, `@F-G` for a range). Events with
`@F` happen after frame F; pokes default to frame 0, dumps and `--shot` to the end. Also
`--poke-ram`, `--poke-sram`, `--dump-ram`, `--srm` / `--save-srm`, `--load-state` /
`--save-state`, `--no-render`. `--watch` prints a summary of hits per instruction; `--break`
stops at the first hit and prints the registers. `-h` lists everything.

## Limitations

* Frames run at roughly 1400 per second (rendering on, one core); coverage costs about 30 %.
* Watches do not see HDMA table reads from direct memory pointers, writes to WRAM through
  `$2180` or DMA into WRAM, or SPC700 / APU activity. Instructions that cross a 4 KB block
  fetch their operands through the read path and are then also flagged `READ`.
* Sound is only recorded on request: `Emulator(rom, audio=True)` collects raw 16-bit stereo
  samples (32,040 a second) in `.audio`, and `apu_writes()` lists the main CPU's writes to
  the sound ports with their times. Save states from this build are ordinary snes9x states, but the watch,
  log and coverage settings are not part of them.

For the port's live-call and linked comparisons, use `make collection-check`
and see the [acceptance checklist](collection-checklist.md). The regional
LoROM coverage and graphics tools are [archived](historical/smas/tools/).
