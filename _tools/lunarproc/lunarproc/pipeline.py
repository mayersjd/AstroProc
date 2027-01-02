"""Orchestration: the scan and process stages, one capture end to end, the mosaics and colour sets.

The stages are astrocore's (astrocore.lucky.disctool, shared with solarproc); what is lunarproc's own
is its DiscTool (the Moon, lunar eclipses handed to eclipseproc, colour sets) and its finish
(`write_and_finish`: the light path, the Moon's phase, libration and colongitude, orientation to the
Moon's north from its axis, and finish.py).

Each capture is a "session": session_start -> stage_start(process) -> progress ... -> stage_done ->
capture_done -> session_done. A mosaic (close-ups taken one after another, assembled into a full disc)
and a colour set (a mono camera's red, green and blue captures, and a luminance or IR one, combined)
are sessions of their own after their members: <folder>/mosaic_HHMM-HHMM, <folder>/colour_HHMM-HHMM.

Results: <library>\\_processed\\Moon\\<date>\\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\\ with
final.png/.tif/.jpg, stack_linear.tif, noise_linear.tif, report.json and session.json; the catalogue
is <library>\\_processed\\Moon\\catalog.csv / catalog.json.
"""
from __future__ import annotations

from . import __version__, need_astrocore
from .config import non_defaults, site_of, targets_of
from .events import TOOL, write_json

need_astrocore()
from astrocore import disks, dither, layout, sunmoon  # noqa: E402
from astrocore.lucky import disctool as D  # noqa: E402
from astrocore.lucky import orient, sources  # noqa: E402
from astrocore.lucky.imgutil import to_lum, to_uint8, to_uint16  # noqa: E402

from . import finish as F  # noqa: E402
from . import labels as L  # noqa: E402

TARGET = "Moon"
GEAR_HELD = D.GEAR_HELD
HANDOFF = D.HANDOFF
FULL_ILLUMINATED = 0.97         # more lit than this: "full"
NEW_ILLUMINATED = 0.03


def phase_name(illuminated: float, waxing: bool) -> str:
    """new, waxing crescent, first quarter, waxing gibbous, full, waning gibbous, last quarter, waning crescent."""
    if illuminated < NEW_ILLUMINATED:
        return "new"
    if illuminated > FULL_ILLUMINATED:
        return "full"
    side = "waxing" if waxing else "waning"
    if 0.45 <= illuminated <= 0.55:
        return "first quarter" if waxing else "last quarter"
    return f"{side} {'crescent' if illuminated < 0.5 else 'gibbous'}"


def moon_report(t, site) -> dict | None:
    """The Moon at the capture's time (astrocore.sunmoon.moon_disc, offline): phase, libration,
    colongitude, the axis's and the bright limb's position angles, size and distance."""
    if t is None:
        return None
    md = sunmoon.moon_disc(t, site)
    keys = ("phase_angle_deg", "bright_limb_pa_deg", "libration_lon_deg", "libration_lat_deg", "P_deg",
            "colongitude_deg", "subsolar_lat_deg")
    rec = {k: round(float(md[k]), 3) for k in keys}
    rec.update(phase=phase_name(md["illuminated"], md["waxing"]), illuminated=round(float(md["illuminated"]), 4),
               waxing=bool(md["waxing"]), diameter_arcsec=round(2 * md["sd_deg"] * 3600, 1), size_how=md["sd_how"],
               distance_km=round(float(md["distance_km"])), time_utc=t.isoformat(timespec="seconds"),
               ephemeris="built-in (Meeus), " + ("from the site" if site else "geocentric: no site set"))
    return rec


def _moon_pa(report):
    def pa(_t):
        return (report["P_deg"], report) if report else None
    return pa


def _moon_state(result, t_mid, site, prog):
    """The Moon's report at the capture's time (None, with a warning, without one), logged."""
    rep = moon_report(t_mid, site)
    if rep is None:
        result["warnings"].append("no capture time: the Moon's phase, libration and axis can't be worked out")
        return None
    result["moon"] = rep
    prog.log(f"    the Moon {rep['phase']}, {100 * rep['illuminated']:.0f} % lit; colongitude "
             f"{rep['colongitude_deg']:.1f} deg; libration {rep['libration_lon_deg']:+.1f} deg in longitude, "
             f"{rep['libration_lat_deg']:+.1f} deg in latitude")
    return rep


def _whole_disc(shape, fit, covered) -> bool:
    """Whether the picture holds the whole disc: in the frame, and for a mosaic, under its panels (covered)."""
    return bool(fit.get("whole_disc")) and (covered is None or
                                            bool(covered[disks.circle_mask(shape, fit["cx"], fit["cy"], fit["r"])].all()))


def _check_lit_share(result, rep, img, fit, covered=None) -> None:
    """The lit share of the disc measured against the ephemeris's (a warning when they differ by more than
    15 %, as a wrong capture time does); not for a mosaic with a part of the disc missing."""
    measured = disks.lit_share(to_lum(img), fit) if rep is not None and _whole_disc(img.shape[:2], fit, covered) else None
    if measured is None:
        return
    rep["lit_fraction_measured"] = round(measured, 3)
    if abs(measured - rep["illuminated"]) > 0.15:
        result["warnings"].append(f"the lit part measures {100 * measured:.0f} % of the disc, but the Moon was "
                                  f"{100 * rep['illuminated']:.0f} % lit then: is the capture's time right?")


def _bright_limb(result, rep, geo, covered=None):
    """North from where the lit side lies (the orientation's fallback); None when it can't be told. With part of the
    disc in the frame, from how its lit part fits the phase."""
    fit = geo["fit"]
    if rep is None or not fit.get("ok") or not geo["lit"].any():
        return None
    if _whole_disc(geo["lit"].shape, fit, covered):
        b = orient.north_from_bright_limb(geo["lit"], fit["cx"], fit["cy"], fit["r"], rep["bright_limb_pa_deg"])
        how = "where the lit side lies (the bright limb's position angle from the ephemeris)"
    else:
        b = orient.north_from_lit_part(geo["lit"], fit["cx"], fit["cy"], fit["r"], rep["phase_angle_deg"],
                                       rep["bright_limb_pa_deg"], valid=covered)
        how = "how the lit part in the frame fits the Moon's phase (to within about 15 degrees; finish.camera_pa_deg is exact)"
    if not b.get("ok"):
        result.setdefault("north_lit_side", b)
        return None
    return {"how": how,
            "rotation_deg": b["rotation_deg"], "bright_limb": b}


def _drift_offset(disc, t_mid, fc, site):
    """The camera's angle from the Moon's drift across a disc capture (None when the camera's angle is
    given, there is no time, or the ephemeris fails)."""
    if not (disc and t_mid is not None and fc.get("camera_pa_deg") is None):
        return None
    try:
        return orient.drift_offset_deg("moon", t_mid, site)
    except Exception:  # noqa: BLE001 - the ephemeris must not stop the finish
        return None


def write_and_finish(T, result, out, img, noise, scale, cfg, gear, disc, fs, t_mid, site, moon, r_hint, prog):
    """stack_linear.tif, noise_linear.tif, the light path, the Moon's report, orientation and the
    finished pictures."""
    fc = cfg["finish"]
    D.write_linear(result, out, img, noise, scale, fs)
    lp = D.light_path(T, result, img, gear, r_hint)
    kind = result.get("kind")
    if lp["light"] == "colour" and kind != "colour" and not result.get("colour_set"):
        result["warnings"].append("a capture through a colour filter is finished grey on its own: lunarproc combines "
                                  "red, green and blue captures taken one after another into colour (colour_sets)")
    fc = _with_reference(fc, lp["light"], result)
    rep = _moon_state(result, t_mid, site, prog)
    geo = F.measure(to_lum(img), r_hint)
    covered = getattr(fs, "covered", None)
    _check_lit_share(result, rep, img, geo["fit"], covered)
    offset = _drift_offset(disc, t_mid, fc, site)
    rot = D.rotation(T, result, fc["orientation"], fs, gear, fc, disc, t_mid, body_pa=_moon_pa(rep),
                     offset=offset, fallback=lambda: _bright_limb(result, rep, geo, covered))
    cname = cfg["colour_sets"]["colour"] if kind == "colour" else None
    final, frep, _geo = F.finish_stack(img, noise, fc, r_hint=r_hint, rotation_deg=rot, scale=scale, geo=geo,
                                       colour_name=cname)
    final = D.only_covered(final, fs, _geo["fit"], rot, fc["margin"])
    result["finish"] = frep
    if frep.get("psf_sigma_px"):
        prog.log(f"    sharpened by {frep['psf_sigma_px']:.2f} px ({frep.get('blur', '')}); colour {frep.get('colour')}")
    sources.imwrite(layout.to(out, "final.tif"), to_uint16(final))
    sources.imwrite(layout.to(out, "final.png"), to_uint8(final))
    sources.imwrite(layout.to(out, "final.jpg"), dither.to_uint8(final))
    _labels(result, rep, frep, final, out, cfg["labels"], prog)


def _labels(result, rep, frep, final, out, lc, prog) -> None:
    """The named features near the terminator in the report (labels.py, #325), and with labels.picture the
    finished picture with them named (final_labels.jpg)."""
    if rep is None or not lc["count"]:
        return
    where = L.placement(result, frep)
    feats = L.near_terminator(rep, lc["count"], lc["sun_max_deg"], where[1] if where else None)
    result["terminator_features"] = feats
    if feats:
        prog.log("    near the terminator: " + ", ".join(f["name"] for f in feats))
    if not lc["picture"]:
        return
    if where is None:
        result["warnings"].append("labels.picture: the features can only be named on a whole disc turned to the "
                                  "Moon's or the sky's north (finish.orientation, and north known)")
        return
    sources.imwrite(layout.to(out, "final_labels.jpg"), L.draw(dither.to_uint8(final), feats, where, rep["P_deg"]))


def _with_reference(fc: dict, light, result) -> dict:
    """The finish settings with finish.reference's for this kind of light (a reference made with `lunarproc
    fit`) where they are still the defaults: a setting given explicitly wins (astrocore.lucky.teach)."""
    from astrocore.lucky import teach as _T

    from .config import DEFAULTS
    from .teach import TEACHER
    return _T.with_reference(TEACHER, fc, DEFAULTS["finish"], light, result)


TOOL_SPEC = D.DiscTool(
    tool=TOOL, version=__version__, body="moon", target=TARGET, finish=write_and_finish, site_of=site_of,
    targets_of=targets_of, non_defaults=non_defaults, write_json=write_json, eclipse_label="lunar eclipse",
    handoff_detail="eclipseproc makes the lunar eclipse's composite of the Earth's shadow and its timelapse "
                   "from these frames",
    anyway_note="processed anyway (general.eclipse_frames = process): the Earth's shadow darkens part of the "
                "disc, so the stretch and the colour are the eclipse's",
    mask_moon=False, colour_sets=True, after_process=lambda *a: after_process(*a))


# --------------------------------------------------------------------------- the stages (astrocore's)
def out_root_of(cfg, root=None):
    return D.out_root_of(cfg, root)


def catalog_dir(cfg):
    return D.catalog_dir(TOOL_SPEC, cfg)


def eclipse_of(rec, cfg):
    return D.eclipse_of(TOOL_SPEC, rec, cfg)


def build_catalog(cfg, rep, only=None) -> dict:
    return D.build_catalog(TOOL_SPEC, cfg, rep, only)


def stage_scan(cfg, rep, only=None) -> dict:
    return D.stage_scan(TOOL_SPEC, cfg, rep, only)


def process_capture(rec, cfg, calibration, prog, out, prev=None, gear=None, keep_work=False, keep_panel=False):
    return D.process_capture(TOOL_SPEC, rec, cfg, calibration, prog, out, prev, gear, keep_work, keep_panel)


def after_process(cfg, rep, summary, outputs) -> None:
    """After the shared pipeline's processing (DiscTool.after_process): the night's bracketed exposures of a
    crescent merged into an earthshine picture (earthshine.py, #326)."""
    from . import earthshine
    made = earthshine.run_auto(list(outputs["captures"].values()), cfg, rep, TOOL, __version__)
    if made:
        summary["earthshine"] = len(made)
        outputs["earthshine"] = [m["folder"] for m in made]
        outputs.setdefault("images", []).extend(i for m in made for i in m["images"])


def _worker(prog, rec, cfg, calibration, out, prev, gear, keep_work, keep_panel):
    """One capture in a process of its own (astrocore.lucky.sidebyside); prog keeps what it says."""
    return process_capture(rec, cfg, calibration, prog, out, prev, gear, keep_work, keep_panel)


TOOL_SPEC.worker = _worker


def stage_process(cfg, cat, rep, select=None, mode="reprocess", keep_work=False, out_override=None,
                  gear_choice="auto", gear_confirmed=False, group_select=None):
    """The shared pipeline's processing (with after_process: the earthshine pictures)."""
    return D.stage_process(TOOL_SPEC, cfg, cat, rep, select, mode, keep_work, out_override, gear_choice,
                           gear_confirmed, group_select)
