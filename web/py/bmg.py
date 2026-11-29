"""Minimal BMG (MESGbmg1) reader for Animal Crossing string tables.

Returns a list of raw byte strings; string i spans from its offset to the next string's offset.
"""
import struct

def read_bmg(d: bytes):
    assert d[:8] == b"MESGbmg1", d[:8]
    ip = d.find(b"INF1"); dp = d.find(b"DAT1")
    n, esize = struct.unpack(">HH", d[ip + 8:ip + 12])
    dsize = struct.unpack(">I", d[dp + 4:dp + 8])[0]
    data = d[dp + 8:dp + dsize]
    offs = [struct.unpack(">I", d[ip + 16 + i * esize:ip + 20 + i * esize])[0] for i in range(n)]
    ends = offs[1:] + [len(data)]
    return [data[o:e].rstrip(b"\0") for o, e in zip(offs, ends)]
