"""Stage 1: inventory, grading and calibration plan.

For one night of one target: measures every raw frame, sorts frames into
classes, grades the lights within their group (same optics, ISO and
exposure), picks calibration frames for each light group (from the same night
or the calibration library) and writes:

  manifest.csv            one row per raw frame (edit `cls` to override: light, reject, bias, dark, flat, skip)
  calibration_plan.csv    one row per light group: which bias/dark/flat sets it gets (editable)
  calibration_sets.json   every calibration set that was considered, with its files
  summary.json            machine-readable summary for a wrapper program (with calibration_check: the
                          chosen flats against the lights, astrocore.calcheck)
  contact_sheets/*.jpg    labelled thumbnails per class, for checking by eye

Classes: light, reject (a light graded out), bias, dark, flat, error.
"""
from __future__ import annotations

import csv
import functools
import math
import statistics
import sys
from collections import defaultdict
from concurrent.futures import as_completed
from dataclasses import fields
from pathlib import Path

import numpy as np

from . import calib_library as CL
from . import frames as _frames
from . import layout
from . import pointings
from .events import clean, write_json
from .frames import JPEG_EXTS, Frame, process_file
from . import program as _program
from . import workers as _workers
from . import zips

CLASS_ORDER = ("light", "reject", "flat", "dark", "bias", "error", "skip")
PLAN_ROLES = ("bias", "dark", "flat", "flat_dark", "flat_bias")
PLAN_FIELDS = ["group", "frames", "camera", "iso", "exposure_s", "optics", "bias", "dark", "dark_scale",
               "flat", "flat_dark", "flat_bias", "flat_score", "flat_alternatives", "notes",
               "auto_bias", "auto_dark", "auto_flat", "auto_flat_dark", "auto_flat_bias"]


# --------------------------------------------------------------------------- classification

def folder_hint(path: str, base: Path) -> str:
    """Calibration class from folder names below the target folder, if any say so."""
    try:
        rel = Path(path).resolve().relative_to(Path(base).resolve())
    except ValueError:
        rel = Path(path)
    return CL.kind_from_text(" / ".join(rel.parts[:-1]))


def classify_single(fr: Frame, inv: dict) -> str:
    """Class from the frame's own measurements (no timing context).

    Stars (or bright structure such as a nebula core) make a light. A starless
    frame lit well above its noise with a short exposure is a flat; any other
    starless frame is a dark (or a bias if very short). Starless frames taken
    between lights are turned back into lights by temporal_pass (cloud)."""
    snr = fr.sky / fr.noise if fr.noise > 0 else 0.0
    structure = (fr.p99_9 - fr.sky) / fr.noise if fr.noise > 0 else 0.0
    exp = fr.exposure_s if math.isfinite(fr.exposure_s) else 1.0
    if fr.stars >= inv["min_stars"] or (fr.stars >= 3 and structure >= inv["light_min_structure"]):
        return "light"
    if snr >= inv["flat_min_snr"] and exp <= inv["flat_max_exposure"]:
        return "flat"
    return "bias" if exp <= inv["bias_max_exposure"] else "dark"


def temporal_pass(frames: list[Frame]) -> None:
    """A dark-looking frame taken between two lights with the same settings is a light under cloud."""
    lights = sorted((f for f in frames if f.auto_class == "light" and f.time), key=lambda f: f.time)
    by_set = defaultdict(list)
    for f in lights:
        by_set[(f.iso, CL.fmt_exposure(f.exposure_s))].append(f.time)
    for f in frames:
        if f.auto_class not in ("dark", "bias") or "folder name" in f.notes or not f.time:
            continue
        if _between_lights(f.time, by_set.get((f.iso, CL.fmt_exposure(f.exposure_s)), [])):
            f.auto_class = "light"
            f.add_note("no stars, but taken between lights with the same settings (cloud?)")


def _between_lights(t0, ts) -> bool:
    """Whether a light was taken within 10 minutes before t0 and another within 10 minutes after."""
    before = [t for t in ts if t < t0 and (t0 - t).total_seconds() < 600]
    after = [t for t in ts if t > t0 and (t - t0).total_seconds() < 600]
    return bool(before and after)


def reject_lit_darks(frames: list[Frame], max_lit: float) -> None:
    """A 'dark' that is brighter in the middle than in the corners caught light through the
    optics (a leaky cover, cloud, twilight). Subtracting it would remove real sky in a
    vignetted pattern (negative sky, colour casts, dark corners), so it is not used."""
    for f in frames:
        if f.auto_class != "dark" or not math.isfinite(f.lit) or f.lit <= max_lit:
            continue
        f.auto_class = "reject"
        f.add_note(f"dark frame caught light ({f.lit:.2f} ADU brighter in the middle than the corners: "
                   "cover leak, cloud or twilight?); not used as a dark")


def assign_light_groups(frames: list[Frame], tol: float, mosaic: bool = False) -> dict[str, list[Frame]]:
    """Group lights by optics, ISO and exposure (exposures within tol stack together); with mosaic also by the panel that
    they show (pointings.panels)."""
    by_key = defaultdict(list)
    for f in frames:
        if f.auto_class in ("light", "reject") or f.cls in ("light", "reject"):
            by_key[(f.optics, f.iso)].append(f)
    groups: dict[str, list[Frame]] = {}
    for (optics, iso), fs in sorted(by_key.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        for c in _exposure_clusters(fs, tol):
            name = f"{optics}_ISO{iso}_{CL.exposure_slug(_cluster_exposure(c))}"
            parts = pointings.panels(c) if mosaic else [c]
            for n, part in enumerate(parts, 1):
                own = f"{name}_panel{n}" if len(parts) > 1 else name
                for f in part:
                    f.group = own
                groups[own] = part
    return groups


def mosaic_hint(groups: dict[str, list[Frame]]) -> str:
    """Said when a light group's frames point at several places and are stacked as one: only the frames of one place can be."""
    for name, fs in sorted(groups.items()):
        parts = pointings.panels([f for f in fs if f.cls == "light"])
        if len(parts) > 1:
            return (f"{name}: its frames point at {len(parts)} places ({', '.join(str(len(p)) for p in parts)} frames), and only those of "
                    "one place can be stacked together. For a mosaic, set integrate.mosaic to on and run again from the first stage")
    return ""


def _exposure_or_zero(f: Frame) -> float:
    return f.exposure_s if math.isfinite(f.exposure_s) else 0.0


def _exposure_clusters(fs: list[Frame], tol: float) -> list[list[Frame]]:
    """Frames by exposure, shortest first: each cluster takes exposures up to tol above its first
    (an unknown exposure counts as 0)."""
    clusters: list[list[Frame]] = []
    for f in sorted(fs, key=lambda f: (_exposure_or_zero(f), f.path)):
        if clusters and _exposure_or_zero(f) <= _exposure_or_zero(clusters[-1][0]) * (1 + tol) + 1e-9:
            clusters[-1].append(f)
        else:
            clusters.append([f])
    return clusters


def _cluster_exposure(c: list[Frame]) -> float:
    """A cluster's median known exposure (NaN when none is known)."""
    known = [f.exposure_s for f in c if math.isfinite(f.exposure_s)]
    return statistics.median(known) if known else float("nan")


def _group_medians(good: list[Frame]) -> dict:
    """grade_group's medians of a group's FWHM, elongation, star count and sky (NaN when none)."""
    def med(vals):
        v = [x for x in vals if x is not None and math.isfinite(x)]
        return statistics.median(v) if v else float("nan")

    return {"fwhm_px": med(f.fwhm_px for f in good), "elong": med(f.elong for f in good),
            "stars": med(f.stars for f in good), "sky": med(f.sky for f in good)}


def _reject_reasons(f: Frame, m: dict, inv: dict, relative: bool) -> list[str]:
    """Why grade_group rejects one frame (empty when it's ok); relative compares it with the
    group's medians m."""
    why = []
    if f.stars < 6:
        why.append(f"too few stars to align ({f.stars})")
    elif relative and f.stars < inv["reject_star_ratio"] * m["stars"]:
        why.append(f"few stars ({f.stars} vs {m['stars']:.0f}: cloud/haze?)")
    if relative and math.isfinite(f.fwhm_px) and f.fwhm_px > inv["reject_fwhm_ratio"] * m["fwhm_px"]:
        why.append(f"soft (FWHM {f.fwhm_px:.1f} vs {m['fwhm_px']:.1f} px)")
    lim = max(inv["reject_elongation"], inv["reject_elongation_ratio"] * m["elong"]) \
        if math.isfinite(m["elong"]) else inv["reject_elongation"]
    if math.isfinite(f.elong) and f.elong > lim:
        why.append(f"elongated stars ({f.elong:.2f}: trailing/wind?)")
    if relative and m["sky"] > 0 and f.sky > inv["reject_background_ratio"] * m["sky"]:
        why.append(f"bright sky ({f.sky / m['sky']:.1f}x median)")
    return why


def _score_frames(good: list[Frame]) -> None:
    """grade_group's score: average rank of sharpness (small FWHM) and transparency (many stars),
    1 = best. Needs two frames or more."""
    def ranks(key, reverse):
        order = sorted(good, key=key, reverse=reverse)
        return {id(f): i / (len(order) - 1) for i, f in enumerate(order)}
    r1 = ranks(lambda f: f.fwhm_px if math.isfinite(f.fwhm_px) else 1e9, True)
    r2 = ranks(lambda f: f.stars, False)
    for f in good:
        f.score = round((r1[id(f)] + r2[id(f)]) / 2, 3)


def grade_group(fs: list[Frame], inv: dict) -> dict:
    """Mark poor frames of one light group as 'reject' (relative to the group's own medians)."""
    good = [f for f in fs if f.auto_class == "light"]
    if not good:
        return {}
    m = _group_medians(good)
    relative = len(good) >= 3
    for f in good:
        why = _reject_reasons(f, m, inv, relative)
        f.quality = "; ".join(why) if why else "ok"
        if why:
            f.auto_class = "reject"
    if len(good) >= 2:
        _score_frames(good)
    return m


def load_overrides(manifest: Path) -> dict[str, str]:
    """Classes the user changed by hand in a previous manifest.csv."""
    if not manifest.exists():
        return {}
    out = {}
    with open(manifest, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            cls, auto = row.get("cls", "").strip(), row.get("auto_class", "").strip()
            if cls and cls != auto:
                out[row["path"]] = cls
    return out


# --------------------------------------------------------------------------- flat check

def _plane_residual(b: np.ndarray, f: np.ndarray) -> float:
    """How well a flat explains the lights' background: robust scatter of (lights / flat)
    around a fitted plane (the plane absorbs light pollution), relative to its level."""
    v = np.isfinite(b) & np.isfinite(f) & (f > 0.3)
    if v.sum() < 50:
        return float("inf")
    r = np.where(v, b / np.where(v, f, 1.0), 0.0)
    h, w = r.shape
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.column_stack([np.ones(h * w), (xx.ravel() - w / 2) / w, (yy.ravel() - h / 2) / h])
    rv = r.ravel()
    keep = v.ravel().copy()
    s = 0.0
    for _ in range(5):
        coef, *_ = np.linalg.lstsq(a[keep], rv[keep], rcond=None)
        res = rv - a @ coef
        s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep]))))
        if s <= 0:
            break
        keep = v.ravel() & (res < 2.0 * s) & (res > -4.0 * s)        # bright nebula is excluded
        if keep.sum() < 50:
            break
    level = float(np.median(rv[keep])) if keep.any() else 0.0
    return s / level if level > 0 else float("inf")


# the small versions of calibration frames read ahead in a pool of workers (#1203), by (path, shape, full_scale);
# None outside plan_calibration. _RECORD collects what the planning would read, in its first, dry pass.
_SMALLS: dict | None = None
_RECORD: set | None = None


def _small_of(key: tuple) -> np.ndarray | None:
    """One frame, black-subtracted and reduced like the inventory thumbnails (see _lowres); None when it can't be
    read or has another size. key: (path, shape, full_scale)."""
    path, shape, full_scale = key
    try:
        m, meta = _frames.read_mosaic(Path(path))
    except Exception:  # noqa: BLE001
        return None
    black = float(np.mean(meta["black"]))
    lum = (_frames.superpixel(m, meta["cfa"]) - black).mean(axis=2)
    if full_scale:
        lum = lum / max(meta["clip"] - black, 1.0)
    f = max(1, int(round(lum.shape[1] / _frames.THUMB_WIDTH)))
    small = _frames.block_mean(lum, f)[:shape[0], :shape[1]]
    return small if small.shape == shape else None


def _lowres(files: list[str], n: int, shape: tuple[int, int], full_scale: bool = False) -> np.ndarray | None:
    """Median of up to n frames, black-subtracted, reduced like the inventory thumbnails: in raw ADU, or
    with full_scale as a fraction of the frame's range above black, the units of the lights' thumbnails
    (frames.analyze). A frame read ahead (plan_calibration, #1203) is taken from there."""
    idx = np.linspace(0, len(files) - 1, min(n, len(files))).round().astype(int)
    keys = [(str(files[i]), tuple(shape), bool(full_scale)) for i in sorted(set(idx))]
    if _RECORD is not None:                  # the dry pass: note what would be read
        _RECORD.update(keys)
        return np.ones(shape)
    imgs = []
    for key in keys:
        small = _SMALLS[key] if _SMALLS is not None and key in _SMALLS else _small_of(key)
        if small is not None:
            imgs.append(small)
    return np.median(np.stack(imgs), axis=0) if imgs else None


def flat_check(light_smalls: list[np.ndarray], cands: list[tuple[CL.CalSet, CL.CalSet | None]],
               n_frames: int, cache: dict, lights_under: CL.CalSet | None = None) -> dict[str, float]:
    """Score each candidate flat (lower = explains the lights' vignetting better); also 'none'.

    cands: (flat set, the set that calibrates it: dark flat or bias, or None).
    lights_under: the dark or bias that calibrates the lights, or None. Its level is taken out of the
    lights' background first, as each flat's is: a camera offset that the file's header doesn't state
    (FITS from NINA, SharpCap or ASIAIR carry no PEDESTAL) would otherwise dilute the lights' vignetting,
    and 'none' could fit better than the right flat (#56)."""
    if not light_smalls:
        return {}
    b = _lights_background(light_smalls, n_frames, cache, lights_under)
    scores = {"none": _plane_residual(b, np.ones_like(b))}
    for flat, under in cands:
        f = _flat_model(flat, under, n_frames, b.shape, cache)
        if f is not None and f.shape == b.shape:
            scores[flat.id] = _plane_residual(b, f)
    return scores


def _lights_background(light_smalls: list[np.ndarray], n_frames: int, cache: dict,
                       lights_under: CL.CalSet | None) -> np.ndarray:
    """The lights' median background, less the level of the dark or bias that calibrates them (cached)."""
    b = np.median(np.stack([s.mean(axis=2) for s in light_smalls]), axis=0)
    if lights_under is None:
        return b
    key = ("lights", lights_under.id)
    if key not in cache:
        cache[key] = _lowres(lights_under.files, n_frames, b.shape, full_scale=True)
    d = cache[key]
    if d is not None and d.shape == b.shape:
        b = b - d
    return b


def _flat_model(flat: CL.CalSet, under: CL.CalSet | None, n_frames: int, shape, cache: dict):
    """A candidate flat at the lights' size, less its own dark flat or bias, scaled to its 95th percentile;
    None when it can't be read or is black (cached)."""
    key = (flat.id, under.id if under else "")
    if key not in cache:
        f = _lowres(flat.files, n_frames, shape)
        if f is not None and under is not None:
            if under.id not in cache:
                cache[under.id] = _lowres(under.files, n_frames, shape)
            if cache[under.id] is not None:
                f = f - cache[under.id]
        p = float(np.percentile(f, 95)) if f is not None else 0.0
        cache[key] = f / p if p > 0 else None
    return cache[key]


# --------------------------------------------------------------------------- calibration plan

def _lights_exposure(lights: list[Frame]) -> float:
    """The lights' median exposure (NaN when none is known)."""
    return statistics.median(f.exposure_s for f in lights if math.isfinite(f.exposure_s)) \
        if any(math.isfinite(f.exposure_s) for f in lights) else float("nan")


def _plan_dark(row: dict, notes: list, sets: list[CL.CalSet], camera, iso, exp: float, night: str, cs: dict,
               bias: list, size=None) -> tuple[list, CL.CalSet | None]:
    """The group's dark: one at its exposure, else a well-averaged one scaled to it, else none (with a note).
    Fills the row's dark and dark scale; returns the matching darks and the one for scaling."""
    dark = CL.candidates(sets, "dark", camera, iso, exp, night, tol=cs["dark_exposure_tolerance"], size=size)
    few = cs["min_dark_frames"]
    near = CL.nearest_dark_for_scaling(sets, camera, iso, exp, night, few, size) if cs["scale_darks"] and bias else None
    if dark and dark[0].averaged < few and near is not None and near.averaged >= few \
            and near.id != dark[0].id:
        # a master from one or two frames carries their noise into every light, where stacking
        # can't average it away: a well-averaged dark scaled to the exposure is better
        notes.append(f"{dark[0].id} has only {dark[0].averaged} frame(s): using {near.id} scaled instead")
        dark = []
    if dark:
        row["dark"] = dark[0].id
    elif near is not None:
        row["dark"] = near.id
        row["dark_scale"] = f"{exp / near.exposure_s:.4g}"
        notes.append(f"no {CL.fmt_exposure(exp)} dark at ISO{iso}: dark current scaled from {CL.fmt_exposure(near.exposure_s)}")
    else:
        row["dark"] = "none"
        noisy = CL.darks_to_scale(sets, camera, iso, size) if cs["scale_darks"] and bias else []
        if noisy:
            best = min(noisy, key=lambda s: CL.scaled_noise(s, exp))
            notes.append(f"no dark for {CL.fmt_exposure(exp)} at ISO{iso}: {best.id} ({best.averaged} x "
                         f"{CL.fmt_exposure(best.exposure_s)}) would add more noise than it takes off when scaled "
                         "(bias only)")
        else:
            notes.append(f"no dark at ISO{iso}" + (" (bias only)" if bias else " and no bias (camera black level only)")
                         + CL.turned_down(sets, "dark", camera, iso, exp, tol=cs["dark_exposure_tolerance"], size=size))
    return dark, near


def _flat_under(sets: list[CL.CalSet], camera, tol: float, night: str,
                fl: CL.CalSet) -> tuple[CL.CalSet | None, CL.CalSet | None]:
    """A flat's own dark flat and bias, if there are any. A ready-made master flat has had its own taken off."""
    if fl.master:
        return None, None
    fd = CL.candidates(sets, "flat_dark", camera, fl.iso, fl.exposure_s, fl.date or night, tol=tol)
    fb = CL.candidates(sets, "bias", camera, fl.iso, fl.exposure_s, fl.date or night)
    return (fd[0] if fd else None), (fb[0] if fb else None)


def _checked_flat(row: dict, notes: list, flats: list, under, lights: list[Frame], lights_under, night: str,
                  inv: dict, smalls: dict, flat_cache: dict) -> CL.CalSet:
    """The flat that best evens out the lights' background, among those that fit about as well as the best the
    one closest in time; fills the row's flat score and alternatives. The first flat when none can be checked."""
    chosen = flats[0]
    ls = sorted((f for f in lights if f.path in smalls),
                key=lambda f: -(f.score if math.isfinite(f.score) else 0))[:8]
    pairs = [(fl, under(fl)[0] or under(fl)[1]) for fl in flats[:6]]
    scores = flat_check([smalls[f.path] for f in ls], pairs, inv["flat_check_frames"], flat_cache,
                        lights_under)
    ranked = sorted((s for s in flats[:6] if s.id in scores), key=lambda s: scores[s.id])
    if ranked:
        chosen = _best_flat(row, notes, ranked, scores, night)
    return chosen


FLAT_CLEARLY = 0.9      # the flat is questioned when the lights' background is flatter without it, at most this share as uneven as with it


def _best_flat(row: dict, notes: list, ranked: list[CL.CalSet], scores: dict, night: str) -> CL.CalSet:
    """Among the checked flats (best fit first) that fit about as well as the best, the one closest in
    time; fills the row's flat score and alternatives, and notes when no flat at all fits clearly better. On a target that
    fills the frame no flat explains the background, and the two come out nearly the same (#1780)."""
    best = scores[ranked[0].id]
    close = [s for s in ranked if scores[s.id] <= best * 1.15]
    chosen = min(close, key=lambda s: (CL.nearness(s), CL._days(s.date, night)))
    row["flat_score"] = f"{scores[chosen.id]:.4f}"
    alts = [f"{s.id} ({scores[s.id]:.4f})" for s in ranked if s is not chosen]
    alts.append(f"no flat ({scores['none']:.4f})")
    row["flat_alternatives"] = "; ".join(alts)
    if scores.get("none", float("inf")) < FLAT_CLEARLY * scores[chosen.id]:
        notes.append(f"CHECK flat: the lights' background fits no flat at all better than {chosen.id} "
                     f"({scores['none']:.4f} vs {scores[chosen.id]:.4f})")
    return chosen


def _plan_flat(row: dict, notes: list, sets: list[CL.CalSet], lights: list[Frame], night: str, settings: dict,
               smalls: dict, flat_cache: dict, lights_under) -> None:
    """The group's flat and the flat's own dark flat and bias, or none (with a note); fills the row."""
    inv, tol = settings["inventory"], settings["calibrate"]["dark_exposure_tolerance"]
    f0 = lights[0]
    camera, optics = f0.camera, f0.optics
    size = _light_size(f0)
    flats = CL.candidates(sets, "flat", camera, f0.iso, row["exposure_s"], night, optics=optics, size=size)
    if not flats:
        row.update(flat="none", flat_dark="none", flat_bias="none")
        base, band = _frames.split_optics(optics)
        notes.append(f"no flats {f'through {band} ' if band else ''}for optics '{base}': vignetting and dust will not be corrected"
                     + CL.turned_down(sets, "flat", camera, f0.iso, row["exposure_s"], optics, size=size))
        return
    under = functools.partial(_flat_under, sets, camera, tol, night)
    chosen = flats[0]
    if inv["flat_check"]:
        chosen = _checked_flat(row, notes, flats, under, lights, lights_under(), night, inv, smalls, flat_cache)
    row["flat"] = chosen.id
    if CL.guessed_filter(chosen, optics):
        a, b = _frames.split_optics(chosen.optics)[1], _frames.split_optics(optics)[1]
        notes.append(f"CHECK flat: {chosen.id} was taken through {a or 'a filter it does not name'}, the lights "
                     f"through {b or 'one they do not name'}")
    fd, fb = under(chosen)
    row["flat_dark"] = fd.id if fd else "none"
    row["flat_bias"] = fb.id if fb else "none"
    if not fd and not fb and not chosen.master:
        notes.append("flat has no dark flat or bias: camera black level subtracted")


def _light_size(f: Frame) -> tuple[int, int] | None:
    return (f.width, f.height) if f.width and f.height else None


def _guessed_masters(row: dict, sets: list[CL.CalSet]) -> list[str]:
    """A note for each ready-made master in the plan row whose header leaves out what it should be matched by."""
    by_id = {s.id: s for s in sets}
    notes = []
    for role in ("bias", "dark", "flat"):
        s = by_id.get(row[role])
        unsaid = [u for u in s.unsaid if u != ("gain" if role == "flat" else "focal length")] if s else []
        if unsaid:
            notes.append(f"{role} {Path(s.files[0]).name}: a ready-made master that doesn't say its "
                         f"{' or '.join(unsaid)}, so check that it is the lights'")
    return notes


def plan_group(name: str, fs: list[Frame], sets: list[CL.CalSet], night: str, settings: dict,
               smalls: dict[str, np.ndarray], flat_cache: dict) -> dict:
    cs = settings["calibrate"]
    lights = [f for f in fs if f.cls == "light"] or fs
    f0 = lights[0]
    camera, iso, optics = f0.camera, f0.iso, f0.optics
    exp = _lights_exposure(lights)
    notes = []
    row = {"group": name, "frames": sum(f.cls == "light" for f in fs), "camera": camera, "iso": iso,
           "exposure_s": exp, "optics": optics, "dark_scale": "", "flat_score": "", "flat_alternatives": ""}

    size = _light_size(f0)
    bias = CL.candidates(sets, "bias", camera, iso, exp, night, size=size)
    row["bias"] = bias[0].id if bias else "none"
    dark, near = _plan_dark(row, notes, sets, camera, iso, exp, night, cs, bias, size)
    # the lights' own offset comes out first: their dark at this exposure, else their bias,
    # else the dark that is scaled to it (its offset is right, its dark current small here)
    _plan_flat(row, notes, sets, lights, night, settings, smalls, flat_cache,
               lambda: dark[0] if dark else (bias[0] if bias else near))
    row["notes"] = "; ".join(notes + _guessed_masters(row, sets))
    for r in PLAN_ROLES:
        row[f"auto_{r}"] = row[r]
    return row


def _parse_alt(text: str) -> tuple[str, str]:
    """'<set id> (0.0123)' -> (set id, '0.0123')."""
    head, _, tail = text.rpartition(" (")
    return (head, tail.rstrip(")")) if head else (text, "")


def load_plan_overrides(path: Path) -> dict[str, dict]:
    """Calibration choices the user changed by hand in a previous calibration_plan.csv."""
    if not path.exists():
        return {}
    out: dict[str, dict] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for r in PLAN_ROLES:
                v, auto = (row.get(r) or "").strip(), (row.get(f"auto_{r}") or "").strip()
                if v and v != auto:
                    out.setdefault(row["group"], {})[r] = v
            if (row.get("dark_scale") or "").strip() and row.get("group") in out and "dark" in out[row["group"]]:
                out[row["group"]]["dark_scale"] = row["dark_scale"].strip()
    return out


# --------------------------------------------------------------------------- output

def write_manifest(frames: list[Frame], path: Path, frame_class=Frame) -> None:
    """manifest.csv: one row per frame, the columns frame_class's fields (eclipseproc has its own)."""
    names = [f.name for f in fields(frame_class)]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=names)
        w.writeheader()
        for fr in frames:
            row = {k: getattr(fr, k) for k in names}
            for k, v in row.items():
                if isinstance(v, float):
                    row[k] = "" if math.isnan(v) else f"{v:.6g}"
            w.writerow(row)


def write_plan(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=PLAN_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{r[k]:.6g}" if isinstance(r.get(k), float) else r.get(k, "")) for k in PLAN_FIELDS})


def read_plan(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


TILES_FILE = "tiles.json"


_LABEL_H, _PAD = 52, 6                     # contact sheet: room for a tile's three lines, and the gap between tiles


def _sheet_font():
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=13)
    except TypeError:
        return ImageFont.load_default()


def _third_line(f: Frame, cls: str) -> tuple[str, tuple[int, int, int]] | None:
    """A contact sheet tile's third line and its colour: the stars for a light, why for a reject; None
    for calibration frames."""
    if cls not in ("light", "reject"):
        return None
    if cls == "reject":
        return (f.quality if f.quality and f.quality != "ok" else "set by hand")[:34], (255, 120, 110)
    return (f"FWHM {f.fwhm_px:.1f}px  {f.stars}*" if math.isfinite(f.fwhm_px) else f"{f.stars} stars"), \
        (150, 230, 150)


def _draw_tile(sheet, draw, font, f: Frame, thumb: np.ndarray, cls: str, x: int, y: int, th: int) -> None:
    """One frame's thumbnail on its sheet at (x, y), with its name, time, exposure and ISO, and the
    class's third line under it."""
    from PIL import Image
    sheet.paste(Image.fromarray(thumb).convert("RGB"), (x, y))
    clock = f.timestamp[11:19] if f.timestamp else "--:--:--"
    draw.text((x + 2, y + th + 2), Path(f.path).name, fill=(230, 230, 230), font=font)
    draw.text((x + 2, y + th + 18), f"{clock} {CL.fmt_exposure(f.exposure_s)} ISO{f.iso}",
              fill=(170, 200, 255), font=font)
    line3 = _third_line(f, cls)
    if line3:
        draw.text((x + 2, y + th + 34), line3[0], fill=line3[1], font=font)


def _write_sheet(path: Path, chunk: list[Frame], thumbs: dict, cls: str, tw: int, th: int, cols: int,
                 font) -> list[dict]:
    """One page of a class's contact sheet, saved at `path`; returns where each tile is on it."""
    from PIL import Image, ImageDraw
    rows = math.ceil(len(chunk) / cols)
    sheet = Image.new("RGB", (cols * (tw + _PAD) + _PAD, rows * (th + _LABEL_H + _PAD) + _PAD), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    tiles = []
    for i, f in enumerate(chunk):
        x = _PAD + (i % cols) * (tw + _PAD)
        y = _PAD + (i // cols) * (th + _LABEL_H + _PAD)
        tiles.append({"x": x, "y": y, "w": tw, "h": th + _LABEL_H, "path": f.path, "name": Path(f.path).name})
        _draw_tile(sheet, draw, font, f, thumbs[f.path], cls, x, y, th)
    sheet.save(path, quality=88)
    return tiles


def _write_class(cls: str, items: list[Frame], smalls: dict, out_dir: Path, per_page: int, cols: int, font):
    """A class's contact sheet, in pages of `per_page` (named cls_p1.jpg, ... when there is more than
    one): yields each page's file name and where its tiles are."""
    items.sort(key=lambda f: (f.group, f.timestamp or "9999", f.path))
    thumbs = {f.path: _frames.make_thumb(smalls[f.path], "light" if cls in ("light", "reject") else "calib")
              for f in items}
    tw = max(t.shape[1] for t in thumbs.values())
    th = max(t.shape[0] for t in thumbs.values())
    for page in range(0, len(items), per_page):
        name = f"{cls}.jpg" if len(items) <= per_page else f"{cls}_p{page // per_page + 1}.jpg"
        yield name, _write_sheet(out_dir / name, items[page:page + per_page], thumbs, cls, tw, th, cols, font)


def write_contact_sheets(frames: list[Frame], smalls: dict[str, np.ndarray], out_dir: Path,
                         per_page: int = 48, cols: int = 6) -> list[str]:
    """One sheet per class (pages of `per_page`), and tiles.json beside them: where each frame's thumbnail
    is on its sheet, so a viewer can show that frame's row of manifest.csv on hover (#225):
    {"version": 1, "sheets": {"reject.jpg": [{"x", "y", "w", "h", "path", "name"}, ...]}}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    font = _sheet_font()
    written = []
    tiles: dict[str, list[dict]] = {}
    by_cls = defaultdict(list)
    for f in frames:
        if f.path in smalls:
            by_cls[f.cls].append(f)
    for cls, items in by_cls.items():
        for name, where in _write_class(cls, items, smalls, out_dir, per_page, cols, font):
            tiles[name] = where
            written.append(str(out_dir / name))
    write_json(out_dir / TILES_FILE, {"version": 1, "sheets": tiles})
    return written


# --------------------------------------------------------------------------- driver

# --------------------------------------------------------------------------- the steps of an inventory
# deepskyproc's run_inventory below, and cometproc's (with its own measurement, classes and grading),
# are made of these.

def pair_jpegs(session) -> list[tuple[Path, str]]:
    """The night's raw files, each with the JPEG of the same name beside it ("" when none)."""
    raws = [Path(p) for p in session.files]
    jpegs = {}
    for d in {p.parent for p in raws}:
        try:
            for q in (d / n for n in zips.listdir(d)):
                if q.suffix.lower() in JPEG_EXTS:
                    jpegs[(str(q.parent).lower(), q.stem.lower())] = q
        except OSError:
            pass
    return [(p, str(jpegs.get((str(p.parent).lower(), p.stem.lower()), ""))) for p in raws]


def measure_all(files: list[tuple[Path, str]], measure, args: tuple, workers: int, rep) -> list:
    """measure(path, jpeg, *args) for every file in worker processes; the results in the files'
    order (not the order the workers finish), so every run lists the frames alike."""
    results: list = [None] * len(files)
    with _workers.pool(max_workers=workers, threads=_workers.THREADS) as pool:
        futs = {pool.submit(measure, str(p), j, *args): i for i, (p, j) in enumerate(files)}
        for done, fut in enumerate(as_completed(futs), 1):
            results[futs[fut]] = fut.result()
            rep.progress(done, len(files), "measured")
    return results


def file_damage(path) -> str | None:
    """A quick look for the usual damage: an empty file, or a FITS or XISF file shorter than its header says (a copy
    that stopped half way). None when neither shows."""
    p = Path(path)
    try:
        size = zips.stat(p).st_size
    except OSError as e:
        return f"can't be opened: {e.strerror or e}"
    if size == 0:
        return "an empty file"
    from .readers import FITS_EXTS, XISF_EXTS, read_fits_header
    if p.suffix.lower() in XISF_EXTS:
        from .xisf import damage
        return damage(p)
    if p.suffix.lower() in FITS_EXTS:
        try:
            hdr, off = read_fits_header(p)
        except (OSError, ValueError):
            return f"cut short in its header, at {size:,} bytes"
        try:
            need = off + abs(int(hdr.get("BITPIX", 8))) // 8 * math.prod(
                int(hdr.get(f"NAXIS{i}", 0)) for i in range(1, int(hdr.get("NAXIS", 0)) + 1))
        except (TypeError, ValueError):
            return None
        if int(hdr.get("NAXIS", 0)) and size < need:
            return f"cut short: {size:,} of {need:,} bytes"
    return None


def read_problem(fr) -> str:
    """Why a frame couldn't be read: what file_damage finds, else the reader's message from its notes
    ("raw read failed: ..."), without the file's own path."""
    found = file_damage(fr.path)
    if found:
        return found
    notes = getattr(fr, "notes", "") or ""
    why = notes.rsplit("raw read failed: ", 1)[1] if "raw read failed: " in notes else notes
    why = why.split("; ", 1)[0].strip()
    for prefix in (f"{fr.path}: ", f"{Path(fr.path).name}: "):
        if why.startswith(prefix):
            why = why[len(prefix):]
    if why[:2] in ("b'", 'b"') and why[-1:] == why[1]:          # rawpy's messages are bytes
        why = why[2:-1]
    return why or "unreadable"


def unreadable_warning(frames: list, shown: int = 5) -> str | None:
    """The scan's warning for the files that could not be read (a copy cut short, a failed card, an empty
    file), naming them and why, or None. They are class "error": left out of everything after the scan
    (#237)."""
    bad = [f for f in frames if f.cls == "error"]
    if not bad:
        return None
    named = ", ".join(f"{Path(f.path).name} ({read_problem(f)})" for f in bad[:shown])
    more = f" and {len(bad) - shown} more" if len(bad) > shown else ""
    return (f"{len(bad)} file(s) could not be read and are left out (damaged or cut short?): {named}{more}; "
            "they are class error in manifest.csv")


def class_hint(fr: Frame, session, inv: dict) -> None:
    """The class a folder name ('bias', 'dark', 'flat' ...) or a FITS file's IMAGETYP gives a frame,
    over the measured one (a note says so)."""
    hint = folder_hint(fr.path, session.target) if inv["folder_hints"] else ""
    if not hint:
        t = _frames.declared_frame_type(fr.path)        # FITS: NINA/SharpCap/ASIAIR write IMAGETYP
        hint = t if t in ("bias", "dark", "flat", "darkflat") else ""
    if hint == "darkflat":
        hint = "dark"
    if hint and hint != fr.auto_class:
        fr.add_note(f"class from folder name (measured: {fr.auto_class})")
        fr.auto_class = hint


def hand_classes(frames: list[Frame], manifest_path: Path, groups: dict, tol: float,
                 mosaic: bool = False) -> tuple[dict, dict]:
    """The classes set by hand in an earlier manifest.csv: (overrides, light groups again if any)."""
    overrides = load_overrides(manifest_path)
    for fr in frames:
        fr.cls = overrides.get(fr.path, fr.auto_class)
        if fr.path in overrides:
            fr.add_note(f"class set by hand (auto: {fr.auto_class})")
    if overrides:
        groups = assign_light_groups(frames, tol, mosaic)
    return overrides, groups


def _hand_flat(row: dict, val: str) -> None:
    """A flat picked by hand in the plan row: the automatic pick joins the alternatives, and the
    score shown is the hand-picked flat's own, if it was scored."""
    # show the hand-picked flat's own fit, if it was scored
    scored = dict(_parse_alt(a) for a in row["flat_alternatives"].split("; ") if a)
    row["flat_alternatives"] = "; ".join(x for x in [f"{row['flat']} ({row['flat_score']})"
                                                      if row["flat_score"] else ""] +
                                         [a for a in row["flat_alternatives"].split("; ")
                                          if a and _parse_alt(a)[0] != val] if x)
    row["flat_score"] = scored.get(val, "")


def _hand_edits(row: dict, edits: dict, hand_flat_alternatives: bool) -> None:
    """An earlier calibration_plan.csv's hand edits applied to a group's plan row, each noted."""
    for role, val in edits.items():
        if hand_flat_alternatives and role == "flat" and val != row["flat"]:
            _hand_flat(row, val)
        row[role] = val
        if role in PLAN_ROLES:
            row["notes"] = (row["notes"] + "; " if row["notes"] else "") + f"{role} set by hand"


def plan_calibration(groups: dict, sets: list, night: str, settings: dict, smalls: dict, out: Path, rep,
                     min_frames: int | None = None, hand_flat_alternatives: bool = True,
                     workers: int = 1) -> list[dict]:
    """Each light group's calibration plan row, with the hand edits of an earlier
    calibration_plan.csv. hand_flat_alternatives: a flat picked by hand shows its own fit (and the
    automatic pick joins the alternatives). min_frames: a group with fewer lights says it isn't
    stacked, in its notes and as row["stacked"] (which calibration_plan.csv doesn't have). workers: how many
    workers may read the calibration frames ahead (_read_ahead); 1 reads them as the planning goes."""
    global _SMALLS
    plan_over = load_plan_overrides(layout.at(out, "calibration_plan.csv"))
    flat_cache: dict = {}
    plan = []
    _read_ahead(groups, sets, night, settings, smalls, workers, rep)
    try:
        _plan_rows(groups, sets, night, settings, smalls, rep, min_frames, hand_flat_alternatives, plan_over,
                   flat_cache, plan)
    finally:
        _SMALLS = None
    return plan


def _read_ahead(groups: dict, sets: list, night: str, settings: dict, smalls: dict, workers: int, rep) -> None:
    """Read the small versions of the flats, dark flats, biases and darks that the planning will judge, a frame
    each in a pool of workers (#1203), into _SMALLS. A dry pass of the planning names them: the files are the
    same, whatever the scores turn out to be, and one the dry pass missed is read when it is needed. The
    planning itself, and so calibration_plan.csv, is the same."""
    global _SMALLS, _RECORD
    if workers <= 1:
        return
    _RECORD = set()
    try:
        cache: dict = {}
        for name, fs in sorted(groups.items()):
            if any(f.cls == "light" for f in fs):
                plan_group(name, fs, sets, night, settings, smalls, cache)
        keys = sorted(_RECORD)
    finally:
        _RECORD = None
    if len(keys) < 2:
        return
    from .resources import plan as _plan
    n = _plan("frame_inventory", _frames_pixels(keys), workers, cap=len(keys), reporter=rep,
              what="reading the calibration frames")
    if n <= 1:
        return
    rep.progress(0, len(keys), "reading the calibration frames for the plan", every_s=0)
    with _workers.pool(max_workers=n, threads=_workers.THREADS) as pool:
        _SMALLS = dict(zip(keys, pool.map(_small_of, keys, chunksize=max(1, len(keys) // (4 * n))), strict=True))


def _frames_pixels(keys: list) -> int:
    """A calibration frame's sensor pixels, from the first that can be read (the memory plan's guess else)."""
    from .resources import DEFAULT_PIXELS
    for path, _shape, _full in keys[:3]:
        try:
            m, _meta = _frames.read_mosaic(Path(path))
            return int(m.size)
        except Exception:  # noqa: BLE001
            continue
    return DEFAULT_PIXELS


def _plan_rows(groups, sets, night, settings, smalls, rep, min_frames, hand_flat_alternatives, plan_over,
               flat_cache, plan) -> None:
    for name, fs in sorted(groups.items()):
        n_light = sum(f.cls == "light" for f in fs)
        if n_light == 0:
            continue
        rep.progress(len(plan), len(groups), f"planning calibration for {name}", every_s=0)
        row = plan_group(name, fs, sets, night, settings, smalls, flat_cache)
        _hand_edits(row, plan_over.get(name, {}), hand_flat_alternatives)
        row["stacked"], row["lights"] = min_frames is None or n_light >= min_frames, n_light
        if not row["stacked"]:
            row["notes"] = (row["notes"] + "; " if row["notes"] else "") + \
                f"only {n_light} frames: not stacked (stack.min_frames = {min_frames})"
        plan.append(row)


def plan_warnings(plan: list[dict], sets: list, night: str, inv: dict | None = None) -> tuple[list[dict], list[str]]:
    """(the calibration check's findings, warnings): sets named in the plan that don't exist, the
    plan's own CHECK / no flats / no dark notes, and the calibration check's. A group that isn't stacked
    gets neither of the last two: its calibration doesn't matter (not_stacked_line names it)."""
    warnings = []
    known = {s.id for s in sets}
    for row in plan:
        for r in PLAN_ROLES:
            if row[r] not in known and row[r] != "none":
                warnings.append(f"{row['group']}: {r} set '{row[r]}' not found (typo in calibration_plan.csv?)")
        if not row.get("stacked", True):
            continue
        if "CHECK" in row["notes"] or "no flats" in row["notes"] or "no dark" in row["notes"] \
                or "ready-made master" in row["notes"]:
            warnings.append(f"{row['group']}: {row['notes']}")
    check, more = calibration_check([r for r in plan if r.get("stacked", True)], sets, night, inv)
    return check, warnings + more


def not_stacked_line(plan: list[dict], min_frames: int, most: int = 12) -> str | None:
    """One line that names the light groups with too few frames to stack (test exposures, mostly), or None."""
    few = [r for r in plan if not r.get("stacked", True)]
    if not few:
        return None
    names = [f"{r['group']} ({r['lights']})" for r in few[:most]]
    if len(few) > most:
        names.append(f"and {len(few) - most} more")
    return (f"{len(few)} light group{'s' if len(few) > 1 else ''} with fewer than {min_frames} frames "
            f"{'are' if len(few) > 1 else 'is'} not stacked: {', '.join(names)} (stack.min_frames; their calibration is "
            "in calibration_plan.csv)")


def write_records(frames: list[Frame], plan: list[dict], sets: list, library_sets: list, smalls: dict,
                  out: Path, manifest_path: Path, inv: dict) -> list[str]:
    """manifest.csv, calibration_plan.csv, calibration_sets.json and (if asked) the contact sheets."""
    write_manifest(frames, manifest_path)
    write_plan(plan, layout.to(out, "calibration_plan.csv"))
    used = {row[r] for row in plan for r in PLAN_ROLES}
    write_json(layout.to(out, "calibration_sets.json"), {"sets": [s.as_dict() for s in sets if s.id in used or s.source != "library"],
                                                "library_sets": len(library_sets)})
    return write_contact_sheets(frames, smalls, layout.to(out, "contact_sheets")) if inv["contact_sheets"] else []


def counts_and_span(frames: list[Frame]) -> dict:
    """The summary's cameras, optics, counts by class and time span."""
    return {"cameras": sorted({f.camera for f in frames if f.camera}),
            "optics": sorted({f.optics for f in frames if f.cls in ("light", "reject")}),
            "counts": {c: n for c in CLASS_ORDER if (n := sum(f.cls == c for f in frames))}}


def time_span(frames: list[Frame]) -> dict:
    """When the night's first and last frame were taken. Calibration files of another date don't count."""
    lights = [f.timestamp for f in frames if f.timestamp and f.cls in ("light", "reject")]
    times = [f.timestamp for f in frames if f.timestamp and (not lights or CL._days(f.timestamp, min(lights)) <= 1)]
    return {"first": min(times, default=None), "last": max(times, default=None),
            "clock": "camera clock, not corrected"}


def plan_summary(plan: list[dict]) -> list[dict]:
    return [{k: r[k] for k in ("group", "frames", "bias", "dark", "dark_scale", "flat", "flat_dark", "flat_bias",
                               "flat_score", "notes")} for r in plan]


def manifest_pixels(rows: list[dict]) -> int:
    """The largest frame's sensor pixels among manifest rows (their width and height), for sizing
    worker processes; resources.DEFAULT_PIXELS when no row has a size."""
    from .resources import DEFAULT_PIXELS
    px = 0
    for r in rows:
        try:
            px = max(px, int(float(r.get("width") or 0)) * int(float(r.get("height") or 0)))
        except (TypeError, ValueError):
            continue
    return px or DEFAULT_PIXELS


def _inventory_workers(files: list, gen: dict, rep) -> int:
    """How many raw files to measure at once, sized from the first file's pixel count (measured
    memory per pixel: resources.BYTES_PER_PX["frame_inventory"])."""
    from .resources import DEFAULT_PIXELS, plan
    try:
        px = int(np.prod(_frames.read_mosaic(Path(files[0][0]))[0].shape))
    except Exception:  # noqa: BLE001 - an unreadable first file: the measuring reports it
        px = DEFAULT_PIXELS
    return plan("frame_inventory", px, gen["workers"], cap=len(files), reporter=rep, what="inventory")


def _measure_frames(files: list, settings: dict, workers: int, rep) -> tuple[list[Frame], dict[str, np.ndarray]]:
    """Every raw file measured (in parallel): its Frame, and the small preview image of each frame
    that has one, by path."""
    gen, inv = settings["general"], settings["inventory"]
    sat = settings["stack"]["saturation_level"]
    frames: list[Frame] = []
    smalls: dict[str, np.ndarray] = {}
    for d, small in measure_all(files, process_file, (inv["star_sigma"], sat, gen["night_split_hour"],
                                                      gen["telescope_label"]), workers, rep):
        fr = Frame(**d)
        frames.append(fr)
        if small is not None:
            smalls[fr.path] = small.astype(np.float32)
    return frames, smalls


def _classify_frames(frames: list[Frame], session, inv: dict) -> list[Frame]:
    """The frames classified one by one (the folder's hint too), sorted by time, then the checks
    that look across frames: the night's time order and darks with light in them."""
    for fr in frames:
        if fr.auto_class == "error":
            continue
        fr.auto_class = classify_single(fr, inv)
        class_hint(fr, session, inv)
    frames.sort(key=lambda f: (f.timestamp or "9999", f.path))
    temporal_pass(frames)
    reject_lit_darks(frames, inv["dark_max_lit_adu"])
    return frames


def _light_group_rows(groups: dict, medians: dict, min_frames: int) -> list[dict]:
    """The summary's row for each light group: its lights and rejects, total exposure, median star
    measures and whether it has enough lights to stack."""
    light_groups = []
    for name, fs in sorted(groups.items()):
        lights = [f for f in fs if f.cls == "light"]
        light_groups.append({
            "group": name, "light": len(lights), "reject": sum(f.cls == "reject" for f in fs),
            "exposure_total_s": round(sum(f.exposure_s for f in lights if math.isfinite(f.exposure_s)), 1),
            "fwhm_px": _r(medians.get(name, {}).get("fwhm_px")), "elongation": _r(medians.get(name, {}).get("elong")),
            "stars": _r(medians.get(name, {}).get("stars")),
            "stacked": len(lights) >= min_frames})
    return light_groups


def run_inventory(session, out: Path, settings: dict, library_sets: list[CL.CalSet], reporter=None) -> dict:
    from .events import Reporter
    rep = reporter or Reporter(_program())
    gen, inv = settings["general"], settings["inventory"]
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = layout.to(out, "manifest.csv")

    files = pair_jpegs(session)
    rep.info(f"{len(files)} raw files ({sum(1 for _, j in files if j)} with JPEG pairs)")
    if not files:
        return {"status": "no_raw_files", "source": str(session.target)}

    workers = _inventory_workers(files, gen, rep)
    frames, smalls = _measure_frames(files, settings, workers, rep)
    frames = _classify_frames(frames, session, inv)

    mosaic = settings.get("integrate", {}).get("mosaic", "off") == "on"
    groups = assign_light_groups(frames, inv["exposure_tolerance"], mosaic)
    medians = {name: grade_group(fs, inv) for name, fs in groups.items()}
    overrides, groups = hand_classes(frames, manifest_path, groups, inv["exposure_tolerance"], mosaic)

    # calibration: this night's own frames first, then the library
    sets = CL.session_sets(frames, session.night) + list(library_sets)
    min_frames = settings["stack"]["min_frames"]
    plan = plan_calibration(groups, sets, session.night, settings, smalls, out, rep, min_frames=min_frames,
                            workers=workers)
    check, warnings = plan_warnings(plan, sets, session.night, inv)
    if few := not_stacked_line(plan, min_frames):
        rep.info(few)
    if unread := unreadable_warning(frames):
        warnings.append(unread)
    if not any(f.cls == "light" for f in frames):
        warnings.append("no light frames found; check the contact sheets and set classes by hand")
    if not mosaic and (hint := mosaic_hint(groups)):
        warnings.append(hint)

    sheets = write_records(frames, plan, sets, library_sets, smalls, out, manifest_path, inv)

    light_groups = _light_group_rows(groups, medians, min_frames)
    summary = {
        "status": "ok",
        "source": str(session.target), "night": session.night,
        "raw_files": len(files), "jpeg_pairs": sum(1 for _, j in files if j),
        **counts_and_span(frames),
        "hand_overrides": len(overrides),
        "time_span": time_span(frames),
        "light_groups": light_groups,
        "calibration_plan": plan_summary(plan),
        "calibration_check": check,
        "warnings": warnings,
        "outputs": {"manifest": str(manifest_path), "summary": str(layout.at(out, "summary.json")),
                    "calibration_plan": str(layout.at(out, "calibration_plan.csv")), "contact_sheets": sheets},
    }
    write_json(layout.to(out, "summary.json"), summary)
    return clean(summary)


def calibration_check(plan: list[dict], sets: list, night: str, inv: dict | None = None) -> tuple[list[dict], list[str]]:
    """The calibration check of each group's flat (astrocore.calcheck.plan_check) and each flat set's
    exposure (flat_exposure_check): (findings, warnings not already among the plan's own notes).
    Shared by deepskyproc's and cometproc's inventory."""
    from . import calcheck
    by_id = {s.id: s for s in sets}
    found = [f for row in plan for f in calcheck.plan_check(row, by_id, night)]
    if (inv or {}).get("flat_exposure_check", True):
        found += flat_exposure_check(plan, by_id, inv or {})
    # 'no flat' and 'fits no better than no flat' are in the plan's notes, which are warned already
    return found, [m for m, _i in calcheck.warnings([f for f in found if f["kind"] in ("flat_age", "flat_exposure")])]


def flat_exposure_check(plan: list[dict], by_id: dict, inv: dict, n: int = 3) -> list[dict]:
    """Each flat set the plan uses, once: its level against inventory.flat_target_level, from up to
    `n` of its frames, with a suggested exposure when it is under- or over-exposed (#231)."""
    from . import calcheck
    from .calibrate import _evenly
    users: dict[str, list[str]] = defaultdict(list)
    for row in plan:
        f = row.get("flat") or "none"
        if f != "none" and f in by_id:
            users[f].append(row["group"])
    out = []
    for sid, groups in users.items():
        fs = by_id[sid]
        if fs.master:                     # its frames' level isn't in it any more
            continue
        ms = []
        for p in _evenly(list(fs.files), n):
            try:
                img, meta = _frames.read_mosaic(Path(p))
            except Exception:  # noqa: BLE001 - an unreadable flat is reported by the inventory itself
                continue
            ms.append(calcheck.flat_level(img, meta))
        f = calcheck.flat_exposure(ms, float(fs.exposure_s), flat_name=sid, groups=groups,
                                   target=float(inv.get("flat_target_level", 0.45)),
                                   low=float(inv.get("flat_level_low", 0.2)),
                                   high=float(inv.get("flat_level_high", 0.75)))
        if f:
            out.append(f)
    return out


def _r(x, nd=2):
    return None if x is None or not isinstance(x, (int, float)) or not math.isfinite(x) else round(float(x), nd)


def _plan_lines(r: dict) -> list[str]:
    """One light group's calibration plan, as print_summary shows it."""
    lines = [f"  {r['group']}:", f"      bias {r['bias']}",
             f"      dark {r['dark']}" + (f"  (scaled x{r['dark_scale']})" if r["dark_scale"] else ""),
             f"      flat {r['flat']}" + (f"  (fit {r['flat_score']})" if r["flat_score"] else "")]
    if r["flat"] != "none":
        lines.append(f"           calibrated with {r['flat_dark'] if r['flat_dark'] != 'none' else r['flat_bias']}")
    return lines


def _check_lines(findings: list[dict]) -> list[str]:
    """The calibration check's information findings under their heading (nothing when none)."""
    infos = [f for f in findings if f.get("level") == "info"]
    return ["Calibration check:"] + [f"  {f['message']}" for f in infos] if infos else []


def print_summary(s: dict, file=None) -> None:
    file = file or sys.stderr
    if s.get("status") != "ok":
        print(f"Nothing to do: {s.get('status')}", file=file)
        return
    p = lambda *a: print(*a, file=file)  # noqa: E731
    p("")
    p("Frames by class: " + ", ".join(f"{k} {v}" for k, v in s["counts"].items()))
    p("Light groups:")
    for g in s["light_groups"]:
        p(f"  {g['group']:28s} {g['light']:4d} used, {g['reject']:3d} rejected, "
          f"{g['exposure_total_s'] / 60:6.1f} min, FWHM {g['fwhm_px']} px, {g['stars']} stars"
          + ("" if g["stacked"] else "  (too few to stack)"))
    p("Calibration:")
    for r in s["calibration_plan"]:
        for line in _plan_lines(r):
            p(line)
    for line in _check_lines(s.get("calibration_check", [])):
        p(line)
    for w in s["warnings"]:
        p(f"WARNING: {w}")
    p(f"\nManifest: {s['outputs']['manifest']}")
    p(f"Calibration plan: {s['outputs']['calibration_plan']}")
    if s["outputs"]["contact_sheets"]:
        p(f"Contact sheets: {Path(s['outputs']['contact_sheets'][0]).parent}")
