"""Throwaway (#1590): what blocks on Windows."""
import ctypes, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
k = ctypes.windll.kernel32
print("error mode inherited:", hex(k.GetErrorMode()), flush=True)
tmp = Path(tempfile.mkdtemp())
exe = tmp / "AstroProc.exe"
def windows():
    u = ctypes.windll.user32; out = []
    P = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(ctypes.c_void_p(h), b, 300)
        if u.IsWindowVisible(ctypes.c_void_p(h)) and b.value: out.append(b.value)
        return True
    u.EnumWindows(P(each), None); return out
def attempt(label, mode, data):
    exe.write_bytes(data)
    k.SetErrorMode(mode)
    said = []
    def go():
        t = time.time()
        try:
            r = subprocess.run([str(exe), "--selftest"], timeout=20, capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000)
            said.append(f"ran {r.returncode}")
        except Exception as e:
            said.append(repr(e)[:160])
        said.append(f"{time.time()-t:.2f}s")
    th = threading.Thread(target=go, daemon=True); th.start(); th.join(25)
    print(f"{label}: mode {mode:#x} -> {'BLOCKED after 25 s; windows: ' + str(windows()) if th.is_alive() else said}", flush=True)
for data in (b"program 1.8.0", b"MZ" + b"\0" * 200):
    attempt(repr(data[:13]), 0x8003, data)
    attempt(repr(data[:13]), 0, data)
os._exit(0)
