"""Helpers to move the island cursor in world coordinates (headless tests)."""
import struct
from hl import LEFT, RIGHT, UP, DOWN
from play import npc_visible

def cursor_world(e):
    return (struct.unpack("<i", e.read(0x03004b80, 4))[0] >> 8, struct.unpack("<i", e.read(0x03004b84, 4))[0] >> 8)

def camera(e):
    return struct.unpack("<hh", e.read(0x03002390, 4))

def islander_world(e):
    v = npc_visible(e)
    if not v: return None
    _, x, y = v
    x = x - 512 if x >= 256 else x
    cx, cy = camera(e)
    return (x + cx + 8, y + cy + 12)

def goto(e, target_fn, tol=3, max_frames=600):
    for _ in range(max_frames):
        t = target_fn() if callable(target_fn) else target_fn
        if t is None: e.frames(1); continue
        x, y = cursor_world(e)
        k = (RIGHT if x < t[0] - tol else LEFT if x > t[0] + tol else 0) | \
            (DOWN if y < t[1] - tol else UP if y > t[1] + tol else 0)
        if not k: break
        e.keys(k); e.frames(1)
    e.keys(0); e.frames(2)
    return cursor_world(e)
