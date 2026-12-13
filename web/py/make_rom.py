"""End-to-end: disc image -> island -> standalone GBA ROM.

usage: python3 make_rom.py <disc.rvz|iso> <out.gba> [--lang Eng] [--seed N] [--left 0] [--right 0] [--islander 0]
                           [--grass 0] [--weather 0] [--inventory rod,axe,...] [--ground-items ...] [--island-name Island] [--town-name Town]
"""
import argparse, os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
from rvz import open_image, GCDisc, TGC
from disc_data import DiscData
from island_gen import generate, islander_names, setup_blob, ITEMS
from build_rom import build

def seed_choices(seed):
    """Deterministic island choices for a seed (layout = seed % 16, so seeds 0-15 cover every layout)."""
    rng = random.Random(seed)
    return dict(left=seed % 16 // 4, right=seed % 4, islander=rng.randrange(18), grass=rng.randrange(3),
                weather=0, town_id=rng.randrange(0x3000, 0x3100))


def open_disc(path):
    return GCDisc(open_image(path))


DEFAULTS = dict(lang="Eng", seed=0, left=None, right=None, islander=None, grass=None, weather=None,
                inventory="rod,axe,net,shovel,golden_rod,golden_axe,golden_net,golden_shovel,apple,cherry,pear,peach,orange,coconut",
                bury="coconut,apple,orange,peach,pear,cherry", ground_items="", day_minutes=1440, golden_price=10000,
                fruit_price=500, start_bells=1000, island_name="Island", town_name="Town",
                fly_wait=180, fly_random=180, fly_fast=False, rain=20)        # (the original game's growth and flying objects)


def make(disc, **opts):
    """Build a ROM. `disc`: a path or a binary file object (RVZ, CISO, ISO/GCM). Returns (rom bytes, info dict)."""
    o = dict(DEFAULTS)
    unknown = set(opts) - set(o)
    if unknown:
        raise TypeError(f"unknown options {sorted(unknown)}")
    o.update(opts)
    g = open_disc(disc)
    if g.game_id != "GAFP01":
        raise ValueError(f"this is {g.game_id} ({g.title}); only the European Animal Crossing (GAFP01) is supported")
    dd = DiscData(TGC(g, f"tgc/forest_{o['lang']}_Final_PAL50.tgc"))
    s = seed_choices(o["seed"])
    pick = lambda k: o[k] if o[k] is not None else s[k]
    left, right, islander = pick("left"), pick("right"), pick("islander")
    isl = generate(dd, left, right, islander, pick("grass"), pick("weather"),
                   o["island_name"], o["town_name"], town_id=s["town_id"], rng=random.Random(o["seed"]),
                   extra_items=[x for x in o["ground_items"].split(",") if x])
    inv = [ITEMS[x] for x in o["inventory"].split(",") if x]
    bury = [ITEMS[x] for x in o["bury"].split(",") if x]
    rom = build(dd.ldr, dd.prg, isl, inv, o["day_minutes"], bury, o["golden_price"], o["fruit_price"], o["start_bells"],
                setup=setup_blob(dd), defaults=(left, right, islander), nnw=(dd.nnw_ldr, dd.nnw_prg),
                fly=dict(wait=o["fly_wait"], random=o["fly_random"], fast=o["fly_fast"]), rain=o["rain"])
    return rom, dict(left=left, right=right, islander=islander, islander_name=islander_names(dd)[islander])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("disc"); ap.add_argument("out")
    ap.add_argument("--lang", default=DEFAULTS["lang"])
    ap.add_argument("--seed", type=int, default=0, help="picks layout, islander, grass and town id")
    for k in ("left", "right", "islander", "grass", "weather"):
        ap.add_argument("--" + k, type=int, default=None, help="overrides the seed's choice")
    ap.add_argument("--inventory", default=DEFAULTS["inventory"], help="items in the B-button inventory (unlimited): " + ",".join(ITEMS))
    ap.add_argument("--bury", default=DEFAULTS["bury"],
                    help="fruit in the inventory's Bury tab (plants its tree); spare finds are added in game")
    ap.add_argument("--ground-items", default="", help="items dropped in front of the islander's house")
    ap.add_argument("--day-minutes", type=float, default=DEFAULTS["day_minutes"],
                    help="minutes of play per tree growth step (7 steps from sapling to fruit); 1440 or more = one step "
                         "each day of the game's clock, like the GameCube game")
    ap.add_argument("--fly-wait", type=float, default=DEFAULTS["fly_wait"],
                    help="seconds before the next flying object, after the previous one has gone (original, default: 180; page Fast/Standard/Slow: 5)")
    ap.add_argument("--fly-random", type=float, default=DEFAULTS["fly_random"],
                    help="up to this many seconds more, at random (original, default: 180; Fast/Standard/Slow: 0)")
    ap.add_argument("--fly-fast", action=argparse.BooleanOptionalAction, default=DEFAULTS["fly_fast"],
                    help="flying objects cross 3x faster and are easier to catch (default: off, as in the original)")
    ap.add_argument("--rain", type=int, default=DEFAULTS["rain"],
                    help="percent of 6-hour periods with rain, chosen when the island loads (default: 20; 0 = never)")
    ap.add_argument("--golden-price", type=int, default=DEFAULTS["golden_price"], help="Bells to unlock each golden tool")
    ap.add_argument("--fruit-price", type=int, default=DEFAULTS["fruit_price"], help="Bells per fruit taken from the inventory")
    ap.add_argument("--start-bells", type=int, default=DEFAULTS["start_bells"], help="Bells in a new game")
    ap.add_argument("--island-name", default=DEFAULTS["island_name"]); ap.add_argument("--town-name", default=DEFAULTS["town_name"])
    a = vars(ap.parse_args())
    disc, out = a.pop("disc"), a.pop("out")
    rom, info = make(disc, **a)
    open(out, "wb").write(rom)
    print(f"{out}: layout {info['left']}/{info['right']}, islander {info['islander_name']}, inventory: {a['inventory'] or 'empty'}")

if __name__ == "__main__":
    main()
