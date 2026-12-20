"""The gear behind a capture, from the shared gear file, checked against the capture
(planetproc, solarproc and lunarproc: the header check, and the planet's, the Sun's or the Moon's
disc for the measured check).

check_capture  the capture's setup (--gear-setup NAME, or auto: a folder's setup, else a lens setup
               for the EXIF focal length, else a telescope setup for a FITS header's focal length,
               else the camera's locked telescope setup, else its
               telescope setups as candidates for the image scale to choose from) and what
               disagrees with its headers: another camera model, a lens focal length that isn't the
               setup's, a focal length that fits no telescope setup's (or none on a lens setup), a
               capture no setup matches
disc_check     the disc's measured radius (disks.fit_limb, px) against the radius the ephemeris and
               the setup's image scale give: more than SCALE_TOLERANCE off is a mismatch, with the
               effective focal length the measurement implies
settle_by_scale
               the measured image scale choosing among a camera's setups (gear.pick_by_scale): the
               candidates of a camera with none locked: the nearest within 35 % (a tie is
               taken too); a message when none is within 35 %. A
               locked setup, a folder or a setup named for the run is never overruled
pending        for a capture whose setup is still to be chosen but whose scale couldn't be
               measured: the first candidate (the Gear tab's order) is taken, no pause
status, summary, group_mismatches
               the catalogue's column, a log line, and the pause message's lines

The record ("gear") goes in each capture's report.json and session.json, as planetproc's.
"""
from __future__ import annotations

import math
from pathlib import Path

SCALE_TOLERANCE = 0.10
AUTO = "auto"
MIN_RADIUS_PX = 20            # a smaller disc can't be measured well enough for a 10 % check
MIN_ARC_DEG = 60              # an arc of the limb shorter than this doesn't give its radius well enough
NOT_A_CAMERA = ("video ", "still images")
PICK_TOLERANCE = 0.35        # gear.PICK_TOLERANCE


def gear_module():
    from .. import gear as G
    return G


def load_gear():
    """(gear, read error or None, path)."""
    G = gear_module()
    try:
        return G.load(), None, str(G.default_path())
    except ValueError as e:
        return G.empty(), str(e), str(G.default_path())


def capture_camera(rec) -> str | None:
    for k in ("camera_model", "camera"):
        v = (rec.get(k) or "").strip()
        if v and not v.lower().startswith(NOT_A_CAMERA):
            return v
    return None


def _camera_candidates(rec) -> list[str]:
    out = []
    for k in ("camera_model", "camera"):
        v = (rec.get(k) or "").strip()
        if v and not v.lower().startswith(NOT_A_CAMERA) and v not in out:
            out.append(v)
    return out


def lens_focal(rec) -> float | None:
    try:
        f = float(rec.get("lens_focal_mm"))
    except (TypeError, ValueError):
        return None
    return round(f, 1) if math.isfinite(f) and f > 0 else None


def _folder(rec):
    files = rec.get("files") or []
    return Path(files[0]).parent if files else None


def setup_record(setup) -> dict:
    fm = setup.focal_mm
    return dict(setup=setup.name, camera=setup.camera_name, pixel_um=setup.pixel_um,
                focal_mm=round(fm, 1) if fm else None, accessories=[a.get("name") for a in setup.accessories],
                mirrored=bool(setup.mirrored),
                expected_scale_arcsec_px=round(setup.scale_arcsec_px, 4) if setup.scale_arcsec_px else None,
                aperture_mm=setup.aperture_mm, filters=[f.get("name") for f in setup.filters],
                wheel=[f.get("name") for f in setup.wheel], light=setup.light, solar_filter=setup.solar_filter,
                tracking=setup.tracking, adc=bool(setup.adc))


def check_capture(g, rec, choice: str | None, confirmed: bool, read_error=None, path=None) -> dict:
    """The capture's gear and what disagrees with its headers (the 'gear' record)."""
    G = gear_module()
    choice = (choice or AUTO).strip() or AUTO
    cam, f = capture_camera(rec), lens_focal(rec)
    info: dict = {"choice": choice, "file": path, "setup": None, "how": "", "capture_camera": cam,
                  "lens_focal_mm": f, "camera": None, "pixel_um": None, "focal_mm": None, "accessories": [],
                  "mirrored": False, "expected_scale_arcsec_px": None, "mismatches": [],
                  "confirmed": bool(confirmed)}
    if read_error:
        info["mismatches"].append(f"the gear file can't be read ({read_error})")
    if choice.lower() != AUTO:
        setup = _chosen_setup(G, g, choice, rec, cam, f, info)
    elif g.get("setups"):
        setup = _matched_setup(G, g, rec, cam, f, info)
    else:
        setup = None
        info["how"] = "no gear setups yet"
    if setup is not None:
        _use_setup(setup, rec, info)
    elif info.get("candidates"):
        if rec.get("filter") and any(c.get("wheel") for c in info["candidates"]):
            info["wheel_filter"] = rec["filter"]
    else:
        _camera_only(G, rec, f, info)
    return info


def _chosen_setup(G, g, choice, rec, cam, f, info: dict):
    """The setup chosen for the run by name, with how its gear disagrees with the headers; None (and a
    mismatch naming the setups there are) when there is no such setup."""
    setup = G.resolve(g, choice)
    if setup is None:
        names = ", ".join(s["name"] for s in g.get("setups", [])) or "none yet"
        info["mismatches"].append(f"there is no gear setup called '{choice}' (your setups: {names})")
    else:
        info["how"] = "chosen for this run"
        info["mismatches"] += _disagreements(G, setup, rec, cam, f)
    return setup


def _matched_setup(G, g, rec, cam, f, info: dict):
    """The setup that matches the capture's camera, focal length or folder. None when it matches none
    (noted as a mismatch) or when several match and the disc's scale has to pick (noted as candidates)."""
    m = None
    for c in _camera_candidates(rec) or [None]:
        m = G.match(g, c, f, _folder(rec))
        if m:
            break
    if m is not None and m.by_scale:
        info["how"] = m.how
        info["candidates"] = [setup_record(_with_filter(o, rec)) for o in m.candidates]
        c0 = m.candidates[0]
        info["camera"], info["pixel_um"] = c0.camera_name, c0.pixel_um
        info["mirrored"] = all(o.mirrored for o in m.candidates)
        return None
    if m is None:
        what = f"camera {cam}" if cam else "camera unknown"
        if f:
            what += f", focal length {f:g} mm"
        info["mismatches"].append(f"no gear setup matches it ({what}): add the camera and a setup in AstroProc's "
                                  "Gear tab (lock it to the camera, or assign the folder a setup), or choose a "
                                  "setup for the run")
        return None
    info["how"] = m.how
    return m.setup


def _use_setup(setup, rec, info: dict) -> None:
    """Fill the record from the setup, swapped to the capture's filter when the setup has a wheel."""
    if setup.wheel and rec.get("filter"):
        w = setup.with_wheel_filter(rec["filter"])
        if w is not None:
            info["wheel_filter"] = rec["filter"]
            setup = w
    info.update(setup_record(setup))


def _camera_only(G, rec, f, info: dict) -> None:
    """With no setup: the pixel size from the camera database, the lens's focal length and the scale they give."""
    e = next((G.database_camera(c) for c in _camera_candidates(rec) if G.database_camera(c)), None)
    info["pixel_um"] = (e or {}).get("pixel_um")
    info["focal_mm"] = f
    if info["pixel_um"] and f:
        info["expected_scale_arcsec_px"] = round(206.265 * info["pixel_um"] / f, 4)


def _with_filter(s, rec):
    """A setup with the capture's wheel filter, when it has a wheel and the capture names one."""
    if s.wheel and rec.get("filter"):
        return s.with_wheel_filter(rec["filter"]) or s
    return s


def is_pending(info: dict | None) -> bool:
    """The capture's setup is still to be chosen among candidates by the measured image scale."""
    return bool(info) and not info.get("setup") and bool(info.get("candidates"))


def pending(info: dict, why: str) -> str | None:
    """The scale was to choose the capture's setup but couldn't be measured (why): the first of the
    candidates, in the Gear tab's order, is taken (how gear.BY_FIRST_LISTED, with "scale_pick" and
    "scale_pick_note" saying so) and the run goes on. Always None, the pause message it used to be; it does nothing for a capture that isn't waiting for the scale."""
    if not is_pending(info):
        return None
    G = gear_module()
    first, rec, note = G.first_listed(info["candidates"], why)
    info["scale_pick"] = rec
    info.update(first)
    info["how"] = G.BY_FIRST_LISTED
    info["scale_pick_note"] = note
    return None


def locked_hint(info: dict) -> str:
    """For a mismatch on a locked setup: how to let the image scale choose instead."""
    if info.get("how") != gear_module().LOCKED:
        return ""
    return ("; the camera's locked setup is never overruled: choose another setup for the run, or unlock "
            "it in AstroProc's Gear tab so the image scale chooses among the camera's setups")


def _disagreements(G, s, rec, cam, f) -> list[str]:
    out = []
    names = {G.norm_model(x) for x in [s.camera_name, *(s.camera.get("exif") or [])]}
    if cam and not any(G.norm_model(c) in names for c in _camera_candidates(rec)):
        out.append(f"it was taken with a {cam}, but '{s.name}' uses the {s.camera_name}")
    still = rec.get("kind") in ("burst", "single")
    if s.is_lens:
        why = _lens_focal_problem(G, s, f, still)
        if why:
            out.append(why)
    elif f:
        why = G.scope_focal_mismatch(s, f)
        if why:
            out.append(f"its images have {why}")
    return out


def _lens_focal_problem(G, s, f, still: bool) -> str | None:
    """How the capture's focal length `f` disagrees with a lens setup's (its zoom range or its one
    focal length); for a still with no focal length, that a lens setup may be the wrong one."""
    if not f:
        if still:
            return (f"its images have no lens focal length in EXIF, but '{s.name}' is a lens setup "
                    f"({s.native_focal_mm:.0f} mm): a telescope?")
        return None
    if s.zoom:
        lo, hi = s.zoom
        if not lo * (1 - G.FOCAL_TOLERANCE) <= f <= hi * (1 + G.FOCAL_TOLERANCE):
            return f"it was taken at {f:g} mm, outside '{s.name}''s zoom ({lo:.0f}-{hi:.0f} mm)"
        return None
    if abs(f - s.native_focal_mm) > G.FOCAL_TOLERANCE * s.native_focal_mm:
        return f"it was taken at {f:g} mm, but '{s.name}''s lens is {s.native_focal_mm:.0f} mm"
    return None


# --------------------------------------------------------------------------- the disc's size
def disc_check(info: dict, body: str, t, fit: dict, site: dict | None = None, saturated: float = 0.0,
               scale: float = 1.0) -> str | None:
    """The disc's measured radius (`fit`: disks.fit_limb's, in pixels of an image `scale` times the
    camera's) against the Sun's or the Moon's apparent radius at time t (UTC) and the setup's image
    scale. Records it in `info`; returns a message when they are more than SCALE_TOLERANCE apart."""
    from .. import sunmoon
    name = "the Sun" if body == "sun" else "the Moon"
    skip = _unmeasurable(t, fit)
    if skip:
        info["disc_check"] = "skipped: " + skip[0]
        return pending(info, skip[1])
    r_px = float(fit["r"]) / max(scale, 1e-9)
    r_deg, how = sunmoon.apparent_radius_deg(body, t, site)
    r_arcsec = r_deg * 3600.0
    info["disc"] = {"body": body, "radius_px": round(r_px, 2), "span_deg": round(float(fit.get("span_deg", 0)), 1),
                    "whole": bool(fit.get("whole_disc")), "radius_arcsec": round(r_arcsec, 2), "ephemeris": how}
    skip = _unreliable(r_px, fit, saturated)
    if skip:
        info["disc_check"] = "skipped: " + skip[0]
        return pending(info, skip[1])
    measured = r_arcsec / r_px
    info["measured_scale_arcsec_px"] = round(measured, 4)
    pu = info.get("pixel_um")
    if pu:
        info["implied_focal_mm"] = round(206.265 * pu / measured)
    picked, unsettled = settle_by_scale(info, measured, f"{name}'s disc")
    if unsettled:
        info["disc_check"] = "unsettled: the image scale couldn't choose the setup"
        return unsettled
    return _against_gear(info, name, r_px, r_arcsec, measured, picked, pu)


def _unmeasurable(t, fit: dict) -> tuple[str, str] | None:
    """Why the disc's size can't be checked at all: (what to record, what to say), or None."""
    if t is None:
        return "no capture time", "there is no capture time for the disc's size"
    if not fit or not fit.get("ok"):
        return ("the disc could not be measured" + (f" ({fit.get('reason')})" if fit else ""),
                "the disc could not be measured")
    return None


def _unreliable(r_px: float, fit: dict, saturated: float) -> tuple[str, str] | None:
    """Why the measured disc can't be trusted for the image scale: (what to record, what to say), or None."""
    if r_px < MIN_RADIUS_PX:
        return (f"the disc is only {2 * r_px:.0f} px across",
                f"the disc is only {2 * r_px:.0f} px across, too small to measure the scale")
    if float(fit.get("span_deg", 0)) < MIN_ARC_DEG:
        span = f"only {fit.get('span_deg', 0):.0f} deg of the limb is in the frame"
        return span, span
    if saturated > 0.05:
        return (f"{saturated:.0%} of the frame is overexposed, the limb isn't reliable",
                f"{saturated:.0%} of the frame is overexposed, so the limb isn't reliable")
    return None


def _against_gear(info: dict, name: str, r_px: float, r_arcsec: float, measured: float, picked: bool,
                  pu) -> str | None:
    """The measured image scale against the gear's: recorded in `info`; a message when they disagree."""
    exp = info.get("expected_scale_arcsec_px")
    if not exp:
        info["disc_check"] = "measured only (no image scale from the gear)"
        return None
    info["expected_radius_px"] = round(r_arcsec / exp, 1)
    off = measured / exp - 1
    info["scale_off"] = round(off, 4)
    if abs(off) <= SCALE_TOLERANCE:
        info["disc_check"] = "ok"
        return None
    if picked and abs(off) <= PICK_TOLERANCE:
        info["disc_check"] = (f"ok: picked by the image scale, {abs(off) * 100:.0f}% "
                              f"{'coarser' if off > 0 else 'finer'} than the setup's nominal")
        return None
    info["disc_check"] = "mismatch"
    who = f"'{info['setup']}'" if info.get("setup") else "the EXIF focal length"
    msg = (f"{name}'s disc measures {2 * r_px:.0f} px across, but {who} gives {2 * r_arcsec / exp:.0f} px "
           f"({2 * r_arcsec:.0f}\" at {exp:.3f}\"/px): the image scale is {measured:.3f}\"/px, "
           f"{abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'}")
    if pu:
        msg += (f"; the effective focal length is about {206.265 * pu / measured:.0f} mm, not "
                f"{info.get('focal_mm') or 0:.0f} mm (a Barlow or reducer missing from the setup, or the wrong setup?)")
    return msg + locked_hint(info)


def settle_by_scale(info: dict, measured: float, how: str | None = None) -> tuple[bool, str | None]:
    """The measured image scale choosing the capture's setup (gear.pick_by_scale). Returns
    (picked: the setup is the scale's choice, a message when it can't choose).

    * A camera with 2+ telescope setups and none locked (info["candidates"]): the nearest
      within 35 % is used (how "camera, then the image scale"), with the measured scale and the
      runner-up in info["scale_pick"], and "tied" there when another fits about equally;
      when none is within 35 % the message.
    * Any other capture (a locked setup, a folder, a lens, a setup named for the run): (False, None);
      its setup stands and the disc check compares the scale with it."""
    G = gear_module()
    if is_pending(info):
        pick = G.pick_by_scale(info["candidates"], measured)
        info["scale_pick"] = G.pick_record(pick, how)
        if not pick.ok:
            return False, G.unsettled_text(info["candidates"], pick, None, "it")
        info.update(pick.best)
        info["how"] = G.BY_SCALE_DONE
        info["scale_pick_note"] = G.chosen_text(pick, how)
        return True, None
    return False, None


# --------------------------------------------------------------------------- reporting
def status(info: dict | None) -> str:
    if not info:
        return ""
    if info.get("mismatches"):
        return ("confirmed: " if info.get("confirmed") else "held: ") + "; ".join(info["mismatches"])
    if info.get("how") == "no gear setups yet":
        return "no gear setups yet"
    if is_pending(info):
        return "setup to be chosen by the image scale"
    dc = info.get("disc_check")
    return f"ok ({dc})" if dc and dc != "ok" else "ok"


def _summary_more(info: dict) -> list[str]:
    bits = []
    if info.get("filters"):
        bits.append("filter " + " + ".join(info["filters"]))
    if info.get("mirrored"):
        bits.append("mirrored (flipped back)")
    return bits


def summary(info: dict) -> str:
    from .. import gearframes
    return gearframes.summary(info, more=_summary_more)


def group_mismatches(items) -> list[str]:
    """[(capture id, [mismatch, ...])] -> lines grouped by the reason."""
    groups: dict = {}
    for cid, mms in items:
        for m in mms:
            groups.setdefault(m, []).append(cid)
    lines = []
    for m, ids in groups.items():
        shown = ", ".join(ids[:4]) + (f" and {len(ids) - 4} more" if len(ids) > 4 else "")
        lines.append(f"{len(ids)} capture{'s' if len(ids) != 1 else ''} ({shown}): {m}")
    return lines
