"""Python wrapper around the headless mGBA harness (headless/mgbah)."""
import os, subprocess, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
from gbascreen import png

HERE = os.path.dirname(os.path.abspath(__file__))

class Emu:
    def __init__(self, image, save=None):
        self.p = subprocess.Popen([os.path.join(HERE, "headless", "mgbah")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        extra = f" {os.path.abspath(save)}" if save else ""
        r = self.cmd(f"load {os.path.abspath(image)}{extra}")
        assert r == "OK", r
    def cmd(self, c):
        self.p.stdin.write(c + "\n"); self.p.stdin.flush()
        return self.p.stdout.readline().strip()
    def frames(self, n): return self.cmd(f"frames {n}")
    def until(self, addr, maxf=600): return self.cmd(f"until {addr:x} {maxf}")
    def read(self, addr, n): return bytes.fromhex(self.cmd(f"read {addr:x} {n:x}"))
    def u16(self, a): return struct.unpack("<H", self.read(a, 2))[0]
    def u32(self, a): return struct.unpack("<I", self.read(a, 4))[0]
    def write(self, addr, data):
        for k in range(0, len(data), 0x4000):
            assert self.cmd(f"write {addr + k:x} {data[k:k + 0x4000].hex()}") == "OK"
    def untilchange(self, addr, n=2, maxf=600): return self.cmd(f"untilchange {addr:x} {n:x} {maxf}")
    def write16(self, addr, *vals): return self.cmd(f"write16 {addr:x} " + "".join(f"{v:04x}" for v in vals))
    def keys(self, m): return self.cmd(f"keys {m:x}")
    def reg(self, n, v=None):
        return self.cmd(f"reg {n} {v:x}") if v is not None else int(self.cmd(f"reg {n}"), 16)
    def shot(self, path):
        raw = path + ".rgb"
        self.cmd(f"shot {raw}")
        d = open(raw, "rb").read(); os.remove(raw)
        png(path, 240, 160, [d[y * 720:(y + 1) * 720] for y in range(160)])
    def press(self, m, hold=3):
        self.keys(m); self.frames(hold); self.keys(0)
    def close(self):
        self.cmd("quit"); self.p.wait()

A, B, SELECT, START, RIGHT, LEFT, UP, DOWN, R, L = (1 << i for i in range(10))
