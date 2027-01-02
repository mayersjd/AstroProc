"""Stage 5 for a lunar eclipse: timelapse videos.

Uses the HDR moments of stage 3 and the clock and camera angle of stage 4.
The Moon is held still in the middle, always the same size and turned
zenith-up at mid-eclipse (`timelapse.orientation`), while Earth's shadow moves
across it.

  stepping   every moment (bracket) in turn: shown for `step_hold_frames`,
             dissolving into the next over `step_dissolve_frames`.
  smooth     an even clock from the first moment to the last
             (`partial_seconds` + `totality_seconds` of video). Each photograph is
             held for `lunar_photo_hold` of the gap on either side of its time; in
             between, the shadow is drawn where the ephemeris puts it, from a model
             fitted to the photographs (shadowmodel.py, #320), and those frames are
             marked as rendered. Without the camera's clock and angle, or with
             `lunar_model` off, each photo is held and dissolves into the next over
             `lunar_dissolve` of the gap instead (blending two photos taken minutes
             apart would show the shadow's edge twice).

Each moment is its own HDR picture (`composite.lunar_brightness` "each": the
Moon stays visible through totality) or all share one scale ("true").
Overlay: local time and the phase (penumbral, partial with how much of the Moon
is in the umbra, totality with its running time).
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import layout as _layout
from astrocore import sunmoon as ephem
from .composite import _cam_time, display_matrix, local_time
from astrocore.events import Reporter
from .lunar import load_store, moment_levels, tone
from . import imaging as im
from . import shadowmodel
from .sessions import resolve_composite, resolve_lunar
from .timelapse import VideoSink, _overlay


def lunar_phase_text(t_utc, ecl: dict) -> str:
    sh = ephem.shadow(t_utc)
    f = ephem.umbra_fraction(sh["sep"], sh["r_umbra"], sh["sd_moon"])
    if ecl.get("U2") and ecl.get("U3") and ecl["U2"] <= t_utc <= ecl["U3"]:
        s = (t_utc - ecl["U2"]).total_seconds()
        tot = (ecl["U3"] - ecl["U2"]).total_seconds()
        return f"Totality  {int(s // 3600)}:{int(s % 3600 // 60):02d} of {int(tot // 3600)}:{int(tot % 3600 // 60):02d}"
    if f > 0:
        return f"Partial eclipse  {f * 100:.0f}% in Earth's umbra"
    if sh["sep"] < sh["r_penumbra"] + sh["sd_moon"]:
        return "Penumbral eclipse"
    return ""


def _eclipse_times(session_out: Path) -> dict:
    summ = json.loads(_layout.at(session_out, "summary.json").read_text(encoding="utf-8"))
    return {k: dt.datetime.fromisoformat(v) for k, v in (summ.get("lunar_eclipse") or {}).items()
            if isinstance(v, str) and v[:2] in ("19", "20")}


def _camera_angle(comp: dict) -> dict | None:
    if not comp.get("camera_angle"):
        return None
    cam = dict(comp["camera_angle"])
    cam["t0"] = dt.datetime.fromisoformat(cam["t0"])
    return cam


def _site(gen: dict) -> dict | None:
    if gen.get("site_lat") is not None and gen.get("site_lon") is not None:
        return {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0)}
    return None


def _moments(lrep: dict, comp: dict, ldir: Path, offset) -> list[dict]:
    # one setup (the composite's), every moment
    main = comp.get("setup_used")
    moms = [m for m in lrep["moments"] if main is None or m["setup"] == main]
    if len(moms) < 2:
        return moms
    for m in moms:
        m["_cam"] = _cam_time(m["cam_time"])
        m["t_utc"] = (m["_cam"] - offset).replace(tzinfo=dt.timezone.utc) if offset is not None else None
        m["store"] = str(_layout.beside(ldir, "moments") / Path(m["store"]).name)
    moms.sort(key=lambda m: m["_cam"])
    return moms


def _tile_matrix(mode: str, cam, m: dict, site, q_fix: float):
    if mode == "zenith-fixed":
        return display_matrix(cam, m["t_utc"], "zenith", q_fix)
    if mode in ("zenith", "north"):
        q = ephem.moon_sky(m["t_utc"], site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
        return display_matrix(cam, m["t_utc"], mode, q)
    return np.eye(2)


def _tiles(moms: list[dict], lrep: dict, settings: dict, view: dict) -> list:
    """Every moment as a video-sized, oriented, tone-mapped tile (the Moon centred)."""
    cs, ls = settings["composite"], settings["lunar"]
    W, H, r_out = view["W"], view["H"], view["r_out"]
    wb = np.array(lrep["white_balance"], np.float32)
    true_scale = cs.get("lunar_brightness", "each") == "true"
    tiles = []
    zs = [load_store(m["store"]) for m in moms]
    if true_scale:
        lev = [moment_levels(z["rad"] * wb, z["centre"], z["r"]) for z in zs]
        g_hi, g_lo = max(h for h, _ in lev), min(lo for _, lo in lev)
    for m, z in zip(moms, zs, strict=True):
        img = tone(z["rad"], z["centre"], z["r"], wb, float(ls["shadow_level"]), float(ls["saturation"]),
                   **({"hi": g_hi, "lo": g_lo} if true_scale else {}))
        mat = _tile_matrix(view["mode"], view["cam"], m, view["site"], view["q_fix"])
        m["_mat"] = mat
        a = mat * (r_out / z["r"])
        t = np.array([W / 2, H / 2]) - a @ np.array(z["centre"], np.float64)
        tile = cv2.warpAffine(img, np.hstack([a, t[:, None]]).astype(np.float32), (W, H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT)
        tiles.append((np.clip(tile, 0, 1) * 255 + 0.5).astype(np.uint8))       # (memory: 6 MB a tile)
    return tiles


def model_inputs(moms: list[dict], lrep: dict, view: dict) -> dict:
    """What the shadow model is fitted to: every moment as a linear crop of the video frame around the Moon
    (as _tiles places it, before toning), its x map (shadowmodel.shadow_x) and its brightness levels."""
    W, H, r_out, cam = view["W"], view["H"], view["r_out"], view["cam"]
    n = 2 * int(math.ceil(1.05 * r_out + 3))
    yy, xx = np.indices((n, n), dtype=np.float32)
    disc = np.hypot(xx - n / 2, yy - n / 2) < r_out + 2       # the whole disc and its soft limb, as the photos have it
    wb = np.array(lrep["white_balance"], np.float32)
    lins, xs, levels = [], [], []
    for m in moms:
        z = load_store(m["store"])
        a = m["_mat"] * (r_out / z["r"])
        t = np.array([n / 2, n / 2]) - a @ np.array(z["centre"], np.float64)
        lins.append(cv2.warpAffine(z["rad"].astype(np.float32), np.hstack([a, t[:, None]]).astype(np.float32),
                                   (n, n), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT))
        xs.append(shadowmodel.shadow_x(shadowmodel.sky_offsets(n, r_out, m["_mat"],
                                                               display_matrix(cam, m["t_utc"], "north", 0.0)),
                                       m["t_utc"]))
        levels.append(moment_levels(z["rad"] * wb, z["centre"], z["r"]))
    return {"n": n, "disc": disc, "lins": lins, "xs": xs, "levels": levels, "wb": wb,
            "origin": (int(W / 2 - n / 2), int(H / 2 - n / 2))}


def _model_renderer(moms: list[dict], lrep: dict, settings: dict, view: dict, rep: Reporter):
    """A function giving the smooth version's frame (uint8, video-sized) drawn from the shadow model at a
    time between moments a and b, or None when there is nothing to fit it to."""
    ts, cs, ls = settings["timelapse"], settings["composite"], settings["lunar"]
    if not ts.get("lunar_model", True):
        return None, None
    if view["cam"] is None or any(m["t_utc"] is None for m in moms):
        rep.info("timelapse: the shadow between moments needs the camera's clock and angle; photos dissolve "
                 "instead")
        return None, None
    inp = model_inputs(moms, lrep, view)
    model = shadowmodel.fit(inp["lins"], inp["xs"], inp["disc"])
    if model is None:
        rep.info("timelapse: no moment shows the Moon outside the penumbra, so the shadow can't be modelled; "
                 "photos dissolve instead")
        return None, None
    n, (ox, oy), W, H, r_out = inp["n"], inp["origin"], view["W"], view["H"], view["r_out"]
    true_scale = cs.get("lunar_brightness", "each") == "true"
    g_hi = max(h for h, _ in inp["levels"])
    g_lo = min(lo for _, lo in inp["levels"])
    secs = np.array([(m["t_utc"] - moms[0]["t_utc"]).total_seconds() for m in moms])

    def render(t, a_: int, b: int, w: float) -> np.ndarray:
        mat = _tile_matrix(view["mode"], view["cam"], {"t_utc": t}, view["site"], view["q_fix"])
        x = shadowmodel.shadow_x(shadowmodel.sky_offsets(n, r_out, mat, display_matrix(view["cam"], t, "north", 0.0)),
                                 t)
        gain = float(np.interp((t - moms[0]["t_utc"]).total_seconds(), secs, model.gains))
        lin = model.render(x, gain)
        if true_scale:
            hi, lo = g_hi, g_lo
        else:                                    # between the two photos' own levels, so they meet them
            (ha, la), (hb, lb) = inp["levels"][a_], inp["levels"][b]
            hi, lo = ha ** (1 - w) * hb ** w, max(la, 1e-12) ** (1 - w) * max(lb, 1e-12) ** w
        img = tone(lin, (n / 2, n / 2), r_out, inp["wb"], float(ls["shadow_level"]), float(ls["saturation"]),
                   hi=hi, lo=lo)
        frame = np.zeros((H, W, 3), np.float32)
        frame[oy:oy + n, ox:ox + n] = img
        return frame

    stats = {"gains": [round(v, 3) for v in model.gains],
             "umbra_light": [round(float(v), 4) for v in model.profile[0]],
             "moments": len(moms)}
    left = float(im.luminance(model.profile[:1][None])[0, 0])
    rep.info(f"timelapse: shadow model fitted to {len(moms)} moments; the umbra's centre keeps {left:.2%} of the "
             "sunlit Moon's light")
    return render, stats


def _model_weight(w: float, hold: float, fade: float = 0.1) -> float:
    """How much of a smooth frame at fraction w of the gap between two photos is the model: none within
    `hold` of either photo, all of it from `fade` further in."""
    up = min(max((w - hold) / fade, 0.0), 1.0)
    down = min(max(((1 - hold) - w) / fade, 0.0), 1.0)
    return min(up, down)


def _info_at(t_utc, cam_t, gen: dict, tz_h, ecl: dict) -> dict:
    if t_utc is None:
        return {"time": cam_t.strftime("%H:%M:%S") + " (camera)", "phase": ""}
    return {"time": local_time(t_utc, gen, tz_h).strftime("%H:%M:%S"), "phase": lunar_phase_text(t_utc, ecl)}


def _frame8(rgb):
    return (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)[..., ::-1].copy()


def _stepping_entries(moms: list[dict], ts: dict, fps: int) -> list[tuple]:
    entries = []
    diss = int(ts["step_dissolve_frames"])
    # few moments: each held longer, so the video lasts about 12 s (at most 1 s a moment)
    hold = max(int(ts["step_hold_frames"]), min(fps, int(12 * fps / len(moms)) - diss))
    for i, m in enumerate(moms):
        for _ in range(max(hold, 1)):
            entries.append((i, i, 0.0, m["t_utc"], m["_cam"]))
        if i + 1 < len(moms):
            for k in range(diss):
                w = (k + 1) / (diss + 1)
                tu = None if m["t_utc"] is None else m["t_utc"] + (moms[i + 1]["t_utc"] - m["t_utc"]) * w
                tc = m["_cam"] + (moms[i + 1]["_cam"] - m["_cam"]) * w
                entries.append((i, i + 1, w, tu, tc))
    return entries


def _smooth_entries(moms: list[dict], ts: dict, fps: int, offset) -> list[tuple]:
    entries = []
    n = max(2, int(round((float(ts["partial_seconds"]) + float(ts["totality_seconds"])) * fps)))
    c0, c1 = moms[0]["_cam"], moms[-1]["_cam"]
    cams = [m["_cam"] for m in moms]
    for k in range(n):
        tc = c0 + (c1 - c0) * (k / (n - 1))
        b = next((j for j, c in enumerate(cams) if c >= tc), len(cams) - 1)
        a_ = max(b - 1, 0)
        span = (cams[b] - cams[a_]).total_seconds()
        w = 0.0 if span <= 0 else min(max((tc - cams[a_]).total_seconds() / span, 0.0), 1.0)
        tu = None if offset is None else (tc - offset).replace(tzinfo=dt.timezone.utc)
        entries.append((a_, b, w, tu, tc))
    return entries


def _blend(tiles: list, a_: int, b: int, w: float, version: str, ts: dict):
    if version == "smooth":
        # each photo held, a quick dissolve around the midpoint to the next: blending
        # two photos far apart in time would show the shadow's edge twice
        w = float(np.clip((w - 0.5) / float(ts["lunar_dissolve"]) + 0.5, 0, 1))
        w = w * w * (3 - 2 * w)
    if w <= 0 or a_ == b:
        rgb = tiles[a_].astype(np.float32) / 255
    elif w >= 1:
        rgb = tiles[b].astype(np.float32) / 255
    else:
        rgb = ((1 - w) * tiles[a_].astype(np.float32) + w * tiles[b].astype(np.float32)) / 255
    return w, rgb


def _write_version(version: str, entries: list[tuple], tiles: list, moms: list[dict], ctx: dict, rep: Reporter):
    ts, out, W, H, fps = ctx["ts"], ctx["out"], ctx["W"], ctx["H"], ctx["fps"]
    mp4 = _layout.beside(out, f"lunar_timelapse_{version}.mp4", True) if ts["mp4"] else None
    gif = _layout.beside(out, f"lunar_timelapse_{version}.gif", True) if ts["gif"] else None
    sink = VideoSink(mp4, (W, H), fps, gif, int(ts["gif_width"]), int(ts["gif_fps"]),
                     _layout.beside(out, f"frames_{version}") if ts["frame_images"] else None)
    tl = []
    render = ctx.get("render") if version == "smooth" else None
    n_render = 0
    for k, (a_, b, w, tu, tc) in enumerate(entries):
        mw = _model_weight(w, float(ts["lunar_photo_hold"])) if (render and a_ != b and tu is not None) else 0.0
        if mw > 0:
            photo = tiles[a_ if w < 0.5 else b].astype(np.float32) / 255
            rgb = render(tu, a_, b, w) if mw >= 1 else (1 - mw) * photo + mw * render(tu, a_, b, w)
        elif render:
            rgb = tiles[a_ if w < 0.5 else b].astype(np.float32) / 255
        else:
            w, rgb = _blend(tiles, a_, b, w, version, ts)
        inf = _info_at(tu, tc, ctx["gen"], ctx["tz_h"], ctx["ecl"])
        inf["rendered"] = mw >= 0.5
        n_render += inf["rendered"]
        img8 = _overlay(_frame8(rgb), inf, ts["overlay"], H)
        sink.write(img8)
        tl.append({"frame": k, "moments": [moms[a_]["idx"], moms[b]["idx"]], "w": round(w, 3),
                   "t": tu.isoformat(timespec="seconds") if tu else None, "camera_time": tc.isoformat(timespec="seconds"),
                   "text": inf, "rendered": inf["rendered"]})
        if k % 50 == 0:
            rep.progress(k + 1, len(entries), f"writing {version} video", every_s=2)
    files = ([str(mp4)] if mp4 else []) + sink.close()
    video = {"frames": len(entries), "seconds": round(len(entries) / fps, 1), "codec": sink.codec,
             "rendered_frames": n_render}
    return files, tl, video


def run_lunar_timelapse(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    rep = reporter or Reporter("eclipseproc")
    ts, gen = settings["timelapse"], settings["general"]
    out = _layout.at(session_out, "timelapse")
    out.mkdir(parents=True, exist_ok=True)
    ldir, cdir = resolve_lunar(session_out), resolve_composite(session_out)
    if ldir is None:
        rep.error("timelapse: no lunar (HDR Moon) results; run the hdr stage first")
        return {"status": "error"}
    lrep = json.loads(_layout.beside(ldir, "report.json").read_text(encoding="utf-8"))
    comp = json.loads(_layout.beside(cdir, "report.json").read_text(encoding="utf-8")) if cdir else {}
    ecl = _eclipse_times(session_out)
    clock = comp.get("clock") or {}
    offset = dt.timedelta(seconds=clock["camera_minus_utc_s"]) if clock.get("camera_minus_utc_s") is not None else None
    cam, site = _camera_angle(comp), _site(gen)
    moms = _moments(lrep, comp, ldir, offset)
    if len(moms) < 2:
        rep.warning("timelapse: fewer than 2 moments; nothing to animate")
        return {"status": "nothing"}

    W, H, fps = int(ts["width"]), int(ts["height"]), int(ts["fps"])
    mode = ts["orientation"] if cam else "camera"
    t_mid = ecl.get("max") or (moms[len(moms) // 2]["t_utc"])
    q_fix = ephem.moon_sky(t_mid, site["lat"], site["lon"], site["h"])["parallactic_deg"] if (site and t_mid) else 0.0
    view = {"W": W, "H": H, "r_out": float(ts["sun_radius"]) * H, "mode": mode, "cam": cam, "site": site,
            "q_fix": q_fix}
    tiles = _tiles(moms, lrep, settings, view)
    render, model_stats = (_model_renderer(moms, lrep, settings, view, rep) if "smooth" in ts["versions"]
                           else (None, None))
    ctx = {"ts": ts, "out": out, "W": W, "H": H, "fps": fps, "gen": gen, "tz_h": clock.get("assumed_zone_hours", 0),
           "ecl": ecl, "render": render}

    files, timeline, videos = [], {}, {}
    for version in ts["versions"]:
        entries = _stepping_entries(moms, ts, fps) if version == "stepping" else _smooth_entries(moms, ts, fps, offset)
        vfiles, timeline[version], videos[version] = _write_version(version, entries, tiles, moms, ctx, rep)
        files += vfiles
        rep.info(f"{version}: {len(entries)} frames ({len(entries) / fps:.1f} s)")
    _layout.beside(out, "timeline.json", True).write_text(json.dumps(timeline, indent=1), encoding="utf-8")
    report = {"status": "ok", "kind": "lunar", "videos": videos, "files": files, "moments": len(moms),
              "orientation": mode, "size": [W, H], "fps": fps, "shadow_model": model_stats}
    _layout.beside(out, "report.json", True).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
