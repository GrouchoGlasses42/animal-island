import sys, struct
sys.path.insert(0, '.')
from gdbrsp import launch, capture_window
KEYS_NEW = 0x03001b50 + 0x81a
KEYS_HELD = 0x03001b50 + 0x818

def press(g, mask, at=0x201bbe4):
    """Inject a key press the next time the idle handler runs."""
    g.brk(at); g.run_for(3); g.unbrk(at)
    g.write(KEYS_NEW, struct.pack("<H", mask)); g.write(KEYS_HELD, struct.pack("<H", mask))

def session(blob, flag, tag, mask=1, times=(2, 5, 10)):
    p, g = launch("out/island_prg_Eng.mb")
    g.watch(0x03001b40, 4, 2); g.run_for(5); g.cmd("z2,3001b40,4")
    if blob: g.write(0x020102a0, blob)
    if flag: g.write(0x0203e9a0, struct.pack("<H", 1))
    g.run_for(1)
    press(g, mask)
    t0 = 0
    for t in times:
        g.run_for(t - t0); t0 = t
        capture_window(f"out/{tag}_{t}s.png")
        print(tag, t, "mgr52..58", g.read(0x030031d0 + 0x52, 7).hex())
    return p, g

if __name__ == "__main__":
    blob = bytearray(open("out/test_island_00_0.bin", "rb").read())
    for flag in (0, 1):
        p, g = session(bytes(blob), flag, f"pressA_f{flag}")
        p.kill()
