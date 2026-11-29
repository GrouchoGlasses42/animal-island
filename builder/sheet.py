"""Combine PNG screenshots (240x160) into a grid contact sheet."""
import struct, sys, zlib, os
sys.path.insert(0, os.path.dirname(__file__))
from gbascreen import png

def load(p):
    d = open(p, "rb").read(); out = b""; i = 8
    while i < len(d):
        n = struct.unpack(">I", d[i:i + 4])[0]; t = d[i + 4:i + 8]
        if t == b"IDAT": out += d[i + 8:i + 8 + n]
        i += 12 + n
    raw = zlib.decompress(out); return [raw[y * 721 + 1:(y + 1) * 721] for y in range(160)]

def sheet(paths, out, cols=4):
    imgs = [load(p) for p in paths]
    blank = [b"\x00" * 720] * 160
    rows = []
    for r in range(0, len(imgs), cols):
        group = imgs[r:r + cols] + [blank] * (cols - len(imgs[r:r + cols]))
        for y in range(160):
            rows.append(b"".join(g[y] + b"\xff" * 12 for g in group))
        for _ in range(4): rows.append(b"\xff" * len(rows[-1]))
    png(out, len(rows[0]) // 3, len(rows), rows)

if __name__ == "__main__":
    sheet(sys.argv[2:], sys.argv[1])


def crop(path, out, x, y, w, h, scale=3):
    img = load(path)
    rows = []
    for yy in range(y, y + h):
        line = b"".join(img[yy][xx * 3:xx * 3 + 3] * scale for xx in range(x, x + w))
        rows += [line] * scale
    png(out, w * scale, h * scale, rows)
