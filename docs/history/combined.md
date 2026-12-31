## 2026-12-31 — combined assignment queue

Rebuilt both patched sources and compared the current `recompile.json`
results against the exact eligible addresses in the refreshed manifest.
The queue gained 12 EBBR and 10 EBGSB entries, retaining all 148 previous
addresses. All 90 EBBR entries (303,213 cases) and 80 EBGSB entries
(290,630 cases) passed the combined object checks. These totals include
the two transfer probes per patch but not the extra heuristic `$C4:7866`
candidate. Independent per-routine worker verification starts from zero
on refresh and remains separate from this measurement.

| Patch | Combined recompile Thumb SHA-256 |
|---|---|
| EBBR | `46b2410506fbe07abe258dd3ed0b90f45a78a76cfa5db178cfe99c6a45de1b8b` |
| EBGSB | `c6f9f6f9685b2038ad629fc507de7e7263d8acb2dafbcd667454608ecc947cb7` |

The `$C0:8D92` source watches passed at queue preflight. Corrected OBSEL
against SNES9x `ppu.cpp` and `gfx.cpp`: `$61` and `$62` both use size
selector 3 (16×16/32×32), at VRAM word bases `$2000` and `$4000`.
Static JSL sites are `$C0:0046` and `$C0:196E`. The host tests reject
the other 254 inputs. Neither the watches nor the adapter establish a
gameplay binding. Both entries remain in the 131 hardware candidates.

Both freshly linked cartridges passed `check_sprite_link`, including
the intentionally corrupted size control. File-menu SHA-256:
`c18b7647f6a620317d2e9438d258c66ae0a0c1193915ba9ff04d3880a36365b5`;
probe SHA-256:
`c19ce19a7615b8640b1cb39c37eb48e85b4aa6cb598063947d039af111a08423`.
