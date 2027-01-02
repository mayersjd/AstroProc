"""Combined across image scales: a night's stacks of one planet taken at different image scales (no
Barlow, 2x, 3x) put on one grid and combined, each detail size weighted by its signal-to-noise ratio.

The one-scale combined results (combine.py) pool frames of captures at one image scale. A Barlow
changes the image scale, so those frames cannot be pooled; their stacks can. Each stack (a capture's,
or a one-scale combined result's in place of its captures) is resampled to the finest image scale
among them by the ratio of the planet's measured disc sizes, lined up on the finest stack by the
planet's own detail (any turn, since the camera is often turned when a Barlow goes in, a few per cent of
scale and a small shift; a stack that doesn't line up is left out), scaled to its brightness and combined spatial frequency by spatial frequency
(astrocore.scales): fine detail comes from the stacks that hold it, and the coarser stacks lower the
noise at the sizes they share. The noise images are combined the same way, so the finish works as on
any stack.

The planet turns between captures: a stack taken minutes before or after the finest one has its
details moved by ω R Δt at the disc's centre. That counts against it as a blur of half that size (its
fine detail weighs less), and stacks whose details moved more than combine.scales_max_rotation_blur
times the finest stack's blur are left out. The derotated result (derotate.py) uses them.

    <library>\\_processed\\Jupiter\\2026-01-10\\combined_0300-0312_scales_processed-<stamp>_v<version>\\

Written beside the captures' own and the one-scale combined results when stacks at two or more image
scales fit.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from . import __version__, combine, ephem, post
from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore import layout
from astrocore import scales as S
from astrocore.events import failure
from astrocore.lucky import sources
from astrocore.lucky.imgutil import disc_mask
from .config import planet_profile
from .events import TOOL

SUFFIX = "_scales"


def _mid(rec):
    t0, t1 = combine._start_end(rec)
    return None if t0 is None else 0.5 * (t0 + t1)


def units(results, combined) -> list[tuple[dict, dict]]:
    """The stacks that may be combined across image scales, as (record, result): every processed capture
    and one-scale combined result with a stack, except the captures a one-scale combined result already
    holds and overexposed ones."""
    out, inside = [], set()
    for crec, cres, _cout in combined or []:
        if cres.get("status") == "ok":
            inside.update(crec.get("members") or [])
            out.append((crec, cres))
    for rec, res in results:
        if res.get("status") == "ok" and rec["id"] not in inside:
            out.append((rec, res))
    return [(rec, res) for rec, res in out if _combinable(rec, res)]


def _combinable(rec: dict, res: dict) -> bool:
    """A result with a linear stack and a time, that isn't overexposed."""
    lin = res.get("linear") or {}
    note = str((res.get("post") or {}).get("note") or "")
    return bool(lin.get("stack")) and not note.startswith("overexposed") and _mid(rec) is not None


def candidates(units_, cfg) -> list[list[tuple[dict, dict]]]:
    """Groups (two or more) of stacks of one planet and night, each starting within combine.max_gap_min
    of the end of the one before (whatever the camera)."""
    cc = cfg["combine"]
    if not cc.get("enabled", True) or not cc.get("across_scales", True):
        return []
    gap = float(cc["max_gap_min"]) * 60.0
    by_key: dict = {}
    for rec, res in units_:
        by_key.setdefault((rec.get("planet"), str(Path(rec["output"]).parent)), []).append((rec, res))
    groups = []
    for us in by_key.values():
        us.sort(key=lambda u: combine._start_end(u[0])[0])
        cur = [us[0]]
        for u in us[1:]:
            if combine._start_end(u[0])[0] - max(combine._start_end(c[0])[1] for c in cur) <= gap:
                cur.append(u)
            else:
                groups.append(cur)
                cur = [u]
        groups.append(cur)
    return [g for g in groups if len(g) >= 2]


def _read(res):
    """(stack, noise or None) of a result, from its folder, in the stack's units (float32)."""
    out = Path(res["output"])
    lin = res.get("linear") or {}
    img = sources._imread(str(layout.at(out, lin["stack"])))
    if img is None:
        raise OSError(f"cannot read {layout.at(out, lin['stack'])}")
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    noise = None
    if lin.get("noise") and layout.at(out, lin["noise"]).is_file():
        n = sources._imread(str(layout.at(out, lin["noise"])))
        if n is not None and n.shape[:2] == a.shape[:2]:
            noise = n.astype(np.float32)
    return a, noise


def _bg(a, d):
    """The stack with its background (median outside the disc) taken off."""
    m = S.disc_mask(a.shape, d, grow=1.3) < 0.5
    if not m.any():
        return a
    if a.ndim == 3:
        return a - np.median(a[m], axis=0)[None, None, :]
    return a - float(np.median(a[m]))


def measure(group, align=True) -> list[dict]:
    """Each stack of a group with what combining needs: its image and noise (background off), its disc,
    blur (stack px) and the relative noise. With `align` (post.rgb_align) each stack's red and blue are
    lined up on its green first: the air shifts them differently in each, and once blended no single shift
    can undo it. Stacks without a measurable disc are dropped."""
    out = []
    for rec, res in group:
        try:
            a, n = _read(res)
        except OSError:
            continue
        d = S.disc(a)
        if d is None or d["diameter"] < 12:
            continue
        a = _bg(a, d)
        shifts = None
        if align and a.ndim == 3:
            shifts = post.align_colours(a, n, disc_mask(a[..., 1], rel=0.12, dilate=0),
                                        float(res["linear"].get("scale") or 1.0))
            d = S.disc(a) or d
        out.append(dict(_measured_stack(rec, res, a, n, d), rgb_shift=shifts))
    return out


def _measured_stack(rec: dict, res: dict, a, n, d: dict) -> dict:
    """One stack (image a with its background off, noise n, disc d) with its blur and relative noise."""
    lum = a.mean(axis=2) if a.ndim == 3 else a
    inner = S.disc_mask(a.shape, d, grow=0.8) > 0.5
    level = float(np.median(lum[inner])) if inner.any() else 0.0
    nl = None if n is None else (n.mean(axis=2) if n.ndim == 3 else n)
    rel = float(np.std(nl[inner])) / level if (nl is not None and level > 0) else None
    sigma = float((res.get("post") or {}).get("psf_sigma_px") or 0) or 1.5 * float(res["linear"].get("scale") or 1)
    return {"rec": rec, "res": res, "image": a, "noise": n, "disc": d, "sigma": sigma, "rel_noise": rel,
            "channels": 1 if a.ndim == 2 else a.shape[2], "mid": _mid(rec)}


def choose(stacks, cfg) -> tuple[dict | None, list, list]:
    """(the target stack, the stacks combined with it, [(id, why left out)]). The target is the finest
    image scale's least noisy stack; the others must have the same channels and have turned by no more
    than combine.scales_max_rotation_blur times the target's blur since it."""
    if len(stacks) < 2:
        return None, [], []
    tol = float(cfg["combine"]["max_scale_difference"])
    dmax = max(s["disc"]["diameter"] for s in stacks)
    finest = [s for s in stacks if s["disc"]["diameter"] >= dmax / (1 + tol)]
    tgt = min(finest, key=lambda s: s["rel_noise"] if s["rel_noise"] is not None else 1e9)
    period = planet_profile(cfg, tgt["rec"]["planet"]).get("rotation_period_h")
    limit = float(cfg["combine"]["scales_max_rotation_blur"]) * tgt["sigma"]
    used, left = [tgt], []
    for s in stacks:
        if s is tgt:
            continue
        off = S.rotation_offset_px(s["mid"] - tgt["mid"], 0.5 * tgt["disc"]["diameter"], period)
        s["offset_px"] = off
        if s["channels"] != tgt["channels"]:
            left.append((s["rec"]["id"], "colour and mono stacks are not combined"))
        elif off > limit:
            left.append((s["rec"]["id"], f"the planet turned too far between it and the finest stack "
                                         f"({off:.1f} px at the disc's centre, more than {limit:.1f})"))
        else:
            used.append(s)
    tgt["offset_px"] = 0.0
    if len(used) < 2 or len({_scale_group(s, used, tol) for s in used}) < 2:
        return None, [], left
    used.sort(key=lambda s: s["mid"])
    return tgt, used, left


def _scale_group(s, used, tol):
    """An index of the image scale `s` is at (stacks within max_scale_difference share one)."""
    ds = sorted({u["disc"]["diameter"] for u in used})
    groups = []
    for d in ds:
        if groups and d <= groups[-1][0] * (1 + tol):
            groups[-1].append(d)
        else:
            groups.append([d])
    return next(i for i, g in enumerate(groups) if s["disc"]["diameter"] in g)


NOT_LINED_UP = "its detail doesn't line up with the finest stack's at any turn"


def on_target_grid(tgt, used, log=print):
    """The stacks resampled onto the target's grid, lined up and scaled to its brightness: (the comparison
    window, the stacks, [(id, why left out)]). A stack whose detail can't be lined up with the target's is
    left out: blended by its outline alone it could be turned. Sets each stack's "warped", "warped_noise",
    "factor", "matrix", "turn_deg", "match" and "gain"."""
    shape = tgt["image"].shape
    td = tgt["disc"]
    soft = max(s["sigma"] * td["diameter"] / s["disc"]["diameter"] for s in used)
    window = S.disc_mask(shape, td, grow=1.0, soft=max(2.0, 0.5 * soft))
    kept, left = [], []
    for s in used:
        if s is tgt:
            M, fit = np.eye(2, 3), {"turn_deg": 0.0, "score": 1.0, "ok": True}
        else:
            M, fit = S.line_up(tgt["image"], s["image"], td, s["disc"])
        s["matrix"], s["turn_deg"], s["match"] = M, fit["turn_deg"], fit["score"]
        s["factor"] = float(np.sqrt(abs(np.linalg.det(M[:, :2]))))
        if not fit["ok"]:
            left.append((s["rec"]["id"], f"{NOT_LINED_UP} (they match {fit['score']:.2f} at best, "
                                         f"{S.LINED_UP:g} needed)"))
            continue
        if abs(s["turn_deg"]) > 5:
            log(f"    {s['rec']['id']}: turned by {s['turn_deg']:.0f} degrees to line up (the camera was turned)")
        kept.append(s)
        s["warped"] = tgt["image"] if s is tgt else S.warp(s["image"], M, shape)
        s["warped_noise"] = None if s["noise"] is None else (s["noise"] if s is tgt else S.warp(s["noise"], M, shape))
    inner = S.disc_mask(shape, td, grow=0.85) > 0.5
    for s in kept:
        g = np.ones(1, np.float32) if s is tgt else S.match_gain(s["warped"], tgt["image"], inner, sigma=soft)
        s["gain"] = g
        if s is not tgt:
            gg = g if s["warped"].ndim == 3 else float(g[0])
            s["warped"] = s["warped"] * gg
            if s["warped_noise"] is not None:
                s["warped_noise"] = s["warped_noise"] * gg
    return window, kept, left


def weights(tgt, used, window):
    """Per-frequency weights of the stacks (astrocore.scales.frequency_weights) and their summary."""
    shape = tgt["image"].shape
    members = []
    for s in used:
        f, sig = S.radial_power(s["warped"], window)
        if s["warped_noise"] is not None:
            _, nz = S.radial_power(s["warped_noise"], window)
        else:
            # no noise image (an older result): white noise of its measured level on its own pixels
            # (variance per own pixel, spread over factor^2 target pixels, up to its resolution limit)
            lum = s["warped"].mean(axis=2) if s["warped"].ndim == 3 else s["warped"]
            v = ((s["rel_noise"] or 0.01) * float(np.median(lum[window > 0.5]))) ** 2
            nz = v * float((window ** 2).sum()) * np.ones_like(f) * S.band_limit(f, 0.5 / s["factor"]) ** 2
        members.append({"f": f, "signal": sig, "noise": nz, "nyquist": 0.5 / s["factor"],
                        "offset_px": s.get("offset_px", 0.0)})
    return S.frequency_weights(shape[:2], members)


def run(group_stacks, cfg, out, prog, write_outputs, prev=None):
    """Combine the chosen stacks (choose()) into `out`. Returns (record, result)."""
    t0 = time.time()
    tgt, used = group_stacks
    rec = record(used)
    planet = rec["planet"]
    result, gear = _first_result(tgt, rec, planet, out, prev)
    try:
        prog.log(f"[{planet}] {rec['id']}  ({len(used)} stacks at "
                 f"{len({round(s['disc']['diameter']) for s in used})} image scales, on the grid of "
                 f"{tgt['rec']['id']})")
        window, used, left = on_target_grid(tgt, used, prog.log)
        warn_left_out(result, left, prog)
        if len(used) < 2:
            result.update(status="nothing", reason="no other stack lines up with the finest one: "
                                                   "its own result is the combined one")
            return rec, result
        rec.update(record(used), id=rec["id"], output=rec["output"])      # (the folder keeps its name)
        result.update({k: rec[k] for k in ("members", "files", "camera")})
        ws, summary = weights(tgt, used, window)
        image = S.combine([s["warped"] for s in used], ws)
        noises = [s["warped_noise"] for s in used]
        noise = S.combine(noises, ws) if all(n is not None for n in noises) else None
        result["combined_scales"] = _scales_record(tgt, used, summary, cfg)
        _log_weights(prog, used, summary)
        Path(out).mkdir(parents=True, exist_ok=True)
        lossy = any(bool((s["res"].get("linear") or {}).get("lossy")) for s in used)
        # the stacks are already the right way round (a mirrored setup was flipped back in each)
        g = None if gear is None else dict(gear, mirrored=False)
        result["rgb_shift_before"] = tgt.get("rgb_shift")
        scale = float(tgt["res"]["linear"].get("scale") or 1.0)
        write_outputs(result, Path(out), image, noise, scale, None, None, g, cfg, planet, lossy, prog)
        result["status"] = "ok"
        prog.log(f"    combined {len(used)} stacks in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - a failed combination must not stop the run
        result.update(failure(e))
    result["elapsed_s"] = round(time.time() - t0, 1)
    return rec, result


def warn_left_out(result: dict, left: list, prog) -> None:
    """The stacks left out of a combined result while lining them up, in its warnings and the log."""
    for i, why in left:
        result["warnings"].append(f"{i} was left out: {why}")
        prog.log(f"    {i} left out: {why}")


def _first_result(tgt: dict, rec: dict, planet: str, out, prev) -> tuple[dict, dict | None]:
    """The result's record before combining (the group's details, the central meridian at
    mid-capture, the target stack's gear) and that gear."""
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "files", "members")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=rec["output"],
                  previous=str(prev) if prev else None, warnings=[])
    cm = ephem.central_meridian_mid(planet, rec.get("start_utc"), rec.get("duration_s"))
    if cm:
        result["central_meridian"] = cm
    gear = tgt["res"].get("gear")
    if gear is not None:
        result["gear"] = dict(gear, mismatches=list(gear.get("mismatches") or []))
    return result, gear


def _scales_record(tgt: dict, used: list[dict], summary: list[dict], cfg: dict) -> dict:
    """The result's "combined_scales": the target stack and, per stack, its scale, rotation, gains,
    blur and weights."""
    return {
        "target": tgt["rec"]["id"], "target_time_utc": _iso(tgt["mid"]),
        "max_rotation_blur": cfg["combine"]["scales_max_rotation_blur"],
        "stacks": [{"id": s["rec"]["id"], "output": s["res"].get("output"),
                    "disc_px": round(s["disc"]["diameter"], 1), "factor": round(s["factor"], 4),
                    "rotation_deg": s["turn_deg"], "match": round(float(s["match"]), 3), "registered": True,
                    "gain": [round(float(x), 4) for x in s["gain"]], "rgb_shift_native_px": s.get("rgb_shift"),
                    "rotation_offset_px": round(float(s.get("offset_px", 0.0)), 2),
                    "blur_sigma_px": round(s["sigma"], 2), "minutes_from_target": round((s["mid"] - tgt["mid"]) / 60, 2),
                    **sm} for s, sm in zip(used, summary, strict=True)]}


def _log_weights(prog, used: list[dict], summary: list[dict]) -> None:
    """Each stack's scale factor and its share of the coarse (and fine) detail."""
    for s, sm in zip(used, summary, strict=True):
        prog.log(f"    {s['rec']['id']}: x{s['factor']:.2f}, weight {sm['share_coarse']:.2f} at coarse detail"
                 + (f", {sm['share_fine']:.2f} at fine" if sm["share_fine"] is not None else ""))


def _iso(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(used) -> dict:
    """A catalogue-like record of a result across image scales (for session.json and the events)."""
    recs = [s["rec"] for s in used]
    starts = [combine._start_end(r)[0] for r in recs]
    ends = [combine._start_end(r)[1] for r in recs]
    first = recs[int(np.argmin(starts))]
    name = f"combined_{combine._hhmm(min(starts))}-{combine._hhmm(max(starts))}{SUFFIX}"
    base = Path(first["output"]).parent / name
    rid = "/".join(Path(first["id"]).parent.parts + (name,))
    cams = sorted({str(r.get("camera")) for r in recs if r.get("camera")})
    return {"id": rid, "planet": first["planet"], "kind": "combined", "camera": ", ".join(cams) or None,
            "date": first.get("date"), "start_utc": first.get("start_utc"),
            "duration_s": round(max(ends) - min(starts), 1), "files": [f for r in recs for f in r.get("files") or []],
            "n_frames": sum(int(r.get("n_frames") or 0) for r in recs), "output": str(base),
            "members": [r["id"] for r in recs]}
