/* Island tile helpers: the same state the game keeps for every tile.
 *   island buffer: item id (fgblock, 2 acres of 16x16) and buried bit (deposit, a u16 per acre row)
 *   live map:      internal item type per tile (0xFFF = free)
 *   BG map:        2x2 map entries per tile at 0x0600C000 (left acre) / 0x0600C800 (right acre)
 */
#include "mod.h"

typedef int (*item_index_t)(u16);

int item_type(u16 item) {
    int t = ((item_index_t) CFG->item_index_fn)(item);
    if (t < 0 || (t & 0x8000)) return -1;
    return t & 0xFFF;
}

static int tidx(int x, int z) { return (x >> 4) * 256 + z * 16 + (x & 15); }

static u8* island(void) { return *(u8**) CFG->island_ptr; }

u16 tile_item(int x, int z) { return ((u16*) (island() + 0x24))[tidx(x, z)]; }

static volatile u16* live(int x, int z) {
    return (volatile u16*) (CFG->live_map + 0x10 + (x >= 16 ? 0x200 : 0)) + z * 16 + (x & 15);
}

u16 tile_live(int x, int z) { return *live(x, z); }

/* the hand's item left without going back down: free the tile the game reserved for it */
void tile_release(int x, int z) {
    if (tile_item(x, z) == 0 && *live(x, z) == 0x7777) *live(x, z) = FREE_TYPE;
}

int tile_free(int x, int z) {
    if (x < 1 || x > 30 || z < 1 || z > 14) return 0;
    return tile_item(x, z) == 0 && *live(x, z) == FREE_TYPE;
}

static void draw(int x, int z, u16 entry) {
    int t = z * 16 + (x & 15);
    volatile u16* m = (volatile u16*) (0x0600C000 + (x >= 16 ? 0x800 : 0) + (t & 0xF0) * 8 + (t & 15) * 4);
    m[0] = entry; m[1] = entry + 1; m[32] = entry + 2; m[33] = entry + 3;
}

void place_item(int x, int z, u16 item, int buried) {
    int t = item_type(item);
    if (t < 0) return;
    u8* isl = island();
    ((u16*) (isl + 0x24))[tidx(x, z)] = item;
    u16* dep = (u16*) (isl + 0x18F8) + (x >> 4) * 16 + z;
    if (buried) *dep |= 1 << (x & 15); else *dep &= ~(1 << (x & 15));
    *live(x, z) = t;
    draw(x, z, buried ? 0x1270 : *(const u16*) (CFG->item_table + t * 12));   /* crack, or the item */
}

/* nearest free tile to (x, z) within 2 tiles, nearest first */
int find_free_near(int x, int z, int* ox, int* oz) {
    int r, dx, dz;
    for (r = 1; r <= 2; r++)
        for (dz = -r; dz <= r; dz++)
            for (dx = -r; dx <= r; dx++) {
                if (dx > -r && dx < r && dz > -r && dz < r) continue;   /* ring only */
                if (tile_free(x + dx, z + dz)) { *ox = x + dx; *oz = z + dz; return 1; }
            }
    return 0;
}

/* ---- trees ------------------------------------------------------------------------------- */
typedef void (*tree_init_t)(int slot, int kind, int tile, int acre);
#define TREE_SLOTS 30

static int tree_kind(u16 item) {
    int t = item_type(item);
    return t < 0 ? 0 : *(const u16*) (CFG->item_table + t * 12 + 2);
}

static int tree_slot_at(int x, int z) {
    int i;
    volatile u8* used = (volatile u8*) CFG->tree_slot_used;
    for (i = 0; i < TREE_SLOTS; i++) {
        u8* o = (u8*) CFG->tree_objs + i * 0x30;
        if (used[i] && *(u16*) (o + 14) == (u16) (z * 16 + (x & 15)) && o[0x24] == (x >= 16)) return i;
    }
    return -1;
}

void set_tile(int x, int z, u16 item) {
    if (item) place_item(x, z, item, 0);
    else {                                                    /* clear the tile */
        u8* isl = island();
        ((u16*) (isl + 0x24))[tidx(x, z)] = 0;
        *live(x, z) = FREE_TYPE;
        draw(x, z, 0x200);
    }
    int kind = item ? tree_kind(item) : 0, slot = tree_slot_at(x, z);
    volatile u8* used = (volatile u8*) CFG->tree_slot_used;
    if (kind) {
        if (slot < 0) {
            for (slot = 0; slot < TREE_SLOTS && used[slot]; slot++) {}
            if (slot == TREE_SLOTS) return;                   /* no free tree object */
            used[slot] = 1;
        } else if (*(u16*) ((u8*) CFG->tree_objs + slot * 0x30 + 12) == kind) {
            return;                                           /* same look, nothing to rebuild */
        }
        ((tree_init_t) CFG->tree_init_fn)(slot, kind, z * 16 + (x & 15), x >= 16);
    } else if (slot >= 0) {
        used[slot] = 0;
    }
}

/* one growth step: sapling -> 3 growing stages -> 3 bare stages -> fruit; stumps go away */
static u16 next_growth(u16 it) {
    if (it >= 0x805 && it <= 0x82C) {                         /* apple, orange, peach, pear, cherry */
        u16 fruit = 0x805 + ((it - 0x805) / 8) * 8 + 7;
        return it < fruit ? it + 1 : it;
    }
    if (it >= 0x854 && it <= 0x85A) return it + 1;           /* palm */
    if (it >= 0x70 && it <= 0x73) return 0;                  /* palm stumps */
    return it;
}

void grow_day(void) {
    int x, z;
    for (x = 0; x < 32; x++)
        for (z = 0; z < 16; z++) {
            u16 it = tile_item(x, z), nx = next_growth(it);
            if (nx != it) set_tile(x, z, nx);
        }
}

/* is world pixel (px, py) on the player's house (its tile + blocked footprint, and the roof row above)? */
int on_player_house(int px, int py) {
    int i, hx = -1, hz = 0, x, z, x0 = 99, x1 = -1, z0 = 99, z1 = -1;
    for (i = 0; i < 512; i++)
        if (((u16*) (island() + 0x24))[i] == 0x5850) { hx = (i >> 8) * 16 + (i & 15); hz = (i & 0xFF) >> 4; break; }
    if (hx < 0) return 0;
    for (z = hz - 3; z <= hz + 3; z++)
        for (x = hx - 3; x <= hx + 3; x++) {
            if (x < 0 || x > 31 || z < 0 || z > 15) continue;
            u16 it = tile_item(x, z);
            if (it != 0xFFFF && it != 0x5850) continue;
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (z < z0) z0 = z;
            if (z > z1) z1 = z;
        }
    x = px >> 4; z = py >> 4;
    return x >= x0 && x <= x1 && z >= z0 - 1 && z <= z1;
}

/* is world pixel (px, py) on the flag (its pole tile and the cloth above)? */
int on_flag(int px, int py) {
    int i, x = px >> 4, z = py >> 4;
    for (i = 0; i < 512; i++)
        if (((u16*) (island() + 0x24))[i] == 0x584E) {
            int fx = (i >> 8) * 16 + (i & 15), fz = (i & 0xFF) >> 4;
            return x >= fx && x <= fx + 1 && z >= fz - 2 && z <= fz;
        }
    return 0;
}

/* ---- new game: assemble the island from the ROM's setup data ------------------------------- */
/* setup data: +0 magic, +8 left templates [4][256] u16, +0x808 right templates [4][256] u16,
 * +0x1008 islander records [n] x 32: npc_id u16, looks u8, umbrella u8, cloth u16, pad, name[8], catchphrase[10],
 * +0x1400 sprite sheets [n] x 0x1000, +0x13400 palettes [n] x 0x20 (already in GBA byte order) */
#define SETUP ((const u8*) CFG->setup_data)
#define ISL_A 0xF20                        /* the islander record in the island */

/* Saves made before the bag fix may have lost a house (or the flag, boat, sign) from the item map: taking an
 * item from the bag cleared the tile last pressed with A. Put each missing one back at its layout's tile. */
static int is_structure(u16 v) { return v == 0x5850 || v == 0x5851 || v == 0x584E || v == 0x584F || v == 0xA012; }

void repair_island(u8* isl) {
    int left = isl[0x1938], right = isl[0x1939], i, j;
    if (left > 3 || right > 3) return;
    u16* items = (u16*) (isl + 0x24);
    for (i = 0; i < 512; i++) {
        u16 v = i < 256 ? ((const u16*) (SETUP + 8 + left * 0x200))[i]
                        : ((const u16*) (SETUP + 0x808 + right * 0x200))[i - 256];
        if (!is_structure(v) || items[i] == v) continue;
        for (j = 0; j < 512 && items[j] != v; j++) {}
        if (j < 512) continue;                                     /* it is there, somewhere else */
        items[i] = v;
        ((u16*) (isl + 0x18F8))[(i >> 8) * 16 + ((i & 0xFF) >> 4)] &= ~(1 << (i & 15));   /* not buried */
    }
}

void build_island(u8* isl, int left, int right, int islander) {
    const u8* rom = (const u8*) CFG->rom_island;
    const u8* rec = SETUP + 0x1008 + islander * 32;
    u16* items = (u16*) (isl + 0x24);
    int i;
    for (i = 0; i < ISLAND_SIZE; i++) isl[i] = rom[i];
    for (i = 0; i < 256; i++) {
        items[i] = ((const u16*) (SETUP + 8 + left * 0x200))[i];
        items[256 + i] = ((const u16*) (SETUP + 0x808 + right * 0x200))[i];
    }
    u16 npc_id = rec[0] | rec[1] << 8;
    isl[ISL_A + 0] = npc_id; isl[ISL_A + 1] = npc_id >> 8;
    isl[ISL_A + 0x0C] = npc_id & 0xFF;
    isl[ISL_A + 0x0D] = rec[2];
    for (i = 0; i < 512; i++)                                      /* home: the islander cottage */
        if (items[i] == 0x5851) {
            int bx = i >> 8, ut = i & 0xFF;
            isl[ISL_A + 0x8D0] = 0; isl[ISL_A + 0x8D1] = 4 + bx; isl[ISL_A + 0x8D2] = 8;
            isl[ISL_A + 0x8D3] = ut & 15; isl[ISL_A + 0x8D4] = (ut >> 4) + 1;
            break;
        }
    for (i = 0; i < 10; i++) isl[ISL_A + 0x8D8 + i] = rec[16 + i];
    isl[ISL_A + 0x92A] = rec[4]; isl[ISL_A + 0x92B] = rec[5];
    isl[ISL_A + 0x931] = rec[3];
    isl[0x1938] = left; isl[0x1939] = right;
    isl[0x1944] = islander; isl[0x1945] = isl[0x1946] = isl[0x1947] = 0;
    for (i = 0; i < 0x1000; i++) isl[0x2948 + i] = SETUP[0x1400 + islander * 0x1000 + i];
    for (i = 0; i < 0x20; i++) isl[0x3948 + i] = SETUP[0x13400 + islander * 0x20 + i];
    u32 sum = 0;                                                   /* all bytes sum to 0, land info excluded */
    isl[0x397F] = 0;
    for (i = 0; i < ISLAND_SIZE; i++) if (i < 0x14 || i >= 0x24) sum += isl[i];
    isl[0x397F] = (u8) -sum;
}
