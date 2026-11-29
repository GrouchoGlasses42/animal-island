import sys, struct
sys.path.insert(0, '.')
from gdbrsp import launch, capture_window
MGR, DRV, ISL, CTX = 0x030031d0, 0x03003120, 0x020102a0, 0x03002980

def until(g, addr, t=4):
    g.brk(addr); r = g.run_for(t); g.unbrk(addr)
    pc = g.regs()[15]
    assert pc == addr, f"did not reach {addr:#x} (pc={pc:#x}, {r})"

def ret(g, val):
    regs = g.regs(); g.set_reg(0, val); g.set_reg(15, regs[14] & ~1)

def skip_call(g, call_addr, val):  # at a 'bl' (4 bytes): skip it with r0=val
    g.set_reg(0, val); g.set_reg(15, call_addr + 4)

def session(blob, tag, times=(1, 3, 6, 10)):
    p, g = launch("out/island_prg_Eng.mb")
    g.watch(0x03001b40, 4, 2); g.run_for(5); g.cmd("z2,3001b40,4")
    g.write(ISL, blob)
    g.run_for(1)
    g.write(0x03001b50 + 0x856, b"\x01")   # GC connected
    g.write(MGR + 0x72, b"\x01")           # start session
    until(g, 0x201ae3e)                    # state-1 init: wait-for-command call
    g.write(DRV + 0x18, struct.pack("<I", 0xFFFE0101))
    skip_call(g, 0x201ae3e, 1)
    until(g, 0x201ad6c)                    # state-1 update: receive poll
    g.write(MGR + 0x70, struct.pack("<H", 0x100))
    g.write(ISL + 0x13, b"\x01"); g.write(0x0203e9a0, struct.pack("<H", 1))
    ret(g, 1)
    g.write(CTX + 0x70, b"\x03")
    t0 = 0
    for t in times:
        g.run_for(t - t0); t0 = t
        capture_window(f"out/{tag}_{t}s.png")
        print(tag, t, "pc", hex(g.regs()[15]), "mgr50", g.read(MGR + 0x50, 0x28).hex())
    return p, g

if __name__ == "__main__":
    blob = open("out/test_island_00_0.bin", "rb").read()
    p, g = session(blob, "sim2")
    p.kill()
