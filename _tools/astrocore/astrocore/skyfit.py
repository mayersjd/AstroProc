"""A plate solve made to follow the lens: the distortion that a flat projection leaves out, from the picture's own
stars and Gaia's (#1308).

ASTAP's solution is a flat picture of the sky (a gnomonic projection). A lens or a telescope draws a star a little
further out or in than that, most in the corners. refine() pairs the picture's stars with the catalogue's and fits
the difference with a polynomial of degree 2 or 3, by the same method that lines up frames (lensmap): it is used
only when stars left out of the fit land clearly closer with it, when it is well determined over the whole
picture, and when it moves a star somewhere by LEAST_PX or more. Otherwise the flat solution stays as it was.

The polynomial goes into the coordinates themselves (platesolve.WCS.sip), written in files as the SIP convention
has it, so that everything which uses the coordinates follows the lens, other programs too.
"""
from __future__ import annotations

import numpy as np

from . import lensmap
from .platesolve import WCS

MAX_STARS = 1500             # the picture's brightest stars
FIELD_MARGIN = 1.1           # the catalogue's circle against the picture's, so that the next step finds it in the cache
SKY_TOL_PX = 4.0             # how far from the flat solution a star is looked for at first, in the middle of the picture
LEAST_PX = 0.3               # a bend that moves no star further than this isn't one: a few close pairs of stars look like it


def refine(wcs: WCS, xy: np.ndarray, radec: np.ndarray, shape) -> tuple[WCS, dict]:
    """The solution with the lens's distortion, and what was found: {"used", "stars", "rms_px", "flat_rms_px"} and,
    when it is used, "degree" and "max_px" (how far the lens moves a star at most, against the best flat solution);
    else "why" not, and the solution is `wcs` itself.

    xy: the picture's stars (full-resolution pixels); radec: catalogue stars (degrees), about as deep as those."""
    xy, radec = np.asarray(xy, np.float64).reshape(-1, 2), np.asarray(radec, np.float64).reshape(-1, 2)
    flat = WCS.from_dict({**wcs.as_dict(), "sip": None})
    h, w = shape[:2]
    least = lensmap.MIN_STARS[min(lensmap.DEGREES)]
    ideal = flat.world2pix(radec) if len(radec) else radec
    near = np.all((ideal > -0.02 * max(h, w)) & (ideal < np.array([w, h]) + 0.02 * max(h, w)), axis=1)
    ideal = ideal[near]
    if len(xy) < least or len(ideal) < least:
        return wcs, {"used": False, "stars": int(min(len(xy), len(ideal))), "why": "too few stars"}
    m = _first(ideal, xy)
    got = lensmap.fit(ideal, xy, m, shape, shape, tol_px=SKY_TOL_PX / 2)
    n = len(got["pairs"]) if got.get("lens") else 0
    if not n:
        return wcs, {"used": False, "stars": int(len(xy)), "flat_rms_px": _r(got["rms_similarity"]),
                     "why": "the flat solution fits as well"}
    if got["lens"]["max_px"] < LEAST_PX:
        return wcs, {"used": False, "stars": n, "flat_rms_px": _r(got["rms_similarity"]), "why": "the flat solution fits as well"}
    out = _with_lens(flat, got["m"], got["lens"], shape)
    if out is None:
        return wcs, {"used": False, "stars": n, "why": "the solution's reference point is far off the picture"}
    return out, {"used": True, "stars": n, "degree": got["lens"]["degree"], "rms_px": _r(got["rms"]),
                 "flat_rms_px": _r(got["rms_similarity"]), "max_px": got["lens"]["max_px"]}


def follow_lens(wcs: WCS, lum: np.ndarray, settings: dict, cache_dir, rep=None, valid: np.ndarray | None = None,
                fetch=None, name: str = "", halved: bool = False) -> tuple[WCS, dict]:
    """refine() for a solved picture (its light, full resolution unless `halved`): its stars are found, and Gaia's
    fetched (or taken from cache_dir). With platesolve.distortion "off", without the catalogue or when anything goes wrong the
    solution stays as it is, and the reason is in the answer's "why"."""
    if str(settings.get("platesolve", {}).get("distortion", "auto")).lower() in ("off", "false"):
        return wcs, {"used": False, "why": "turned off (platesolve.distortion)"}
    try:
        from . import gaia, photocolour
        from .frames import block_mean
        from .stars import detect
        fld = photocolour.field_of(wcs, lum.shape)
        got = (fetch or gaia.fetch_catalog)(fld["ra"], fld["dec"], fld["radius_deg"] * FIELD_MARGIN,
                                            float(photocolour.mag_limit_for(fld["area_deg2"])), cache_dir)
        if not got.get("ok"):
            return wcs, {"used": False, "why": f"no star catalogue ({got.get('error', 'no answer')})"}
        a, ok = np.nan_to_num(lum.astype(np.float32)), valid
        if not halved:
            a, ok = block_mean(a, 2), None if valid is None else block_mean(valid.astype(np.float32), 2) > 0.99
        st = detect(a, sigma=8, max_stars=MAX_STARS, valid=ok)
        xy = np.column_stack([st["x"], st["y"]])
        out, info = refine(wcs, xy if halved else 2 * xy + 0.5,
                           np.array([[s["ra"], s["dec"]] for s in got["stars"]]), lum.shape)
    except Exception as e:  # noqa: BLE001 - the flat solution is there: never lose it over its corners
        return wcs, {"used": False, "why": f"{type(e).__name__}: {e}"}
    if rep and info["used"]:
        rep.info(f"{name + ': ' if name else ''}the plate solve follows the lens: it moves stars by up to "
                 f"{info['max_px']:.1f} px ({info['stars']} Gaia stars within {info['rms_px']:.2f} px, "
                 f"{info['flat_rms_px']:.2f} without)")
    return out, info


def _r(v: float) -> float | None:
    return round(float(v), 3) if np.isfinite(v) else None


def _first(ideal: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """The similarity from the catalogue's places to the stars', from the pairs that are close already."""
    from scipy.spatial import cKDTree

    from . import stars as _stars
    m = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    tree = cKDTree(xy)
    for tol in (2 * SKY_TOL_PX, SKY_TOL_PX, SKY_TOL_PX):
        p = _stars.apply(m, ideal)
        d, i = tree.query(p, distance_upper_bound=tol)
        ok = np.isfinite(d)
        if ok.sum() < 6:
            break
        step = xy[i[ok]] - p[ok]
        mid = np.median(step, axis=0)                      # a wrong partner is as likely on one side as on another
        good = np.hypot(*(step - mid).T) < tol / 2
        if good.sum() < 6:
            break
        m = _stars.similarity_lsq(ideal[ok][good], xy[i[ok]][good])
    return m


def _with_lens(flat: WCS, m: np.ndarray, lens: dict, shape) -> WCS | None:
    """The mapping "picture to flat place", a similarity and a polynomial round the picture's middle, as SIP has it:
    round the pixel where the reference point of the sky now lies, a matrix and the terms of degree 2 and up. None
    when that point is too far off the picture for the polynomial."""
    inv = lensmap._invert(m)
    degree, half = int(lens["degree"]), 0.5 * float(max(shape[:2]))

    def place(p):                                          # where picture position p would be without the lens
        return p @ inv[:, :2].T + inv[:, 2] + lensmap.offset(lens, p)

    ref = lensmap.forward(m, lens, flat.crpix[None, :], rounds=20)[0]
    if not np.hypot(*(place(ref[None, :])[0] - flat.crpix)) < 1e-3:
        return None
    # the same polynomial with ref as its zero: exact, as it is fitted on more points than it has terms
    g = np.linspace(-half, half, degree + 3)
    uv = np.column_stack([np.repeat(g, len(g)), np.tile(g, len(g))])
    pw = [(i, j) for i in range(degree + 1) for j in range(degree + 1 - i)]
    t = np.column_stack([(uv[:, 0] / half) ** i * (uv[:, 1] / half) ** j for i, j in pw])
    c = np.linalg.lstsq(t, place(uv + ref), rcond=None)[0] / np.array([half ** (i + j) for i, j in pw])[:, None]
    jac = np.column_stack([c[pw.index((1, 0))], c[pw.index((0, 1))]])
    bend = np.linalg.solve(jac, c.T).T
    sip = {"order": degree, **{key: [[i, j, float(bend[n, k])] for n, (i, j) in enumerate(pw) if i + j >= 2]
                               for k, key in enumerate("ab")}}
    d = flat.as_dict()
    return WCS(*d["crval"], *(ref + 1.0), flat.cd @ jac, sip)
