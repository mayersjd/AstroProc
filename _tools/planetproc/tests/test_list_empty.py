"""`list` says why it found nothing, as `scan` does (#121): on a library with no planet folder it printed only its
first line and exited 1, which looked like a crash."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _list(root: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "planetproc", "list", "--root", str(root), *extra],
                          cwd=HERE.parent, capture_output=True, text=True, encoding="utf-8")


def test_list_on_an_empty_library_says_what_it_looks_for(tmp_path):
    r = _list(tmp_path)
    assert r.returncode == 1
    out = r.stdout + r.stderr
    assert "no planetary captures found" in out and "Jupiter" in out, out


def test_list_says_what_it_wants_when_neither_folder_nor_file_names_a_planet(tmp_path):
    (tmp_path / "Imaging" / "2026-01-10").mkdir(parents=True)
    (tmp_path / "Imaging" / "2026-01-10" / "capture_0300.ser").write_bytes(b"\0" * 64)
    r = _list(tmp_path)
    assert r.returncode == 1 and "folders or files named after a planet" in r.stdout + r.stderr


def test_list_finds_a_planet_named_only_in_the_file_name(tmp_path):
    """#132: `Imaging/2026-01-10/Jupiter_0300.ser` gave "Found 0 captures"."""
    import numpy as np
    sys.path.insert(0, str(HERE.parents[1] / "astrocore"))
    from astrocore.lucky.sources import write_ser
    night = tmp_path / "Imaging" / "2026-01-10"
    night.mkdir(parents=True)
    write_ser(night / "Jupiter_0300.ser", np.full((10, 24, 32), 1000, np.uint16))
    r = _list(tmp_path, "--json")
    ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    items = next(e for e in ev if e["event"] == "items")["items"]
    assert r.returncode == 0 and any("Jupiter_0300" in json.dumps(i) for i in items), r.stdout + r.stderr


def test_list_json_warns_then_gives_an_empty_list(tmp_path):
    r = _list(tmp_path, "--json")
    assert r.returncode == 1
    ev = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    kinds = [e["event"] for e in ev]
    warn = [e for e in ev if e["event"] == "message" and e.get("level") == "warning"]
    assert warn and "no planetary captures found" in warn[0]["message"], ev
    assert kinds.index("message") < kinds.index("items") and next(e for e in ev if e["event"] == "items")["items"] == []
    assert ev[-1]["event"] == "run_done" and ev[-1]["status"] == "nothing"
