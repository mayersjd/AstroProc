r"""Command-line entry point (also the contract AstroProc uses; see astro-pipeline-interface.md).

Commands
  info                      describe this tool as JSON (stages, review points, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  scan --root DIR           stage 1: catalogue the Sun captures -> _processed\Sun\catalog.csv / catalog.json
  process --root DIR        stage 2: calibrate, stack, sharpen and finish each capture, then the mosaics
  run --root DIR            both stages; --review pauses after the scan; --from STAGE resumes
  list --root DIR           what a run would process (pick some with --only)
  file FILE [FILE ...]      one capture (or several images as one burst), outside the library layout

Gear (pixel size, focal length, Barlows/reducers, mirroring, filters) comes only from the shared gear
file (AstroProc's Gear tab): --gear-setup NAME, or auto. When a capture disagrees with it (its camera,
or the Sun's measured disc against the setup's image scale) the run pauses (exit 3); --gear-confirmed
carries on. Frames taken during a solar eclipse are left to eclipseproc (general.eclipse_frames).

Results never overwrite earlier ones: every run writes new folders,
<capture>_processed-<YYYYMMDD-HHMM>_v<version> (the first run too); --skip-done leaves out captures
that already have a result; --overwrite writes into the newest folder.

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.

The commands that need astrocore (list, scan, process, run, file) are astrocore's
(astrocore.lucky.disccli, shared with lunarproc), and so are the parser and the
settings from the arguments (astrocore.lucky.discargs, standard library only, so `info` runs without
numpy or OpenCV). What is solarproc's own is here: `info` and the finishing options.
"""
import argparse
import sys

from astrocore.lucky import discargs as _D
from astrocore.lucky.discargs import EXIT_ARGS, EXIT_FAILED, EXIT_NOTHING, EXIT_OK, EXIT_PAUSED, STAGES  # noqa: F401

from . import __version__
from .config import describe_settings, load_config, write_default_config
from .events import TOOL, Reporter

TEACH_LIGHTS = ("white-light", "h-alpha", "ca-k")     # teach.LIGHTS (teach.py needs astrocore)


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Solar processing (white light)",
        "category": "solar",
        "description": "Lucky imaging for the Sun in white light: finds every Sun capture in the library "
                       "(planetary-camera SER/AVI, DSLR or mirrorless video, still bursts of JPEG/TIFF/PNG, camera "
                       "raw or FITS, single raws), applies darks and flats, stacks the whole disc or a close-up "
                       "(registered on its granulation), sharpens by the blur measured at the limb as far as the "
                       "noise allows, measures the limb darkening (and optionally flattens it), brings out "
                       "sunspots, faculae and granulation, and turns the picture to the Sun's north (from the P "
                       "angle) when the camera's angle or the disc's drift says where north is. Close-ups taken "
                       "one after another are assembled into a full-disc mosaic. Frames taken during a solar "
                       "eclipse are left to eclipseproc. The gear comes from the shared gear file and is checked "
                       "against each capture (camera, and the disc's size against the setup's image scale).",
        "requires": ["astrocore >= 1.27.0 (next to solarproc in _tools)"],
        "input": {"kind": "folder",
                  "contains": "folders named Sun or Solar holding SER/AVI/MP4/MOV videos, or bursts of JPEG/TIFF/"
                              "PNG, camera raw (CR2, CR3, NEF, ARW ...) or FITS files, or such files named Sun or Solar in "
                              "any folder; darks, bias and flats in "
                              "folders named so (or Cameras\\), or marked by SharpCap's frame type or IMAGETYP"},
        "default_out": "<library>/_processed/Sun/<date>/<capture>_processed-<YYYYMMDD-HHMM>_v<version> "
                       "(catalog.csv and catalog.json in <library>/_processed/Sun)",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --skip-done "
                     "leaves out captures that already have a result; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["scan"],
        "commands": ["info", "init-config", "scan", "process", "run", "list", "file", "fit"],
        "extra_commands": [
            {"name": "list", "title": "List captures",
             "description": "What a run would process: every folder, capture and mosaic, and which have results "
                            "already. Pick some with --only.", "root": "required",
             "outputs": "printed only (nothing is written)"},
            {"name": "file", "title": "Process one capture file",
             "description": "One capture (or several images as one burst), anywhere.", "root": "none",
             "outputs": "solarproc_<name>_processed-<date-time>_v<version> next to the file"},
            {"name": "fit", "title": "Learn a look from a hand-made result",
             "description": "Measures a stack (stack_linear.tif from a run) and the picture made from it by hand, "
                            "and writes a reference file; set finish.reference to it and captures of that kind "
                            "of light are finished to look like it. Run it again with another pair to add it.",
             "root": "none", "outputs": "solarproc_reference.json next to the result (or --out)"}],
        "choose": {"command": "list", "option": "--only", "title": "Choose captures",
                   "help": "Tick folders, single captures or mosaics."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "capture_done", "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments", "3": "paused for review",
                       "4": "stage failed"},
        "settings": describe_settings(),
    }


# --------------------------------------------------------------------------- arguments
def _finishing(sp):
    sp.add_argument("--orientation", choices=["solar", "celestial", "as-shot"],
                    help="solar (the Sun's north up; default), celestial (north up, east left) or as-shot")
    sp.add_argument("--flatten-limb", type=float, metavar="X",
                    help="limb darkening divided out, 0 (as it looks; default) to 1 (an evenly lit disc)")
    sp.add_argument("--colour", choices=["neutral", "solar", "as-shot"],
                    help="neutral grey (default), a warm solar tint, or the camera's colour")


CLI = _D.DiscCli(
    tool=TOOL, version=__version__, body="Sun", description="Automated solar (white light) image processing.",
    set_example="finish.flatten_limb=0.7",
    only_help=("process exactly this: a folder (Sun/2026-05-01), a capture (Sun/2026-05-01/sun_0930) or a "
               "mosaic (Sun/2026-05-01/mosaic_0930-0945, with its panels); a capture named here is "
               "processed even if catalog.csv says process = no (repeatable; see the list command)"),
    list_help="list the folders, captures and mosaics a run would process (pick some with --only)",
    finishing=_finishing,
    finishing_settings=[         # (argument, section, key, a number?)
        ("orientation", "finish", "orientation", False),
        ("flatten_limb", "finish", "flatten_limb", True),
        ("colour", "finish", "colour", False),
    ],
)


def build_parser():
    p = _D.build_parser(CLI)
    sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    fi = sub.add_parser("fit", help="learn a look from a stack and the picture made from it by hand",
                        description="Measures one pair: a stack (stack_linear.tif from a run, or another "
                                    "unsharpened stack) and the hand-made picture of it (same scale and "
                                    "orientation, not turned to north; a crop is fine). Writes a reference file, "
                                    "or adds the pair to it when it exists. Use it with "
                                    "--set finish.reference=FILE (or in a settings file).")
    fi.add_argument("stack", metavar="STACK", help="the stack (TIF/PNG/FITS)")
    fi.add_argument("result", metavar="RESULT", help="the picture made from that stack by hand")
    fi.add_argument("--light", choices=list(TEACH_LIGHTS), default="white-light",
                    help="the kind of light the pair is (a reference holds settings for each; default white-light)")
    fi.add_argument("--noise", metavar="FILE",
                    help="the stack's noise (default: noise_linear.tif next to the stack, when there is one)")
    fi.add_argument("--out", metavar="FILE",
                    help="the reference file (default: solarproc_reference.json next to the result)")
    fi.add_argument("--name", metavar="TEXT", help="what the reference is (telescope, camera, who made it)")
    fi.add_argument("--config", metavar="FILE", help="JSON settings file")
    fi.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    fi.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")
    return p


# --------------------------------------------------------------------------- commands
def _tool_spec():
    from .pipeline import TOOL_SPEC
    return TOOL_SPEC


def main(argv: list[str] | None = None) -> int:
    from . import need_astrocore
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["fit"]:
        return _cmd_fit(build_parser().parse_args(argv))
    if argv[:1] in (["-h"], ["--help"]):
        build_parser().parse_args(argv)          # the help, with fit (it exits)
    return _D.main(CLI, argv, tool_info=tool_info, load_config=load_config,
                   write_default_config=write_default_config, reporter=Reporter,
                   need_astrocore=need_astrocore, tool_spec=_tool_spec)


def _fit_error(rep, message: str) -> int:
    rep.error(message)
    rep.run_done("error", {})
    return EXIT_ARGS


def _cmd_fit(args) -> int:
    """solarproc fit STACK RESULT: one pair measured and added to a reference file (teach.py)."""
    from pathlib import Path

    from . import need_astrocore
    rep = Reporter(TOOL, json_mode=args.json)
    try:
        need_astrocore()
        from astrocore.settings import apply_sets
        cfg = load_config(args.config, apply_sets({}, args.sets))
    except (ImportError, OSError, ValueError) as e:
        return _fit_error(rep, f"bad arguments or config: {e}")
    from . import teach
    stack, result = Path(args.stack), Path(args.result)
    noise = Path(args.noise) if args.noise else stack.parent / "noise_linear.tif"
    for f in (stack, result) + ((noise,) if args.noise else ()):
        if not f.is_file():
            return _fit_error(rep, f"file not found: {f}")
    out = Path(args.out) if args.out else result.parent / "solarproc_reference.json"
    pairs, name = [], args.name
    if out.is_file():
        try:
            pairs, old_name = teach.earlier_pairs(out, stack, result, args.light)
        except ValueError as e:
            return _fit_error(rep, str(e))
        name = name or old_name
    rep.run_start(["fit"], result.parent, out.parent, [])
    rep.stage_start("fit", total=None, text=f"{stack.name} -> {result.name}")
    fc = dict(cfg["finish"], reference="")
    try:
        pair = teach.fit_pair(stack, result, fc, args.light, noise if noise.is_file() else None, rep.info)
    except ValueError as e:
        return _fit_error(rep, str(e))
    pairs.append(pair)
    ref = teach.combine(pairs, name or "the Sun by hand", __version__)
    teach.save(ref, out)
    if pair["at_limit"]:
        rep.warning("the fit ran into its limit for these settings. The hand-made picture may have been made in "
                    "a way solarproc's finish cannot follow (strong curves, heavy denoise)", items=pair["at_limit"])
    if pair["difference"] > 0.5:
        rep.warning(f"the best fit still differs from the hand-made picture by {pair['difference']:.0%} of its "
                    "contrast: check that it is this stack's result, at the same scale and orientation")
    got = ref["lights"][args.light]
    rep.info(f"wrote {out} ({len(pairs)} pair{'s' if len(pairs) != 1 else ''}); {args.light}: "
             + ", ".join(f"{k} {v:g}" for k, v in got["params"].items()) + f", colour {got['colour']}")
    rep.info(f"use it with: --set finish.reference=\"{out}\"   (or \"reference\" under \"finish\" in a settings file)")
    rep.stage_done({"pairs": len(pairs), "light": args.light, "params": got["params"], "colour": got["colour"],
                    "difference": pair["difference"], "difference_unfitted": pair["difference_unfitted"]},
                   {"reference": str(out)})
    rep.run_done("ok", {"reference": str(out)})
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
