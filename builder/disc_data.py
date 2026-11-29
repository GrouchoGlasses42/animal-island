"""Pull the island-related data tables out of one language's TGC."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from extract_island import yaz0_decompress, rel_sections, map_symbols, rel_section_index
from rarc import read_rarc
from bmg import read_bmg

ISLANDER_NPC_IDX = [218, 224, 217, 219, 231, 228, 225, 223, 216, 226, 220, 222, 221, 233, 229, 227, 230, 234]  # GBA order

def rel_symbols(tgc, rel_name, map_name, names):
    rel = yaz0_decompress(tgc.read_file(rel_name))
    mp = tgc.read_file(map_name).decode("latin-1")
    secs, sidx = rel_sections(rel), rel_section_index(rel, mp)
    out = {}
    for k, (sec, off, size) in map_symbols(mp, set(names)).items():
        base = secs[sidx[sec]][0]
        out[k] = rel[base + off:base + off + size]
    return out

class DiscData:
    def __init__(self, tgc):
        self.tgc = tgc
        a = rel_symbols(tgc, "foresta.rel.szs", "foresta.map", ["npc_looks_table", "aBTD_island_ldr", "aBTD_island_prg",
                                                                 "aNNW_client_ldr", "aNNW_client_prg"])
        self.nnw_ldr, self.nnw_prg = a["aNNW_client_ldr"], a["aNNW_client_prg"]   # the Able Sisters' pattern editor
        d = rel_symbols(tgc, "forestd.rel.szs", "forestd.map", ["npc_def_list", "npc_grow_list"])
        self.ldr, self.prg = a["aBTD_island_ldr"], a["aBTD_island_prg"]
        self.looks, self.defs, self.grow = a["npc_looks_table"], d["npc_def_list"], d["npc_grow_list"]
        arc1 = read_rarc(tgc.read_file("forest_1st.arc"))
        arc2 = read_rarc(tgc.read_file("forest_2nd.arc"))
        self.strings = read_bmg(read_rarc(tgc.read_file("forest_1st_script.arc"))["data/string.bin"])
        self.earth = arc2["data/d_bg_island_sch.bin"]
        self.npc_tex = arc2["data/d_obj_npc_stock_sch.bin"]
        self.npc_pal = arc2["data/d_obj_npc_stock_scl.bin"]
        self.npc_names = arc2["data/npc_name_str_table.bin"]
        fg = arc1["data/fgdata.bin"]
        self.fg = {struct.unpack(">H", fg[i:i + 2])[0]: struct.unpack(">256H", fg[i + 2:i + 514]) for i in range(0, len(fg), 0x206)}

    def npc_default(self, idx):
        cloth, cp, umb = struct.unpack(">HHb", self.defs[idx * 6:idx * 6 + 5])
        return dict(npc_id=0xE000 | idx, looks=self.looks[idx], cloth=cloth, umbrella=umb,
                    catchphrase=self.strings[cp], grow=self.grow[idx])
