"""`list`, which AstroProc's Choose... and Guide me ask what is in a folder."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import deepskyproc  # noqa: E402,F401  (before astrocore: it finds the folder that holds it)
from astrocore import readers  # noqa: E402


def _night(folder: Path, n: int = 5) -> None:
    folder.mkdir(parents=True)
    rng = np.random.default_rng(1)
    for i in range(n):
        head = {"IMAGETYP": "Light Frame", "EXPTIME": 60.0, "DATE-OBS": f"2026-01-10T22:{i:02d}:00", "INSTRUME": "Test camera"}
        readers.write_fits(folder / f"light_{i}.fits", rng.normal(500, 10, (40, 60)).astype(np.uint16), head)


def _list(root: Path, *extra: str) -> tuple[int, list[dict], str]:
    r = subprocess.run([sys.executable, "-m", "deepskyproc", "list", "--root", str(root), "--json", *extra], cwd=TOOL,
                       capture_output=True, text=True, encoding="utf-8", timeout=300)
    return r.returncode, [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")], r.stderr


def test_list_names_the_targets_and_the_folders_that_are_passed_over(tmp_path):
    """It ended in a traceback for every library (#1585)."""
    _night(tmp_path / "M42 - Orion Nebula" / "2026-01-10")
    _night(tmp_path / "Some nebula" / "2026-01-10")
    code, events, err = _list(tmp_path)
    assert code == 0 and "Traceback" not in err, err[-2000:]
    text = json.dumps(events)
    assert "M42 - Orion Nebula" in text
    assert "passed over 1 folder" in text and "Some nebula" in text


def test_list_says_nothing_of_passed_over_folders_when_there_are_none(tmp_path):
    _night(tmp_path / "M42 - Orion Nebula" / "2026-01-10")
    code, events, err = _list(tmp_path)
    assert code == 0 and "M42 - Orion Nebula" in json.dumps(events) and "passed over" not in json.dumps(events), err[-2000:]
