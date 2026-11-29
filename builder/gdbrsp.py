"""Tiny GDB Remote Serial Protocol client for driving mGBA's GDB stub (mGBA -g)."""
import socket
import struct
import time


class GDB:
    def __init__(self, host="127.0.0.1", port=2345, timeout=10):
        deadline = time.time() + timeout
        while True:
            try:
                self.s = socket.create_connection((host, port), timeout=5)
                break
            except OSError:
                if time.time() > deadline:
                    raise
                time.sleep(0.2)
        self.s.settimeout(30)
        self.buf = b""

    def _recv_packet(self):
        while True:
            i = self.buf.find(b"$")
            j = self.buf.find(b"#", i + 1) if i >= 0 else -1
            if i >= 0 and j >= 0 and len(self.buf) >= j + 3:
                body = self.buf[i + 1:j]
                self.buf = self.buf[j + 3:]
                self.s.sendall(b"+")
                return body.decode("latin-1")
            chunk = self.s.recv(65536)
            if not chunk:
                raise ConnectionError("gdb stub closed")
            self.buf += chunk

    def cmd(self, body: str, expect_reply=True):
        csum = sum(body.encode()) & 0xFF
        self.s.sendall(f"${body}#{csum:02x}".encode())
        return self._recv_packet() if expect_reply else None

    def read(self, addr, size):
        out = bytearray()
        while size:
            n = min(size, 0x100)
            r = self.cmd(f"m{addr:x},{n:x}")
            if r.startswith("E"):
                raise IOError(f"read {addr:#x}: {r}")
            out += bytes.fromhex(r)
            addr += n
            size -= n
        return bytes(out)

    def write(self, addr, data: bytes):
        for k in range(0, len(data), 0x200):
            part = data[k:k + 0x200]
            r = self.cmd(f"M{addr + k:x},{len(part):x}:{part.hex()}")
            assert r == "OK", r

    def u32(self, addr):
        return struct.unpack("<I", self.read(addr, 4))[0]

    def regs(self):
        for _ in range(5):
            raw = self.cmd("g")
            try:
                r = bytes.fromhex(raw)
                break
            except ValueError:
                continue
        return list(struct.unpack_from("<16I", r))

    def set_reg(self, n, v):
        return self.cmd(f"P{n:x}={struct.pack('<I', v).hex()}")

    def brk(self, addr, kind=2):
        return self.cmd(f"Z0,{addr:x},{kind}")

    def unbrk(self, addr, kind=2):
        return self.cmd(f"z0,{addr:x},{kind}")

    def watch(self, addr, size=4, typ=2):  # typ 2=write,3=read,4=access
        return self.cmd(f"Z{typ},{addr:x},{size:x}")

    def cont(self, timeout=None):
        self.s.sendall(b"$c#63")
        old = self.s.gettimeout()
        self.s.settimeout(timeout)
        try:
            return self._recv_packet()
        except socket.timeout:
            return None
        finally:
            self.s.settimeout(old)

    def interrupt(self):
        self.s.sendall(b"\x03")
        return self._recv_packet()

    def run_for(self, seconds):
        r = self.cont(timeout=seconds)
        if r is None:
            r = self.interrupt()
        return r


import subprocess


def launch(image_path, port=2345):
    """Start mGBA with its GDB stub on `image_path` and return (process, GDB)."""
    subprocess.run(["pkill", "-f", "mGBA.app/Contents/MacOS/mGBA"], check=False)
    time.sleep(0.5)
    p = subprocess.Popen(["/Applications/mGBA.app/Contents/MacOS/mGBA", "-g", image_path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    g = GDB(port=port)
    g.cmd("?")
    return p, g


def capture_window(path):
    """Screenshot the mGBA game window (macOS): the largest on-screen window owned by mGBA."""
    script = ('import CoreGraphics; let l = CGWindowListCopyWindowInfo([.optionAll], kCGNullWindowID) as! [[String: Any]]; '
              'var best = 0; var area = 0.0; for w in l { if let o = w["kCGWindowOwnerName"] as? String, o.contains("mGBA"), '
              'let b = w["kCGWindowBounds"] as? [String: Double], let n = w["kCGWindowNumber"] as? Int { let a = b["Width"]! * b["Height"]!; '
              'if a > area { area = a; best = n } } }; print(best)')
    for _ in range(10):
        wid = subprocess.run(["swift", "-e", script], capture_output=True, text=True).stdout.strip()
        if wid and wid != "0":
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("mGBA window not found")
    subprocess.run(["screencapture", "-x", "-o", f"-l{wid}", path], check=True)
