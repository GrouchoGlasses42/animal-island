/* The cartridge's real-time clock: a Seiko S-3511 on the GPIO port at 0x080000C4, as on Pokemon cartridges.
 * Flash carts, emulators (mGBA: Overrides > Realtime clock) and FPGA cores may or may not provide one; the game
 * works without it. Read only: the clock is never set or reset, so a clock that a flash cart shares with other
 * games keeps their time. The game's own time is that clock plus an offset kept in the save (see save.c). */
#include "mod.h"

#define GPIO_DATA (*(volatile u16*) 0x080000C4)
#define GPIO_DIR (*(volatile u16*) 0x080000C6)
#define GPIO_CTRL (*(volatile u16*) 0x080000C8)   /* 1 = the port reads back (else those addresses read the ROM) */
#define SCK 1
#define SIO 2
#define CS 4
#define CMD_STATUS_READ 0x63
#define CMD_DATETIME_READ 0x65
#define STATUS_24H 0x40

static void send(u8 v) {                           /* command byte, most significant bit first */
    int i;
    for (i = 7; i >= 0; i--) {
        u16 b = (u16) (((v >> i) & 1) << 1);
        GPIO_DATA = b | CS; GPIO_DATA = b | CS; GPIO_DATA = b | CS;
        GPIO_DATA = b | CS | SCK;
    }
}

static u8 receive(void) {                          /* data byte, least significant bit first */
    int i;
    u8 v = 0;
    for (i = 0; i < 8; i++) {
        GPIO_DATA = CS; GPIO_DATA = CS; GPIO_DATA = CS; GPIO_DATA = CS;
        GPIO_DATA = CS | SCK;
        v = (u8) ((v >> 1) | (((GPIO_DATA & SIO) >> 1) << 7));
    }
    return v;
}

static void start(u8 cmd) {
    GPIO_DATA = SCK; GPIO_DATA = SCK | CS;
    GPIO_DIR = SCK | SIO | CS;
    send(cmd);
    GPIO_DIR = SCK | CS;                           /* SIO in */
}

static void stop(void) { GPIO_DATA = SCK; GPIO_DATA = SCK; }

static int bcd(u8 b, int lo, int hi) {             /* -1 if not BCD in [lo, hi] */
    int a = b >> 4, c = b & 15, v;
    if (a > 9 || c > 9) return -1;
    v = a * 10 + c;
    return v >= lo && v <= hi ? v : -1;
}

/* Seconds since midnight on the cartridge clock, or -1 if there is no clock. Without one, the port addresses
 * read as ROM, which never gives a valid date (month and day 1 or more, all fields BCD). `days` (if not 0) gets
 * the date as days since 2000-01-01. */
int rtc_read(int* days) {
    u8 st, d[7];
    int i, h, m, s, y, mo, dd;
    GPIO_CTRL = 1;
    start(CMD_STATUS_READ); st = receive(); stop();
    start(CMD_DATETIME_READ);
    for (i = 0; i < 7; i++) d[i] = receive();      /* year, month, day, weekday, hour, minute, second */
    stop();
    GPIO_CTRL = 0;                                 /* (the ROM entry code sits at these addresses) */
    if (bcd(d[0], 0, 99) < 0 || bcd(d[1], 1, 12) < 0 || bcd(d[2], 1, 31) < 0 || d[3] > 6) return -1;
    m = bcd(d[5], 0, 59); s = bcd(d[6] & 0x7F, 0, 59);
    if (st & STATUS_24H) h = bcd(d[4] & 0x3F, 0, 23);
    else { h = bcd(d[4] & 0x3F, 0, 11); if (h >= 0 && (d[4] & 0x80)) h += 12; }   /* 12-hour mode: bit 7 = PM */
    if (h < 0 || m < 0 || s < 0) return -1;
    if (days) {                                    /* days since 2000-01-01 (civil calendar, March-based year) */
        y = 2000 + bcd(d[0], 0, 99); mo = bcd(d[1], 1, 12); dd = bcd(d[2], 1, 31);
        if (mo <= 2) { y--; mo += 12; }
        *days = 365 * y + y / 4 - y / 100 + y / 400 + (153 * (mo - 3) + 2) / 5 + dd - 730426;
    }
    return h * 3600 + m * 60 + s;
}

int rtc_seconds(void) { return rtc_read(0); }
