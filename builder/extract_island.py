"""Extract the Animal Island GBA loader + program from a PAL Animal Crossing RVZ.

usage: python3 extract_island.py <disc.rvz> <outdir> [Eng|Frn|Gmn|Itl|Spn ...]
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from rvz import RVZ, GCDisc, TGC  # noqa: E402


def yaz0_decompress(src: bytes) -> bytes:
    assert src[:4] == b"Yaz0", "not Yaz0"
    size = struct.unpack(">I", src[4:8])[0]
    dst = bytearray(size)
    s, d = 16, 0
    while d < size:
        code = src[s]
        s += 1
        for bit in range(8):
            if d >= size:
                break
            if code & (0x80 >> bit):
                dst[d] = src[s]
                d += 1
                s += 1
            else:
                b1, b2 = src[s], src[s + 1]
                s += 2
                dist = ((b1 & 0xF) << 8 | b2) + 1
                n = b1 >> 4
                if n == 0:
                    n = src[s] + 0x12
                    s += 1
                else:
                    n += 2
                for _ in range(n):
                    dst[d] = dst[d - dist]
                    d += 1
    return bytes(dst)


def rel_sections(rel: bytes):
    num, info_off = struct.unpack(">II", rel[0x0C:0x14])
    out = []
    for i in range(num):
        off, size = struct.unpack(">II", rel[info_off + i * 8:info_off + i * 8 + 8])
        out.append((off & ~1, size))
    return out


def map_symbols(map_text: str, names):
    """Return {name: (section, offset, size)} from a CodeWarrior .map file."""
    res = {}
    section = None
    for line in map_text.splitlines():
        m = re.match(r"^(\.\w+) section layout", line)
        if m:
            section = m.group(1)
            continue
        parts = line.split()
        if len(parts) >= 5 and parts[4] in names:
            res[parts[4]] = (section, int(parts[0], 16), int(parts[1], 16))
    return res


SECTION_INDEX = {".text": 1, ".ctors": 2, ".dtors": 3, ".rodata": 4, ".data": 5}


def rel_section_index(rel: bytes, map_text: str):
    """Map section names to REL section indices.

    CodeWarrior RELs here are laid out .text, .ctors, .dtors, [.rodata], .data, .bss; .rodata only
    exists when the map lists symbols in it (forestd.rel has none, so its .data is section 4)."""
    lines = map_text.splitlines()
    has_rodata = False
    for i, line in enumerate(lines):
        if line.startswith(".rodata section layout"):
            for l in lines[i + 4:]:
                if "section layout" in l:
                    break
                if len(l.split()) >= 5:
                    has_rodata = True
                    break
    names = [".text", ".ctors", ".dtors"] + ([".rodata"] if has_rodata else []) + [".data"]
    return {n: i + 1 for i, n in enumerate(names)}


def main():
    disc_path, outdir = sys.argv[1], sys.argv[2]
    langs = sys.argv[3:] or ["Eng", "Frn", "Gmn", "Itl", "Spn"]
    os.makedirs(outdir, exist_ok=True)
    disc = GCDisc(RVZ(disc_path))
    for lang in langs:
        tgc = TGC(disc, f"tgc/forest_{lang}_Final_PAL50.tgc")
        rel = yaz0_decompress(tgc.read_file("foresta.rel.szs"))
        syms = map_symbols(tgc.read_file("foresta.map").decode("latin-1"), {"aBTD_island_ldr", "aBTD_island_prg"})
        secs = rel_sections(rel)
        sidx = rel_section_index(rel, tgc.read_file("foresta.map").decode("latin-1"))
        for name, (sec, off, size) in syms.items():
            sec_off, _ = secs[sidx[sec]]
            blob = rel[sec_off + off:sec_off + off + size]
            kind = "ldr" if name.endswith("ldr") else "prg"
            path = os.path.join(outdir, f"island_{kind}_{lang}.bin")
            open(path, "wb").write(blob)
            print(f"{lang} {name}: {sec}+{off:#x} size={size:#x} -> {path}")


if __name__ == "__main__":
    main()
