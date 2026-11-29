"""Simulate the GameCube side of the island transfer via the GDB stub (for exploration)."""
import sys, struct
sys.path.insert(0, '.')
from gdbrsp import launch
from gbascreen import snapshot

MGR, DRV, ISL = 0x030031d0, 0x03003120, 0x020102a0

def run(image, island_blob, tag, shots=6, step=1.5):
    p, g = launch(image)
    g.run_for(2)
    g.write(ISL, island_blob)
    g.write(MGR + 0x72, b"\x01")           # GC asks to start a session
    g.brk(0x201ae3e)                        # 'wait for GC command' call in state-1 init
    r = g.run_for(3); regs = g.regs()
    print("hit", hex(regs[15]))
    g.unbrk(0x201ae3e)
    g.write(DRV + 0x18, struct.pack("<I", 0xFFFE0101))
    g.set_reg(0, 1); g.set_reg(15, 0x201ae42)   # pretend the command arrived
    g.brk(0x201ad6c)                        # receive poll
    r = g.run_for(3); regs = g.regs(); print("poll", hex(regs[15]))
    g.unbrk(0x201ad6c)
    g.write(DRV + 0x25, b"\x01")            # driver: transfer complete, checksum ok
    g.write(DRV + 0x29, b"\x00")
    for t in range(shots):
        g.run_for(step)
        m = g.read(MGR, 0x80)
        print(t, "pc", hex(g.regs()[15]), "st53", m[0x53], "st58", m[0x58], "60", m[0x60], "ctx70", g.read(0x03002980 + 0x70, 1)[0],
              "dispcnt", hex(snapshot(g, f"out/{tag}_{t}.png")))
    return p, g

if __name__ == "__main__":
    p, g = run("out/island_prg_Eng.mb", bytes(0x3980), "sim0")
    p.kill()
