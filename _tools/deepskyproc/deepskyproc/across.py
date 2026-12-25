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

All of it goes to <combined>/all_optics/report.json. No picture is made yet; the one-scale and inset modes
(later) build on this. With the setting off (the default), nothing here runs.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from astrocore import render as _render
from astrocore import stars as _stars
from astrocore.events import write_json
from astrocore.platesolve import WCS

COLOUR_WARN = 0.10           # star colours that differ by more than this between two optics: reported
TOL_PX = 1.5                 # star match tolerance, in the base's half-resolution pixels


def _stack_report(res: dict) -> dict:
    """The integration's reference stack's report.json: its plate solve (sky) and its image scale."""
    try:
        rep = json.loads((Path(res["out"]) / "report.json").read_text(encoding="utf-8"))
        ref = next(u for u in rep.get("stacks", []) if u.get("night") == rep["reference"]["night"]
                   and u.get("group") == rep["reference"]["group"])
        return json.loads((Path(ref["dir"]) / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, StopIteration):
        return {}


def field_of(res: dict) -> dict:
    """One optics group's integration: its image, shape, image scale ("/px) and plate solve (or None)."""
    srep = _stack_report(res)
    sky = srep.get("sky") or {}
    w = sky.get("wcs")
    wcs = WCS(w["crval"][0], w["crval"][1], w["crpix"][0], w["crpix"][1], w["cd"]) if w else None
    scale = sky.get("scale_arcsec_px") or srep.get("stack_scale_arcsec_px") or srep.get("image_scale_arcsec_px")
    img = _render.read_float(Path(res["out"]) / "combined_float32.tif")
    return {"optics": res["optics"], "img": img, "shape": img.shape[:2], "wcs": wcs,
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
    nearest neighbours that make the triangles are the same stars in both. A mirror is tried too."""
    area_o = other["shape"][0] * other["shape"][1] * other["scale"] ** 2
    area_b = base["shape"][0] * base["shape"][1] * base["scale"] ** 2
    k_o = min(st_o["count"], round(st_b["count"] * area_o / area_b))
    k_b = min(st_b["count"], round(st_o["count"] * area_b / area_o))
    so, sb = _brightest(st_o, k_o), _brightest(st_b, k_b)
    best = None
    for sgn in (1.0, -1.0):                             # as it is, and mirrored: the one more stars agree on
        s = {**so, "x": sgn * f * so["x"], "y": f * so["y"]}
        r = _stars.match(s, sb, n_bright=max(so["count"], sb["count"]), tol_px=tol, min_matches=min_matches,
                         scale_range=(0.7, 1.4))
        if r["ok"] and (best is None or r["matches"] > best[0]):
            best = (r["matches"], _compose(r["m"], np.array([[sgn * f, 0, 0], [0, f, 0]])))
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
    d = _stars.apply(m, xy_o[pairs[:, 0]]) - xy_b[pairs[:, 1]]
    rms = float(np.sqrt(np.mean(np.sum(d ** 2, axis=1))))
    if rms > TOL_PX:
        return {"ok": False, "reason": f"the stars agree only to {rms:.1f} px"}
    a = m[:, :2]
    det = float(np.linalg.det(a))
    rot = math.degrees(math.atan2(a[1, 0], a[0, 0])) if det > 0 else math.degrees(math.atan2(-a[1, 0], -a[0, 0]))
    return {"ok": True, "m": m, "how": how, "matches": int(len(pairs)),
            "rms_px": rms, "scale": math.sqrt(abs(det)),
            "rotation_deg": rot, "mirrored": det < 0, "pairs": pairs, "xy_other": xy_o, "xy_base": xy_b,
            "st_other": st_o, "st_base": st_b}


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


def run(results: list[dict], out: Path, settings: dict, rep) -> dict | None:
    """Every optics group's integration lined up and matched on the widest field's, into
    out/all_optics/report.json; None when fewer than two optics groups were integrated."""
    ok = [r for r in results if r.get("status") == "ok"]
    if len(ok) < 2:
        return None
    fields = [field_of(r) for r in ok]
    known = [d for d in fields if d["scale"]]
    base = max(known or fields, key=lambda d: d["shape"][0] * d["shape"][1] * (d["scale"] or 1) ** 2)
    rows = []
    for d in fields:
        if d is base:
            continue
        al = align(d, base, settings["integrate"]["min_star_matches"])
        row = {"optics": d["optics"], "image_scale_arcsec_px": d["scale"], "scale_from": d["scale_from"]}
        if not al["ok"]:
            rep.warning(f"{d['optics']}: could not be lined up on {base['optics']} ({al['reason']})")
            rows.append({**row, "aligned": False, "reason": al["reason"]})
            continue
        br = brightness(d, base, al)
        ov = overlap(d, base, al["m"])
        row.update({"aligned": True, "how": al["how"], "matrix_to_base": np.round(al["m"], 8).tolist(),
                    "scale_to_base": round(al["scale"], 6), "rotation_deg": round(al["rotation_deg"], 4),
                    "mirrored": al["mirrored"], "stars_matched": al["matches"], "rms_px": round(al["rms_px"], 4),
                    "brightness": br, "overlap": ov})
        rep.info(f"{d['optics']} on {base['optics']}: {al['matches']} stars, {al['rms_px']:.2f} px rms, "
                 f"its pixel {al['scale']:.3f} of the base's, turned {al['rotation_deg']:.2f} deg; "
                 f"covers {100 * ov['of_base_covered']:.0f}% of the base ({al['how']})")
        if (br.get("colour_difference") or 0) > COLOUR_WARN:
            rep.warning(f"{d['optics']}: its stars' colours differ from {base['optics']}'s by "
                        f"{100 * br['colour_difference']:.0f}% (a different filter?): matched on the light only")
        rows.append(row)
        del al
    report = {"base": base["optics"], "base_image_scale_arcsec_px": base["scale"], "base_scale_from":
              base["scale_from"], "base_shape": list(base["shape"]), "others": rows}
    (out / "all_optics").mkdir(parents=True, exist_ok=True)
    write_json(out / "all_optics" / "report.json", report)
    return report
