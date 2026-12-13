/* Inventory menu injected into the Animal Island GBA program.
 *
 * Called from the program's zoomed-view B handler (instead of "back to overview").
 * The game's main loop is paused while the menu is open; its VBlank interrupt keeps running
 * (music, and it uploads the shadow OAM / display registers we draw into).
 * All game addresses come from the config block the ROM builder writes at INV_CFG_ADDR.
 */
#include "mod.h"

enum { KEY_A = 1, KEY_B = 2, KEY_SELECT = 4, KEY_START = 8, KEY_RIGHT = 16, KEY_LEFT = 32, KEY_UP = 64, KEY_DOWN = 128, KEY_R = 256, KEY_L = 512 };
enum { CUR_ICON = 0x18, CUR_ITEM = 0x1A, CUR_TILE = 0x1E, CUR_STATE = 0x1F, CUR_TYPE = 0x24, CUR_ACRE = 0x28, CUR_FROM = 0x29 };
#define CUR_STATE_IDLE 1
#define CUR_STATE_PICKED 2
#define CUR_STATE_HOLDING 3

typedef int (*item_index_t)(u16);
static void unmute(void);
typedef void (*void_fn_t)(void);
typedef void (*sound_fn_t)(int);

static void vsync(void) {
    while (REG_VCOUNT >= 160) {}
    while (REG_VCOUNT < 160) {}
}

static u16 keys(void) { return ~REG_KEYINPUT & 0x3FF; }

/* show the shadow OAM / blend state on screen (the game's VBlank upload doesn't run while we
 * hold its main loop) */
/* Menus draw into LOG_OAM; present() merges it over the game's own sprites (kept, so roofs, palm crowns etc. stay
 * on screen under the dimming) into slots the game isn't showing. Menu sprites are priority 0, so they're on top. */
#define LOG_OAM ((u16*) ((u8*) CFG->scratch + 0x2400))
#define SAVED_OAM_ ((const u16*) ((u8*) CFG->scratch + 0x800))
#define KEEP_GAME_SPRITES (*(u8*) ((u8*) CFG->scratch + 0xC45))
#define IN_SETUP (*(u8*) ((u8*) CFG->scratch + 0xC46))   /* prompts over the setup screen hide its text */
/* Glyph tiles, within the tiles menus borrow (0x3C0-0x3FF, restored by menu_end): 0x3D3-0x3DF and 0x3E8-0x3FF
 * (37). 0x3C0-0x3C7 + 0x3E0-0x3E7 hold the tool icons (16x16, 2D) and 0x3C8-0x3D2 the digits and checkmark; the
 * setup screen shows no tool icons, so it uses 0x3E0-0x3E7 too (45). */
#define GLYPH_BASE 0x3D3
#define TOOL_ROW2 0x3E0
static int slot_free(const u16* o) {             /* disabled, or parked off screen */
    int y = o[0] & 0xFF, x = o[1] & 0x1FF;
    return (o[0] & 0x300) == 0x200 || (y >= 160 && y <= 192) || (x >= 240 && x <= 448);
}

/* (The menu's sprites go first: where a game sprite shows through the transparent part of a menu sprite with a
 * lower OAM number, the hardware would draw it with the menu's priority 0, above the dimming layer.) */
static void present(void) {
    u16* sh = (u16*) CFG->shadow_oam;
    const u16* log = LOG_OAM;
    int i, p = 0;
    for (i = 0; i < 128 && p < 128; i++) {          /* menu sprites first */
        const u16* o = log + i * 4;
        if ((o[0] & 0x300) == 0x200) continue;
        sh[p * 4] = o[0]; sh[p * 4 + 1] = o[1]; sh[p * 4 + 2] = o[2];
        p++;
    }
    for (i = 0; i < 128 && p < 128; i++) {          /* then the game's (they're static while a menu is open) */
        const u16* g = SAVED_OAM_ + i * 4;
        if (!KEEP_GAME_SPRITES || slot_free(g) || (g[2] & 0x3FF) == (CFG->hand_attr2 & 0x3FF)) continue;   /* not its hand */
        sh[p * 4] = g[0]; sh[p * 4 + 1] = g[1]; sh[p * 4 + 2] = g[2];
        p++;
    }
    for (; p < 128; p++) sh[p * 4] = 0x0200;
    vsync();
    for (i = 0; i < 512; i++) HW_OAM[i] = sh[i];
    REG_BLDALPHA = *(const u16*) CFG->shadow_bldalpha;
}

static void wait_release_quiet(void) {
    while (keys()) vsync();
}

/* ---- menu scaffolding: everything we touch is saved in EWRAM scratch and restored on exit ---- */
#define BORROW_FIRST 0x3C0                         /* OBJ tiles 0x3C0-0x3FF are borrowed by menus */
#define BORROW_N 64
#define SCR ((u8*) CFG->scratch)
#define SAVED_TILES ((u16*) (SCR + 0x000))         /* 64 tiles = 0x800 bytes */
#define SAVED_OAM ((u16*) (SCR + 0x800))           /* 0x400 */
#define SAVED_PALS ((u16*) (SCR + 0xC00))          /* 2 palettes */
#define SAVED_BLD ((u16*) (SCR + 0xC40))
#define SAVED_DISPCNT ((u16*) (SCR + 0xC42))       /* the overview runs with sprites off: menus turn them on */
#define DISPCNT_SHADOW ((u16*) (CFG->shadow_bldalpha + 0xE))
#define REG_DISPCNT (*(volatile u16*) 0x04000000)
#define menu_no_hand (*(u8*) (SCR + 0xC44))       /* sprites were off: the hand graphic isn't loaded */

typedef void (*sound_fn_t)(int);
#define SND_MOVE 1
#define SND_GIVE 3
#define SND_BURY 4
#define SND_ERR 2

static void blank_oam(u16* oam) {
    int i;
    for (i = 0; i < 128; i++) { oam[i * 4] = 0x0200; oam[i * 4 + 1] = 0; oam[i * 4 + 2] = 0; }
}

static void menu_begin(void) {
    const struct inv_cfg* c = CFG;
    volatile u16* vram = OBJ_VRAM + BORROW_FIRST * 16;
    volatile u16* pal = OBJ_PAL + c->icon_pal_slot * 16;
    int i, row;
    /* the sprites on screen (the game's shadow list can be half rebuilt: B opens the inventory from inside the
     * game's own frame) */
    for (i = 0; i < 512; i++) SAVED_OAM[i] = HW_OAM[i];
    for (i = 0; i < BORROW_N * 16; i++) SAVED_TILES[i] = vram[i];
    for (i = 0; i < 32; i++) SAVED_PALS[i] = pal[i];
    *SAVED_BLD = *(u16*) c->shadow_bldalpha;
    *SAVED_DISPCNT = *DISPCNT_SHADOW;
    KEEP_GAME_SPRITES = !IN_SETUP;     /* (the setup screen's own sprites would show the prompt's glyph tiles) */
    menu_no_hand = !(*DISPCNT_SHADOW & 0x1000);
    *DISPCNT_SHADOW |= 0x1000;
    REG_DISPCNT |= 0x1000;
    for (row = 0; row < 2; row++) {                     /* tool icons (2D mapping: two tile rows) */
        volatile u16* dst = OBJ_VRAM + (c->icon_tile_base + row * 32) * 16;
        const u16* src = (const u16*) (c->icon_tiles + row * 256);
        for (i = 0; i < 128; i++) dst[i] = src[i];
    }
    {                                                   /* digits 0-9 + checkmark */
        volatile u16* dst = OBJ_VRAM + c->digit_tile_base * 16;
        const u16* src = (const u16*) c->digit_tiles;
        for (i = 0; i < 11 * 16; i++) dst[i] = src[i];
    }
    for (i = 0; i < 32; i++) pal[i] = ((const u16*) c->icon_pals)[i];
    ((sound_fn_t) c->sound_fn)(SND_MOVE);
    wait_release_quiet();
    *(u16*) c->shadow_bldalpha = 0x060B;  /* darken: overlay 11/16 over the scene; priority-0 sprites on top */
}

/* leave the menu: blank the sprites for a frame (our icons would otherwise show with the borrowed
 * tiles restored), restore the game's state, and mark buttons still down as already held */
static void menu_end(void) {
    const struct inv_cfg* c = CFG;
    u16* oam = (u16*) c->shadow_oam;
    volatile u16* vram = OBJ_VRAM + BORROW_FIRST * 16;
    volatile u16* pal = OBJ_PAL + c->icon_pal_slot * 16;
    int i;
    vsync();
    for (i = 0; i < 128; i++) HW_OAM[i * 4] = 0x0200;
    REG_BLDALPHA = *SAVED_BLD;
    *DISPCNT_SHADOW = *SAVED_DISPCNT;
    REG_DISPCNT = *SAVED_DISPCNT;
    for (i = 0; i < 512; i++) oam[i] = SAVED_OAM[i];
    *(u16*) c->shadow_bldalpha = *SAVED_BLD;
    for (i = 0; i < BORROW_N * 16; i++) vram[i] = SAVED_TILES[i];
    for (i = 0; i < 32; i++) pal[i] = SAVED_PALS[i];
    *(volatile u16*) c->keys_held = keys();
}

static void put_sprite8(u16* oam, int slot, int x, int y, u16 attr2) {
    oam[slot * 4 + 0] = (u16) (y & 0xFF);                    /* square, 8x8 */
    oam[slot * 4 + 1] = (u16) (x & 0x1FF);
    oam[slot * 4 + 2] = attr2;
}

static void put_sprite(u16* oam, int slot, int x, int y, u16 attr2) {
    oam[slot * 4 + 0] = (u16) (y & 0xFF);                    /* square, normal */
    oam[slot * 4 + 1] = (u16) ((x & 0x1FF) | (1 << 14));     /* 16x16 */
    oam[slot * 4 + 2] = attr2;
}

/* icon attribute for an item, or 0 if it can't be held */
static u16 item_icon(u16 item, int* type_out) {
    int t = ((item_index_t) CFG->item_index_fn)(item);
    if (t < 0 || (t & 0x8000)) return 0;
    t &= 0xFFF;
    u16 icon = *(const u16*) (CFG->item_table + t * 12 + 4);
    if (icon == 0xFFF) return 0;
    if (type_out) *type_out = t;
    return icon;
}

static u16 icon_attr(u16 g) { return (u16) ((g & 0x3FF) | (g & 0xF000)); }

/* ---- inventory (B) ----------------------------------------------------------------------- */
/* The game's held-item setup thinks the item was just picked up from tile CUR_TILE (in the acre the cursor is
 * in), and clears that tile. CUR_TILE is only the last tile the player pressed A on: after A on the islander's
 * cottage (to call him out) or on the player's house, taking a tool from the bag deleted the house from the
 * island. So point it at a tile that has no item: the one under the cursor, else the nearest in the acre.
 * Never tile 0 of the left acre: the game drops the held item when (acre | from tile << 8) is 0 (after power-on
 * CUR_TILE was 0, so an item taken from the bag before any A press vanished, fruit paid for). */
static int empty_source_tile(u8* cur) {
    int px = *(int*) cur >> 8, pz = *(int*) (cur + 4) >> 8;
    int cx = px >> 4, cz = pz >> 4, acre = px >= 256 ? 16 : 0, best = -1, bd = 999, x, z;
    if (cx < acre) cx = acre;
    if (cx > acre + 15) cx = acre + 15;
    if (cz < 0) cz = 0;
    if (cz > 15) cz = 15;
    for (z = 0; z < 16; z++)
        for (x = acre; x < acre + 16; x++) {
            int d = (x > cx ? x - cx : cx - x) + (z > cz ? z - cz : cz - z);
            if (d < bd && tile_item(x, z) == 0 && (x | z)) { bd = d; best = z * 16 + (x & 15); }
        }
    return best;
}

static void give(u8* cur, u16 item) {
    int type, src = empty_source_tile(cur);
    u16 icon = item_icon(item, &type);
    if (!icon || src < 0) return;
    *(u16*) (cur + CUR_ICON) = icon;
    *(u16*) (cur + CUR_ITEM) = item;
    cur[CUR_TYPE] = (u8) type;
    cur[CUR_TILE] = (u8) src;
    cur[CUR_ACRE] = (*(int*) cur >> 8) >= 256;
    cur[CUR_FROM] = (u8) src;
    ((sound_fn_t) CFG->sound_fn)(SND_GIVE);
    cur[CUR_STATE] = CUR_STATE_PICKED;
    ((void_fn_t) CFG->held_setup_fn)();
}

typedef int (*check_fn_t)(void);
#define TAB_GIVE 0
#define TAB_BURY 1

/* the sapling a buried fruit grows into, or 0 */
static u16 sapling_for(u16 item) {
    switch (item) {
    case 0x2800: return 0x805;   /* apple  */
    case 0x2804: return 0x80D;   /* orange */
    case 0x2803: return 0x815;   /* peach  */
    case 0x2802: return 0x81D;   /* pear   */
    case 0x2801: return 0x825;   /* cherry */
    case 0x2807: return 0x854;   /* coconut -> palm */
    }
    return 0;
}

/* What actually goes in the ground for a find. The islander never digs up what was buried: the buried
 * item's type picks a loot row and he rolls a find from it. Finds whose type has no row (fossil, K.K. song,
 * umbrella, seeds, trash) are buried as a Bell bag instead, which rolls from that bag's row:
 * 30,000 (island furniture, NES game, rare furniture), 10,000 (mixed), 1,000 (clothes), 100 (flowers, trash). */
static u16 buried_as(u16 item) {
    /* every duplicate rolls from the 30,000-Bell row: duplicates are the way to the rare finds */
    return (item >= COLL_FIRST && item < COLL_FIRST + COLL_KINDS) ? 0x2102 : item;
}

/* bury `item` (or plant its sapling) on the tile under the hand; 0 if that tile can't take it */
static int bury_here(u8* cur, u16 item) {
    int px = *(int*) cur >> 8, py = *(int*) (cur + 4) >> 8;     /* cursor world position (24.8) */
    *(int*) (cur + 0x10) = px;                           /* inputs of the game's own drop check */
    *(int*) (cur + 0x14) = py;
    if (((check_fn_t) CFG->drop_check_fn)() != 0) return 0;
    int x = px >> 4, z = py >> 4;
    if (!tile_free(x, z)) return 0;
    u16 sap = sapling_for(item);
    if (sap) place_item(x, z, sap, 0);
    else place_item(x, z, buried_as(item), 1);
    return 1;
}

static int is_fruit(u16 item) { return (item >= 0x2800 && item <= 0x2804) || item == 0x2807; }

/* Bells to take `item` from the inventory: golden tools until bought (then free), fruit every time.
 * 0 = free (a spare find from the collection is free: it is paid for with the find). */
static u32 price_of(u16 item) {
    if (item >= GOLDEN_FIRST && item < GOLDEN_FIRST + 4)
        return (VARS->unlocked & (1u << (item - GOLDEN_FIRST))) ? 0 : CFG->golden_price;
    if (is_fruit(item)) return CFG->fruit_price;
    return 0;
}

/* collection kind of a special find, or -1 */
static int coll_kind(u16 item) {
    int k = item - COLL_FIRST;
    return (k >= 0 && k < COLL_KINDS && k != COLL_HOLE) ? k : -1;
}

/* Bury tab: the configured fruit, then every find the player owns more than one of (one always stays) */
/* the special finds in display order, grouped by icon: the furniture leaves, the treasure chests (K.K. song,
 * carpets, wallpapers, shirts), then the others (NES game, fossil, gyroid, umbrella, flower seeds, trash) */
static const u8 COLL_ORDER[COLL_GOAL] = { 0, 1, 2, 4, 6, 9, 10, 11, 12, 13, 14, 3, 5, 7, 8, 16, 17 };

static int bury_list(u16* items, u16* over) {
    int n = 0, k, i;
    for (k = 0; k < (int) CFG->bury_count && n < INV_MAX_ITEMS; k++) {
        items[n] = CFG->bury_items[k]; over[n] = CFG->bury_override[k]; n++;
    }
    for (i = 0; i < COLL_GOAL && n < INV_MAX_ITEMS; i++) {
        k = COLL_ORDER[i];
        if (VARS->counts[k] >= 2) { items[n] = (u16) (COLL_FIRST + k); over[n] = 0; n++; }
    }
    return n;
}

static int draw_number(u16* oam, int slot, int x_right, int y, u32 value);
static int draw_text(u16* oam, int slot, int* tile, int x, int y, const char* str);
static void glyph_cache_reset(void);

/* Bells, right-aligned at x_right: a bag of Bells, then the number ('@' is the font's bag sign) */
static int draw_bells(u16* oam, int slot, int* tile, int x_right, int y, u32 bells) {
    int used = draw_number(oam, slot, x_right, y, bells), w = 6;
    for (u32 b = bells; b >= 10; b /= 10) w += 6;
    return used + draw_text(oam, slot + used, tile, x_right - w - 7, y, "@");
}

/* the time of day, "HH:MM" from x (the digits use the digit tiles, only ':' takes a glyph tile) */
static int draw_clock(u16* oam, int slot, int* tile, int x, int y, int secs) {
    int d[4] = { secs / 36000 % 3, secs / 3600 % 10, secs / 600 % 6, secs / 60 % 10 }, used = 0, i;
    for (i = 0; i < 4; i++) used += draw_number(oam, slot + used, x + 6 + 6 * i + (i >= 2 ? 6 : 0), y, d[i]);
    return used + draw_text(oam, slot + used, tile, x + 12, y, ":");
}

/* a price under an icon: "10k" for whole thousands (5 digits don't fit between icons) */
static int draw_price(u16* oam, int slot, int* tile, int x_right, int y, u32 price) {
    if (price >= 1000 && price % 1000 == 0) {
        int used = draw_number(oam, slot, x_right - 6, y, price / 1000);
        return used + draw_text(oam, slot + used, tile, x_right - 6, y, "k");
    }
    return draw_number(oam, slot, x_right, y, price);
}

void inventory_open(void) {
    u8* cur = (u8*) CFG->cursor;
    u16* oam = LOG_OAM;
    int i;

    if (cur[CUR_STATE] != CUR_STATE_IDLE) return;              /* hand busy */
    u16 bitems[INV_MAX_ITEMS], bover[INV_MAX_ITEMS];
    int count[2] = { (int) CFG->count, bury_list(bitems, bover) };
    const u16* list[2] = { CFG->items, bitems };
    const u16* over[2] = { CFG->attr2_override, bover };
    if (count[0] > INV_MAX_ITEMS) count[0] = INV_MAX_ITEMS;
    if (count[0] + count[1] == 0) return;
    int tab = count[TAB_GIVE] ? TAB_GIVE : TAB_BURY;

    menu_begin();
    u16 hand_attr2 = (u16) CFG->hand_attr2;
    u16 icons[INV_MAX_ITEMS];
    int n = 0, cols = 1, x0 = 0, y0 = 0, sel = 0, built = -1;
    const int step = 28;
    u16 prev = 0;
    int now = time_now(), now_timer = 0;
    for (;;) {
        if (++now_timer >= 60) { now_timer = 0; now = time_now(); }
        if (built != tab) {                                    /* (re)lay out the current tab */
            n = count[tab];
            for (i = 0; i < n; i++) {
                u16 g = item_icon(list[tab][i], 0);
                icons[i] = g ? (over[tab][i] ? over[tab][i] : g) : 0;
            }
            cols = n < 6 ? (n ? n : 1) : 6;
            int rows = (n + cols - 1) / cols;
            x0 = (240 - (cols - 1) * step - 16) / 2;
            y0 = (160 + 16 - (rows - 1) * step - 16) / 2;
            sel = 0;
            built = tab;
        }
        blank_oam(oam);
        int slot = 3 + INV_MAX_ITEMS, tile = GLYPH_BASE;   /* free sprites after the icons */
        glyph_cache_reset();
        slot += draw_clock(oam, slot, &tile, 12, 6, now);               /* time of day, top left */
        slot += draw_bells(oam, slot, &tile, 228, 6, VARS->bells);      /* Bells, top right */
        put_sprite(oam, 1, 98, 8, CFG->tab_give_attr2);       /* tabs: active solid, other faded */
        put_sprite(oam, 2, 126, 8, CFG->tab_bury_attr2);
        oam[(tab == TAB_GIVE ? 2 : 1) * 4] |= 1 << 10;
        if (n) {
            int sx = x0 + (sel % cols) * step, sy = y0 + (sel / cols) * step;
            put_sprite(oam, 0, sx + 9, sy + 9, (u16) (hand_attr2 & ~0x0C00));   /* hand on top */
            for (i = 0; i < n; i++) {
                int ix = x0 + (i % cols) * step, iy = y0 + (i / cols) * step;
                if (icons[i]) put_sprite(oam, 3 + i, ix, iy, icon_attr(icons[i]));
                u32 price = price_of(list[tab][i]);
                int k = tab == TAB_BURY ? coll_kind(list[tab][i]) : -1;
                if (price) slot += draw_price(oam, slot, &tile, ix + 18, iy + 16, price);   /* locked: price */
                else if (k >= 0) {                                 /* spares: "x2" */
                    int used = draw_number(oam, slot, ix + 18, iy + 16, VARS->counts[k] - 1u);
                    int digits = used;
                    slot += used;
                    slot += draw_text(oam, slot, &tile, ix + 12 - digits * 6, iy + 16, "x");
                }
            }
        }
        present();
        u16 k = keys(), pressed = k & ~prev;
        prev = k;
        if ((pressed & (KEY_L | KEY_R)) && count[tab ^ 1]) { tab ^= 1; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); continue; }
        int nsel = sel;
        if (pressed & KEY_RIGHT) nsel = sel + 1;
        if (pressed & KEY_LEFT) nsel = sel - 1;
        if (pressed & KEY_DOWN) nsel = sel + cols;
        if (pressed & KEY_UP) nsel = sel - cols;
        if (nsel != sel && nsel >= 0 && nsel < n) { sel = nsel; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); }
        if (pressed & KEY_B) break;
        if ((pressed & KEY_A) && n && icons[sel]) {
            u16 item = list[tab][sel];
            u32 price = price_of(item);
            if (price > VARS->bells) { ((sound_fn_t) CFG->sound_fn)(SND_ERR); continue; }
            menu_end();
            if (tab == TAB_GIVE) {
                give(cur, item);
                VARS->hand_src = item;                                   /* B puts it back */
                VARS->hand_paid = is_fruit(item) ? price : 0;            /* (a golden tool stays bought) */
            }
            else if (!bury_here(cur, item)) { ((sound_fn_t) CFG->sound_fn)(SND_ERR); return; }   /* nothing spent */
            else {
                int k = coll_kind(item);
                if (k >= 0 && VARS->counts[k] > 1) VARS->counts[k]--;
                ((sound_fn_t) CFG->sound_fn)(SND_BURY);
            }
            if (price) {
                VARS->bells -= price;
                if (item >= GOLDEN_FIRST && item < GOLDEN_FIRST + 4) VARS->unlocked |= 1u << (item - GOLDEN_FIRST);
            }
            return;
        }
    }
    menu_end();
}

/* ---- collection (SELECT) ----------------------------------------------------------------- */
static int glyph_index(char ch) {
    const char* f = (const char*) CFG->font_chars;
    int i;
    for (i = 0; f[i]; i++) if (f[i] == ch) return i;
    return 0;                                              /* first glyph is ' ' */
}

/* glyph -> borrowed tile, per frame (each distinct character uses one tile) */
#define GLYPH_CACHE ((u8*) (SCR + 0xC50))          /* 128 bytes: tile offset + 1, 0 = not loaded */
static void glyph_cache_reset(void) { for (int i = 0; i < 128; i++) GLYPH_CACHE[i] = 0; }

/* draw `str` as 8x8 sprites (6 px apart); new glyphs are loaded into borrowed tiles from `*tile` */
static int draw_text(u16* oam, int slot, int* tile, int x, int y, const char* str) {
    int used = 0;
    for (; *str && slot + used < 128; str++, x += 6) {
        u8 ch = (u8) *str & 0x7F;
        if (ch == ' ') continue;
        int t;
        if (GLYPH_CACHE[ch]) t = GLYPH_BASE + GLYPH_CACHE[ch] - 1;
        else {
            if (!IN_SETUP && *tile >= TOOL_ROW2 && *tile < TOOL_ROW2 + 8) *tile = TOOL_ROW2 + 8;
            if (*tile >= 0x400) continue;                  /* out of borrowed tiles */
            t = (*tile)++;
            GLYPH_CACHE[ch] = (u8) (t - GLYPH_BASE + 1);
            volatile u16* dst = OBJ_VRAM + t * 16;
            const u16* src = (const u16*) (CFG->font_tiles + glyph_index((char) ch) * 32);
            for (int i = 0; i < 16; i++) dst[i] = src[i];
        }
        put_sprite8(oam, slot + used, x, y, (u16) (t | (CFG->icon_pal_slot << 12)));
        used++;
    }
    return used;
}

static int draw_number(u16* oam, int slot, int x_right, int y, u32 value) {
    /* (also used by the inventory) */
    int digits[8], nd = 0, used = 0;
    do { digits[nd++] = value % 10; value /= 10; } while (value && nd < 8);
    int x = x_right - nd * 6;
    while (nd-- && slot + used < 128) {
        put_sprite8(oam, slot + used, x, y, (u16) ((CFG->digit_tile_base + digits[nd]) | (CFG->icon_pal_slot << 12)));
        x += 6; used++;
    }
    return used;
}

static const char* coll_name(int k) {
    const char* p = (const char*) CFG->coll_names;
    while (k--) while (*p++) {}
    return p;
}

/* Bells for selling one duplicate of collection kind k (FEA1 + k) */
static u32 sell_price(int k) {
    switch (k) {
    case 0: case 9: case 11: case 13: case 17: return 300;      /* furniture, carpet, wallpaper, shirt, trash */
    case 2: case 3: case 4: return 3000;                         /* prize furniture, NES game, island furniture */
    }
    return 1000;                                                 /* rare versions, fossil, K.K., gyroid, umbrella, seeds */
}

void collection_open(void) {
    struct mod_vars* v = VARS;
    u16* oam = LOG_OAM;
    int i, sel = 0;
    /* the 17 collectibles, in code order without the hole */
    int kinds[COLL_KINDS], nk = 0;
    for (i = 0; i < COLL_GOAL; i++) kinds[nk++] = COLL_ORDER[i];

    menu_begin();
    u16 hand_attr2 = (u16) CFG->hand_attr2;
    const u16 pal = (u16) (CFG->icon_pal_slot << 12);
    u16 prev = 0;
    for (;;) {
        blank_oam(oam);
        int slot = 0, tile = GLYPH_BASE, have = 0;
        glyph_cache_reset();
        for (i = 0; i < nk; i++) if (v->counts[kinds[i]]) have++;
        slot += draw_text(oam, slot, &tile, (240 - 10 * 6) / 2, 6, "COLLECTION");
        {   /* header: N/17 on the left, Bells on the right */
            slot += draw_number(oam, slot, 22, 6, have);
            slot += draw_text(oam, slot, &tile, 22, 6, "/");
            slot += draw_number(oam, slot, 40, 6, COLL_GOAL);
            slot += draw_bells(oam, slot, &tile, 228, 6, v->bells);
        }
        int sx = 0, sy = 0;
        for (i = 0; i < nk; i++) {
            int k = kinds[i], x = 18 + (i % 6) * 36, y = 24 + (i / 6) * 36;
            u16 g = item_icon(COLL_FIRST + k, 0);
            if (i == sel) { sx = x; sy = y; }
            if (!v->counts[k]) slot += draw_text(oam, slot, &tile, x + 5, y + 4, "?");   /* not found yet */
            else if (g) put_sprite(oam, slot++, x, y, icon_attr(g));
            if (v->counts[k]) put_sprite8(oam, slot++, x + 14, y - 3, (u16) (CFG->check_tile | pal));
        }
        put_sprite(oam, slot++, sx + 9, sy + 9, (u16) (hand_attr2 & ~0x0C00));
        if (v->counts[kinds[sel]] >= 2) {   /* duplicates can be sold */
            int used = draw_number(oam, slot, 240, 0, sell_price(kinds[sel]));   /* (measure) */
            int w = 13 * 6 + used * 6, x = (240 - w) / 2;
            for (i = 0; i < used; i++) oam[(slot + i) * 4] = 160;                /* hide the measuring copy */
            slot += draw_text(oam, slot, &tile, x, 134, "A: Sell for @");
            slot += draw_number(oam, slot, x + w, 134, sell_price(kinds[sel]));
        }
        {   /* name of the selected kind (and how many), centred at the bottom */
            const char* name = coll_name(kinds[sel]);
            int len = 0, n = v->counts[kinds[sel]], nd = n >= 100 ? 3 : n >= 10 ? 2 : 1;
            while (name[len]) len++;
            int w = (len + (n ? 2 + nd : 0)) * 6, x = (240 - w) / 2;
            slot += draw_text(oam, slot, &tile, x, 146, name);
            if (n) {
                slot += draw_text(oam, slot, &tile, x + (len + 1) * 6, 146, "x");
                slot += draw_number(oam, slot, x + w, 146, n);
            }
        }
        /* the hand must be drawn above the icons: move it to sprite 0 */
        {
            u16 t0 = oam[0], t1 = oam[1], t2 = oam[2];
            int hs = 0;
            for (i = 0; i < 128; i++) if (oam[i * 4 + 2] == (u16) (hand_attr2 & ~0x0C00)) { hs = i; break; }
            oam[0] = oam[hs * 4]; oam[1] = oam[hs * 4 + 1]; oam[2] = oam[hs * 4 + 2];
            oam[hs * 4] = t0; oam[hs * 4 + 1] = t1; oam[hs * 4 + 2] = t2;
        }
        present();
        u16 k = keys(), pressed = k & ~prev;
        prev = k;
        int nsel = sel;
        if (pressed & KEY_RIGHT) nsel = sel + 1;
        if (pressed & KEY_LEFT) nsel = sel - 1;
        if (pressed & KEY_DOWN) nsel = sel + 6;
        if (pressed & KEY_UP) nsel = sel - 6;
        if (nsel != sel && nsel >= 0 && nsel < nk) { sel = nsel; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); }
        if (pressed & KEY_A) {
            int k = kinds[sel];
            if (v->counts[k] >= 2) { v->counts[k]--; v->bells += sell_price(k); ((sound_fn_t) CFG->sound_fn)(SND_GIVE); }
            else ((sound_fn_t) CFG->sound_fn)(SND_ERR);
        }
        if (pressed & KEY_B) break;
    }
    menu_end();
}

/* empty the hand without dropping (after storing the held item) */
static void clear_hand(u8* cur) {
    tile_release((cur[CUR_ACRE] ? 16 : 0) + (cur[CUR_FROM] & 15), cur[CUR_FROM] >> 4);   /* (ground pickups) */
    static const u8 zero[] = { 0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x20, 0x21, 0x24, 0x25, 0x29 };
    unsigned i;
    for (i = 0; i < sizeof zero; i++) cur[zero[i]] = 0;
    cur[0x22] = 4;
    cur[CUR_STATE] = CUR_STATE_IDLE;
    u8* h = (u8*) CFG->hand_obj;
    *(u32*) (h + 0) = 0; *(u32*) (h + 4) = 0; *(u16*) (h + 0x3E) = 0; *(u32*) (h + 0x40) = 0; h[0x50] = 0;
    *(volatile u8*) (CFG->live_map + 0x419) = 0;   /* stop drawing the held-item sprite (set again on pickup) */
}

/* `q` Yes / No. Returns 1 for Yes. */
static int confirm(const char* q) {
    int qlen = 0;
    while (q[qlen]) qlen++;
    u16* oam = LOG_OAM;
    int sel = 0, yes = 0;
    menu_begin();
    u16 hand = (u16) (CFG->hand_attr2 & ~0x0C00);
    u16 prev = keys();                                       /* START is still held */
    for (;;) {
        int slot = 1, tile = GLYPH_BASE;
        blank_oam(oam);
        glyph_cache_reset();
        slot += draw_text(oam, slot, &tile, (240 - qlen * 6) / 2, 62, q);
        slot += draw_text(oam, slot, &tile, 84, 86, "Yes");
        slot += draw_text(oam, slot, &tile, 144, 86, "No");
        if (menu_no_hand) slot += draw_text(oam, slot, &tile, sel ? 134 : 74, 86, ">");
        else put_sprite(oam, 0, sel ? 158 : 104, 84, hand);    /* the hand points left: right of the choice */
        present();
        u16 k = keys(), pressed = k & ~prev;
        prev = k;
        if (pressed & (KEY_LEFT | KEY_RIGHT | KEY_UP | KEY_DOWN)) { sel ^= 1; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); }
        if (pressed & KEY_A) { yes = !sel; break; }
        if (pressed & KEY_B) break;
    }
    menu_end();
    return yes;
}

/* "What time is it?": hours and minutes (24-hour clock), the field being set blinks. Up/Down change it (held:
 * repeats), Left/Right switch fields, A accepts. B returns -1 when `can_cancel`. Returns seconds since midnight. */
static int ask_time(int secs, int can_cancel) {
    u16* oam = LOG_OAM;
    int h = secs / 3600 % 24, m = secs / 60 % 60, field = 0, held_for = 0, blink = 0, result = -1;
    menu_begin();
    u16 prev = keys();
    for (;;) {
        int slot = 1, tile = GLYPH_BASE, i;
        int digit[4] = { h / 10, h % 10, m / 10, m % 10 }, hide = (blink & 31) >= 22;
        blank_oam(oam);
        glyph_cache_reset();
        /* (24 glyph tiles in all: the digits use the Bells digits instead, and the hints stay short) */
        slot += draw_text(oam, slot, &tile, 72, 50, "What time is it?");
        for (i = 0; i < 4; i++)
            if (!(hide && i / 2 == field)) slot += draw_number(oam, slot, 111 + 6 * i + (i >= 2 ? 6 : 0), 72, digit[i]);
        slot += draw_text(oam, slot, &tile, 117, 72, ":");
        slot += draw_text(oam, slot, &tile, can_cancel ? 51 : 78, 96, can_cancel ? "Up/Down   A OK   B back" : "Up/Down   A OK");
        present();
        blink++;
        u16 k = keys(), pressed = k & ~prev;
        prev = k;
        held_for = (k & (KEY_UP | KEY_DOWN)) ? held_for + 1 : 0;
        int step = (pressed & KEY_UP) ? 1 : (pressed & KEY_DOWN) ? -1 : 0;
        if (!step && held_for > 18 && (held_for & 3) == 0) step = (k & KEY_UP) ? 1 : -1;
        if (step) {
            if (field == 0) h = (h + step + 24) % 24; else m = (m + step + 60) % 60;
            blink = 0;
            ((sound_fn_t) CFG->sound_fn)(SND_MOVE);
        }
        if (pressed & (KEY_LEFT | KEY_RIGHT)) { field ^= 1; blink = 0; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); }
        if (pressed & KEY_A) { result = h * 3600 + m * 60; break; }
        if ((pressed & KEY_B) && can_cancel) break;
    }
    menu_end();
    return result;
}

/* the time the dialog starts from: the cartridge clock (likely right) on a first setting, else the game's time */
static int time_guess(void) {
    int r = VARS->time_set ? -1 : rtc_seconds();
    return r >= 0 ? r : clock_now();
}

/* START: save and go back to the title screen. The restart is a clean power-on as far as the loader and
 * program can tell: RAM, VRAM and I/O cleared like the BIOS does at boot (RegisterRamReset 0xFF; the
 * sound engine relies on it), SOUNDBIAS back to its boot value 0x200, then SoftReset into the ROM entry:
 * title, then the loader hook loads this save. */
static void restart(int save) {
    int i;
    if (save) save_now();
    ((sound_fn_t) CFG->sound_fn)(SND_GIVE);
    for (i = 0; i < 30; i++) vsync();
    *(volatile u16*) 0x04000208 = 0;                         /* IME off */
    *(volatile u16*) 0x04000200 = 0;                         /* IE off, IF acknowledged: a real BIOS boot turns */
    *(volatile u16*) 0x04000202 = 0xFFFF;                    /* IME on at once, and a pending VBlank would jump to */
                                                             /* the cleared IRQ vector (0) = reset, forever */
    for (i = 0; i < 4; i++) *(volatile u16*) (0x040000BA + 12 * i) = 0;   /* stop DMA */
    *(volatile u8*) 0x03007FFA = 0;                          /* SoftReset: restart from ROM */
    /* No stack use after the RAM clear. The official BIOS keeps its return address on the caller's stack during
     * RegisterRamReset, and the game's stack (about 0x03007B00) is in the area it clears: the call would then
     * return to 0 (reset) forever. So the stack moves first to 0x03007F00 (the BIOS's own sp_sys), in the top
     * 0x200 bytes that it keeps. */
    __asm__ volatile("mov r1, #0xC0\n\tlsl r1, r1, #18\n\t"                    /* 0x03000000 */
                     "mov r2, #0x7F\n\tlsl r2, r2, #8\n\tadd r1, r1, r2\n\t"   /* + 0x7F00 */
                     "mov sp, r1\n\t"
                     "mov r0, #0xFF\n\t"                   /* (divided Thumb syntax) */
                     "swi 0x01\n\t"
                     "mov r1, #0x80\n\tlsl r1, r1, #19\n\tadd r1, #0x88\n\t"     /* 0x04000088 SOUNDBIAS */
                     "mov r2, #0x80\n\tlsl r2, r2, #2\n\tstrh r2, [r1]\n\t"      /* = 0x200 */
                     "swi 0x00" ::: "r0", "r1", "r2", "r3", "memory");
}

static int is_tool(u16 item) {
    return (item >= 0x2200 && item <= 0x2203) || (item >= GOLDEN_FIRST && item < GOLDEN_FIRST + 4);
}

/* B while holding: an item from the inventory goes back (fruit refunded), and so does any tool, including
 * ones the islander left lying around (tools are unlimited in the inventory); anything else picked up off
 * the ground goes back to its tile. */
static void put_back(u8* cur) {
    u16 item = *(u16*) (cur + CUR_ITEM);
    if ((VARS->hand_src && VARS->hand_src == item) || is_tool(item)) {
        if (VARS->hand_src == item) VARS->bells += VARS->hand_paid;
        VARS->hand_src = 0; VARS->hand_paid = 0;
    } else {
        int x = (cur[CUR_ACRE] ? 16 : 0) + (cur[CUR_FROM] & 15), z = cur[CUR_FROM] >> 4;
        /* the game reserves the tile (0x7777) while its item is in the hand */
        if (tile_item(x, z) != 0 || (tile_live(x, z) != 0x7777 && !tile_free(x, z))) {
            ((sound_fn_t) CFG->sound_fn)(SND_ERR); return;
        }
        place_item(x, z, item, 0);
    }
    clear_hand(cur);
    ((sound_fn_t) CFG->sound_fn)(SND_MOVE);
}

/* ---- new game: choose the island and the islander ------------------------------------------- */
/* The setup screen ends in a restart, so it takes the display over: BG2 becomes a 256-colour layer with its own
 * tiles at 0x06008000 (240x120 picture = 450 tiles + 1 solid tile) and map at 0x0600F800, showing the whole island
 * scaled to fit. The picture is built from the game's own graphics: the program's ground maps for the layout,
 * its map builder (0x0201D184) draws the item layer (houses, flowers, boat, sign), then palms, roofs and the flag from
 * their sprite tiles. In 8bpp a pixel is just palette bank * 16 + colour, so the BG palette is used as is
 * (sprite palettes 0/3/4/7 are copied into BG banks 12-15). */
#define SHADOW(o) (*(volatile u16*) (CFG->shadow_bldalpha + (o)))   /* register copies the VBlank IRQ uploads */
#define SH_BLDY 2
#define SH_BLDCNT 4
#define SH_BG2CNT 10
#define SH_DISPCNT 14
#define SH_BG2SCROLL 0x28                                            /* 0x03002394: BG2 x, y */
#define PIC_TILES ((volatile u16*) 0x06008000)
#define PIC_MAP ((volatile u16*) 0x0600F800)
#define ITEM_MAP ((const u16*) (SCR + 0x1000))                      /* copy of the item layer (2 x 32x32) */
#define NPC_TILE 0x384                    /* borrowed OBJ tiles: islander head 0x384, body 0x386 (2D) */
#define NPC_PAL 12
#define SETUP_ROM ((const u8*) CFG->setup_data)
#define MAP_BUILD 0x0201D185                  /* program: build the live map + item layer from the island */

static void setup_display(void) {
    int i;
    for (i = 0; i < 32 * 32; i++)
        PIC_MAP[i] = (i >> 5) < 15 && (i & 31) < 30 ? (u16) ((i >> 5) * 30 + (i & 31)) : 450;
    for (i = 0; i < 32; i++) PIC_TILES[450 * 32 + i] = 0xB1B1;            /* text band: BG colour 0xB1 */
    *(volatile u16*) (0x05000000 + 0xB1 * 2) = 0x1062;
    for (i = 0; i < 4; i++) {                                              /* sprite palettes -> BG banks 12-15 */
        static const u8 src[4] = { 0, 3, 4, 7 };
        int k;
        for (k = 0; k < 16; k++) *(volatile u16*) (0x05000000 + ((12 + i) * 16 + k) * 2) = OBJ_PAL[src[i] * 16 + k];
    }
    SHADOW(SH_BLDCNT) = 0x00E4;                 /* brightness fade on the picture (BG2 + backdrop): the text stays */
    SHADOW(SH_BG2SCROLL) = 0; SHADOW(SH_BG2SCROLL + 2) = 0;
    SHADOW(SH_BG2CNT) = 0x1F89;                 /* priority 1, char base 2, 8bpp, map 31 */
    SHADOW(SH_DISPCNT) = 0x1400;                /* mode 0, BG2 + sprites, 2D sprite tiles */
    *(volatile u16*) 0x04000050 = 0x00E4; *(volatile u16*) 0x04000018 = 0; *(volatile u16*) 0x0400001A = 0;
    *(volatile u16*) 0x0400000C = 0x1F89; REG_DISPCNT = 0x1400;
}

static inline __attribute__((always_inline)) int bg_pixel(u16 e, int x, int y) {   /* 4bpp tile pixel -> 8bpp colour, 0 = clear */
    if (e & 0x400) x = 7 - x;
    if (e & 0x800) y = 7 - y;
    u16 w = *(volatile u16*) (0x06000000 + (e & 0x3FF) * 32 + y * 4 + (x >> 1 & ~1));
    int nib = (w >> ((x & 3) * 4)) & 15;
    return nib ? (e >> 12) * 16 + nib : 0;
}

/* sprite pieces drawn on top: offset from the object's tile, 2D sprite tile, size (8 px units), BG bank, flip */
struct piece { s8 dx, dy; u16 tile; u8 w, h, bank, flip; };
static const struct piece PALM[] = { { -8, -23, 578, 4, 2, 14, 0 }, { -24, -59, 646, 8, 8, 12, 0 } };
static const struct piece HOUSE_P[] = { { 9, -24, 326, 4, 4, 13, 2 }, { -15, -24, 326, 4, 4, 13, 3 }, { -3, -32, 884, 4, 1, 13, 0 } };
static const struct piece HOUSE_I[] = { { 0, -8, 554, 2, 4, 13, 0 }, { -16, -36, 518, 4, 4, 13, 1 }, { 16, -36, 520, 2, 4, 13, 0 } };
static const struct piece FLAG[] = { { 4, -32, 215, 1, 4, 12, 0 }, { 12, -33, 790, 1, 2, 15, 3 }, { 20, -34, 790, 1, 2, 15, 1 } };

static int spr_pixel(const struct piece* p, int x, int y) {
    if (p->flip & 1) x = p->w * 8 - 1 - x;
    if (p->flip & 2) y = p->h * 8 - 1 - y;
    int t = p->tile + (y >> 3) * 32 + (x >> 3);
    u16 w = *(volatile u16*) (0x06010000 + t * 32 + (y & 7) * 4 + ((x & 7) >> 1 & ~1));
    int nib = (w >> ((x & 3) * 4)) & 15;
    return nib ? p->bank * 16 + nib : 0;
}

static void pic_put(int ox, int oy, int c) {   /* one 8bpp pixel of the picture */
    volatile u16* h = PIC_TILES + ((oy >> 3) * 30 + (ox >> 3)) * 32 + (oy & 7) * 4 + ((ox & 7) >> 1);
    *h = (ox & 1) ? (u16) ((*h & 0x00FF) | c << 8) : (u16) ((*h & 0xFF00) | c);
}

#define TO_PIC(v) ((v) * 15 / 32)                                    /* world px (512x256) -> picture (240x120) */
#define WX ((u16*) (SCR + 0x2000))                                   /* picture column / row -> world px */
#define WY ((u16*) (SCR + 0x2200))

static void draw_pieces(int tx, int tz, const struct piece* ps, int n) {
    int i, ox, oy;
    for (i = 0; i < n; i++) {
        const struct piece* p = &ps[i];
        int x0 = tx * 16 + p->dx, y0 = tz * 16 + p->dy;
        for (oy = TO_PIC(y0 < 0 ? 0 : y0); oy <= TO_PIC(y0 + p->h * 8) && oy < 120; oy++)
            for (ox = TO_PIC(x0 < 0 ? 0 : x0); ox <= TO_PIC(x0 + p->w * 8) && ox < 240; ox++) {
                int sx = WX[ox] - x0, sy = WY[oy] - y0;
                if (sx < 0 || sy < 0 || sx >= p->w * 8 || sy >= p->h * 8) continue;
                int c = spr_pixel(p, sx, sy);
                if (c) pic_put(ox, oy, c);
            }
    }
}

static void set_fade(int level) {               /* 0 = picture visible .. 16 = black */
    SHADOW(SH_BLDY) = (u16) level;
    *(volatile u16*) 0x04000054 = (u16) level;
}

static void fade(int from, int to) {
    int i;
    for (i = 0; i <= 8; i++) { vsync(); set_fade(from + (to - from) * i / 8); }
}

static void render_island(int left, int right, int npc) {
    u8* isl = *(u8**) CFG->island_ptr;
    int ox, oy, i;
    build_island(isl, left, right, npc);
    ((void (*)(void)) MAP_BUILD)();                                   /* the game draws this layout's item layer */
    for (i = 0; i < 0x800; i++) ((u16*) ITEM_MAP)[i] = *(volatile u16*) (0x0600C000 + i * 2);
    setup_display();
    for (i = 0; i < 240; i++) WX[i] = (u16) (i * 32 / 15);
    for (i = 0; i < 120; i++) WY[i] = (u16) (i * 32 / 15);
    const u16* gl = (const u16*) (CFG->ground_left + left * 0x800);
    const u16* gr = (const u16*) (CFG->ground_right + right * 0x800);
    for (oy = 0; oy < 120; oy++) {
        int wy = WY[oy], row = (wy >> 3) * 32, py = wy & 7;
        const u16* il = ITEM_MAP + row, * ir = ITEM_MAP + 0x400 + row, * gL = gl + row, * gR = gr + row;
        volatile u16* dst = PIC_TILES + (oy >> 3) * 30 * 32 + (oy & 7) * 4;
        for (ox = 0; ox < 240; ox += 2) {
            u16 pair = 0;
            int k;
            for (k = 0; k < 2; k++) {
                int wx = WX[ox + k], col = (wx & 255) >> 3, px = wx & 7;
                int c = bg_pixel((wx >> 8 ? ir : il)[col], px, py);
                if (!c) c = bg_pixel((wx >> 8 ? gR : gL)[col], px, py);
                pair |= (u16) (c << (8 * k));
            }
            dst[(ox >> 3) * 32 + ((ox & 7) >> 1)] = pair;
        }
    }
    const u16* items = (const u16*) (isl + 0x24);
    for (i = 0; i < 512; i++) {                                       /* top to bottom so nearer ones overlap */
        int t = (i & 0xF0) * 2 + (i >> 8) * 16 + (i & 15);           /* row-major over both acres */
        int idx = ((t & 31) >> 4) * 256 + (t >> 5) * 16 + (t & 15), tx = t & 31, tz = t >> 5;
        u16 it = items[idx];
        if (it == 0x85B) draw_pieces(tx, tz, PALM, 2);
        else if (it == 0x5850) draw_pieces(tx, tz, HOUSE_P, 3);
        else if (it == 0x5851) draw_pieces(tx, tz, HOUSE_I, 3);
        else if (it == 0x584E) draw_pieces(tx, tz, FLAG, 3);
    }
}

static void load_islander(int k) {                     /* head + body 16x16 frames (sheet is 32 tiles wide) */
    const u16* sheet = (const u16*) (SETUP_ROM + 0x1400 + k * 0x1000);
    static const u8 src[2] = { 64, 80 };
    int part, r, c, i;
    for (part = 0; part < 2; part++)
        for (r = 0; r < 2; r++)
            for (c = 0; c < 2; c++) {
                volatile u16* dst = OBJ_VRAM + (NPC_TILE + part * 2 + r * 32 + c) * 16;
                const u16* s = sheet + (src[part] + r * 32 + c) * 16;
                for (i = 0; i < 16; i++) dst[i] = s[i];
            }
    for (i = 0; i < 16; i++) OBJ_PAL[NPC_PAL * 16 + i] = ((const u16*) (SETUP_ROM + 0x13400 + k * 0x20))[i];
}

static void text_n(u16* oam, int* slot, int* tile, int x, int y, const u8* s, int n) {
    char buf[12];
    int i, len;
    for (i = 0; i < n && i < 11; i++) buf[i] = (char) s[i];
    buf[i] = 0;
    for (len = i; len > 0 && buf[len - 1] == ' '; len--) buf[len - 1] = 0;
    *slot += draw_text(oam, *slot, tile, x, y, buf);
}

static void setup_open(void) {
    u16* oam = LOG_OAM;
    int row = 0, layout = 0, npc = CFG->def_islander, nn = CFG->n_islanders;   /* (from island 1; the islander:
                                                                                 the build's suggestion) */
    int drawn_layout = -1, drawn_npc = -1, idle = 99, fade_in = 0;
    IN_SETUP = 1;
    menu_begin();
    u16 hand = (u16) (CFG->hand_attr2 & ~0x0C00);
    u16 prev = keys();
    for (;;) {
        int slot = 4, tile = GLYPH_BASE;
        if (layout != drawn_layout && idle >= 12) {          /* (~1 s to draw: wait until browsing pauses) */
            if (drawn_layout >= 0) fade(0, 16); else { set_fade(16); blank_oam(oam); present(); }
            render_island(layout >> 2, layout & 3, npc); drawn_layout = layout; drawn_npc = -1;
            set_fade(16);
            if (NEW_GAME) {                                    /* first time: the new-game blackout ends */
                NEW_GAME = 0;
                REG_DISPCNT = 0x1400; *(volatile u16*) 0x04000050 = 0x00E4;
                unmute();
            }
            fade_in = 1;                                       /* after this frame's text is up */
        }
        if (npc != drawn_npc) { load_islander(npc); drawn_npc = npc; }
        blank_oam(oam);
        glyph_cache_reset();
        slot += draw_text(oam, slot, &tile, 3, 2, "Choose your island - Press A to confirm");
        slot += draw_text(oam, slot, &tile, 40, 126, "Island");
        slot += draw_text(oam, slot, &tile, 124, 126, "<");
        slot += draw_number(oam, slot, 148, 126, layout + 1);
        slot += draw_text(oam, slot, &tile, 148, 126, "/");
        slot += draw_number(oam, slot, 166, 126, 16);
        slot += draw_text(oam, slot, &tile, 172, 126, ">");
        oam[2 * 4 + 0] = (u16) (127 | (0 << 14)); oam[2 * 4 + 1] = (u16) (14 | (1 << 14));   /* head 16x16 */
        oam[2 * 4 + 2] = (u16) (NPC_TILE | (NPC_PAL << 12));
        oam[3 * 4 + 0] = (u16) (136 | (0 << 14)); oam[3 * 4 + 1] = (u16) (14 | (1 << 14));   /* body 16x16 */
        oam[3 * 4 + 2] = (u16) ((NPC_TILE + 2) | (NPC_PAL << 12));
        {
            const u8* rec = SETUP_ROM + 0x1008 + npc * 32;
            slot += draw_text(oam, slot, &tile, 40, 144, "Islander");
            slot += draw_text(oam, slot, &tile, 124, 144, "<");
            text_n(oam, &slot, &tile, 134, 144, rec + 8, 8);
            slot += draw_text(oam, slot, &tile, 184, 144, ">");
        }
        put_sprite(oam, 0, 108, row ? 140 : 122, hand);
        present();
        if (fade_in) { fade(16, 0); fade_in = 0; }
        u16 k = keys(), pressed = k & ~prev;
        prev = k;
        idle = k ? 0 : (idle < 99 ? idle + 1 : idle);
        if (pressed & (KEY_UP | KEY_DOWN)) { row ^= 1; ((sound_fn_t) CFG->sound_fn)(SND_MOVE); }
        if (pressed & (KEY_LEFT | KEY_RIGHT)) {
            int d = (pressed & KEY_RIGHT) ? 1 : -1;
            if (row == 0) layout = (layout + d + 16) & 15;
            else npc = (npc + d + nn) % nn;
            ((sound_fn_t) CFG->sound_fn)(SND_MOVE);
        }
        if (pressed & KEY_A) {                                 /* the island dims behind the question */
            fade(0, 8);
            if (confirm("Start a new game on this island?")) {
                int t = ask_time(time_guess(), 1);
                if (t >= 0) { set_clock(t); break; }
            }
            fade(8, 0);
        }
    }
    build_island(*(u8**) CFG->island_ptr, layout >> 2, layout & 3, npc);
    SHADOW(SH_BLDCNT) = 0x00BF; *(volatile u16*) 0x04000050 = 0x00BF;   /* fade out to white: the restart */
    fade(0, 16);                                                     /* and the game's start-up are white */
    skip_title_next_boot();                                          /* restart straight into the island */
    restart(1);
}

/* new game: keep the screen black until the setup screen is up. Runs at the end of every VBlank, right after the
 * game's IRQ has uploaded its register copies, so nothing the game sets in between can show. */
#define REG_SOUNDCNT_L (*(volatile u16*) 0x04000080)
#define REG_SOUNDCNT_H (*(volatile u16*) 0x04000082)
#define REG_SOUNDCNT_X (*(volatile u16*) 0x04000084)
/* silent too: sound master off. The engine keeps running, but while the master is off the tone-channel
 * registers (up to SOUNDCNT_L) can't be written, so nothing it does is heard. SOUNDCNT_H survives. */
void blackout_sound(void) {
    if (NEW_GAME != 1 && NEW_GAME != 2) return;
    if (!MUTED_FLAG && (REG_SOUNDCNT_X & 0x80)) {                  /* the real settings, saved once */
        MUTED_SOUND = (u32) REG_SOUNDCNT_L | (u32) (REG_SOUNDCNT_H & 0x770F) << 16;
        MUTED_FLAG = 1;
    }
    REG_SOUNDCNT_X = 0;
}

void vblank_hook(void) {
    if (NEW_GAME == 3) {                                             /* the island fades in from white */
        if (FADE_LEVEL == 0) { NEW_GAME = 0; return; }               /* (the game's own settings from now on) */
        FADE_LEVEL--;
        *(volatile u16*) 0x04000050 = 0x00BF;
        *(volatile u16*) 0x04000054 = (u16) FADE_LEVEL;
        REG_DISPCNT &= ~0x0100;          /* BG0 is an overlay the game alpha-blends: hidden while fading */
        return;
    }
    if (NEW_GAME != 1 && NEW_GAME != 2) return;
    /* new game: black until the setup screen; after the setup: white (the restart in between is white) */
    *(volatile u16*) 0x04000050 = NEW_GAME == 1 ? 0x00FF : 0x00BF;
    *(volatile u16*) 0x04000054 = 16;
    REG_DISPCNT &= ~0x1000;                                          /* and no sprites */
    blackout_sound();
}

static void unmute(void) {
    if (MUTED_FLAG != 1) return;
    u32 m = MUTED_SOUND;
    MUTED_FLAG = 0;
    REG_SOUNDCNT_X = 0x80;
    REG_SOUNDCNT_L = (u16) m;
    REG_SOUNDCNT_H = (u16) (m >> 16);                                /* (volumes: the master switch cleared them) */
}
void first_start_blackout(void) {}

/* Once per boot: L+R held when the game starts (they were held through A on the title) offers to delete the
 * save. With no save, the screen stays black, the mod presses A on the overview to zoom in (the setup screen
 * draws with the zoomed view's graphics) and the setup screen opens. */
static void boot_check(u8* cur) {
    struct mod_vars* v = VARS;
    if (v->magic != MOD_VARS_MAGIC) return;
    if (NEW_GAME == 2 || NEW_GAME == 3) {                           /* straight into the new island */
        volatile u16* held = (volatile u16*) CFG->keys_held;
        held[1] = 0; held[0] = 0;
        if (NEW_GAME == 3) return;
        if (cur[CUR_STATE] != CUR_STATE_IDLE) { if (v->boot_frames % 40 == 20) held[1] = KEY_A; v->boot_frames2 = 0; return; }
        if (++v->boot_frames2 < 20) return;                         /* zoomed in: fade it in */
        unmute();
        FADE_LEVEL = 16; NEW_GAME = 3;
        v->setup_seen = 2;
        return;
    }
    if (v->setup_seen == 2) return;
    if (v->setup_seen == 1) {
        volatile u16* held = (volatile u16*) CFG->keys_held;
        held[1] = 0; held[0] = 0;                                    /* the player waits in the dark */
        if (cur[CUR_STATE] != CUR_STATE_IDLE) { if (v->boot_frames % 40 == 20) held[1] = KEY_A; v->boot_frames2 = 0; return; }
        if (++v->boot_frames2 < 20) return;                         /* let the zoom-in settle */
        v->setup_seen = 2;
        setup_open();
        return;
    }
    if (v->boot_frames < 2) return;
    if (v->setup_seen == 0) {
        v->setup_seen = 1;
        int lr = TITLE_LR == 1 || (keys() & (KEY_L | KEY_R)) == (KEY_L | KEY_R);
        TITLE_LR = 0;
        if (lr && save_exists()) {
            if (confirm("Delete your island and start over?")) { erase_save(); restart(0); }
            v->setup_seen = 2;
            return;
        }
        if (save_exists()) {
            v->setup_seen = 2;
            if (!v->time_set) set_clock(ask_time(time_guess(), 0));   /* a save from before the clock: ask once */
            return;
        }
        v->setup_seen = 1;                                          /* new game */
        first_start_blackout();
    }
}

/* ---- the flag shows its design ---------------------------------------------------------------------------
 * The GBA island program draws the flag cloth from fixed art (two 8x16 sprites, tiles 790/791). With a design
 * saved at island +FLAG_DESIGN, the cloth sprites in the game's OAM are replaced each frame by one 16x16 sprite
 * showing the design at half size, in its palette. */
#define FLAG_TILE 0x388                   /* 2D: 0x388, 0x389, 0x3A8, 0x3A9 (unused by the game) */
#define BACK_TILE 0x38A                   /* the white cloth behind it (colour 0 of a design is see-through) */
#define FLAG_PAL 12                       /* sprite palettes the game leaves empty (10 is lent to menus too) */
#define BACK_PAL 10
#define OBJ_PAL_COPY ((u16*) 0x02000200)   /* the game's RAM copy of the sprite palettes, uploaded every frame */
void flag_frame(void) {
    struct mod_vars* v = VARS;
    const u8* d = *(u8**) CFG->island_ptr + FLAG_DESIGN;
    int i, x, y, any = 0;
    u32 sum = 1 + d[0x10];
    for (i = 0x20; i < DESIGN_SIZE; i++) { any |= d[i]; sum = (sum << 1 | sum >> 31) ^ d[i]; }
    if (!any) return;                                                /* no design: the game's own flag */
    if (v->flag_sum != sum) {                                        /* (re)draw it */
        for (y = 0; y < 16; y++)
            for (x = 0; x < 16; x += 4) {                            /* 16x16 <- every other pixel of 32x32 */
                u16 w = 0;
                int k;
                for (k = 0; k < 4; k++) {
                    int sx = (x + k) * 2, sy = y * 2;
                    u8 b = d[0x20 + ((sy >> 3) * 4 + (sx >> 3)) * 32 + (sy & 7) * 4 + ((sx & 7) >> 1)];
                    w |= (u16) (((sx & 1) ? b >> 4 : b & 15) << (4 * k));
                }
                OBJ_VRAM[(FLAG_TILE + (y >> 3) * 32 + (x >> 3)) * 16 + (y & 7) * 2 + ((x & 7) >> 2)] = w;
                OBJ_VRAM[(BACK_TILE + (y >> 3) * 32 + (x >> 3)) * 16 + (y & 7) * 2 + ((x & 7) >> 2)] = 0x1111;
            }
        v->flag_sum = sum;
    }
    {
        const u16* pal = (const u16*) CFG->flag_pals + (d[0x10] & 15) * 16;
        for (i = 1; i < 16; i++) OBJ_PAL_COPY[FLAG_PAL * 16 + i] = OBJ_PAL[FLAG_PAL * 16 + i] = pal[i];
        OBJ_PAL_COPY[BACK_PAL * 16 + 1] = OBJ_PAL[BACK_PAL * 16 + 1] = 0x7FFF;
    }
    u16* oam = (u16*) CFG->shadow_oam;
    int piece[2] = { -1, -1 }, n = 0, mx = 999, my = 999;
    for (i = 0; i < 128; i++) {
        u16* o = oam + i * 4;
        int t = o[2] & 0x3FF;
        if ((o[0] & 0x300) == 0x200 || (t != 790 && t != 791)) continue;
        int sx = o[1] & 0x1FF, sy = o[0] & 0xFF;
        if (sx >= 256) sx -= 512;
        if (sy >= 160) sy -= 256;
        if (sx < mx) mx = sx;
        if (sy < my) my = sy;
        if (n < 2) piece[n++] = i; else o[0] = 0x0200;
    }
    for (i = 0; i < n; i++) {                                        /* design on top, white cloth behind */
        u16* o = oam + piece[i] * 4;
        o[0] = (u16) (my & 0xFF);
        o[1] = (u16) ((mx & 0x1FF) | (1 << 14));
        o[2] = (u16) ((i ? BACK_TILE | (BACK_PAL << 12) : FLAG_TILE | (FLAG_PAL << 12)) | (o[2] & 0x0C00));
    }
}

/* Called right after the game reads the keys each frame. SELECT: store the held item (a special
 * find or Bells) or, with an empty hand, open the collection. START: save and return to the title.
 * The game never sees those presses. */
void input_hook(void) {
    volatile u16* held = (volatile u16*) CFG->keys_held;     /* +0 held, +2 new presses */
    u8* cur = (u8*) CFG->cursor;
    boot_check(cur);
    if (cur[CUR_STATE] == CUR_STATE_IDLE) VARS->hand_src = 0;    /* dropped / given away */
    if ((held[1] & KEY_B) && cur[CUR_STATE] == CUR_STATE_HOLDING) {
        held[1] &= ~KEY_B;
        put_back(cur);
        return;
    }
    if (held[1] & KEY_START) {
        held[1] &= ~KEY_START;
        if (cur[CUR_STATE] == CUR_STATE_HOLDING) ((sound_fn_t) CFG->sound_fn)(SND_ERR);   /* put it down first */
        else if (confirm("Save and return to the title?")) restart(1);
        return;
    }
    /* a Bell bag picked up with A goes straight into the Bells */
    if (cur[CUR_STATE] == CUR_STATE_HOLDING && bag_value(*(u16*) (cur + CUR_ITEM)) && collect(*(u16*) (cur + CUR_ITEM)))
        clear_hand(cur);
    if (held[1] & KEY_SELECT) {                                  /* SELECT: set the clock */
        held[1] &= ~KEY_SELECT;
        if (cur[CUR_STATE] == CUR_STATE_HOLDING) ((sound_fn_t) CFG->sound_fn)(SND_ERR);
        else { int t = ask_time(clock_now(), 1); if (t >= 0) set_clock(t); }
        return;
    }
    /* A on the flag: edit its design in the pattern editor (saved first; it comes back to the island) */
    if ((held[1] & KEY_A) && cur[CUR_STATE] == CUR_STATE_IDLE && on_flag(*(int*) cur >> 8, *(int*) (cur + 4) >> 8)) {
        held[1] &= ~KEY_A;
        if (confirm("Edit the flag design?")) { save_now(); editor_next_boot(); restart(0); }
        return;
    }
    /* A on the player's house: store what the hand holds in the collection, or open the collection */
    if (!(held[1] & KEY_A) || (cur[CUR_STATE] != CUR_STATE_IDLE && cur[CUR_STATE] != CUR_STATE_HOLDING)) return;
    if (!on_player_house(*(int*) cur >> 8, *(int*) (cur + 4) >> 8)) return;
    held[1] &= ~KEY_A;
    if (cur[CUR_STATE] == CUR_STATE_HOLDING) {
        if (collect(*(u16*) (cur + CUR_ITEM))) clear_hand(cur);
        else ((sound_fn_t) CFG->sound_fn)(SND_ERR);
    } else {
        collection_open();
    }
}
