"""Which dark is scaled to a light's exposure, and how its dark current is fitted (astrocore.calib_library,
inventory and calibrate)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import calib_library as CL  # noqa: E402
from astrocore import inventory as INV  # noqa: E402
from astrocore import stack as S  # noqa: E402
from astrocore.calibrate import Calibrator  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

NIGHT = "2024-01-10"
CS = DEFAULTS["calibrate"]


def dark(exposure, frames, source="library", date=NIGHT, iso=1600):
    return CL.CalSet(id=f"{source}_{exposure:g}s", kind="dark", camera="Cam", iso=iso, exposure_s=exposure,
                     files=[f"/d/{source}{exposure}_{i}.fits" for i in range(frames)], date=date, source=source)


def pick(sets, exposure=15.0):
    got = CL.nearest_dark_for_scaling(sets, "Cam", 1600, exposure, NIGHT, CS["min_dark_frames"])
    return got and got.id


def test_short_session_darks_lose_to_a_quiet_library_set():
    assert pick([dark(1, 5, "session"), dark(20, 20, date="2023-06-01")]) == "library_20s"


def test_tonights_own_darks_win_when_quiet_enough():
    assert pick([dark(10, 12, "session"), dark(20, 40, date="2023-06-01")]) == "session_10s"


def test_among_noisy_ones_the_least_noisy():
    assert pick([dark(4, 20, "session"), dark(9, 9)]) == "library_9s"


def test_a_dark_that_does_more_harm_than_good_is_not_used():
    row, notes = {}, []
    got = INV._plan_dark(row, notes, [dark(1, 5, "session")], "Cam", 1600, 15.0, NIGHT, CS, ["a bias"])
    assert got == ([], None) and row == {"dark": "none"}
    assert "would add more noise" in notes[0] and "session_1s" in notes[0]
    # a scaled one that is quiet enough is planned with its scale
    row, notes = {}, []
    INV._plan_dark(row, notes, [dark(1, 5, "session"), dark(20, 20)], "Cam", 1600, 15.0, NIGHT, CS, ["a bias"])
    assert row == {"dark": "library_20s", "dark_scale": "0.75"}


@pytest.mark.parametrize("frames,noise", [(4, 1.0), (16, 0.5), (64, 0.25), (400, 0.25)])
def test_scaled_noise(frames, noise):
    assert CL.scaled_noise(dark(10, frames), 20.0) == pytest.approx(noise)


# ---- the fit

def _masters(tmp_path, scale):
    """A bias, a dark of which 3 % of the pixels are warm, and a group that scales the dark by `scale`."""
    rng = np.random.default_rng(3)
    warm = np.where(rng.random((200, 300)) < 0.03, rng.exponential(60.0, (200, 300)), 0.0)
    np.save(tmp_path / "bias.npy", np.full((200, 300), 1000, np.float32))
    np.save(tmp_path / "dark.npy", (1000 + warm).astype(np.float32))
    g = {"bias": str(tmp_path / "bias.npy"), "dark": str(tmp_path / "dark.npy"), "dark_scale": scale,
         "dark_optimise": True, "sets": {"dark": "darks_4s"}}
    (tmp_path / "calibration.json").write_text(json.dumps({"groups": {"g": g}}), encoding="utf-8")
    return warm, rng


META = {"cfa": np.array([[0, 1], [1, 2]]), "black": [1000] * 4}


@pytest.mark.parametrize("scale,true", [(4.0, 4.0), (4.0, 5.5), (0.75, 0.7), (0.07, 1.0)])
def test_the_fit_reaches_the_planned_scale(tmp_path, scale, true):
    warm, rng = _masters(tmp_path, scale)
    light = (1100 + true * warm + rng.normal(0, 6, warm.shape)).astype(np.float32)
    cal = Calibrator(tmp_path)
    cal.apply(light, "g", META, cosmetic=False)
    assert cal.last_dark_k == pytest.approx(true, rel=0.05)


def test_a_dark_current_that_is_not_there_is_reported(tmp_path):
    _masters(tmp_path, 4.0)

    class Rep:
        said = []

        def info(self, t):
            self.said.append(t)
    got = S._dark_report("g", tmp_path, [{"dark_k": 3.6}, {"dark_k": 3.8}, {"dark_k": None}], Rep())
    assert got == {"dark": "darks_4s", "from_exposure": 4.0, "fitted_median": 3.7} and not Rep.said
    S._dark_report("g", tmp_path, [{"dark_k": 0.1}] * 3, Rep())
    assert "darks_4s" in Rep.said[0] and "2 %" in Rep.said[0]
    assert S._dark_report("g", tmp_path, [{"dark_k": None}], Rep()) is None
