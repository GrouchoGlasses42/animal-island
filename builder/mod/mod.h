/* Shared definitions for the Animal Island mod (inventory, saving, growth). */
#ifndef MOD_H
#define MOD_H
typedef unsigned char u8;
typedef signed char s8;
typedef unsigned short u16;
typedef unsigned int u32;

#define INV_CFG_ADDR 0x08004E00
#define INV_MAX_ITEMS 24

struct inv_cfg {
    u32 item_index_fn;   /* int f(u16 item): internal item type index (thumb address | 1) */
    u32 held_setup_fn;   /* void f(void): sets up the held-item sprite (after a pickup) */
    u32 sound_fn;        /* void f(int id) */
    u32 item_table;      /* 12-byte entries; +4 = icon (tile | palette << 12), 0xFFF = can't hold */
    u32 cursor;          /* cursor object */
    u32 shadow_oam;      /* 0x400-byte OAM shadow uploaded every VBlank */
    u32 shadow_bldalpha; /* BG0 is a full-screen overlay alpha-blended over the scene */
    u32 hand_attr2;      /* OAM attr2 of the hand cursor graphic */
    u32 count;
    u16 items[INV_MAX_ITEMS];
    u16 attr2_override[INV_MAX_ITEMS]; /* custom icon (tile | palette << 12), 0 = game icon */
    u32 icon_tiles;      /* 2 x 256 bytes: top-half and bottom-half tile rows (2D OBJ mapping) */
    u32 icon_pals;       /* 2 palettes (normal, golden) */
    u16 icon_tile_base;  /* borrowed OBJ tiles: base..base+7 and base+32..base+39 */
    u16 icon_pal_slot;   /* borrowed OBJ palettes: slot, slot+1 */
    u32 keys_held;       /* the game's 'keys held last frame' (new presses = now & ~held) */
    /* saving / days */
    u32 island_ptr;      /* address of the game's pointer to its live island buffer */
    u32 clock;           /* game clock: frames since midnight (u32) */
    u32 rom_island;      /* default island in ROM (used when there is no save) */
    u32 day_frames;      /* frames per growth day */
    u32 vars;            /* RAM for the mod's own state (struct mod_vars) */
    /* world */
    u32 islander;        /* islander object: +0/+4 world x/y (24.8), +0x5A pocket records, +0x64 pocket items, +0x87 action */
    u32 live_map;        /* per-tile internal types: +0x10 left acre, +0x210 right acre (0xFFF free) */
    /* bury tab */
    u32 drop_check_fn;   /* int f(void): 0 if an item can go at cursor+0x10/+0x14 (world px) */
    u32 hand_obj;        /* hand sprite object: +0/+4 world px */
    u32 bury_count;
    u16 bury_items[INV_MAX_ITEMS];
    u16 bury_override[INV_MAX_ITEMS];
    u16 tab_give_attr2;  /* tab icons */
    u16 tab_bury_attr2;
    /* trees */
    u32 tree_objs;       /* 30 tree objects, 0x30 bytes: +12 kind, +14 tile, +0x24 acre (drive canopy sprites) */
    u32 tree_init_fn;    /* void f(slot, kind, tile, acre) */
    u32 tree_slot_used;  /* 30 in-use bytes */
    /* collection */
    u32 digit_tiles;     /* 10 x 32 bytes, 8x8 digits */
    u16 digit_tile_base; /* borrowed OBJ tiles for the digits (row 0, after the tool icons) */
    u16 pad2;
    u16 tool_icon[8][2]; /* (item, attr2) custom icons for tools, used by the collection */
    u32 scratch;         /* EWRAM scratch for menus (saved OAM/tiles/palettes) */
    u32 font_tiles;      /* 8x8 glyphs, one per char of font_chars */
    u32 font_chars;      /* zero-terminated list of the glyph characters */
    u32 coll_names;      /* COLL_KINDS zero-terminated names, back to back */
    u16 name_tile_base;  /* borrowed OBJ tiles for the name line */
    u16 check_tile;      /* OBJ tile of the checkmark */
    u32 golden_price;    /* Bells to unlock each golden tool (0 = free) */
    u32 fruit_price;     /* Bells per fruit taken from the inventory (0 = free) */
    u32 start_bells;     /* Bells in a new game */
    /* new-game setup */
    u32 setup_data;      /* ROM: templates, islander records, sprite sheets, palettes (see island_gen.setup_blob) */
    u32 ground_left;     /* program data: left-acre ground maps, 4 x 0x800 (BG2 32x32 maps) */
    u32 ground_right;    /* right-acre ground maps */
    u8 def_left, def_right, def_islander, n_islanders;   /* the island built into the ROM */
    u32 flag_pals;       /* the pattern editor's 16 design palettes (16 colours each) */
    u32 rain_chance;     /* percent of 6-hour periods with rain (0 = never) */
};

#define CFG ((const struct inv_cfg*) INV_CFG_ADDR)
#define TITLE_LR (*(volatile u32*) 0x0203FFFC)   /* hook_prg_start: L+R held when A was pressed on the title */
#define NEW_GAME (*(volatile u32*) 0x0203FFF8)   /* 1 = new game (setup pending), 2 = entering the island after the
                                                    setup (title skipped), 3 = fading the island in; black until done */
#define FADE_LEVEL (*(volatile u32*) 0x0203FFE8)
#define MUTED_SOUND (*(volatile u32*) 0x0203FFF0) /* SOUNDCNT_L | SOUNDCNT_H << 16 saved by the blackout */
#define MUTED_FLAG (*(volatile u32*) 0x0203FFEC)  /* 1 = MUTED_SOUND holds the settings to restore */
#define REG_KEYINPUT (*(volatile u16*) 0x04000130)
#define REG_VCOUNT (*(volatile u16*) 0x04000006)
#define REG_BLDALPHA (*(volatile u16*) 0x04000052)
#define HW_OAM ((volatile u16*) 0x07000000)
#define OBJ_VRAM ((volatile u16*) 0x06010000)
#define OBJ_PAL ((volatile u16*) 0x05000200)


#define ISLAND_SIZE 0x3980
#define SRAM ((volatile u8*) 0x0E000000)

#define COLL_FIRST 0xFEA1          /* the islander's special finds 0xFEA1..0xFEB2 (0xFEB0 = a hole, not collectible) */
#define COLL_KINDS 18
#define COLL_HOLE (0xFEB0 - COLL_FIRST)
#define COLL_GOAL 17

struct mod_vars {
    u32 magic;           /* MOD_VARS_MAGIC once initialised (IWRAM is cleared at program start) */
    u32 day;             /* growth days elapsed */
    u32 day_frame;       /* frames into the current day */
    u32 seq;             /* save sequence number (newest slot wins) */
    u32 last_sum;        /* island checksum at the last save */
    u32 check_timer;
    u16 pocket_seen[5];  /* pocket contents last frame */
    u8 pocket_drop[5];   /* 1 = this slot holds a catch/find to move into the collection */
    u8 pad;
    u16 dig_timer;       /* frames since the islander last dug (finds he picks up count as his finds) */
    u16 pad3;
    u16 counts[COLL_KINDS];  /* how many of each special find (saved) */
    u32 bells;               /* Bells stored with SELECT (saved) */
    u32 unlocked;            /* bit n: golden tool 0x2239+n bought (saved) */
    u16 hand_src;            /* item the hand got from the inventory (0 = hand empty or picked off the ground) */
    u16 boot_frames;         /* frames since the program started (saturates) */
    u32 hand_paid;           /* Bells to refund if that item is put back (fruit) */
    u32 flag_sum;            /* checksum of the flag design drawn into its sprite tiles (0 = none yet) */
    u8 setup_seen;           /* 0 = not checked yet, 1 = new game (setup pending), 2 = done this boot */
    u8 flag_ready;           /* (unused) */
    u16 boot_frames2;        /* frames the zoomed view has been up while the setup is pending */
    u8 time_set;             /* the player has set the time (saved; asked once on the first boot otherwise) */
    u8 rtc_synced;           /* the time follows the cartridge clock: time = clock + time_offset (saved) */
    u16 rtc_timer;           /* frames to the next check against the cartridge clock */
    u32 time_offset;         /* seconds (0..86399) added to the cartridge clock (saved) */
    u32 last_day;            /* calendar growth: the game's date (days) when trees last grew (saved) */
    int last_secs;           /* calendar growth: the time of day last frame (-1 = unknown) */
    u8 pending_days;         /* calendar growth: growth steps still to apply (days passed while off) */
    u8 last_day_ok;          /* last_day holds a date (saved: flags bit 1) */
    u8 pad4[2];
    u32 midnights;           /* midnights the game clock has passed (saved): the date without a cartridge clock */
};
#define MOD_VARS_MAGIC 0x41495631  /* 'AIV1' */
#define VARS ((struct mod_vars*) CFG->vars)

void save_now(void);
int rtc_seconds(void);                         /* rtc.c: cartridge clock, seconds since midnight, or -1 (none) */
int rtc_read(int* days);                       /* rtc.c: the same, and the date as days since 2000-01-01 */
int time_now(void);                            /* save.c: the time of day to show (clock-aware) */
int clock_now(void);                           /* save.c: the game's time of day, seconds since midnight */
void set_clock(int secs);                      /* save.c: set the game's time of day (and the clock offset) */
void skip_title_next_boot(void);
void editor_next_boot(void);                   /* restart into the flag's pattern editor */
void flag_frame(void);                         /* inventory.c: the flag shows its design (per frame) */
#define FLAG_DESIGN 0xD00                      /* island: the flag design, 0x220 bytes: name[16], palette (+0x10),
                                                  32x32 4bpp as 4x4 tiles at +0x20 (the editor's format) */
#define DESIGN_SIZE 0x220
int save_exists(void);
void erase_save(void);
int collect(u16 item);
u32 bag_value(u16 item);
#define GOLDEN_FIRST 0x2239       /* golden net, axe, shovel, rod */
void collection_open(void);

/* world.c */
#define FREE_TYPE 0xFFF
int item_type(u16 item);                       /* internal type, or -1 if the game doesn't know it */
u16 tile_item(int x, int z);
int tile_free(int x, int z);
u16 tile_live(int x, int z);
void tile_release(int x, int z);               /* 0x7777 -> free if the tile is empty */                   /* live map value (0xFFF free, 0x7777 reserved: item in hand) */
void place_item(int x, int z, u16 item, int buried);
int find_free_near(int x, int z, int* ox, int* oz);
void set_tile(int x, int z, u16 item);         /* change a tile's item, keeping tree objects in step */
void grow_day(void);
void build_island(u8* isl, int left, int right, int islander);
void repair_island(u8* isl);                    /* put back houses/flag/boat/sign lost from the item map */
int on_player_house(int px, int py);
int on_flag(int px, int py);
void first_start_blackout(void);               /* inventory.c: new game, keep the screen black */
void blackout_sound(void);                     /* inventory.c: new game, keep it silent */   /* new game from the ROM's setup data */
#endif
