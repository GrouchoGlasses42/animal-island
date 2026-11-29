"""Experiment: boot the Able Sisters' GBA pattern editor (needlework) standalone, like build_rom does the island.

    python3 nnw_rom.py <disc> out.gba [data.bin]

The loader's 'wait for the GameCube' state is replaced by: copy the compressed program to 0x02000000, the optional
data blob to 0x0203B000 (where the GameCube drops it), then loader state 5 (title: press A).
"""
import sys, struct
from rvz import open_image, GCDisc, TGC
from disc_data import rel_symbols
from gbalz import lz77_decompress
from sigs import loader_points
from build_rom import assemble, thumb_long_jump, words32, ROM, EWRAM_CODE

HOOKS = r"""
    .arm
    .section .text
    .global _start
_start:
    ldr r0, =LDR_SRC
    ldr r1, =EWRAM_CODE
    ldr r2, =LDR_WORDS
    svc #0x0C0000
    ldr lr, =EWRAM_CODE
    bx lr

hook_ldr_state0:
    ldr r0, =PRG_SRC
    mov r1, #0x02000000
    ldr r2, =PRG_WORDS
    svc #0x0C0000
    ldr r0, =DATA_SRC
    ldr r1, =0x0203B000
    ldr r2, =DATA_WORDS
    svc #0x0C0000
    ldr r0, =STATE_VAR
    mov r1, #5
    strb r1, [r0]
    ldr r0, =EPILOGUE + 1
    bx r0
    .pool
"""

OFF_CODE, OFF_LDR, OFF_PRG, OFF_DATA, SIZE = 0xC0, 0x10000, 0x30000, 0x40000, 0x80000
NNW_EPILOGUE = 0x02018F26      # the state dispatcher's epilogue (sigs.loader_points finds another function's)


if __name__ == "__main__":
    import build_rom
    disc, out = sys.argv[1], sys.argv[2]
    data = open(sys.argv[3], "rb").read() if len(sys.argv) > 3 else b"\0" * 0x400
    tgc = TGC(GCDisc(open_image(disc)), "tgc/forest_Eng_Final_PAL50.tgc")
    a = rel_symbols(tgc, "foresta.rel.szs", "foresta.map", ["aNNW_client_ldr", "aNNW_client_prg"])
    ldr_mb, prg_mb = a["aNNW_client_ldr"], a["aNNW_client_prg"]
    ldr = bytearray(lz77_decompress(ldr_mb, 0x168))
    pts = loader_points(ldr)
    data = data + b"\0" * (-len(data) % 32)
    saved = build_rom.HOOKS_S
    build_rom.HOOKS_S = HOOKS
    code, syms = assemble(dict(
        LDR_SRC=ROM + OFF_LDR, EWRAM_CODE=EWRAM_CODE, LDR_WORDS=words32(len(ldr)),
        PRG_SRC=ROM + OFF_PRG, PRG_WORDS=words32(len(prg_mb)), DATA_SRC=ROM + OFF_DATA, DATA_WORDS=words32(len(data)),
        STATE_VAR=pts["state_var"], EPILOGUE=NNW_EPILOGUE))
    build_rom.HOOKS_S = saved
    thumb_long_jump(ldr, EWRAM_CODE, pts["state0"], syms["hook_ldr_state0"], 0)
    rom = bytearray(SIZE)
    rom[0:0xC0] = ldr_mb[0:0xC0]
    rom[0:4] = struct.pack("<I", 0xEA000000 | ((OFF_CODE - 8) // 4))
    rom[0xBD] = (-(sum(rom[0xA0:0xBD]) + 0x19)) & 0xFF
    rom[OFF_CODE:OFF_CODE + len(code)] = code
    rom[OFF_LDR:OFF_LDR + len(ldr)] = ldr
    rom[OFF_PRG:OFF_PRG + len(prg_mb)] = prg_mb
    rom[OFF_DATA:OFF_DATA + len(data)] = data
    open(out, "wb").write(rom)
    print(out, {k: hex(v) for k, v in pts.items() if isinstance(v, int)})
