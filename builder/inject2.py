import sys
sys.path.insert(0, '.')
from gdbrsp import launch, capture_window
ISL = 0x020102a0

def boot_with_island(image, blob, tag, times=(2, 5, 9)):
    p, g = launch(image)
    last = ISL + 0x3980 - 4
    g.watch(last, 4, 2)
    r = g.run_for(5); print("clear done:", r, hex(g.regs()[15]))
    g.cmd(f"z2,{last:x},4")
    g.write(ISL, blob)
    t0 = 0
    for t in times:
        g.run_for(t - t0); t0 = t
        capture_window(f"out/{tag}_{t}s.png")
    print("buffer intact:", g.read(ISL + 0x1938, 2).hex(), g.read(ISL + 0x1948, 8).hex())
    return p, g

if __name__ == "__main__":
    blob = open(sys.argv[1], "rb").read()
    p, g = boot_with_island("out/island_prg_Eng.mb", blob, sys.argv[2])
    p.kill()
