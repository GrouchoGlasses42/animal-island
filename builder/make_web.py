"""Package the ROM builder for the web page (../web): Python modules, the prebuilt mod and hooks, a manifest.

    python3 make_web.py <disc>

The disc is only used to refresh prebuilt/hooks.json (one native build); nothing from it is copied.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "..", "web")
MODULES = ["make_rom.py", "build_rom.py", "island_gen.py", "disc_data.py", "rvz.py", "extract_island.py", "rarc.py",
           "bmg.py", "gbalz.py", "sigs.py", "mod/icons.py", "mod/mod.bin", "mod/mod.syms", "prebuilt/hooks.json"]


def main():
    disc = sys.argv[1]
    sys.path.insert(0, HERE)
    import build_rom, make_rom
    if not build_rom.have_toolchain():
        sys.exit("needs the ARM toolchain (arm-none-eabi-*) to refresh the prebuilt hooks")
    if os.path.exists(build_rom.PREBUILT_HOOKS):
        os.remove(build_rom.PREBUILT_HOOKS)                     # keep only what the current code assembles
    make_rom.make(disc)
    out = os.path.join(WEB, "py")
    shutil.rmtree(out, ignore_errors=True)
    for m in MODULES:
        os.makedirs(os.path.dirname(os.path.join(out, m)), exist_ok=True)
        shutil.copy(os.path.join(HERE, m), os.path.join(out, m))
    files = ["py/" + m for m in MODULES] + ["webglue.py"]
    json.dump(files, open(os.path.join(WEB, "manifest.json"), "w"), indent=1)
    size = sum(os.path.getsize(os.path.join(WEB, f)) for f in files)
    print(f"web/py: {len(files)} files, {size // 1024} KB")


if __name__ == "__main__":
    main()
