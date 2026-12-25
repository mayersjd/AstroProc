"""The check on photos that stay private (#1289): it sees real changes, and prints nothing personal."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import private_check as P  # noqa: E402

cv2 = pytest.importorskip("cv2")
TARGET, NIGHT = "M 99 - Secret Garden", "2026-02-03"


def picture(blur=1.5, noise=0.002, red=1.0, seed=1):
    rng = np.random.default_rng(5)
    img = np.zeros((400, 400))
    pos = rng.uniform(12, 388, (60, 2)).astype(int)
    img[pos[:, 0], pos[:, 1]] = rng.uniform(3, 12, 60)
    img = ndimage.gaussian_filter(img, blur)
    y, x = np.mgrid[:400, :400]
    img += 0.05 + 0.3 * np.exp(-((x - 200) ** 2 + (y - 200) ** 2) / 8000)
    rgb = np.stack([red * img, img, 0.7 * img], axis=2)
    return (rgb + np.random.default_rng(seed).normal(0, noise, rgb.shape)).astype(np.float32)


def library(root: Path, stamp="20260301-1200", **kw) -> Path:
    """A library with one deep-sky run, as the tools write it."""
    run = root / "_processed" / TARGET / NIGHT / f"{NIGHT}_processed-{stamp}_v1.2.0"
    (run / "stacks" / "g").mkdir(parents=True)
    (run / "session.json").write_text(json.dumps({"tool": "deepskyproc"}))
    cv2.imwrite(str(run / "stacks" / "g" / "stack_float32.tif"), picture(**kw)[..., ::-1])
    cv2.imwrite(str(run / "stacks" / "g" / "preview.tif"), np.zeros((50, 50, 3), np.uint8))
    return root


def run(store, *args):
    return P.main([args[0], *map(str, args[1:]), "--store", str(store)])


def saved(tmp_path, name, **kw):
    library(tmp_path / name, **kw)
    assert run(tmp_path / "store", "save", name, "--results", tmp_path / name) == 0


def test_the_same_photos_again_moved_nothing(tmp_path, capsys):
    saved(tmp_path, "old")
    saved(tmp_path, "new", seed=2)                       # other noise of the same level
    assert run(tmp_path / "store", "compare", "old", "new") == 0
    assert "Nothing got worse" in capsys.readouterr().out


@pytest.mark.parametrize("change, word", [({"blur": 1.7}, "star size"), ({"noise": 0.0025}, "noise over"),
                                          ({"red": 1.05}, "red over green")])
def test_a_worse_result_is_seen(tmp_path, capsys, change, word):
    saved(tmp_path, "old")
    saved(tmp_path, "new", **change)
    assert run(tmp_path / "store", "compare", "old", "new") == 1
    assert word in capsys.readouterr().out.split("Worse, or moved")[1]


def test_a_better_result_is_not_called_worse(tmp_path):
    saved(tmp_path, "old", blur=1.7)
    saved(tmp_path, "new", blur=1.5)
    d = [P.load(tmp_path / "store", n) for n in ("old", "new")]
    rows, gone, fresh = P.changes(*d)
    size = next(r for r in rows if r["metric"] == "star_size_px")
    assert size["moved"] and not size["worse"] and (gone, fresh) == (0, 0)


def test_what_it_prints_names_nobodys_photos(tmp_path, capsys):
    saved(tmp_path, "old")
    saved(tmp_path, "new", noise=0.004)
    capsys.readouterr()
    run(tmp_path / "store", "compare", "old", "new")
    said = capsys.readouterr().out
    for secret in ("Secret", "M 99", NIGHT, "2026", str(tmp_path), "stack_float32"):
        assert secret not in said
    run(tmp_path / "store", "compare", "old", "new", "--names")
    assert "Secret" in capsys.readouterr().out


def test_the_newest_run_of_a_capture_is_measured(tmp_path):
    lib = library(tmp_path / "lib", stamp="20260301-1200", blur=2.2)
    library(lib, stamp="20260302-1200", blur=1.5)
    runs = P.newest_runs(lib)
    assert len(runs) == 1 and "20260302" in runs[0].name
    assert P.newest_runs(lib / "_processed") == runs and P.newest_runs(runs[0]) == runs
    rows = P.measure_runs(runs)
    assert [r["kind"] for r in rows] == ["stack_float32"]           # the preview isn't a result
    assert rows[0]["numbers"]["star_size_px"] == pytest.approx(2.355 * 1.5, rel=0.15)


def test_the_numbers_never_go_into_a_checkout(tmp_path, capsys):
    library(tmp_path / "lib")
    (tmp_path / "clone" / ".git").mkdir(parents=True)
    assert run(tmp_path / "clone" / "numbers", "save", "x", "--results", tmp_path / "lib") == 2
    assert not (tmp_path / "clone" / "numbers").exists() and "git checkout" in capsys.readouterr().out


def test_a_name_is_not_written_over_or_used_as_a_path(tmp_path):
    saved(tmp_path, "old")
    assert run(tmp_path / "store", "save", "old", "--results", tmp_path / "old") == 2
    assert run(tmp_path / "store", "save", "old", "--results", tmp_path / "old", "--replace") == 0
    with pytest.raises(SystemExit):
        run(tmp_path / "store", "save", "../old", "--results", tmp_path / "old")
    with pytest.raises(SystemExit):
        run(tmp_path / "store", "compare", "old", "nothing")


def test_it_runs_a_tool_first_and_measures_its_new_runs(tmp_path, monkeypatch):
    lib = library(tmp_path / "lib")
    asked = []

    def call(cmd, **kw):
        asked.append(cmd)
        library(lib, stamp="20260305-0900", blur=1.6)
        return 0
    monkeypatch.setattr(P.subprocess, "call", call)
    assert P.main(["save", "ran", "--store", str(tmp_path / "store"), "--library", str(lib), "--tool", "deepskyproc",
                   "--", "--only", "M 99"]) == 0
    assert asked[0][-2:] == ["--only", "M 99"] and "--root" in asked[0]
    assert "20260305" not in json.dumps(P.load(tmp_path / "store", "ran")["results"])       # no run stamp in the key
    monkeypatch.setattr(P.subprocess, "call", lambda *a, **k: 4)
    assert P.main(["save", "bad", "--store", str(tmp_path / "store"), "--library", str(lib), "--tool", "deepskyproc"]) == 2
