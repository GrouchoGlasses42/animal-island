"""Build a standalone Animal Island GBA ROM from the extracted loader/program and an island blob.

What the GameCube does: boot the loader, send it the program (-> 0x02000000) and the island
(-> 0x0203B000); the loader then waits for A and starts the program, which copies the island from
0x0203B000 at boot. The ROM replays that:
  - loader: its "wait for the GameCube" state instead copies the program and island from ROM and
    jumps to the "press A" state;
  - program: its start stub copies a pre-patched decompressed program from ROM. The only program
    patch replaces the zoomed view's B = "back to overview" with the inventory menu (mod/).

ROM layout (all offsets from 0x08000000):
  0x000000  GBA header (logo/title copied from the loader's own header)
  0x0000C0  ARM bootstrap + hooks
  0x001000  island blob (Island_agb_c, 0x3980 bytes)
  0x004F00  inventory config (game addresses + item list), read by the inventory code
  0x005000  mod code (Thumb, mod/mod.bin: inventory, saving, tick)
  0x008000  original compressed program image (start stub redirected)
  0x020000  decompressed + patched loader
  0x040000  decompressed + patched program

usage: python3 build_rom.py <ldr.bin> <prg.bin> <island.bin> <out.gba>
"""
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gbalz import lz77_decompress  # noqa: E402
from sigs import loader_points  # noqa: E402

ROM = 0x08000000
OFF_CODE, OFF_ISLAND, OFF_INV_CFG, OFF_INV, OFF_PRG_COMP, OFF_LDR, OFF_PRG = \
    0xC0, 0x1000, 0x4E00, 0x5000, 0xD0000, 0x20000, 0x40000      # (mod code: 0x5000-0x20000)
ROM_SIZE = 0x100000
# the Able Sisters' GBA pattern editor (needlework), run for the island flag
OFF_NNW_LDR, OFF_NNW_PRG_COMP, OFF_NNW_PRG, OFF_FLAG_PALS = 0x80000, 0xA0000, 0xB0000, 0xC0000
NNW_EPILOGUE = 0x02018F26       # its loader's state dispatcher epilogue (sigs.loader_points finds another function's)
NNW_DONE_AT = 0x0201CBF0        # its program: a design was named (only on that path): name at r4, slot r9
NNW_DONE_SIG = "0e494a4610014844"   # (where it copies the name into the slot)
NNW_PALS_SIG = "4a2939251b22bc0e1c137a0f960f502b"   # palette 1 of its 16 design palettes (16 colours each)
NNW_SET_PIXEL, NNW_SET_PIXEL_SIG = 0x0201F8B4, "f0b557464e464546"   # paints canvas pixel r0 (all tools)
# the editor's scenes (object 0x030031B0: +0x52 scene, +0x57 requested scene, +0x61 chosen slot): 1 intro,
# 2 slot message, 3 slot choice, 4 canvas, 5 "Is this OK?", 6 name, 7 send. Only slot 1 (the flag) is used:
NNW_REQ = {2: 0x0201B5E8, 3: 0x0201B5F4, 4: 0x0201B600, 6: 0x0201B618}     # 'request scene n' helpers
NNW_INTRO_DONE = 0x0201B716      # intro: bl request 2   -> slot 1, request 4 (canvas)
NNW_KEEP = 0x0201B9F4            # canvas: bl request 6  -> nnw_finish (no name entry)
NNW_THROW = 0x0201BA02           # canvas: bl request 3 ("Throw it out") -> nnw_quit
NNW_VENEERS = 0x0201B774         # scene 2's code (never runs now)
NNW_FILL_CALL = 0x0201EC68                                          # the fill tool's 'bl set pixel'
# the canvas grid tile in the char block the editor loader hands over: lines every 2 pixels (one 16x16 cell per tile)
NNW_GRID_TILE = 0x02029424
NNW_GRID_OLD = bytes.fromhex("00b000b0" * 3 + "bbbbbbbb") * 2
NNW_GRID_NEW = bytes.fromhex("000000b0" * 7 + "bbbbbbbb")
# the cross in the real-size preview (BG2, 32x32 at map tiles 2-5): its 2-pixel lines sat at pixels 14-15, one
# pixel off the middle. Centred = pixels 15-16, across a tile edge: tiles 9/10/11 (only used by the cross) are
# redrawn and five tiles that no editor screen uses (106-110) take the other halves.
NNW_CHARS = 0x02029384                 # the char block (tile 0) in the editor loader
def _tile(rows): return bytes((int(r[x + 1], 16) << 4) | int(r[x], 16) for r in rows for x in range(0, 8, 2))
_V7, _V0, _H = "0000000b", "b0000000", "bbbbbbbb"
NNW_CROSS_OLD = {9: _tile(["000000bb"] * 8), 10: _tile(["00000000"] * 6 + [_H] * 2),
                 11: _tile(["000000bb"] * 6 + [_H] * 2)}
NNW_CROSS_TILES = {9: _tile([_V7] * 8), 10: _tile(["00000000"] * 7 + [_H]), 11: _tile([_V7] * 7 + [_H]),
                   106: _tile([_V0] * 8), 107: _tile([_H] + ["00000000"] * 7), 108: _tile([_V0] * 7 + [_H]),
                   109: _tile([_H] + [_V7] * 7), 110: _tile([_H] + [_V0] * 7)}
NNW_CROSS_MAP_OLD = [[0, 9, 0, 0], [10, 11, 10, 10], [0, 9, 0, 0], [0, 9, 0, 0]]   # map rows 2-5, columns 2-5
NNW_CROSS_MAP = [[0, 9, 106, 0], [10, 11, 108, 10], [107, 109, 110, 107], [0, 9, 106, 0]]
NNW_SLEEP_AT, NNW_SLEEP_SIG = 0x0201A110, "694630880880" # its main loop's Sleep Mode block -> back to the island
# its first two messages (0xCD = new line), rewritten in place for the flag
NNW_MSGS = [(0x02026520, b"Do not turn the power off.", 0x70,
             [b"Draw your island flag,", b"then press START and", b"choose Yes to keep it.", b"SELECT leaves it as is."])]


# its Sleep Mode prompts (SELECT) now mean "leave": the text between start and the first `end` marker is replaced
NNW_SLEEP_MSGS = [(0x02026A95, b"Enable ", b"\xcd\xcd", [b"Leave the editor?"]),
                  (0x02026ACA, b"To disable ", b"\x7f\x04", [b"Back to the island.", b"The flag stays as it was."])]


def nnw_text(prg):
    for addr, old, end, lines in NNW_SLEEP_MSGS:
        o = addr - EWRAM_CODE
        assert prg[o:o + len(old)] == old, f"editor message at {addr:#x} not found"
        e = prg.index(end, o)
        new = b"\xcd".join(lines)
        assert len(new) <= e - o
        prg[o:e] = new + b" " * (e - o - len(new))
    for addr, old, size, lines in NNW_MSGS:
        o = addr - EWRAM_CODE
        assert prg[o:o + len(old)] == old, f"editor message at {addr:#x} not found"
        assert prg[o + size - 1] == 0xCD
        new = b"\xcd".join(lines)
        assert len(new) + 1 <= size
        prg[o:o + size] = new + b" " * (size - 1 - len(new)) + b"\xcd"
ISLAND_DEST = 0x0203B000      # where the loader puts the received island
EWRAM_CODE = 0x02018000
LDR_STATE_READY = 5            # loader: 'program received, press A' state
INV_MAX_ITEMS = 24
HAND_ATTR2 = 0x7000 | 734       # hand cursor sprite: palette 7, tile 734
OFF_INV_ICONS = 0x4A00          # custom tool icons (tiles + palettes), digits, checkmark
OFF_FONT = 0x7C000              # 8x8 font glyphs, then the glyph list and the collection names
OFF_SETUP = 0x64000             # new-game setup data (island_gen.setup_blob), after the decompressed program
GROUND_LEFT, GROUND_RIGHT = 0x0202D3E4, 0x0202B3E4   # program: ground maps per acre variant (4 x 0x800 each)
GROUND_LITS = {0x0201D6B4: GROUND_LEFT, 0x0201D730: GROUND_RIGHT}   # where the map loader reads them
COLL_NAMES = ["Furniture", "Rare furniture", "Prize furniture", "NES game", "Island furniture", "Fossil",
              "K.K. song", "Gyroid", "Umbrella", "Carpet", "Rare carpet", "Wallpaper", "Rare wallpaper",
              "Shirt", "Rare shirt", "(hole)", "Flower seeds", "Trash"]          # 0xFEA1..0xFEB2
LDR_STATE5_BASE = 0x03000020    # loader state 5 ('press A'): r4 = this, A test, then the A-pressed path at +0x10
LDR_STATE5_SIG = "0e4c0f4aa0180188012008400028"
LDR_BLEND_LITS = 0x02018B5C     # loader start-up: BLDCNT copy = [this] (0x441), copy at base+[+4] (0x81C) = [+8] (0x1008)
TITLE_LR = 0x0203FFFC           # set by hook_prg_start: 1 = L+R were held when the game was started
SCRATCH = 0x0203B000            # boot-time island drop zone, unused after boot: menus save state here
ICON_TILE_BASE = 0x3C0          # OBJ tiles borrowed while the menu is open
ICON_PAL_SLOT = 9               # OBJ palettes 9 (normal) and 10 (golden) are unused by the game
TOOL_ICON = {0x2203: 0, 0x2201: 1, 0x2200: 2, 0x2202: 3,          # rod, axe, net, shovel
             0x223C: 0, 0x223A: 1, 0x2239: 2, 0x223B: 3}          # golden versions
GOLDEN = {0x2239, 0x223A, 0x223B, 0x223C}
FRUIT = {0x2800, 0x2801, 0x2802, 0x2803, 0x2804, 0x2807}
KEYS_HELD_OFF = 0x818           # from the shadow register base: keys held last frame (+0x81A = new presses)

# Program addresses (identical code layout in all 5 PAL languages; data addresses are read from
# the literal pools at these code addresses, so they follow each language's build).
PRG_ZOOM_B_EXIT = 0x0201DAEA   # zoomed view: B pressed and allowed -> 'back to overview' code
PRG_ZOOM_B_DONE = 0x0201DB2C   # ... continue with the rest of the frame
PRG_CALL_R0 = 0x020292F0       # 'bx r0' helper
PRG_ITEM_INDEX = 0x02024A84    # item id -> internal type index
PRG_HELD_SETUP = 0x02026388    # set up the held-item sprite after a pickup
PRG_SOUND = 0x02026A20         # play sound effect r0
PRG_MAIN_SOUND_CALL = 0x0201A1A0  # main loop: 'bl 0x02019D44' (per-frame sound update) -> tick trampoline
PRG_FRAME_SOUND = 0x02019D44
PRG_TICK_VENEER = 0x0201DAFC   # dead code after the zoom-B patch (old 'back to overview' handler)
PRG_KEY_READ_CALL = 0x0201A10E # main loop: 'bl 0x02019CB8' (read keys) -> input hook
PRG_KEY_READ = 0x02019CB8
PRG_VENEER_END = 0x0201DB1C    # literals at 0x0201DB1C/20 are still used by the B checks
LIT_ISLAND_PTR = 0x0201A048    # literal: address of the island buffer pointer
MOD_VARS = 0x03007000          # unused IWRAM below the stack (zero during play)
LIT_ISLANDER = 0x0201F934      # literal: islander object
LIT_LIVE_MAP = 0x0201F938      # literal: live per-tile type map
PRG_DROP_CHECK = 0x020259B0    # hand: 0 if an item can be put at cursor+0x10/+0x14
LIT_HAND_OBJ = 0x02026474      # literal: hand sprite object
LIT_TREE_OBJS = 0x0201E518     # literal: tree objects (drive canopy/fruit sprites)
PRG_TREE_INIT = 0x0201E418     # (re)initialise tree object: f(slot, kind, tile, acre)
TREE_SLOT_USED_OFF = 0x44D     # from the live map base: 30 tree-slot in-use bytes
# dig routine (islander + shovel): results that would stay buried (Bells, flowers, special items)
# come up onto the ground instead, so they can be picked up without the GameCube
DIG_PATCHES = [
    (0x0201FAC0, "0349", "1188"),   # ldr r1,=0x1270 (crack)  -> ldrh r1,[r2,#0] (item's ground graphic)
    (0x0201FAFC, "8018", "c046"),   # adds r0,r0,r2 (|0x8000)  -> nop   (left acre live map)
    (0x0201FB3A, "8018", "c046"),   # adds r0,r0,r2 (|0x8000)  -> nop   (right acre live map)
    (0x0201FB68, "0843", "4840"),   # orrs r0,r1 (set buried) -> eors r0,r1 (clear: the tile was buried)
]
LIT_ITEM_TABLE = 0x02026064    # literal: item info table
LIT_CURSOR = 0x02026804        # literal: cursor object
LIT_SHADOW_OAM = 0x02018348    # literal: OAM shadow (VBlank handler)
LIT_IO_BASE = 0x0201833C       # literal: shadow register base
LIT_DISPCNT_OFF = 0x0201834C   # literal: offset of the DISPCNT shadow from the base
ZOOM_B_SIG = bytes.fromhex("1420" "09f0b0f8" "09f066f8")  # movs r0,#20; bl sound; bl ...

# Game code in the header. FPGA cores (MiSTer GBA, the mincer-ray openFPGA GBA core for the Pocket) switch the
# cartridge clock (RTC) on by the first 3 letters: "BKA" is on their RTC list with no other quirk. Emulators and
# flash carts look up the full code: "BKAP" is no real game (the real one is BKAJ), so they detect the SRAM save.
GAME_CODE = b"BKAP"

HOOKS_S = r"""
    .arm
    .section .text
    .global _start
_start:                                 @ ROM entry (header branches here)
    b 1f
    .word 0, 0                          @ 0x080000C4-C9: the cartridge clock's GPIO port. Once the port is used,
1:                                      @ these addresses may read as the port (or as 0 in mGBA), not as code
    @ Start from clean RAM, as after the BIOS boot. A flash cart menu (EverDrive) can start the ROM with its
    @ own data still in RAM, and the program expects zeroed variables (with leftovers in EWRAM it misplaces the
    @ islander's house and the palm trees, or shows the 'can't use the GBA island' message).
    mov r0, #0x04000000
    mov r1, #0
    str r1, [r0, #0x208]                @ IME = 0
    strh r1, [r0, #0xBA]                @ DMA 0-3 off
    strh r1, [r0, #0xC6]
    strh r1, [r0, #0xD2]
    strh r1, [r0, #0xDE]
    msr cpsr_c, #0xD2                   @ the BIOS's stacks: IRQ, supervisor, system (IRQs masked meanwhile)
    ldr sp, =0x03007FA0
    msr cpsr_c, #0xD3
    ldr sp, =0x03007FE0
    msr cpsr_c, #0xDF
    ldr sp, =0x03007F00                 @ (above the area RegisterRamReset clears)
    mov r0, #0xFF
    svc #0x010000                       @ RegisterRamReset: EWRAM, IWRAM, palette, VRAM, OAM, sound, I/O
    mov r0, #0x04000000
    mov r1, #0x200
    strh r1, [r0, #0x88]                @ SOUNDBIAS: boot value
    msr cpsr_c, #0x1F                   @ system mode, IRQs unmasked (IME stays 0 until the game sets it)
    ldr r0, =0x0E003FF1                 @ the flag's pattern editor requested?
    ldrb r0, [r0]
    cmp r0, #0xB6
    beq start_editor
    ldr r0, =LDR_SRC
    ldr r1, =EWRAM_CODE
    ldr r2, =LDR_WORDS
    svc #0x0C0000                       @ CpuFastSet copy
    ldr r0, =0x0E003FF0                 @ going straight into the game (after the setup screen)?
    ldrb r0, [r0]
    cmp r0, #0xA5
    bne 2f
    ldr r1, =LDR_BLEND_LITS             @ then the title starts out white: its start-up sets BLDCNT = 0xBF
    mov r0, #0xBF                       @ (brightness up) and writes 16 to BLDY instead of 0x1008 to BLDALPHA
    str r0, [r1]
    ldr r0, =0x81E
    str r0, [r1, #4]
    mov r0, #16
    str r0, [r1, #8]
2:
    ldr lr, =EWRAM_CODE
    bx lr

hook_ldr_state0:                        @ replaces 'wait for GameCube' in the loader
    ldr r0, =PRG_COMP_SRC
    mov r1, #0x02000000
    ldr r2, =PRG_COMP_WORDS
    svc #0x0C0000
    ldr r0, =ISLAND_DEST                @ island from the newest save, else the ROM default
    ldr r3, =LOAD_ISLAND
    mov lr, pc
    bx r3
    cmp r0, #0                          @ 1 = straight into the game (after the setup screen): screen white,
    beq 1f                              @ then the program right away (what the title does after its A fade)
    ldr r1, =0x04000050
    mov r0, #0xBF
    strh r0, [r1]                       @ BLDCNT: brightness up, everything
    ldr r1, =LDR_TITLE_BASE + 0x820
    strh r0, [r1]                       @ (and the loader's copy of it)
    ldr r1, =0x04000054
    mov r0, #16
    strh r0, [r1]                       @ BLDY: white
    ldr r0, =LDR_START_PROGRAM + 1
    bx r0
1:
    adr r0, zero_word                   @ title: clear the "Transmitting..." box tiles (BG1 tiles 0x150-0x156 and
    ldr r1, =0x06002A00                 @ its end cap 0x19F; nothing else on the title uses them)
    ldr r2, =(7 * 8) | 0x01000000       @ CpuFastSet fill
    svc #0x0C0000
    adr r0, zero_word
    ldr r1, =0x060033E0
    ldr r2, =8 | 0x01000000
    svc #0x0C0000
    ldr r0, =LDR_STATE_VAR
    mov r1, #LDR_STATE_READY
    strb r1, [r0]
    ldr r0, =LDR_EPILOGUE + 1
    bx r0
zero_word:
    .word 0

start_editor:                           @ A on the flag: the pattern editor's loader instead of the island's
    ldr r0, =NNW_LDR_SRC
    ldr r1, =EWRAM_CODE
    ldr r2, =NNW_LDR_WORDS
    svc #0x0C0000
    ldr lr, =EWRAM_CODE
    bx lr

hook_nnw_state0:                        @ editor loader: 'wait for the GameCube' -> its program + the flag design
    ldr r0, =NNW_PRG_COMP_SRC
    mov r1, #0x02000000
    ldr r2, =NNW_PRG_COMP_WORDS
    svc #0x0C0000
    ldr r0, =ISLAND_DEST                @ its 8 design slots (the flag in the first)
    ldr r3, =PREPARE_EDITOR
    mov lr, pc
    bx r3
    ldr r0, =NNW_START_PROGRAM + 1      @ straight in (no title)
    bx r0

hook_nnw_prg_start:                     @ editor program start stub: the pre-patched decompressed program
    ldr r0, =NNW_PRG_SRC
    ldr r1, =EWRAM_CODE
    ldr r2, =NNW_PRG_WORDS
    svc #0x0C0000
    ldr lr, =EWRAM_CODE
    bx lr

nnw_quit:                               @ editor: Sleep Mode chosen = leave without changing the flag
    ldr r1, =0x0E003FF0
    mov r0, #0xA5
    strb r0, [r1]                       @ (next boot: straight into the island)
    b 1f

nnw_finish:                             @ editor: "Is this OK?" Yes -> keep the design in slot 1 under its old name
    ldr r0, =0x030023E8                 @ (no name entry)
    ldr r4, [r0]
    mov r9, #0

nnw_done:                               @ editor: the design in slot r9 was named (name at r4) -> the island flag
    mov r0, r9
    mov r1, r4
    ldr r3, =EDITOR_STORE
    mov lr, pc
    bx r3
1:  ldr r1, =0x04000208                 @ restart (straight into the island) like a power-on
    mov r0, #0
    strh r0, [r1]                       @ IME off
    ldr r1, =0x04000200
    strh r0, [r1]                       @ IE off and IF acknowledged (a real BIOS boot enables IME at once:
    mvn r2, #0                          @ a pending interrupt would jump to the cleared IRQ vector = reset loop)
    strh r2, [r1, #2]
    ldr r1, =0x040000BA                 @ stop the 4 DMA channels (sound FIFO DMA)
    strh r0, [r1]
    strh r0, [r1, #12]
    strh r0, [r1, #24]
    strh r0, [r1, #36]
    ldr r1, =0x03007FFA
    strb r0, [r1]
    ldr sp, =0x03007F00                 @ stack into the top 0x200 bytes that RegisterRamReset keeps: the official
    mov r0, #0xFF                       @ BIOS keeps its return address on the caller's stack during the call
    svc #0x010000                       @ RegisterRamReset
    ldr r1, =0x04000088
    mov r0, #0x200
    strh r0, [r1]                       @ SOUNDBIAS
    svc #0x000000                       @ SoftReset

hook_prg_start:                         @ program start stub: copy the pre-patched decompressed program
    ldr r0, =0x04000130                 @ L+R held while A was pressed on the title: remember it for the mod
    ldrh r1, [r0]                       @ (it offers to delete the save once the game runs)
    mvn r1, r1
    and r1, r1, #0x300
    cmp r1, #0x300
    moveq r2, #1
    movne r2, #0
    ldr r0, =TITLE_LR
    str r2, [r0]
    ldr r0, =PRG_SRC
    ldr r1, =EWRAM_CODE
    ldr r2, =PRG_WORDS
    svc #0x0C0000
    ldr lr, =EWRAM_CODE
    bx lr

    .pool

    .thumb
    .align 2
    .thumb_func
nnw_set_block:                          @ editor: every tool paints through 'set pixel r0' -> paint its 2x2 block,
    mov r1, lr                          @ so designs are 16x16 (what the island flag shows)
    ldr r2, =NNW_FILL_RET               @ (except the fill tool: it reads back the pixels it painted, and a
    cmp r1, r2                          @  fill of a picture made of 2x2 blocks is made of 2x2 blocks)
    beq 2f
    push {r4, lr}
    ldr r1, =0xFFDE                     @ (index = y*32 + x: clear bit 0 of x and of y)
    and r0, r1
    mov r4, r0
    bl 2f
    add r0, r4, #1
    bl 2f
    mov r0, r4
    add r0, #32
    bl 2f
    mov r0, r4
    add r0, #33
    bl 2f
    pop {r4}
    pop {r0}
    bx r0
2:  push {r4-r7, lr}                    @ the original's first 8 bytes, then the rest of it
    mov r7, sl
    mov r6, r9
    mov r5, r8
    ldr r1, =NNW_SET_PIXEL + 9
    bx r1
    .pool
    .arm
"""


def words32(n):
    """CpuFastSet copies in 32-byte blocks; return a word count rounded up to 8 words."""
    return ((n + 31) // 32) * 8


PREBUILT_HOOKS = os.path.join(HERE, "prebuilt", "hooks.json")   # assembled hooks, for builds without the toolchain


def have_toolchain():
    import shutil
    return shutil.which("arm-none-eabi-as") is not None


def assemble(symbols):
    """Assemble HOOKS_S with `symbols`. Results are cached in prebuilt/hooks.json (keyed by the source + symbols),
    so machines without the ARM toolchain (the web page) can build the ROMs the cache covers."""
    import hashlib, json
    defs = "".join(f"    .equ {k}, {v:#x}\n" for k, v in symbols.items())
    key = hashlib.sha256((defs + HOOKS_S).encode()).hexdigest()
    cache = json.load(open(PREBUILT_HOOKS)) if os.path.exists(PREBUILT_HOOKS) else {}
    if not have_toolchain():
        if key not in cache:
            raise RuntimeError("these hooks aren't prebuilt (unsupported disc or options)")
        return bytes.fromhex(cache[key]["bin"]), cache[key]["syms"]
    with tempfile.TemporaryDirectory() as d:
        s, o, b = (os.path.join(d, x) for x in ("h.s", "h.o", "h.bin"))
        open(s, "w").write(defs + HOOKS_S)
        subprocess.run(["arm-none-eabi-as", "-mcpu=arm7tdmi", "-o", o, s], check=True)
        subprocess.run(["arm-none-eabi-ld", "-Ttext", hex(ROM + OFF_CODE), "-o", o + ".elf", o], check=True)
        subprocess.run(["arm-none-eabi-objcopy", "-O", "binary", o + ".elf", b], check=True)
        nm = subprocess.run(["arm-none-eabi-nm", o + ".elf"], capture_output=True, text=True, check=True).stdout
        syms = {line.split()[2]: int(line.split()[0], 16) for line in nm.splitlines() if len(line.split()) == 3}
        code = open(b, "rb").read()
    if cache.get(key) != {"bin": code.hex(), "syms": syms}:
        cache[key] = {"bin": code.hex(), "syms": syms}
        os.makedirs(os.path.dirname(PREBUILT_HOOKS), exist_ok=True)
        json.dump(cache, open(PREBUILT_HOOKS, "w"), indent=0, sort_keys=True)
    return code, syms


def thumb_long_jump(buf, base, addr, target, reg):
    """Overwrite 8 bytes at `addr` (must be 4-aligned) with: ldr rX,[pc,#0]; bx rX; .word target."""
    assert addr % 4 == 0
    o = addr - base
    buf[o:o + 2] = struct.pack("<H", 0x4800 | (reg << 8))       # ldr rX, [pc, #0]
    buf[o + 2:o + 4] = struct.pack("<H", 0x4700 | (reg << 3))   # bx rX
    buf[o + 4:o + 8] = struct.pack("<I", target)


def thumb_bl(src, dst):
    off = (dst - (src + 4)) >> 1
    assert -(1 << 21) <= off < (1 << 21)
    return struct.pack("<HH", 0xF000 | ((off >> 11) & 0x7FF), 0xF800 | (off & 0x7FF))


def thumb_b(src, dst):
    off = (dst - (src + 4)) >> 1
    assert -1024 <= off < 1024
    return struct.pack("<H", 0xE000 | (off & 0x7FF))


def patch_zoom_b(prg, target):
    """Zoomed view: replace 'B -> back to overview' with a call to `target` (Thumb, in ROM).

        push {r3}; ldr r0,=target; bl call_r0; pop {r3}; b done; .align; .word target
    """
    a = PRG_ZOOM_B_EXIT
    o = a - EWRAM_CODE
    assert prg[o:o + len(ZOOM_B_SIG)] == ZOOM_B_SIG, "zoom B handler not found"
    lit = (a + 2 + 4) & ~3                                  # literal slot for 'ldr r0' at a+2
    lit = max(lit, a + 12)
    lit = (lit + 3) & ~3
    code = bytearray()
    code += struct.pack("<H", 0xB408)                       # push {r3}
    code += struct.pack("<H", 0x4800 | ((lit - ((a + 2 + 4) & ~3)) // 4))  # ldr r0, [pc, #..]
    code += thumb_bl(a + 4, PRG_CALL_R0)                    # bl 'bx r0'
    code += struct.pack("<H", 0xBC08)                       # pop {r3}
    code += thumb_b(a + 10, PRG_ZOOM_B_DONE)                # b done
    code += b"\x00" * (lit - (a + len(code)))
    code += struct.pack("<I", target)
    assert a + len(code) <= PRG_ZOOM_B_DONE
    prg[o:o + len(code)] = code


def add_hook(prg, call_site, original, veneer_at, lit_at, target):
    """Redirect `bl original` at call_site to a 16-byte veneer that calls the original, then `target`.

    veneer: push {lr}; bl original; ldr r0,[lit_at]; bl 'bx r0'; pop {r0}; bx r0   (+ .word target at lit_at)
    The old zoom-B handler's dead code has room for two veneers (0x0201DAFC-0x0201DB1B); their
    literals go in its unused literal slots (0x0201DB24/28) because 0x0201DB1C/20 are still read
    by the B checks that run before the inventory call."""
    o = call_site - EWRAM_CODE
    assert prg[o:o + 4] == thumb_bl(call_site, original), f"call {call_site:#x} -> {original:#x} not found"
    assert (veneer_at + 16 <= PRG_VENEER_END or veneer_at == TRADE_PROMPT_FN) and lit_at % 4 == 0
    prg[o:o + 4] = thumb_bl(call_site, veneer_at)
    a = veneer_at
    code = bytearray()
    code += struct.pack("<H", 0xB500)                       # push {lr}
    code += thumb_bl(a + 2, original)
    ldr_at = a + len(code)
    code += struct.pack("<H", 0x4800 | ((lit_at - ((ldr_at + 4) & ~3)) // 4))   # ldr r0, =target
    code += thumb_bl(a + len(code), PRG_CALL_R0)            # bl 'bx r0'
    code += struct.pack("<HH", 0xBC01, 0x4700)              # pop {r0}; bx r0
    assert len(code) == 16
    prg[a - EWRAM_CODE:a - EWRAM_CODE + 16] = code
    prg[lit_at - EWRAM_CODE:lit_at - EWRAM_CODE + 4] = struct.pack("<I", target)


# Collection goal: every special find (0xFEA1-0xFEB2 except the 0xFEB0 hole) must be obtainable.
# Fossil, K.K. song and flower seeds aren't in any loot table, so put them in:
LOOT_RECORDS = 0x02034CDC       # (u16 value, u8 type, u8 flag) x 38; flag 1 = special find (value -> 0xFEA1+..)
DIG_ROWS = 0x020340CC           # 18 rows x 16 record indices
FISH_TABLE = 0x020338E4         # 64 record indices (u16)
NET_TABLE = 0x02033B30          # groups of 5 (u16 type, u16 record)
REC_FOSSIL, REC_KK, REC_SEEDS = 32, 35, 14   # record 14 (a flower nothing uses) becomes 'flower seeds'
SPAWN_SITES = [(0x02022E30, 0x02022DF2), (0x020254D8, 0x020254B8)]   # (base literal, 'movs r1,#100')
# Flying objects. Original: first after 10800 frames (3 min); after one has gone, 10800 + (random 0-108) * 100
# frames (3-6 min). Ours (default): 5 s after the previous one, no random part, the first after 30 s (earlier
# ones keep the islander from coming out). The countdown is 16 bits: wait + random part <= 65535 frames.
FLY_DEFAULT = dict(wait=5, random=0, fast=True)            # seconds, seconds, 3x faster + wider catch range
FLY_ORIGINAL = dict(wait=180, random=180, fast=False)
# flying objects: cross the island 3x faster (~25 s instead of ~80 s) so one comes by about every 30 s,
# and the islander can catch from 32 px away instead of 16
FLY_PATCHES = [(0x02020E08, "1820", "4820"),   # movs r0,#24 -> #72 (speed, left start)
               (0x02020E26, "1820", "4820"),   # movs r0,#24 -> #72 (speed, right start; negated after)
               (0x02020EE4, "4901", "8901")]   # lsls r1,r1,#5 -> #6: catch range 0x1000 -> 0x2000


def patch_loot(prg):
    at = lambda a: a - EWRAM_CODE
    r = at(LOOT_RECORDS + REC_SEEDS * 4)
    assert prg[r:r + 4] == bytes.fromhex("4a085600"), "loot record 14 not found"
    prg[r:r + 4] = struct.pack("<HBB", 16, 1, 1)                        # value 16 -> 0xFEB1 flower seeds
    # (type 1, the furniture leaf: the flower type 86 has item info +6 = 0xFFF, which the game rejects as loot)
    for row in range(18):                                                # digging: 1/16 fossil, 1/16 seeds
        o = at(DIG_ROWS + row * 16)
        assert prg[o + 14] == 12 and prg[o + 15] == 12
        prg[o + 14] = REC_FOSSIL
        prg[o + 15] = REC_SEEDS
    o = at(FISH_TABLE + 2 * 16)                                          # fishing row 2: K.K. song
    assert struct.unpack_from("<H", prg, o)[0] == 12
    struct.pack_into("<H", prg, o, REC_KK)
    # The islander's usual mood (+0x93 = 6 most of the time) gives state +0x90 = 3, whose dig columns never
    # reach the fossil / seeds (state 1 only). Give that state's fishing and net rows a way to them:
    o = at(FISH_TABLE + 2 * (3 * 16 + 3))                                # fishing, state 3: trash -> fossil
    assert struct.unpack_from("<H", prg, o)[0] == 37
    struct.pack_into("<H", prg, o, REC_FOSSIL)
    o = at(FISH_TABLE + 2 * (3 * 16 + 11))                               # golden rod, state 3: trash -> seeds
    assert struct.unpack_from("<H", prg, o)[0] == 37
    struct.pack_into("<H", prg, o, REC_SEEDS)
    patch_loot_state0(prg)


# While he works with a tool the islander is mostly in state 0, whose rows only held furniture, carpet, wallpaper,
# shirt and their rare versions (playtest: 7 kinds never seen in 4 hours). Every find now has a state-0 source on the
# rod or the shovel (the net is no source: its catches are junk 0x2512, coconuts and Bells whatever this table says),
# with the golden rod / golden shovel and buried duplicates (all buried as a 30,000-Bell bag) leading to the rare ones.
# Record numbers: 22-25 furniture/rare/prize/NES, 26/27 carpet, 28/29 wallpaper, 30/31 shirt, 32 fossil, 33 gyroid,
# 34 umbrella, 35 K.K., 36 island furniture, 37 trash, 14 seeds; 126/127 = fish / nothing.
# (entry 4 is practically never rolled by the game's random numbers: a fish goes there)
STATE0_FISH = ([22, 26, 28, 30, 37, 126, 126, 127], [22, 30, 37, 32, 126, 35, 33, 127])      # rod
STATE0_FISH_GOLD = ([23, 27, 29, 31, 37, 126, 126, 127], [25, 36, 34, 24, 126, 14, 31, 127])  # golden rod
DIG_30K = {16: ([23, 23, 22, 31], [26, 28, 23, 36]),          # buried duplicate, state 0 (columns 4-7)
           17: ([24, 23, 27, 29], [27, 29, 25, 24])}          # same with the golden shovel (+16)


def patch_loot_state0(prg):
    at = lambda a: a - EWRAM_CODE
    for off, (old, new) in ((0, STATE0_FISH), (8, STATE0_FISH_GOLD)):
        o = at(FISH_TABLE + 2 * off)
        assert list(struct.unpack_from("<8H", prg, o)) == old, ("fish", off)
        struct.pack_into("<8H", prg, o, *new)
    for row, (old, new) in DIG_30K.items():
        o = at(DIG_ROWS + row * 16 + 4)
        assert list(prg[o:o + 4]) == old, ("dig", row)
        prg[o:o + 4] = bytes(new)


# Sleep Mode: after 5 minutes without input (or on SELECT) the game asks "Enable Sleep Mode?", takes no answer
# within 10 s as Yes, sleeps (swi 3) and on L+SELECT asks "Disable Sleep Mode?". Standalone it's only in the way:
# the check that opens the prompt (0x0201A7BC, its one caller stores the result at shadow +0x84E) returns 0.
SLEEP_PATCH = (0x0201A7BC, "10b5021c", "00207047")     # push {r4,lr}; adds r2,r0,#0 -> movs r0,#0; bx lr


# Overview: B asked "Trade islands?" (link-cable trade with the GameCube). 0x0201C0D8 sets the 'B pressed' flag
# (shadow +0x84C) from 'new presses & 2': the mask becomes 0. The "Trade Islands (B)" label is part of the loader's
# BG1 map (0x02031C1C, 64x64 in screenblock order) that the program keeps showing: blank it, keeping the A button's
# shadow that the B button covered.
TRADE_PATCH = (0x0201C0E0, "0220", "0020")    # movs r0,#2 -> movs r0,#0
LDR_BG1_MAP = 0x02031C1C
BLANK = 0x30F6
TRADE_LABEL = {(49, c): None for c in range(52, 60)}
TRADE_LABEL.update({(48, 58): None, (48, 59): 0xA08C, (48, 60): 0xA08D, (50, 58): None, (50, 59): None})


# VBlank: the IRQ handler uploads the register copies, then calls 0x02019D38 (at 0x02018332). A hook there runs
# the mod's vblank_hook right after the upload (keeps a new game's screen black until the setup screen is up).
# Its veneer lives in the "Trade islands?" handler (0x0201B6E4), unreachable once the trade B check is gone.
VBLANK_CALL, VBLANK_FN = 0x02018332, 0x02019D38
TRADE_PROMPT_FN = 0x0201B6E4
TRADE_PROMPT_SIG = "30b5041c134d281c0421"


def patch_no_trade(prg, ldr):
    addr, old, new = TRADE_PATCH
    o = addr - EWRAM_CODE
    assert prg[o:o + 2] == bytes.fromhex(old), "trade B check not found"
    prg[o:o + 2] = bytes.fromhex(new)
    def cell(r, c):
        return LDR_BG1_MAP - EWRAM_CODE + (0x1000 if r >= 32 else 0) + (0x800 if c >= 32 else 0) + (r % 32) * 64 + (c % 32) * 2
    assert struct.unpack_from("<6H", ldr, cell(49, 52)) == tuple(range(0xA2B4, 0xA2BA)), "trade label not found"
    for (r, c), v in TRADE_LABEL.items():
        struct.pack_into("<H", ldr, cell(r, c), BLANK if v is None else v)


def patch_no_sleep(prg):
    addr, old, new = SLEEP_PATCH
    o = addr - EWRAM_CODE
    assert prg[o:o + 4] == bytes.fromhex(old), "sleep mode call not found"
    prg[o:o + 4] = bytes.fromhex(new)


SPAWN_INIT_LIT = 0x02020CF8     # islander init: first countdown (10800)


def patch_spawn_rate(prg, wait=FLY_DEFAULT["wait"], random=FLY_DEFAULT["random"], fast=FLY_DEFAULT["fast"]):
    """wait: seconds after the previous flying object has gone; random: up to that many seconds more;
    fast: they cross 3x faster and the islander catches them from 32 px. The first comes after max(wait, 30 s)."""
    mult = round(random * 60 / 108)                      # extra = (random 0-108) * mult frames
    wait_f = round(wait * 60)
    assert 0 <= mult <= 255 and 0 <= wait_f and wait_f + 108 * mult <= 0xFFFF, "flying objects: wait too long"
    assert struct.unpack_from("<I", prg, SPAWN_INIT_LIT - EWRAM_CODE)[0] == 10800
    struct.pack_into("<I", prg, SPAWN_INIT_LIT - EWRAM_CODE, max(wait_f, 30 * 60))
    if fast:
        for addr, old, new in FLY_PATCHES:
            o = addr - EWRAM_CODE
            assert prg[o:o + 2] == bytes.fromhex(old), hex(addr)
            prg[o:o + 2] = bytes.fromhex(new)
    for lit, movs in SPAWN_SITES:
        assert struct.unpack_from("<I", prg, lit - EWRAM_CODE)[0] == 10800
        struct.pack_into("<I", prg, lit - EWRAM_CODE, wait_f)
        assert prg[movs - EWRAM_CODE:movs - EWRAM_CODE + 2] == bytes.fromhex("6421")   # movs r1,#100
        prg[movs - EWRAM_CODE:movs - EWRAM_CODE + 2] = bytes([mult, 0x21])


def patch_dig_surface(prg):
    for addr, old, new in DIG_PATCHES:
        o = addr - EWRAM_CODE
        assert prg[o:o + 2] == bytes.fromhex(old), f"dig patch site {addr:#x} not found"
        prg[o:o + 2] = bytes.fromhex(new)


def ensure_mod():
    """(Re)build mod/mod.bin + mod.syms when missing or older than any mod source."""
    d = os.path.join(HERE, "mod")
    outs = [os.path.join(d, f) for f in ("mod.bin", "mod.syms")]
    srcs = [os.path.join(d, f) for f in os.listdir(d) if f.endswith((".c", ".h", ".ld", ".sh", ".py"))]
    if not have_toolchain() or not os.path.exists(os.path.join(d, "build.sh")):
        return                                      # (web page: the prebuilt mod.bin / mod.syms)
    if not all(os.path.exists(o) for o in outs) or \
            max(os.path.getmtime(f) for f in srcs) > min(os.path.getmtime(o) for o in outs):
        subprocess.run([os.path.join(d, "build.sh")], check=True)


def mod_symbols():
    path = os.path.join(HERE, "mod", "mod.syms")
    ensure_mod()
    return {l.split()[2]: int(l.split()[0], 16) for l in open(path) if l.strip()}


def inventory_config(prg, items, day_minutes=3, bury=(), golden_price=10000, fruit_price=500, start_bells=1000,
                     defaults=(0, 0, 0), n_islanders=18):
    lit = lambda addr: struct.unpack_from("<I", prg, addr - EWRAM_CODE)[0]
    io_base, dispcnt_off = lit(LIT_IO_BASE), lit(LIT_DISPCNT_OFF)
    items = list(items)[:INV_MAX_ITEMS]
    cfg = struct.pack("<9I", PRG_ITEM_INDEX | 1, PRG_HELD_SETUP | 1, PRG_SOUND | 1,
                      lit(LIT_ITEM_TABLE), lit(LIT_CURSOR), lit(LIT_SHADOW_OAM),
                      io_base + dispcnt_off - 0xE,      # BLDALPHA shadow
                      HAND_ATTR2,
                      len(items))
    pad = lambda xs: xs + [0] * (INV_MAX_ITEMS - len(xs))
    icon_of = lambda it: ((ICON_TILE_BASE + 2 * TOOL_ICON[it]) | ((ICON_PAL_SLOT + (it in GOLDEN)) << 12)) if it in TOOL_ICON else 0
    override = [icon_of(it) for it in items]
    bury = list(bury)[:INV_MAX_ITEMS]
    assert all(it in FRUIT for it in bury), "the Bury tab takes fruit only (spare finds are added in game)"
    cfg += struct.pack(f"<{INV_MAX_ITEMS}H", *pad(items))
    cfg += struct.pack(f"<{INV_MAX_ITEMS}H", *pad(override))
    cfg += struct.pack("<IIHHI", ROM + OFF_INV_ICONS, ROM + OFF_INV_ICONS + 0x200, ICON_TILE_BASE, ICON_PAL_SLOT,
                       io_base + KEYS_HELD_OFF)
    cfg += struct.pack("<5I", lit(LIT_ISLAND_PTR), io_base + 0x10, ROM + OFF_ISLAND,
                       0 if day_minutes >= 1440 else int(day_minutes * 60 * 60), MOD_VARS)   # 0: calendar days
    cfg += struct.pack("<2I", lit(LIT_ISLANDER), lit(LIT_LIVE_MAP))
    cfg += struct.pack("<3I", PRG_DROP_CHECK | 1, lit(LIT_HAND_OBJ), len(bury))
    cfg += struct.pack(f"<{INV_MAX_ITEMS}H", *pad(bury))
    cfg += struct.pack(f"<{INV_MAX_ITEMS}H", *pad([icon_of(it) for it in bury]))
    cfg += struct.pack("<HH", HAND_ATTR2, (ICON_TILE_BASE + 2 * TOOL_ICON[0x2202]) | (ICON_PAL_SLOT << 12))
    cfg += struct.pack("<3I", lit(LIT_TREE_OBJS), PRG_TREE_INIT | 1, lit(LIT_LIVE_MAP) + TREE_SLOT_USED_OFF)
    cfg += struct.pack("<IHH", ROM + OFF_INV_ICONS + 0x240, ICON_TILE_BASE + 8, 0)
    for it in TOOL_ICON:
        cfg += struct.pack("<HH", it, icon_of(it))
    font_len = len(font_blob()[0])
    cfg += struct.pack("<4IHH", SCRATCH, ROM + OFF_FONT, ROM + OFF_FONT + font_len,
                       ROM + OFF_FONT + font_len + len(font_blob()[1]), 0x3E8, ICON_TILE_BASE + 8 + 10)
    cfg += struct.pack("<3I", golden_price, fruit_price, start_bells)
    for addr, want in GROUND_LITS.items():
        assert lit(addr) == want, f"ground map table not found at {addr:#x}"
    cfg += struct.pack("<3I4B", ROM + OFF_SETUP, GROUND_LEFT, GROUND_RIGHT, *defaults, n_islanders)
    return cfg


def font_blob():
    sys.path.insert(0, os.path.join(HERE, "mod"))
    import icons
    chars = icons.FONT_CHARS.encode() + b"\0"
    chars += b"\0" * (-len(chars) % 4)
    names = b"".join(n.encode() + b"\0" for n in COLL_NAMES)
    return icons.font_tiles(), chars, names


def inventory_icons():
    sys.path.insert(0, os.path.join(HERE, "mod"))
    import icons
    row0, row1 = icons.tiles_2d()
    assert len(row0) == len(row1) == 0x100
    return row0 + row1 + icons.palette(False) + icons.palette(True) + icons.digit_tiles() + icons.check_tile()


def inventory_code():
    path = os.path.join(HERE, "mod", "mod.bin")
    ensure_mod()
    return open(path, "rb").read()


def build(ldr_mb, prg_mb, island, inventory=(), day_minutes=3, bury=(), golden_price=10000, fruit_price=500,
          start_bells=1000, setup=None, defaults=(0, 0, 0), nnw=None, fly=None, rain=20):
    assert len(island) == 0x3980
    ldr = bytearray(lz77_decompress(ldr_mb, 0x168))
    prg = bytearray(lz77_decompress(prg_mb, 0x168))
    pts = loader_points(ldr)       # state variable, 'wait for GameCube' state, epilogue
    assert struct.pack("<I", ISLAND_DEST) in ldr, "loader does not use the expected island address"

    symbols = dict(
        EWRAM_CODE=EWRAM_CODE,
        LDR_SRC=ROM + OFF_LDR, LDR_WORDS=words32(len(ldr)),
        PRG_SRC=ROM + OFF_PRG, PRG_WORDS=words32(len(prg)),
        PRG_COMP_SRC=ROM + OFF_PRG_COMP, PRG_COMP_WORDS=words32(len(prg_mb)),
        ISLAND_DEST=ISLAND_DEST, TITLE_LR=TITLE_LR,
        LDR_START_PROGRAM=pts["entries"][7] + 0x12, LDR_TITLE_BASE=LDR_STATE5_BASE, LDR_BLEND_LITS=LDR_BLEND_LITS,
        LDR_STATE_VAR=pts["state_var"], LDR_STATE_READY=LDR_STATE_READY, LDR_EPILOGUE=pts["epilogue"],
    )
    msyms = mod_symbols()
    symbols["LOAD_ISLAND"] = msyms["load_island"] | 1
    nnw_ldr_mb, nnw_prg_mb = nnw
    nnw_ldr = bytearray(lz77_decompress(nnw_ldr_mb, 0x168))
    nnw_prg = bytearray(lz77_decompress(nnw_prg_mb, 0x168))
    npts = loader_points(nnw_ldr)
    symbols.update(NNW_LDR_SRC=ROM + OFF_NNW_LDR, NNW_LDR_WORDS=words32(len(nnw_ldr)),
                   NNW_PRG_COMP_SRC=ROM + OFF_NNW_PRG_COMP, NNW_PRG_COMP_WORDS=words32(len(nnw_prg_mb)),
                   NNW_PRG_SRC=ROM + OFF_NNW_PRG, NNW_PRG_WORDS=words32(len(nnw_prg)),
                   NNW_START_PROGRAM=npts["entries"][7] + 0x12,
                   PREPARE_EDITOR=msyms["prepare_editor"] | 1, EDITOR_STORE=msyms["editor_store"] | 1,
                   NNW_SET_PIXEL=NNW_SET_PIXEL, NNW_FILL_RET=NNW_FILL_CALL + 5)
    code, syms = assemble(symbols)
    # pattern editor: its loader skips the GameCube wait, its program hands a finished design to the mod
    o = npts["entries"][7] - EWRAM_CODE
    assert nnw_ldr[o + 0xE:o + 0x10] == bytes.fromhex("1028") and nnw_ldr[o + 0x11] == 0xD1, "editor loader state 7?"
    assert nnw_ldr[NNW_EPILOGUE - EWRAM_CODE:NNW_EPILOGUE - EWRAM_CODE + 4] == bytes.fromhex("10bc01bc"), "editor epilogue?"
    thumb_long_jump(nnw_ldr, EWRAM_CODE, npts["state0"], syms["hook_nnw_state0"], 0)
    o = NNW_GRID_TILE - EWRAM_CODE
    assert nnw_ldr[o:o + 32] == NNW_GRID_OLD, "editor grid tile not found"
    nnw_ldr[o:o + 32] = NNW_GRID_NEW
    o = NNW_CHARS - EWRAM_CODE
    for t, d in NNW_CROSS_OLD.items():
        assert nnw_ldr[o + 32 * t:o + 32 * t + 32] == d, "editor preview cross tile %d?" % t
    for t, d in NNW_CROSS_TILES.items():
        nnw_ldr[o + 32 * t:o + 32 * t + 32] = d
    row3 = struct.pack("<4H", *NNW_CROSS_MAP_OLD[1])           # both copies of the editor's BG2 map
    maps = [i - (3 * 32 + 2) * 2 for i in range(len(nnw_ldr)) if nnw_ldr.startswith(row3, i)]
    assert len(maps) == 2, "editor preview map?"
    for m in maps:
        for r in range(4):
            a = m + ((2 + r) * 32 + 2) * 2
            assert struct.unpack_from("<4H", nnw_ldr, a) == tuple(NNW_CROSS_MAP_OLD[r]), "editor preview map row?"
            struct.pack_into("<4H", nnw_ldr, a, *NNW_CROSS_MAP[r])
    o = NNW_DONE_AT - EWRAM_CODE
    assert nnw_prg[o:o + 8] == bytes.fromhex(NNW_DONE_SIG), "editor save point not found"
    thumb_long_jump(nnw_prg, EWRAM_CODE, NNW_DONE_AT, syms["nnw_done"], 0)
    o = NNW_SLEEP_AT - EWRAM_CODE
    assert nnw_prg[o:o + 6] == bytes.fromhex(NNW_SLEEP_SIG), "editor sleep block not found"
    thumb_long_jump(nnw_prg, EWRAM_CODE, NNW_SLEEP_AT, syms["nnw_quit"], 0)
    o = NNW_SET_PIXEL - EWRAM_CODE
    assert nnw_prg[o:o + 8] == bytes.fromhex(NNW_SET_PIXEL_SIG), "editor set-pixel not found"
    thumb_long_jump(nnw_prg, EWRAM_CODE, NNW_SET_PIXEL, syms["nnw_set_block"] | 1, 1)
    for site, n in ((NNW_INTRO_DONE, 2), (NNW_KEEP, 6), (NNW_THROW, 3)):
        o = site - EWRAM_CODE
        assert nnw_prg[o:o + 4] == thumb_bl(site, NNW_REQ[n]), f"editor scene request at {site:#x} not found"
    v = NNW_VENEERS
    o = v - EWRAM_CODE
    assert nnw_prg[o:o + 4] == bytes.fromhex("30b5041c"), "editor scene 2 code not found"
    vc = struct.pack("<4H", 0x1C01, 0x3161, 0x2200, 0x700A)               # adds r1,r0,#0; adds r1,#0x61; movs r2,#0; strb r2,[r1]
    vc += thumb_b(v + 8, NNW_REQ[4]) + b"\0\0"                           # b request 4
    vc += struct.pack("<2HI", 0x4900, 0x4708, syms["nnw_finish"])         # ldr r1,[pc]; bx r1
    vc += struct.pack("<2HI", 0x4900, 0x4708, syms["nnw_quit"])
    nnw_prg[o:o + len(vc)] = vc
    nnw_prg[NNW_INTRO_DONE - EWRAM_CODE:NNW_INTRO_DONE - EWRAM_CODE + 4] = thumb_bl(NNW_INTRO_DONE, v)
    nnw_prg[NNW_KEEP - EWRAM_CODE:NNW_KEEP - EWRAM_CODE + 4] = thumb_bl(NNW_KEEP, v + 12)
    nnw_prg[NNW_THROW - EWRAM_CODE:NNW_THROW - EWRAM_CODE + 4] = thumb_bl(NNW_THROW, v + 20)
    o = NNW_FILL_CALL - EWRAM_CODE
    assert nnw_prg[o:o + 4] == thumb_bl(NNW_FILL_CALL, NNW_SET_PIXEL), "editor fill call not found"
    nnw_text(nnw_prg)
    nnw_comp = bytearray(nnw_prg_mb)
    assert nnw_comp[0x140:0x168] == bytes(prg_mb[0x140:0x168]), "editor program stub differs"
    nnw_comp[0x148:0x14C] = struct.pack("<I", 0xE12FFF10)
    nnw_comp[0x160:0x164] = struct.pack("<I", syms["hook_nnw_prg_start"])
    pi = nnw_prg.find(bytes.fromhex(NNW_PALS_SIG))
    assert pi > 0, "editor palettes not found"
    flag_pals = bytes(nnw_prg[pi:pi + 0x200])
    assert OFF_CODE + len(code) <= OFF_ISLAND, "bootstrap code too large"

    # loader: skip waiting for the GameCube
    o = pts["entries"][5] - EWRAM_CODE
    assert ldr[o:o + 14] == bytes.fromhex(LDR_STATE5_SIG), "loader state 5 not as expected"
    assert struct.unpack_from("<I", ldr, o + 0x3C)[0] == LDR_STATE5_BASE
    assert struct.unpack_from("<3I", ldr, LDR_BLEND_LITS - EWRAM_CODE) == (0x441, 0x81C, 0x1008), "loader blend set-up not found"
    o = pts["entries"][7] - EWRAM_CODE                  # state 7: wait for the white fade, then start the program
    assert ldr[o + 0xE:o + 0x12] == bytes.fromhex("102822d1"), "loader state 7 not as expected"
    thumb_long_jump(ldr, EWRAM_CODE, pts["state0"], syms["hook_ldr_state0"], 0)
    # program: B in the zoomed view opens the inventory
    inv = inventory_code()
    assert OFF_INV + len(inv) <= OFF_LDR
    patch_zoom_b(prg, msyms["inventory_open"] | 1)
    add_hook(prg, PRG_MAIN_SOUND_CALL, PRG_FRAME_SOUND, PRG_TICK_VENEER, 0x0201DB24, msyms["tick"] | 1)
    add_hook(prg, PRG_KEY_READ_CALL, PRG_KEY_READ, PRG_TICK_VENEER + 16, 0x0201DB28, msyms["input_hook"] | 1)
    o = TRADE_PROMPT_FN - EWRAM_CODE
    assert prg[o:o + 10] == bytes.fromhex(TRADE_PROMPT_SIG), "trade prompt handler not found"
    add_hook(prg, VBLANK_CALL, VBLANK_FN, TRADE_PROMPT_FN, TRADE_PROMPT_FN + 16, msyms["vblank_hook"] | 1)
    patch_dig_surface(prg)
    patch_loot(prg)
    patch_spawn_rate(prg, **(fly or {}))
    patch_no_sleep(prg)
    patch_no_trade(prg, ldr)
    n_isl = struct.unpack_from("<H", setup, 4)[0] if setup else 0
    cfg = inventory_config(prg, inventory, day_minutes, bury, golden_price, fruit_price, start_bells, defaults, n_isl)
    cfg += struct.pack("<I", ROM + OFF_FLAG_PALS)
    cfg += struct.pack("<I", max(0, min(100, int(rain))))         # rain: percent of 6-hour periods
    # compressed program header stub: 'ldr r0,[pc,#20]; bx r0' -> hook_prg_start (ARM)
    prg_comp = bytearray(prg_mb)
    prg_comp[0x148:0x14C] = struct.pack("<I", 0xE12FFF10)       # bx r0
    prg_comp[0x160:0x164] = struct.pack("<I", syms["hook_prg_start"])

    rom = bytearray(ROM_SIZE)
    rom[0:0xC0] = ldr_mb[0:0xC0]                                 # logo, title, codes from the original
    rom[0:4] = struct.pack("<I", 0xEA000000 | ((OFF_CODE - 8) // 4))  # b _start
    rom[0xAC:0xB0] = GAME_CODE
    rom[0xBD] = (-(sum(rom[0xA0:0xBD]) + 0x19)) & 0xFF           # header complement check
    rom[OFF_CODE:OFF_CODE + len(code)] = code
    rom[OFF_ISLAND:OFF_ISLAND + len(island)] = island
    icon_blob = inventory_icons()
    assert OFF_ISLAND + len(island) <= OFF_INV_ICONS and OFF_INV_ICONS + len(icon_blob) <= OFF_INV_CFG
    rom[OFF_INV_ICONS:OFF_INV_ICONS + len(icon_blob)] = icon_blob
    rom[OFF_INV_CFG:OFF_INV_CFG + len(cfg)] = cfg
    rom[OFF_INV:OFF_INV + len(inv)] = inv
    assert OFF_INV + len(inv) <= OFF_LDR, "mod code too large"
    ft, fc, fn = font_blob()
    blob = ft + fc + fn
    assert OFF_FONT + len(blob) <= ROM_SIZE
    rom[OFF_FONT:OFF_FONT + len(blob)] = blob
    rom[OFF_PRG_COMP:OFF_PRG_COMP + len(prg_comp)] = prg_comp
    rom[OFF_LDR:OFF_LDR + len(ldr)] = ldr
    rom[OFF_PRG:OFF_PRG + len(prg)] = prg
    assert OFF_PRG + len(prg) <= OFF_SETUP, "program overlaps the setup data"
    if setup:
        assert OFF_SETUP + len(setup) <= OFF_FONT, "setup data too large"
        rom[OFF_SETUP:OFF_SETUP + len(setup)] = setup
    assert OFF_INV_CFG + len(cfg) <= OFF_INV, hex(len(cfg))
    for off, blob in ((OFF_NNW_LDR, nnw_ldr), (OFF_NNW_PRG_COMP, nnw_comp), (OFF_NNW_PRG, nnw_prg), (OFF_FLAG_PALS, flag_pals)):
        rom[off:off + len(blob)] = blob
    assert OFF_NNW_LDR + len(nnw_ldr) <= OFF_NNW_PRG_COMP and OFF_NNW_PRG_COMP + len(nnw_comp) <= OFF_NNW_PRG
    assert OFF_NNW_PRG + len(nnw_prg) <= OFF_FLAG_PALS
    assert OFF_LDR + len(ldr) <= OFF_PRG and OFF_PRG + len(prg) <= ROM_SIZE
    assert OFF_FLAG_PALS + 0x200 <= OFF_PRG_COMP and OFF_PRG_COMP + len(prg_comp) <= ROM_SIZE
    assert OFF_FONT + len(blob) <= OFF_NNW_LDR
    return bytes(rom)


if __name__ == "__main__":
    ldr_mb, prg_mb, island = (open(p, "rb").read() for p in sys.argv[1:4])
    open(sys.argv[4], "wb").write(build(ldr_mb, prg_mb, island))
    print("wrote", sys.argv[4])
