# Animal Island, standalone

Animal Crossing for the Nintendo GameCube (2001–2004) contains a Game Boy Advance minigame, **Animal Island**.
You connect a GBA to the GameCube with a link cable. Then your islander goes to a tropical island on the GBA.
The minigame operates only while the GameCube sends it through the link cable.

This project makes a **standalone GBA ROM** of the minigame from your Animal Crossing disc. The ROM operates in GBA
emulators and on flash carts. A GameCube is not necessary. The ROM also adds functions that the minigame did not
have: island selection, a bag of tools, a collection, saves, and a flag that you draw.

**▶ Make your ROM: https://grouchoglasses42.github.io/animal-island/**

The builder operates in your browser. Your disc stays on your computer. This site does not contain game data.

| | |
|---|---|
| ![Title screen](web/screenshots/title.png) | ![Island selection](web/screenshots/setup.png) |
| **Like a real cartridge.** The ROM starts at the title screen. It does not use a GameCube, a link cable or the “Transmitting…” box. | **Select your island.** When you start a new game, select one of 16 island layouts and one of 18 islanders. |
| ![Set the time](web/screenshots/time.png) | ![Day and night](web/screenshots/evening.png) |
| **Set the time.** When you start a new game, the game asks the time. If there is a real-time clock, the island follows that clock. | **Day and night.** The light on the island changes with the time of day. In the evening, the light is red. |
| ![The bag](web/screenshots/bag.png) | ![Burying](web/screenshots/bury.png) |
| **A bag of tools and fruit.** Press B to give tools and fruit to your islander. You buy each golden tool one time with Bells. | **Bury items.** Plant fruit trees, or bury spare finds. Your islander can find them again. |
| ![Collection](web/screenshots/collection.png) | ![Flag editor](web/screenshots/editor.png) |
| **Your collection.** Press A on your house. Find all 17 special items to complete the collection. Sell spare items for Bells. | **Draw your flag.** The ROM uses the pattern editor of the Able Sisters from your disc. The grid is 16×16, the same size as the flag. |
| ![Your flag on the island](web/screenshots/flag.png) | ![Saving](web/screenshots/save.png) |
| **Your flag is on the island.** The ROM saves the design with your island. You can change the design at any time. | **Save at any time.** Press START to save and go back to the title screen. |

## Differences from the original

The builder makes the ROM from the minigame on your disc. It makes these changes:

- **Standalone**
  - The ROM starts like a cartridge. There is no GameCube transfer and no “Transmitting…” box.
  - The functions that operate only with a GameCube are removed: Sleep Mode, Trade Islands and autosave.
- **New game**
  - You select the island layout and your islander on the GBA.
  - To delete your save, hold L+R on the title screen and press A.
- **The bag (B)**
  - The bag contains tools (net, fishing rod, shovel, axe), their golden versions and fruit.
  - Give these items to your islander, or put them on the ground.
  - You buy each golden tool one time with Bells.
  - On the Bury tab, you plant fruit trees and bury spare finds.
  - When you hold an item, press B to put it back in the bag. You can also put back the tools that your
    islander left on the ground.
- **Collection and Bells**
  - Press A on your house to see your collection.
  - All the items that your islander catches or finds go into the collection. Find all 17 special items to
    complete it.
  - You can sell spare items for Bells. Press A on a bag of Bells on the ground to collect it.
- **Time of day**
  - When you start a new game, the game asks the time.
  - If your emulator or cartridge has a real-time clock (RTC), the time of day follows that clock, also when
    the game is off. The game only reads the clock. It does not change the clock.
  - If there is no clock, the time of day goes forward only while you play.
  - Press SELECT to change the time. The bag (B) shows the time at the top left.
  - Sometimes it rains. The weather can change each 6 hours, but it changes only when you start the game. The rain
    does not change the game. By default, it rains 20% of the time. You can change this value on the web page.
  - In mGBA, the clock is off for this ROM. To use it, open Tools > Game Overrides and select "Realtime clock".
  - On the Analogue Pocket, the GBA core by mincer-ray (openFPGA) turns on the clock for this ROM. The older GBA
    core by Spiritualized has no clock. With that core, the time goes forward only while you play.
- **Tree growth**
  - A tree grows in 7 steps from sapling to fruit.
  - By default (the "Original" setting), a tree grows one step each day of the game clock, as in the GameCube
    game. If the game follows a real-time clock, the trees also grow on the days when the game is off (7 steps
    at most). This is for a relaxed game: play a little each day.
  - With the Fast, Standard and Slow settings, each step is a few minutes of play. You can set this time.
- **Flying objects**
  - By default (the "Original" setting), a flying object comes 3 to 6 minutes after the last one, at the
    original speed.
  - With the Fast, Standard and Slow settings, a flying object comes approximately each 30 seconds. It flies
    3 times faster and is easier to catch.
- **Saves**
  - Press START to save to SRAM. The game then goes back to the title screen.
- **Your flag**
  - Press A on the flag to open the pattern editor of the Able Sisters. This editor is also on the disc.
  - Your 16×16 design is on the island flag. You can change it at any time.

## Discs that you can use

You can use the European release of Animal Crossing (**GAFP01**), in English, in one of these formats:

- `.rvz`, uncompressed or zstd (the default format of Dolphin)
- `.iso` / `.gcm`
- `.ciso`

At this time, you cannot use the North American release (GAFE01). Its GBA programs are a different build, and
each patch uses the exact addresses of the European build.

## Make the ROM from the command line

The builder uses only Python 3 and its standard library. To make a ROM, type these commands:

    cd builder
    python3 make_rom.py "Animal Crossing (Europe).rvz" "Animal Island.gba" --seed 7

To see all the options, type `python3 make_rom.py -h`. The options set these values:

- the prices
- the Bells at the start
- the time for each tree growth step (`--day-minutes`; 1440 = one step each day of the game clock)
- the flying objects (`--fly-wait` and `--fly-random`: seconds; `--fly-fast`: 3 times faster, easier to catch)
- the rain (`--rain`: percent of the time with rain; 0 = never)
- the items in the bag
- the grass pattern (`--grass 0|1|2`: triangles, squares, circles)
- the seed (it sets only the island that the setup screen shows first)

To read a zstd RVZ file, install the `zstd` command.

The mod (`builder/mod/*.c`, compiled into `mod.bin`) and the assembly hooks (`builder/prebuilt/hooks.json`) are
prebuilt. To change them, you must have the `arm-none-eabi` toolchain. When you change their source, the builder
compiles them again automatically.

After you change the builder, type `python3 make_web.py <disc>`. This command updates the copy of the builder in
the web page. For more data, refer to `web/README.md`.

## How the builder operates

1. The builder reads the disc image and finds the minigame in `foresta.rel`. The minigame is two GBA programs,
   packed with LZ77: a loader and the island program. The pattern editor is packed in the same way.
2. The builder unpacks the programs and changes them:
   - The loader does not wait for the GameCube. It starts the island program immediately.
   - The builder makes an island from the data on the disc (layouts, islanders, items). It writes the island at
     the location where the GameCube put it.
3. A mod in C adds the bag, the collection, saves, tree growth, the island setup screen and the flag. The mod
   connects to the main loop, the input and the VBlank handler of the island program.
4. `builder/NOTES.md` contains all the reverse-engineering notes: addresses, data formats and the reason for each
   patch.

The web page runs the same Python code in the browser with [Pyodide](https://pyodide.org). Thus the web page and
the command line make the same ROM, byte for byte.

## Project layout

- `web/`: the web page. It is static: `index.html`, a worker that runs Pyodide, and the builder package in `web/py/`.
- `builder/`: the ROM builder
  - `make_rom.py`: the entry point
  - `build_rom.py`: patches and hooks
  - `island_gen.py`: islands
  - `rvz.py`: disc images
  - `mod/`: the C mod
  - `NOTES.md`: development notes
- `builder/headless/mgbah.c`: a small headless mGBA driver for automatic tests. You build it with libmgba.

## Credits

- [Pyodide](https://pyodide.org) runs Python in the browser.
- [fzstd](https://github.com/101arrowz/fzstd) decompresses zstd RVZ images in the browser.
- We used [mGBA](https://mgba.io) for the tests.

The RVZ documentation of Dolphin made it possible to read disc images.

## Disclaimer

This is an unofficial fan project. Nintendo did not make or approve it. The repository does not contain game code
or game data. It contains only short byte patterns and message parts that the builder uses to find its patch
locations. Your computer makes the ROM from the disc that you give. Use only discs that you own.
Animal Crossing is a trademark of Nintendo. The screenshots show examples of the result.
