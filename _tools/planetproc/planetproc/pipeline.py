"""Orchestration: the scan and process stages, one capture end-to-end, the gallery.

Events follow the shared astro-pipeline format (see events.py). Each capture is a "session":
session_start -> stage_start(process) -> progress ... -> stage_done -> capture_done -> session_done.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import numpy as np

from . import __version__
from . import calibration as calib
from astrocore.lucky import flats as lflats
from . import catalog as catmod
from . import combine, combine_scales, derotate, dispersion, ephem, gearcheck, identify, post, reference, report, runs, stack
from . import moons, stacknoise, trust
from astrocore import cover, gearrecord, layout, zips
from astrocore.events import began_at, failure, recorded
from astrocore.lucky import disctool as D
from astrocore.lucky import sidebyside, sources
from astrocore.resources import cores_to_use
from astrocore.workers import threads
from .config import non_defaults, planet_profile
from .events import TOOL, Reporter, write_json
from astrocore.lucky.imgutil import to_uint16, to_uint8

IMAGE_FILES = ("final.png", "preview.jpg", "moons_labelled.jpg", "reliable_detail.jpg",
               "quality.png", "timelapse.gif", "keep_compare.jpg")
KEEP_DIR = "keep"                 # stack.keep_set: one stack and finish per share, in keep/<share>pct/
KEEP_SHEET = "keep_compare.jpg"   # ... and their finished pictures side by side
NOISE_FILE = "noise_linear.tif"
GEAR_HELD = "gear_check"          # status of a capture held back by the gear check (nothing written)
PAUSE_FILE = "gear_pause.json"    # the captures a gear pause held back (resume with --gear-confirmed)


def horizons_cache(cfg):
    return catmod.out_root_of(cfg) / "_calibration" / "planetproc" / "horizons"


def _cfg_for_capture(cfg, info):
    """Adjust post-processing for problem captures (e.g. overexposed phone video)."""
    import copy
    c = copy.deepcopy(cfg)
    warnings = []
    sat = info.get("median_saturated_fraction", 0)
    if sat > 0.05:
        warnings.append(f"overexposed: {sat:.0%} of the disc is clipped; detail there cannot be recovered")
        c["post"]["sharpen_strength"] = min(c["post"]["sharpen_strength"], 0.35)
    return c, warnings


def process_capture(rec, cfg, calibration=(), prog=None, keep_work=False, out=None, prev=None, reused=None,
                    gear=None, horizons_dir=None, combine_dir=None):
    """Process one capture into the run folder `out` (planned by the caller; never an older result).

    `combine_dir`: the capture may be combined with others of the same night (combine.py), so its
    extracted frames are kept there (not deleted) and result["_combine"] says how to find them.

    `gear` is the capture's gear record (gearcheck.check_capture). After the frames are extracted the
    planet's disc is measured against it; when they disagree and the gear isn't confirmed the capture
    is held back: nothing is written and the status is GEAR_HELD."""
    prog = prog or Reporter(quiet=True)
    t0 = time.time()
    out = Path(out or rec["output"])
    result, gear, cm = _new_result(rec, out, prev, gear)
    reused = dict(reused or {})
    work = _work_folder(cfg, combine_dir)
    _say_capture(prog, rec, cm)
    held = {"src": None, "fs": None}          # what the cleanup below closes and releases
    try:
        early = _run_capture(held, rec, cfg, calibration, prog, out, result, reused, gear, horizons_dir,
                             combine_dir, work, t0)
        if early is not None:
            return early
    except Exception as e:  # noqa: BLE001 - one bad capture must not stop the batch
        result.update(failure(e))
    finally:
        _release_capture(held, work, keep_work, combine_dir)
        zips.drop(rec["files"])
    return _finish(result, out, t0, rec, cfg, reused)


def _work_folder(cfg, combine_dir) -> Path:
    """Where a capture's frames are extracted: the combine folder when it may be combined, else a new
    folder in the work directory (or the system's temporary one)."""
    return Path(combine_dir) if combine_dir else \
        Path(cfg["general"].get("work_dir") or tempfile.gettempdir()) / f"planetproc_{uuid.uuid4().hex[:10]}"


def _say_capture(prog, rec, cm) -> None:
    """The log line that starts a capture: planet, id, frames, camera and the central meridian."""
    cm_txt = ephem.central_meridian_text(cm)
    prog.log(f"[{rec['planet']}] {rec['id']}  ({rec.get('n_frames')} frames, {rec.get('camera')}"
             + (f", {cm_txt} mid-capture" if cm_txt else "") + ")")


def _release_capture(held, work: Path, keep_work, combine_dir) -> None:
    """process_capture's cleanup: close the source, release the frames, and delete the work folder
    unless it is kept or is the combine folder."""
    if held["src"] is not None:
        held["src"].close()
    if held["fs"] is not None:
        D.release(held["fs"])
        held["fs"] = None
    if not keep_work and not combine_dir and work.exists():
        shutil.rmtree(work, ignore_errors=True)


def _run_capture(held, rec, cfg, calibration, prog, out, result, reused, gear, horizons_dir, combine_dir, work, t0):
    """process_capture's steps: calibration, frame extraction, the gear check, stacking and the outputs.
    The opened source and frames go in `held` for the caller's cleanup. Returns the result to hand back
    early (skipped, held back or not stacked), or None when the capture was processed."""
    held["src"] = src = _open_capture(rec, result, prog)
    # ---- calibration
    cal_dir = catmod.out_root_of(cfg) / "_calibration"
    master, hot = _dark(rec, calibration, cfg, src, cal_dir, result, reused, prog)
    flat = _flat(rec, calibration, cfg, src, cal_dir, result, reused, prog)
    # ---- stage A
    fs, st = stack.extract(src, work, cfg, prog.log, prog.frames("extracting frames"))
    held["fs"] = fs
    if fs is None:
        result.update(status=st["status"], reason=st.get("reason"))
        prog.log(f"    skipped: {st.get('reason')}")
        return _finish(result, out, t0, rec, cfg, reused)
    _attach_calibration(fs, master, hot, flat)
    result["extract"] = fs.info
    lum = _find_planet(rec, fs, cfg, gear, result, prog) if identify.is_unknown(rec.get("planet")) else None
    # ---- gear check: the planet's measured size against the setup's image scale
    if gear is not None and _gear_held(gear, rec, fs, cfg, horizons_dir, result, prog, lum):
        return result
    out.mkdir(parents=True, exist_ok=True)
    D.best_frames_ser(SPEC, fs, cfg, rec, out, result, prog)
    ccfg, warns = _cfg_for_capture(cfg, fs.info)
    result["warnings"] += warns
    shares = ccfg["stack"].get("keep_set") or []
    if len(shares) == 1:
        ccfg["stack"]["keep_fraction"] = shares[0]          # one share: the usual single stack, at that share
    stacked_ = _stack_capture(fs, rec, ccfg, out, result, prog)
    if stacked_ is None:
        return _finish(result, out, t0, rec, cfg, reused)
    _capture_outputs(fs, src, rec, ccfg, out, result, gear, shares, combine_dir, work, stacked_, prog)
    result["status"] = "ok"
    prog.log(f"    done in {time.time() - t0:.0f}s -> {out}")
    return None


def _attach_calibration(fs, master, hot, flat) -> None:
    """Give the extracted frames the master dark, hot pixels and flat."""
    fs.master, fs.hot = master, hot
    if master is not None:
        fs.fpn = None              # the dark takes the sensor's pattern out of the frames already
    if flat is not None:
        lflats.attach(fs, flat)


def _capture_outputs(fs, src, rec, ccfg, out, result, gear, shares, combine_dir, work, stacked_, prog) -> None:
    """Write the stacked capture's pictures and advice, the keep-share comparison and what combining needs."""
    stacked, noise, scale, best, sres = stacked_
    # ---- outputs
    lossy = src.kind == "video" or any(str(f).lower().endswith((".jpg", ".jpeg")) for f in rec["files"])
    write_outputs(result, out, stacked, noise, scale, best, sres, gear, ccfg, rec["planet"], lossy, prog)
    result["capture_advice"] = capture_advice(fs, result, rec, out, prog)
    if len(shares) > 1 and sres is not None:
        result["keep_set"] = keep_compare(fs, ccfg, rec, out, gear, lossy, shares, prog)
    if combine_dir and sres is not None:
        result["_combine"] = _keep_for_combining(fs, work, rec, result, lossy, scale)


def _new_result(rec, out, prev, gear):
    """A capture's result as it starts (the capture's details, the central meridian, its own copy of
    the gear record); returns (result, gear, central meridian)."""
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "gain", "exposure_ms", "files")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=str(runs.base_of(out)),
                  previous=str(prev) if prev else None, warnings=[])
    cm = ephem.central_meridian_mid(rec.get("planet"), rec.get("start_utc"), rec.get("duration_s"))
    if cm:
        result["central_meridian"] = cm
    if gear is not None:
        gear = dict(gear, mismatches=list(gear.get("mismatches") or []))
        result["gear"] = gear
    return result, gear, cm


def _open_source(rec, threads=None):
    """The capture's frames. Of an upright video only the planet's crop is turned (stack.py copies it)."""
    files = rec["files"]
    zips.check_room(files)
    src = sources.open_source(files if len(files) > 1 else files[0], bayer_hint=rec.get("bayer"), turned_views=True,
                              threads=threads)
    if src.bayer is None and src.channels == 1 and rec.get("bayer"):
        src.bayer = rec["bayer"]
    return src


def _open_capture(rec, result, prog):
    """The capture's frames, opened (its Bayer pattern from the scan when the file has none); a file
    cut short, or read other than its header says, is a warning."""
    src = _open_source(rec)
    for note in sources.reading_notes(src):
        result["warnings"].append(note)
        prog.log(f"    {note}")
    return src


def _dark(rec, calibration, cfg, src, cal_dir, result, reused, prog):
    """(master dark, hot-pixel map): the matching dark's, else for raw video a hot-pixel map from
    the lights themselves; (None, None) when neither. A dark that can't be read is a warning."""
    master = hot = None
    mrec, mkind = calib.find_master(rec, calibration, cfg)
    if mrec:
        try:
            master = calib.build_master(mrec, cal_dir, cfg["calibration"]["max_dark_frames"], prog.log)
        except Exception as e:  # noqa: BLE001
            result["warnings"].append(f"the {mkind} could not be used: {type(e).__name__}: {e}")
    if master is not None:
        reused["calibration"] = str(cal_dir)
        if master.shape != (src.height, src.width):
            master = None
        else:
            hot = calib.hot_pixel_map(master, src.bayer, cfg["calibration"]["hot_pixel_sigma"])
            result["calibration"] = {"type": mkind, "file": mrec["relpath"], "hot_pixels": int(hot.sum())}
    if master is None and src.channels == 1 and src.kind in ("ser", "avi_raw"):
        med = calib.median_of_frames(src, 25)
        hot = calib.hot_pixel_map(med, src.bayer, cfg["calibration"]["hot_pixel_sigma"] + 2)
        result["calibration"] = {"type": "hot-pixel map from lights", "hot_pixels": int(hot.sum())}
    return master, hot


def _flat(rec, calibration, cfg, src, cal_dir, result, reused, prog):
    """The matching flat for a raw capture (calibration.use_flats), with its dust and age checked;
    None when there is none or it can't be used."""
    if not (cfg["calibration"]["use_flats"] and src.kind in calib.RAW_KINDS):
        return None
    mt = lflats.match(rec, calibration, float(cfg["calibration"]["flat_max_days"]))
    if mt is None:
        return None
    flat = None
    try:
        flat, frep = calib.build_flat(mt, cal_dir, src.bayer, 0.0,
                                      cfg["calibration"]["max_dark_frames"], prog.log)
        if flat.shape[:2] != (src.height, src.width):
            flat = None
        else:
            result["flat"] = frep
            reused["calibration"] = str(cal_dir)
            if mt.get("note"):
                prog.log(f"    flat: {mt['note']}")
            frep["check"] = lflats.check(flat, mt, src.bayer)      # its dust and age
            for f in frep["check"]:
                if f["level"] == "warning":
                    result["warnings"].append(f"flat: {f['message']}")
    except Exception as e:  # noqa: BLE001
        prog.log(f"    the flat could not be used: {type(e).__name__}: {e}")
        flat = None
    return flat


def _find_planet(rec, fs, cfg, gear, result, prog):
    """No folder or file name gave the planet: find it from the capture time and the disc
    (identify.py), and name the capture after it when only one planet fits. Returns the disc's
    reference image, for the gear check."""
    lum = gearcheck.reference_image(fs)
    meas = gearcheck.measure_disc(lum) if lum is not None else None
    if meas is not None:
        meas = dict(meas, symmetry=identify.symmetry(lum))
    start, stop = gearcheck.capture_time(rec)
    mid = start + (stop - start) / 2 if start is not None else None
    try:
        from astrocore import site as _site
        here = _site.get()
    except (ValueError, OSError):
        here = None
    found = identify.identify(meas, (gear or {}).get("expected_scale_arcsec_px"), mid, here,
                              cfg["general"]["targets"])
    result["planet_found"] = found
    prog.log(f"    planet: {identify.describe(found)}")
    if found["planet"]:
        rec["planet"] = result["planet"] = found["planet"]
        cm = ephem.central_meridian_mid(rec["planet"], rec.get("start_utc"), rec.get("duration_s"))
        if cm:
            result["central_meridian"] = cm
        if "size" in found["from"]:
            result["warnings"].append(f"{found['planet']} was found from its size at the setup's image scale, "
                                      "so the gear check can't also check that scale")
    return lum


def _gear_held(gear, rec, fs, cfg, horizons_dir, result, prog, lum=None) -> bool:
    """The planet's measured disc against the gear's image scale. True when they disagree and the gear
    isn't confirmed: the capture is held back (result's status GEAR_HELD). `lum`: the disc's reference
    image when it was made already."""
    try:
        msg = gearcheck.disc_check(gear, rec, lum if lum is not None else gearcheck.reference_image(fs),
                                   fs.info.get("median_saturated_fraction", 0.0), horizons_dir,
                                   bool(cfg["general"].get("use_horizons", True)))
    except Exception as e:  # noqa: BLE001 - a failed measurement must not stop the capture
        gear["disc_check"] = f"skipped: {type(e).__name__}: {e}"
        msg = gearcheck.pending(gear, f"measuring the disc failed ({type(e).__name__}: {e})")
    if gear.get("scale_pick_note"):
        prog.log(f"    gear: {gear['scale_pick_note']}")
    if gear.get("measured_scale_arcsec_px"):
        prog.log(f"    disc {gear['measured']['px']:.0f} px ({gear['measured']['used']}) for "
                 f"{gear['planet_diameter_arcsec']:.1f}\" ({gear['ephemeris']}): "
                 f"{gear['measured_scale_arcsec_px']:.3f}\"/px"
                 + (f", effective focal length about {gear['implied_focal_mm']} mm"
                    if gear.get("implied_focal_mm") else ""))
    if msg:
        gear["mismatches"].append(msg)
        if not gear.get("confirmed"):
            result.update(status=GEAR_HELD, reason=f"gear check: {msg}")
            prog.log(f"    held back: {msg}")
            return True
        result["warnings"].append(f"gear check (confirmed): {msg}")
    return False


def _stack_capture(fs, rec, ccfg, out, result, prog):
    """The capture stacked by stack.backend: (stacked, noise, scale, best frame, stack result), or
    None when it failed (result says why)."""
    if ccfg["stack"]["backend"] == "autostakkert":
        result.update(_autostakkert_handoff(fs, rec, ccfg, out, prog))
        if result.get("status") != "ok":
            return None
        return result.pop("_image"), None, 1.0, None, None
    sres, sinfo = stack.stack(fs, ccfg, planet_profile(ccfg, rec["planet"]), prog.log,
                              prog.frames("aligning and stacking"))
    if sres is None:
        result.update(status="failed", reason=sinfo.get("reason"))
        return None
    result["stack"] = sinfo
    result["session_health"] = capture_health(fs, out, rec, prog)
    if sinfo["frames_contributing"] < 30:
        result["warnings"].append(f"only {sinfo['frames_contributing']} frames stacked; result will be noisy")
    return sres["image"], sres["noise"], sres["scale"], sres["best_frame"], sres


def _keep_for_combining(fs, work, rec, result, lossy, scale) -> dict:
    """Saves the capture's frames in the combine folder; result["_combine"]: how to find and use them."""
    stack.save_frameset(fs, work, None if fs.times is not None else _frame_times(rec, fs.n))
    return {"work": str(work), "lossy": lossy, "diameter": fs.diameter,
            "saturated": fs.info.get("median_saturated_fraction", 0.0),
            "overexposed": bool(result["post"].get("overexposed"))
            or str(result["post"].get("note") or "").startswith("overexposed"),
            "psf_sigma_native": (result["post"].get("psf_sigma_px") or 0) / max(scale, 1e-6),
            "frames": (fs.bayer, fs.channels, fs.max_value)}


def write_outputs(result, out, stacked, noise, scale, best, sres, gear, ccfg, planet, lossy, prog):
    """The finished pictures of a stack (one capture's, or several combined): stack_linear.tif,
    noise_linear.tif, final.tif/.png, preview.jpg, quality.png; result["post"] gets the finish's report."""
    if gear and gear.get("mirrored"):
        # a star diagonal (or a setup marked mirrored) mirrors the image: flip it back
        stacked = np.ascontiguousarray(stacked[:, ::-1])
        noise = None if noise is None else np.ascontiguousarray(noise[:, ::-1])
        best = None if best is None else np.ascontiguousarray(best[:, ::-1])
        result["mirrored_corrected"] = True
    norm = float(np.percentile(stacked, 99.95)) or 1.0
    lin = np.clip(stacked / norm * 0.9, 0, 1)
    sources.imwrite(layout.to(out, "stack_linear.tif"), to_uint16(lin))
    if noise is not None:
        # the two half-stacks' difference (what the finish measures the noise from), in the same units
        # as stack_linear.tif; signed, so 32-bit float. `planetproc post` uses it to finish again later.
        sources.imwrite(layout.to(out, NOISE_FILE), (noise / norm * 0.9).astype(np.float32))
    result["linear"] = {"stack": "stack_linear.tif", "noise": NOISE_FILE if noise is not None else None,
                        "scale": round(float(scale), 4), "lossy": bool(lossy)}
    optics = optics_of(gear, result.get("start_utc") or result.get("date"), planet, result.get("start_utc"),
                       result.get("duration_s"))
    before = result.pop("rgb_shift_before", None)
    if before:                   # taken out of the stacks before they were combined (combine_scales.measure)
        result["linear"]["rgb_shift_before"] = optics["rgb_shift_before"] = before
    measure_noise, estimated = _noise_for_finish(noise, stacked, prog)
    final, prep = post.process(stacked, None if measure_noise is None else measure_noise.copy(),
                               planet_profile(ccfg, planet), ccfg, scale, prog.log, lossy=lossy, planet=planet,
                               optics=optics, noise_estimated=estimated is not None)
    if estimated is not None:
        prep["noise_estimate"] = estimated
    result["post"] = prep
    _reliable_detail(result, prep, final, layout.to(out, trust.FILE), prog)
    _overexposed_warning(result, prep)
    _dispersion_warning(result, prep, prog)
    _horizon_warning(result, optics, planet, prog)
    sources.imwrite(layout.to(out, "final.tif"), to_uint16(final))
    sources.imwrite(layout.to(out, "final.png"), to_uint8(final))
    if planet == "Jupiter" and ccfg["post"].get("label_moons", True):
        _label_moons(result, stacked, final, ccfg["post"], out, prog)
    report.preview(best, stacked, final, layout.to(out, "preview.jpg"))
    if sres is not None:
        report.quality_plot(sres["quality"], sres["valid"], sres["used"], layout.to(out, "quality.png"))
    return final


def _reliable_detail(result, prep, final, path, prog) -> None:
    """The finest detail to trust (trust.py), from the finish's report to the result's own `detail`, the log and
    the map of where the noise wins."""
    result["detail"] = prep.pop("detail", None) or trust.unknown("the finish didn't measure it")
    wins = prep.pop("_noise_wins", None)
    if wins is not None:
        trust.picture(final, wins, result["detail"], path)
        result["detail"]["map"] = Path(path).name
    prog.log(f"  detail: {result['detail']['text']}")


def _label_moons(result, stacked, final, pc, out, prog) -> None:
    """Jupiter's moons and shadows (moons.py): result["moons"], the log, and moons_labelled.jpg when any was found.
    Needs the capture's time of day; never fails a run."""
    start, stop = gearcheck.capture_time(result) if result.get("start_utc") else (None, None)
    if start is None:
        result["moons"] = {"checked": False, "text": "Jupiter's moons aren't labelled: the capture's time isn't known."}
        return
    try:
        found = moons.find(stacked, start + (stop - start) / 2)
        if found["checked"]:
            moons.picture(stacked, final, post.crop_corner(stacked, pc), float(pc["final_scale"] or 1.0), found, layout.to(out, moons.FILE))
            found["picture"] = moons.FILE
    except Exception as e:  # noqa: BLE001 - labels must not cost the result
        prog.log(f"  moons: not labelled ({type(e).__name__}: {e})")
        return
    result["moons"] = {k: v for k, v in found.items() if not k.startswith("_")}
    prog.log(f"  moons: {found['text']}")
    if found.get("warning"):
        result.setdefault("warnings", []).append(found["warning"])


def _noise_for_finish(noise, img, prog):
    """The noise the finish measures from: the stack's own noise image, else one estimated from the sky
    around the planet (stacknoise.py: an AutoStakkert stack, a single picture, fewer than six frames).
    Returns (noise or None, what the estimate measured or None when the stack had its own)."""
    if noise is not None:
        return noise, None
    est, info = stacknoise.estimate(img)
    if est is None:
        prog.log(f"  noise: no noise image, and {info['reason']}; the finish measures it from the stack")
    else:
        prog.log("  noise: no noise image; estimated from the sky around the planet "
                 f"({info['sky_px']} px)")
    return est, info


def _overexposed_warning(result, prep):
    """Say plainly when the finished disc is overexposed (flat-topped), unless the frames already said so."""
    share = prep.get("overexposed")
    warns = result.setdefault("warnings", [])
    if share and not any(str(w).startswith("overexposed") for w in warns):
        warns.append(f"overexposed: {share:.0%} of the disc is at its brightest value; "
                     "detail there cannot be recovered")


def _dispersion_warning(result, prep, prog):
    """Say when the colours stayed apart though the setup has an ADC (dispersion.py)."""
    w = (prep.get("dispersion") or {}).get("warning")
    if w:
        result.setdefault("warnings", []).append(w)
        prog.log(f"  dispersion: {w}")


def _horizon_warning(result, optics, planet, prog):
    """Say when the capture's time puts the planet below the horizon at the saved site: one of them is wrong."""
    below = optics.get("below_horizon_deg")
    if below is not None:
        w = (f"{planet} was {abs(below):.0f} degrees below the horizon at the saved site at this capture's time "
             f"({result.get('start_utc')}): the time or the site is wrong, so its altitude isn't used")
        result.setdefault("warnings", []).append(w)
        prog.log(f"  time: {w}")


def _pct(share: float) -> str:
    """0.1 -> "10", 0.125 -> "12.5" (a keep share as a percentage, for names and labels)."""
    return f"{share * 100:.4g}"


def keep_compare(fs, ccfg, rec, out, gear, lossy, shares, prog) -> list[dict]:
    """stack.keep_set: the capture stacked and finished again at each share, in keep/<share>pct/
    (stack_linear.tif, final.tif/.png, preview.jpg, quality.png), and keep_compare.jpg with the
    finished pictures side by side. The main result (keep_fraction) is left as it is."""
    import copy
    rows, finals = [], []
    for k in shares:
        c = copy.deepcopy(ccfg)
        c["stack"]["keep_fraction"] = k
        name = f"{_pct(k)}pct"
        sres, sinfo = stack.stack(fs, c, planet_profile(c, rec["planet"]), Reporter(quiet=True).log,
                                  prog.frames(f"stacking the best {_pct(k)} %"))
        if sres is None:
            rows.append({"share": k, "status": "failed", "reason": sinfo.get("reason")})
            prog.log(f"    best {_pct(k)} %: not stacked ({sinfo.get('reason')})")
            continue
        d = out / KEEP_DIR / name
        d.mkdir(parents=True, exist_ok=True)
        sub: dict = {}
        final = write_outputs(sub, d, sres["image"], sres["noise"], sres["scale"], sres["best_frame"], sres, gear, c,
                              rec["planet"], lossy, Reporter(quiet=True))
        n = int(sinfo["frames_contributing"])
        rows.append({"share": k, "status": "ok", "folder": f"{KEEP_DIR}/{name}", "frames_contributing": n,
                     "final": f"{KEEP_DIR}/{name}/{layout.FINISHED}/final.png"})
        finals.append((final, f"best {_pct(k)} %: {n} frames"))
        prog.log(f"    best {_pct(k)} %: {n} frames -> {KEEP_DIR}/{name}")
    report.keep_sheet(finals, layout.to(out, KEEP_SHEET))
    return rows


def capture_health(fs, out, rec, prog) -> dict:
    """The capture's session health report (astrocore.health): cloud, lost frames, seeing changes and
    drift through the capture, in session_health.md/.json beside its results. Only reports."""
    return D.capture_health(SPEC, fs, out, rec, prog)


def capture_advice(fs, result, rec, out, prog) -> dict:
    """The capture's advice (astrocore.advisor): what to change next time (the f-ratio against
    the pixel size and the seeing, exposure, frames, the capture's length against the rotation
    limit), in capture_advice.md/.json beside its results. Only advice."""
    return D.capture_advice(SPEC, fs, result, rec, out, prog)


def _frame_times(rec, n):
    """Seconds (UTC) of each frame of a capture whose file has no frame times (a raw AVI): spread
    evenly over its duration from its start time. None when the start isn't known."""
    t0 = sources.parse_iso_utc(rec.get("start_utc"))
    if t0 is None or n < 1:
        return None
    dur = float(rec.get("duration_s") or 0)
    step = dur / max(n - 1, 1) if dur > 0 else 1.0 / float(rec.get("fps") or 30.0)
    return t0 + np.arange(n) * step


# what planetproc shares with the Sun and Moon tools' pipeline (astrocore.lucky.disctool): the
# planning, the gear checks, the pause file and the per-capture reports; the processing is its own
SPEC = D.DiscTool(tool=TOOL, version=__version__, body="planet", target="planet", non_defaults=non_defaults,
                  write_json=write_json, scale_from="the planet", frame_times=lambda rec, n: _frame_times(rec, n),
                  advice_target=lambda rec: str(rec.get("planet") or ""))


def _finish(result, out, t0, rec=None, cfg=None, reused=None):
    result["elapsed_s"] = round(time.time() - t0, 1)
    result["started"] = began_at(t0)                # where it ran: stage_times.json's start (#1051)
    result.pop("_image", None)
    result["images"] = [str(p) for f in IMAGE_FILES if (p := layout.at(out, f)).exists()]
    disk = gearrecord.on_disk(result, TOOL)
    with recorded(result):
        write_json(layout.to(out, "report.json"), disk)
        if rec is not None:
            extra = {"status": result.get("status"), "previous": result.get("previous"),
                     "settings": non_defaults(cfg) if cfg else {}}
            if disk.get("gear") is not None:
                extra["gear"] = disk["gear"]
            runs.write_session_info(out, rec, TOOL, __version__, ["process"], reused, extra)
    return result


def _autostakkert_handoff(fs, rec, cfg, out, prog):
    """Write a PIPP-style centred, calibrated, quality-sorted SER for AutoStakkert and optionally launch it."""
    valid = np.nonzero(fs.ok & (fs.quality > 0))[0]
    order = valid[np.argsort(-fs.quality[valid])]
    keep = order[: max(cfg["stack"]["min_frames"], int(len(order) * cfg["stack"]["preselect_fraction"]))]

    def frames():
        for i in keep:
            a = stack.prepare(fs, i, as_cfa=True)
            yield np.clip(a * fs.max_value, 0, fs.max_value).astype(np.uint16 if fs.max_value > 255 else np.uint8)

    ser = layout.at(out, "for_autostakkert") / (Path(rec["files"][0]).stem + "_planetproc.ser")
    _, n = sources.write_ser(ser, frames(), bayer=fs.bayer)
    prog.log(f"    wrote {n} centred frames (best first) for AutoStakkert: {ser}")
    res = {"autostakkert_input": str(ser)}
    exe = cfg["autostakkert"].get("exe")
    if exe and Path(exe).exists():
        subprocess.Popen([exe, str(ser)], cwd=str(ser.parent))
        res["autostakkert_launched"] = True
    wait = float(cfg["autostakkert"].get("wait_for_output_s") or 0)
    if wait > 0:
        return _wait_for_autostakkert(ser, wait, res)
    res.update(status="handoff", reason="frames exported for AutoStakkert; run 'planetproc post' on its output")
    return res


def _wait_for_autostakkert(ser: Path, wait: float, res: dict) -> dict:
    """Wait up to `wait` seconds for AutoStakkert's stack (a new TIFF or PNG beside the SER) and take it in."""
    t_end = time.time() + wait
    start = time.time()
    while time.time() < t_end:
        hits = [p for p in ser.parent.rglob("*.tif") if p.stat().st_mtime > start] + \
               [p for p in ser.parent.rglob("*.png") if p.stat().st_mtime > start]
        if hits:
            time.sleep(2)
            a = _stack_image(max(hits, key=lambda p: p.stat().st_mtime))
            if a is not None:
                res.update(status="ok", _image=a, autostakkert_output=str(hits[0]))
                return res
        time.sleep(5)
    res.update(status="waiting", reason="AutoStakkert output not found before timeout")
    return res


def _stack_image(path: Path):
    """A stacked picture as floats 0..1 (an alpha channel dropped); None when it can't be read."""
    img = sources._imread(path)
    if img is None:
        return None
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    if a.ndim == 3 and a.shape[2] == 4:
        a = a[..., :3]
    return a


# =========================================================================== stage: scan
def _keep_outside(cat, out_root, only) -> None:
    """With `only`: the saved catalogue's captures and ignored files outside that folder kept beside the
    new scan's (left as scanned when the saved catalogue can't be read)."""
    if only is None or not (out_root / "catalog.json").exists():
        return
    try:
        old = json.loads((out_root / "catalog.json").read_text(encoding="utf-8"))
        keep = [c for c in old.get("captures", [])
                if not any(catmod.within(f, only) for f in c.get("files", []))]
        cat["captures"] = sorted(keep + cat["captures"], key=lambda c: c["id"])
        cat["ignored"] = [i for i in old.get("ignored", []) if not catmod.within(i["file"], only)] + cat["ignored"]
    except (OSError, ValueError, KeyError):
        pass


def _scan_summary(cat):
    """The catalogue's counts, as the scan stage reports them, and its unreadable captures."""
    by_planet: dict = {}
    for c in cat["captures"]:
        by_planet[c["planet"]] = by_planet.get(c["planet"], 0) + 1
    done = sum(1 for c in cat["captures"] if c.get("results"))
    excluded = sum(1 for c in cat["captures"] if c.get("process") == "no")
    errors = [c for c in cat["captures"] if c.get("error")]
    summary = {"captures": len(cat["captures"]), "by_planet": by_planet, "calibration": len(cat["calibration"]),
               "ignored": len(cat["ignored"]), "already_processed": done, "excluded": excluded,
               "unreadable": len(errors)}
    return summary, errors


def stage_scan(cfg, rep: Reporter, only=None):
    """Catalogue every capture and calibration file under the library (or only under `only`, a
    folder inside it: the rest of the catalogue is kept). Returns the catalogue."""
    out_root = catmod.out_root_of(cfg)
    rep.stage_start("scan", total=None, text=f"cataloguing captures under {only or cfg['general']['root']}")
    cat = catmod.scan(cfg, log=rep.say, progress=lambda d, t, m: rep.progress(d, t, m), only=only)
    zips.say(rep)
    _keep_outside(cat, out_root, only)
    catmod.apply_edits(cat, out_root, cfg["general"]["targets"])   # keep your catalog.csv edits
    path = catmod.save_catalog(cat, out_root, rep.warning)
    summary, errors = _scan_summary(cat)
    rep.info(f"Found {summary['captures']} captures {summary['by_planet']}, {summary['calibration']} calibration "
             f"captures, {summary['ignored']} ignored files; {summary['already_processed']} already processed, "
             f"{summary['excluded']} set to process = no.")
    for c in errors:
        rep.warning(f"unreadable capture {c['id']}: {c['error']}")
    rep.stage_done(summary, {"catalog_csv": str(out_root / "catalog.csv"), "catalog_json": str(path),
                             "folder": str(out_root), "images": []})
    return cat


# =========================================================================== stage: process
def plan_captures(cat, cfg, select=None, mode="reprocess", out_override=None):
    """(to do as [(rec, out, prev)], skipped as [(rec, prev)], excluded recs). Captures named with
    --only are processed even if process = no."""
    return D.plan_captures(SPEC, cat, select, mode, out_override)


def gear_checks(recs, choice, confirmed, rep: Reporter) -> dict:
    """The gear record of each capture ({id: info}) from the gear file and the capture's headers;
    says once when there is no gear file or no setups. Also fills the catalogue's gear columns."""
    return D.gear_checks(SPEC, recs, choice, confirmed, rep)


def unconfirmed(infos: dict) -> list:
    """[(capture id, mismatches)] of the captures whose gear disagrees and isn't confirmed."""
    return D.unconfirmed(infos)


def read_pause(cfg) -> list:
    return D.read_pause(SPEC, cfg)


def write_pause(cfg, held_ids) -> None:
    D.write_pause(SPEC, cfg, held_ids)


def _source_of(rec):
    return D.source_of(rec)


def _capture_end(rep: Reporter, rec, res, out):
    """stage_done / capture_done / session_done for one capture (after it ran, here or in a worker)."""
    status = res.get("status")
    _say_capture_status(rep, rec, res, status)
    g = res.get("gear")
    if g is not None:
        rep.info(f"{rec['id']}: {gearcheck.summary(g)}")
    images = [p for p in res.get("images", []) if Path(p).exists()]
    summary = {k: res.get(k) for k in ("status", "reason", "planet", "elapsed_s")}
    summary["frames"] = (res.get("stack") or {}).get("frames_contributing")
    outputs = _done_outputs(res, out, images)
    if g is not None:
        summary["gear_setup"] = g.get("setup")
        summary["gear_check"] = gearcheck.status(g)
    rep.stage_done(summary, outputs, seconds=res.get("elapsed_s"),   # timed where it ran (a worker, maybe)
                   started=res.get("started"))
    rep.emit("capture_done", capture=rec["id"], status=status, output=str(out))
    rep.session_done({"ok": "ok", "failed": "error", "no_target": "nothing", GEAR_HELD: "paused"}.get(status, status),
                     out)
    return images



def _say_capture_status(rep: Reporter, rec, res, status) -> None:
    """A finished capture's warnings, then its failure (with the stack trace of a fault), why nothing
    was made, or that it was held back."""
    for w in res.get("warnings", []):
        rep.warning(w)
    if status == "failed":
        if res.get("traceback"):        # a fault in the processing: its stack trace goes with the error
            rep.crashed(f"{rec['id']}: {res.get('reason')}", res["traceback"])
        else:
            rep.error(f"{rec['id']}: {res.get('reason')}")
    elif status in ("no_target", "handoff", "waiting"):
        rep.info(f"{rec['id']}: {res.get('reason')}")
    elif status == GEAR_HELD:
        rep.warning(f"{rec['id']}: held back, {res.get('reason')}")


def _done_outputs(res, out, images) -> dict:
    """A capture's outputs for stage_done: its folder, report and pictures, the cover, and what it left
    for AutoStakkert!."""
    outputs = {"folder": str(out), "report": str(layout.at(out, "report.json")), "images": images}
    if cover.pick(images):
        outputs["cover"] = cover.pick(images)        # the finished picture (final.jpg first)
    if res.get("autostakkert_input"):
        outputs["autostakkert_input"] = res["autostakkert_input"]
    return outputs


def _worker(prog, rec, cfg, calibration, keep_work, out, prev, reused, gear, hdir, cdir):
    """One capture in a process of its own (sidebyside.run); prog keeps what it says for the main process."""
    return process_capture(rec, cfg, calibration, prog, keep_work, out, prev, reused, gear, hdir, cdir)


MAX_CROP = 1200               # a planet's crop is at most this wide (stack._crop_size)


def _side_by_side_plan(todo, cfg, rep) -> tuple[int, int]:
    """How many captures at a time, and how many processes measure each one's frames, from the size of each planet
    in a first look. AutoStakkert! is started for one capture after another."""
    if cfg["stack"]["backend"] != "builtin":
        return sidebyside.plan(1, [sidebyside.Size(MAX_CROP, 3)] * len(todo), rep)
    recs = [r for r, _o, _p in todo]
    with threads(min(len(recs), cores_to_use(), sidebyside.MAX_CAPTURES)) as pool:
        sides = list(pool.map(lambda r: _look(r, cfg), recs))
    sizes = [_capture_size(r, side, cfg) for r, side in zip(recs, sides, strict=True)]
    return sidebyside.plan(cfg["general"].get("workers"), sizes, rep)


def _look(rec, cfg) -> int | None:
    """The crop that a capture's planet will need, from a few of its frames, or None when they don't tell. Only for
    planning: the capture's own process measures it again."""
    try:
        src = _open_source(rec, threads=1)
        try:
            return stack.crop_in_a_few_frames(src, cfg["detect"])
        finally:
            src.close()
            zips.drop(rec["files"])
    except Exception:  # noqa: BLE001 - what is wrong with it is said when the capture is processed
        return None


def _capture_size(rec, side: int | None, cfg) -> sidebyside.Size:
    """What a capture's memory depends on. side: _look's; without one the widest crop there is."""
    w, h = int(rec.get("width") or MAX_CROP), int(rec.get("height") or MAX_CROP)
    return sidebyside.Size(min(MAX_CROP, w, h, side or MAX_CROP), 3, sidebyside.drizzle_of(cfg), w * h)


def _combine_dirs(todo, cfg, library_outputs, out_override):
    """({capture id: folder for its frames}, candidate groups, root folder) for the captures that
    may be combined with others of the same night."""
    on = (library_outputs and not out_override and cfg["combine"].get("enabled", True)
          and cfg["stack"]["backend"] == "builtin")
    groups = combine.candidates([t[0] for t in todo], cfg) if on else []
    if not groups:
        return {}, [], None
    root = Path(cfg["general"].get("work_dir") or tempfile.gettempdir()) / f"planetproc_combine_{uuid.uuid4().hex[:10]}"
    dirs = {}
    for g in groups:
        for _k, r in enumerate(g):
            dirs[r["id"]] = str(root / f"{len(dirs):03d}")
    return dirs, groups, root


def stage_combine(groups, by_id, cfg, rep: Reporter, mode, reused):
    """Combined results of the candidate groups (see combine.py). Returns [(record, result, out)]."""
    done = []
    for g in groups:
        sets, left = combine.split([(r, by_id.get(r["id"]) or {"status": "not run"}) for r in g], cfg)
        if left and (sets or len(left) < len(g)):
            for cid, why in left:
                rep.info(f"combining {Path(g[0]['id']).parent.as_posix()}: {cid} left out ({why})")
        for members in sets:
            base, rid = combine.base_folder(members)
            try:
                done.append(_combine_one(members, base, rid, cfg, rep, mode, reused))
            except Exception as e:  # noqa: BLE001 - the captures' own results are done: never fail the run
                rep.warning(f"{rid}: combining failed: {type(e).__name__}: {e}")
    return done


def _combine_one(members, base, rid, cfg, rep, mode, reused):
    out, prev = runs.plan_run_folder(base, __version__, "overwrite" if mode == "overwrite" else "reprocess")
    crec = combine.record(members, rid, base)
    rep.session_start(rid, str(base.parent), out, crec.get("date"))
    rep.stage_start("process", total=crec.get("n_frames"), text=f"combining {len(members)} captures")
    res = combine.run(members, cfg, out, rep, write_outputs, reused, prev)
    if res.get("status") in ("ok", "failed") and Path(out).exists():
        res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, reused)
    else:
        res["images"] = []
    if res.get("status") == "failed":
        res["warnings"] = res.get("warnings", []) + [f"{rid}: combining failed: {res.get('reason')}"]
        res["status"] = "nothing"
    elif res.get("status") == "nothing":
        rep.info(f"{rid}: {res.get('reason')}")
        res["reason"] = None
    _capture_end(rep, crec, res, out)
    return crec, res, out


def stage_scales(results, combined, cfg, rep: Reporter, mode):
    """Results combined across image scales (combine_scales.py) from this run's stacks: the captures'
    and the one-scale combined results'. Returns [(record, result, out)]."""
    done = []
    for g in combine_scales.candidates(combine_scales.units(results, combined), cfg):
        stacks = combine_scales.measure(g, cfg["post"]["rgb_align"])
        tgt, used, left = combine_scales.choose(stacks, cfg)
        if tgt is None:
            continue
        for cid, why in left:
            rep.info(f"combining across image scales: {cid} left out ({why})")
        crec = combine_scales.record(used)
        try:
            out, prev = runs.plan_run_folder(Path(crec["output"]), __version__,
                                             "overwrite" if mode == "overwrite" else "reprocess")
            rep.session_start(crec["id"], str(Path(crec["output"]).parent), out, crec.get("date"))
            rep.stage_start("process", total=crec.get("n_frames"),
                            text=f"combining {len(used)} stacks across image scales")
            _r, res = combine_scales.run((tgt, used), cfg, out, rep, write_outputs, prev)
            if Path(out).exists():
                res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, {})
            else:
                res["images"] = []
            if res.get("status") == "failed":
                res["warnings"] = res.get("warnings", []) + [f"{crec['id']}: combining failed: {res.get('reason')}"]
                res["status"] = "nothing"
            elif res.get("status") == "nothing":
                rep.info(f"{crec['id']}: {res.get('reason')}")
                res["reason"] = None
            _capture_end(rep, crec, res, out)
            done.append((crec, res, out))
        except Exception as e:  # noqa: BLE001 - the stacks' own results are done: never fail the run
            rep.warning(f"{crec['id']}: combining across image scales failed: {type(e).__name__}: {e}")
    return done


def frame_look(post_report, cfg, planet):
    """The finish of a result (its report's "post") as fixed values for post.process(params=...): the
    reference's look with the strength, cut, black point and colour the result's own fit chose, so
    every timelapse frame is finished alike. None for the faithful style (it has no taste to fix)."""
    if cfg["post"].get("style") == "faithful" or not post_report:
        return None
    ref, _same = reference.resolve(cfg["post"].get("reference", "auto"), planet)
    par = dict(post.FIT)
    if ref is not None:
        par.update(ref["params"])
    sh = post_report.get("sharpen") or {}
    if sh:
        par.update(strength=sh["strength"], cut=sh["cut"])
    else:
        par["strength"] = 0.0
    par["black"] = float(post_report.get("black_point") or 0.0)
    if post_report.get("psf_sigma_px"):
        par["blur"] = (post_report["psf_sigma_px"], post_report.get("psf_from"))
    if post_report.get("wb_target"):
        par["wb_target"] = post_report["wb_target"]
    return par


def finish_frame(img, noise, scale, gear, cfg, planet, lossy, look=None, shift_before=None):
    """A timelapse frame finished like a result's final.png (with `look`, the result's own finish:
    frame_look), uncropped (the caller crops all alike). `shift_before`: the colour shifts already taken
    out of the stacks."""
    final, _rep = post.process(img, None if noise is None else noise.copy(), planet_profile(cfg, planet), cfg, scale,
                               lambda *_a, **_k: None, lossy=lossy, planet=planet,
                               params=frame_look(look, cfg, planet), full_frame=True,
                               optics=dict(optics_of(gear, None), rgb_shift_before=shift_before))
    return final


def stage_derotate(results, combined, cfg, rep: Reporter, mode):
    """Derotated results and rotation timelapses (derotate.py) from this run's stacks: the captures' and
    the one-scale combined results' (the captures' where the rotation cut one short). Returns
    [(record, result, out)]."""
    done = []
    units, cut = derotate.units(results, combined)
    for g in derotate.candidates(units, cfg):
        stacks = combine_scales.measure(g, cfg["post"]["rgb_align"])
        tgt, used, left = derotate.choose(stacks, cfg, cut)
        if tgt is None:
            continue
        for cid, why in left:
            rep.info(f"derotating: {cid} left out ({why})")
        crec = derotate.record(used)
        try:
            out, prev = runs.plan_run_folder(Path(crec["output"]), __version__,
                                             "overwrite" if mode == "overwrite" else "reprocess")
            rep.session_start(crec["id"], str(Path(crec["output"]).parent), out, crec.get("date"))
            rep.stage_start("process", total=crec.get("n_frames"), text=f"derotating {len(used)} stacks")
            _r, res = derotate.run((tgt, used), stacks, cfg, out, rep, write_outputs, finish_frame, prev)
            if Path(out).exists():
                res = _finish(res, out, time.time() - res.get("elapsed_s", 0), crec, cfg, {})
            else:
                res["images"] = []
            if res.get("status") == "failed":
                res["warnings"] = res.get("warnings", []) + [f"{crec['id']}: derotating failed: {res.get('reason')}"]
                res["status"] = "nothing"
            elif res.get("status") == "nothing":
                rep.info(f"{crec['id']}: {res.get('reason')}")
                res["reason"] = None
            _capture_end(rep, crec, res, out)
            done.append((crec, res, out))
        except Exception as e:  # noqa: BLE001 - the stacks' own results are done: never fail the run
            rep.warning(f"{crec['id']}: derotating failed: {type(e).__name__}: {e}")
    return done


def _todo(cfg, cat, rep, select, mode, out_override, limit, library_outputs, gear_confirmed):
    """The captures to process, [(record, out, prev)], and those skipped (results kept) and excluded
    (process = no). Continuing after a gear pause, only the captures it held back."""
    todo, skipped, excluded = plan_captures(cat, cfg, select, mode, out_override)
    pending = read_pause(cfg) if (gear_confirmed and library_outputs and mode != "skip_done") else []
    if pending:
        # continuing after a gear pause: only the captures it held back (the others finished in the
        # paused run; with --skip-done they are skipped anyway)
        before = len(todo)
        todo = [t for t in todo if t[0]["id"] in set(pending)]
        if before != len(todo):
            rep.info(f"continuing after the gear check: the {len(todo)} captures it held back "
                     f"({before - len(todo)} others already finished)")
    if limit:
        todo = todo[:limit]
    return todo, skipped, excluded


def _process_all(todo, cfg, rep, calibration, keep_work, reused, infos, hdir, cdirs):
    """Every capture of `todo` processed, one at a time or by general.workers processes side by side:
    (results, images, folders), in the planned order."""
    results, images, folders = [], [], {}
    captures, measuring = _side_by_side_plan(todo, cfg, rep) if len(todo) > 1 else (1, 1)
    if todo:
        rep.info(f"Processing {len(todo)} captures" + (f", {captures} at a time; each one's log comes when it is done"
                                                       if captures > 1 else ""))

    def begin(k, rec, out, prev):
        rep.session_start(rec["id"], _source_of(rec), out, rec.get("date"))
        if prev:
            rep.info(f"earlier result kept in {prev}")
        rep.stage_start("process", total=rec.get("n_frames"), text=f"capture {k} of {len(todo)}")

    if captures == 1:
        for k, (rec, out, prev) in enumerate(todo, 1):
            begin(k, rec, out, prev)
            res = process_capture(rec, cfg, calibration, rep, keep_work, out, prev, reused, infos[rec["id"]], hdir,
                                  cdirs.get(rec["id"]))
            images += _capture_end(rep, rec, res, out)
            results.append(res)
            folders[rec["id"]] = str(out)
        return results, images, folders
    return _process_side_by_side(todo, captures, measuring, begin, cfg, rep, calibration, keep_work, reused, infos, hdir, cdirs)


def _process_side_by_side(todo, captures: int, measuring: int, begin, cfg, rep, calibration, keep_work, reused, infos,
                          hdir, cdirs):
    """_process_all's captures processed several at a time (sidebyside), reported as each one finishes: (results,
    images, folders), put back in the planned order."""
    results, imgs_of = {}, {}
    jobs = [(rec, cfg, calibration, keep_work, out, prev, reused, infos[rec["id"]], hdir, cdirs.get(rec["id"]))
            for rec, out, prev in todo]
    rep.progress(0, len(todo), "captures done", every_s=0)
    work = [sidebyside.work_of(rec) for rec, _out, _prev in todo]
    for k, (i, res, said) in enumerate(sidebyside.run(_worker, jobs, captures, measuring, rep, work), 1):
        rec, out, prev = todo[i]
        if isinstance(res, BaseException):                    # its process ended: only this capture fails
            res = {"id": rec["id"], "status": "failed", "reason": sidebyside.crashed(res), "warnings": []}
        begin(k, rec, out, prev)
        rep.replay(said)
        imgs_of[i] = _capture_end(rep, rec, res, out)
        results[i] = res
        rep.progress(k, len(todo), "captures done", every_s=0)
    order = range(len(todo))
    return ([results[i] for i in order], [x for i in order for x in imgs_of[i]],
            {todo[i][0]["id"]: str(todo[i][1]) for i in order})


def _combine_all(todo, results, cgroups, croot, cfg, rep, mode, reused, keep_work, library_outputs, out_override):
    """The results that join captures: combined at one scale (cgroups), across scales and derotated
    (in the library only). [(record, result, out)]."""
    by_id = {r.get("id"): r for r in results}
    combined = []
    if cgroups:
        try:
            combined = stage_combine(cgroups, by_id, cfg, rep, mode, reused)
        finally:
            combine.cleanup([croot], keep=keep_work)
            for r in results:
                r.pop("_combine", None)
    if library_outputs and not out_override:
        recs = {t[0]["id"]: t[0] for t in todo}
        pairs = [(recs[r["id"]], r) for r in results if r.get("id") in recs]
        one_scale = list(combined)
        combined = combined + stage_scales(pairs, one_scale, cfg, rep, mode)
        combined = combined + stage_derotate(pairs, one_scale, cfg, rep, mode)
    return combined


def _note_gear(todo, results, held):
    """Each processed capture's gear record into the catalogue; the captures held by the gear check
    (before processing or by it), [(id, what disagrees)]."""
    by_id = {r.get("id"): r for r in results}
    for rec, _o, _p in todo:
        g = (by_id.get(rec["id"]) or {}).get("gear")
        if g is not None:
            rec["gear_setup"] = g.get("setup") or ""
            rec["gear_check"] = gearcheck.status(g)
    return [(r["id"], i["mismatches"]) for r, i in held] + \
        [(r["id"], (r.get("gear") or {}).get("mismatches") or [r.get("reason")]) for r in results
         if r.get("status") == GEAR_HELD]


def _summary(results, skipped, excluded, combined, held_all):
    """(status, summary) of a process stage."""
    counts: dict = {}
    for r in results:
        counts[r.get("status")] = counts.get(r.get("status"), 0) + 1
    summary = {"processed": len(results), "statuses": counts, "skipped": len(skipped), "excluded": len(excluded)}
    if combined:
        summary["combined"] = [{"id": c["id"], "status": r.get("status"), "captures": c["members"],
                                "output": str(o) if r.get("status") == "ok" else None} for c, r, o in combined]
    if held_all:
        summary["gear_held"] = held_all
    if held_all:
        status = "paused"
    elif counts.get("failed"):
        status = "error"
    elif counts.get("ok") or counts.get("handoff"):
        status = "ok"
    else:
        status = "nothing"
    return status, summary


def stage_process(cfg, cat, rep: Reporter, select=None, mode="reprocess", keep_work=False, out_override=None,
                  catalog_path=None, limit=None, library_outputs=True, gear_choice="auto", gear_confirmed=False):
    """Process every selected capture that needs it. Returns (status, summary, outputs).

    status: ok | nothing | error | paused (the gear check held captures back: summary["gear_held"]
    lists them with what disagrees; continue with --gear-confirmed)
    """
    out_root = catmod.out_root_of(cfg)
    todo, skipped, excluded = _todo(cfg, cat, rep, select, mode, out_override, limit, library_outputs, gear_confirmed)
    infos = gear_checks([t[0] for t in todo], gear_choice, gear_confirmed, rep)
    todo, held = D._hold_back(todo, infos, gear_confirmed, rep)
    hdir = horizons_cache(cfg) if library_outputs else None
    _say_left_out(rep, excluded, skipped)
    if not todo and not held:
        rep.warning("nothing to process")
        return "nothing", {"processed": 0, "skipped": len(skipped), "excluded": len(excluded)}, {}
    reused = {"catalog": str(catalog_path)} if catalog_path else {}
    cdirs, cgroups, croot = _combine_dirs(todo, cfg, library_outputs, out_override)
    results, images, folders = _process_all(todo, cfg, rep, cat.get("calibration", []), keep_work, reused, infos,
                                            hdir, cdirs)
    combined = _combine_all(todo, results, cgroups, croot, cfg, rep, mode, reused, keep_work, library_outputs,
                            out_override)
    _add_combined(combined, images, folders)
    held_all = _note_gear(todo, results, held)
    gallery, focal = _library_files(cfg, cat, out_root, results, held_all, rep) if library_outputs else (None, {})
    status, summary = _summary(results, skipped, excluded, combined, held_all)
    if library_outputs and focal:
        summary["focal"] = focal
    outputs = {"captures": folders, "images": images}
    if library_outputs:
        outputs.update(gallery=str(gallery), catalog_csv=str(out_root / "catalog.csv"))
    return status, summary, outputs


def _say_left_out(rep: Reporter, excluded: list, skipped: list) -> None:
    """Say how many captures are set to process = no and how many already have results."""
    if excluded:
        rep.info(f"{len(excluded)} captures set to process = no in catalog.csv")
    if skipped:
        rep.info(f"{len(skipped)} captures already have results (kept): use --reprocess to process them again "
                 "into a new folder, or --overwrite to replace the newest result")


def _add_combined(combined: list, images: list, folders: dict) -> None:
    """The combined captures' pictures and folders, beside the single captures' (in place)."""
    for crec, cres, cout in combined:
        if cres.get("status") == "ok":
            images += [p for p in cres.get("images", []) if Path(p).exists()]
            folders[crec["id"]] = str(cout)


def _library_files(cfg, cat, out_root: Path, results, held_all, rep: Reporter):
    """The library's own files after a run: the gear pause list, the gallery, the focal lengths and the
    catalogue. Returns (gallery, focal lengths)."""
    write_pause(cfg, [cid for cid, _m in held_all])
    gallery = write_gallery(out_root)
    focal = write_focal(out_root, results, rep)
    catmod.save_catalog(cat, out_root, rep.warning)      # refresh results/latest columns
    rep.info(f"Gallery: {gallery}")
    return gallery, focal


# =========================================================================== gallery
def _collect_results(out_root):
    res = []
    for p in Path(out_root).rglob("report.json"):
        if any(part in ("_work", "for_autostakkert", "_calibration") for part in p.parts):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        if r.get("tool") not in (None, TOOL) or "planet" not in r or "id" not in r:
            continue
        r["output"] = str(layout.result_of(p))              # where it actually is (folders may have been moved)
        if r.get("gear") is not None:
            r["gear"] = gearrecord.capture(r["gear"])
        res.append(r)
    return res


def _newest_results(out_root) -> list[dict]:
    """Each capture's newest result, with its runs' folders oldest first in "versions"."""
    groups: dict = {}
    for r in _collect_results(out_root):
        groups.setdefault(str(runs.base_of(Path(r["output"]))), []).append(r)
    cards = []
    for base, rs in groups.items():
        order = {str(f): k for k, f in enumerate(runs.run_folders(Path(base)))}
        rs.sort(key=lambda r: order.get(r["output"], -1))
        newest = rs[-1]
        newest["versions"] = [r["output"] for r in rs]
        cards.append(newest)
    return cards


def write_gallery(out_root):
    """index.html: one card per capture (its newest result), older runs listed as versions."""
    return report.gallery(out_root, _newest_results(out_root))


def write_focal(out_root, results, rep: Reporter) -> dict:
    """focal_lengths.csv from every capture's newest result; a warning for each session of this run's
    captures whose focal length changed by more than 1 %. Returns the summary per session."""
    dates = {r.get("date") or "" for r in results}
    try:
        msgs, summ = gearcheck.session_focal(_newest_results(out_root), out_root, dates)
    except OSError as e:
        rep.warning(f"focal_lengths.csv could not be written: {e}")
        return {}
    for m in msgs:
        rep.warning(m)
    return summ


def optics_of(gear, date=None, planet=None, start_utc=None, duration_s=None):
    """What the finish needs from a gear record: the aperture (mm), the image scale ("/px at the
    stack's native scale), Saturn's ring tilt (deg), the year (for the planet's Hubble curve of that
    year), whether the setup has an ADC (None: no setup), and the planet's altitude at the capture's
    middle with the site's elevation (dispersion.altitude; None without a time or a saved site, or with
    the planet below the horizon: "below_horizon_deg" is then its altitude, and the time or the site is
    wrong)."""
    g = gear or {}
    year = None
    if date:
        try:
            year = int(str(date)[:4])
        except ValueError:
            year = None
    alt = dispersion.altitude(planet, start_utc, duration_s)
    below = None
    if alt and alt[0] < 0:
        below, alt = alt[0], None
    return {"aperture_mm": g.get("aperture_mm"),
            "arcsec_px": g.get("measured_scale_arcsec_px") or g.get("expected_scale_arcsec_px"),
            "ring_tilt_deg": g.get("saturn_ring_tilt_deg"), "year": year, "adc": g.get("adc"),
            "altitude_deg": alt[0] if alt else None, "elevation_m": alt[1] if alt else None,
            "below_horizon_deg": below, "phase_deg": identify.phase_deg(planet, start_utc or date)}


def finish_inputs(image_path):
    """What a planetproc result folder holds beside its stack_linear.tif: (noise image or None, the
    result's report or {}). The noise image is in the stack's units (noise_linear.tif, 0.8.3 on)."""
    folder = layout.result_of(image_path)
    rep = {}
    if Path(image_path).name == "stack_linear.tif" and layout.at(folder, "report.json").is_file():
        try:
            rep = json.loads(layout.at(folder, "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rep = {}
    noise = None
    nf = layout.at(folder, NOISE_FILE)
    if rep and nf.is_file():
        n = sources._imread(str(nf))
        if n is not None and n.dtype == np.float32:
            noise = n
    return noise, rep


def post_only(image_path, planet, cfg, out_dir, prog=None):
    """Post-process an existing stack (e.g. an AutoStakkert TIF) with the automatic sharpening. A
    planetproc result's own stack_linear.tif is finished as the run did: with its noise image, image
    scale and planet from the folder (unless --planet says otherwise)."""
    prog = prog or Reporter(quiet=True)
    a = _read_stack(image_path)
    noise, res = finish_inputs(image_path)
    lin = res.get("linear") or {}
    noise = _matching_noise(noise, a)
    if (not planet or planet == "Unknown") and res.get("planet"):
        planet = res["planet"]
    scale = float(lin.get("scale") or 1.0)
    measure_noise, estimated = _noise_for_finish(noise, a, prog)
    optics = optics_of(gearrecord.capture(res.get("gear")), res.get("start_utc") or res.get("date"), planet,
                       res.get("start_utc"), res.get("duration_s"))
    final, rep = post.process(a, measure_noise, planet_profile(cfg, planet), cfg, scale, prog.log,
                              lossy=bool(lin.get("lossy")), planet=planet,
                              optics=dict(optics, rgb_shift_before=lin.get("rgb_shift_before")),
                              noise_estimated=estimated is not None)
    if (rep.get("dispersion") or {}).get("warning"):
        prog.log(f"  dispersion: {rep['dispersion']['warning']}")
    rep["noise_image"] = noise is not None
    found: dict = {}
    if estimated is not None:
        rep["noise_estimate"] = estimated
    png, tif = _post_paths(Path(out_dir), Path(image_path).stem)
    sources.imwrite(png, to_uint8(final))
    sources.imwrite(tif, to_uint16(final))
    _reliable_detail(found, rep, final, png.with_name(f"{png.stem}_{trust.FILE}"), prog)
    rep["detail"] = found["detail"]
    return png, rep


def _read_stack(image_path):
    """The stack as 0..1 floats, without an alpha channel."""
    img = sources._imread(image_path)
    if img is None:
        raise ValueError(f"cannot read {image_path}")
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    if a.ndim == 3 and a.shape[2] == 4:
        a = a[..., :3]
    return a


def _matching_noise(noise, a):
    """The result's noise image when it is the stack's size (without an alpha channel), else None."""
    if noise is not None and noise.shape[:2] != a.shape[:2]:
        noise = None
    if noise is not None and noise.ndim == 3 and noise.shape[2] == 4:
        noise = noise[..., :3]
    return noise


def _post_paths(out_dir: Path, stem: str):
    """Where the finished PNG and TIF go: next to the input, with a time and version added when an
    earlier result is there (never overwritten)."""
    png, tif = out_dir / f"{stem}_planetproc.png", out_dir / f"{stem}_planetproc.tif"
    if png.exists() or tif.exists():                      # never overwrite an earlier result
        stamp = time.strftime("%Y%m%d-%H%M")
        png = out_dir / f"{stem}_planetproc-{stamp}_v{__version__}.png"
        tif = png.with_suffix(".tif")
    return png, tif
