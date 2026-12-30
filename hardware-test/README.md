# TEBC-HT1 — local GBA hardware test

Copy **`TEBC-HT1.gba`** to your GBA flashcart. This is the standalone
development cartridge, not a patch or the test fixture. No other game
files are needed on the cart. The build is silent.

Use a new save file and back up any existing saves first. If the cart
requires a manual save setting, choose **SRAM, 32 KiB (256 Kbit)**.
The selector writes its preference and each title can initialize its own
slot records. This is **not** a gameplay save. If you see “Unknown save
format,” press B and check the save type and file before trying again.

## Quick test

1. Boot without pressing buttons. Nintendo, credits and the red splash
   should advance to the selector in roughly eight seconds. Use Up/Down
   to swap, A or Start to select, then A or Start on the title screen.
2. Pick an empty slot and accept the default setup. On each new name
   screen, tap **Up, A, Start** for a “Don't Care” suggestion. Confirm
   the review. Allow the opening to finish; **B exits** the preview.
3. **Beginnings:** after the scrolling introduction and time caption,
   hold Left to the bedroom wall, release, then hold Up toward the door.
   Look for the shaking lamp, spiral, charge, swirl, brief blackout and
   confrontation text. At the command window, move around with the D-pad.
   Check for flicker in the animated background, readable name and HP/PP,
   and cursor response. Commands do not execute attacks yet.
4. **Giygas Strikes Back:** let the three camera pans, earthquake and
   automatic dismount finish. Hold Left to the bedroom exit, release
   during the fade, and wait for the landing lights. Tap Right from
   the arrival point to return to the lit bedroom.
5. B exits the scene to the party preview; release and tap B again to
   return to review. Back out through setup and press B at file selection
   for the selector. Follow your cart's normal save-flush procedure before
   turning off. Check whether it remembers the last selected game.

Please note console model, flashcart and firmware, save setting, which
game and buttons you used, and the last correct screen before any fault.
Hardware boot, frame pacing and persistence still require physical testing.

## Rebuild locally

From the repository root, with the [development inputs](../README.md)
and ARM tools available, run `make collection-hardware-test`. It runs
`collection-check`, verifies the boot header, replays the staged image
in mGBA and writes the local ROM and checksum here. To check a copy, run
`sha256sum -c TEBC-HT1.sha256` in the directory containing both files.
The ROM, checksum and any saves are intentionally excluded from Git.
