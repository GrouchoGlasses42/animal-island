"""Boot the island program in mGBA with an island blob injected before the game reads it."""
import sys, struct
sys.path.insert(0, '.')
from gdbrsp import launch
from gbascreen import snapshot
from gdbrsp import capture_window

ISL = 0x020102a0

def boot_with_island(image, blob, tag, shots=(2, 4, 8), keys=None):
    p, g = launch(image)
    g.watch(0x03001b40, 4, 2)
    g.run_for(5)
    g.cmd("z2,3001b40,4")
    g.write(ISL, blob)
    t0 = 0
    for t in shots:
        g.run_for(t - t0); t0 = t
        capture_window(f"out/{tag}_{t}s.png")
    return p, g

if __name__ == "__main__":
    blob = bytearray(0x3980)
    blob[0x1938] = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    blob[0x1939] = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    p, g = boot_with_island("out/island_prg_Eng.mb", bytes(blob), "isl_min")
    p.kill()
