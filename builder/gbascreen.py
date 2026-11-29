"""Approximate GBA screen renderer from a memory snapshot (text BGs + sprites).

Good enough to see what a game is showing; ignores blending, windows, mosaic and affine transforms.
"""
import struct
import zlib


def png(path, w, h, rgb_rows):
    raw = b"".join(b"\0" + bytes(r) for r in rgb_rows)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 6)))
        f.write(chunk(b"IEND", b""))


def c15(v):
    return ((v & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)


def render(io, pal, vram, oam, path):
    u16 = lambda b, o: struct.unpack_from("<H", b, o)[0]
    dispcnt = u16(io, 0)
    mode = dispcnt & 7
    pal16 = [u16(pal, i * 2) for i in range(512)]
    W, H = 240, 160
    # layers: list of (priority, order, pixel dict) ; we paint lowest priority last
    fb_prio = [[(4, 9)] * W for _ in range(H)]  # (prio, order)
    fb = [[c15(pal16[0])] * W for _ in range(H)]

    def put(x, y, color, prio, order):
        if 0 <= x < W and 0 <= y < H and (prio, order) < fb_prio[y][x]:
            fb_prio[y][x] = (prio, order)
            fb[y][x] = color

    if mode in (0, 1, 2):
        for bg in range(4):
            if not (dispcnt >> (8 + bg)) & 1:
                continue
            if mode == 1 and bg == 3 or mode == 2 and bg < 2 or mode >= 1 and bg == 2:
                continue  # affine layers not rendered
            cnt = u16(io, 8 + bg * 2)
            hofs = u16(io, 0x10 + bg * 4) & 0x1FF
            vofs = u16(io, 0x12 + bg * 4) & 0x1FF
            prio = cnt & 3
            cbase = ((cnt >> 2) & 3) * 0x4000
            bpp8 = (cnt >> 7) & 1
            sbase = ((cnt >> 8) & 31) * 0x800
            size = cnt >> 14
            mw, mh = (256, 256) if size == 0 else (512, 256) if size == 1 else (256, 512) if size == 2 else (512, 512)
            for y in range(H):
                for x in range(W):
                    px, py = (x + hofs) % mw, (y + vofs) % mh
                    blk = (px // 256) + (py // 256) * (2 if mw == 512 else 1)
                    tx, ty = (px % 256) // 8, (py % 256) // 8
                    e = u16(vram, sbase + blk * 0x800 + (ty * 32 + tx) * 2)
                    tile, hf, vf, pb = e & 0x3FF, (e >> 10) & 1, (e >> 11) & 1, e >> 12
                    ix, iy = px % 8, py % 8
                    if hf: ix = 7 - ix
                    if vf: iy = 7 - iy
                    if bpp8:
                        a = cbase + tile * 64 + iy * 8 + ix
                        ci = vram[a] if a < 0x10000 else 0
                        if ci: put(x, y, c15(pal16[ci]), prio, 1 + bg)
                    else:
                        a = cbase + tile * 32 + iy * 4 + ix // 2
                        ci = (vram[a] >> ((ix & 1) * 4)) & 15 if a < 0x10000 else 0
                        if ci: put(x, y, c15(pal16[pb * 16 + ci]), prio, 1 + bg)
    elif mode == 3:
        for y in range(H):
            for x in range(W):
                fb[y][x] = c15(u16(vram, (y * W + x) * 2))
    elif mode == 4:
        page = 0xA000 if dispcnt & 0x10 else 0
        for y in range(H):
            for x in range(W):
                fb[y][x] = c15(pal16[vram[page + y * W + x]])

    if dispcnt & 0x1000:  # sprites
        obj1d = (dispcnt >> 6) & 1
        sizes = {0: [(8, 8), (16, 16), (32, 32), (64, 64)], 1: [(16, 8), (32, 8), (32, 16), (64, 32)],
                 2: [(8, 16), (8, 32), (16, 32), (32, 64)]}
        for i in range(128):
            a0, a1, a2 = struct.unpack_from("<HHH", oam, i * 8)
            if (a0 >> 8) & 3 == 2:
                continue  # disabled
            shape = a0 >> 14
            if shape == 3:
                continue
            w, h = sizes[shape][a1 >> 14]
            dbl = (a0 >> 8) & 3 == 3
            y0 = a0 & 0xFF
            x0 = a1 & 0x1FF
            if y0 >= 160: y0 -= 256
            if x0 >= 240: x0 -= 512
            bpp8 = (a0 >> 13) & 1
            affine = (a0 >> 8) & 1
            hf = (a1 >> 12) & 1 and not affine
            vf = (a1 >> 13) & 1 and not affine
            tile0, prio, pb = a2 & 0x3FF, (a2 >> 10) & 3, a2 >> 12
            if mode >= 3 and tile0 < 512:
                continue
            for sy in range(h):
                for sx in range(w):
                    ix, iy = (w - 1 - sx if hf else sx), (h - 1 - sy if vf else sy)
                    tx, ty = ix // 8, iy // 8
                    if obj1d:
                        t = tile0 + (ty * (w // 8) * (2 if bpp8 else 1)) + tx * (2 if bpp8 else 1)
                    else:
                        t = tile0 + ty * 32 + tx * (2 if bpp8 else 1)
                    base = 0x10000 + (t & 0x3FF) * 32
                    if bpp8:
                        ci = vram[base + (iy % 8) * 8 + ix % 8]
                        col = pal16[256 + ci]
                    else:
                        b = vram[base + (iy % 8) * 4 + (ix % 8) // 2]
                        ci = (b >> ((ix & 1) * 4)) & 15
                        col = pal16[256 + pb * 16 + ci]
                    ox = sx + (w // 2 if dbl else 0)
                    oy = sy + (h // 2 if dbl else 0)
                    if ci: put(x0 + ox, y0 + oy, c15(col), prio, 0)
    if dispcnt & 0x80:  # forced blank
        fb = [[(255, 255, 255)] * W for _ in range(H)]
    png(path, W, H, [[c for px in row for c in px] for row in fb])
    return dispcnt


def snapshot(gdb, path):
    io = gdb.read(0x04000000, 0x60)
    pal = gdb.read(0x05000000, 0x400)
    vram = gdb.read(0x06000000, 0x18000)
    oam = gdb.read(0x07000000, 0x400)
    return render(io, pal, vram, oam, path)
