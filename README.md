# Animal Island, standalone

Animal Crossing on the GameCube (2001–2004) hides a Game Boy Advance minigame, **Animal Island**:
link a GBA, take your islander home in your pocket, and play on their tropical island. It only runs while the
GameCube is sending it over the link cable.

This project turns your own Animal Crossing disc into a **standalone GBA ROM** of the island minigame. It plays in
GBA emulators and on flash carts, with no GameCube needed. It also fills in what the minigame was
missing on its own: picking an island, a bag of tools, a collection to complete, saving, and a flag you draw yourself.

**▶ Build yours: https://grouchoglasses42.github.io/animal-island/**

Everything runs in your browser: your disc never leaves your computer, and no game data is hosted here.

| | |
|---|---|
| ![Title screen](web/screenshots/title.png) | ![Island selection](web/screenshots/setup.png) |
| **Like a real cartridge.** It boots straight to the title screen: no GameCube, no link cable, no “Transmitting…” box. | **Pick your island.** Choose one of 16 island layouts and one of 18 islanders when you start a new game. |
| ![The bag](web/screenshots/bag.png) | ![Burying](web/screenshots/bury.png) |
| **A bag of tools and fruit.** Press B to hand your islander tools and fruit. Golden tools unlock once with Bells. | **Bury things.** Plant fruit trees, or bury spare finds for your islander to dig up. |
| ![Collection](web/screenshots/collection.png) | ![Flag editor](web/screenshots/editor.png) |
| **Your collection.** Press A on your house: 17 special finds to complete, spares to sell for Bells. | **Draw your flag.** The Able Sisters’ pattern editor, loaded from your disc, with a 16×16 grid that matches the flag. |
| ![Your flag on the island](web/screenshots/flag.png) | ![Saving](web/screenshots/save.png) |
| **Your flag flies on the island.** The design is saved with your island; edit it again any time. | **Save when you like.** START saves and returns to the title screen. |

## What's different from the original

The ROM is built from the minigame on your disc, with these changes:

- **Standalone**
  - It boots like a cartridge, with no GameCube transfer and no “Transmitting…” box.
  - The GameCube leftovers are gone: Sleep Mode, Trade Islands and autosave.
- **New game**
  - You choose the island layout and your islander on the GBA itself.
  - Hold L+R on the title screen to delete your save.
- **The bag (B)**
  - It holds tools (net, rod, shovel, axe), their golden versions and fruit. You give them to your islander, or
    drop them on the ground.
  - Golden tools are bought once with Bells.
  - The Bury tab plants fruit trees and buries spare finds.
  - While holding something, B puts it back, including tools your islander left lying around.
- **Collection and Bells**
  - Press A on your house to see your collection.
  - Everything your islander catches or digs up goes into it: 17 special finds to complete.
  - Spares can be sold for Bells, and Bell bags on the ground are collected with A.
- **Time**
  - Trees grow day by day, at one day every few minutes of play (you can set the pace).
- **Saving**
  - The game saves to SRAM when you press START, then returns to the title.
- **Your flag**
  - Press A on the flag to open the Able Sisters' pattern editor, which is also on the disc.
  - Your 16×16 design flies on the island, and you can edit it again any time.

## Supported discs

Animal Crossing, **European release (GAFP01)**, in English. Any of these formats works:

- `.rvz`, uncompressed or zstd (Dolphin's default)
- `.iso` / `.gcm`
- `.ciso`

The North American release (GAFE01) isn't supported yet. Its GBA programs are a slightly different build, and
every patch is tied to exact addresses in the European one.

## Building from the command line

The builder is plain Python 3 (standard library only):

    cd builder
    python3 make_rom.py "Animal Crossing (Europe).rvz" "Animal Island.gba" --seed 7

Run `python3 make_rom.py -h` for the options: prices, starting Bells, day length, bag contents, grass pattern (`--grass 0|1|2`: triangles, squares, circles) and seed (it only picks which island the setup screen suggests first).
Reading a zstd RVZ needs the `zstd` command.

The mod (`builder/mod/*.c`, compiled to `mod.bin`) and the assembly hooks (cached in `builder/prebuilt/hooks.json`)
ship prebuilt. To change them you need the `arm-none-eabi` toolchain; the builder then recompiles automatically.
After changing the builder, `python3 make_web.py <disc>` refreshes the web page's copy. See `web/README.md`.

## How it works

1. The builder reads the disc image and finds the minigame inside `foresta.rel`. The minigame is two LZ77-packed
   GBA programs: a loader and the island program. The pattern editor is packed the same way.
2. It unpacks the programs and patches them:
   - the loader's “wait for the GameCube” step jumps straight into the island program;
   - an island is generated from the disc's own data (layouts, islanders, items) and written where the GameCube
     would have sent it.
3. A mod written in C adds the bag, the collection, saving, tree growth, the island setup screen and the flag.
   It hooks into the island program's main loop, input and VBlank handler.
4. `builder/NOTES.md` has the full reverse-engineering notes: addresses, data formats and the reasons behind each
   patch.

The web page runs the same Python in the browser with [Pyodide](https://pyodide.org), so the page and the command
line produce byte-identical ROMs.

## Project layout

- `web/`: the web page (static: `index.html`, a worker running Pyodide, the packaged builder in `web/py/`)
- `builder/`: the ROM builder
  - `make_rom.py`: the entry point
  - `build_rom.py`: patches and hooks
  - `island_gen.py`: islands
  - `rvz.py`: disc images
  - `mod/`: the C mod
  - `NOTES.md`: development notes
- `builder/headless/mgbah.c`: the small headless mGBA driver used for automated testing (it builds against
  libmgba)

## Credits

- [Pyodide](https://pyodide.org) runs Python in the browser.
- [fzstd](https://github.com/101arrowz/fzstd) decompresses zstd RVZ images in the browser.
- [mGBA](https://mgba.io) was used for testing.

Dolphin's documentation of the RVZ format made reading disc images possible.

## Disclaimer

This is an unofficial fan project, not affiliated with or endorsed by Nintendo. The repository contains no game
code or data, apart from the short byte patterns and message snippets the builder uses to find its patch sites.
The ROM is assembled on your computer from the disc you provide. Please only use discs you own.
Animal Crossing is a trademark of Nintendo. The screenshots show the resulting game for illustration.
