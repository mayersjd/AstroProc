"""The chart tells the predicted magnitude from the measured one (#1390)."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cometproc import finish as F  # noqa: E402  (first: cometproc finds astrocore)
from cometproc import science  # noqa: E402
from cometproc.config import DEFAULTS  # noqa: E402
from astrocore.events import write_json  # noqa: E402
from test_finish_memory import _night, _Quiet  # noqa: E402

SKY = {"delta_au": 0.5, "r_au": 1.0}


def _lines(tmp_path, **sky):
    """The chart's lines for a locate.json with this sky, as written and read again (NaN becomes null)."""
    f = tmp_path / "locate.json"
    write_json(f, {"reference_time": "2099-01-01T00:00:00", "frame_list": [{"exposure_s": 10.0}], "sky": {**SKY, **sky}})
    loc = json.loads(f.read_text(encoding="utf-8"))
    return "\n".join(F._chart_lines(loc, loc["sky"]))


@pytest.mark.parametrize("sky, expected", [
    ({"magnitude": 10.2}, "magnitude: predicted 10.2 (JPL Horizons)"),
    ({"magnitude": 10.2, "measured_magnitude": 8.05, "measured_aperture_arcsec": 100.0},
     'magnitude: measured V 8.1 in 100", predicted 10.2 (JPL Horizons)'),
    ({"magnitude": float("nan"), "measured_magnitude": 8.04, "measured_aperture_arcsec": 100.0},
     'magnitude: measured V 8.0 in 100"')])
def test_which_magnitude_is_which(tmp_path, sky, expected):
    assert _lines(tmp_path, **sky).splitlines()[-1] == expected


def test_a_comet_without_a_predicted_magnitude(tmp_path):
    """Horizons has none for some comets: the finish stage failed on it."""
    said = _lines(tmp_path, magnitude=float("nan"))
    assert "0.500 au from Earth" in said and "magnitude" not in said


def test_the_chart_is_drawn_after_the_photometry(tmp_path, monkeypatch):
    phot = {"m1_estimate": 8.05, "m1_aperture_arcsec": 100.0, "stars": 76, "zp_scatter": 0.01}
    monkeypatch.setattr(science, "run_science", lambda *a, **k: {"photometry": phot, "tail_model": None, "notes": []})
    seen, draw = [], F.draw_chart
    monkeypatch.setattr(F, "draw_chart", lambda img, sky, title, lines, *a: seen.extend(lines) or draw(img, sky, title, lines, *a))
    out, sdir = _night(tmp_path, 300, 400)
    settings = copy.deepcopy(DEFAULTS)
    settings["tail"]["enabled"] = False
    settings["finish"].update(animation=False)
    r = F.run_finish(out, sdir, settings, _Quiet())
    assert r["status"] == "ok" and r["sky"]["measured_magnitude"] == 8.05
    assert 'magnitude: measured V 8.1 in 100"' in seen


def test_science_text_gives_both():
    p = {"zero_point": 27.0, "zp_scatter": 0.01, "stars": 76, "apertures": [], "m1_estimate": 8.05,
         "m1_aperture_arcsec": 100.0}
    said = "\n".join(science.science_text({"photometry": p}, {"magnitude": 10.2}))
    assert "8.05" in said and "beyond the aperture" in said and "JPL Horizons predicts 10.2" in said
    assert "predicts" not in "\n".join(science.science_text({"photometry": p}, {"magnitude": None}))
