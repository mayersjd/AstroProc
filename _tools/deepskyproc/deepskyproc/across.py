"""A target taken through more than one optics: each optics group's integration lined up on the one with the
widest field, and its brightness and colour matched to it (#1227).

Integrate makes one result per optics group. With integrate.across_optics set to "align", it then measures
how the others sit on the widest field, its base:

1. Image scale: each integration's reference stack carries its plate solve (#1226) or, failing that, the
   image scale its gear and EXIF give it.
2. Where it sits: with both plate-solved, the sky coordinates give the mapping, then the stars refine it;
   else the other's star positions are scaled to the base's image scale and both lists cut to their brightest
   stars, as many per square degree in each, so the neighbouring stars that make the patterns are the same
   ones in both, and matched by their patterns (astrocore.stars.match), also mirrored for an optics that flips
   the picture. The mapping is fitted on the full-resolution star positions.
3. Brightness: each star's whole light, in apertures the same size on the sky in both (twice the base's star
   width, since a short lens draws its stars far larger), so the ratio is the light's and not the star's
   shape. Per colour too: a different filter gives the other optics' stars a different colour, which is
   reported, not corrected.

All of it goes to <combined>/all_optics/details/report.json. With "align", that is all; with "one_scale", one picture
is made from every field as well (combine), in all_optics/ as integrate writes an optics' integration, so finish
takes it too:

4. The grid: the base's image scale, wide enough for every field.
5. Each field resampled onto it (blurred first when drawn smaller, so its finest detail doesn't alias), its
   brightness matched on whole stars and its background on the base's (a plane fitted to their blurred
   difference where both have data, stars clipped).
6. Two bands: the large scales from every field, each weighted by the inverse of its noise there, so the overlap
   is no noisier than the better field; the fine detail the same way from the fields drawn at their own pixel
   size or smaller (a field blown up from coarser pixels has none of its own to give). Each field fades in from
   its edge, so no step shows where one ends.

With "inset", the picture is the base's field instead, at the base's image scale or, with integrate.inset_scale
= "finest", the finest field's (pixels grow with the square of the ratio, so it falls back to the base's when
the picture wouldn't fit in memory). The finer fields then fill in the detail where they cover it: the base,
blown up from coarser pixels, gives its fine detail only where nothing finer does.

With the setting off (the default), nothing here runs.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from astrocore import layout
from astrocore import lensmap
from astrocore import render as _render
from astrocore import stars as _stars
from astrocore.events import write_json
from astrocore.platesolve import WCS

COLOUR_WARN = 0.10           # star colours that differ by more than this between two optics: reported
TOL_PX = 1.5                 # star match tolerance, in the base's half-resolution pixels
LENS_STARS = 60              # stars in common before a distortion between two optics is looked for ...
LENS_PX = 1.0                # ... and it is followed when it moves a corner by this many of the field's own pixels
PATTERN_PARTS = (1.0, 0.7, 0.5, 0.35)    # the star patterns are looked for in these shares of the brightest stars
FEATHER_FRAC = 0.05          # each field's weight fades in over this share of its smaller side ...
FEATHER_MIN_PX = 8           # ... and at least this many pixels of the picture made
BACKGROUND_BLOCK = 16        # the background difference between two fields is fitted on medians of blocks this
                             # many base pixels across
NOISE_PATCH = 384            # the side of the noise drawn through each field's resampling and bands, own pixels
BUFFERS = 12                 # float32 colour pictures the size of the picture made held at once, about


def _stack_report(res: dict) -> dict:
    """The integration's reference stack's report.json: its plate solve (sky) and its image scale."""
    try:
        return json.loads(layout.at(res["reference_dir"], "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return {}


def field_of(res: dict) -> dict:
    """One optics group's integration: its image, shape, image scale ("/px) and plate solve (or None)."""
    srep = _stack_report(res)
    sky = srep.get("sky") or {}
    w = sky.get("wcs")
    wcs = WCS.from_dict(w)
    scale = sky.get("scale_arcsec_px") or srep.get("stack_scale_arcsec_px") or srep.get("image_scale_arcsec_px")
    img = _render.read_float(layout.at(res["out"], "combined_float32.tif"))
    return {"optics": res["optics"], "out": Path(res["out"]), "img": img, "shape": img.shape[:2], "wcs": wcs,
            "scale": float(scale) if scale else None, "scale_from": "plate solve" if w else
            ("gear and EXIF" if scale else None)}


def _lum(img: np.ndarray) -> np.ndarray:
    lum = np.nanmean(img, axis=2) if img.ndim == 3 else img
    return np.nan_to_num(lum.astype(np.float32))


def _detect(lum: np.ndarray, max_stars: int = 600) -> dict:
    return _stars.detect(lum, sigma=6, max_stars=max_stars, valid=lum > 0)


def _from_sky(other: dict, base: dict) -> np.ndarray | None:
    """The mapping from the other integration's pixels to the base's, from their plate solves (2x3)."""
    if other["wcs"] is None or base["wcs"] is None:
        return None
    h, w = other["shape"]
    gx, gy = np.meshgrid(np.linspace(0, w - 1, 7), np.linspace(0, h - 1, 7))
    src = np.column_stack([gx.ravel(), gy.ravel()])
    dst = base["wcs"].world2pix(other["wcs"].pix2world(src))
    return _affine_lsq(src, dst)


def _affine_lsq(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Least-squares rotation, scale, shift and, when the points say so, a mirror (2x3)."""
    flip = np.array([[-1.0, 0, 0], [0, 1.0, 0]])
    best = None
    for mir in (False, True):
        s = _stars.apply(flip, src) if mir else src
        m = _stars.similarity_lsq(s, dst)
        mm = _compose(m, flip) if mir else m
        err = float(np.sqrt(np.mean(np.sum((_stars.apply(mm, src) - dst) ** 2, axis=1))))
        if best is None or err < best[1]:
            best = (mm, err)
    return best[0]


def _compose(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a after b, both 2x3."""
    a3, b3 = np.vstack([a, [0, 0, 1]]), np.vstack([b, [0, 0, 1]])
    return (a3 @ b3)[:2]


def _pairs(m: np.ndarray, src: np.ndarray, dst: np.ndarray, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Three rounds of one-to-one nearest pairs and a refit of the mapping (mirror kept as it is)."""
    from scipy.spatial import cKDTree
    tree = cKDTree(dst)
    pairs = np.zeros((0, 2), int)
    mir = np.linalg.det(m[:, :2]) < 0
    flip = np.array([[-1.0, 0, 0], [0, 1.0, 0]])
    for _ in range(3):
        dist, j = tree.query(_stars.apply(m, src), distance_upper_bound=tol)
        ok = np.isfinite(dist)
        order = np.argsort(dist[ok])
        si, dj = np.nonzero(ok)[0][order], j[ok][order]
        _, first = np.unique(dj, return_index=True)
        pairs = np.column_stack([si[first], dj[first]])
        if len(pairs) < 3:
            break
        s = src[pairs[:, 0]]
        m = (_compose(_stars.similarity_lsq(_stars.apply(flip, s), dst[pairs[:, 1]]), flip) if mir
             else _stars.similarity_lsq(s, dst[pairs[:, 1]]))
    return m, pairs


def _full(st: dict) -> np.ndarray:
    return np.column_stack([st["x"], st["y"]]).astype(np.float64)


def _brightest(st: dict, k: int) -> dict:
    """The k brightest stars of a detect() result (positions only, which is all a match needs)."""
    order = np.argsort(-np.asarray(st["flux"]))[:max(3, k)]
    return {"x": np.asarray(st["x"])[order], "y": np.asarray(st["y"])[order], "count": len(order)}


def _by_pattern(st_o: dict, st_b: dict, other: dict, base: dict, f: float, tol: float, min_matches: int):
    """The mapping found by the stars' patterns alone (2x3, other's pixels -> base's), or None.

    The other's positions are scaled by its image scale to the base's, so a triangle of neighbours has the same
    size in both, and each list cut to the brightest stars so both have as many per square degree: then the
    nearest neighbours that make the triangles are the same stars in both. In a rich field those neighbours are so
    close that a fraction of a pixel changes a triangle's shape, so the brightest few are tried too, whose triangles
    are larger; the mapping that most of all the stars agree on is kept. A mirror is tried too."""
    area_o = other["shape"][0] * other["shape"][1] * other["scale"] ** 2
    area_b = base["shape"][0] * base["shape"][1] * base["scale"] ** 2
    k_o = min(st_o["count"], round(st_b["count"] * area_o / area_b))
    k_b = min(st_b["count"], round(st_o["count"] * area_b / area_o))
    all_o, all_b = _full(_brightest(st_o, k_o)), _full(_brightest(st_b, k_b))
    best = None
    for part in PATTERN_PARTS:
        so, sb = _brightest(st_o, round(part * k_o)), _brightest(st_b, round(part * k_b))
        for sgn in (1.0, -1.0):                         # as it is, and mirrored: the one more stars agree on
            s = {**so, "x": sgn * f * so["x"], "y": f * so["y"]}
            r = _stars.match(s, sb, n_bright=max(so["count"], sb["count"]), tol_px=tol, min_matches=min_matches,
                             scale_range=(0.7, 1.4))
            if r["ok"]:
                m = _compose(r["m"], np.array([[sgn * f, 0, 0], [0, f, 0]]))
                agree = len(_pairs(m, all_o, all_b, tol)[1])
                if best is None or agree > best[0]:
                    best = (agree, m)
    return None if best is None else best[1]


def align(other: dict, base: dict, min_matches: int = 8) -> dict:
    """Where the other integration sits on the base: {"ok", "m" (other's pixels -> base's, 2x3), "how",
    "matches", "rms_px" (base pixels), "scale" (base pixels per other pixel), "rotation_deg", "mirrored",
    "pairs", "st_other", "st_base"} or {"ok": False, "reason"}."""
    if not other["scale"] or not base["scale"]:
        missing = [d["optics"] for d in (other, base) if not d["scale"]]
        return {"ok": False, "reason": f"no image scale for {', '.join(missing)} (no plate solve, gear or EXIF)"}
    f = other["scale"] / base["scale"]                  # base pixels per other pixel, about
    st_b = _detect(_lum(base["img"]), 1500)
    st_o = _detect(_lum(other["img"]), 1500)
    xy_b, xy_o = _full(st_b), _full(st_o)              # each in its own pixels
    if min(st_b["count"], st_o["count"]) < min_matches:
        return {"ok": False, "reason": f"too few stars ({st_o['count']} and {st_b['count']})"}
    tol = 2 * TOL_PX
    m0, how = _from_sky(other, base), "sky coordinates, refined on the stars"
    if m0 is None:
        how = "the stars, at one image scale"
        m0 = _by_pattern(st_o, st_b, other, base, f, tol, min_matches)
        if m0 is None:
            return {"ok": False, "reason": "no star pattern in common (and no plate solve for both)"}
        how += ", mirrored" if np.linalg.det(m0[:, :2]) < 0 else ""
    m, pairs = _pairs(m0, xy_o, xy_b, tol * 2)
    if len(pairs) < min_matches:
        return {"ok": False, "reason": f"only {len(pairs)} stars matched"}
    m, pairs = _pairs(m, xy_o, xy_b, tol)
    if len(pairs) < min_matches:
        return {"ok": False, "reason": f"only {len(pairs)} stars matched"}
    m, pairs, lens = _bent(m, pairs, xy_o, xy_b, other["shape"], base["shape"])
    d = (_stars.apply(m, xy_o[pairs[:, 0]]) if lens is None else
         lensmap.forward(m, lens, xy_o[pairs[:, 0]])) - xy_b[pairs[:, 1]]
    rms = float(np.sqrt(np.mean(np.sum(d ** 2, axis=1))))
    if rms > TOL_PX:
        return {"ok": False, "reason": f"the stars agree only to {rms:.1f} px"}
    a = m[:, :2]
    det = float(np.linalg.det(a))
    rot = math.degrees(math.atan2(a[1, 0], a[0, 0])) if det > 0 else math.degrees(math.atan2(-a[1, 0], -a[0, 0]))
    return {"ok": True, "m": m, "lens": lens, "how": how, "matches": int(len(pairs)),
            "rms_px": rms, "scale": math.sqrt(abs(det)),
            "rotation_deg": rot, "mirrored": det < 0, "pairs": pairs, "xy_other": xy_o, "xy_base": xy_b,
            "st_other": st_o, "st_base": st_b}


def _bent(m: np.ndarray, pairs: np.ndarray, xy_o: np.ndarray, xy_b: np.ndarray, shape_o, shape_b) -> tuple:
    """(mapping, pairs, lens): the two optics' distortions against each other (lensmap), when the stars show one;
    else as given, with None. Two optics have few stars in common, and their pictures different star shapes, so
    more of them are asked for than when frames of one optics are lined up."""
    if len(pairs) < LENS_STARS:
        return m, pairs, None
    if np.linalg.det(m[:, :2]) < 0:                     # lensmap knows no mirror: the other's picture is flipped first
        w = shape_o[1] - 1
        flip = np.array([[-1.0, 0, w], [0, 1.0, 0]])
        got = lensmap.fit(_stars.apply(flip, xy_o), xy_b, _compose(m, flip), shape_o, shape_b, tol_px=TOL_PX)
        if not _worth(got):
            return m, pairs, None
        lens = {**got["lens"], "x": [-v for v in got["lens"]["x"]]}
        return _compose(got["m"], flip), got["pairs"], lens
    got = lensmap.fit(xy_o, xy_b, m, shape_o, shape_b, tol_px=TOL_PX)
    return (got["m"], got["pairs"], got["lens"]) if _worth(got) else (m, pairs, None)


def _worth(got: dict) -> bool:
    return got["lens"] is not None and got["lens"]["max_px"] >= LENS_PX


def brightness(other: dict, base: dict, al: dict) -> dict:
    """The other integration's brightness against the base's, from the whole light of the stars both show,
    unsaturated in both: per colour and for the light, the ratio for a star's light and for a pixel once
    resampled onto the base's grid, and how far the star colours differ."""
    pr = al["pairs"]
    ok = (~al["st_other"]["sat"][pr[:, 0]]) & (~al["st_base"]["sat"][pr[:, 1]])
    pr = pr[ok][np.argsort(-al["st_base"]["flux"][pr[ok][:, 1]])][:80]
    if len(pr) < 5:
        return {"stars": int(len(pr)), "note": "fewer than 5 unsaturated stars in common"}
    fw = float(np.nanmedian(al["st_base"]["fwhm"][pr[:, 1]]))
    r_b = float(np.clip(2.0 * (fw if math.isfinite(fw) else 3.0), 3.0, 40.0))
    r_o = r_b / al["scale"]
    xb, xo = al["xy_base"][pr[:, 1]], al["xy_other"][pr[:, 0]]
    ib, io = base["img"], other["img"]
    both_rgb = ib.ndim == 3 and io.ndim == 3 and ib.shape[2] == io.shape[2]
    planes = ([(ib[..., c], io[..., c]) for c in range(ib.shape[2])] if both_rgb
              else [(_lum(ib), _lum(io))])
    out = {"stars": int(len(pr)), "aperture_px": {"base": round(r_b, 2), "other": round(r_o, 2)}}
    ratios = []
    for pb, po in planes:
        fb = _stars.aperture_flux(np.nan_to_num(pb), xb[:, 0], xb[:, 1], r_b)
        fo = _stars.aperture_flux(np.nan_to_num(po), xo[:, 0], xo[:, 1], r_o)
        g = np.isfinite(fb) & np.isfinite(fo) & (fb > 0) & (fo > 0)
        ratios.append(float(np.median(fb[g] / fo[g])) if g.sum() >= 5 else float("nan"))
    if all(math.isfinite(r) for r in ratios):
        lum = float(np.median(ratios))
        rel = [r / lum for r in ratios]
        out.update({"star_light_ratio": round(lum, 5), "per_colour": [round(r, 5) for r in ratios],
                    "pixel_factor": round(lum / al["scale"] ** 2, 6),
                    "colour_difference": round(max(abs(x - 1) for x in rel), 4)})
    return out


def overlap(other: dict, base: dict, m: np.ndarray) -> dict:
    """How much of each field the other covers: the share of the other's field on the base, and of the
    base's field under the other."""
    h, w = other["shape"]
    hb, wb = base["shape"]
    gx, gy = np.meshgrid(np.linspace(0, w - 1, 60), np.linspace(0, h - 1, 60))
    p = _stars.apply(m, np.column_stack([gx.ravel(), gy.ravel()]))
    inside = (p[:, 0] >= -0.5) & (p[:, 0] <= wb - 0.5) & (p[:, 1] >= -0.5) & (p[:, 1] <= hb - 0.5)
    det = abs(float(np.linalg.det(m[:, :2])))
    share = float(inside.mean())
    return {"of_other_on_base": round(share, 4), "of_base_covered": round(min(1.0, share * w * h * det / (wb * hb)), 4)}


# ---------------------------------------------------------------- one picture from every optics (#1227)
def _covered(d: dict) -> np.ndarray:
    """Where the integration has data: its maps.npz's covered map, else where it isn't empty."""
    try:
        return _render.load_npz(layout.at(d["out"], "maps.npz"))["covered"].astype(bool)
    except (OSError, KeyError, ValueError):
        img = d["img"]
        return np.isfinite(img).all(axis=2) & (np.nan_to_num(img).sum(axis=2) != 0) if img.ndim == 3 else \
            np.isfinite(img) & (img != 0)


def _corners(m: np.ndarray, shape) -> np.ndarray:
    h, w = shape
    return _stars.apply(m, np.array([[-0.5, -0.5], [w - 0.5, -0.5], [w - 0.5, h - 0.5], [-0.5, h - 0.5]]))


def _grid(mode: str, base: dict, others: list[tuple[dict, dict]], settings: dict) -> dict:
    """The picture made: its size and the mapping from the base's pixels to its own (2x3), with k its pixels
    per base pixel. One scale: the base's image scale, wide enough for every field. Inset: the base's field, at
    its image scale or (integrate.inset_scale = "finest") the finest field's, when that fits in memory."""
    hb, wb = base["shape"]
    if mode == "inset":
        k, why = 1.0, "the base's field and image scale"
        if settings["integrate"].get("inset_scale", "base") == "finest":
            finest = max(1.0, max(1.0 / row["scale"] for _, row in others))
            shape = (int(round(hb * finest)), int(round(wb * finest)))
            fits, need = _fits_in_memory(shape)
            if fits:
                k, why = finest, f"the base's field at the finest field's image scale ({finest:.2f}x the base's pixels)"
            else:
                why = (f"the base's field and image scale: the finest field's scale ({shape[1]} x {shape[0]} px) "
                       f"doesn't fit in memory ({need})")
        return {"k": k, "t": np.array([[k, 0, (k - 1) / 2], [0, k, (k - 1) / 2]]),
                "shape": (int(round(hb * k)), int(round(wb * k))), "why": why}
    pts = [_corners(np.array([[1.0, 0, 0], [0, 1.0, 0]]), base["shape"])]
    pts += [_corners(row["m"], d["shape"]) for d, row in others]
    p = np.vstack(pts)
    x0, y0 = np.floor(p.min(axis=0) + 0.5)
    x1, y1 = np.ceil(p.max(axis=0) - 0.5)
    return {"k": 1.0, "t": np.array([[1.0, 0, -x0], [0, 1.0, -y0]]),
            "shape": (int(y1 - y0 + 1), int(x1 - x0 + 1)), "why": "the base's image scale, every field kept"}


def _fits_in_memory(shape) -> tuple[bool, str]:
    from astrocore import resources
    need = float(shape[0] * shape[1] * 3 * 4 * BUFFERS)
    avail = resources.available_ram()
    if avail is None:
        return True, ""
    room = resources.memory_to_use(avail)
    return need <= room, f"about {resources.gb(need)} needed, {resources.gb(room)} free"


def _warp(img: np.ndarray, m: np.ndarray, shape, s: float, interp: int, lens: dict | None = None) -> np.ndarray:
    """img (own pixels) onto the picture made (m: own -> picture, s its pixels per own pixel; lens: the offset to
    its inverse, on the picture's grid). A field drawn smaller is blurred first, so its finest detail doesn't alias."""
    import cv2
    a = np.nan_to_num(img.astype(np.float32))
    if s < 0.95:
        sig = 0.5 * math.sqrt(1.0 / (s * s) - 1.0)
        a = cv2.GaussianBlur(a, (0, 0), sig)
    h, w = shape
    if lens is not None:
        mx, my = lensmap.maps(m, lens, w, 0, h)
        planes = [a[..., c] for c in range(a.shape[2])] if a.ndim == 3 else [a]
        out = [cv2.remap(np.ascontiguousarray(p), mx, my, interp, borderMode=cv2.BORDER_CONSTANT) for p in planes]
        return np.dstack(out) if a.ndim == 3 else out[0]
    if a.ndim == 3:
        return np.dstack([cv2.warpAffine(np.ascontiguousarray(a[..., c]), m, (w, h), flags=interp,
                                         borderMode=cv2.BORDER_CONSTANT) for c in range(a.shape[2])])
    return cv2.warpAffine(a, m, (w, h), flags=interp, borderMode=cv2.BORDER_CONSTANT)


def _on_grid(lens: dict | None, g: dict) -> dict | None:
    """A field's lens offset, measured at the base's pixels, for the pixels of the picture made (k per base pixel,
    shifted)."""
    if lens is None:
        return None
    k, t = g["k"], np.asarray(g["t"])
    return {**lens, "centre": (k * np.asarray(lens["centre"]) + t[:, 2]).tolist(), "scale": lens["scale"] * k}


def _blur(a: np.ndarray, sig: float) -> np.ndarray:
    import cv2
    return cv2.GaussianBlur(a, (0, 0), max(sig, 0.3))


def _background_fit(diff: np.ndarray, mask: np.ndarray, sky: np.ndarray, block: int) -> np.ndarray:
    """A plane a + b x + c y fitted to the difference between two fields where both have data: per colour, the
    background the other field has that the base doesn't (another sky, another gradient). Fitted on the
    medians of blocks, which a star doesn't move, and clipped, so a nebula's edge doesn't either."""
    h, w = mask.shape
    nby, nbx = h // block, w // block
    xs, ys, vals = [], [], []
    for by in range(nby):
        for bx in range(nbx):
            sl = (slice(by * block, (by + 1) * block), slice(bx * block, (bx + 1) * block))
            mk = sky[sl] & mask[sl]
            if mask[sl].mean() < 0.9 or mk.mean() < 0.15:
                continue
            xs.append((bx + 0.5) * block / w)
            ys.append((by + 0.5) * block / h)
            vals.append(np.median(diff[sl][mk], axis=0))
    if len(vals) < 6:
        return np.zeros((diff.shape[2], 3))
    x, y, v = np.array(xs), np.array(ys), np.array(vals)
    a = np.column_stack([np.ones_like(x), x, y])
    planes = []
    for c in range(diff.shape[2]):
        vc = v[:, c].astype(np.float64)
        keep = np.isfinite(vc)
        coef = np.zeros(3)
        for _ in range(4):
            if keep.sum() < 6:
                break
            coef = np.linalg.lstsq(a[keep], vc[keep], rcond=None)[0]
            r = vc - a @ coef
            sd = 1.4826 * np.median(np.abs(r[keep] - np.median(r[keep])))
            keep = np.isfinite(vc) & (np.abs(r) < 3 * max(sd, 1e-12))
        planes.append(coef)
    return np.array(planes)


def _sky_only(lum: np.ndarray, cov: np.ndarray, sigma: float, block: int) -> np.ndarray:
    """Where a field shows only sky: not within 2 px of light more than twice its noise above its block's
    median (a star's core and the near part of its wings)."""
    import cv2
    h, w = lum.shape
    nby, nbx = max(1, h // block), max(1, w // block)
    med = np.zeros((nby, nbx), np.float32)
    for by in range(nby):
        for bx in range(nbx):
            sl = (slice(by * block, (by + 1) * block), slice(bx * block, (bx + 1) * block))
            v = lum[sl][cov[sl]]
            med[by, bx] = np.median(v) if v.size else 0.0
    bg = cv2.resize(med, (w, h), interpolation=cv2.INTER_LINEAR)
    bright = ((lum - bg) > 2.0 * sigma).astype(np.uint8)
    return cov & (cv2.dilate(bright, np.ones((5, 5), np.uint8)) == 0)


def _plane(coef: np.ndarray, shape) -> np.ndarray:
    h, w = shape
    x = (np.arange(w, dtype=np.float32) / w)[None, :]
    y = (np.arange(h, dtype=np.float32) / h)[:, None]
    return np.dstack([(c[0] + c[1] * x + c[2] * y).astype(np.float32) for c in coef])


def _feather(cov: np.ndarray, frac_side: float) -> np.ndarray:
    """0 at the field's edge, rising to 1 over FEATHER_FRAC of its smaller side (at least FEATHER_MIN_PX)."""
    import cv2
    width = max(FEATHER_MIN_PX, FEATHER_FRAC * frac_side)
    d = cv2.distanceTransform(cov.astype(np.uint8), cv2.DIST_L2, 5)
    return np.clip(d / width, 0.0, 1.0).astype(np.float32)


def _residual_spread(lum: np.ndarray, mask: np.ndarray) -> float:
    """The spread of a picture's light around its 5 px median: noise, with stars and nebulae left out."""
    import cv2
    r = lum.astype(np.float32) - cv2.medianBlur(lum.astype(np.float32), 5)
    v = r[mask]
    if v.size < 100:
        return float("nan")
    for _ in range(3):
        sd = 1.4826 * np.median(np.abs(v - np.median(v)))
        v = v[np.abs(v - np.median(v)) < 5 * sd]
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


_UNIT: dict = {}


def _unit_noise() -> np.ndarray:
    """White noise of spread 1 in three colours, the same each time."""
    if "n" not in _UNIT:
        _UNIT["n"] = np.random.default_rng(1227).normal(0, 1, (NOISE_PATCH, NOISE_PATCH, 3)).astype(np.float32)
    return _UNIT["n"]


def _own_noise(img: np.ndarray, cov: np.ndarray) -> float:
    """A field's noise per own pixel and colour: its light's spread around the median, against the same
    measure of white noise of spread 1."""
    a = np.nan_to_num(img.astype(np.float32))
    lum = a.mean(axis=2) if a.ndim == 3 else a
    import cv2
    inner = cv2.erode(cov.astype(np.uint8), None, iterations=4) > 0
    u = _unit_noise()
    return _residual_spread(lum, inner) / _residual_spread(u.mean(axis=2), np.ones(u.shape[:2], bool))


def _band_noise(s: float, split: float) -> np.ndarray:
    """The light's noise in each band (large scales, fine detail) of a field of white noise of spread 1 per own
    pixel and colour, drawn at s picture pixels per own pixel: the same resampling and bands as the field."""
    import cv2
    u = _unit_noise()
    n = int(NOISE_PATCH * s)
    m = np.array([[s, 0, (s - 1) / 2], [0, s, (s - 1) / 2]])
    w = _warp(u, m, (n, n), s, cv2.INTER_CUBIC if s >= 0.95 else cv2.INTER_LINEAR)
    lo = _blur(w, split)
    hi = w - lo
    c = max(4, int(4 * split), int(3 * s))
    sl = (slice(c, n - c), slice(c, n - c))
    return np.array([float(np.std(lo[sl].mean(axis=2))), float(np.std(hi[sl].mean(axis=2)))])


def combine(mode: str, base: dict, others: list[tuple[dict, dict]], settings: dict, rep) -> dict:
    """One picture from the base and every field lined up on it: each resampled onto the picture's grid, its
    brightness matched on whole stars and its background on the base's, and all combined in two bands. The
    large scales are each field's inverse-variance mean, so the overlap is no noisier than the better field;
    the fine detail comes from the fields drawn at their own pixel size or larger, the same way, so a field
    blown up from coarser pixels only fills in where nothing finer covers. Each field fades in from its edge,
    so no step shows where one ends."""
    import cv2
    g = _grid(mode, base, others, settings)
    if "doesn't fit in memory" in g["why"]:
        rep.warning(f"all optics (inset): {g['why']}")
    ok, why = _fits_in_memory(g["shape"])
    if not ok:
        return {"ok": False, "reason": f"the picture ({g['shape'][1]} x {g['shape'][0]} px) doesn't fit in memory "
                                       f"({why})"}
    t, k, shape = g["t"], g["k"], g["shape"]
    items = [(base, np.array([[1.0, 0, 0], [0, 1.0, 0]]), 1.0, 1.0, None)]
    for d, row in others:
        items.append((d, row["m"], row["scale"], row["pixel_factor"], _on_grid(row.get("lens"), g)))
    layers = []
    for d, m_own, sc, factor, lens in items:
        m = _compose(t, m_own)
        s = k * sc                                   # the picture's pixels per the field's own pixel
        interp = cv2.INTER_CUBIC if s >= 0.95 else cv2.INTER_LINEAR
        img = _warp(d["img"], m, shape, s, interp, lens) * np.float32(factor)
        cov = _warp(_covered(d).astype(np.float32), m, shape, 1.0, cv2.INTER_LINEAR, lens) > 0.999
        if img.ndim == 2:
            img = np.repeat(img[..., None], 3, axis=2)
        side = min(d["shape"]) * s
        layers.append({"optics": d["optics"], "img": img, "cov": cov, "s": s, "feather": _feather(cov, side),
                       "sigma": factor * _own_noise(d["img"], _covered(d))})
    # the background each other field has that the base doesn't: matched on the base's, over their overlap
    b0 = layers[0]
    block = max(8, int(round(BACKGROUND_BLOCK * k)))
    split = max(1.0, max(la["s"] for la in layers))
    for la in layers:
        la["bands"] = la["sigma"] * _band_noise(la["s"], split)
        la["sky"] = _sky_only(la["img"].mean(axis=2), la["cov"], float(np.hypot(*la["bands"])), block)
    for la in layers[1:]:
        both = la["cov"] & b0["cov"]
        if both.sum() < 12 * block * block:
            continue
        coef = _background_fit(la["img"] - b0["img"], both, la["sky"] & b0["sky"], block)
        la["img"] -= _plane(coef, shape)
        la["img"][~la["cov"]] = 0
        la["background"] = [round(float(c[0]), 6) for c in coef]
    # two bands: the large scales from every field, the fine detail from the fields drawn at their own pixels
    lo_num = np.zeros(shape + (3,), np.float32)
    hi_num = np.zeros(shape + (3,), np.float32)
    lo_den = np.zeros(shape, np.float32)
    hi_den = np.zeros(shape, np.float32)
    noise = []
    for la in layers:
        lo = _blur(la["img"], split)
        hi = la["img"] - lo
        n_lo, n_hi = (float(x) for x in la["bands"])
        fine = la["s"] <= 1.05
        w_lo = la["feather"] / max(n_lo, 1e-12) ** 2 if math.isfinite(n_lo) else la["feather"] * 0
        w_hi = (la["feather"] / max(n_hi, 1e-12) ** 2 if math.isfinite(n_hi) else la["feather"] * 0) if fine \
            else la["feather"] * 1e-12
        w_lo, w_hi = w_lo * la["cov"], w_hi * la["cov"]
        lo_num += lo * w_lo[..., None]
        lo_den += w_lo
        hi_num += hi * w_hi[..., None]
        hi_den += w_hi
        noise.append({"optics": la["optics"], "large_scales": round(float(n_lo), 7),
                      "fine_detail": round(float(n_hi), 7),
                      "drawn_at": round(la["s"], 4), "fine_detail_used": fine,
                      **({"background_removed": la["background"]} if "background" in la else {})})
        la["img"] = None
    with np.errstate(invalid="ignore", divide="ignore"):
        pic = lo_num / lo_den[..., None] + np.where(hi_den[..., None] > 0, hi_num / hi_den[..., None], 0)
    valid = lo_den > 0
    pic[~valid] = 0
    pic = np.nan_to_num(pic).astype(np.float32)
    covered = [la["cov"] for la in layers]
    depth = np.sum([c.astype(np.float32) for c in covered], axis=0)
    return {"ok": True, "picture": pic, "valid": valid, "depth": depth, "grid": g, "fields": noise}


def _sky_of(base: dict, g: dict) -> dict:
    """The base's plate solve carried onto the picture made (its pixels: k times the base's, shifted)."""
    w = base["wcs"]
    if w is None:
        return {}
    from astrocore.chart import wcs_header
    return wcs_header(w.scaled(g["k"], np.asarray(g["t"])[:, 2]))


def write_picture(res: dict, base: dict, out: Path, settings: dict, mode: str, results: list[dict]) -> dict:
    """The picture made, as integrate writes one optics' integration, so finish takes it like any other:
    combined_float32.tif, combined.fits, maps.npz (weight, covered) and previews; {"images", "stacks" (for
    report.json: the base's reference stack stays the reference when the picture keeps the base's image
    scale, so finish takes its camera and scale), "total_exposure_s"}."""
    from astrocore import render as R
    ins = settings["integrate"]
    outs = ins.get("outputs", {})
    d = out / "all_optics"
    d.mkdir(parents=True, exist_ok=True)
    pic, valid, depth = res["picture"], res["valid"], res["depth"]
    images = []
    if outs.get("float32", True):
        images.append(R.write_float(layout.to(d, "combined_float32.tif"), pic))
    stacks = []
    total = 0.0
    for r in results:
        try:
            rep = json.loads(layout.at(r["out"], "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError):
            continue
        total += float(rep.get("total_exposure_s") or 0)
        for s in rep.get("stacks", []):
            s = dict(s)
            s["optics"] = r["optics"]
            if r["optics"] != base["optics"] or res["grid"]["k"] != 1.0:
                s.pop("is_reference", None)
            stacks.append(s)
    keys = {"OBJECT": settings.get("_object_name"), "EXPTIME": total, "PROGRAM": "deepskyproc",
            "NOTE": f"{mode}: {', '.join(r['optics'] for r in results)}"}
    keys.update(_sky_of(base, res["grid"]))
    if outs.get("fits", True):
        images.append(R.write_fits(layout.to(d, "combined.fits"), pic, keys))
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = depth / max(float(np.percentile(depth[valid], 99)) if valid.any() else 1.0, 1e-30)
    np.savez_compressed(layout.to(d, "maps.npz"), weight=np.clip(rel, 0, 4).astype(np.float16), covered=valid)
    pv = R.previews(pic, valid, settings["render"], d, "preview", ins.get("jpeg_quality", 95),
                    outs.get("tiff16", True))
    images += pv["images"]
    return {"images": images, "stacks": stacks, "total_exposure_s": total}


def _line_up(d: dict, base: dict, settings: dict, mode: str, rep, rows: list, others: list) -> None:
    """One optics group lined up and matched on the base: its row of the report, and, when its brightness
    could be matched, its place in the picture (others)."""
    al = align(d, base, settings["integrate"]["min_star_matches"])
    row = {"optics": d["optics"], "image_scale_arcsec_px": d["scale"], "scale_from": d["scale_from"]}
    if not al["ok"]:
        rep.warning(f"{d['optics']}: could not be lined up on {base['optics']} ({al['reason']})")
        rows.append({**row, "aligned": False, "reason": al["reason"]})
        return
    br = brightness(d, base, al)
    ov = overlap(d, base, al["m"])
    row.update({"aligned": True, "how": al["how"], "matrix_to_base": np.round(al["m"], 8).tolist(),
                "scale_to_base": round(al["scale"], 6), "rotation_deg": round(al["rotation_deg"], 4),
                **({"distortion_px": al["lens"]["max_px"]} if al["lens"] else {}),
                "mirrored": al["mirrored"], "stars_matched": al["matches"], "rms_px": round(al["rms_px"], 4),
                "brightness": br, "overlap": ov})
    rep.info(f"{d['optics']} on {base['optics']}: {al['matches']} stars, {al['rms_px']:.2f} px rms, "
             f"its pixel {al['scale']:.3f} of the base's, turned {al['rotation_deg']:.2f} deg; "
             f"covers {100 * ov['of_base_covered']:.0f}% of the base ({al['how']})")
    if (br.get("colour_difference") or 0) > COLOUR_WARN:
        rep.warning(f"{d['optics']}: its stars' colours differ from {base['optics']}'s by "
                    f"{100 * br['colour_difference']:.0f}% (a different filter?): matched on the light only")
    rows.append(row)
    if br.get("pixel_factor"):
        others.append((d, {"m": al["m"], "lens": al["lens"], "scale": al["scale"], "pixel_factor": br["pixel_factor"]}))
    elif mode != "align":
        rep.warning(f"{d['optics']}: left out of the picture: its brightness couldn't be matched "
                    f"({br.get('note', 'too few stars')})")


def _picture(mode: str, base: dict, others: list, ok: list, out: Path, settings: dict, rep, report: dict) -> None:
    """The one picture of a mode other than align, into all_optics, and what the report says of it."""
    if not others:
        rep.warning("all optics: no picture made: no other optics lined up and matched on the base")
        report["picture"] = {"mode": mode, "made": False, "reason": "no other optics lined up and matched"}
        return
    made = combine(mode, base, others, settings, rep)
    if not made["ok"]:
        rep.warning(f"all optics: no picture made: {made['reason']}")
        report["picture"] = {"mode": mode, "made": False, "reason": made["reason"]}
        return
    w = write_picture(made, base, out, settings, mode, [r for r in ok if r["optics"] in
                                                       {base["optics"], *(d["optics"] for d, _ in others)}])
    g = made["grid"]
    report["picture"] = {"mode": mode, "shape": list(g["shape"]), "pixels_per_base_pixel": g["k"],
                         "image_scale_arcsec_px": round(base["scale"] / g["k"], 5) if base["scale"] else None,
                         "grid": g["why"], "fields": made["fields"]}
    report.update({"stacks": w["stacks"], "total_exposure_s": w["total_exposure_s"]})
    report["images"] = w["images"]
    rep.info(f"all optics ({mode.replace('_', ' ')}): {g['shape'][1]} x {g['shape'][0]} px from "
             f"{1 + len(others)} fields; {g['why']}")


def run(results: list[dict], out: Path, settings: dict, rep) -> dict | None:
    """Every optics group's integration lined up and matched on the widest field's, into
    out/all_optics/details/report.json; None when fewer than two optics groups were integrated."""
    ok = [r for r in results if r.get("status") == "ok"]
    if len(ok) < 2:
        return None
    mode = settings["integrate"].get("across_optics", "align")
    fields = [field_of(r) for r in ok]
    known = [d for d in fields if d["scale"]]
    base = max(known or fields, key=lambda d: d["shape"][0] * d["shape"][1] * (d["scale"] or 1) ** 2)
    rows = []
    others = []                  # (field, its mapping, image scale and brightness on the base): for the picture
    for d in fields:
        if d is not base:
            _line_up(d, base, settings, mode, rep, rows, others)
    report = {"base": base["optics"], "base_image_scale_arcsec_px": base["scale"], "base_scale_from":
              base["scale_from"], "base_shape": list(base["shape"]), "others": rows, "mode": mode}
    (out / "all_optics").mkdir(parents=True, exist_ok=True)
    if mode != "align":
        _picture(mode, base, others, ok, out, settings, rep, report)
    write_json(layout.to(out / "all_optics", "report.json"), report)
    return report
