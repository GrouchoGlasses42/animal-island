"""Headless helper: take inventory item #idx and drop it on a free tile near the islander (verified)."""
import struct
from hl import *
from steer import goto, islander_world, cursor_world
ISL = 0x020102a0; FG = ISL + 0x24

def drop_from_inventory(e, idx, near=None):
    e.press(B, 3); e.frames(8)
    for _ in range(idx): e.press(RIGHT, 2); e.frames(5)
    e.press(A, 3); e.frames(10)
    item = e.u16(0x03004b9a)
    w = near or islander_world(e)
    items = struct.unpack("<512H", e.read(FG, 0x400))
    ux, uz = w[0] // 16, w[1] // 16
    cands = sorted(((x, z) for x in range(1, 31) for z in range(1, 15)), key=lambda p: abs(p[0] - ux) + abs(p[1] - uz))
    for x, z in cands:
        i = (x // 16) * 256 + z * 16 + x % 16
        if items[i] != 0 or (x, z) == (ux, uz): continue
        goto(e, (x * 16 + 8, z * 16 + 8), tol=1)
        e.press(A, 3); e.frames(10)
        now = struct.unpack("<512H", e.read(FG, 0x400))
        if now[i] == item and e.read(0x03004b9f, 1)[0] == 1:
            return (x, z, item)
    return None
