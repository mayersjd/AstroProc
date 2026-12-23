"""Step 1 of locate, in worker processes: the comet and the stars in each calibrated light.

Each light is calibrated in memory (the calibrator: dark fitted to the frame, flat, hot pixels).
On a half-resolution image the comet's centre is refined (seeded by the inventory), its saturated
core and radial profile measured, and stars are detected away from the coma and the vignetted
corners. measure_all runs measure_frame over a night's lights.
"""
from __future__ import annotations

from concurrent.futures import as_completed
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import stack as _dstack
from astrocore import stars as _stars
from astrocore import workers as _workers

from . import comet as _comet


def _valid_cells(mask, h: int, w: int) -> np.ndarray:
    """The half-res cells whose four raw pixels all hold data."""
    valid = np.ones((h, w), bool)
    if mask is not None:
        mm = mask[:2 * h, :2 * w]
        valid = mm[0::2, 0::2] & mm[0::2, 1::2] & mm[1::2, 0::2] & mm[1::2, 1::2]
    return valid


def _find_comet(lum: np.ndarray, valid: np.ndarray, hint: dict, search_r: float | None, strict: bool,
                sat: np.ndarray) -> tuple[dict, str | None]:
    """The comet near the inventory's hint, or anywhere when not strict; with the error when none."""
    c = {"found": False}
    if hint.get("found"):
        hx, hy = (hint["x"] - 0.5) / 2, (hint["y"] - 0.5) / 2
        c = _comet.detect(lum, valid, hint=(hx, hy),
                          search_r=search_r or max(40.0, 0.5 * hint.get("r_coma", 0) or 0), sat=sat)
        if strict and c.get("found") and c.get("star_like"):
            return c, "no coma near the expected position"
    if not c.get("found") and not strict:
        c = _comet.detect(lum, valid, sat=sat)
    if not c.get("found"):
        return c, "comet not found"
    return c, None


def _sat_radius(sat: np.ndarray, near: np.ndarray, cx: float, cy: float) -> float:
    """The radius of the saturated core around the comet (half-res px), 0 when none is saturated."""
    satc = sat & near
    if satc.any():
        ys, xs = np.nonzero(satc)
        return float(np.percentile(np.hypot(xs - cx, ys - cy), 98)) + 1.0
    return 0.0


def _star_area(away: np.ndarray, cal_dir: str, group: str, h: int, w: int) -> np.ndarray:
    """Where to look for stars: away from the comet, and only where the optics deliver at least 35% of
    the light (in vignetted corners the flat amplifies the noise, which then passes for faint stars)."""
    tp = _dstack._throughput_small(cal_dir, group, 2)
    det_ok = away
    if tp is not None and tp.shape[0] >= h - 1 and tp.shape[1] >= w - 1:
        tpp = np.zeros((h, w), np.float32)
        tpp[:min(h, tp.shape[0]), :min(w, tp.shape[1])] = tp[:h, :w]
        det_ok = away & (tpp >= 0.35)
    return det_ok


def _frame_stars(lum: np.ndarray, ls: dict, sat_level: float, lev: np.ndarray, det_ok: np.ndarray) -> dict:
    """The stars in the frame bright enough to count."""
    st = _stars.detect(lum, sigma=ls["star_sigma"], max_stars=ls["max_stars"], saturation=sat_level,
                       raw_level=lev, valid=det_ok)
    keep = st["peak"] >= ls["star_min_peak"]
    for k_ in ("x", "y", "flux", "peak", "fwhm", "elong", "sat"):
        st[k_] = st[k_][keep]
    st["count"] = int(keep.sum())
    return st


def _sky_levels(rgb: np.ndarray, away: np.ndarray) -> tuple[list[float], list[float], list[float]]:
    """Per channel, away from the comet: the sky level, its noise and its noise in 4x4 blocks."""
    sample = (slice(None, None, 3), slice(None, None, 3))
    vs = away[sample]
    bg, noise, noise8 = [], [], []
    v8 = _frames.block_mean(away.astype(np.float32), 4) > 0.99
    for k in range(3):
        ch = rgb[..., k]
        bg.append(float(np.median(ch[sample][vs])))
        noise.append(_stars.robust_noise(np.where(away, ch, np.nan)))
        b8 = _frames.block_mean(ch, 4)
        noise8.append(_stars.robust_noise(np.where(v8, b8, np.nan)))
    return bg, noise, noise8


def _comet_trails(lum: np.ndarray, valid: np.ndarray, rgb: np.ndarray, c: dict, trail_opts: dict | None) -> dict:
    """The satellite and plane trails, leaving alone any line through the inner coma: the comet's tail,
    and its motion during the exposure, run from its nucleus (a satellite crossing there is left to the clip)."""
    if trail_opts is None:
        return {}
    protect = max(10.0, 0.5 * c["r_bright"], 3.0 * c["r_half"], 2.0 * c["fwhm"])
    return _dstack._find_trails(lum, valid, rgb, {**trail_opts, "protect": [(c["x"], c["y"], protect)]})


def measure_frame(path: str, group: str, cal_dir: str, hint: dict, ls: dict, sat_level: float,
                  search_r: float | None = None, strict: bool = False, trail_opts: dict | None = None) -> dict:
    """The comet and the stars in one calibrated frame. hint: the comet's position (full-res px) from
    the inventory; strict: only within search_r (half-res px) of it, and only a comet-like object.
    trail_opts (astrocore.stack.trail_options): its satellite and plane trails too, any line through
    the comet's coma left alone (the comet's tail and motion)."""
    try:
        mosaic, meta, img, mask = _dstack._load_calibrated(path, group, cal_dir)
        dark_k = _dstack._CALIBS[cal_dir].last_dark_k
        rgb = _frames.superpixel(img, meta["cfa"])
        lum = rgb.mean(axis=2)
        lev = _frames.cell_max(_dstack.raw_level(mosaic, meta))
        h, w = lum.shape
        valid = _valid_cells(mask, h, w)
        sat = lev >= sat_level
        c, error = _find_comet(lum, valid, hint, search_r, strict, sat)
        if error:
            return {"path": path, "ok": False, "error": error}
        cx, cy, rc = c["x"], c["y"], c["r_coma"]
        r_sat = _sat_radius(sat, _comet.comet_mask((h, w), cx, cy, rc), cx, cy)
        away = valid & ~_comet.comet_mask((h, w), cx, cy, 1.3 * rc)
        st = _frame_stars(lum, ls, sat_level, lev, _star_area(away, cal_dir, group, h, w))
        bg, noise, noise8 = _sky_levels(rgb, away)
        bgl = float(np.mean(bg))
        rmax = int(min(400, max(12, 1.5 * rc)))
        prof, n = _comet.radial_profile(lum - bgl, cx, cy, rmax, valid & ~sat)
        prof = np.where(n > 0, prof, np.nan)
        shape = _stars.shape_stats(st)
        found = _comet_trails(lum, valid, rgb, c, trail_opts)
        return {**found, "path": path, "ok": True, "group": group, "shape": list(img.shape), "cfa": meta["cfa"],
                "comet": {k: c[k] for k in ("x", "y", "r_half", "r_coma", "r_bright", "fwhm", "elong", "peak", "peak_snr")}
                | {"r_sat": r_sat},
                "profile": [float(v) for v in prof],
                "stars": {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in st.items()},
                "bg": bg, "noise": noise, "noise8": noise8, "star_fwhm": 2 * shape["fwhm"],
                "star_elong": shape["elong"], "dark_k": dark_k}
    except Exception as e:  # noqa: BLE001
        return {"path": path, "ok": False, "error": f"{type(e).__name__}: {e}"}


def measure_all(rows: list[dict], comets: dict, cal_dir: Path, ls: dict, ss: dict, rep) -> dict[str, dict]:
    """Step 1, in worker processes: comet and stars in every light."""
    from astrocore import resources
    try:
        px = int(np.prod(_frames.read_mosaic(Path(rows[0]["path"]))[0].shape))
    except Exception:  # noqa: BLE001
        px = 24_000_000
    workers = resources.plan("locate", px, ss["workers"], cap=len(rows), reporter=rep, what="locate")
    res: dict[str, dict] = {}
    t_opts = _dstack.trail_options(ss)
    with _workers.pool(max_workers=workers, threads=_workers.THREADS) as pool:
        futs = [pool.submit(measure_frame, r["path"], r["group"], str(cal_dir), comets.get(r["path"], {}), ls,
                            ss["saturation_level"], None, False, t_opts) for r in rows]
        for done, fut in enumerate(as_completed(futs), 1):
            d = fut.result()
            res[d["path"]] = d
            rep.progress(done, len(rows), "measuring comet and stars")
    return {r["path"]: res[r["path"]] for r in rows if r["path"] in res}     # in the frames' order
