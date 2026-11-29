"""Bridge between the web worker (worker.js) and the ROM builder (make_rom.py), run inside Pyodide.

The worker provides two synchronous JS functions:
    readDisc(offset, size) -> Uint8Array    bytes of the player's disc image
    zstdDecompress(Uint8Array) -> Uint8Array
"""
import io
import json

import js
from pyodide.ffi import to_js

import rvz
import make_rom

rvz.ZSTD = lambda data: js.zstdDecompress(to_js(data)).to_bytes()


class DiscFile(io.RawIOBase):
    """The disc image as a read-only binary file (each read is a slice of the browser's File)."""

    def __init__(self, size):
        self.size, self.pos = size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = max(0, min(n, self.size - self.pos))
        if n == 0:
            return b""
        data = js.readDisc(self.pos, n).to_bytes()
        self.pos += len(data)
        return data


def inspect(size):
    """Quick look at the disc: its id and title."""
    try:
        g = make_rom.open_disc(DiscFile(size))
    except Exception as e:  # not a disc image we can read
        return json.dumps({"ok": False, "error": str(e) or type(e).__name__})
    return json.dumps({"ok": True, "id": g.game_id, "title": g.title, "supported": g.game_id == "GAFP01"})


def build(size, options_json):
    """Build the ROM; returns the ROM bytes (as a JS Uint8Array) and a JSON info string."""
    opts = json.loads(options_json)
    rom, info = make_rom.make(DiscFile(size), **opts)
    return to_js(rom), json.dumps(info)
