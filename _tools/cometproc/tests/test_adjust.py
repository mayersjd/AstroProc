"""The half-size copy that a finished comet keeps, and the looks drawn from it, against the full-size finish."""
import copy

import numpy as np

from cometproc import adjust, science
from cometproc import finish as F
from cometproc.config import DEFAULTS
from astrocore import frames, keep
from astrocore.render import read_float, write_float

from .test_finish_memory import _night, _Quiet
from astrocore import layout

LOOKS = ("composite", "comet", "hdr")


def _finish(out, sdir, **options):
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False, annotate=False, structure=[], **options)
    assert F.run_finish(out, sdir, settings, _Quiet())["status"] == "ok"
    return settings["finish"], {k: frames.block_mean(read_float(layout.at(out, f"finish/{k}.tif")), 2) / 65535 * 255
                                for k in LOOKS}


def _drawn(sdir, h, w):
    """A round coma in the comet stack, 200 round stars in the star stack, and the mask that covers them."""
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = np.zeros((h, w), np.float32)
    for x, y, p in zip(rng.uniform(20, w - 20, 200), rng.uniform(20, h - 20, 200), rng.uniform(0.05, 0.6, 200), strict=True):
        light += p * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 2.0 ** 2))
    cov = np.ones((h, w), np.float32)
    coma = 0.5 * np.exp(-np.hypot(xx - 0.55 * w, yy - 0.45 * h) / 30)
    for name, picture in (("stars", light), ("comet", coma)):
        write_float(sdir / name / "stack_float32.tif",
                    1000 * (picture[..., None] + rng.normal(0.05, 0.002, (h, w, 3))).astype(np.float32))
        np.savez(sdir / name / "maps.npz", hole=np.zeros((h, w), bool), coverage=cov, depth=cov * 20)
    np.savez(sdir / "star_mask.npz", mask=light > 0.003)


def test_the_looks_drawn_from_the_kept_copy_are_the_finished_ones(tmp_path, monkeypatch):
    def no_science(*a, **k):
        raise RuntimeError("not part of this test")
    monkeypatch.setattr(science, "run_science", no_science)
    out, sdir = _night(tmp_path, 600, 800)
    _drawn(sdir, 600, 800)
    fs, first = _finish(out, sdir)
    redraw = adjust.Redraw(keep.Kept(keep.find(out / "finished")))
    assert set(redraw.kept.pictures) == {"comet", "stars"} and redraw.kept.meta["finish"]["stars"] == 1.0
    changed, second = _finish(out, sdir, stars=0.3, sky_level=0.2, saturation=2.0, hdr_strength=0.9, adjustable=True)
    for look in LOOKS:
        for settings, full in ((fs, first), (changed, second)):
            d = np.abs(redraw.draw(look, settings) * 255 - full[look])
            assert d.mean() < 1 and np.percentile(d, 99) < 15, (look, d.mean(), np.percentile(d, 99))
        assert np.abs(first[look] - second[look]).mean() > 10


def test_every_edit_changes_the_looks_that_it_says_and_no_other(tmp_path, monkeypatch):
    def no_science(*a, **k):
        raise RuntimeError("not part of this test")
    monkeypatch.setattr(science, "run_science", no_science)
    out, sdir = _night(tmp_path, 300, 400)
    _drawn(sdir, 300, 400)
    fs, _ = _finish(out, sdir)
    tool = adjust.tool()
    redraw = tool.redraw(keep.Kept(keep.find(out / "finished")))
    for g in tool.described(fs):
        for e in g["edits"]:
            far = e["max"] if e["max"] - e["value"] > e["value"] - e["min"] else e["min"]
            for look in tool.looks:
                moved = np.abs(redraw.draw(look, {**fs, e["key"].partition(".")[2]: far}) - redraw.draw(look, fs)).mean() * 255
                assert (moved > 0.02) == (not e.get("unseen") and (not g["looks"] or look in g["looks"])), (e["key"], look, moved)
