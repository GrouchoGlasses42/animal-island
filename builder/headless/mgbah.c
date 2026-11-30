/* Headless mGBA driver: reads commands from stdin, one per line, prints results.
 *   load PATH            load ROM / multiboot image and reset
 *   frames N             run N frames
 *   until ADDR MAXF      run until the CPU is about to execute ADDR (hex) or MAXF frames pass
 *   read ADDR LEN        print hex bytes
 *   write ADDR HEX       write bytes
 *   keys MASK            set held keys (GBA KEYINPUT bit order, 1 = pressed)
 *   reg N [VAL]          get/set register (15 = pc of next instruction)
 *   shot PATH            write 240x160 RGB raw file
 *   pc                   print address of next instruction
 */
#include <mgba/core/core.h>
#include <mgba/core/config.h>
#include <mgba/internal/arm/arm.h>
#include <mgba/internal/arm/isa-inlines.h>
#include <mgba-util/vfs.h>
#include <mgba/core/log.h>
#include <mgba/internal/gba/gba.h>
#include <mgba/internal/gba/overrides.h>
#include <stdarg.h>
static void _nolog(struct mLogger* l, int c, enum mLogLevel lv, const char* f, va_list a) { (void) l; (void) c; (void) lv; (void) f; (void) a; }
static struct mLogger nullLogger = { .log = _nolog };
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>

static struct mCore* core;
static color_t* fb;

static uint32_t cur_pc(void) {
	struct ARMCore* cpu = core->cpu;
	int thumb = cpu->executionMode == MODE_THUMB;
	return cpu->gprs[ARM_PC] - (thumb ? 2 : 4);
}

int main(void) {
	char line[1 << 17];
	setvbuf(stdout, NULL, _IOLBF, 0);
	mLogSetDefaultLogger(&nullLogger);
	while (fgets(line, sizeof(line), stdin)) {
		char cmd[32] = {0};
		sscanf(line, "%31s", cmd);
		if (!strcmp(cmd, "load")) {
			char path[4096], save[4096] = {0};
			sscanf(line, "%*s %4095s %4095s", path, save);
			core = mCoreFind(path);
			if (!core) { puts("ERR nocore"); continue; }
			core->init(core);
			mCoreInitConfig(core, NULL);
			unsigned w, h;
			core->desiredVideoDimensions(core, &w, &h);
			fb = calloc(w * h, BYTES_PER_PIXEL);
			core->setVideoBuffer(core, fb, w);
			if (!mCoreLoadFile(core, path)) { puts("ERR load"); continue; }
			if (save[0]) {
				struct VFile* vf = VFileOpen(save, O_CREAT | O_RDWR);
				if (!vf || !core->loadSave(core, vf)) { puts("ERR save"); continue; }
			}
			const char* bios = getenv("MGBAH_BIOS");           /* a real (or replacement) BIOS instead of mGBA's HLE */
			if (bios && *bios) {
				struct VFile* bvf = VFileOpen(bios, O_RDONLY);
				if (!bvf || !core->loadBIOS(core, bvf, 0)) { puts("ERR bios"); continue; }
			}
			core->reset(core);
			const char* rtc = getenv("MGBAH_RTC");             /* unix seconds: a cartridge clock starting then */
			if (rtc && *rtc) {
				struct GBACartridgeOverride ov = { .savetype = SAVEDATA_AUTODETECT, .hardware = HW_RTC,
				                                   .idleLoop = IDLE_LOOP_NONE };
				GBAOverrideApply(core->board, &ov);
				core->rtc.override = RTC_FAKE_EPOCH;
				core->rtc.value = (int64_t) strtoll(rtc, NULL, 10) * 1000;
			}
			puts("OK");
		} else if (!strcmp(cmd, "frames")) {
			int n = 1; sscanf(line, "%*s %d", &n);
			for (int i = 0; i < n; i++) core->runFrame(core);
			puts("OK");
		} else if (!strcmp(cmd, "until")) {
			unsigned addr, maxf = 600; sscanf(line, "%*s %x %u", &addr, &maxf);
			uint32_t start = core->frameCounter(core);
			int hit = 0;
			while (core->frameCounter(core) - start < maxf) {
				core->step(core);
				if (cur_pc() == addr) { hit = 1; break; }
			}
			printf(hit ? "HIT %x\n" : "TIMEOUT %x\n", cur_pc());
		} else if (!strcmp(cmd, "untilchange")) {
			/* untilchange ADDR LEN MAXF : step until any byte in [ADDR, ADDR+LEN) changes; print the writer's PC */
			unsigned addr, len, maxf = 600; sscanf(line, "%*s %x %x %u", &addr, &len, &maxf);
			unsigned char prev[64]; if (len > 64) len = 64;
			for (unsigned i = 0; i < len; i++) prev[i] = core->rawRead8(core, addr + i, -1);
			uint32_t start = core->frameCounter(core); int hit = 0; uint32_t pc = 0;
			while (core->frameCounter(core) - start < maxf) {
				pc = cur_pc();
				core->step(core);
				for (unsigned i = 0; i < len; i++) if (core->rawRead8(core, addr + i, -1) != prev[i]) { hit = 1; break; }
				if (hit) break;
			}
			if (hit) printf("CHANGED %x lr=%x\n", pc, (unsigned) ((struct ARMCore*) core->cpu)->gprs[ARM_LR]);
			else puts("TIMEOUT");
		} else if (!strcmp(cmd, "stepn")) {
			int n = 1; sscanf(line, "%*s %d", &n);
			for (int i = 0; i < n; i++) { printf("%x ", cur_pc()); core->step(core); }
			putchar('\n');
		} else if (!strcmp(cmd, "read")) {
			unsigned addr, len; sscanf(line, "%*s %x %x", &addr, &len);
			for (unsigned i = 0; i < len; i++) printf("%02x", core->rawRead8(core, addr + i, -1));
			putchar('\n');
		} else if (!strcmp(cmd, "write")) {
			unsigned addr; static char hex[1 << 17];
			sscanf(line, "%*s %x %131071s", &addr, hex);
			size_t n = strlen(hex) / 2;
			for (size_t i = 0; i < n; i++) { unsigned b; sscanf(hex + 2 * i, "%2x", &b); core->rawWrite8(core, addr + i, -1, b); }
			puts("OK");
		} else if (!strcmp(cmd, "write16")) {
			unsigned addr; static char hex[1 << 17];
			sscanf(line, "%*s %x %131071s", &addr, hex);
			size_t n = strlen(hex) / 4;
			for (size_t i = 0; i < n; i++) { unsigned v; sscanf(hex + 4 * i, "%4x", &v); core->rawWrite16(core, addr + 2 * i, -1, v); }
			puts("OK");
		} else if (!strcmp(cmd, "keys")) {
			unsigned m; sscanf(line, "%*s %x", &m); core->setKeys(core, m); puts("OK");
		} else if (!strcmp(cmd, "reg")) {
			int n; unsigned v; struct ARMCore* cpu = core->cpu;
			if (sscanf(line, "%*s %d %x", &n, &v) == 2) { cpu->gprs[n] = v; if (n == 15) { if (cpu->executionMode == MODE_THUMB) ThumbWritePC(cpu); else ARMWritePC(cpu); } puts("OK"); }
			else printf("%x\n", n == 15 ? cur_pc() : (unsigned) cpu->gprs[n]);
		} else if (!strcmp(cmd, "pc")) {
			printf("%x\n", cur_pc());
		} else if (!strcmp(cmd, "shot")) {
			char path[4096]; sscanf(line, "%*s %4095s", path);
			FILE* f = fopen(path, "wb");
			for (int i = 0; i < 240 * 160; i++) {
				uint32_t c = fb[i];
				unsigned char rgb[3] = { c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF };
				fwrite(rgb, 1, 3, f);
			}
			fclose(f); puts("OK");
		} else if (!strcmp(cmd, "quit")) {
			if (core) core->deinit(core);   /* flushes the save file */
			break;
		} else {
			puts("ERR cmd");
		}
	}
	return 0;
}
