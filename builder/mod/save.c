/* Saving and the per-frame tick.
 *
 * SRAM (32 KB, byte access only) holds two save slots; each save goes to the slot not holding
 * the newest data, so a power cut mid-write never loses both.
 *   slot: magic 'AIS3' | seq | checksum | day | day_frame | bells | unlocked | reserved | counts[18] |
 *         +0x48 'TIME' | +0x4C clock offset | +0x50 flags (bit 0: the time follows the cartridge clock,
 *         bit 1: +0x54 holds a date) |
 *         +0x54 the date of the last growth step (calendar growth) | island
 * The island is the game's live island buffer, with the current time of day written back into
 * its renew_time so the clock carries on after a reload. Saving only happens on START (input_hook),
 * which then returns to the title screen; there is no autosave.
 */
#include "mod.h"

#define SLOT_SIZE 0x4000
#define SAVE_MAGIC 0x33534941       /* 'AIS3' */
#define COLL_OFF 0x20
#define HDR (COLL_OFF + 0x40)       /* island data offset within a slot */
#define TIME_OFF 0x48               /* 'TIME' once the player has set the time, then offset and flags */
#define MIDNIGHTS_OFF 0x58          /* midnights passed (u32), then "RN" (the value is valid) */
#define TIME_MAGIC 0x454D4954       /* 'TIME' */
#define DAY_SECS 86400

static int game_day(void);

struct slot_hdr { u32 magic, seq, sum, day, day_frame, reserved[3]; };

static u32 sram_read32(u32 off) {
    return SRAM[off] | (SRAM[off + 1] << 8) | (SRAM[off + 2] << 16) | ((u32) SRAM[off + 3] << 24);
}

static void sram_write32(u32 off, u32 v) {
    SRAM[off] = v; SRAM[off + 1] = v >> 8; SRAM[off + 2] = v >> 16; SRAM[off + 3] = v >> 24;
}

static u32 island_sum(const u8* p) {
    u32 s = 0x1234, i;
    for (i = 0; i < ISLAND_SIZE; i++) s = (s << 1 | s >> 31) ^ p[i];
    return s;
}

static u32 sram_island_sum(u32 base) {
    u32 s = 0x1234, i;
    for (i = 0; i < ISLAND_SIZE; i++) s = (s << 1 | s >> 31) ^ SRAM[base + HDR + i];
    return s;
}

/* index of the newest valid slot, or -1 */
static int newest_slot(void) {
    int best = -1, i;
    u32 best_seq = 0;
    for (i = 0; i < 2; i++) {
        u32 base = i * SLOT_SIZE;
        if (sram_read32(base) != SAVE_MAGIC) continue;
        u32 seq = sram_read32(base + 4);
        if (best >= 0 && seq <= best_seq) continue;
        if (sram_island_sum(base) != sram_read32(base + 8)) continue;
        best = i; best_seq = seq;
    }
    return best;
}

int save_exists(void) { return newest_slot() >= 0; }

/* ---- the flag's pattern editor (the Able Sisters' GBA program, run from the ROM) ------------------------ */
#define EDITOR_OFF 0x3FF1           /* SRAM byte: 0xB6 = start the editor next boot (read by _start) */
void editor_next_boot(void) { SRAM[EDITOR_OFF] = 0xB6; }

/* editor loader hook: its 8 design slots (the GameCube's drop zone), the saved flag design in the first */
void prepare_editor(u8* dst) {
    int s = newest_slot(), i;
    SRAM[EDITOR_OFF] = 0;
    for (i = 0; i < 8 * DESIGN_SIZE; i++) dst[i] = 0;
    if (s >= 0)
        for (i = 0; i < DESIGN_SIZE; i++) dst[i] = SRAM[s * SLOT_SIZE + HDR + FLAG_DESIGN + i];
    /* the editor paints 2x2 blocks (16x16 designs): square up the flag the same way, keeping each block's
     * top-left pixel (the one the island flag shows) */
    for (i = 0; i < 32 * 32; i += 2) {
        int x = i & 31, y = i >> 5;
        u8* row = dst + 0x20 + ((y >> 3) * 4 + (x >> 3)) * 32 + (y & 7) * 4 + ((x & 7) >> 1);
        u8* top = row - ((y & 1) ? 4 : 0);
        *row = (*top & 15) * 0x11;
    }
}

/* editor: the design in its slot `slot` was given the name `name` (16 bytes, not copied into the slot yet)
 * -> the saved island's flag. Next boot: the island. */
void editor_store(int slot, const u8* name) {
    const u8* d = *(u8**) 0x030023E8 + slot * DESIGN_SIZE;        /* the editor's design slots */
    int s = newest_slot(), i;
    if (s < 0) return;
    u32 base = s * SLOT_SIZE + HDR, sum = 0;
    for (i = 0; i < DESIGN_SIZE; i++) SRAM[base + FLAG_DESIGN + i] = i < 16 ? name[i] : d[i];
    SRAM[base + 0x397F] = 0;                                       /* the island's own checksum byte */
    for (i = 0; i < ISLAND_SIZE; i++) if (i < 0x14 || i >= 0x24) sum += SRAM[base + i];
    SRAM[base + 0x397F] = (u8) -sum;
    sram_write32(s * SLOT_SIZE + 8, sram_island_sum(s * SLOT_SIZE));
    skip_title_next_boot();
}

/* L+R at the title: forget the island (both slots) */
void erase_save(void) {
    sram_write32(0, 0);
    sram_write32(SLOT_SIZE, 0);
}

/* Called by the loader hook (ARM) with the address where the program expects the island. Returns 1 to skip the
 * title (set by the setup screen before its restart: the player goes straight to the new island). */
#define SKIP_TITLE_OFF 0x3FF0       /* unused byte at the end of slot 0 */
void skip_title_next_boot(void) { SRAM[SKIP_TITLE_OFF] = 0xA5; }

/* Rain: the program reads the island's weather byte (+0x193A) only when it sets up the island view, so the
 * weather is chosen here, at each load. The day is cut into 6-hour periods, each rainy or not (CFG->rain_chance
 * percent of them), from the period's number and the island: the same period always has the same weather.
 * The date: the cartridge clock's day, else the midnights the game clock has passed (saved). */
static int rain_at(const u8* isl, u32 base, int rtc_secs) {
    u32 day, h;
    if (!CFG->rain_chance) return 0;
    if (rtc_secs >= 0 && (SRAM[base + TIME_OFF + 8] & 1)) {
        int days;
        rtc_read(&days);
        day = (u32) days + (u32) ((rtc_secs + sram_read32(base + TIME_OFF + 4)) / DAY_SECS);
    } else {
        day = SRAM[base + MIDNIGHTS_OFF + 4] == 'R' && SRAM[base + MIDNIGHTS_OFF + 5] == 'N'
              ? sram_read32(base + MIDNIGHTS_OFF) : 0;
    }
    h = (day * 4 + isl[0x193E] / 6) * 2654435761u ^ (u32) (isl[0x1E] | isl[0x1F] << 8) * 40503u;
    h ^= h >> 15; h *= 2246822519u; h ^= h >> 13;
    return h % 100 < CFG->rain_chance;
}

int load_island(u8* dst) {
    int s = newest_slot(), i, skip = SRAM[SKIP_TITLE_OFF] == 0xA5 && s >= 0;
    SRAM[SKIP_TITLE_OFF] = 0;
    VARS->magic = 0;                /* (re)boot: the mod state is re-read from the same save in tick() */
    NEW_GAME = s < 0 ? 1 : skip ? 2 : 0;   /* black (and silent) until the setup screen / the island is up */
    MUTED_FLAG = 0;
    if (s >= 0) {
        u32 base = s * SLOT_SIZE;
        for (i = 0; i < ISLAND_SIZE; i++) dst[i] = SRAM[base + HDR + i];
        repair_island(dst);
        int r =sram_read32(base + TIME_OFF) == TIME_MAGIC ? rtc_seconds() : -1;
        if (r >= 0) {                                 /* the time of day goes on from the cartridge clock */
            int t;
            if (SRAM[base + TIME_OFF + 8] & 1) t = (int) ((r + sram_read32(base + TIME_OFF + 4)) % DAY_SECS);
            else {                                    /* set without a clock: from now on, follow this one */
                t = dst[0x193E] * 3600 + dst[0x193D] * 60 + dst[0x193C];
                sram_write32(base + TIME_OFF + 4, (u32) (t - r + DAY_SECS) % DAY_SECS);
                SRAM[base + TIME_OFF + 8] = 1;
            }
            dst[0x193C] = t % 60; dst[0x193D] = t / 60 % 60; dst[0x193E] = t / 3600;
        }
        dst[0x193A] = rain_at(dst, base, r);
    } else {
        const u8* src = (const u8*) CFG->rom_island;
        for (i = 0; i < ISLAND_SIZE; i++) dst[i] = src[i];
    }
    return skip;
}

static void vars_init(void) {
    struct mod_vars* v = VARS;
    int s = newest_slot();
    v->magic = MOD_VARS_MAGIC;
    v->check_timer = 0;
    for (int k = 0; k < 5; k++) { v->pocket_seen[k] = 0; v->pocket_drop[k] = 0; }
    if (s >= 0) {
        u32 base = s * SLOT_SIZE;
        v->seq = sram_read32(base + 4);
        v->last_sum = sram_read32(base + 8);
        v->day = sram_read32(base + 12);
        v->day_frame = sram_read32(base + 16);
        v->bells = sram_read32(base + 20);
        v->unlocked = sram_read32(base + 24);
        for (int i = 0; i < COLL_KINDS; i++)
            v->counts[i] = SRAM[base + COLL_OFF + 2 * i] | (SRAM[base + COLL_OFF + 2 * i + 1] << 8);
        v->time_set = sram_read32(base + TIME_OFF) == TIME_MAGIC;
        v->time_offset = v->time_set ? sram_read32(base + TIME_OFF + 4) % DAY_SECS : 0;
        v->rtc_synced = v->time_set && (SRAM[base + TIME_OFF + 8] & 1);
        v->last_day_ok = v->time_set && (SRAM[base + TIME_OFF + 8] & 2);
        v->last_day = v->last_day_ok ? sram_read32(base + TIME_OFF + 12) : 0;
        v->midnights = SRAM[base + MIDNIGHTS_OFF + 4] == 'R' && SRAM[base + MIDNIGHTS_OFF + 5] == 'N'
                       ? sram_read32(base + MIDNIGHTS_OFF) : 0;
    } else {
        v->seq = 0; v->last_sum = 0; v->day = 0; v->day_frame = 0; v->bells = CFG->start_bells; v->unlocked = 0;
        for (int i = 0; i < COLL_KINDS; i++) v->counts[i] = 0;
        v->time_set = 0; v->time_offset = 0; v->rtc_synced = 0; v->last_day = 0; v->last_day_ok = 0;
        v->midnights = 0;
    }
    v->rtc_timer = 0;
    v->last_secs = -1;
    v->pending_days = 0;
    if (!CFG->day_frames) {                           /* calendar growth: the days that passed while off */
        int today = game_day();
        if (today >= 0) {
            int gone = today - (int) v->last_day;
            if (v->last_day_ok && gone > 0) v->pending_days = gone > 7 ? 7 : (u8) gone;   /* (7: sapling to fruit) */
            v->last_day = (u32) today; v->last_day_ok = 1;
        }
    }
    v->dig_timer = 0xFFFF;
    v->hand_src = 0; v->hand_paid = 0;
    v->boot_frames = 0; v->setup_seen = 0; v->flag_sum = 0;
    ((u8*) CFG->scratch)[0xC46] = 0;    /* IN_SETUP (scratch held the island at boot) */
}

/* write the current time of day into the island's renew_time (+0x193C: sec, min, hour, ...) */
static void store_clock(u8* isl) {
    u32 frames = *(volatile u32*) CFG->clock;
    u32 secs = frames / 60;
    isl[0x193C] = secs % 60;
    isl[0x193D] = (secs / 60) % 60;
    isl[0x193E] = (secs / 3600) % 24;
}

void save_now(void) {
    struct mod_vars* v = VARS;
    u8* isl = *(u8**) CFG->island_ptr;
    int newest = newest_slot();
    u32 base = (newest == 0 ? 1 : 0) * SLOT_SIZE, i;
    store_clock(isl);
    u32 sum = island_sum(isl);
    sram_write32(base, 0);                                  /* invalidate while writing */
    for (i = 0; i < ISLAND_SIZE; i++) SRAM[base + HDR + i] = isl[i];
    v->seq++;
    sram_write32(base + 4, v->seq);
    sram_write32(base + 8, sum);
    sram_write32(base + 12, v->day);
    sram_write32(base + 16, v->day_frame);
    sram_write32(base + 20, v->bells);
    sram_write32(base + 24, v->unlocked);
    for (i = 0; i < COLL_KINDS; i++) { SRAM[base + COLL_OFF + 2 * i] = v->counts[i]; SRAM[base + COLL_OFF + 2 * i + 1] = v->counts[i] >> 8; }
    sram_write32(base + TIME_OFF, v->time_set ? TIME_MAGIC : 0);
    sram_write32(base + TIME_OFF + 4, v->time_offset);
    SRAM[base + TIME_OFF + 8] = (u8) (v->rtc_synced | v->last_day_ok << 1);
    sram_write32(base + TIME_OFF + 12, v->last_day);
    sram_write32(base + MIDNIGHTS_OFF, v->midnights);
    SRAM[base + MIDNIGHTS_OFF + 4] = 'R'; SRAM[base + MIDNIGHTS_OFF + 5] = 'N';
    sram_write32(base, SAVE_MAGIC);                         /* commit */
    v->last_sum = sum;
}

/* ---- time of day ----------------------------------------------------------------------------------------
 * The program counts frames since midnight (60 a second) from the island's renew_time. With a cartridge clock,
 * the time is that clock plus the saved offset: set at each boot (load_island) and kept in step while playing
 * (the game's count can stop while a menu is open, and it runs a little slow: the GBA makes 59.73 frames
 * a second). */
int clock_now(void) { return (int) (*(volatile u32*) CFG->clock / 60 % DAY_SECS); }

/* the game's date (days since 2000-01-01) from the cartridge clock, or -1 (no clock followed) */
static int game_day(void) {
    struct mod_vars* v = VARS;
    int days, r = v->rtc_synced ? rtc_read(&days) : -1;
    return r >= 0 ? days + (int) ((r + v->time_offset) / DAY_SECS) : -1;
}

/* the time of day for display: the cartridge clock when the game follows one (it runs on while a menu is open) */
int time_now(void) {
    struct mod_vars* v = VARS;
    int r = v->rtc_synced ? rtc_seconds() : -1;
    return r >= 0 ? (int) ((r + v->time_offset) % DAY_SECS) : clock_now();
}

void set_clock(int secs) {
    struct mod_vars* v = VARS;
    int r = rtc_seconds();
    *(volatile u32*) CFG->clock = (u32) secs * 60;
    v->time_set = 1;
    v->rtc_synced = r >= 0;
    v->time_offset = r >= 0 ? (u32) (secs - r + DAY_SECS) % DAY_SECS : 0;
    v->last_secs = -1;                                        /* (a new time is not a new day) */
    int today = game_day();
    if (today >= 0) { v->last_day = (u32) today; v->last_day_ok = 1; }
}

static void follow_rtc(void) {
    struct mod_vars* v = VARS;
    if (!v->rtc_synced || ++v->rtc_timer < 600) return;      /* every 10 s */
    v->rtc_timer = 0;
    int r = rtc_seconds();
    if (r < 0) return;
    int want = (int) ((r + v->time_offset) % DAY_SECS), now = clock_now(), d = want - now;
    if (d > -2 && d < 2) return;
    if (d > DAY_SECS / 2 || d < -DAY_SECS / 2) return;        /* across midnight: once the game has passed it */
    *(volatile u32*) CFG->clock = (u32) want * 60;
}

static void new_day(void) {
    grow_day();
}

/* Calendar growth (day length 0, the GameCube's way): one step each time the game's clock passes midnight, and
 * on boot one per day that passed while the game was off (with a cartridge clock), one per frame. */
static void calendar_tick(int midnight) {
    struct mod_vars* v = VARS;
    if (midnight) {
        int today = game_day();
        if (today >= 0) { v->last_day = (u32) today; v->last_day_ok = 1; }
        if (v->pending_days < 7) v->pending_days++;
    }
    if (v->pending_days && v->boot_frames > 120 && NEW_GAME == 0) {
        v->pending_days--;
        v->day++;
        new_day();
    }
}

#define ACT_WALK 3
#define ACT_FISH 14
#define ACT_NET 15
#define ACT_NET_CATCH 16
#define ACT_DIG 18
#define DIG_WINDOW 300                  /* frames after digging in which his pickups are his finds */

typedef void (*sound_fn_t)(int);

u32 bag_value(u16 item) {
    switch (item) {
    case 0x2103: return 100;
    case 0x2100: return 1000;
    case 0x2101: return 10000;
    case 0x2102: return 30000;
    }
    return 0;
}

/* store `item`: one of the special finds, or a bag of Bells. Returns 0 if it isn't storable. */
int collect(u16 item) {
    struct mod_vars* v = VARS;
    u32 b = bag_value(item);
    if (b) {
        v->bells += b;
    } else if (item >= COLL_FIRST && item < COLL_FIRST + COLL_KINDS && item - COLL_FIRST != COLL_HOLE) {
        if (v->counts[item - COLL_FIRST] < 999) v->counts[item - COLL_FIRST]++;
    } else {
        return 0;
    }
    ((sound_fn_t) CFG->sound_fn)(3);
    return 1;
}

/* The islander keeps what he catches (fishing, net) or digs up in his 5 pocket slots, which only the
 * GameCube used to empty. Move those finds into the player's collection. Other things he picks up off
 * the ground stay in his pocket, as in the original. */
static void track_pockets(void) {
    struct mod_vars* v = VARS;
    u8* npc = (u8*) CFG->islander;
    u16* recs = (u16*) (npc + 0x5A);
    u16* items = (u16*) (npc + 0x64);
    int k, act = npc[0x87];
    if (act == ACT_DIG) v->dig_timer = 0;
    else if (v->dig_timer < 0xFFFF) v->dig_timer++;
    for (k = 0; k < 5; k++) {
        if (items[k] != v->pocket_seen[k]) {                /* slot changed: is it one of his finds? */
            v->pocket_drop[k] = items[k] && (act == ACT_FISH || act == ACT_NET || act == ACT_NET_CATCH ||
                                             v->dig_timer < DIG_WINDOW);
            v->pocket_seen[k] = items[k];
        }
        if (v->pocket_drop[k] && act == ACT_WALK) {         /* once he's done showing it off */
            collect(items[k]);                              /* other finds (fruit, flowers...) just go */
            items[k] = 0; recs[k] = 0;
            v->pocket_seen[k] = 0; v->pocket_drop[k] = 0;
        }
    }
}

/* Called once per frame from the program's main loop. */
void tick(void) {
    struct mod_vars* v = VARS;
    if (v->magic != MOD_VARS_MAGIC) vars_init();
    if (v->boot_frames < 0xFFFF) v->boot_frames++;
    first_start_blackout();
    blackout_sound();
    flag_frame();
    follow_rtc();
    int now = clock_now(), midnight = v->last_secs >= 0 && now + 60 < v->last_secs;
    v->last_secs = now;
    if (midnight) v->midnights++;                             /* (the date for the weather without a clock) */
    if (!CFG->day_frames) calendar_tick(midnight);
    else if (++v->day_frame >= CFG->day_frames) {
        v->day_frame = 0;
        v->day++;
        new_day();
        return;
    }
    track_pockets();
}

/* Keeps emulators/flash carts detecting SRAM saves. */
const char sram_tag[] __attribute__((aligned(4), used)) = "SRAM_V113";
