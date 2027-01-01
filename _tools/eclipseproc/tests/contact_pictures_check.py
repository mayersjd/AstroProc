"""The HDR stage's contact pictures (render.render_contacts), on the made-up second contact of
contact_place_check.py: a diamond ring whose glare drowns most of the Moon's limb, then beads, then short, noisy
exposures.

  * every frame's tile is cut out round its Moon, within 2 % of the tile's width of its middle (#1069);
  * the clipped middle of the ring is white, also with brighter pixels beside it (#1070);
  * the times on the tiles are the site's local time, within a second, from a camera clock 10 min 41 s fast; with
    no site, or one where the eclipse wasn't total, they are the camera's (#1071);
  * the session health report's times are on that same clock, from its first line on (#1197);
  * a tile that reaches past the frame's edge keeps its size and its Moon in the middle, black beyond the frame.

Run from the eclipseproc folder:  python tests/contact_pictures_check.py
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import contact_place_check as scenes  # noqa: E402
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import cvfiles  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from eclipseproc import cli, hdr, render  # noqa: E402
from eclipseproc.composite import contact_clock  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore import layout  # noqa: E402

CLIP = 13000.0
PICS: dict = {}


def load(path, _iso, _exp, _cal, split=False):
    """load_calibrated: a drawn half-size picture spread over a mosaic, every colour alike."""
    lum = PICS[path]
    sat = np.repeat(np.repeat(lum >= CLIP, 2, 0), 2, 1)
    return np.repeat(np.repeat(lum, 2, 0), 2, 1), (sat, np.zeros_like(sat)), {"cfa": [[0, 1], [3, 2]]}


def rows_of(pics, times) -> list[dict]:
    PICS.update({f"f{k}.CR2": p for k, p in enumerate(pics)})
    return [{"path": f"f{k}.CR2", "iso": "100", "exposure_s": "0.01", "t_rel_s": str(t), "sharpness": "1",
             "timestamp": f"2024-04-08T13:40:{int(t):02d}.000"} for k, t in enumerate(times)]


def check_health(tot, lat, lon, known, cam, fast) -> None:
    """The session health report of the same session, its second exposure run dimmed by thin cloud."""
    rows = [{**r, "path": f"t{k}.CR2", "iso": "100", "exposure_s": str((0.01, 0.1, 1.0)[k // 3]), "t_rel_s": str(k),
             "sharpness": "1"} for k, r in enumerate(tot)]
    with tempfile.TemporaryDirectory() as td:
        with open(Path(td) / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        runs = hdr.group_runs(hdr.read_rows(layout.at(Path(td), "manifest.csv")), "totality")
        assert len(runs) == 3, list(runs)
        level = dict(zip(sorted(runs), (1.0, 0.6, 1.0), strict=True))
        settings = load_config(overrides={"general": {"site_lat": lat, "site_lon": lon}})
        files = cli._health(Path(td), Reporter("t", stream_human=io.StringIO()), settings,
                            hdr.corona_runs(Path(td), {"exposure_factors": {"factor": level}}))
        rep = json.loads(Path(files["session_health_json"]).read_text(encoding="utf-8"))
        text = Path(files["session_health"]).read_text(encoding="utf-8")
    first = dt.datetime.fromisoformat(rows[3]["timestamp"]) - (fast if known else dt.timedelta(0))
    got, (found,) = rep["session"].get("camera_clock_ahead_s"), rep["findings"]
    off = abs((dt.datetime.strptime(found["start"], "%H:%M:%S") - dt.datetime.strptime(first.strftime("%H:%M:%S"),
                                                                                      "%H:%M:%S")).total_seconds())
    print(f"  the health report: cloud from {found['start']}, {off:.0f} s off; clock ahead by {got} s")
    assert off <= 1 and (got is not None) == known, (found, first)
    assert ("10 min 4" in text) == known and ("Times are the camera's own." in text) != known, text


def main() -> int:
    hdr.load_calibrated = load
    hs = load_config()["hdr"]
    t, true, pics = scenes.scene((0.5, -0.3))
    # the last frame's Moon near the edge of the picture: its tile reaches past it
    pics.append(np.roll(pics[7], (0, 170), (0, 1)))
    true.append((true[7][0] + 170, true[7][1]))
    t.append(60.0)
    rows = rows_of(pics, t)
    src = {"runs": {"01": rows}, "cal_dir": None, "full": False, "r_guess": scenes.R, "s_o": (1.0, 0.0)}
    half = int(1.8 * scenes.R)
    places = render._contact_places(src["runs"], None, scenes.R, False, 1)      # one after another: load is patched here
    err = [math.hypot(places[r["path"]][0] - x, places[r["path"]][1] - y) / (2 * half) for r, (x, y) in
           zip(rows, true, strict=True)]
    print(f"tiles: the Moon at most {100 * max(err):.2f} % of a tile's width from its middle")
    # a frame each in a pool of workers (#1202), here threads, which see the patched reader: the same pictures,
    # in the rows' order
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager
    from eclipseproc import contacts, workers

    @contextmanager
    def threads(max_workers):
        with ThreadPoolExecutor(max_workers) as p:
            yield p
    real_pool, real_count = workers.pool, workers.count
    workers.pool, workers.count = threads, lambda *a, **k: 3
    try:
        pooled = contacts.contact_pictures(rows, None)
    finally:
        workers.pool, workers.count = real_pool, real_count
    alone = [contacts.contact_picture(r, None) for r in rows]
    assert len(pooled) == len(alone) and all((a is None and b is None) or (a[1] == b[1] and np.array_equal(a[0], b[0]))
                                             for a, b in zip(alone, pooled, strict=True))
    print(f"contact pictures in a pool of workers: the same {len(rows)} pictures, in order")
    assert max(err) < 0.02, err
    for r in rows:
        tile = render._contact_tile(r, src, np.ones(3), places[r["path"]], scenes.R)
        assert tile.shape == (2 * half, 2 * half, 3), tile.shape
        if r["path"] in ("f8.CR2", "f13.CR2"):                  # a clear Moon: dark in the middle, lit all round it
            y, x = np.indices(tile.shape[:2])
            d = np.hypot(x - half, y - half)
            lum = tile.mean(axis=-1)
            dark, lit = lum[d < 0.9 * scenes.R].mean(), lum[(d > 1.04 * scenes.R) & (d < 1.12 * scenes.R)]
            assert np.percentile(lit, 5) > 2 * dark, (dark, np.percentile(lit, 5))
    # clipped at 13000, with a flat (or a white balance) that lifts some pixels beside it above that
    ring = pics[0].copy()
    y, x = np.indices(ring.shape)
    cy, cx = (c.mean() for c in np.nonzero(ring >= CLIP))
    r_clip = math.sqrt((ring >= CLIP).sum() / math.pi)
    d = np.hypot(x - cx, y - cy)
    ring[(d > r_clip + 2) & (d < r_clip + 5)] = 0.999 * CLIP
    PICS["ring.CR2"] = ring
    lifted = lambda *a, **k: (lambda i, m, e: (np.where(m[0], i, 1.0 * i) * (1 + 0.8 * (i == np.float32(0.999 * CLIP))), m, e))(*load(*a, **k))  # noqa: E731
    hdr.load_calibrated = lifted
    tile = render._contact_tile({**rows[0], "path": "ring.CR2"}, src, np.array([1.2, 1.0, 0.8]), true[0], scenes.R)
    hdr.load_calibrated = load
    y, x = np.indices(tile.shape[:2])
    x0, y0 = int(round(true[0][0])) - half, int(round(true[0][1])) - half
    inside = tile[np.hypot(x + x0 - cx, y + y0 - cy) < 0.8 * r_clip]
    print(f"the clipped ring: {inside.min():.3f} at its darkest (1 = white)")
    assert inside.min() > 0.99, inside.min()
    # the clock: totality at Dallas in camera time (CDT, 641 s fast)
    con = ephem.contacts(dt.datetime(2024, 4, 8, 17, 0, tzinfo=dt.timezone.utc), 32.7767, -96.7970, 131.0, hours=6)
    fast = dt.timedelta(seconds=641)
    cam = lambda t: (t - dt.timedelta(hours=5) + fast).replace(tzinfo=None).isoformat(timespec="milliseconds")  # noqa: E731
    tot = [{"cls": "totality", "timestamp": cam(con["C2"] + (con["C3"] - con["C2"]) * f)} for f in np.linspace(0.05, 0.95, 9)]
    for lat, lon, known in ((32.7767, -96.7970, True), (25.7617, -80.1918, False), (None, None, False)):
        clock = contact_clock(tot, load_config(overrides={"general": {"site_lat": lat, "site_lon": lon}}))
        assert (clock is not None) == known, (lat, clock)
        shown = render._tile_time({"timestamp": cam(con["C2"])}, clock)
        want = con["C2"] - dt.timedelta(hours=5) + (dt.timedelta(0) if known else fast)
        off = abs((dt.datetime.strptime(shown, "%H:%M:%S") - dt.datetime.strptime(want.strftime("%H:%M:%S"),
                                                                                 "%H:%M:%S")).total_seconds())
        print(f"second contact on a tile: {shown}, {off:.0f} s from {('the camera', 'local')[known]} time")
        assert off <= 1, (shown, want)
        check_health(tot, lat, lon, known, cam, fast)
    # no place known: round the brightest part, also when that is evenly saturated, and the middle of a dark frame
    PICS["even.CR2"], PICS["dark.CR2"] = np.zeros_like(pics[0]), np.zeros_like(pics[0])
    PICS["even.CR2"][200:320, 300:420] = CLIP
    for name in ("even.CR2", "dark.CR2"):
        tile = render._contact_tile({**rows[0], "path": name}, src, np.ones(3), None, scenes.R)
        assert tile.shape == (2 * half, 2 * half, 3) and np.isfinite(tile).all(), name
        if name == "even.CR2":
            y, x = np.nonzero(tile.mean(axis=-1) > 0.9)
            assert abs(x.mean() - half) < 2 and abs(y.mean() - half) < 2, (x.mean(), y.mean())
    with tempfile.TemporaryDirectory() as td:
        out = render.render_contacts(src, np.ones(3), hs, Path(td), 1e9, Reporter("t", stream_human=io.StringIO()))
        (label, files), = out.items()
        strip = cvfiles.imread(Path(td) / f"{label}_sequence.jpg")
        assert label.startswith("C2") and strip.shape == (3 * 320, 5 * 320, 3), (label, strip.shape)
        assert len(files) == 3, files
    print("contact pictures check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
