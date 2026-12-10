# Labyrinth: Maou no Meikyuu (MSX2, Pack-In-Video 1987) — English translation

All 240 dialog messages and every menu word (verbs, characters, items) translated into English.

| | | |
|---|---|---|
| ![Outer wall](screenshots/01-outer-wall-log.png) | ![Alph and Ralph](screenshots/03-alph-and-ralph.png) | ![Door Knockers](screenshots/08-door-knockers-key.png) |
| ![Persecution of Ludo](screenshots/11-persecution-of-ludo.png) | ![Castle](screenshots/16-castle-front.png) | ![Well done](screenshots/22-well-done.png) |

Stuck? See the complete [walkthrough](WALKTHROUGH.md).

## Files
- `apply_patch.sh`: patcher for Linux/macOS (needs `python3`)
- `apply_patch.bat`: patcher for Windows (uses the built-in PowerShell)
- `patch/Labyrinth_EN.ips`: the patch itself
- `translation_en.txt`: the English text (`address|text`, `%` = new line, max 30 characters per line)
- `WALKTHROUGH.md`: complete step-by-step walkthrough, start to ending
- `HINTS.md`: hint guide built from the game's dialog and code
- `screenshots/`: screenshots of the patched game (openMSX, Panasonic FS-A1)
- `notes/message_contexts.txt`: which command/character triggers each message (from the game code)
- `tools/`: build and research tools (see below)

## Required ROM
`Labyrinth, The (1987)(Pack In Video)(ja).rom` (or the `.zip` containing it)

| | Size | MD5 | SHA-1 |
|---|---|---|---|
| Original (Japanese) | 262144 | `6258d916a2e8a44dcc571fa3dd26bd3c` | `13c59dd8f7320856b15c834038af3c846db33e4e` |
| Patched (English) | 524288 | `57a127addef9efd5411139f6dc2c1bf2` | `59a41c1a35f4e3e8a8e3d101d1850203cac73594` |

## Apply the patch
**Linux / macOS**

    ./apply_patch.sh "Labyrinth, The (1987)(Pack In Video)(ja).rom"

**Windows**: drag the ROM (or the zip) onto `apply_patch.bat`, or run

    apply_patch.bat "Labyrinth, The (1987)(Pack In Video)(ja).rom"

Both scripts check that it's the right ROM first, and write
`Labyrinth (1987)(Pack-In-Video)(en).rom` next to it (or to the output name you give as a
second argument). They refuse a wrong dump or an already-translated ROM.

## Run
Use any MSX2 machine with the **Konami** mapper (not Konami SCC), e.g.

    openmsx -machine <MSX2 machine> -carta "Labyrinth (1987)(Pack-In-Video)(en).rom" -romtype Konami

The ROM is 512 KB. Real Konami mapper chips only address 256 KB, so you need an emulator or a
flash cartridge that supports 512 KB Konami ROMs.

Controls: cursor keys walk; RETURN opens the verb list (UP/DOWN to choose, RETURN to close);
RIGHT switches to the target list; SPACE carries out the command.

## Rebuild the patch (after editing `translation_en.txt`)
Put the original ROM in this folder as `laby_jp.rom`, then:

    mkdir -p out
    python3 -I tools/build.py laby_jp.rom translation_en.txt out/Labyrinth_EN.rom patch/Labyrinth_EN.ips

If the output changes, update the "Patched" MD5/SHA-1 in `apply_patch.sh`, `apply_patch.bat`
and this README.

## How it works
- Dialogs are 7-bit encoded text in bank 0x0C (`$` katakana, `\` hiragana, `%` newline, `"` literal,
  `#` end), printed by the routine at 0x5A06 with the bank mapped at 0xA000 (RAM shadow 0xD8D0).
- The patch makes 0x5A06 jump to a hook at 0x5F70 (free space in the fixed bank 0). The hook looks up
  the original string address in a table in the new bank 0x20, prints the English string
  (banks 0x20–0x21) in an added ASCII mode, then returns the *original* end pointer, so game logic
  is unchanged. An unknown pointer falls back to the original Japanese.
- The menus (verbs, characters, items, Jareth's questions) are fixed-width MSX-code slots at
  0x19D10–0x19FEC, rewritten in place (max 10 characters per item).

## Testing done
- Every one of the 240 messages was printed in-game and checked on screen: no overflow, clipping or
  fallback to Japanese.
- Each message was checked against the command that triggers it in the game code.
- Every area was played through to the ending ("Well done! You beat Jareth.") in openMSX on a
  Panasonic FS-A1 with the patched ROM, using save states between steps; see `WALKTHROUGH.md`.

## Research tools (`tools/`)
- `build.py`, `labytext.py`, `msxchars.py`: build the patch; decode the game's text encoding.
- `play.sh` + `playlib.tcl`: step-by-step headless openMSX play with save states, used for testing.
- `dis.tcl`: dump disassembly with openMSX's debugger.
