"""Orchestration: the scan and process stages, one capture end to end, and the mosaics.

The stages themselves are astrocore's (astrocore.lucky.disctool, shared with
lunarproc); what is solarproc's own is its DiscTool (the Sun, the eclipse hand-off with the
Moon's disc masked when the frames are processed anyway) and its finish (`write_and_finish`: the
light path, orientation to the Sun's north from the P angle, and finish.py).

Each capture is a "session": session_start -> stage_start(process) -> progress ... -> stage_done ->
capture_done -> session_done. A mosaic (close-ups taken one after another, assembled into a full disc)
is a session of its own after its panels, named like a capture: <folder>/mosaic_HHMM-HHMM.

Results: <library>\\_processed\\Sun\\<date>\\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\\ with
final.png/.tif/.jpg, stack_linear.tif, noise_linear.tif, report.json and session.json; the catalogue
is <library>\\_processed\\Sun\\catalog.csv / catalog.json.
"""
from __future__ import annotations

from . import __version__, need_astrocore
from .config import non_defaults, site_of, targets_of
from .events import TOOL, write_json

need_astrocore()
from astrocore import dither, layout, sunmoon  # noqa: E402
from astrocore.lucky import disctool as D  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.imgutil import to_lum, to_uint8, to_uint16  # noqa: E402

from . import finish as F  # noqa: E402
from . import spots as SP  # noqa: E402
from . import narrowband as NB  # noqa: E402
from . import teach as TE  # noqa: E402

TARGET = "Sun"
GEAR_HELD = D.GEAR_HELD
HANDOFF = D.HANDOFF


def _sun_pa(t):
    sd = sunmoon.sun_disc(t)
    if sd is None:
        return None
    rec = {k: round(sd[k], 3) for k in ("P_deg", "B0_deg", "L0_deg")}
    rec["carrington_rotation"] = sd["carrington_rotation"]
    return sd["P_deg"], rec


def write_and_finish(T, result, out, img, noise, scale, cfg, gear, disc, fs, t_mid, site, moon, r_hint, prog):
    """stack_linear.tif, noise_linear.tif, the light path, orientation and the finished pictures."""
    fc = cfg["finish"]
    D.write_linear(result, out, img, noise, scale, fs)
    lp = D.light_path(T, result, img, gear, r_hint)
    narrow = lp["light"] in NB.RAMPS and cfg["narrowband"]["enabled"]
    if lp["light"] not in ("white-light", None) and not narrow:
        result["warnings"].append(f"the light is {lp['light']} ({lp['how']}): finished as white light"
                                  + (" (narrowband.enabled is off)" if lp["light"] in NB.RAMPS else ""))
    if gear is not None and gear.get("setup") and gear.get("solar_filter") is False and lp["light"] == "white-light" \
            and not gear.get("filters"):
        result["warnings"].append(f"the gear setup '{gear['setup']}' has no solar filter: add the filter you used in "
                                  "AstroProc's Gear tab, so the processing path follows it")
    fc = _with_reference(fc, lp["light"], result)
    rot = D.rotation(T, result, fc["orientation"], fs, gear, fc, disc, t_mid, body_pa=_sun_pa)
    if narrow:
        _finish_narrowband(result, out, img, noise, fc, cfg["narrowband"], lp["light"], r_hint, rot, scale, prog, fs)
        return
    final, frep, _geo = F.finish_stack(img, noise, fc, r_hint=r_hint, moon=moon, rotation_deg=rot, scale=scale)
    final = D.only_covered(final, fs, _geo["fit"], rot, fc["margin"])
    result["finish"] = frep
    if frep["limb"].get("ok") and frep.get("limb_darkening"):
        ld = frep["limb_darkening"]
        prog.log(f"    limb darkening a {ld['a']:.2f}, b {ld['b']:.2f}; sharpened by {frep.get('psf_sigma_px', 0):.2f} px "
                 f"({frep.get('blur', '')})")
    sources.imwrite(layout.to(out, "final.tif"), to_uint16(final))
    sources.imwrite(layout.to(out, "final.png"), to_uint8(final))
    sources.imwrite(layout.to(out, "final.jpg"), dither.to_uint8(final))
    if fc.get("sunspots", True):
        _sunspot_report(result, out, img, final, _geo, rot, moon, prog)


def _finish_narrowband(result, out, img, noise, fc, nb, light, r_hint, rot, scale, prog, fs=None) -> None:
    """An H-alpha or Ca-K capture's finish (narrowband.py, #36): final.* with the disc and the prominences
    stretched apart, and final_inverted.* with the disc negative."""
    final, inv, frep, _geo = NB.finish_stack(img, noise, fc, nb, light, r_hint=r_hint, rotation_deg=rot, scale=scale)
    final, inv = (D.only_covered(p, fs, _geo["fit"], rot, NB.margin_of(fc, nb)) for p in (final, inv))
    result["finish"] = frep
    pr = frep.get("prominences") or {}
    if pr.get("found"):
        prog.log(f"    {light}: the prominences raised {pr['boost']:.1f} times against the disc (their brightest "
                 f"{100 * pr['brightest_over_disc']:.1f} % of it)")
    sources.imwrite(layout.to(out, "final.tif"), to_uint16(final))
    sources.imwrite(layout.to(out, "final.png"), to_uint8(final))
    sources.imwrite(layout.to(out, "final.jpg"), dither.to_uint8(final))
    if inv is not None:
        sources.imwrite(layout.to(out, "final_inverted.png"), to_uint8(inv))
        sources.imwrite(layout.to(out, "final_inverted.jpg"), dither.to_uint8(inv))


def _with_reference(fc: dict, light, result) -> dict:
    """The finish settings with finish.reference's for this kind of light (a reference made with `solarproc
    fit`) where they are still the defaults: a setting given explicitly wins (astrocore.lucky.teach)."""
    from astrocore.lucky import teach as _T

    from .config import DEFAULTS
    return _T.with_reference(TE.TEACHER, fc, DEFAULTS["finish"], light, result)


def _sunspot_report(result, out, img, final, geo, rot, moon, prog):
    """The sunspot report (spots.py): in report.json, and spots.png / .jpg with the groups numbered."""
    sun = result.get("sun") if (result.get("orientation") or {}).get("asked") == "solar" else None
    rep = SP.report(to_lum(img), geo["fit"], rot, sun, exclude=moon)
    result["sunspots"] = rep
    if not rep.get("ok"):
        result["warnings"].append(f"no sunspot report: {rep['reason']}")
        return
    prog.log(f"    sunspots: {rep['groups']} groups, {rep['spots']} spots, R = {rep['R']}")
    pic = SP.labelled(final, rep, geo["fit"], rot, result["finish"].get("crop"))
    if pic is None:
        rep["picture"] = "none: the groups' places on a turned close-up can't be told"
        return
    sources.imwrite(layout.to(out, "spots.png"), pic)
    sources.imwrite(layout.to(out, "spots.jpg"), pic)
    rep["picture"] = "spots.png"


TOOL_SPEC = D.DiscTool(tool=TOOL, version=__version__, body="sun", target=TARGET, finish=write_and_finish,
                       site_of=site_of, targets_of=targets_of, non_defaults=non_defaults, write_json=write_json,
                       after_process=lambda *a: after_process(*a))


# --------------------------------------------------------------------------- the stages (astrocore's)
def out_root_of(cfg, root=None):
    return D.out_root_of(cfg, root)


def catalog_dir(cfg):
    return D.catalog_dir(TOOL_SPEC, cfg)


def calibration_cache(cfg):
    return D.calibration_cache(TOOL_SPEC, cfg)


def capture_time(rec):
    return D.capture_time(rec)


def eclipse_of(rec, cfg):
    return D.eclipse_of(TOOL_SPEC, rec, cfg)


def build_catalog(cfg, rep, only=None) -> dict:
    return D.build_catalog(TOOL_SPEC, cfg, rep, only)


def stage_scan(cfg, rep, only=None) -> dict:
    return D.stage_scan(TOOL_SPEC, cfg, rep, only)


def plan_captures(cat, select=None, mode="reprocess", out_override=None):
    return D.plan_captures(TOOL_SPEC, cat, select, mode, out_override)


def gear_checks(recs, choice, confirmed, rep) -> dict:
    return D.gear_checks(TOOL_SPEC, recs, choice, confirmed, rep)


def unconfirmed(infos: dict) -> list:
    return D.unconfirmed(infos)


def process_capture(rec, cfg, calibration, prog, out, prev=None, gear=None, keep_work=False, keep_panel=False):
    return D.process_capture(TOOL_SPEC, rec, cfg, calibration, prog, out, prev, gear, keep_work, keep_panel)


def _worker(prog, rec, cfg, calibration, out, prev, gear, keep_work, keep_panel):
    """One capture in a process of its own (astrocore.lucky.sidebyside); prog keeps what it says."""
    return process_capture(rec, cfg, calibration, prog, out, prev, gear, keep_work, keep_panel)


TOOL_SPEC.worker = _worker


def stage_process(cfg, cat, rep, select=None, mode="reprocess", keep_work=False, out_override=None,
                  gear_choice="auto", gear_confirmed=False, mosaic_select=None):
    return D.stage_process(TOOL_SPEC, cfg, cat, rep, select, mode, keep_work, out_override, gear_choice,
                           gear_confirmed, mosaic_select)


def after_process(cfg, rep, summary, outputs) -> None:
    """After the shared pipeline's processing (DiscTool.after_process): each session of whole-disc captures
    aligned into a time-lapse, and each series of them across days into one of the Sun's rotation
    (timelapse.py, #323)."""
    from . import timelapse
    caps = list(outputs["captures"].values())
    made = timelapse.run_auto(caps, cfg, rep, TOOL, __version__) + timelapse.run_days(caps, cfg, rep, TOOL, __version__)
    if made:
        summary["timelapses"] = len(made)
        outputs["timelapses"] = [m["folder"] for m in made]
        outputs.setdefault("images", []).extend(i for m in made for i in m["images"])


_source_of = D.source_of


def _capture_end(rep, rid, res, out) -> list:
    return D.capture_end(TOOL_SPEC, rep, rid, res, out)
