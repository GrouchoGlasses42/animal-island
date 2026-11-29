"""Minimal RARC (JKRArchive) reader; handles Yaz0-compressed archives."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from extract_island import yaz0_decompress

def read_rarc(data: bytes):
    if data[:4] == b"Yaz0":
        data = yaz0_decompress(data)
    assert data[:4] == b"RARC", data[:4]
    data_off = struct.unpack(">I", data[0xC:0x10])[0] + 0x20
    info = 0x20
    n_nodes, node_off, n_ent, ent_off, str_size, str_off = struct.unpack(">IIIIII", data[info:info + 24])
    node_off += 0x20; ent_off += 0x20; str_off += 0x20
    name = lambda o: data[str_off + o:data.index(b"\0", str_off + o)].decode("latin-1")
    files = {}
    def walk(ni, prefix):
        typ, noff, nhash, cnt, first = struct.unpack(">4sIHHI", data[node_off + ni * 16:node_off + ni * 16 + 16])
        for e in range(first, first + cnt):
            fid, h, attr_noff, doff, dsize = struct.unpack(">HHIII", data[ent_off + e * 20:ent_off + e * 20 + 16])
            attr, nofs = attr_noff >> 24, attr_noff & 0xFFFFFF
            n = name(nofs)
            if attr & 2:  # directory
                if n not in (".", ".."):
                    walk(doff, prefix + n + "/")
            else:
                files[prefix + n] = data[data_off + doff:data_off + doff + dsize]
    walk(0, "")
    return files

if __name__ == "__main__":
    for p, d in sorted(read_rarc(open(sys.argv[1], "rb").read()).items()):
        print(f"{len(d):8x} {p}")
