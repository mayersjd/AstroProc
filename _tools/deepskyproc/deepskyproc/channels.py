"""A mono camera's filters put together (#1307): LRGB, HOO and SHO pictures from the integrations of each filter.

Integrate makes one integration per optics and filter ("telescope+Ha"). Here those of one optics are lined up on one
of them by their stars, and every picture that the filters allow is written as an integration of its own
("telescope+LRGB"), which finish takes like any other:

  RGB, LRGB   red, green and blue; luminance, when there is any, joined to them (with_luminance)
  HOO         H-alpha as red, OIII as green and blue
  SHO         SII as red, H-alpha as green, OIII as blue

The single filters' integrations stay, and are finished too, in grey.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from astrocore import layout
from astrocore import render as _render
from astrocore.events import write_json
from astrocore.frames import FILTER_MARK, block_mean, split_optics

PALETTES = {"RGB": ("R", "G", "B"), "HOO": ("Ha", "OIII", "OIII"), "SHO": ("SII", "Ha", "OIII")}
REFERENCE = ("L", "G", "R", "B", "Ha", "OIII", "SII")          # which filter the others are lined up on: the first there


def palettes(filters) -> dict[str, tuple[str, ...]]:
    """The pictures that these filters allow: {name: the filters of red, green and blue (and luminance)}."""
    have = set(filters)
    out = {n: f for n, f in PALETTES.items() if set(f) <= have}
    if "RGB" in out and "L" in have:
        out = {"LRGB": (*out.pop("RGB"), "L"), **out}
    return out


def run(results: list[dict], out: Path, settings: dict, rep) -> list[dict]:
    """The palettes' integrations, as integrate_optics' results, for every optics with enough filters."""
    by_optics: dict[str, dict[str, dict]] = {}
    for r in results:
        base, band = split_optics(r["optics"])
        if band and r.get("status") == "ok":
            by_optics.setdefault(base, {})[band] = r
    made = []
    for base, got in sorted(by_optics.items()):
        if palettes(got):
            made += _of_optics(base, got, out, settings, rep)
        elif len(got) > 1:
            rep.info(f"{base}: no colour picture from {', '.join(sorted(got))} alone (RGB, or OIII with Ha, would make one)")
    return made


def _of_optics(base: str, got: dict[str, dict], out: Path, settings: dict, rep) -> list[dict]:
    """One optics' palettes: its filters' integrations on one grid, put together and written."""
    ref = next(f for f in (*REFERENCE, *sorted(got)) if f in got)
    planes = _lined_up(base, got, ref, {f for p in palettes(got).values() for f in p}, settings, rep)
    made = []
    for name, bands in palettes(planes).items():
        cover = np.logical_and.reduce([planes[b]["cov"] for b in bands])
        if cover.mean() < 0.05:
            rep.warning(f"{base}: no {name} picture: its filters' fields hardly overlap")
            continue
        img = np.dstack([planes[b]["img"] for b in bands[:3]])
        info = {}
        if len(bands) == 4:
            img, info = with_luminance(img, planes[bands[3]]["img"], cover,
                                       [planes[b]["noise"] for b in bands])
        img[~cover] = 0
        weight = np.minimum.reduce([planes[b]["weight"] for b in bands])
        made.append(_write(base, name, bands, img, cover, weight, got, ref, info, out, settings))
        rep.info(f"{base}: {name} from {', '.join(dict.fromkeys(bands))}")
    return made


def _lined_up(base: str, got: dict[str, dict], ref: str, wanted: set[str], settings: dict, rep) -> dict[str, dict]:
    """Each wanted filter's light on the reference filter's grid: {filter: {"img", "cov", "weight", "noise"}}. One that
    can't be lined up is left out, with a warning."""
    import cv2

    from . import across
    fields = {f: across.field_of(got[f]) for f in {ref, *wanted}}
    known = all(d["scale"] for d in fields.values())
    for d in fields.values():
        d["img"] = d["img"].mean(axis=2) if d["img"].ndim == 3 else d["img"]
        if not known:
            d["scale"] = 1.0                                          # the same optics: the same scale, whatever it is
    b = fields[ref]
    planes = {}
    for f, d in fields.items():
        m, lens, scale = np.array([[1.0, 0, 0], [0, 1.0, 0]]), None, 1.0
        if f != ref:
            al = across.align(d, b, settings["integrate"]["min_star_matches"])
            if not al["ok"]:
                rep.warning(f"{base}: {f} could not be lined up on {ref} ({al['reason']}): left out of the colour pictures")
                continue
            m, lens, scale = al["m"], al["lens"], al["scale"]
            rep.info(f"{base}: {f} lined up on {ref}: {al['matches']} stars, {al['rms_px']:.2f} px")
        cov, wt = _maps(d)
        interp = cv2.INTER_CUBIC if scale >= 0.95 else cv2.INTER_LINEAR
        img = d["img"] if f == ref else across._warp(d["img"], m, b["shape"], scale, interp, lens)
        if f != ref:
            cov = across._warp(cov.astype(np.float32), m, b["shape"], 1.0, cv2.INTER_LINEAR, lens) > 0.999
            wt = across._warp(wt, m, b["shape"], 1.0, cv2.INTER_LINEAR, lens)
        img = np.where(cov, np.nan_to_num(img), 0).astype(np.float32)
        planes[f] = {"img": img, "cov": cov, "weight": wt, "noise": across._own_noise(img, cov)}
    return planes


def _maps(d: dict) -> tuple[np.ndarray, np.ndarray]:
    m = _render.load_npz(layout.at(d["out"], "maps.npz"))
    return m["covered"].astype(bool), m["weight"].astype(np.float32)


def with_luminance(rgb: np.ndarray, lum: np.ndarray, valid: np.ndarray, noise) -> tuple[np.ndarray, dict]:
    """Red, green and blue made better by a luminance picture: the values that fit all four best, each weighted by
    its noise (red, green, blue, luminance).

    The luminance filter passes what the three pass together, so L = r R + g G + b B, and a background of its own. The
    shares come from the picture itself, from its stars and nebulae. What L says beyond that sum is then the noise of
    either, and is shared out by least squares. The colours stay what they were on average; only their noise falls."""
    block = 4
    ok = block_mean(valid.astype(np.float32), block) > 0.99
    small = np.dstack([block_mean(rgb[..., k], block) for k in range(3)])[ok]
    y = block_mean(lum, block)[ok]
    yy, xx = np.nonzero(ok)
    plane = np.column_stack([np.ones(len(y)), xx / ok.shape[1] - 0.5, yy / ok.shape[0] - 0.5])
    use = np.ones(len(y), bool)
    for _ in range(5):                                     # without what doesn't fit, such as clipped stars
        fit = np.linalg.lstsq(np.column_stack([small, plane])[use], y[use], rcond=None)[0]
        off = y - np.column_stack([small, plane]) @ fit
        use = np.abs(off) < 5 * 1.4826 * np.median(np.abs(off[use])) + 1e-12
    a, bg = np.clip(fit[:3], 0, None), fit[3:]
    var = np.square(np.asarray(noise, np.float64))
    total = var[3] + (a ** 2 * var[:3]).sum()
    gain = a * var[:3] / total if total > 0 else np.zeros(3)
    h, w = lum.shape
    back = bg[0] + bg[1] * ((np.arange(w) / block) / ok.shape[1] - 0.5)[None, :] + \
        bg[2] * ((np.arange(h) / block) / ok.shape[0] - 0.5)[:, None]
    more = (lum - back - rgb @ a).astype(np.float32)
    out = rgb + more[..., None] * gain.astype(np.float32)
    after = np.sqrt((a ** 2 * var[:3]).sum() * var[3] / total) if total > 0 else 0.0
    before = np.sqrt((a ** 2 * var[:3]).sum())
    return out.astype(np.float32), {"luminance_shares": [round(float(v), 4) for v in a],
                                    "brightness_noise": round(float(after / before), 3) if before > 0 else None}


def _write(base: str, name: str, bands, img, cover, weight, got: dict, ref: str, info: dict, out: Path,
           settings: dict) -> dict:
    """A palette's integration, laid out as integrate_optics lays out one optics' (see across.write_picture)."""
    optics = f"{base}{FILTER_MARK}{name}"
    d, ins = out / optics, settings["integrate"]
    d.mkdir(parents=True, exist_ok=True)
    outs, images = ins["outputs"], []
    reports = {b: json.loads(layout.at(got[b]["out"], "report.json").read_text(encoding="utf-8")) for b in dict.fromkeys(bands)}
    total = sum(r["total_exposure_s"] for r in reports.values())
    stacks = [{**s, "filter": b} for b, r in reports.items() for s in r["stacks"]]
    if ref not in reports:                                   # its grid, and with that its plate solve, is the picture's
        stacks += json.loads(layout.at(got[ref]["out"], "report.json").read_text(encoding="utf-8"))["stacks"]
    reference = json.loads(layout.at(got[ref]["out"], "report.json").read_text(encoding="utf-8"))["reference"]
    if outs.get("float32", True):
        images.append(_render.write_float(layout.to(d, "combined_float32.tif"), img))
    if outs.get("fits", True):
        from .integrate import _reference_sky
        keys = {"OBJECT": settings.get("_object_name"), "EXPTIME": total, "STACKCNT": sum(s["frames"] for s in stacks),
                "PROGRAM": "deepskyproc", "NOTE": f"{name} of {', '.join(reports)}", **_reference_sky(got[ref].get("reference_dir"))}
        images.append(_render.write_fits(layout.to(d, "combined.fits"), img, keys))
    np.savez_compressed(layout.to(d, "maps.npz"), weight=np.clip(weight, 0, 4).astype(np.float16), covered=cover)
    pv = _render.previews(img, cover, settings["render"], d, "preview", ins["jpeg_quality"], outs.get("tiff16", True))
    images += pv["images"]
    write_json(layout.to(d, "report.json"), {"optics": optics, "palette": name, "channels": list(bands), "lined_up_on": ref,
                                   "reference": reference, "stacks": stacks, "total_exposure_s": total,
                                   "frames": sum(s["frames"] for s in stacks), **info})
    return {"status": "ok", "optics": optics, "palette": name, "stacks": len(stacks), "left_out": 0,
            "total_exposure_s": total, "images": images, "out": str(d), "reference_dir": got[ref].get("reference_dir")}
