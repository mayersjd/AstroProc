"""Worker processes that are spawned (always on Windows) read FITS frames like the main process (#91).

A spawned worker imports only astrocore, not the tool that ran astrocore.readers.install(), so the
reader registry starts empty there. astrocore.workers.pool runs the noted reader set-ups again in
every worker. These checks force the 'spawn' start method in a child Python, so Linux and macOS
catch the Windows behaviour too.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]          # the folder that holds the astrocore package

CHILD = r'''
import json, multiprocessing, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, sys.argv[1])
from astrocore import frames as F, inventory as I, readers as R, workers as W


class Rep:
    def progress(self, *a, **k):
        pass


def main():
    multiprocessing.set_start_method("spawn", force=True)
    R.install()
    out = Path(sys.argv[2])
    rng = np.random.default_rng(3)
    files = []
    for i in range(3):
        p = out / f"Light_{i:03d}.fits"
        img = rng.normal(1000, 20, (64, 96)).clip(0, 65535)
        R.write_fits(p, img, {"EXPTIME": 60.0, "DATE-OBS": f"2026-01-15T22:0{i}:00", "BAYERPAT": "RGGB",
                              "IMAGETYP": "Light Frame", "INSTRUME": "Test camera"})
        files.append((p, ""))
    got = {"installers": [f.__module__ + "." + f.__name__ for f in getattr(F, "installers", tuple)()]}
    res = I.measure_all(files, F.process_file, (5.0, 0.85, 12, "telescope"), 2, Rep())
    got["inventory"] = [{"cls": d["auto_class"], "width": d["width"], "exposure_s": d["exposure_s"]}
                        for d, _small in res]
    with W.pool(max_workers=1) as pool:
        got["pool_read"] = list(pool.submit(F.read_mosaic, files[0][0]).result()[0].shape)
    print("RESULT " + json.dumps(got))


if __name__ == "__main__":
    main()
'''


def _run_child(tmp_path):
    script = tmp_path / "spawn_child.py"
    script.write_text(CHILD, encoding="utf-8")
    p = subprocess.run([sys.executable, str(script), str(HERE), str(tmp_path)],
                       capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    line = next(ln for ln in p.stdout.splitlines() if ln.startswith("RESULT "))
    return json.loads(line[len("RESULT "):]), p.stderr


def test_spawned_inventory_workers_read_fits(tmp_path):
    got, err = _run_child(tmp_path)
    assert all(r["cls"] != "error" for r in got["inventory"]), got
    assert all(r["width"] == 96 and r["exposure_s"] == 60.0 for r in got["inventory"]), got
    assert got["pool_read"] == [64, 96]
    assert "File format not recognized" not in err        # FITS never reached the raw EXIF reader
    assert got["installers"] == ["astrocore.readers.install"]


POLITE = r'''
import json, os, sys

sys.path.insert(0, sys.argv[1])
from astrocore import workers as W


def state(_):
    import cv2
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = (ctypes.c_void_p,)
        low = k.GetPriorityClass(k.GetCurrentProcess()) == 0x4000
    else:
        low = os.nice(0) >= 5
    return low, cv2.getNumThreads(), os.environ.get("OPENBLAS_NUM_THREADS")


if __name__ == "__main__":
    os.environ.pop("OPENBLAS_NUM_THREADS", None)
    with W.pool(max_workers=2, start="spawn", threads=W.THREADS) as pool:
        got = list(pool.map(state, range(4)))
    with W.pool(max_workers=1, start="spawn") as pool:
        plain = pool.submit(state, 0).result()
    print("RESULT " + json.dumps({"got": got, "plain": plain, "main": os.environ.get("OPENBLAS_NUM_THREADS")}))
'''


def test_workers_step_back_and_share_the_processor(tmp_path):
    """Workers run below normal priority. With `threads`, OpenCV gets that many and numpy's maths library one, and
    the main process's environment, which ASTAP and other programs inherit, stays as it was."""
    script = tmp_path / "polite_child.py"
    script.write_text(POLITE, encoding="utf-8")
    p = subprocess.run([sys.executable, str(script), str(HERE)], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    r = json.loads(next(ln for ln in p.stdout.splitlines() if ln.startswith("RESULT "))[7:])
    assert all(g == [True, 2, "1"] for g in r["got"]) and r["plain"][0] and r["plain"][2] is None and r["main"] is None
