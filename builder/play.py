"""Boot a ROM headless, open the islander's house, and capture a few screens."""
import sys, struct
sys.path.insert(0, '.')
from hl import *
from sheet import sheet

def npc_visible(e):
    oam = e.read(0x07000000, 0x400)
    for i in range(128):
        a0, a1, a2 = struct.unpack_from("<HHH", oam, i * 8)
        if (a0 >> 8) & 3 != 2 and (a0 & 0xff) < 160 and (a2 >> 12) == 1:
            return (i, a1 & 0x1ff, a0 & 0xff)
    return None

def open_house(e):
    """Zoom in and sweep the cursor over the upper-left of the island pressing A until the islander appears."""
    e.frames(120); e.press(A); e.frames(300); e.press(A); e.frames(240)
    e.keys(UP); e.frames(40); e.keys(LEFT); e.frames(80); e.keys(0); e.frames(5)
    for row in range(14):
        for col in range(18):
            e.keys(RIGHT if row % 2 == 0 else LEFT); e.frames(5); e.keys(0); e.frames(2)
            e.press(A, 2); e.frames(25)
            if npc_visible(e):
                return True
        e.keys(DOWN); e.frames(5); e.keys(0); e.frames(2)
    return False

if __name__ == "__main__":
    rom, tag = sys.argv[1], sys.argv[2]
    e = Emu(rom)
    ok = open_house(e)
    shots = []
    for t in range(4):
        e.frames(150); p = f"out/{tag}_{t}.png"; e.shot(p); shots.append(p)
    print("islander out:", ok, npc_visible(e))
    e.close()
    sheet(shots, f"out/sheet_{tag}.png", cols=4)
