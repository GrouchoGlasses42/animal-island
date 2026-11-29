"""Minimal reader for GameCube RVZ disc images (Dolphin's WIA/RVZ format).

Only what's needed to read files out of a GameCube disc: zstd/none compression,
RVZ packing (junk regions are returned as zeros), and the GameCube FST.
Format reference: Dolphin docs/WiaAndRvz.md.
"""
import struct
import subprocess
import sys
from functools import lru_cache


ZSTD = None     # optional zstd decompressor (bytes -> bytes); the web page plugs in a JS one


def zstd_decompress(data: bytes) -> bytes:
    if ZSTD:
        return ZSTD(data)
    return subprocess.run(["zstd", "-d", "-c", "-q"], input=data, stdout=subprocess.PIPE, check=True).stdout


def _open(src):
    """A path, or an already open binary file object (seek + read)."""
    return src if hasattr(src, "read") else open(src, "rb")


class RVZ:
    def __init__(self, path):
        self.f = _open(path)
        self.f.seek(0)
        h1 = self.f.read(0x48)
        magic, ver, _vc, h2_size = struct.unpack(">4sIII", h1[:16])
        if magic != b"RVZ\x01":
            raise ValueError("not an RVZ file")
        self.iso_size = struct.unpack(">Q", h1[0x24:0x2C])[0]
        h2 = self.f.read(h2_size)
        self.disc_type, self.compression, _lvl, self.chunk_size = struct.unpack(">IIiI", h2[:16])
        if self.disc_type != 1:
            raise ValueError("only GameCube discs supported")
        if self.compression not in (0, 5):
            raise ValueError(f"unsupported compression {self.compression}")
        self.dhead = h2[0x10:0x90]
        n_raw, raw_off, raw_size = struct.unpack(">IQI", h2[0xB4:0xC4])
        n_groups, group_off, group_size = struct.unpack(">IQI", h2[0xC4:0xD4])

        raw = self._read_table(raw_off, raw_size)
        self.raw_entries = [struct.unpack(">QQII", raw[i * 24:(i + 1) * 24]) for i in range(n_raw)]
        grp = self._read_table(group_off, group_size)
        self.groups = [struct.unpack(">III", grp[i * 12:(i + 1) * 12]) for i in range(n_groups)]

    def _read_table(self, off, size):
        self.f.seek(off)
        data = self.f.read(size)
        return zstd_decompress(data) if self.compression == 5 else data

    @lru_cache(maxsize=64)
    def _group(self, gi: int, expected: int) -> bytes:
        data_off, data_size, packed_size = self.groups[gi]
        compressed = bool(data_size & 0x80000000)
        data_size &= 0x7FFFFFFF
        if data_size == 0:
            return bytes(expected)
        self.f.seek(data_off * 4)
        data = self.f.read(data_size)
        if compressed:
            data = zstd_decompress(data)
        if packed_size:
            out = bytearray()
            p = 0
            while p < len(data) and len(out) < expected:
                (sz,) = struct.unpack(">I", data[p:p + 4])
                p += 4
                if sz & 0x80000000:  # junk: 17-word LFG seed follows; we don't need junk, emit zeros
                    p += 68
                    out += bytes(sz & 0x7FFFFFFF)
                else:
                    out += data[p:p + sz]
                    p += sz
            data = bytes(out)
        return data[:expected].ljust(expected, b"\0")

    def read(self, offset: int, size: int) -> bytes:
        out = bytearray()
        end = offset + size
        pos = offset
        while pos < end:
            if pos < 0x80:
                n = min(end, 0x80) - pos
                out += self.dhead[pos:pos + n]
                pos += n
                continue
            for r_off, r_size, g_idx, g_num in self.raw_entries:
                skipped = r_off % self.chunk_size
                base = r_off - skipped
                total = r_size + skipped
                if base <= pos < base + total:
                    gi = (pos - base) // self.chunk_size
                    g_start = base + gi * self.chunk_size
                    g_len = min(self.chunk_size, base + total - g_start)
                    g = self._group(g_idx + gi, g_len)
                    a = pos - g_start
                    n = min(end - pos, g_len - a)
                    out += g[a:a + n]
                    pos += n
                    break
            else:
                n = end - pos  # not covered by any entry -> zeros
                out += bytes(n)
                pos += n
        return bytes(out)


class RawImage:
    """Plain .iso/.gcm disc image."""

    def __init__(self, path):
        self.f = _open(path)

    def read(self, offset, size):
        self.f.seek(offset)
        return self.f.read(size)


class CisoImage:
    """.ciso (compact ISO): 'CISO', u32 LE block size, a byte per block (1 = stored), stored blocks from 0x8000.
    Blocks that aren't stored read as zeros."""

    def __init__(self, path):
        self.f = _open(path)
        self.f.seek(0)
        hdr = self.f.read(0x8000)
        self.bs = struct.unpack_from("<I", hdr, 4)[0]
        self.where = {}
        n = 0
        for i, used in enumerate(hdr[8:]):
            if used:
                self.where[i] = 0x8000 + n * self.bs
                n += 1

    def read(self, offset, size):
        out = bytearray()
        while size > 0:
            b, o = divmod(offset, self.bs)
            k = min(size, self.bs - o)
            if b in self.where:
                self.f.seek(self.where[b] + o)
                out += self.f.read(k)
            else:
                out += bytes(k)
            offset += k
            size -= k
        return bytes(out)


def open_image(path):
    """Open a GameCube disc image (RVZ, CISO or plain ISO/GCM; a path or a binary file object) as a byte reader."""
    f = _open(path)
    f.seek(0)
    magic = f.read(4)
    if magic == b"RVZ\x01":
        return RVZ(path)
    return CisoImage(path) if magic == b"CISO" else RawImage(path)


class GCDisc:
    def __init__(self, reader):
        self.r = reader
        hdr = reader.read(0, 0x440)
        self.game_id = hdr[:6].decode()
        self.title = hdr[0x20:0x60].split(b"\0")[0].decode("latin-1")
        self.dol_off, self.fst_off, self.fst_size = struct.unpack(">III", hdr[0x420:0x42C])
        fst = reader.read(self.fst_off, self.fst_size)
        n = struct.unpack(">I", fst[8:12])[0]
        strtab = fst[n * 12:]
        self.files = {}  # path -> (offset, size)

        def name_at(o):
            return strtab[o:strtab.index(b"\0", o)].decode("latin-1")

        def walk(start, end, prefix):
            i = start
            while i < end:
                w0, w1, w2 = struct.unpack(">III", fst[i * 12:i * 12 + 12])
                name = name_at(w0 & 0xFFFFFF)
                if w0 >> 24:  # directory: w2 = index past last child
                    walk(i + 1, w2, prefix + name + "/")
                    i = w2
                else:
                    self.files[prefix + name] = (w1, w2)
                    i += 1

        walk(1, n, "")

    def read_file(self, path):
        off, size = self.files[path]
        return self.r.read(off, size)

    def read_dol(self):
        hdr = self.r.read(self.dol_off, 0x100)
        offs = struct.unpack(">18I", hdr[0:0x48])
        sizes = struct.unpack(">18I", hdr[0x90:0xD8])
        end = max(o + s for o, s in zip(offs, sizes) if s)
        return self.r.read(self.dol_off, end)


class SubReader:
    def __init__(self, r, base):
        self.r, self.base = r, base

    def read(self, offset, size):
        return self.r.read(self.base + offset, size)


class TGC:
    """A TGC (embedded GameCube disc, used by PAL Animal Crossing per language)."""

    def __init__(self, disc: GCDisc, path):
        base, _ = disc.files[path]
        self.r = SubReader(disc.r, base)
        h = struct.unpack(">14I", self.r.read(0, 0x38))
        assert h[0] == 0xAE0F38A2, "bad TGC magic"
        fst_off, fst_size = h[4], h[5]
        self.dol_off, self.dol_size = h[7], h[8]
        fa_real, fa_virt = h[9], h[13]
        fst = self.r.read(fst_off, fst_size)
        n = struct.unpack(">I", fst[8:12])[0]
        strtab = fst[n * 12:]
        self.files = {}

        def name_at(o):
            return strtab[o:strtab.index(b"\0", o)].decode("latin-1")

        def walk(start, end, prefix):
            i = start
            while i < end:
                w0, w1, w2 = struct.unpack(">III", fst[i * 12:i * 12 + 12])
                name = name_at(w0 & 0xFFFFFF)
                if w0 >> 24:
                    walk(i + 1, w2, prefix + name + "/")
                    i = w2
                else:
                    self.files[prefix + name] = (w1 - fa_virt + fa_real, w2)
                    i += 1

        walk(1, n, "")

    def read_file(self, path):
        off, size = self.files[path]
        return self.r.read(off, size)

    def read_dol(self):
        return self.r.read(self.dol_off, self.dol_size)


if __name__ == "__main__":
    d = GCDisc(open_image(sys.argv[1]))
    print(d.game_id, d.title, f"chunk={d.r.chunk_size:#x}")
    for p, (o, s) in sorted(d.files.items()):
        print(f"{o:#010x} {s:#9x}  {p}")
