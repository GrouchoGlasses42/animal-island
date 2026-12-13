# Animal Island standalone — development notes

Disc: `Animal Crossing (Europe) (En,Fr,De,Es,It).rvz` (GAFP01). Status: standalone ROMs work in all 5 languages.
They have real island contents (layout items, islander that walks out of their house), and builds are reproducible per seed.

```
python3 make_rom.py <disc.rvz|.iso> out.gba [--lang Eng|Frn|Gmn|Itl|Spn] [--seed N] [--inventory rod,apple,...]
                    [--bury coconut,apple,...] [--day-minutes 3]
                    [--left 0-3 --right 0-3 --islander 0-17 --grass 0-2 --weather 0|1]
                    [--island-name X --town-name Y]
```

## Where things are on the disc (per language, inside `tgc/forest_<Lang>_Final_PAL50.tgc`)
- `foresta.rel.szs` (Yaz0 REL) `.data`: `aBTD_island_ldr`, `aBTD_island_prg` (GBA loader/program), `npc_looks_table`.
- `forestd.rel.szs` `.data`: `npc_def_list` (6 bytes/NPC: cloth, catchphrase string idx, umbrella), `npc_grow_list`
  (2 = islander). forestd has no `.rodata`, so its `.data` is REL section 4 (`rel_section_index`).
- Symbol offsets come from the `.map` linker maps shipped on the disc.
- `forest_1st.arc` (RARC): `data/fgdata.bin`, the acre item templates (0x206 bytes each: fg_id, 16×16 items BE, 4 haniwa bytes).
- `forest_2nd.arc`: `d_bg_island_sch.bin` (grass, 3 × 0x1000), `d_obj_npc_stock_sch.bin` (islander sprites, 0x1000 each),
  `d_obj_npc_stock_scl.bin` (palettes, 0x20 each), `npc_name_str_table.bin` (8-byte names by NPC index).
- `forest_1st_script.arc`: `data/string.bin` (BMG; catchphrases indexed by npc_def_list).
- GameCube data is big-endian: the GBA struct is little-endian (swap 32-bit words in textures, 16-bit in palettes).

## How the GameCube → GBA transfer works
1. The GameCube boots the **loader** (multiboot). It decompresses to 0x02018000 and shows the title ("Transmitting…").
2. The GameCube sends the **program** (compressed, to 0x02000000) and then the **island** (`Island_agb_c`, 0x3980 bytes,
   to **0x0203B000**). The loader then waits for A (loader state 5) and jumps to 0x02000000.
3. The program decompresses itself to 0x02018000. At boot it copies the island from 0x0203B000 into its buffer
   (0x020102A0, pointer at 0x03001B40), loads the grass, islander sprite and palette into VRAM, and builds the island.
   The program also relies on graphics the loader left in VRAM: **booting the program alone gives a blue screen.**

## Standalone ROM (build_rom.py)
The program is unmodified. The only patch is in the loader's state 0 ("wait for the GameCube"). There, an ARM hook in
ROM copies the compressed program to 0x02000000 and the island to 0x0203B000, then sets loader state 5.
The ROM entry copies the decompressed, patched loader to 0x02018000 and jumps there.
The patch points are found by signature (`sigs.py`). They are identical in all 5 PAL languages:
state var 0x0300087E, state-0 handler 0x02018E1C, epilogue 0x02019000.

## Mod code (mod/: inventory.c, save.c, world.c; built with devkitARM, linked at 0x08005000)
Hooks into the program (all in build_rom.py; code layout identical in all 5 languages):
- **B in the zoomed view → inventory** (0x0201DAEA, after the game's own B checks). Give tab: item into the hand.
  Bury tab: the configured fruit (plants its tree's sapling), then every special find the player owns 2+ of
  (free; buried as a crack, the count drops by one and never below 1). No Bells, no generic furniture.
  L/R switches tabs.
- **Main loop per-frame sound call (0x0201A1A0) → tick()**: growth days, autosave, collecting the islander's finds.
- **Main loop key read (0x0201A10E) → input_hook()**: SELECT with an item in hand stores it in the collection; with an
  empty hand opens the collection screen (pages of 24, L/R). The game never sees that SELECT.
- Veneers live in the old zoom-B exit code (0x0201DAFC-0x0201DB1B); their literals in 0x0201DB24/28.
  0x0201DB1C/20 must stay: the B checks before the inventory call read them.
- **Dig patches** (4 halfwords in the dig routine): what the islander digs up comes to the surface instead of staying buried.
- **Sleep Mode off**: after 5 min without input (or SELECT) the game asked "Enable Sleep Mode?", took no answer within
  10 s as Yes and slept (swi 3 in the main loop, flag shadow+0x850 = 0x101, woken by L+SELECT → "Disable Sleep
  Mode?"). The prompt check 0x0201A7BC now returns 0 (`SLEEP_PATCH`). Messages: table 0x02035750 (big-endian offsets
  from 0x02034F8C), 21/22/23 = enable / how to disable / disable.
- **Trade Islands off**: overview B set shadow+0x84C from 'new presses & 2' at 0x0201C0E0 (mask → 0). The
  "Trade Islands (B)" label sits in the loader's BG1 map (0x02031C1C, 64x64 screenblock order, rows 48-50 cols
  52-60), which the program keeps on screen; build_rom blanks it in the loader copy.
- **Title "Transmitting..." box**: BG1 tiles 0x150-0x156 + end cap 0x19F; the loader state-0 hook clears them.
- **B while holding = put back** (input_hook): an item taken from the inventory leaves the hand (fruit price
  refunded; mod_vars.hand_src/hand_paid remember it until the hand is empty), and so does any tool, even one the
  islander left on the ground (tools are unlimited); anything else picked off the ground goes back
  to its tile (cursor +0x29 tile z*16+x, +0x28 acre). The game reserves that tile as 0x7777 in the live map while
  the item is in the hand; whenever the mod empties the hand (put back, SELECT, Bell bags) it frees it again.
- **New game setup** (inventory.c setup_open, world.c build_island): with no save, the first time the zoomed view
  shows, "Choose your island" picks the layout (16) and the islander (18, head + body sprites: sheet is 32 tiles
  wide, head = tiles 64/65/96/97, body = 80/81/112/113, drawn 9 px apart), then builds the island into the live
  buffer, saves and restarts. Data: island_gen.setup_blob at ROM 0x64000 (8 acre templates, islander records,
  sprite sheets, palettes). The whole island is shown, drawn from the game's own graphics: BG2 becomes an 8bpp
  layer (450 tiles at 0x06008000, map 0x0600F800; register copies at 0x0300236C.. set so the VBlank IRQ keeps it),
  ground from the program's maps (0x0202D3E4 left / 0x0202B3E4 right + v*0x800), item layer from the program's map
  builder 0x0201D184 run on the previewed island, scaled 15/32; palms (sprites 646 @-24,-59 + 578 @-8,-23), house
  roofs and the flag are drawn from their sprite tiles (sprite palettes 0/3/4/7 copied to BG banks 12-15). One
  render takes ~1 s, so it waits until browsing pauses, then fades the picture out (BLDCNT 0xE4 on BG2 + backdrop,
  BLDY via the copy at 0x0300236E), draws it in the dark and fades it back in. The zoomed-out view is generic art (same for every layout).
- **Delete**: hold L+R while pressing A on the title (~0.5 s: hook_prg_start samples the keys into 0x0203FFFC) ->
  "Delete your island and start over?" -> both slots erased, restart, setup. The overview runs with sprites off
  (DISPCNT bit 12): menus switch them on and use a ">" pointer there (the hand graphic isn't loaded).
- ROM layout now: mod code 0x5000-0x8000, setup data 0x64000, font 0x7C000.
- **Collection via the player's house** (input_hook + world.c on_player_house: house tile + its 0xFFFF footprint +
  the roof row): A with an empty hand opens the collection ("COLLECTION" title; counts only for the selected kind),
  A with a find / Bell bag stores it. SELECT does nothing.
- **Menus keep the game's sprites** (roofs, palm crowns, islander are sprites): menus draw into a logical OAM in
  scratch (+0x2400) and present() merges it into the slots the game isn't showing (disabled or parked off screen);
  the game's own hand (tile 734) is hidden. ~21 game sprites at most, slots <= 28. The setup screen hides them.
  Menu sprites must come first in OAM: a game sprite seen through a transparent part of a lower-numbered menu
  sprite is drawn with the menu's priority 0, above the dimming BG0.
  The game's sprites are taken from hardware OAM when a menu opens, not from its shadow list: B opens the
  inventory from inside the game's frame, when the shadow list is half rebuilt (palms/roofs went missing).
- **Held-item sprite**: flag 0x03003710+0x419 makes the game draw the held-item object (set on pickup, never
  cleared by the game). clear_hand clears it, otherwise a blank 16x16 sprite showed at (0,0).
- **First start**: load_island sets NEW_GAME (0x0203FFF8) when there's no save. vblank_hook (hooked on the VBlank
  IRQ's last call 0x02018332 -> 0x02019D38, veneer in the dead "Trade islands?" handler 0x0201B6E4) then forces
  fade-to-black + sprites off after every register upload; boot_check presses A on the overview to zoom in, and
  the setup screen opens and fades in (it clears NEW_GAME and restores DISPCNT/BLDCNT directly: the IRQ only
  uploads the register copies while the game's main loop runs).
  The blackout is silent too (blackout_sound, from vblank_hook and tick, which runs right after the sound engine's
  frame update): SOUNDCNT_X master off, so the engine (which re-enables tone channels every frame) can't be heard;
  SOUNDCNT_L/H (volumes are cleared by the master switch) are saved once and restored when the setup fades in.
  Before frame ~31 after the title the engine isn't running yet (sample DMA/timer off), so nothing leaks.
- **After the setup screen: straight into the island** (no title). The setup screen fades to white, sets SRAM byte
  0x3FF0 = 0xA5 (unused end of slot 0) and restarts. _start sees it and patches the loader copy so its start-up
  sets BLDCNT 0xBF / BLDY 16 (literals 0x02018B5C: 0x441, 0x81C, 0x1008 -> 0xBF, 0x81E, 16): the title is white
  from its first frame. load_island clears the byte and returns 1; the state-0 hook then writes white and jumps
  to state 7's "start the program" call (0x02018FBA, skipping the A press and the white fade). NEW_GAME = 2: white +
  silent while boot_check presses A on the overview; when zoomed, NEW_GAME = 3 fades in from white over 16 VBlanks
  (BG0, an alpha-blended overlay, is hidden while the blend mode is brightness).
- **Bell bags**: picking one up with A adds it to the Bells at once (input_hook), no SELECT needed.
- **Loader state 0** calls load_island(): newest valid save slot, else the island in ROM.

Saving (save.c): 32 KB SRAM ("SRAM_V113" tag), two alternating slots 'AIS3' | seq | checksum | day | day_frame |
bells | unlocked | counts[18] at +0x20 | island at +0x60. **No autosave: START saves** (hand empty; with an item in
hand START gives the error sound) after a "Save and return to the title?" Yes/No prompt, then returns to the title
like a power-on: IME off, DMA off, RegisterRamReset(0xFF) (RAM too: the sound engine assumes BIOS-cleared RAM),
SOUNDBIAS = 0x200 (boot value; RegisterRamReset leaves it at the game's 0x4200), SoftReset from ROM. With only
RegisterRamReset(0xFC) the music was corrupted after the restart. load_island() (loader hook) clears the mod-vars magic so tick() re-reads bells/collection/day from the save.
The island is the game's live buffer with the current time of day (frames since midnight at 0x03001B60) written
into renew_time. Mod state (struct mod_vars) lives at 0x03007000.

Collection goal (English only for now): the islander's special finds 0xFEA1-0xFEB2 are placeholders the GameCube
resolved at random (m_shop.c mSP_SelectRandomItemToAGB_Unit): FEA1 common/FEA2 rare/FEA3 event-or-lottery/FEA5 island
furniture, FEA4 island NES game, FEA6 fossil, FEA7 K.K. song, FEA8 gyroid, FEA9 umbrella, FEAA/FEAB carpet, FEAC/FEAD
wallpaper, FEAE/FEAF shirt (common/rare), FEB0 a hole (not an item), FEB1 flower seeds, FEB2 trash. The collection screen
(SELECT) shows the 17 real ones with checkmarks, counts and names; Bell bags stored with SELECT add to a Bells total.
Loot patches make fossil (dig), K.K. song (fishing row 2, net groups 2/3/6/7) and flower seeds (dig; record 14
repurposed) obtainable. Flying objects: first after 30 s, then 5 s after the previous one leaves, 3x faster (~25 s
crossing) → about one every 30 s; catch range 32 px. Net catches happen in islander action 16.

Dig loot: the dig routine looks the buried tile's internal type up in 13 entries at 0x0203404A
(type, DIG_ROWS byte offset per islander state 0-3) and rolls a random record from that row; the buried item
itself never comes back. Types: FEA1-FEA4 → 1, FEA5 → 85, FEA6 fossil → 0, FEA7 K.K. → 84, FEA8 gyroid → 2,
FEA9 umbrella → 77, FEAA/B → 82, FEAC/D → 83, FEAE/F → 14, FEB1 seeds → 86, FEB2 trash → 15. The caller (0x020233CC) also filters by type (1, 2, 8-11, 14, 66-68, 82, 83, 85;
15 = "nothing": 0x0201FB84 puts one of 9 items from 0x02033F68 there). Fossil, K.K., umbrella, seeds and trash have
no row, so the Bury tab buries them as a Bell bag (inventory.c `buried_as`): fossil/K.K. → 30,000 row, seeds →
10,000, umbrella → 1,000, trash → 100. The live map holds the plain type for buried tiles too (no flag).
When he digs (only with a shovel, +0x8D 3/7, and +0x78 == 0): walking past a buried tile with a valid item
(0x02020930 checks the deposit bit, type not 0xFFF/0x3333/0x7777, info +8 != 0xFFF) he digs it 50% of the time
(25% if +0xA1 == 1); otherwise, on free ground, ~6% per check he digs the next tile (0x02021302; finds junk). Both go
through 0x0201F0E4 (dig at tile offset: goal +0x99 = 0x60/0x70, target +0x10/+0x14, tile +0x7A), then action 17 → 18.
So a buried find is dug when his wandering takes him past it; nothing attracts him to cracks.
Note: the island is copied from 0x0203B000 when play starts, so memory writes on the title screen are lost.

Islander mood: +0x93 (0-6) picks the loot state +0x90 = table 0x020338AC[mood] (6 → 3, 0 → 2, 1-5 → 0; 1 also
set elsewhere). In play he is in mood 6 (state 3) ~80% of the time and state 1 ~8%. State 3's dig columns never
reach the fossil / seeds (cols 14/15 = state 1), so patch_loot also puts the fossil in fishing row 3 (normal rod),
seeds in fishing row 3 (golden rod) and in net groups 3/7 (replacing trash / junk 0x2512).
Drop timing: the game ignores A for ~25 frames after an item enters the hand (cursor +0x25 countdown); the drop
target is the held-item sprite (0x03004838) + 8.

Islander finds → collection: anything entering his pocket (+0x64, 5 slots) while fishing (action 14) or netting (15),
or within 5 s after digging (18), is moved to the collection once he walks again (action 3). Other things he picks up
(action 6) stay in his pocket (original behaviour).

Growth (world.c, once per day; 1 day = --day-minutes, default 3): each tree item advances one step
(sapling → 3 growing stages → 3 bare stages → fruit; palms 0x854-0x85B, fruit trees 0x805-0x82C in blocks of 8);
palm stumps (0x70-0x73) disappear. Tree visuals are tree objects (30 × 0x30 at 0x03003C00; kind = item info +2:
fruit trees 3-6 growing/bare, 7-11 fruiting; palms 14-17, 18 fruiting; saplings/stumps 0 = BG only), so a change
re-initialises the tile's object with 0x0201E418(slot, kind, tile, acre) (slot in-use bytes at 0x03003710+0x44D).

Islander internals (object 0x030041A0): +0x87 action (3 walk, 6 pick up, 12 eat, 14 fish, 15 swing net, 18 dig),
+0x8D held tool (net 1, axe 2, shovel 3, rod 4; golden +4), +0x90 state (0-3, selects loot rows), +0x76 flying-object
spawn countdown (~10000 frames first, ~16000 after), +0x38/+0x3C flying-object target, +0x5A/+0x64 pockets.
Loot: dig 0x0201F8E4 (13 eligible buried types; golden shovel +16 rows; fruit surfaces), fishing 0x0201F018 (64-entry
table 0x020338E4; golden rod +8), net spawner 0x02020D90 (kind index +20 with golden net). Special loot 0xFEA1-0xFEB2
(table 0x020344AC) are placeholders the GameCube resolved (furniture, NES game, gyroids, "presents").
Item info record (12 bytes at 0x0202F7E4 + type*12): +0 ground BG entry, +2 tree kind, +4 OBJ icon, +8 class.
Hand/cursor object 0x03004B80: +0/+4 world 24.8, +0x10/+0x14 drop-check target px (the check also refuses river/water
tiles, which are 0 / 0xFFF like free land), +0x1A held item, +0x1F state
(1 idle, 3 holding); held-item sprite object 0x03004838.
Taking an item from the bag (inventory.c `give`) fakes a pickup: it fills the hand and calls the game's held-item
setup 0x02026388. That routine thinks the item came off tile +0x1E (CUR_TILE, in the acre of the cursor's x) and
clears it (0x0201F648: item 0, item-layer BG 0x200; 0x020262C4 redraws the neighbours). +0x1E is only the last
tile the player pressed A on, so after A on the islander's cottage (calling him out) or the player's house, the
next tool from the bag deleted that house from the island (seen by players as "the house is in the sea" after a
reload, the islander homeless). `give` now points +0x1E/+0x28/+0x29 at an empty tile in the cursor's acre (under
the cursor if empty). Never tile 0 of the left acre: the holding handler (0x0202644C) drops the item when the
halfword +0x28 (acre | from tile << 8) is 0, which is why, after power-on (+0x1E = 0), a first take from the bag
used to vanish. `repair_island` (load_island) puts back houses / flag / boat / sign missing from a save's item
map at their layout tiles. Repro: bot with the axe in its tool rotation (it calls the islander out with A on
the cottage), or A on the cottage, then take a tool from the bag (scratchpad e2e.py).
Palms disappear for an original reason: the islander chops them with the axe (palm -> 0x858 -> stump 0x73);
the growth step removes stumps (world.c), so they only come back if the player plants coconuts (Bury tab).

## Island contents (island_gen.py)
- Layout: `bg_data[0]` = left variant 0–3, `bg_data[1]` = right variant 0–3. The items are the templates
  FG 0x18E/0x191/0x193/0x195 (left) and 0x18F/0x192/0x194/0x196 (right): flowers, palm trees, cottages (0x5850 player,
  0x5851 islander), flag 0x584E, boat 0x584F, sign 0xA012.
- Islander: `npc_idx` 0–17 (GBA order = `ISLANDER_NPC_IDX`). The record is filled like `mNpc_SetDefAnimalInfo`. Home = the 0x5851 cottage.
- The islander stays inside until the player clicks their house (A on the house in the zoomed view).
- Time of day comes from `renew_time` (+0x193C). Checksum: byte +0x397F makes the sum of all bytes ≡ 0 (excluding +0x14..+0x23).

## Tools
- `rvz.py` (RVZ / ISO / GCM / TGC), `rarc.py`, `bmg.py`, `extract_island.py`, `disc_data.py`, `gbalz.py`
- `island_gen.py`, `build_rom.py`, `sigs.py`, `make_rom.py`
- `headless/mgbah` + `hl.py`: headless mGBA (`untilchange ADDR LEN` finds the instruction that writes memory) (built against mGBA 0.10.5's libmgba; optional MGBAH_BIOS=path boots a BIOS file) for screenshots, keys
  and memory. `play.py` opens the house automatically. `sheet.py` makes contact sheets.
- `gdbrsp.py`: client for the mGBA app's GDB stub (watchpoints; flaky). `slice_listing.py` slices objdump listings.

## Flag pattern editor (done)
The Able Sisters' GBA pattern editor is on the disc: foresta.rel `aNNW_client_ldr` (0x8B48, LZ77 -> 0x1B788) and
`aNNW_client_prg` (0xAD44 -> 0xFCA8), packed like the island (multiboot header, LZ77 stub at 0x168, both decompress
to 0x02018000). Loader: state var 0x0300086E, state0 0x02018D68, real dispatcher epilogue 0x02018F26
(sigs.loader_points finds another function's), start-program call at entries[7]+0x12 = 0x02018EF6. The program keeps
0x030023F0 -> 0x0203B000 (received data), 0x030023E8 -> 0x020102A0 (8 designs being edited), 0x030023EC -> 0x020113A0.
- Design = 0x220 bytes: name[16] (0x80 = blank), palette index at +0x10, 32x32 4bpp pixels at +0x20 as 4x4 GBA tiles.
  16 palettes of 16 colours at 0x02026030 in the program; build_rom copies them to ROM OFF_FLAG_PALS (CFG.flag_pals).
  The island keeps the flag design at island +0xD00 (ends at 0xF20 where the islander record starts).
- Flow: A on the flag -> "Edit the flag design?" -> save, SRAM 0x3FF1 = 0xB6, reset. `_start` sees 0xB6 and boots
  the editor loader instead; `hook_nnw_state0` copies the program, `prepare_editor` puts the saved flag in slot 1 of
  the 8 slots at 0x0203B000, and the program starts. After START -> Yes the program reaches (originally after name entry) 0x0201CBF0
  (hooked: `nnw_done`, slot in r9, name in r4) -> `editor_store` writes the design to SRAM (island +0xD00, checksums),
  sets 0x3FF0 = 0xA5 (skip the title, white fade-in) and resets. SELECT = Sleep Mode prompt; its main-loop block
  0x0201A110 is hooked to `nnw_quit` (no save, 0x3FF0 = 0xA5, reset). Editor messages rewritten (NNW_MSGS,
  NNW_SLEEP_MSGS): instructions, "Leave the editor?", "Back to the island. The flag stays as it was."
- One design only: the editor's scenes live in object 0x030031B0 (+0x52 scene, +0x57 requested scene, +0x61 slot;
  1 intro, 2 slot message, 3 slot choice, 4 canvas, 5 "Is this OK?", 6 name, 7 send). The intro's 'request 2'
  (0x0201B716) sets slot 1 and requests the canvas; the canvas's 'request 6' after Yes (0x0201B9F4) goes to
  `nnw_finish` (slot 1, its old name -> nnw_done, no name entry); "Throw it out" (0x0201BA02, was: back to the slot
  choice) goes to `nnw_quit`. The veneers sit in scene 2's code (0x0201B774), which never runs now.
- 16x16 designs (the flag sprite's size): every tool paints through 'set pixel' 0x0201F8B4 (index y*32+x, colour
  cursor+0x87; writes the zoomed canvas in VRAM and the real-size image at 0x020124A0). It is long-jumped to
  `nnw_set_block`, which paints the aligned 2x2 block, except for the fill tool (its only call, 0x0201EC68), which
  reads back what it paints and stays blocky by itself. The canvas grid tile (BG2 tile 5, raw in the loader's char
  block at 0x02029424, DMA'd to VRAM at boot) keeps only its lines at 7 (one cell per tile). `prepare_editor`
  squares up the loaded flag (top-left pixel of each block). Editor input: L = tools, R = colours, cursor = free hand
  at 0x030036B0/B4, canvas pixel index at +0x2C. Test: out/f16_test.py.
- Preview cross (BG2 tiles 9/10/11 over the real-size 32x32 preview at map tiles 2-5): its 2-pixel lines were at
  pixels 14-15, one off the middle. Now at 15-16: tiles 9/10/11 (used only by the cross) are redrawn and tiles
  106-110 (no editor map or screen uses them) hold the halves across the tile edges; both copies of the BG2 map in
  the loader (0x0201D384, 0x0201DB84) are patched. The cross is drawn over the design, as in the original.
- Drawing: the GBA island never draws the design. `flag_frame` (tick) takes the top-left pixel of each 2x2 block into OBJ tile 0x388,
  a white 0x1111 tile at 0x38A backs it (index 0 = transparent), palettes 12 (design) / 10 (backing) are written to
  both OBJ palette RAM and the game's copy at 0x02000200, and the cloth sprites (tiles 790/791) are swapped for
  them. No design saved = the original red flag.
- ROM is 1 MB: mod code 0x5000-0x20000, setup 0x64000, font 0x7C000, NNW loader 0x80000, NNW compressed program
  0xA0000, flag palettes 0xC0000, island compressed program 0xD0000.

## Time of day and the cartridge clock (RTC)
- The program counts frames since midnight at 0x03001B60 (60 a second, hour = /216000), starting from the island's
  renew_time (+0x193C sec, min, hour). Each hour, 0x0201D538 copies 4 colours per hour from the table at
  0x02034ECC into BG palettes 8/9 (1-4); BG0 (the loader's map: tile 0x3D6, solid colour 4 of palette 8) is
  alpha-blended over everything at 6/16 + 16/16 (0x0201D934 sets BLDCNT 0x3E41 / BLDALPHA 0x1006 each frame).
  It only adds light: night = the plain palettes, noon = +152/16*6 grey (the "washed out" look), 17-18 h red.
- rtc.c reads a Seiko S-3511 on the GPIO port (0x080000C4 data, C6 direction, C8 read enable): status 0x63,
  date/time 0x65 (7 BCD bytes). Read only, never set or reset (a flash cart's clock is shared). No clock = the
  addresses read as ROM = never a valid date (month/day 0 or not BCD) -> -1. Read enable goes back to 0 after
  each read, and ROM 0xC4-0xCB holds no code (`_start` branches over it): once the port has been used, mGBA reads
  those addresses as 0, which broke the restart into the editor.
- Save: +0x48 'TIME', +0x4C offset (s, 0..86399), +0x50 bit 0 = follows the clock. Time = clock + offset, set in
  load_island (before the program reads renew_time) and every 10 s in tick (follow_rtc; not across midnight).
  A save set without a clock adopts the first clock it sees (offset = saved time - clock).
- "What time is it?" (ask_time): after "Start a new game?" (B back), once on the first boot of an older save
  (no B), and on SELECT in the game (B cancels). Only 24 glyph tiles (OBJ 0x3E8-0x3FF): the digits use the Bells
  digits, the hint is short.
- Where a clock exists: mGBA only with Tools > Game Overrides > Realtime clock (its auto list is by full game code,
  and those entries force a save type); flash carts with a clock; the mincer-ray openFPGA GBA core for the Pocket
  (and the MiSTer GBA core it is ported from) by the first 3 letters of the game code (cart_quirks.sv: BPE, AXV,
  AXP, BKA, BR4 = RTC). So the header code is GAME_CODE "BKAP": "BKA" switches the clock on there, and no
  emulator or flash cart database knows "BKAP" (the real game is BKAJ: FLASH1M in mGBA), so SRAM is detected.
  Before, the code was the loader's own "AGBJ". The Spiritualized Pocket core has no RTC.
- Test: `MGBAH_RTC=<unix seconds>` in the harness (mGBA HW_RTC override, fake clock from that time; use TZ=UTC).

## Growth and flying-object options
- `--day-minutes` (page: Tree growth): minutes of play per growth step (cfg day_frames). 1440 or more ->
  day_frames 0 = calendar growth (save.c calendar_tick): one step when the game clock passes midnight; with a
  followed RTC, on boot one step per date that passed while off (max 7, sapling to fruit), applied one per frame
  after boot frame 120. The save keeps the date at +0x54 (flags bit 1 = valid; older saves start counting then).
- Flying objects (patch_spawn_rate): countdown after one has gone = wait + (random 0-108) * mult frames, mult =
  random_s * 60 / 108 (the original: 10800 + rand * 100 = 3-6 min). First one after max(wait, 30 s) (original
  10800). `fly_fast` = the speed (24 -> 72) and catch range (16 -> 32 px) patches. Page preset "Original":
  1440 / 180 s / 180 s / not fast (the default on the page and on the command line since 2026-11-30); the
  other presets: 5 s / 0 / fast.

## Rain
- The island's weather byte (+0x193A, 0 clear / 1 rain) is only read: when the island view is set up (BG0
  rain overlay on in DISPCNT, its scroll, rain sound 38 at the view changes). The GameCube sent its current
  weather with the island, so the original rained for a whole visit or not at all. Setting the byte during play
  shows nothing until the next set-up, so the mod chooses the weather in load_island (`rain_at`, save.c).
- Each 6-hour period of a day is rainy or not: a hash of (date * 4 + hour / 6) and the town id, below
  CFG->rain_chance percent (`--rain`, page "Rain", default 20). The same period always has the same weather,
  whatever the reloads. The date: the cartridge clock's day (with the saved offset) when the game follows a
  clock, else the midnights the game clock has passed (mod_vars.midnights, counted in tick in every growth
  mode, saved at slot +0x58 with "RN" at +0x5C; old saves read 0). Without a clock, a rainy period lasts at most
  6 hours of play. `--weather` only sets the ROM island's byte, which every load now replaces.

## Real hardware / real BIOS
- Restarts (save -> title, setup -> island, flag editor in/out, delete) are RegisterRamReset(0xFF) + SoftReset.
  The Analogue Pocket's GBA core runs the official BIOS (/Assets/gba/common/gba_bios.bin is required), and the
  restarts hung there in forced blank (white screen). Cause: the official BIOS's SWI handler and RegisterRamReset
  keep return data on the caller's (system-mode) stack, the game's sp is about 0x03007B2C, and RegisterRamReset
  clears IWRAM below 0x03007E00. The call wipes its own return address, returns to 0 = reset vector, and loops in
  the BIOS for ever. Fix: both restart paths (mod restart(), hooks `nnw_done`/`nnw_quit`) set sp = 0x03007F00
  (the BIOS's own sp_sys, inside the kept top 0x200 bytes) before the call. mGBA's HLE BIOS and the core's
  replacement BIOS (gba_bios.vhd) don't use the caller's stack, so neither showed the hang.
- The restarts also clear IE, acknowledge IF and stop all 4 DMAs first (an earlier guess at the same hang, made
  with the replacement BIOS: harmless, and it keeps a pending IRQ away from the cleared IRQ vector).
- Cold boot from a flash cart menu: the official BIOS clears all RAM at power-on (and the GameCube's multiboot
  always went through it), but a menu (EverDrive GBA) runs after that and can start the ROM with its own data
  left in RAM. The program expects zeroed variables. With junk in EWRAM 0x02018000+ (loader/program area and
  its variables) it showed "You can't use the Game Boy Advance island on the Nintendo GameCube island" instead
  of the island, and a player (EverDrive GBA Pro) saw the islander's house in the sea and no palm trees after
  each power-on with a save. Restarts were fine (they clear RAM). Fix: `_start` does what the BIOS boot leaves:
  IME = 0, DMAs off, IRQ/SVC/SYS stacks 0x03007FA0/0x03007FE0/0x03007F00, RegisterRamReset(0xFF),
  SOUNDBIAS = 0x200, system mode. Test: run to 0x08000000 (official BIOS), fill EWRAM and IWRAM below 0x03007E00
  with random bytes, then continue (scratchpad garbage3.py).
- Test with a real BIOS: `MGBAH_BIOS=path/to/gba_bios.bin` (the official dump, SHA-1 300c20df...3492, kept out of
  the repo; `out/pocket_bios.bin` is the core's replacement BIOS). Scripts must wait ~420 frames at power-on for
  the BIOS logo. Run restart tests with the official BIOS: it is the strictest.
- The seed barely matters now: the setup screen rebuilds the island (build_island copies the ROM island, then
  replaces layout, islander and sheet). What survives from the ROM island: the grass pattern (island +0x10:
  0 triangles, 1 squares, 2 circles; it changes the grass tiles, so it's visible) and the hidden town id. The web
  page asks for the grass and sends a random seed (it only picks the setup screen's first suggestion).
- The island name and town name are never shown by the GBA game (the islander only uses emote bubbles); the
  program copies the town name to 0x03002400, presumably for the link protocol. The web page doesn't ask for them.

## Open items
- Bells economy: a new game starts with --start-bells (default 1,000). Golden tools cost --golden-price once each
  (default 10,000; unlocked bits saved). Fruit costs --fruit-price every time, given or planted (default 500).
  Bell bags can't be buried. A refused purchase plays the error sound, and a failed bury costs nothing. Fruit
  lying on the ground stays free to pick up. Playtest bot: out/bot.py ROM HOURS LOG.
- The islander puts a tool down after ~2 minutes (only on a free tile, 0x02020A60); B puts it away.
- The game's hand drop (0x020259B0) only accepts free (0xFFF) tiles or the item's own reserved origin (0x7777),
  so flowers can't be dropped on. A user report of flowers vanishing under placed items is not reproduced yet.
- Character set: names use the game's charset (e.g. "Orchid|e" = Orchidée). The web UI needs an encode/decode table.
- Cottage interior (`mHm_InitCottage`) is left blank; the flag design is drawn by the player (see above).
- Only PAL GAFP01 is supported. The US disc (GAFE01, tested as .ciso; rvz.CisoImage reads it) has everything at
  the disc root (no TGCs): foresta.rel also holds npc_def_list/npc_grow_list, and the strings are
  forest_1st.arc data/string_data.bin + string_data_table.bin (no BMG). Its GBA programs are a different build:
  88-98% of the code aligns with PAL English at small shifts (+8..+36 bytes, the editor -92..-236), so the ~93
  hard-coded addresses (build_rom.py, mod) could be mapped automatically, then every patch re-verified.
  make_rom refuses non-GAFP01 discs with a message.
- Web page: ../web (see web/README.md). Pyodide runs this Python unchanged in a worker; zstd comes from fzstd
  (rvz.ZSTD hook), the disc is a Python file object over FileReaderSync. The ARM toolchain isn't available there:
  build_rom.assemble() caches its output in prebuilt/hooks.json (keyed by source + symbols; options don't change
  it) and ensure_mod() uses the prebuilt mod.bin. make_web.py refreshes the cache and copies everything to web/py.
  Browser builds are byte-identical to native ones (RVZ plain and zstd, over HTTP and as a Blob), ~1.3 s.
  The test RVZ is uncompressed; the zstd path was tested with a recompressed copy.
