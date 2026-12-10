# MSX translations

Fan translations of Japanese MSX games, distributed as **patches only**: no ROMs are included.
Each game has its own directory with the patch, a script to apply it on Linux/macOS and on
Windows, the editable translation text and the tools used to build it.

| Game | System | Language | Directory | Guides |
|---|---|---|---|---|
| Labyrinth: Maou no Meikyuu (Pack-In-Video, 1987) | MSX2 | English | [`labyrinth/`](labyrinth/) | [Walkthrough](labyrinth/WALKTHROUGH.md), [Hints](labyrinth/HINTS.md) |

![Labyrinth in English: Alph and Ralph](labyrinth/screenshots/03-alph-and-ralph.png)

## Applying a patch

You need your own dump of the original Japanese ROM. The scripts check that it's the exact
expected dump (size, MD5, SHA-1) before patching, and check the result afterwards.

- **Linux / macOS:** `./apply_patch.sh "<original rom or zip>" [output.rom]` (needs `python3`)
- **Windows:** drag the original ROM (or its zip) onto `apply_patch.bat`, or run
  `apply_patch.bat "<original rom or zip>" [output.rom]`

Any IPS patcher (Lunar IPS, Floating IPS) also works with the `.ips` file in each `patch/`
folder, but it won't check the ROM for you.
