"""Photometric colour calibration: star colours matched to Gaia.

The usual star white balance makes the average star in the picture white. That is right for a
typical field, but not for a field full of hot blue stars (the Pleiades) or of reddened ones
(behind a dust lane). Here every star's colour comes from a catalogue instead:

1. The picture is plate-solved (ASTAP), so each star's position on the sky is known.
2. Its stars are matched to Gaia DR3; each Gaia star's BP-RP colour gives its temperature
   (gaia.teff_from_bprp), and a black body of that temperature, seen in linear sRGB, gives the
   colour the star should have - relative to a star of white_k (default 5800 K, the Sun) being
   white, the same reference the "eye" look uses.
3. Each star asks for a red and a blue gain: expected colour / measured colour. No camera sees colours
   just as expected, least of all through a filter, so blue and red stars ask for different gains. The
   gains are read off for a white star, from a line through what the stars ask for against their colour,
   with outliers (blends, variable stars, stars in nebulosity) clipped. The median of them all would
   depend on which stars happen to be in the field (#1038).
4. The gains are found and used before the camera's colour matrix, which mixes the colours: only there does one
   number per colour undo what a filter dims. The matrix then keeps white white (#1290).
5. Behind a light-pollution filter that the gear setup names, the matrix is adjusted for it, when the stars agree
   that it was there (filtercolour.py).

Because dust reddening is part of the catalogue colours too, reddened stars stay reddened, and
a blue cluster stays blue. Stars must be isolated (no comparably bright Gaia neighbour within
the aperture) and unsaturated.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import filtercolour as _fc
from . import gaia as _gaia
from .skycat import _sep
from .starcolour import blackbody_srgb_linear


def expected_ratios(bprp: np.ndarray, white_k: float) -> np.ndarray:
    """(n, 2) red/green and blue/green of black bodies at each star's temperature, relative
    to a white_k black body."""
    white = blackbody_srgb_linear(float(white_k))
    out = np.empty((len(bprp), 2))
    for i, c in enumerate(bprp):
        rgb = blackbody_srgb_linear(_gaia.teff_from_bprp(float(c))) / white
        out[i] = rgb[0] / rgb[1], rgb[2] / rgb[1]
    return out


def mag_limit_for(area_deg2: float) -> float:
    """A Gaia G limit giving a few thousand stars for a field of this size (enough to match the
    picture's few hundred brightest, not so many that the download is slow)."""
    if area_deg2 < 0.3:
        return 16.0
    if area_deg2 < 1.5:
        return 15.0
    if area_deg2 < 6:
        return 13.5
    if area_deg2 < 30:
        return 12.0
    return 10.5


def field_of(wcs, shape: tuple[int, int]) -> dict:
    h, w = shape
    c = wcs.pix2world(np.array([[w / 2, h / 2]], float))[0]
    corners = wcs.pix2world(np.array([[0, 0], [w, 0], [0, h], [w, h]], float))
    rad = max(_sep(c[0], c[1], r, d) for r, d in corners)
    s = wcs.scale_arcsec / 3600.0
    return {"ra": float(c[0]), "dec": float(c[1]), "radius_deg": float(rad), "area_deg2": float(w * h * s * s)}


def match(phot: dict, wcs, catalog: list[dict], tol_px: float | None = None) -> list[dict]:
    """Measured stars (finish.star_photometry) matched to isolated catalogue stars with a colour."""
    from scipy.spatial import cKDTree
    cat = [c for c in catalog if math.isfinite(c.get("bprp", float("nan")))]
    if not cat or not len(phot["x"]):
        return []
    cxy = wcs.world2pix(np.array([[c["ra"], c["dec"]] for c in cat]))
    gmag = np.array([c["g"] for c in cat])
    tree = cKDTree(cxy)
    tol = tol_px if tol_px else max(2.5, 3.0 / max(wcs.scale_arcsec, 1e-6))
    r_iso = phot["r"] + 2.0
    rows = [_matched_star(phot, i, tree, gmag, cat, tol, r_iso) for i in np.nonzero(phot["use"])[0]]
    return [r for r in rows if r is not None]


def _matched_star(phot: dict, i, tree, gmag, cat: list[dict], tol: float, r_iso: float) -> dict | None:
    """Measured star i with its nearest catalogue star, or None when that is further than `tol` or
    has a neighbour bright enough to tint the aperture."""
    x, y = phot["x"][i], phot["y"][i]
    d, j = tree.query([x, y])
    if d > tol:
        return None
    near = [k for k in tree.query_ball_point([x, y], r_iso) if k != j]
    if any(gmag[k] < gmag[j] + 2.5 for k in near):
        return None
    f = phot["flux"][i]
    return {"x": float(x), "y": float(y), "g": float(gmag[j]), "bprp": float(cat[j]["bprp"]),
            "flux": [float(v) for v in f], "dist_px": float(d)}


def _clipped_median(lg: np.ndarray, keep_min: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(median, robust spread, stars used) of the stars' log gains, leaving out those more than 3
    spreads off, up to six times, stopping before fewer than `keep_min` would be left."""
    use = np.ones(len(lg), bool)
    med = np.median(lg, axis=0)
    sc = np.full(2, 0.05)
    for _ in range(6):
        med = np.median(lg[use], axis=0)
        sc = 1.4826 * np.median(np.abs(lg[use] - med), axis=0) + 0.01
        nu = (np.abs(lg - med) <= 3 * sc).all(axis=1)
        if nu.sum() < keep_min or (nu == use).all():
            break
        use = nu
    return med, sc, use


def _gains_at_white(lg: np.ndarray, colour: np.ndarray, keep_min: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """As _clipped_median, but read off for a white star: from a line through each star's log gains against its
    expected colour (ln blue/red, 0 = white). The line isn't followed beyond the stars' own colours, and
    the median is used when they are all of about one colour."""
    from scipy.stats import theilslopes
    if np.std(colour) < 0.1:
        return _clipped_median(lg, keep_min)
    lines = [theilslopes(lg[:, k], colour)[:2] for k in (0, 1)]                 # (few outliers can't turn these)
    use = np.ones(len(lg), bool)
    sc = np.full(2, 0.05)
    for _ in range(6):
        off = np.column_stack([lg[:, k] - (a * colour + b) for k, (a, b) in enumerate(lines)])
        sc = 1.4826 * np.median(np.abs(off[use]), axis=0) + 0.01
        nu = (np.abs(off) <= 3 * sc).all(axis=1)
        if nu.sum() < keep_min or np.std(colour[nu]) < 0.1:
            break
        same = (nu == use).all()
        use = nu
        lines = [np.polyfit(colour[use], lg[use, k], 1) for k in (0, 1)]
        if same:
            break
    white = float(np.clip(0.0, *np.percentile(colour[use], [2, 98])))
    return np.array([a * white + b for a, b in lines]), sc, use


def _blue_red(seen: np.ndarray) -> np.ndarray:
    """ln blue/red of colours as finished (NaN where a strong matrix left one without red or blue)."""
    with np.errstate(all="ignore"):
        c = np.log(seen[:, 2] / seen[:, 0])
    return np.where((seen[:, 0] > 0) & (seen[:, 2] > 0), c, np.nan)


def _colour_slope(exp: np.ndarray, seen: np.ndarray) -> float:
    """The slope of the finished against the expected blue/red colour (NaN when the stars' colours span
    too little to tell)."""
    ci_e, ci_m = np.log(exp[:, 1] / exp[:, 0]), _blue_red(seen)
    ok = np.isfinite(ci_m)
    return float(np.polyfit(ci_e[ok], ci_m[ok], 1)[0]) if ok.sum() > 2 and np.ptp(ci_e[ok]) > 0.05 else float("nan")


def gains_from(rows: list[dict], white_k: float, min_stars: int = 20) -> dict:
    """Red and blue gains (green = 1) that bring the measured star colours to Gaia's."""
    if len(rows) < min_stars:
        return {"ok": False, "error": f"only {len(rows)} stars matched to Gaia (need {min_stars})", "n": len(rows)}
    f = np.array([r["flux"] for r in rows], np.float64)
    meas = np.column_stack([f[:, 0] / f[:, 1], f[:, 2] / f[:, 1]])
    exp = expected_ratios(np.array([r["bprp"] for r in rows]), white_k)
    lg = np.log(exp) - np.log(np.clip(meas, 1e-6, None))           # per star: log gain needed (red, blue)
    med, sc, use = _gains_at_white(lg, np.log(exp[:, 1] / exp[:, 0]), max(5, min_stars // 2))
    n = int(use.sum())
    if n < min_stars:
        return {"ok": False, "error": f"only {n} of {len(rows)} matched stars agree on a colour balance", "n": n}
    gains = np.array([math.exp(med[0]), 1.0, math.exp(med[1])], np.float32)
    for r, u in zip(rows, use, strict=True):
        r["used"] = bool(u)
    return {"ok": True, "gains": [float(g) for g in gains], "n": n, "matched": len(rows),
            "scatter": [float(s) for s in sc], "error_of_gains": [float(s / math.sqrt(n)) for s in sc],
            "white_k": float(white_k), "stars": rows, **_through(rows, gains, np.eye(3), white_k)}


def _through(rows: list[dict], gains, matrix: np.ndarray, white_k: float) -> dict:
    """The stars' colours after the gains and the colour matrix (put in each row as "seen"), and how well they
    follow the catalogue: the slope of the finished against the expected blue/red colour, 1 when camera and
    matrix see colours as the catalogue predicts."""
    seen = (np.array([r["flux"] for r in rows], np.float64) * np.asarray(gains, np.float64)) @ np.asarray(matrix).T
    for r, v in zip(rows, seen, strict=True):
        r["seen"] = [float(c) for c in v]
    use = np.array([r.get("used", True) for r in rows])
    slope = _colour_slope(expected_ratios(np.array([r["bprp"] for r in rows]), white_k)[use], seen[use])
    return {"colour_slope": round(slope, 3) if math.isfinite(slope) else None}


def _keeps_white(matrix) -> np.ndarray:
    """The colour matrix with each row's sum at 1, so that a balanced white stays white."""
    m = np.asarray(matrix, np.float64)
    total = m.sum(axis=1, keepdims=True)
    return m / total if (total > 0.05).all() else m


def _for_the_filter(rows: list[dict], matrix: np.ndarray, light: dict | None, white_k: float) -> tuple[np.ndarray, dict]:
    """The colour matrix for the filter that the gear setup names, when the stars agree that it was in use; and the
    record for report.json. light: {"camera": gear entry, "filters": [gear entries]} or {"why": ...}."""
    if light is None:
        return matrix, {"used": False, "why": "the camera's gear setup isn't known"}
    if light.get("why"):
        return matrix, {"used": False, "why": light["why"]}
    adj = _fc.adjustment(light["camera"], light["filters"], white_k)
    info = {"used": False, **{k: adj[k] for k in ("filters", "camera", "change", "curves", "why") if k in adj}}
    if not adj["ok"]:
        return matrix, info
    said = _fc.agrees(np.array([r["flux"] for r in rows]), np.array([r["bprp"] for r in rows]), adj)
    info.update({k: said[k] for k in ("drift", "drift_without", "stars")})
    if not said["agrees"]:
        return matrix, {**info, "why": "the stars don't show it" if said["drift"] is not None
                        else "too few stars to check it by"}
    return adj["matrix"] @ matrix, {**info, "used": True}


def calibrate(x: np.ndarray, valid: np.ndarray, sat, wcs, settings: dict, cache_dir: Path | None,
              star_photometry, fetch=None, matrix=None, light: dict | None = None) -> dict:
    """Gains, and the colour matrix to use after them ("matrix"), for a linear picture x in the camera's own
    colours whose plate solve is wcs. star_photometry: finish.star_photometry (passed in to keep this module free
    of finish's imports); fetch: gaia.fetch_catalog (replaceable in tests); matrix: the camera's colour matrix
    (None: it has none, and no filter can be allowed for); light: see _for_the_filter."""
    fs = settings["finish"]
    fetch = fetch or _gaia.fetch_catalog
    fld = field_of(wcs, valid.shape)
    lim = fs.get("photometric_mag_limit") or mag_limit_for(fld["area_deg2"])
    cat = fetch(fld["ra"], fld["dec"], fld["radius_deg"] * 1.02, float(lim), cache_dir)
    if not cat.get("ok"):
        return {"ok": False, "error": cat.get("error", "no catalogue")}
    phot = star_photometry(x, valid, sat, max_stars=600)
    if phot is None:
        return {"ok": False, "error": "fewer than 10 stars detected"}
    rows = match(phot, wcs, cat["stars"])
    white_k = float(fs.get("eye_reference_k", 5800))
    res = gains_from(rows, white_k, int(fs.get("photometric_min_stars", 20)))
    if res["ok"] and matrix is not None:
        m, info = _keeps_white(matrix), {"used": False, "why": "turned off (finish.filter_colour)"}
        if str(fs.get("filter_colour", "auto")).lower() != "off":
            m, info = _for_the_filter(rows, m, light, white_k)
        res.update({"matrix": m.tolist(), "filter": info, **_through(rows, res["gains"], m, white_k)})
    res.update({"catalog": cat.get("source"), "catalog_stars": len(cat["stars"]), "mag_limit": float(lim),
                "field": fld})
    return res


def plot(res: dict, path: Path, size: int = 640) -> str | None:
    """colour_calibration.jpg: each star's expected (Gaia) against measured blue/red colour after
    the calibration; on the line = right. Grey: stars left out."""
    from PIL import Image, ImageDraw, ImageFont
    stars = res.get("stars") or []
    if not stars:
        return None
    g = res["gains"]
    exp = expected_ratios(np.array([s["bprp"] for s in stars]), res["white_k"])
    ce = np.log(exp[:, 1] / exp[:, 0])
    cm = _blue_red(np.array([s["seen"] for s in stars]))
    shown = np.isfinite(cm)
    if not shown.any():
        return None
    stars, ce, cm = [s for s, k in zip(stars, shown, strict=True) if k], ce[shown], cm[shown]
    lo = float(min(np.percentile(ce, 1), np.percentile(cm, 1))) - 0.1
    hi = float(max(np.percentile(ce, 99), np.percentile(cm, 99))) + 0.1
    im = Image.new("RGB", (size, size), (24, 24, 28))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    m = 50

    def px(a, b):
        return (m + (a - lo) / (hi - lo) * (size - 2 * m), size - m - (b - lo) / (hi - lo) * (size - 2 * m))
    d.rectangle([m, m, size - m, size - m], outline=(90, 90, 90))
    d.line([px(lo, lo), px(hi, hi)], fill=(200, 200, 90), width=1)
    for s, a, b in zip(stars, ce, cm, strict=True):
        x, y = px(a, b)
        col = (120, 190, 255) if s.get("used") else (110, 110, 110)
        d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=col)
    d.text((m, 12), f"Photometric colour: {res['n']} of {res['matched']} Gaia stars, "
                    f"R x{g[0]:.3f}  B x{g[2]:.3f}", fill=(230, 230, 230), font=font)
    d.text((m, size - m + 14), "expected blue/red (Gaia BP-RP)  ->  bluer", fill=(180, 180, 180), font=font)
    d.text((6, m - 20), "measured", fill=(180, 180, 180), font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, quality=92)
    return str(path)
