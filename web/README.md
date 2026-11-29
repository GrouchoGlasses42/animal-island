# Animal Island web builder

This static page makes the standalone GBA ROM in the browser, from the disc image of the player.
The ROM builder is the Python code in `../builder`. [Pyodide](https://pyodide.org) runs it in a Web Worker.
The page does not send data to a server, and it does not contain game data.

## Files

- `index.html`: the page (user interface and options)
- `worker.js`: loads Pyodide 0.29.3 and fzstd 0.1.1 from jsDelivr, reads the disc with `FileReaderSync` and runs
  the builder
- `webglue.py`: gives the disc to Python as a file object, decompresses zstd with fzstd, and contains `inspect()`
  and `build()`
- `py/`, `manifest.json`: `builder/make_web.py` makes these files. They contain the modules of the builder, the
  prebuilt mod and the assembled hooks. They contain only our code.

## Hosting

You can use any static host (GitHub Pages, Netlify, a web server). The host must use HTTP or HTTPS, because
workers and `fetch` do not operate from `file://`. To use the page on your computer, do these steps:

1. Type this command:

       python3 -m http.server -d web 8000

2. Open http://localhost:8000 in your browser.

## After you change the builder

Type these commands:

    cd builder && python3 make_web.py <disc>

The script makes one native build and updates `builder/prebuilt/hooks.json`. For this step, you must have the ARM
toolchain. Then the script copies all the files into `web/py`.

The browser does not have the toolchain. Thus `build_rom.assemble()` uses the cache in `hooks.json`. For the same
reason, the mod (`builder/mod/mod.bin`) is prebuilt.

## Discs that you can use

You can use the European release of Animal Crossing (GAFP01), as `.rvz` (uncompressed or zstd), `.iso`/`.gcm` or
`.ciso`. The builder identifies the North American release (GAFE01), but it does not accept this disc. It shows a
message. The GBA programs on this disc are a different build, and all the patches are for the European build.
