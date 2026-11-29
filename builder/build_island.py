"""Build an Island_agb_c blob (0x3980 bytes, GBA little-endian) from disc resources."""
import struct, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from rarc import read_rarc

SIZE = 0x3980

def swap32(b): return b"".join(b[i:i+4][::-1] for i in range(0, len(b), 4))
def swap16(b): return b"".join(b[i:i+2][::-1] for i in range(0, len(b), 2))

class Resources:
    def __init__(self, forest_2nd_arc: bytes):
        f = read_rarc(forest_2nd_arc)
        self.earth = f["data/d_bg_island_sch.bin"]
        self.npc_tex = f["data/d_obj_npc_stock_sch.bin"]
        self.npc_pal = f["data/d_obj_npc_stock_scl.bin"]

def checksum_fix(blob: bytearray):
    blob[0x397F] = 0
    s = sum(blob) - sum(blob[0x14:0x24])
    blob[0x397F] = (-s) & 0xFF

def build(res: Resources, left=0, right=0, npc_idx=0, grass=0, weather=0, fg=None, name=b""):
    b = bytearray(SIZE)
    b[0x8:0x10] = name.ljust(8, b" ")[:8]
    b[0x10] = grass
    if fg is not None:            # 2 blocks x 16x16 u16 item ids
        b[0x24:0x424] = struct.pack("<512H", *fg)
    b[0x1938] = left
    b[0x1939] = right
    b[0x193A] = weather
    struct.pack_into("<i", b, 0x1944, npc_idx)
    b[0x1948:0x2948] = swap32(res.earth[grass * 0x1000:(grass + 1) * 0x1000])
    b[0x2948:0x3948] = swap32(res.npc_tex[npc_idx * 0x1000:(npc_idx + 1) * 0x1000])
    b[0x3948:0x3968] = swap16(res.npc_pal[npc_idx * 0x20:(npc_idx + 1) * 0x20])
    checksum_fix(b)
    return b

if __name__ == "__main__":
    res = Resources(open("out/forest_2nd.arc", "rb").read())
    l, r, n = (int(x) for x in (sys.argv[1:4] if len(sys.argv) > 3 else (0, 0, 0)))
    open(f"out/test_island_{l}{r}_{n}.bin", "wb").write(build(res, l, r, n))
