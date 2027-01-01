"""Jupiter's moons and shadows on the labelled picture (moons.py, #1293): synthetic stacks with the moons and shadows
where the ephemeris puts them, upright, turned and mirrored, and with a clock that is wrong."""
from __future__ import annotations

import datetime as dt
import math

import cv2
import numpy as np
import pytest

from planetproc import gearcheck, moons
from astrocore import jupitermoons as JM
from astrocore import layout

UTC = dt.timezone.utc


def _find_time(want, start=dt.datetime(2026, 1, 5, tzinfo=UTC), step=20):
    """The first moment at which `want(view)` holds."""
    for i in range(20000):
        t = start + dt.timedelta(minutes=step * i)
        if want(JM.at(t)):
            return t
    raise AssertionError("no such moment")


def _stack(when, north_end=100.0, mirrored=False, R=48.0, shape=(420, 900), blur=1.8, noise=0.0012, moonlight=0.05, shadows=True, seed=1):
    """A stack of Jupiter as a telescope shows it: belts along its equator, its moons and their shadows. (the picture, the
    disc as drawn)."""
    view = JM.at(when)
    h, w = shape
    d = {"cx": w / 2 + 3.3, "cy": h / 2 - 2.6, "R": R}
    axis = math.radians(north_end)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    along = ((xx - d["cx"]) * math.cos(axis) - (yy - d["cy"]) * math.sin(axis)) / R       # latitude, toward the north end
    disc = gearcheck.disc_model(shape, d["cx"], d["cy"], R, 0.9351, 90.0 - north_end, 0.8, 0.01)
    img = disc * (1 + 0.15 * np.sin(along * 11) - 0.12 * np.exp(-((along - 0.3) / 0.09) ** 2))
    k = R / view.equator
    for m in view.moons:
        if m.shadow and shadows:
            x, y = moons.place(*m.shadow, view, d, north_end, mirrored)
            img *= 1 - np.clip(m.radius * k + 0.5 - np.hypot(xx - x, yy - y), 0, 1)
    for m in view.moons:
        if m.state in (JM.BESIDE, JM.IN_FRONT):
            x, y = moons.place(m.x, m.y, view, d, north_end, mirrored)
            cover = np.clip(m.radius * k + 0.5 - np.hypot(xx - x, yy - y), 0, 1)
            img = img * (1 - cover) + cover * (moonlight * 10 if m.state == JM.BESIDE else 0.8)
    img = cv2.GaussianBlur(img.astype(np.float32), (0, 0), blur)
    return img + np.random.default_rng(seed).normal(0, noise, shape).astype(np.float32), d


def _beside(n):
    """n moons beside the disc, in the frame and clear of its glow."""
    return lambda v: sum(m.state == JM.BESIDE and 1.6 * v.equator < abs(m.x) < 7.5 * v.equator for m in v.moons) == n


@pytest.mark.parametrize("north_end", [100.0, 262.0, 78.0])
def test_moons_get_their_names_whichever_way_is_up(north_end):
    t = _find_time(_beside(3))
    img, d = _stack(t, north_end)
    got = moons.find(img, t)
    view = JM.at(t)
    assert got["checked"] and sum(m["seen"] for m in got["moons"]) >= 3 and "warning" not in got, got["text"]
    for r, m in zip(got["moons"], view.moons, strict=True):
        if r["seen"]:
            assert math.hypot(r["x_px"] - moons.place(m.x, m.y, view, d, north_end, False)[0],
                              r["y_px"] - moons.place(m.x, m.y, view, d, north_end, False)[1]) < 2, m.name
    turn = (got["_north"] - (north_end - view.pole_deg) + 180) % 360 - 180
    assert abs(turn) < 2                                                    # celestial north, within 2 degrees


def test_a_mirrored_picture_is_seen_as_one():
    """The moons lie nearly on one line, so a mirrored picture shows only when one of them stands well off it."""
    def bent(v):
        p = math.radians(v.pole_deg)
        off = [m.x * math.sin(p) + m.y * math.cos(p) for m in v.moons if m.state == JM.BESIDE and 1.6 * v.equator < abs(m.x) < 7.5 * v.equator]
        return len(off) >= 3 and max(off) - min(off) > 0.45 * v.equator
    t = _find_time(bent, dt.datetime(2020, 3, 1, tzinfo=UTC))                # the orbits are open to us that year
    img, d = _stack(t, 100.0, mirrored=True)
    got = moons.find(img, t)
    assert got["orientation"]["mirrored"] is True and "mark the setup as mirrored" in got["warning"]
    view = JM.at(t)
    for r, m in zip(got["moons"], view.moons, strict=True):
        if r["seen"]:
            assert abs(r["x_px"] - moons.place(m.x, m.y, view, d, 100.0, True)[0]) < 2
    assert "warning" not in moons.find(_stack(t, 100.0)[0], t)


@pytest.mark.parametrize("mirrored", [False, True])
def test_a_transit_is_labelled_right(mirrored):
    """A shadow well on the disc and two moons beside it, on a plain and on a mirrored picture."""
    def transit(v):
        return any(m.shadow and math.hypot(*m.shadow) < 0.6 * v.equator for m in v.moons) and _beside(2)(v)
    t = _find_time(transit)
    img, d = _stack(t, 95.0, mirrored)
    got = moons.find(img, t)
    view = JM.at(t)
    s, m = next((s, m) for s, m in ((s, next(m for m in view.moons if m.name == s["name"])) for s in got["shadows"])
                if math.hypot(*m.shadow) < 0.6 * view.equator)
    x, y = moons.place(*m.shadow, view, d, 95.0, mirrored)
    assert got["checked"] and s["seen"] and math.hypot(s["x_px"] - x, s["y_px"] - y) < 0.12 * d["R"], (s, x, y)
    assert f"{m.name}'s shadow" in got["text"]


def test_a_shadow_alone_tells_which_way_is_up():
    t = _find_time(lambda v: any(m.shadow and 0.3 * v.equator < abs(m.shadow[0]) < 0.6 * v.equator for m in v.moons))
    for end in (100.0, 280.0):
        img, d = _stack(t, end, moonlight=0.0)
        got = moons.find(img, t)
        assert got["checked"] and got["orientation"]["mirrored"] == "can't be told"
        assert abs((got["_north"] - (end - JM.at(t).pole_deg) + 180) % 360 - 180) < moons.AXIS_OFF_DEG


def test_no_moons_and_no_shadow_label_nothing():
    t = _find_time(lambda v: _beside(3)(v) and not any(m.shadow for m in v.moons))
    got = moons.find(_stack(t, moonlight=0.0)[0], t)
    assert not got["checked"] and "too faint" in got["text"] and "_marks" not in got
    t = _find_time(lambda v: any(m.shadow and math.hypot(*m.shadow) < 0.6 * v.equator for m in v.moons))
    got = moons.find(_stack(t, moonlight=0.0, shadows=False)[0], t)            # predicted, but not there
    assert not got["checked"] and not any(s["seen"] for s in got["shadows"])


def test_a_clock_an_hour_out_is_named_and_nothing_is_labelled():
    t = _find_time(_beside(3))
    img, _ = _stack(t)
    for h in (1, -5):
        got = moons.find(img, t - dt.timedelta(hours=h))
        assert not got["checked"] and abs(got["clock_off_h"] - h) <= (1 if abs(h) > 1 else 0) and "clock" in got["warning"], (h, got)


def test_a_disc_cut_by_the_frame_is_left_alone():
    t = _find_time(_beside(2))
    img, d = _stack(t)
    got = moons.find(img[:, int(d["cx"]) - 20:], t)
    assert not got["checked"] and "whole disc" in got["text"]


def test_the_labelled_picture(tmp_path):
    t = _find_time(lambda v: any(m.shadow and math.hypot(*m.shadow) < 0.6 * v.equator for m in v.moons) and _beside(2)(v))
    img, d = _stack(t)
    got = moons.find(img, t)
    half = int(1.25 * d["R"])
    x0, y0 = int(d["cx"]) - half, int(d["cy"]) - half
    out = moons.picture(np.dstack([img] * 3), np.dstack([img[y0:y0 + 2 * half, x0:x0 + 2 * half]] * 3), (x0, y0), 1.0, got, tmp_path / moons.FILE)
    assert (tmp_path / moons.FILE).is_file() and out.shape[1] >= 880
    assert ((out[..., 2].astype(int) - out[..., 0]) > 80).sum() > 60                    # the moons' rings and names, in colour


@pytest.mark.parametrize("mirrored", [False, True])
def test_a_capture_through_the_outputs(tmp_path, mirrored):
    """A transit as a run finishes it, also through a diagonal: the setup says mirrored, the picture is flipped back, and
    the labels and the finished picture agree."""
    from planetproc import config, pipeline, report
    t = _find_time(lambda v: any(m.shadow and math.hypot(*m.shadow) < 0.6 * v.equator for m in v.moons) and _beside(2)(v))
    img, d = _stack(t)
    seen = img[:, ::-1] if mirrored else img
    result, said = {"start_utc": (t - dt.timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S"), "duration_s": 120}, []

    class Prog:
        log = staticmethod(said.append)

        def __getattr__(self, name):
            return lambda *a, **k: None
    cfg = config.load_config(None, {})
    pipeline.write_outputs(result, tmp_path, np.ascontiguousarray(np.dstack([seen] * 3)), None, 1.0, None, None,
                           {"mirrored": mirrored}, cfg, "Jupiter", False, Prog())
    m = result["moons"]
    assert m["checked"] and m["orientation"]["mirrored"] is False and (tmp_path / "details" / moons.FILE).is_file() and m["picture"] == moons.FILE
    view = JM.at(t)
    for r, q in zip(m["moons"], view.moons, strict=True):
        if r["seen"]:
            assert math.hypot(r["x_px"] - moons.place(q.x, q.y, view, d, 100.0, False)[0],
                              r["y_px"] - moons.place(q.x, q.y, view, d, 100.0, False)[1]) < 2.5
    assert not [k for k in m if k.startswith("_")] and any("moons:" in x for x in said)
    assert "moons</a>" in report._card(dict(result, output=str(tmp_path), planet="Jupiter"), tmp_path)
    plain = tmp_path / "off"
    plain.mkdir()
    off = {"start_utc": result["start_utc"], "duration_s": 120}
    pipeline.write_outputs(off, plain, np.ascontiguousarray(np.dstack([seen] * 3)), None, 1.0, None, None, {"mirrored": mirrored},
                           config.load_config(None, {"post": {"label_moons": False}}), "Jupiter", False, Prog())
    assert "moons" not in off and layout.at(plain, "final.png").read_bytes() == (tmp_path / "finished" / "final.png").read_bytes()
