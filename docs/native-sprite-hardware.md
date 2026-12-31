# Sprite configuration adapter: `$C0:8D92`

Both verified patched images contain the same helper and call sites. These two
C0 examples are not the complete caller set:

| Address | Bytes / instruction | Evidence |
|---|---|---|
| `$C0:8046` | `REP #$31; ... LDA #$0009; JSL $C0:8D79; ... LDA #$0062; JSL $C0:8D92` | Static cold-setup caller. |
| `$C0:996B` | `LDA #$0062; JSL $C0:8D92` | Static repeated-setup caller. |
| `$C0:8D92` | `PHP; SEP #$20; STA $000E; STA.l $002101; PLP; RTL` | The source helper preserves P and stores A.low first to DBR-relative `$000E`, then to the PPU OBJ-select register. |

The byte immediately before both C0 JSLs is `LDA.w #$0062`. The checked HiROM
trace gives M16/X16 at both calls, M8/X16 at the two byte stores, and PBR `$C0`.
SNES9x write watches from reset found the first reachable calls in both patches:
`STA $7E:000E` at `$C0:8D95`, then `STA $00:2101` at `$C0:8D98`, both with A.low
`$61`, DBR `$7E`, PBR `$C0`, M8/X16. EBBR wrote at VCount 238/frame 61; EBGSB
at VCount 235/frame 60. Both are in NTSC VBlank. The actual caller of those
runtime `$61` calls has not yet been identified, so the static `$62` sites are
not being used as evidence for this dynamic input. No ledger row has been
added.

For `$61`, the reachable source size selector is 1 (small 8×8, large 32×32);
the `$62` setup writes selector 2 (8×8/64×64). Both are representable as GBA
square OAM sizes. The name select is 0 and the source tile base is VRAM word
`$6000` for both. GBA OAM stores size per object, so the adapter translates
these pairs into square GBA attributes. It retains the source base/name as logical metadata;
the converted-asset resolver must supply the actual GBA tile index. Other source
size selectors are rejected until their reachable callers and asset layouts
are established. It does not emulate or write any SNES PPU register.

`port/eb_sprite.c` is compiled into both the file-menu cartridge and the
standalone menu probe. `tools/port/check_sprite_link.py` executes those actual
linked Thumb functions, checks the `$62` decode and guarded OAM record, then
checks `$61`/`$62` native-state configuration and both large/small OAM
attributes, then corrupts the decoded large-size field and confirms that the
expected large record no longer matches. The host test covers accepted and
rejected inputs.
These checks verify the adapter implementation and link presence only. The
existing collection opening renderer uses BG tilemaps for the displayed
characters, not this adapter's OAM path; it does not invoke `$C0:8D92`, and no
patched-SNES versus linked-cartridge display checkpoint is claimed for this
effect.

## Still required for full Assignment B

* Identify and trace the caller that supplies runtime `$61`; trace all reachable
  caller value classes and verify whether the static `$62` callers execute.
* A compiler call binding to
  `eb_sprite_native_configure(eb_sprite_state_t *, uint8_t)`. It accepts only
  size selectors 1/2, rejects unsupported values without changing state, and
  writes `source_obsel` before the decoded mode. Later, at actual object
  publication (not at the register write), call
  `eb_sprite_oam_record(const eb_sprite_mode_t *,
  const eb_sprite_request_t *, uint16_t[4])`. The game-specific object and
  converted-tile resolver must provide that state and request. Do not simulate
  `$2101` or make a PPU register object. Coordinate the binding's state
  lifetime and call order with Assignment A before editing the shared compiler.
* Per-title converted sprite tile/base resolution and a reachable route that
  publishes the GBA OAM record. Add a source-vs-linked display test at named
  checkpoints, including a deliberately wrong mode/tile mapping negative
  control. Do not count this adapter-only test as gameplay coverage.
* Only after those gates pass, investigate `$C0:B039` color math.

Consequently `$C0:8D92` remains a hardware integration blocker for both titles;
the adapter is a tested lower-level building block, not a completed port.

## Next hardware family: `$C0:B039`

The helper is also present in both patches. Its body is `SEP #$20; STA.l
$002130; TXA; STA.l $002131; REP #$20; RTL`: it writes A.low then X.low to the
two SNES color-math registers. The two direct sites in C2 (`$C2:DD28` and
`$C2:DD69`) prepare A=`$0000`, X=`$003F` at the call. Source write watches
from reset over 2,000 frames found no writes from this helper in either patch.
That is absence on the tested reset route, not evidence that these registers
are unused or that GBA blending is equivalent. No color-math binding was added.
