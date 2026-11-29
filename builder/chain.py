import sys, struct, collections
sys.path.insert(0, '.')
from gdbrsp import launch, capture_window
from gbascreen import snapshot
ISL = 0x020102a0

def chain(blob, tag, times=(2, 5, 9)):
    p, g = launch("out/island_ldr_Eng.mb")
    g.run_for(3)
    prg = open("out/island_prg_Eng.bin", "rb").read()
    g.write(0x02000000, prg)
    g.brk(0x2019000); g.run_for(3); g.unbrk(0x2019000)   # a point in the loader's main loop (thumb)
    g.set_reg(15, 0x2018d8c)       # loader's own 'jump to received program' routine
    last = ISL + 0x3980 - 4
    g.watch(last, 4, 2); r = g.run_for(5); print("clear:", r[:30], hex(g.regs()[15]))
    g.cmd(f"z2,{last:x},4")
    if blob: g.write(ISL, blob)
    t0 = 0
    for t in times:
        g.run_for(t - t0); t0 = t
        capture_window(f"out/{tag}_{t}s.png")
        snapshot(g, f"out/{tag}_{t}s_r.png")
    return p, g

if __name__ == "__main__":
    blob = open("out/test_island_00_0.bin", "rb").read()
    p, g = chain(blob, "chain")
    vram = g.read(0x06000000, 0x18000)
    print("vram nonzero 1K blocks:", [hex(i) for i in range(0, 0x18000, 0x400) if any(vram[i:i+0x400])])
    p.kill()
