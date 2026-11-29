"""Generate an Island_agb_c (GBA-side island, 0x3980 bytes, little-endian) the way the GameCube would.

Field offsets follow ac-decomp include/m_island.h (Island_agb_c / mISL_Animal_agb_c).
"""
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from disc_data import ISLANDER_NPC_IDX  # noqa: E402

SIZE = 0x3980
SPACE = 0x20
EMPTY = 0x0000
FG_LEFT = [0x18E, 0x191, 0x193, 0x195]    # FG_TYPE_GRD_S_IL_1..4
FG_RIGHT = [0x18F, 0x192, 0x194, 0x196]   # FG_TYPE_GRD_S_IR_1..4
COTTAGE_NPC = 0x5851
ISLAND_BLOCK_X0, ISLAND_BLOCK_Z = 4, 8    # mISL_BLOCK_X0 / mISL_BLOCK_Z

# items the player can leave on the island (ac-decomp m_name_table.h)
ITEMS = {
    "net": 0x2200, "axe": 0x2201, "shovel": 0x2202, "rod": 0x2203,
    "golden_net": 0x2239, "golden_axe": 0x223A, "golden_shovel": 0x223B, "golden_rod": 0x223C,
    "fossil": 0x2511, "bells1000": 0x2100, "bells10000": 0x2101, "bells30000": 0x2102, "bells100": 0x2103,
    "furniture": 0x1000,
    "apple": 0x2800, "cherry": 0x2801, "pear": 0x2802, "peach": 0x2803, "orange": 0x2804, "coconut": 0x2807,
}

A = 0xF20                                  # mISL_Animal_agb_c within the island
MEM_SIZE = 0x140


def swap32(b): return b"".join(b[i:i + 4][::-1] for i in range(0, len(b), 4))
def swap16(b): return b"".join(b[i:i + 2][::-1] for i in range(0, len(b), 2))


def text(s, n):
    """Encode a name in the game's charset (ASCII-compatible for letters/digits), space-padded."""
    b = s.encode("latin-1") if isinstance(s, str) else bytes(s)
    return b[:n].ljust(n, bytes([SPACE]))


def clear_personal_id(b, o):
    b[o:o + 8] = bytes([SPACE]) * 8           # player name
    b[o + 8:o + 16] = bytes([SPACE]) * 8      # town name
    struct.pack_into("<HH", b, o + 16, 0xFFFF, 0xFFFF)


def checksum_fix(b):
    b[0x397F] = 0
    s = sum(b) - sum(b[0x14:0x24])            # land info is excluded from the checksum
    b[0x397F] = (-s) & 0xFF


def items_for_layout(dd, left, right):
    return list(dd.fg[FG_LEFT[left]]) + list(dd.fg[FG_RIGHT[right]])


def place_items(items, extra, center=None, return_spots=False):
    """Drop `extra` item ids on free tiles, spiralling out from just in front of the islander's house.

    Tiles next to the house path are land in every layout; 0x0000 = free, 0xFFFF = blocked."""
    items = list(items)
    home = items.index(COTTAGE_NPC)
    hx, hz = (home // 256) * 16 + home % 16, (home % 256) // 16      # x across both acres (0-31), z (0-15)
    cx, cz = center if center else (hx, hz + 3)
    taken = set()
    def free(x, z):
        if not (1 <= x <= 30 and 1 <= z <= 14) or (x, z) in taken:
            return False
        i = (x // 16) * 256 + z * 16 + x % 16
        # keep a 1-tile margin from blocked tiles (structures/cliffs/water edges)
        return items[i] == EMPTY and all(
            items[((x + dx) // 16) * 256 + (z + dz) * 16 + (x + dx) % 16] != 0xFFFF
            for dx in (-1, 0, 1) for dz in (-1, 0, 1) if 0 <= x + dx <= 31 and 0 <= z + dz <= 15)
    spots = sorted(((x, z) for x in range(32) for z in range(16)), key=lambda p: (abs(p[0] - cx) + abs(p[1] - cz), p))
    k = 0
    for item in extra:
        while k < len(spots) and not free(*spots[k]):
            k += 1
        if k == len(spots):
            raise ValueError("no room for more items")
        x, z = spots[k]; taken.add((x, z))
        items[(x // 16) * 256 + z * 16 + x % 16] = item
    return (items, sorted(taken)) if return_spots else items


def generate(dd, left=0, right=0, islander=0, grass=0, weather=0, island_name="Island",
             town_name="Town", town_id=None, fg=None, date=(2026, 11, 28, 6, 12, 0, 0), rng=None, extra_items=(),
             buried_items=()):
    rng = rng or random.Random()
    b = bytearray(SIZE)
    b[0x08:0x10] = text(island_name, 8)
    b[0x10] = grass
    # land info (+0x14): name[8], exists, pad, id
    b[0x14:0x1C] = text(town_name, 8)
    b[0x1C] = 1
    town_id = rng.randrange(0x3000, 0x3100) if town_id is None else town_id
    struct.pack_into("<H", b, 0x1E, town_id)

    items = list(fg) if fg is not None else items_for_layout(dd, left, right)
    if extra_items:
        items = place_items(items, [ITEMS[i] if isinstance(i, str) else i for i in extra_items])
    buried_spots = []
    if buried_items:
        home = items.index(COTTAGE_NPC)
        hx, hz = (home // 256) * 16 + home % 16, (home % 256) // 16
        items, buried_spots = place_items(items, [ITEMS[i] if isinstance(i, str) else i for i in buried_items],
                                          center=(hx + 6 if hx < 16 else hx - 6, hz + 5), return_spots=True)
    struct.pack_into("<512H", b, 0x24, *items)

    # islander
    npc_idx = ISLANDER_NPC_IDX[islander]
    d = dd.npc_default(npc_idx)
    struct.pack_into("<HH", b, A + 0x00, d["npc_id"], town_id)
    b[A + 0x04:A + 0x0C] = text(town_name, 8)
    b[A + 0x0C] = d["npc_id"] & 0xFF
    b[A + 0x0D] = d["looks"]
    for m in range(7):
        o = A + 0x10 + m * MEM_SIZE
        clear_personal_id(b, o)
        b[o + 0x14:o + 0x1C] = b"\xFF" * 6 + b"\xFF\xFF"                 # last_speak_time = clear code
        b[o + 0x38 + 0x08:o + 0x38 + 0x100] = bytes([SPACE]) * 0xF8      # letter header/body/footer
    # home: the islander cottage in the item grid
    for i, it in enumerate(items):
        if it == COTTAGE_NPC:
            bx, ut = divmod(i, 256)
            b[A + 0x8D0:A + 0x8D5] = bytes([0, ISLAND_BLOCK_X0 + bx, ISLAND_BLOCK_Z, ut & 15, (ut >> 4) + 1])
            break
    b[A + 0x8D8:A + 0x8E2] = text(d["catchphrase"], 10)
    clear_personal_id(b, A + 0x8E4 + 0x10)                               # contest quest player
    b[A + 0x910:A + 0x918] = bytes([SPACE]) * 8                          # parent name
    struct.pack_into("<H", b, A + 0x92A, d["cloth"])
    b[A + 0x92D] = 1                                                     # is_home
    b[A + 0x930] = 0xFF                                                  # not wearing a custom pattern
    b[A + 0x931] = d["umbrella"] & 0xFF

    for x, z in buried_spots:                 # deposit: u16 per (block, row), bit = column
        o = 0x18F8 + ((x // 16) * 16 + z) * 2
        struct.pack_into("<H", b, o, struct.unpack_from("<H", b, o)[0] | (1 << (x % 16)))
    b[0x1938], b[0x1939] = left, right
    b[0x193A] = weather
    year, month, day, hour, minute, sec, weekday = date
    b[0x193C:0x1944] = bytes([sec, minute, hour, day, weekday, month]) + struct.pack("<H", year)
    struct.pack_into("<i", b, 0x1944, islander)
    b[0x1948:0x2948] = swap32(dd.earth[grass * 0x1000:(grass + 1) * 0x1000])
    b[0x2948:0x3948] = swap32(dd.npc_tex[islander * 0x1000:(islander + 1) * 0x1000])
    b[0x3948:0x3968] = swap16(dd.npc_pal[islander * 0x20:(islander + 1) * 0x20])
    checksum_fix(b)
    return bytes(b)


def islander_names(dd):
    return [dd.npc_names[i * 8:i * 8 + 8].decode("latin-1").strip() for i in ISLANDER_NPC_IDX]


def setup_blob(dd):
    """New-game setup data for the ROM (mod/world.c build_island): acre templates, islander records, sprites.

    +0 'AISU', +4 n islanders (u16), +8 left templates [4][256] u16, +0x808 right templates [4][256] u16,
    +0x1008 records [n] x 32 (npc_id u16, looks u8, umbrella u8, cloth u16, pad u16, name[8], catchphrase[10], pad),
    +0x1400 sprite sheets [n] x 0x1000, +0x13400 palettes [n] x 0x20 (GBA byte order)."""
    n = len(ISLANDER_NPC_IDX)
    b = bytearray(0x13400 + n * 0x20)
    b[0:4] = b"AISU"
    struct.pack_into("<H", b, 4, n)
    for v in range(4):
        struct.pack_into("<256H", b, 8 + v * 0x200, *dd.fg[FG_LEFT[v]])
        struct.pack_into("<256H", b, 0x808 + v * 0x200, *dd.fg[FG_RIGHT[v]])
    names = islander_names(dd)
    for k, idx in enumerate(ISLANDER_NPC_IDX):
        d = dd.npc_default(idx)
        o = 0x1008 + k * 32
        struct.pack_into("<HBBHH", b, o, d["npc_id"], d["looks"], d["umbrella"] & 0xFF, d["cloth"], 0)
        b[o + 8:o + 16] = text(names[k], 8)
        b[o + 16:o + 26] = text(d["catchphrase"], 10)
        b[0x1400 + k * 0x1000:0x1400 + (k + 1) * 0x1000] = swap32(dd.npc_tex[k * 0x1000:(k + 1) * 0x1000])
        b[0x13400 + k * 0x20:0x13400 + (k + 1) * 0x20] = swap16(dd.npc_pal[k * 0x20:(k + 1) * 0x20])
    return bytes(b)
