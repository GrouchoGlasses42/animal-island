"""Locate per-language patch points in the island loader by Thumb instruction signatures."""
import struct

BASE = 0x02018000

def hw(*h):
    return b"".join(struct.pack("<H", x) for x in h)

def find_all(d, sig):
    out, i = [], d.find(sig)
    while i >= 0:
        out.append(i); i = d.find(sig, i + 1)
    return out

def thumb_ldr_lit(d, off):
    """Value loaded by a 'ldr rX, [pc, #imm]' Thumb instruction at offset `off`."""
    ins = struct.unpack_from("<H", d, off)[0]
    assert ins & 0xF800 == 0x4800, hex(ins)
    return struct.unpack_from("<I", d, ((off + 4) & ~3) + (ins & 0xFF) * 4)[0]

def loader_points(d):
    """Return the loader's state variable, state-0 handler and common epilogue addresses."""
    # dispatcher: bl ...; ldr r0,=state_base; ldr r1,=state_off; adds r0,r0,r1; ldrb r0,[r0]; lsls; asrs; cmp r0,#7; bls
    sig = hw(0x4807, 0x4907, 0x1840, 0x7800, 0x0600, 0x1600, 0x2807, 0xD900)
    hits = find_all(d, sig)
    assert len(hits) == 1, hits
    h = hits[0]
    state_var = thumb_ldr_lit(d, h) + thumb_ldr_lit(d, h + 2)
    # ... e0ef(b default); lsls r0,#2; ldr r1,=table; adds; ldr r0,[r0]; mov pc,r0
    tbl_off = h + 0x10 + 2 + 2          # after 'b.n default' and 'lsls'
    table = thumb_ldr_lit(d, tbl_off)
    entries = [struct.unpack_from("<I", d, table - BASE + 4 * k)[0] for k in range(8)]
    state0 = entries[0]
    # epilogue: the target of the default branch ('b.n' at h+0x10) is the default case;
    # every case ends with a branch to the shared epilogue 'pop {r4,r5,r6}; pop {r0}; bx r0'
    epi_sig = hw(0xBC70, 0xBC01, 0x4700)
    epis = [BASE + x for x in find_all(d, epi_sig) if BASE + x > state0]
    return dict(state_var=state_var, state0=state0, epilogue=min(epis), table=table, entries=entries)
