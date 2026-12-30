# TEBC-HT1 — local GBA hardware test

**SuperCard: use `HT1-16M.gba`** (16 MiB). The compact HT1 build failed
with SuperCard auto-patching enabled. The larger file leaves over 15 MiB
of trailing `FF` space for the patcher at the current link size. Keep
that padding intact: disable ROM trimming. For a baseline boot, turn
off automatic patching if your firmware allows it, then test again with
your usual settings. The extra space is not a guarantee of compatibility.

`TEBC-HT1.gba` (512 KiB) is the compact alternative for unpatched
loading. Both files contain the same standalone program and header.
Only one is needed. The build is silent.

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
   and cursor response. Try A on **Bash**. The target window should
   appear and the lamp should blink. Press B to cancel, then Down, Right
   and A for **Check**. B should return to Check, not Bash. Attacks and
   Check results aren't implemented yet.
4. **Giygas Strikes Back:** let the three camera pans, earthquake and
   automatic dismount finish. Hold Left to the bedroom exit, release
   during the fade, and wait for the landing lights. Tap Right from
   the arrival point to return to the lit bedroom. Tap Left again to
   re-enter the landing. The lights should stay on without replaying
   the first light change.
5. Outside target selection, B exits to the party preview; release and tap B again to
   return to review. Back out through setup and press B at file selection
   for the selector. Follow your cart's normal save-flush procedure before
   turning off. Check whether it remembers the last selected game.

Please note console model, flashcart and firmware, save setting, which
game and buttons you used, and the last correct screen before any fault.
Hardware boot, frame pacing and persistence still require physical testing.

## Rebuild locally

From the repository root, with the [development inputs](../README.md)
and ARM tools available, run `make collection-hardware-test`. It runs
`collection-check`, verifies the boot header, replays both images
independently in mGBA and writes the ROMs and checksums here. Check
the unmodified SuperCard input with `sha256sum -c HT1-16M.sha256` or
the compact input with `sha256sum -c TEBC-HT1.sha256` in this folder.
These checksums do not apply after a loader changes the file.
ROMs, checksums and saves are intentionally excluded from Git.
