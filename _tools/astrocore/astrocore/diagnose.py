"""Why does my picture look like this? (#1249): rules over a finished picture and the linear image it was
stretched from, each saying what is seen, how strongly, and which finish setting to change to what.

  black point clipped   the sky in the picture is crushed to black: much of it at the bottom of the scale,
                        or the sky itself nearly black
  gradient left         the sky in the picture brightens towards one side or corner
  banding left          rows or columns of the linear sky stand out of its noise
  colour cast           the sky in the picture is tinted (judged on the sky only, so a red nebula is not a cast)
  bloated stars         the stretch widens the stars far beyond their size in the linear image
  soft stars            the stars are wide already in the linear image: focus, seeing or tracking, which no
                        finish setting mends (said, not given a setting)

The sky is what the finish's own background fit would call sky: cells of the frame, nebula, galaxy and cluster
glow rejected round by round above a plane (finish.background_builtin). When those cells are too few, or bunched
on one side, a frame-filling nebula is the likelier reading than a gradient or a cast, and those two rules say
that they couldn't judge rather than guess. False alarms do more harm than a missed finding, so every limit
errs towards silence.

The limits come from synthetic pictures (astrocore/tests/test_diagnose.py): a fault planted is flagged, the clean
picture isn't, and the setting named measurably lessens the fault. They have not yet been tuned on many real
pictures.

A finding has the session health report's shape (astrocore.health.finding): {"kind", "level", "group",
"message", numbers}, with level "change" (a setting to change: "setting", "now", "to") or "info" (nothing in
the finish mends it). `write` puts the report in diagnosis.json (for AstroProc) and diagnosis.md (to read),
beside the picture. It changes nothing in the picture.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .events import clean, write_json
from .health import finding

FILE_JSON = "diagnosis.json"
FILE_MD = "diagnosis.md"
FORMAT = 1
CHANGE, INFO = "change", "info"

LEVEL = 1 / 255                 # one step of an 8-bit picture
CELLS = 16                      # the sky is judged in about this many cells across
SKY_SHARE = 0.15                # at least this share of the cells must be sky (and SKY_MIN_CELLS of them) ...
SKY_MIN_CELLS = 20
SKY_QUARTERS = 3                # ... spread over at least this many quarters of the frame
CLIP_LEVEL = 1.5 * LEVEL        # a sky pixel this dark is black in the picture
CLIP_SHARE = 0.05               # more than 5 % of the sky black: clipped
DARK_SKY = 4 * LEVEL            # the sky's median below 4 of 255: the sky is crushed
GRADIENT_LEVELS = 4.0           # the sky's smooth brightness spanning at least 4 of 255 ...
GRADIENT_SHARE = 0.25           # ... and a quarter of the sky's own brightness in the picture
GRADIENT_SPREAD = 0.12          # ... with a region beside the brightest at least 12 % of the way up ...
GRADIENT_ONE_SIDE = 0.3         # ... and the region opposite it within 30 % of the darkest: one-sided, not a dome
REGION_DARK = 25                # each border region's sky: its darkest quarter of cells
CAST_REGIONS = 3                # a cast in at least three of the eight border regions
SATURATION_HIGH = 1.3           # colour strength above this makes a small leftover tint show
CAST_LEVELS = 2.5               # one colour of the sky at least 2.5 of 255 away from the others' mean ...
CAST_SHARE = 0.12               # ... and 12 % of the sky's brightness
BAND_RATIO = 4.0                # row (or column) means spread 4x their noise ...
BAND_NOISE = 0.08               # ... and at least 8 % of a pixel's noise
BAND_SMOOTH = 33                # rows' means compared with their neighbourhood of this many rows
BLOAT_RATIO = 2.4               # stars this much wider in the picture than in the linear image
BLOAT_MIN_PX = 5.0              # ... and at least this wide in the picture
SOFT_PX = 7.0                   # stars this wide (FWHM, px) in the linear image: soft before the finish
SOFT_ELONG = 1.5                # ... or this elongated
STARS_WINDOW = 2048             # stars measured in the middle of the frame, at most this many px across
MIN_STARS = 12


# ============================================================================ the sky
def sky_cells(lin: np.ndarray, valid: np.ndarray, cells: int = CELLS) -> dict:
    """The cells the finish's background fit keeps as sky in the linear image (a plane, nebula rejected):
    their centres, the cell size and which cells are sky; plus whether there is enough sky, spread widely
    enough, to judge a gradient or a cast on."""
    from .finish import background_builtin
    h, w = lin.shape[:2]
    bg = background_builtin(lin, valid, 1, cells=cells)
    ys, xs, keep = bg["cells"]
    if keep is None or not len(ys):
        return {"ok": False, "why": "too little of the frame has data to judge the sky", "ys": ys, "xs": xs,
                "keep": np.zeros(len(ys), bool), "c": max(8, int(round(w / cells)))}
    quarters = {(int(y >= h / 2), int(x >= w / 2)) for y, x in zip(ys[keep], xs[keep], strict=False)}
    share = float(keep.mean())
    ok = share >= SKY_SHARE and int(keep.sum()) >= SKY_MIN_CELLS and len(quarters) >= SKY_QUARTERS
    why = "" if ok else ("the sky is too little of the frame to judge (nebula or galaxy fills it)"
                         if share < SKY_SHARE else "the sky is only on one side of the frame")
    return {"ok": ok, "why": why, "ys": ys, "xs": xs, "keep": keep, "c": int(bg["cell_px"]), "share": share,
            "quarters": len(quarters)}


def _cell_values(img: np.ndarray, valid: np.ndarray, sky: dict) -> np.ndarray:
    """The median of each colour and of the brightness in each sky cell of img."""
    c = sky["c"]
    out = []
    for y, x in zip(sky["ys"][sky["keep"]], sky["xs"][sky["keep"]], strict=False):
        sl = (slice(int(y - c / 2), int(y + c / 2)), slice(int(x - c / 2), int(x + c / 2)))
        v = valid[sl]
        px = img[sl][v]
        out.append(list(np.median(px, axis=0)) + [float(np.median(px.mean(axis=1)))])
    return np.array(out).reshape(-1, 4)


def _sky_pixels(look: np.ndarray, valid: np.ndarray, sky: dict, step: int = 2) -> np.ndarray:
    """The picture's brightness at the sky cells' pixels (every step-th pixel)."""
    c = sky["c"]
    lum = look.mean(axis=2)
    parts = []
    for y, x in zip(sky["ys"][sky["keep"]], sky["xs"][sky["keep"]], strict=False):
        sl = (slice(int(y - c / 2), int(y + c / 2), step), slice(int(x - c / 2), int(x + c / 2), step))
        parts.append(lum[sl][valid[sl]])
    return np.concatenate(parts) if parts else np.zeros(0)


# ============================================================================ the rules
def black_point(look: np.ndarray, valid: np.ndarray, sky: dict, fs: dict) -> dict | None:
    """The sky crushed to black in the picture: many sky pixels at the bottom, or the sky nearly black."""
    px = _sky_pixels(look, valid, sky)
    if px.size < 1000:
        return None
    share = float((px < CLIP_LEVEL).mean())
    med = float(np.median(px))
    if share < CLIP_SHARE and med >= DARK_SKY:
        return None
    what = (f"the sky is nearly black ({med * 255:.1f} of 255)" if med < DARK_SKY
            else f"{share:.0%} of the sky is black in the picture")
    setting, now, to = _brighter_sky(fs, med)
    if setting is None:
        return finding("black_clipped", f"Black point clipped: {what}. No finish setting here lifts it.",
                       level=INFO, share=share, sky_level_8bit=round(med * 255, 1))
    return _change("black_clipped", f"Black point clipped: {what}, so the faint sky and its noise are lost.",
                   setting, now, to, share=share, sky_level_8bit=round(med * 255, 1))


def _brighter_sky(fs: dict, med: float):
    """The setting that lifts a crushed sky: the sky's brightness when it is set low, else the black point further
    below the sky."""
    sl = _num(fs.get("sky_level"))
    if sl is not None and sl < 0.05 and med < DARK_SKY:
        return "sky_level", sl, 0.07
    sm = _num(fs.get("shadows_mad"))
    if sm is not None:
        return "shadows_mad", sm, round(min(sm + 1.5, 6.0), 1) if sm < 6.0 else None
    if sl is not None and sl < 0.12:
        return "sky_level", sl, round(min(sl + 0.04, 0.12), 2)
    return None, None, None


def regions(look: np.ndarray, valid: np.ndarray, cells: int = CELLS) -> list[dict]:
    """The frame's border in eight regions (its corners and the middles of its edges, a 3 x 3 grid without the
    centre), each with the colour and brightness of its darkest quarter of cells: the sky there, even where a
    nebula or galaxy reaches into the region."""
    from .finish import _sky_cells
    h, w = look.shape[:2]
    c = max(8, int(round(w / cells)))
    ys, xs, vals = _sky_cells(look, valid, c, h // c, w // c)
    out = []
    if len(vals) < 24:
        return out
    for i in range(3):
        for j in range(3):
            if i == 1 and j == 1:
                continue
            m = (np.minimum((ys / h * 3).astype(int), 2) == i) & (np.minimum((xs / w * 3).astype(int), 2) == j)
            if m.sum() < 2:
                continue
            v = vals[m]
            dark = v[:, 3] <= np.percentile(v[:, 3], REGION_DARK)
            out.append({"row": i, "col": j, "y": (i + 0.5) / 3, "x": (j + 0.5) / 3,
                        "rgb": np.median(v[dark, :3], axis=0), "level": float(np.median(v[dark, 3]))})
    return out


def _place(r: dict) -> str:
    return {(0, 0): "top left", (0, 1): "top", (0, 2): "top right", (1, 0): "left", (1, 2): "right",
            (2, 0): "bottom left", (2, 1): "bottom", (2, 2): "bottom right"}[(r["row"], r["col"])]


def _neighbours(a: dict, b: dict) -> bool:
    return a is not b and abs(a["row"] - b["row"]) <= 1 and abs(a["col"] - b["col"]) <= 1


def gradient(look: np.ndarray, valid: np.ndarray, fs: dict, regs: list[dict] | None = None) -> dict | None:
    """The sky brighter on one side or corner of the frame than on the opposite one: the darkest sky of the eight
    border regions. A glow that one region alone shows (its neighbours at the darkest level) is more likely a
    nebula or galaxy reaching in than a gradient, and one bright on opposite sides too (a dome) is the glow of
    something filling the frame: neither is counted."""
    regs = regions(look, valid) if regs is None else regs
    if len(regs) < 6:
        return None
    lv = np.array([r["level"] for r in regs])
    hi = regs[int(np.argmax(lv))]
    lo_v, hi_v = float(lv.min()), float(lv.max())
    span = hi_v - lo_v
    base = max(float(np.median(lv)), LEVEL)
    if span < GRADIENT_LEVELS * LEVEL or span < GRADIENT_SHARE * base:
        return None
    if not any(_neighbours(hi, r) and r["level"] - lo_v >= GRADIENT_SPREAD * span for r in regs):
        return None                 # one region alone: a nebula or galaxy reaching in
    opposite = [r for r in regs if (r["row"], r["col"]) == (2 - hi["row"], 2 - hi["col"])]
    if opposite and opposite[0]["level"] - lo_v > GRADIENT_ONE_SIDE * span:
        return None                 # bright on both sides: the glow of something filling the frame
    what = (f"the sky is brighter towards the {_place(hi)} by {span * 255:.0f} of 255 ({span / base:.0%} of its "
            "brightness)")
    nums = {"span_8bit": round(span * 255, 1), "share": span / base, "brightest": _place(hi)}
    deg = _num(fs.get("background_degree"))
    engine = str(fs.get("engine") or "builtin")
    if engine == "graxpert" and _num(fs.get("graxpert_smoothing")) is not None:
        sm = _num(fs["graxpert_smoothing"])
        if sm > 0.0:
            return _change("gradient", f"Gradient left: {what}.", "graxpert_smoothing", sm,
                           round(max(sm - 0.1, 0.0), 2), **nums)
    if deg is not None and deg < 4:
        return _change("gradient", f"Gradient left: {what}. A sky model of one degree more follows it; it can "
                       "also take some of a nebula that fills the frame.", "background_degree", int(deg),
                       int(deg) + 1, **nums)
    return finding("gradient", f"Gradient left: {what}. The sky model is already at its highest degree: better "
                   "flats, or the gradient taken out by hand, mend it.", level=INFO, **nums)


def _side(dx: float, dy: float) -> str:
    """'towards the top left' and so on, from the dark cell to the bright one (y down)."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "unevenly"
    ang = np.degrees(np.arctan2(-dy, dx)) % 360
    names = ("right", "top right", "top", "top left", "left", "bottom left", "bottom", "bottom right")
    return "towards the " + names[int(((ang + 22.5) % 360) // 45)]


def colour_cast(look: np.ndarray, valid: np.ndarray, fs: dict, regs: list[dict] | None = None) -> dict | None:
    """The sky's colour in the picture, in the darkest sky of the eight border regions: one colour away from the
    mean of the three in at least CAST_REGIONS of them (all over the frame, or on one side)."""
    regs = regions(look, valid) if regs is None else regs
    if len(regs) < 6:
        return None
    rgb = np.array([r["rgb"] for r in regs])
    d = rgb - rgb.mean(axis=1, keepdims=True)
    mag = np.abs(d).max(axis=1)
    base = np.maximum(rgb.mean(axis=1), LEVEL)
    cast = (mag >= CAST_LEVELS * LEVEL) & (mag >= CAST_SHARE * base)
    if cast.sum() < CAST_REGIONS:
        return None
    dm = np.median(d[cast], axis=0)
    off = float(np.abs(dm).max())
    if cast.all():
        where = "all over the sky"
    else:
        names = [_place(r) for r, c in zip(regs, cast, strict=False) if c]
        where = "towards the " + (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0])
    what = f"the sky is {_tint(dm)} {where} ({off * 255:.1f} of 255 off neutral)"
    nums = {"rgb_offset_8bit": [round(float(v) * 255, 1) for v in dm], "off_8bit": round(off * 255, 1),
            "regions": int(cast.sum())}
    if fs.get("background_colour_detail") is False:
        return _change("colour_cast", f"Colour cast: {what}.", "background_colour_detail", False, True, **nums)
    if str(fs.get("colour", "")) == "none":
        to = "matrix" if "graxpert_path" not in fs else "auto"
        return _change("colour_cast", f"Colour cast: {what}; the colour isn't calibrated.", "colour", "none", to,
                       **nums)
    sat = _num(fs.get("saturation"))
    if sat is not None and sat > SATURATION_HIGH:
        return _change("colour_cast", f"Colour cast: {what}; the strong colour setting makes a small tint show.",
                       "saturation", sat, SATURATION_HIGH, **nums)
    return finding("colour_cast", f"Colour cast: {what}. No finish setting is left to take it out: it comes from "
                   "the sky's colour changing across the frame (light pollution, a filter), so better flats, or "
                   "faint nebula all over the frame.", level=INFO, **nums)


def _tint(d: np.ndarray) -> str:
    """'reddish', 'magenta' ... from each colour's departure from the mean."""
    hi = [n for n, v in zip(("red", "green", "blue"), d, strict=False) if v > 0.5 * np.abs(d).max()]
    lo = [n for n, v in zip(("red", "green", "blue"), d, strict=False) if v < -0.5 * np.abs(d).max()]
    if len(hi) == 1:
        return {"red": "reddish", "green": "greenish", "blue": "bluish"}[hi[0]]
    if len(lo) == 1:
        return {"red": "cyan", "green": "magenta", "blue": "yellowish"}[lo[0]]
    return "tinted"


def banding(lin: np.ndarray, valid: np.ndarray, fs: dict) -> dict | None:
    """Rows or columns of the linear sky standing out of its noise: each line's mean over the sky's pixels,
    against its neighbourhood, compared with what the noise alone gives."""
    from .stars import robust_noise
    lum = lin.mean(axis=2)
    v = lum[valid]
    if v.size < 10000:
        return None
    med = float(np.median(v))
    noise = robust_noise(np.where(valid, lum, med)) or 1e-12
    sky = valid & (lum < med + 2.5 * noise) & (lum > med - 5 * noise)
    worst = None
    for axis, name in ((1, "rows"), (0, "columns")):
        n = sky.sum(axis=axis)
        ok = n > 0.3 * (lum.shape[axis])
        if ok.sum() < 3 * BAND_SMOOTH:
            continue
        means = np.where(sky, lum, 0).sum(axis=axis) / np.maximum(n, 1)
        idx = np.flatnonzero(ok)
        m = means[idx]
        from scipy.ndimage import median_filter
        hp = m - median_filter(m, BAND_SMOOTH, mode="nearest")
        spread = 1.4826 * float(np.median(np.abs(hp - np.median(hp))))
        expect = noise / np.sqrt(float(np.median(n[idx])))
        ratio = spread / max(expect, 1e-12)
        if ratio >= BAND_RATIO and spread >= BAND_NOISE * noise and (worst is None or ratio > worst[1]):
            worst = (name, ratio, spread / noise)
    if worst is None:
        return None
    name, ratio, amp = worst
    what = f"{name} of the sky stand out {ratio:.0f}x more than its noise ({amp:.0%} of a pixel's noise)"
    if fs.get("deband") is False:
        return _change("banding", f"Banding left: {what}.", "deband", False, True, lines=name, ratio=ratio,
                       of_noise=amp)
    return finding("banding", f"Banding left: {what}. The finish's banding removal is already on; it is the "
                   "camera's read-out pattern, best taken out from each frame before stacking "
                   "(stack.deband_frames) or by a bias or dark library.", level=INFO, lines=name, ratio=ratio,
                   of_noise=amp)


def stars(lin: np.ndarray, look: np.ndarray, valid: np.ndarray, fs: dict) -> list[dict]:
    """Bloated stars (the stretch widened them) and soft stars (wide already in the linear image)."""
    from . import stars as _stars
    h, w = lin.shape[:2]
    s = min(STARS_WINDOW, h, w)
    y0, x0 = (h - s) // 2, (w - s) // 2
    sl = (slice(y0, y0 + s), slice(x0, x0 + s))
    v = valid[sl]
    if v.mean() < 0.5:
        return []
    a = _stars.shape_stats(_stars.detect(lin[sl].mean(axis=2), valid=v, noise_in_valid=True, max_stars=200))
    b_st = _stars.detect(look[sl].mean(axis=2), valid=v, noise_in_valid=True, max_stars=200)
    b = _stars.shape_stats(b_st)
    if not np.isfinite(a["fwhm"]) or b_st["count"] < MIN_STARS:
        return []
    out = []
    if a["fwhm"] >= SOFT_PX or a["elong"] >= SOFT_ELONG:
        why = (f"elongated ({a['elong']:.2f})" if a["elong"] >= SOFT_ELONG else f"{a['fwhm']:.1f} px wide")
        out.append(finding("soft_stars", f"Soft stars: they are {why} in the linear image already, before any "
                           "stretch. That is focus, seeing or tracking, which no finish setting mends.",
                           level=INFO, fwhm_px=a["fwhm"], elongation=a["elong"]))
    ratio = b["fwhm"] / max(a["fwhm"], 0.5) if np.isfinite(b["fwhm"]) else float("nan")
    if np.isfinite(ratio) and ratio >= BLOAT_RATIO and b["fwhm"] >= BLOAT_MIN_PX:
        what = (f"the stars are {ratio:.1f}x wider in the picture than in the linear image "
                f"({b['fwhm']:.1f} px against {a['fwhm']:.1f})")
        nums = {"ratio": ratio, "fwhm_px": a["fwhm"], "picture_fwhm_px": b["fwhm"]}
        red = fs.get("star_reduction")
        if red is not None and str(red) in ("off", "light"):
            out.append(_change("bloated_stars", f"Bloated stars: {what}.", "star_reduction", str(red),
                               "light" if str(red) == "off" else "strong", **nums))
        elif _num(fs.get("stars")) is not None and _num(fs["stars"]) > 0.5:
            out.append(_change("bloated_stars", f"Bloated stars: {what}.", "stars", _num(fs["stars"]),
                               round(max(_num(fs["stars"]) - 0.3, 0.4), 2), **nums))
        else:
            out.append(finding("bloated_stars", f"Bloated stars: {what}. A gentler stretch "
                               "(finish.stretch) keeps them smaller, at the cost of the faint parts.", level=INFO,
                               **nums))
    return out


# ============================================================================ the report
def _num(v) -> float | None:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def _change(kind: str, message: str, setting: str, now, to, **numbers) -> dict:
    f = finding(kind, message, level=CHANGE, setting=f"finish.{setting}", now=now, to=to, **numbers)
    f["level"] = CHANGE
    return f


def diagnose(lin: np.ndarray, look: np.ndarray, valid: np.ndarray, fs: dict, tool: str = "", look_name: str = "",
             title: str = "") -> dict:
    """The findings for one picture (look, 0..1) and the linear image it was stretched from. fs: the finish
    settings that made it (resolved: presets filled in). Never raises: a rule that fails is left out and said."""
    h, w = lin.shape[:2]
    findings: list[dict] = []
    not_judged: dict[str, str] = {}
    sky = sky_cells(lin, valid)
    rules = [("black point", lambda: black_point(look, valid, sky, fs)),
             ("banding", lambda: banding(lin, valid, fs)),
             ("stars", lambda: stars(lin, look, valid, fs))]
    regs = regions(look, valid)
    if sky["ok"] and len(regs) >= 6:
        rules[1:1] = [("gradient", lambda: gradient(look, valid, fs, regs)),
                      ("colour cast", lambda: colour_cast(look, valid, fs, regs))]
    else:
        not_judged["gradient"] = not_judged["colour cast"] = sky["why"] or "too little of the frame's border has data"
    for name, rule in rules:
        try:
            got = rule()
        except Exception as e:  # noqa: BLE001 - a rule must never stop the finish
            not_judged[name] = f"not judged ({type(e).__name__}: {e})"
            continue
        findings += got if isinstance(got, list) else ([got] if got else [])
    for f in findings:
        f["group"] = look_name
    n = len(findings)
    summary = (f"{n} thing{'s' if n != 1 else ''} in the picture worth knowing." if n
               else "Nothing in the picture points to a clipped black point, a gradient, banding, a colour cast or "
                    "bloated stars.")
    return clean({"format": FORMAT, "tool": tool, "stage": "finish", "kind": "picture", "title": title,
                  "look": look_name, "findings": findings, "summary": summary, "not_judged": not_judged,
                  "sky": {"cells": int(len(sky["keep"])), "sky_cells": int(np.sum(sky["keep"])),
                          "judged": bool(sky["ok"])},
                  "basis": "the picture and the linear image it was stretched from"})


def changes(rep: dict) -> dict:
    """The settings the findings name, as {"finish": {key: value}}: a run from finish with these."""
    out = {}
    for f in rep.get("findings") or []:
        if f.get("level") == CHANGE and str(f.get("setting", "")).startswith("finish."):
            out[f["setting"].split(".", 1)[1]] = f["to"]
    return {"finish": out} if out else {}


def summary(result: dict) -> dict | None:
    """report.json's diagnosis: the summary, the findings' kinds and the settings they name (None when none ran)."""
    rep = (result or {}).get("report")
    if not rep:
        return None
    return {"summary": rep["summary"], "kinds": [f["kind"] for f in rep["findings"]], "changes": changes(rep),
            "file": FILE_JSON}


def markdown(rep: dict) -> str:
    lines = [f"# Why the picture looks like this: {rep.get('title') or rep.get('look') or ''}".rstrip(": "), "",
             rep["summary"], ""]
    for f in rep.get("findings") or []:
        line = f"- {f['message']}"
        if f.get("level") == CHANGE:
            line += f" **Change `{f['setting']}` from `{f['now']}` to `{f['to']}`.**"
        lines.append(line)
    if rep.get("findings"):
        lines.append("")
    for k, why in (rep.get("not_judged") or {}).items():
        lines.append(f"- Not judged, {k}: {why}.")
    if rep.get("not_judged"):
        lines.append("")
    lines += [f"From {rep.get('basis')}. Rule-based (astrocore.diagnose), with limits from synthetic pictures; it "
              f"changes nothing in the picture. The same findings are in {FILE_JSON}.", ""]
    return "\n".join(lines)


def write(out_dir: Path, rep: dict) -> dict:
    """diagnosis.json and diagnosis.md in out_dir; returns their paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / FILE_JSON, rep)
    (out_dir / FILE_MD).write_text(markdown(rep), encoding="utf-8")
    return {"diagnosis": str(out_dir / FILE_MD), "diagnosis_json": str(out_dir / FILE_JSON)}


def run(out_dir: Path, lin: np.ndarray, looks: dict, valid: np.ndarray, fs: dict, tool: str = "", title: str = "",
        reporter=None) -> dict:
    """Diagnose the natural look (else the first), write the files and log the findings; never fails the run."""
    if not looks:
        return {}
    name = next((n for n in ("natural", "composite") if n in looks), next(iter(looks)))
    try:
        rep = diagnose(lin, looks[name], valid, fs, tool, name, title)
        paths = write(out_dir, rep)
    except Exception as e:  # noqa: BLE001 - the pictures are made; the diagnosis is extra
        if reporter is not None:
            reporter.warning(f"picture diagnosis not made ({type(e).__name__}: {e})")
        return {}
    if reporter is not None:
        reporter.info(f"picture: {rep['summary']}" + (f" ({FILE_MD})" if rep["findings"] else ""))
        for f in rep["findings"]:
            tail = f" Change {f['setting']} from {f['now']} to {f['to']}." if f.get("level") == CHANGE else ""
            reporter.info(f"  {f['message']}{tail}")
    return {"report": rep, "outputs": paths}
