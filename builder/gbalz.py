"""GBA BIOS LZ77 (type 0x10) decompression."""
import struct, sys

def lz77_decompress(src: bytes, off: int = 0) -> bytes:
    hdr = struct.unpack_from("<I", src, off)[0]
    assert hdr & 0xFF == 0x10, f"not LZ77 ({hdr:#x})"
    size = hdr >> 8
    out = bytearray()
    s = off + 4
    while len(out) < size:
        flags = src[s]; s += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                b1, b2 = src[s], src[s + 1]; s += 2
                n = (b1 >> 4) + 3
                disp = ((b1 & 0xF) << 8 | b2) + 1
                for _ in range(n):
                    out.append(out[-disp])
            else:
                out.append(src[s]); s += 1
    return bytes(out)

if __name__ == "__main__":
    data = open(sys.argv[1], "rb").read()
    out = lz77_decompress(data, 0x168)
    open(sys.argv[2], "wb").write(out)
    print(f"{len(out):#x} bytes")
