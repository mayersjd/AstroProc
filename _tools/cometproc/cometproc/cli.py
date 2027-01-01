"""Command-line entry point (also the contract a GUI wrapper uses).

Commands
  info                      describe this tool as JSON (stages, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  inventory --root DIR      stage 1: sort and grade frames (by the comet), plan calibration
  calibrate --root DIR      stage 2: master bias/dark/flat (astrocore's, shared library masters)
  locate --root DIR         stage 3: comet and stars in every frame; star and comet alignment; JPL Horizons
  stack --root DIR          stage 4: star-aligned stack (comet left out) and comet-aligned stack (stars left out)
  finish --root DIR         stage 5: composite, comet without stars, coma structure, chart, animation
  adjust                    change a finished picture's look, live: JSON requests on stdin, answers on stdout
                            (astrocore.adjust; for AstroProc's Finish tab)
  refinish --run DIR        finish an earlier run's pictures again, in a new run folder, with that run's settings and
                            the changes from --set
  run --root DIR            all stages; --review pauses after the inventory and after locate; --from STAGE resumes

Observing plans (formerly `cometproc plan`) are made by astroplan, next to cometproc in _tools.

Common options
  --root DIR        photo library or one comet folder (only ever read)
  --target DIR      process only this comet folder (repeatable)
  --night DATE      process only this night, YYYY-MM-DD (repeatable)
  --out DIR         results folder for a single night
  --config FILE     JSON settings (see init-config)
  --site LAT,LON    observing site for JPL Horizons (degrees; west negative)
  --designation D   the comet, e.g. "C/2022 E3" (default: from the folder name)
  --set S.K=V       change one setting
  --json            machine-readable events on stdout, one JSON object per line

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments, 3 paused for review (or a gear check), 4 stage failed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from astrocore import clitools, cover, layout, linearfiles, refinish, zips
from astrocore.folders import walk
from astrocore.settings import apply_sets
from .config import DEFAULTS, deepsky_settings, describe_settings, load_config, write_default_config
from .sessions import STAGES, plan_run_folder, resolve_calibration, resolve_stacks, reuse_earlier_stages, \
    run_folders, stage_done

TOOL = "cometproc"
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


LINEAR_FILES = [
    linearfiles.entry(linearfiles.UNTOUCHED, "The comet", ("stacks/comet/linear/stack.fits", "stacks/comet/linear/stack_float32.tif"),
                      "Calibrated, lined up on the comet and stacked with the stars left out",
                      "Cropping, filling the stars' holes, removing the gradient, colour calibration, noise reduction and the stretch", "stacks"),
    linearfiles.entry(linearfiles.UNTOUCHED, "The stars", ("stacks/stars/linear/stack.fits", "stacks/stars/linear/stack_float32.tif"),
                      "Calibrated, lined up on the stars and stacked with the comet left out",
                      "Cropping, removing the gradient, colour calibration, noise reduction and the stretch", "stacks"),
    linearfiles.entry(linearfiles.PREPARED, "Ready to stretch", ("linear/composite_linear_float32.tif", "linear/comet_linear_float32.tif",
                                                                 "linear/stars_linear_float32.tif"),
                      "Cropped, the gradient removed, the colour calibrated and the comet's holes filled and noise reduced. The comet with the "
                      "stars, the comet and the stars, each in a file", "The stretch"),
]


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Comet processing", "category": "comet",
        "description": "Sorts and grades DSLR/mirrorless raw frames of a comet by the comet itself, calibrates them, "
                       "finds the comet and the stars in every frame, and stacks them twice: on the stars (comet "
                       "left out) and on the comet (stars left out). Finishes a composite with sharp stars and a "
                       "sharp comet, the comet without stars, coma/tail structure (Larson-Sekanina, 1/rho, radial), "
                       "a chart with north and the Sun's direction from JPL Horizons, and a motion animation.",
        "input": {"kind": "folder", "contains": "comet folders named by designation (C2020 F3 ..., 12P ...) with "
                                                "camera raw files; calibration library in Cameras"},
        "default_out": "<library>/_processed/<comet folder>/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version>",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["inventory", "locate"],
        "commands": ["info", "init-config"] + STAGES + ["run", "list", "lightcurve", "adjust", "refinish"],
        "interactive": clitools.ADJUST,
        "extra_commands": [{"name": "list", "title": "List comets and nights",
                            "description": "What a run would process: every comet folder and its nights, and "
                                           "which have results already. Pick some with --only.",
                            "root": "required", "outputs": "printed only (nothing is written)"},
                           {"name": "lightcurve", "title": "Light curve across nights",
                            "description": "Each comet's brightness and Afρ over all its processed nights (the "
                                           "newest results of each), and the magnitude law m = H + 5 log Δ + "
                                           "2.5 n log r fitted to them. Also made after a run that finished "
                                           "two or more nights.",
                            "root": "required",
                            "outputs": "<library>/_processed/<comet folder>/lightcurve_processed-<YYYYMMDD-HHMM>"
                                       "_v<version>/ (lightcurve.png, .csv, .json, .txt)"},
                           refinish.COMMAND],
        "choose": {"command": "list", "option": "--only", "title": "Choose comets and nights",
                   "help": "Tick whole comet folders, or single nights."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                       "3": "paused for review", "4": "stage failed"},
        "requires": ["astrocore >= 2.0.0 (next to cometproc in _tools)"],
        "settings": describe_settings(),
        "linear_files": LINEAR_FILES,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Comet image processing pipeline.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path)

    def common(sp):
        sp.add_argument("--root", type=Path, required=True, help="photo library or one comet folder")
        sp.add_argument("--target", type=Path, action="append", default=None, help="only this comet folder")
        sp.add_argument("--night", action="append", default=None, metavar="YYYY-MM-DD",
                        help="only this night, named by the date of its evening (repeatable)")
        sp.add_argument("--only", action="append", default=None, metavar="ID",
                        help="process exactly this: a comet folder name, or FOLDER/YYYY-MM-DD for one of its "
                             "nights (repeatable; see the list command)")
        clitools.add_output_args(sp, "results folder for a single night")
        sp.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site for JPL Horizons")
        clitools.add_site_name_arg(sp)
        sp.add_argument("--designation", default=None, help='the comet, e.g. "C/2022 E3"')
        clitools.add_set_arg(sp, "change one setting (repeatable; the value is JSON, else text)")
        clitools.add_gear_args(sp, "the one matching each night's camera, lens and folder", "carry on when the frames or the measured image scale disagree with the gear setup")
        return sp
    for st, hlp in [("inventory", "stage 1: sort and grade frames, plan calibration"),
                    ("calibrate", "stage 2: build master bias/dark/flat"),
                    ("locate", "stage 3: comet and stars in every frame, alignment, ephemeris"),
                    ("stack", "stage 4: star-aligned and comet-aligned stacks"),
                    ("finish", "stage 5: composite, starless comet, structure, chart, animation")]:
        common(sub.add_parser(st, help=hlp))
    run = common(sub.add_parser("run", help="run all stages"))
    run.add_argument("--review", action="store_true", help="pause after the inventory and after locate")
    run.add_argument("--from", dest="start", choices=STAGES, default=STAGES[0], help="first stage to run")
    clitools.add_no_finish_arg(run, "the two stacks of each night, one lined up on the comet and one on the stars, linear")
    clitools.add_adjust_parser(sub)
    refinish.add_parser(sub)
    clitools.add_list_parser(sub, "list the comet folders and nights a run would process (pick some with --only)",
                             "photo library or one comet folder")
    lc = sub.add_parser("lightcurve", help="each comet's brightness and Afρ across its processed nights")
    lc.add_argument("--root", type=Path, required=True, help="photo library or one comet folder")
    lc.add_argument("--only", action="append", default=None, metavar="FOLDER",
                    help="only this comet folder (repeatable)")
    lc.add_argument("--config", type=Path, default=None, help="JSON settings file")
    clitools.add_set_arg(lc)
    lc.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    lc.add_argument("--overwrite", action="store_true", help="write into the newest light-curve folder")
    return p


def _settings(args, folder_cfg: dict | None = None) -> dict:
    """defaults < --config file < the comet folder's cometproc.json < command-line options."""
    over: dict = {}
    if getattr(args, "workers", None):
        for sec in ("general", "calibrate", "stack"):
            over.setdefault(sec, {})["workers"] = args.workers
    if getattr(args, "review", False):
        over.setdefault("general", {})["review"] = True
    if getattr(args, "site", None):
        parts = [float(v) for v in str(args.site).split(",")]
        if len(parts) < 2:
            raise ValueError("--site needs LAT,LON")
        over.setdefault("site", {}).update(latitude=parts[0], longitude=parts[1])
        if len(parts) > 2:
            over["site"]["elevation_m"] = parts[2]
    if getattr(args, "site_name", None):
        over.setdefault("site", {})["name"] = args.site_name
    if getattr(args, "designation", None):
        over.setdefault("ephemeris", {})["designation"] = args.designation
    apply_sets(over, getattr(args, "sets", None))
    base = load_config(args.config)
    if folder_cfg:
        base = load_config(None, _merge_into(base, folder_cfg))
    return load_config(None, _merge_into(base, over))


def _merge_into(base: dict, extra: dict) -> dict:
    from .config import _merge
    return _merge(base, extra)


FOLDER_CONFIG = "cometproc.json"


def folder_config(target: Path) -> dict | None:
    """Settings kept with the photos: <comet folder>\\cometproc.json (designation, site, clock ...).
    Gear (camera, optics) comes only from the shared gear file; such sections here are ignored."""
    from .config import strip_legacy
    p = Path(target) / FOLDER_CONFIG
    if not zips.is_file(p):
        return None
    with zips.open(p) as fh:
        return strip_legacy(json.loads(fh.read().decode("utf-8")), str(p))


PLAN_MOVED = ("cometproc plan has moved to astroplan (in _tools next to cometproc), which plans comets and every "
              "other kind of target. For example:\n"
              '  astroplan plan --target "C/2023 A3" --site 51.48,-0.01 --root "D:\\Astrophotos"\n'
              "or use AstroProc's Planner tab.")


def _run_stages(mine: list[str], sess, ctx: dict, settings: dict, dsk: dict, rep, library_sets,
                outputs: dict, gear_pauses: list) -> tuple[str, int]:
    """The night's stages in turn, until one pauses for the gear check or fails: (status, worst exit)."""
    from astrocore.sessions import write_session_info
    worst = EXIT_OK
    status = "ok"
    for st in mine:
        try:
            code, res = run_stage(st, sess, ctx, settings, dsk, rep, library_sets)
        except Exception as e:  # noqa: BLE001
            rep.crash(e, f"{st} failed: {type(e).__name__}: {e}")
            code, res = EXIT_FAILED, {}
        if code == EXIT_PAUSED:
            done_st = st
            if res.get("gear_pause_before"):
                done_st = STAGES[STAGES.index(st) - 1]
            else:
                write_session_info(sess, TOOL, __version__, None, [st])
            outputs.setdefault(sess.name, {})[st] = res.get("outputs", res.get("out"))
            gear_pauses.append((sess.name, done_st, res.get("gear_pause") or []))
            status = "paused"
            break
        if code != EXIT_OK:
            worst = max(worst, code)
            status = "failed" if code == EXIT_FAILED else "nothing"
            break
        write_session_info(sess, TOOL, __version__, None, [st])
        outputs.setdefault(sess.name, {})[st] = res.get("outputs", res.get("out"))
    return status, worst


def _extract_videos(root: Path, dsk: dict, settings: dict, rep) -> None:
    """Videos in the comet folders become frames (averaged) under _processed\\<comet>\\_video_frames\\."""
    from astrocore import readers
    from astrocore.sessions import is_target_folder
    gen = settings["general"]
    cands = [root] if is_target_folder(root, dsk["general"]) else []
    for dirpath, dirs, _ in walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(("_", ".")) and d not in gen["calibration_dirs"]]
        cands += [p for p in (Path(dirpath) / d for d in dirs) if is_target_folder(p, dsk["general"])]
    for t in cands:
        if readers.has_video(t):
            readers.extract_videos(t, readers.VIDEO_ROOT, settings, rep)


def _list(root: Path, sessions, rep) -> int:
    """The list command: the comet folders and nights, and which have results."""
    from astrocore.choose import emit_items, session_items
    from .sessions import has_outputs as comet_has, run_folders as comet_runs

    def newest_done(s):
        return next((f.name for f in reversed(comet_runs(s.base))
                     if any(comet_has(f, st) for st in ("stack", "locate", "inventory"))), None)
    rep.run_start(["list"], root, root, [])
    emit_items(rep, session_items(sessions, newest_done), root)
    rep.run_done("ok" if sessions else "nothing", {})
    return EXIT_OK if sessions else EXIT_NOTHING


def _end_of_run(args, rep, root: Path, ctx: dict, gen: dict, settings: dict, base_settings: dict, sessions,
                stages: list[str], todo: list[str], pause_at: str | None, gear_pauses: list, worst: int,
                outputs: dict) -> int:
    """The run's last word: a gear check or a review to pause for (and how to go on); else the
    light curves of the comets finished, and done."""
    if gear_pauses and worst in (EXIT_OK, EXIT_NOTHING):
        return clitools.paused(rep, _gear_pause_note(root, ctx, gen, gear_pauses), outputs)
    if worst == EXIT_OK and pause_at:
        return clitools.paused(rep, _review_pause_note(root, ctx, stages, pause_at), outputs)
    if "finish" in todo and settings["lightcurve"]["enabled"]:
        _auto_lightcurves(args, rep, base_settings, sessions, outputs)
    if ctx.get("no_finish") and worst == EXIT_OK:
        rep.info(clitools.no_finish_note(TOOL, root))
    rep.run_done("ok" if worst == EXIT_OK else ("nothing" if worst == EXIT_NOTHING else "error"), outputs)
    return worst


def _left_out(ctx: dict) -> str:
    return " --no-finish" if ctx.get("no_finish") else ""


def _gear_pause_note(root: Path, ctx: dict, gen: dict, gear_pauses: list) -> str:
    """What the gear checks found, and the command that goes on with this gear anyway."""
    first = min(STAGES.index(st) for _n, st, _m in gear_pauses)
    nxt = STAGES[first + 1]
    cmd = f'{clitools.command(TOOL)} run --root "{root}" --from {nxt}'
    if ctx["gear_setup"] and ctx["gear_setup"] != "auto":
        cmd += f' --gear-setup "{ctx["gear_setup"]}"'
    cmd += " --gear-confirmed" + (" --review" if gen["review"] else "") + _left_out(ctx)
    what = " | ".join(f"{n} (after {st}): " + "; ".join(m) for n, st, m in gear_pauses)
    return (f"Gear check: {what}. To use this gear anyway, continue with: {cmd}  -- or run "
            "again with another gear setup (or fix the setup in AstroProc's Gear tab)")


def _review_pause_note(root: Path, ctx: dict, stages: list[str], pause_at: str) -> str:
    """What to look at at the review point (with the calibration check's warnings after inventory),
    and the command that goes on."""
    nxt = stages[stages.index(pause_at) + 1]
    cmd = f'{clitools.command(TOOL)} run --root "{root}" --from {nxt} --review{_left_out(ctx)}'
    what = {"inventory": "in the details folder, check contact_sheets, manifest.csv (cls) and calibration_plan.csv",
            "locate": "check details/track.jpg (the comet's path against the stars) and track.csv"
            }.get(pause_at, f"check the results of the {pause_at} stage")
    cc = ctx.get("calcheck", {}) if pause_at == "inventory" else {}
    if cc:
        what += (" -- calibration check (calibration_check in summary.json): "
                 + ", ".join(f"{n} {k} warning{'s' if k > 1 else ''}" for n, k in cc.items()))
    return f"{what}; then continue with: {cmd}"


def _auto_lightcurves(args, rep, base_settings: dict, sessions, outputs: dict) -> None:
    """The light curve of each comet whose sessions were finished in this run."""
    finished = {Path(s.base).parent for s in sessions if s.name in outputs and "finish" in outputs[s.name]}
    for cdir in sorted(finished):
        lc = _lightcurve_one(cdir, base_settings, rep, args.overwrite, auto=True)
        if lc and lc.get("status") == "ok":
            outputs.setdefault(f"{cdir.name} light curve", {})["lightcurve"] = lc["outputs"]


def _folder_general(args, target: Path) -> dict | None:
    """The general settings of a comet folder with a settings file of its own (#1591). None without one, and for one that
    can't be read: the night's own check says so (_session_settings)."""
    try:
        fc = folder_config(target)
        return _settings(args, fc)["general"] if fc else None
    except (OSError, ValueError):
        return None


def _comet_sessions(args, root: Path, dsk: dict, cache, rep):
    """The library and its comet sessions, or None after an error has been reported."""
    from astrocore.sessions import resolve_sessions
    try:
        library, sessions, _ = resolve_sessions(root, dsk, cache, getattr(args, "out", None),
                                                getattr(args, "target", None), getattr(args, "night", None),
                                                progress=lambda d, t: rep.progress(d, t, "reading dates"),
                                                warn=rep.warning, only=getattr(args, "only", None),
                                                general_of=lambda t: _folder_general(args, t))
    except ValueError as e:
        rep.error(str(e))
        return None
    finally:
        cache.save()
    return library, sessions


def _pause_point(args, gen: dict, stages: list[str]) -> tuple[str | None, list[str]]:
    """The review point the run stops at (if any) and the stages up to it."""
    pause_at = None
    if args.command == "run" and gen["review"]:
        pause_at = next((st for st in stages[:-1] if st in gen["review_points"]), None)
    todo = stages[:stages.index(pause_at) + 1] if pause_at else stages
    return pause_at, todo


def _library_loader(ctx: dict, library: Path, current: dict, cache, rep):
    """The calibration library's sets, scanned the first time they are needed (with the
    general settings of the session being run then)."""
    def library_sets():
        if ctx["library_sets"] is None:
            from astrocore.calib_library import scan_library
            rep.say("Scanning the calibration library ...")
            ctx["library_sets"], warns = scan_library(library, current["dsk"]["general"], cache,
                                                      progress=lambda d, t: rep.progress(d, t, "calibration library"))
            cache.save()
            zips.say(rep)
            for w in warns:
                rep.warning(w)
            rep.info(f"calibration library: {len(ctx['library_sets'])} sets")
        return ctx["library_sets"]
    return library_sets


def _session_settings(args, sess, settings: dict, dsk: dict, rep) -> tuple[dict, dict, bool]:
    """A night's settings (its folder's settings file over the run's); False after a bad file."""
    try:
        fc = folder_config(sess.target)
        if fc:
            settings = _settings(args, fc)
            dsk = deepsky_settings(settings)
            rep.info(f"{sess.name}: settings from {Path(sess.target) / FOLDER_CONFIG}")
        _warn_ignored(rep)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad {FOLDER_CONFIG} in {sess.target}: {e}")
        return settings, dsk, False
    return settings, dsk, True


def _session_stages(args, sess, todo: list[str], ctx: dict, rep) -> list[str] | None:
    """The stages a night runs (from an earlier one when its results are missing); None when it is done."""
    # resuming (--from X): a night without results of an earlier stage runs that stage first
    mine = list(todo)
    folders = run_folders(sess.base)
    latest = folders[-1] if folders else None
    if ctx["gear_confirmed"] and args.command == "run" and mine[0] != "inventory" and latest is not None \
            and stage_done(latest, todo[-1]):
        rep.info(f"{sess.name}: already done up to {todo[-1]} in {latest.name}; skipped")
        return None
    if mine[0] != "inventory":
        for st in STAGES[:STAGES.index(mine[0])]:
            if latest is None or not stage_done(latest, st):
                mine = STAGES[STAGES.index(st):STAGES.index(todo[-1]) + 1]
                rep.info(f"{sess.name}: no {st} results yet, running from {st}")
                break
    return mine


def _start_session(args, sess, mine: list[str], rep, settings: dict) -> Path:
    """The night's run folder (with the earlier stages it reuses), recorded and announced."""
    from astrocore.sessions import write_session_info
    out, source = plan_run_folder(sess.base, mine, __version__, args.overwrite,
                                  stamp_first=not getattr(sess, "fixed_out", False))
    reused = {}
    if source is not None and out != source and mine[0] != "inventory":
        reused = reuse_earlier_stages(out, source, mine[0])
    sess.out = out
    write_session_info(sess, TOOL, __version__, reused, [],
                       settings=refinish.recorded(settings, DEFAULTS) if "finish" in mine else None)
    rep.session_start(sess.name, sess.target, out, sess.night)
    return out


def _process(args, root: Path, settings: dict, dsk: dict, gen: dict, rep) -> int:
    """Every stage of the run (or the one command) for each comet night."""
    from astrocore.exifcache import ExifCache
    from astrocore.sessions import find_targets, library_root
    lib0 = library_root(root, dsk["general"])
    cache = ExifCache(lib0 / gen["output_dirname"] / "_calibration" / TOOL / "exif_cache.json")
    # videos in comet folders become frames (averaged) under _processed\<comet>\_video_frames\
    from astrocore import readers
    readers.VIDEO_ROOT = lib0 / gen["output_dirname"]
    zips.use(lib0 / gen["output_dirname"], TOOL, root)
    if args.command in ("run", "inventory"):
        _extract_videos(root, dsk, settings, rep)
    found = _comet_sessions(args, root, dsk, cache, rep)
    zips.say(rep)
    if found is None:
        return EXIT_ARGS
    library, sessions = found
    if args.command == "list":
        return _list(root, sessions, rep)
    try:
        stages = clitools.run_stages(args, STAGES)
    except ValueError as e:
        rep.error(str(e))
        return EXIT_ARGS
    rep.run_start(stages, root, library / gen["output_dirname"], [s.as_dict() for s in sessions])
    if not sessions:
        if getattr(args, "night", None) and find_targets(root, dsk["general"]):
            rep.warning(f"the comet folders have no night {', '.join(args.night)} to process")
        else:
            rep.warning(f"no comet folders with raw files found under {root} (folder names starting with a "
                        "designation such as 'C2020 F3 NEOWISE' or '12P Pons-Brooks', or listed in "
                        "general.target_include)")
        rep.run_done("nothing", {})
        return EXIT_NOTHING
    pause_at, todo = _pause_point(args, gen, stages)

    ctx = {"library": library, "library_sets": None, "gear_setup": getattr(args, "gear_setup", "auto"),
           "gear_confirmed": bool(getattr(args, "gear_confirmed", False)),
           "no_finish": bool(getattr(args, "no_finish", False))}
    gear_pauses: list[tuple[str, str, list[str]]] = []     # (session, stage, what disagrees)
    current = {"dsk": dsk}
    library_sets = _library_loader(ctx, library, current, cache, rep)

    worst = EXIT_OK
    outputs: dict = {}
    base_settings, base_dsk = settings, dsk
    for sess in sessions:
        settings, current["dsk"], ok = _session_settings(args, sess, base_settings, base_dsk, rep)
        if not ok:
            worst = max(worst, EXIT_ARGS)
            continue
        mine = _session_stages(args, sess, todo, ctx, rep)
        if mine is None:
            continue
        if not clitools.room_for(rep, sess.name, sess.files):
            worst = EXIT_FAILED
            continue
        out = _start_session(args, sess, mine, rep, settings)
        status, w = _run_stages(mine, sess, ctx, settings, current["dsk"], rep, library_sets, outputs,
                                gear_pauses)
        worst = max(worst, w)
        rep.session_done(status, out)
        if status != "paused" and pause_at is None:
            zips.clear()
    return _end_of_run(args, rep, root, ctx, gen, settings, base_settings, sessions, stages, todo, pause_at,
                       gear_pauses, worst, outputs)


def _refinish(args) -> int:
    """The refinish command: one night's stacks finished again."""
    from astrocore.events import Reporter
    from astrocore.sessions import stamped_folder, write_session_info
    rep = Reporter(TOOL, json_mode=args.json)
    try:
        run = refinish.Earlier(args.run, TOOL)
        if resolve_stacks(run.folder) is None:
            raise ValueError(f"{run.folder.name}: the stacks that it was finished from aren't there any more")
        settings = load_config(None, _merge_into(run.settings, apply_sets({}, refinish.usable(args.sets, STAGES, rep))))
    except (OSError, ValueError) as e:
        rep.error(str(e))
        return EXIT_ARGS
    sess = run.again(stamped_folder(run.base, __version__))
    outputs: dict = {}
    rep.run_start(["finish"], run.folder, run.folder.parent, [sess.as_dict()])
    rep.session_start(sess.name, sess.source, sess.out, sess.date)
    rep.info(f"finishing {run.folder.name} again")
    write_session_info(sess, TOOL, __version__, reuse_earlier_stages(sess.out, run.folder, "finish"), [],
                       settings=refinish.recorded(settings, DEFAULTS))
    status, worst = _run_stages(["finish"], sess, {}, settings, {}, rep, None, outputs, [])
    rep.session_done(status, sess.out)
    rep.run_done({EXIT_OK: "ok", EXIT_NOTHING: "nothing"}.get(worst, "error"), outputs)
    return worst


def main(argv: list[str] | None = None) -> int:
    import sys
    raw = sys.argv[1:] if argv is None else list(argv)
    if raw[:1] == ["plan"]:                       # moved to astroplan: say where it went
        print(PLAN_MOVED, file=sys.stderr)
        return EXIT_ARGS
    args = build_parser().parse_args(argv)
    code = clitools.info_or_init(args, tool_info, write_default_config)
    if code is not None:
        return code

    if args.command == "refinish":
        return _refinish(args)
    if args.command == "adjust":
        from astrocore.adjust import Server

        from .adjust import tool
        return Server(tool(), __version__).run()

    from astrocore.events import Reporter
    rep = Reporter(TOOL, json_mode=args.json)
    settings = clitools.settings_or_error(rep, _settings, args)
    if settings is None:
        return EXIT_ARGS
    dsk = deepsky_settings(settings)
    _warn_ignored(rep)
    root = args.root
    if not clitools.root_or_error(rep, root):
        return EXIT_ARGS
    gen = settings["general"]
    try:
        if args.command == "lightcurve":
            return lightcurve_command(args, root, settings, dsk, rep)
        return _process(args, root, settings, dsk, gen, rep)
    except (Exception, KeyboardInterrupt) as e:  # noqa: BLE001 - what the stages don't catch themselves, as an event too
        return clitools.failed(rep, e, {})


def _lightcurve_one(cdir: Path, settings: dict, rep, overwrite: bool, auto: bool = False) -> dict | None:
    """One comet's light curve as its own session ("<comet> light curve"). auto (after a run): only
    with lightcurve.min_nights nights that have magnitudes."""
    from .lightcurve import build, night_rows
    if auto:
        rows, _ = night_rows(cdir)
        n = sum(1 for r in rows if r["m1"] is not None)
        if n < int(settings["lightcurve"]["min_nights"]):
            return None
    rep.session_start(f"{cdir.name} light curve", cdir, cdir, None)
    try:
        res = build(cdir, settings, __version__, rep, overwrite)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"light curve of {cdir.name} failed: {type(e).__name__}: {e}")
        rep.session_done("failed", cdir)
        return {"status": "failed"}
    if res["status"] != "ok":
        rep.warning(res["message"])
    rep.session_done(res["status"], res.get("out", cdir))
    return res


def lightcurve_command(args, root: Path, settings: dict, dsk: dict, rep) -> int:
    library, only, dirs = _lightcurve_dirs(args, root, settings, dsk)
    rep.run_start(["lightcurve"], root, library / settings["general"]["output_dirname"],
                  [{"name": f"{d.name} light curve", "base": str(d)} for d in dirs])
    if not dirs:
        rep.warning(f"no comet results under {library / settings['general']['output_dirname']}"
                    + (f" for {', '.join(only)}" if only else "") + ": run cometproc on the comet's nights first")
        rep.run_done("nothing", {})
        return EXIT_NOTHING
    outputs, worst = _lightcurves(dirs, settings, rep, args.overwrite)
    status = "ok" if outputs and worst == EXIT_OK else ("error" if worst else "nothing")
    rep.run_done(status, outputs)
    return worst if worst else (EXIT_OK if outputs else EXIT_NOTHING)


def _lightcurve_dirs(args, root: Path, settings: dict, dsk: dict):
    """The library, the comets named (--only, or the target folder the command was run in) and their
    result folders."""
    from astrocore.sessions import is_target_root, library_root
    from .lightcurve import comet_dirs
    library = library_root(root, dsk["general"])
    only = list(args.only or [])
    if is_target_root(root, dsk["general"]) and not only:
        only = [zips.name_of(root)]
    return library, only, comet_dirs(library, settings, only or None)


def _lightcurves(dirs, settings: dict, rep, overwrite: bool):
    """Each comet's light curve: the outputs of those made, and EXIT_FAILED if one failed (else EXIT_OK)."""
    outputs, worst = {}, EXIT_OK
    for d in dirs:
        res = _lightcurve_one(d, settings, rep, overwrite)
        if res and res.get("status") == "ok":
            outputs[f"{d.name} light curve"] = {"lightcurve": res["outputs"]}
        elif res and res.get("status") == "failed":
            worst = EXIT_FAILED
    return outputs, worst


_WARNED: set[str] = set()


def _warn_ignored(rep) -> None:
    """Old gear settings (camera.*, optics.*) found in a settings file: say once that they're ignored."""
    from .config import IGNORED
    clitools.warn_ignored(rep, IGNORED, _WARNED, "settings no longer used: the gear comes only from the shared gear file (AstroProc's Gear "
                    "tab)")


def _gear(sess, ctx: dict, rep) -> dict:
    """The night's gear from the shared gear file, checked against the frames (gearcheck)."""
    from . import gearcheck
    g = gearcheck.prepare(sess.out, sess.target, ctx["gear_setup"], ctx["gear_confirmed"], rep)
    rep.info(f"{sess.name}: {gearcheck.summary(g)}")
    for m in g["mismatches"]:
        rep.warning(f"{sess.name}: gear: {m}" + (" (confirmed)" if ctx["gear_confirmed"] else ""))
    return g


def _track(sess, settings: dict, rep):
    """The comet's heights that night (astrocore.targetheight), from the run's site, else the place the
    frames record, and the camera's clock."""
    from astrocore import targetheight
    from .skygeom import site_and_clock
    first = targetheight.first_light(sess.out)
    site = site_and_clock(settings, str(first), rep, quiet=True)[0] if first is not None else settings["site"]
    return targetheight.of_run(sess.out, sess.object, site, settings["site"].get("clock_offset_s") or 0.0)


def _health(sess, stage: str, dsk: dict, rep, track) -> dict:
    """The session health report (astrocore.health): the night as a timeline, from the inventory's
    numbers per frame, the comet's height and, after locate, the drift and the stars' brightness. Only reports; returns
    its outputs (none when nothing was written)."""
    from astrocore import health
    return health.night(sess.out, "cometproc", stage, rep, sess.name, dsk, track).get("outputs", {})


def _advice(sess, rep, track) -> dict:
    """The capture advice (astrocore.advisor): what to change next time, from locate's numbers
    (sub length against the read noise, dithering, sampling, the comet's motion and height). Only advice;
    returns its outputs (none when nothing was written)."""
    from astrocore import advisor
    return advisor.night(sess.out, "cometproc", rep, sess.name, track).get("outputs", {})


def _history(sess, ctx: dict, settings: dict, rep, track) -> dict:
    """The optics history (astrocore.history): this night's row in the library's
    _processed\\_calibration\\optics_history.csv (after locate, with the measured image scale), and a
    flag when the setup's stars have drifted against its earlier nights. Only reports."""
    from astrocore import history
    return history.night(sess.out, TOOL, __version__, history.processed_dir(ctx["library"], settings), rep,
                         sess.name, sess.object, sess.night, track=track).get("outputs", {})


def _cover(images, *prefer) -> dict:
    """A stage's `cover` output (#212): its main picture (astrocore.cover.pick), or nothing when it made none."""
    c = cover.pick(images, prefer)
    return {"cover": c} if c else {}


def _stage_inventory(sess, ctx, settings, dsk, rep, library_sets) -> tuple[int, dict]:
    """Sort and grade the frames and plan the calibration; pauses when the gear doesn't match the frames."""
    from .inventory import print_summary, run_inventory
    out = sess.out
    rep.stage_start("inventory", total=len(sess.files), text="sorting and grading frames, planning calibration")
    s = run_inventory(sess, out, settings, dsk, library_sets(), reporter=rep)
    if s.get("status") != "ok":
        rep.warning(f"nothing to process: {s.get('status')}")
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    if not rep.json_mode:
        print_summary(s, file=rep.human)
    for w in s["warnings"]:
        rep.emit("message", level="warning", message=w)
    n = sum(f.get("level") == "warning" for f in s.get("calibration_check", []))
    if n:
        ctx.setdefault("calcheck", {})[sess.name] = n
    s["outputs"].update(_health(sess, "inventory", dsk, rep, _track(sess, settings, rep)))
    if not s["counts"].get("light"):
        rep.stage_done({k: s[k] for k in ("counts", "light_groups", "calibration_plan")}, s["outputs"])
        return EXIT_NOTHING, s
    g = _gear(sess, ctx, rep)
    s["outputs"]["gear"] = str(layout.at(out, "gear.json"))
    rep.stage_done({**{k: s[k] for k in ("counts", "light_groups", "calibration_plan")},
                    "gear": {k: g.get(k) for k in ("setup", "how", "focal_mm", "pixel_um",
                                                   "expected_scale_arcsec_px", "mismatches")}}, s["outputs"])
    if g["mismatches"] and not ctx["gear_confirmed"]:
        return EXIT_PAUSED, {**s, "gear_pause": g["mismatches"]}
    return EXIT_OK, s


def _stage_calibrate(sess, ctx, dsk, rep) -> tuple[int, dict]:
    """Build the master calibration frames from the inventory's plan."""
    from astrocore.calibrate import run_calibrate
    out = sess.out
    for name in ("manifest.csv", "calibration_plan.csv", "calibration_sets.json"):
        if not layout.at(out, name).exists():
            rep.error(f"no {name} in {out}; run the inventory first")
            return EXIT_FAILED, {}
    rep.stage_start("calibrate", text="building master calibration frames")
    s = run_calibrate(out, ctx["library"], dsk, reporter=rep)
    rep.stage_done({"masters": s["masters"], "by_kind": s["by_kind"], "reused": s["reused"]}, s["outputs"])
    return EXIT_OK, s


def _locate_gear(out, s, rep):
    """Check the gear's plate scale against the one the frames gave, and each frame's focal length, and save
    the gear. Returns the gear and the scale's mismatch ('' when it matches)."""
    from . import gearcheck
    sky = s.get("sky") or {}
    how = {"plate solve": "the plate solve",
           "comet motion": "the comet's motion and JPL Horizons"}.get(sky.get("orientation_from"), "the frames")
    g = gearcheck.read(out)
    msg = gearcheck.scale_check(g, sky.get("measured_scale_arcsec_px"), how)
    if g.get("scale_pick_note"):
        rep.info("gear: " + g["scale_pick_note"])
    if msg:
        g["mismatches"] = g.get("mismatches", []) + [msg]
    try:
        frame_list = json.loads(layout.at(out, "locate.json").read_text(encoding="utf-8")).get("frame_list") or []
    except (OSError, ValueError):
        frame_list = []
    for m in gearcheck.frame_focal(out, g, frame_list, rep):
        rep.warning("gear: " + m)
    gearcheck.write(out, g)
    return g, msg


def _stage_locate(sess, ctx, settings, dsk, rep) -> tuple[int, dict]:
    """Find the comet and the stars and align the frames; pauses when the gear doesn't match the frames."""
    from .locate import run_locate
    out = sess.out
    cal = resolve_calibration(out)
    if cal is None:
        rep.error(f"no calibration for {out}; run the calibrate stage first")
        return EXIT_FAILED, {}
    g = _gear(sess, ctx, rep)
    if g["mismatches"] and not ctx["gear_confirmed"]:      # before locate (resumed with --from)
        return EXIT_PAUSED, {"gear_pause": g["mismatches"], "gear_pause_before": True,
                             "outputs": {"gear": str(layout.at(out, "gear.json"))}}
    rep.stage_start("locate", text="finding the comet and the stars, aligning")
    s = run_locate(out, cal, settings, rep, sess, ctx["library"])
    if s.get("status") != "ok":
        for n in s.get("notes", []):
            rep.info(n)
        rep.warning(f"nothing to stack: {s.get('status')}")
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    for n in s["notes"]:
        rep.info(n)
    from . import gearcheck
    g, msg = _locate_gear(out, s, rep)
    from astrocore import advisor
    from astrocore.sessions import write_session_info
    track = _track(sess, settings, rep)
    s["outputs"].update(_health(sess, "locate", dsk, rep, track))
    s["outputs"].update(_advice(sess, rep, track))
    s["outputs"].update(_history(sess, ctx, settings, rep, track))
    write_session_info(sess, TOOL, __version__, target_altitude=advisor.session_heights(out, track))
    rep.stage_done({**{k: s[k] for k in ("frames", "by_method", "star_stack", "motion", "sky", "comet")},
                    "gear": {k: g.get(k) for k in ("setup", "how", "expected_scale_arcsec_px",
                                                   "measured_scale_arcsec_px", "implied_focal_mm", "scale_off",
                                                   "frame_focal", "scale_pick")}},
                   {**s["outputs"], "gear": str(layout.at(out, "gear.json")),
                    **({"focal_lengths": str(layout.at(out, gearcheck.FOCAL_CSV))} if g.get("frame_focal") else {}),
                    "images": [s["outputs"]["track_image"]] if s["outputs"]["track_image"] else []})
    if msg:
        rep.warning("gear: " + msg)
        if not ctx["gear_confirmed"]:
            return EXIT_PAUSED, {**s, "gear_pause": [msg]}
    return EXIT_OK, s


def _stage_stack(sess, settings, rep) -> tuple[int, dict]:
    """The star-aligned and comet-aligned stacks."""
    from .stack import run_stack
    out = sess.out
    cal = resolve_calibration(out)
    if cal is None or not layout.at(out, "locate.json").exists():
        rep.error(f"no calibration or locate.json in {out}; run the earlier stages first")
        return EXIT_FAILED, {}
    rep.stage_start("stack", text="star-aligned and comet-aligned stacks")
    s = run_stack(out, cal, settings, rep, sess.object)
    if s.get("status") != "ok":
        rep.stage_done(s, {})
        return EXIT_NOTHING, s
    rep.stage_done({"frames": s["frames"], "star_stack": s["star_stack"], "animation": s["animation"]},
                   {"stacks": str(out / "stacks"), "images": s["images"],
                    **_cover(s["images"], "preview")})
    return EXIT_OK, s


def _stage_finish(sess, settings, rep) -> tuple[int, dict]:
    """The finished pictures: composite, comet without stars, structure, chart and animation."""
    from .finish import run_finish
    out = sess.out
    sd = resolve_stacks(out)
    if sd is None or not layout.at(out, "locate.json").exists():
        rep.error(f"no stacks for {out}; run the stack stage first")
        return EXIT_FAILED, {}
    rep.stage_start("finish", text="composite, comet without stars, structure, chart, animation")
    s = run_finish(out, sd, settings, rep, sess.object)
    for n in s["notes"]:
        rep.info(n)
    rep.stage_done({"crop": s["crop"], "notes": s["notes"]},
                   {"finished": s["out"], "images": s["images"],
                    **({"diagnosis": s["diagnosis"]} if s.get("diagnosis") else {}),
                    **_cover(s["images"], "composite", "comet")})
    if not rep.json_mode:
        print(f"\nFinished pictures: {s['out']}", file=rep.human)
    return EXIT_OK, s


def run_stage(st: str, sess, ctx: dict, settings: dict, dsk: dict, rep, library_sets) -> tuple[int, dict]:
    if st == "inventory":
        return _stage_inventory(sess, ctx, settings, dsk, rep, library_sets)
    if st == "calibrate":
        return _stage_calibrate(sess, ctx, dsk, rep)
    if st == "locate":
        return _stage_locate(sess, ctx, settings, dsk, rep)
    if st == "stack":
        return _stage_stack(sess, settings, rep)
    if st == "finish":
        return _stage_finish(sess, settings, rep)
    raise ValueError(st)
