"""`deepskyproc refinish`: an earlier run's pictures made again with its own settings and a few changes."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deepskyproc import cli  # noqa: E402  (before astrocore: it finds the folder that holds it)
from deepskyproc.config import DEFAULTS  # noqa: E402
from astrocore import refinish, render, sessions  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore import layout  # noqa: E402

SIZE = (240, 360)


def stack(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = SIZE
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = 0.02 + (0.05 * np.exp(-((xx - 180) ** 2 + (yy - 120) ** 2) / 3000))[..., None] * [1, .4, .5]
    for _ in range(50):
        x, y, peak = rng.uniform(12, w - 12), rng.uniform(12, h - 12), 0.03 * 10 ** rng.uniform(0, 1.5)
        img += (peak * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 6))[..., None] * [rng.uniform(.5, 1.5), 1, rng.uniform(.5, 1.5)]
    return (img + rng.normal(0, 0.001, img.shape)).astype(np.float32)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """A run with settings of its own, of a target photographed with two lenses, and a newer stack of the same target."""
    top = tmp_path_factory.mktemp("lib") / "_processed" / "M99 - Test"
    settings = copy.deepcopy(DEFAULTS)
    settings["finish"].update(looks=["natural"], chart=False, colour="matrix", crop="none", saturation=1.4)
    settings["platesolve"]["enabled"] = False
    settings["general"]["workers"] = 3
    folders = [top / f"combined_processed-20260101-{t}_v1.0.0" for t in ("1200", "1300")]
    for i, folder in enumerate(folders):
        for k, lens in enumerate(("50mm", "300mm")):
            (folder / lens).mkdir(parents=True)
            render.write_float(folder / lens / "combined_float32.tif", stack(10 * i + k))
        (folder / "integrate.json").write_text(json.dumps({"nights": ["2026-01-01"]}))
    comb = sessions.Combined(target=top.parents[1] / "M99 - Test", object="M99 - Test", sessions=[], out=folders[0],
                             base=top / "combined")
    sessions.write_session_info(comb, "deepskyproc", "1.0.0", {}, ["integrate", "finish"], settings=refinish.recorded(settings, DEFAULTS))
    cli.stage_finish(comb, folders[0], {"library": top.parents[1]}, settings, Reporter("deepskyproc"))
    return folders[0]


def new_run(run, *argv) -> Path:
    before = set(run.parent.iterdir())
    assert cli.main(["refinish", *argv]) == 0
    (made,) = set(run.parent.iterdir()) - before
    return made


def pixels(folder) -> np.ndarray:
    return render.read_float(layout.at(folder, "finish/natural.tif"))


def test_with_nothing_changed_the_pictures_are_the_same(run):
    """From the stack that this run was finished from, not the target's newest, and with its settings, not the defaults."""
    kept = {p: p.read_bytes() for p in run.rglob("*") if p.is_file()}
    out = new_run(run, "--run", str(run))
    for lens in ("50mm", "300mm"):
        assert np.array_equal(pixels(out / lens), pixels(run / lens))
        assert layout.at(out / lens, "finish/adjust.npz").is_file()
    assert {p: p.read_bytes() for p in run.rglob("*") if p.is_file()} == kept, "the earlier run stays as it is"
    info, first = (json.loads((d / "session.json").read_text()) for d in (out, run))
    assert info["reused"] == {"integrate": str(run.resolve())} and info["stages_run"] == ["finish"]
    assert info["settings"] == first["settings"] and "workers" not in info["settings"].get("general", {})
    assert {k: info[k] for k in ("object", "source", "name", "date", "nights")} == {k: first[k] for k in ("object", "source", "name", "date", "nights")}


def test_changes_come_on_top_and_one_picture_can_be_made_alone(run):
    out = new_run(run, "--run", str(run / "300mm" / "finished"), "--set", "finish.saturation=0.6", "--set", 'finish.looks=["natural","eye"]')
    assert not (out / "50mm").exists() and layout.at(out / "300mm", "finish/eye.tif").is_file()
    a, b = (np.ptp(pixels(d / "300mm"), axis=2).mean() for d in (run, out))
    assert b < 0.7 * a, "less colour"
    again = new_run(run, "--run", str(out))
    assert np.array_equal(pixels(again / "300mm"), pixels(out / "300mm")), "a run made by it can be finished again too"


def test_a_preset_can_be_put_on_a_run(run):
    out = new_run(run, "--run", str(run / "50mm" / "finished"), "--preset", "stars-white")
    assert json.loads((out / "session.json").read_text())["settings"]["finish"]["star_colour"] == "white"


def test_a_setting_of_an_earlier_stage_is_named_and_left_out(run, capsys):
    out = new_run(run, "--run", str(run / "50mm" / "finished"), "--set", "stack.min_frames=3", "--set", "finish.saturation=1.2")
    said, kept = capsys.readouterr(), json.loads((out / "session.json").read_text())["settings"]
    assert "not used: stack.min_frames=3" in said.out + said.err and "run --from stack" in said.out + said.err
    assert "stack" not in kept and kept["finish"]["saturation"] == 1.2


def test_what_isn_t_a_run_is_refused(run, tmp_path, capsys):
    before = set(run.parent.iterdir())
    old = tmp_path / "old_processed-20250101-1200_v1.0.0"
    old.mkdir()
    (old / "session.json").write_text(json.dumps({"tool": "deepskyproc", "object": "M1"}))
    other = tmp_path / "other"
    other.mkdir()
    (other / "session.json").write_text(json.dumps({"tool": "cometproc"}))
    for folder, said in ((tmp_path / "nothing", "no run of deepskyproc"), (old, "doesn't say which settings"), (other, "a run of cometproc"),
                         (run / "85mm" / "finished", "not a folder of finished pictures")):
        assert cli.main(["refinish", "--run", str(folder)]) == 2
        assert said in capsys.readouterr().err
    assert set(run.parent.iterdir()) == before
