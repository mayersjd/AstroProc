"""Command-line pieces the frame tools share (deepskyproc, cometproc, eclipseproc; the `info` and
`init-config` commands for planetproc and astroplan too).

Standard library only: `info` and `--help` must not load numpy or OpenCV.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import zips

EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def command(tool: str) -> str:
    """How to run `tool` again, for a resume command the user can paste: the Python running now, then
    `-m tool`. The one-click setup doesn't install a `tool` command into a tool's .venv, so the bare name
    wouldn't run. The path is relative to the current folder when it is inside it (`.venv\\Scripts\\python.exe`
    from the tool's folder, as the READMEs run the tools), else absolute, and quoted when it has a space."""
    exe = sys.executable
    if not exe:                                           # an embedded Python that doesn't know its own path
        return f"python -m {tool}"
    try:
        rel = os.path.relpath(exe)
        if not rel.startswith(os.pardir):
            exe = rel if os.sep in rel or (os.altsep and os.altsep in rel) else os.curdir + os.sep + rel
    except ValueError:                                    # another drive on Windows
        pass
    if " " in exe:
        exe = f'"{exe}"'
    return f"{exe} -m {tool}"


# --------------------------------------------------------------------------- the parser
def add_output_args(sp, out_help: str, metavars: bool = False) -> None:
    """--out, --config, --workers, --json and --overwrite. metavars: name the values (DIR, FILE, N)."""
    m = (lambda v: {"metavar": v}) if metavars else (lambda v: {})
    sp.add_argument("--out", type=Path, default=None, **m("DIR"), help=out_help)
    sp.add_argument("--config", type=Path, default=None, **m("FILE"), help="JSON settings file")
    sp.add_argument("--workers", type=int, default=None, **m("N"), help="parallel processes")
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    sp.add_argument("--overwrite", action="store_true",
                    help="write into the newest existing output folder instead of creating a new one")


def add_set_arg(sp, help: str = "change one setting (repeatable)") -> None:
    sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE", help=help)


def add_gear_args(sp, auto_help: str, confirmed_help: str) -> None:
    """--gear-setup (`auto_help` says what auto matches) and --gear-confirmed."""
    sp.add_argument("--gear-setup", default="auto", metavar="SETUP",
                    help="the gear setup from the shared gear file (AstroProc's Gear tab); auto = " + auto_help)
    sp.add_argument("--gear-confirmed", action="store_true", help=confirmed_help)


def add_site_name_arg(sp) -> None:
    sp.add_argument("--site-name", default=None, metavar="NAME",
                    help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one")


def add_no_finish_arg(run, leaves: str) -> None:
    """run --no-finish: every stage but the finish. leaves: what the run then ends with, for the help."""
    run.add_argument("--no-finish", action="store_true",
                     help=f"leave out the finish stage, to finish the picture yourself: the run ends with {leaves}")


def run_stages(args, stages: list[str]) -> list[str]:
    """The stages that this command runs: one, or the run's from --from on, without the finish on --no-finish. ValueError when none is left."""
    if args.command != "run":
        return [args.command]
    left = [st for st in stages[stages.index(args.start):] if not (args.no_finish and st == "finish")]
    if not left:
        raise ValueError("--from finish with --no-finish leaves nothing to run")
    return left


def no_finish_note(tool: str, root) -> str:
    """What a run that left out its finish says at its end."""
    return (f"The finish was left out, as asked: the linear pictures are yours to finish. To let {tool} finish them after all, run: "
            f'{command(tool)} run --root "{root}" --from finish')


def add_preset_arg(sp) -> None:
    sp.add_argument("--preset", dest="presets", action="append", default=[], metavar="NAME",
                    help="apply a named finish preset (repeatable; a later one wins; see the preset command)")


def add_preset_parser(sub):
    """The preset command: one of --list, --show, --save, --delete, --export, --import. Options, not
    sub-commands, so AstroProc's Run tab shows each as a field (and none clashes with the flags it fills
    in itself, such as --from and --set)."""
    pr = sub.add_parser("preset", help="named finish presets: list, show, save, delete, export, import")
    act = pr.add_mutually_exclusive_group(required=True)
    act.add_argument("--list", action="store_true", help="list the presets, built-in and saved")
    act.add_argument("--show", metavar="NAME", help="show one preset's options")
    act.add_argument("--save", metavar="NAME",
                     help="save a preset under this name, from --run and/or --option")
    act.add_argument("--delete", metavar="NAME", help="delete a saved preset")
    act.add_argument("--export", metavar="NAME", help="write a preset to the file --to names, to pass on")
    act.add_argument("--import", dest="import_file", metavar="FILE", help="add the preset in this file")
    pr.add_argument("--run", metavar="PATH", default=None,
                    help="save: a finished run's report.json, or a folder holding one (the newest is used)")
    pr.add_argument("--option", dest="options", action="append", default=[], metavar="finish.KEY=VALUE",
                    help="save: one option of the preset (repeatable; with --run, changes the run's)")
    pr.add_argument("--to", metavar="FILE", default=None, help="export: the file to write")
    pr.add_argument("--name", dest="new_name", default=None, help="import: keep it under this name")
    pr.add_argument("--replace", action="store_true", help="save, import: replace a saved preset of that name")
    pr.add_argument("--presets-file", dest="store", metavar="FILE", default=None,
                    help="the presets file (default: astro_presets.json in the tools folder, or ASTRO_PRESETS)")
    pr.add_argument("--json", action="store_true", help="JSON-lines events on stdout (a presets event)")
    return pr


def _save_result(P, args, tool: str, finish_defaults: dict, choices: dict) -> tuple[list[dict], str]:
    """--save: a preset from a finished run's report and/or finish.KEY=VALUE options."""
    from .settings import apply_sets
    finish, source = {}, None
    if args.run:
        finish, rp = P.from_report(args.run)
        source = str(rp)
    over = apply_sets({}, args.options)
    if set(over) - {"finish"}:
        raise ValueError("a preset holds only finish options (--option finish.KEY=VALUE)")
    finish.update(over.get("finish", {}))
    if not finish:
        raise ValueError("--save needs --run (a finished run) or --option finish.KEY=VALUE")
    p = P.save(tool, args.save, finish, finish_defaults, choices, args.store, args.replace, source)
    return [p], "saved " + P.describe(p)


def _delete_result(P, args, tool: str) -> tuple[list[dict], str]:
    if not P.delete(tool, args.delete, args.store):
        raise ValueError(f"no saved preset named {args.delete!r} (built-in presets can't be deleted)")
    return [], f"deleted {args.delete}"


def _export_result(P, args, tool: str, choices: dict) -> tuple[list[dict], str]:
    if not args.to:
        raise ValueError("--export needs --to FILE")
    p = P.get(tool, args.export, choices, args.store)
    f = P.export(p, args.to)
    return [p], f"wrote {p['name']} to {f}"


def _preset_result(P, args, tool: str, finish_defaults: dict, choices: dict) -> tuple[list[dict], str]:
    """What the preset command did: the presets it touched and the text to print."""
    store = args.store
    if args.list:
        allp = list(P.every(tool, choices, store).values())
        return allp, "\n".join(P.describe(p) for p in allp)
    if args.show:
        p = P.get(tool, args.show, choices, store)
        return [p], P.describe(p)
    if args.save:
        return _save_result(P, args, tool, finish_defaults, choices)
    if args.delete:
        return _delete_result(P, args, tool)
    if args.export:
        return _export_result(P, args, tool, choices)
    p = P.read_export(args.import_file, tool)
    p = P.save(tool, args.new_name or p["name"], p["finish"], finish_defaults, choices, store,
               args.replace, str(args.import_file))
    return [p], "imported " + P.describe(p)


def preset_command(args, tool: str, finish_defaults: dict, choices: dict) -> int:
    """Run the preset command. Human mode prints the result on stdout; --json gives a presets event
    with the presets it touched and a run_done."""
    from . import presets as P
    from .events import Reporter
    rep = Reporter(tool, json_mode=args.json)

    def done(items: list[dict], text: str) -> int:
        if args.json:
            rep.emit("presets", items=items)
            rep.info(text.splitlines()[0] if text else "no presets")
            rep.run_done("ok", {})
        else:
            print(text)
        return EXIT_OK
    try:
        return done(*_preset_result(P, args, tool, finish_defaults, choices))
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"preset: {e}")
        if args.json:
            rep.run_done("error", {})
        return EXIT_ARGS


def add_list_parser(sub, help: str, root_help: str, metavars: bool = False):
    """The list command: --root, --config, --set and --json."""
    m = (lambda v: {"metavar": v}) if metavars else (lambda v: {})
    ls = sub.add_parser("list", help=help)
    ls.add_argument("--root", type=Path, required=True, **m("DIR"), help=root_help)
    ls.add_argument("--config", type=Path, default=None, **m("FILE"), help="JSON settings file")
    add_set_arg(ls)
    ls.add_argument("--json", action="store_true", help="JSON-lines events on stdout (an items event)")
    return ls


# --------------------------------------------------------------------------- running
def add_adjust_parser(sub) -> None:
    """The live `adjust` command (astrocore.adjust): JSON requests on stdin, answers on stdout."""
    p = sub.add_parser("adjust", help="change a finished picture's look, live: JSON requests on stdin (for AstroProc's "
                                      "Finish tab)")
    p.add_argument("--root", type=Path, default=None, help="photo library (not needed: each request names its folder)")
    p.add_argument("--config", type=Path, default=None, help="JSON settings file (not used: each picture keeps its own)")


# what `info` says about it
ADJUST = {"command": "adjust", "protocol": "adjust/1", "title": "Adjust"}


def info_or_init(args, tool_info, write_default_config) -> int | None:
    """The `info` and `init-config` commands; None for any other."""
    if args.command == "info":
        print(json.dumps(tool_info(), indent=2))
        return EXIT_OK
    if args.command == "init-config":
        write_default_config(args.file)
        print(f"Wrote default settings to {args.file}")
        return EXIT_OK
    return None


def settings_or_error(rep, load, *a):
    """load(*a), or None after reporting "bad config: ..." (an unreadable or wrong settings file)."""
    try:
        return load(*a)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad config: {e}")
        return None


def root_or_error(rep, root: Path) -> bool:
    """Whether --root is a folder, or a zip, which counts as one (zips)."""
    if not zips.is_dir(root):
        rep.error(f"folder not found: {root}")
        return False
    return True


def warn_ignored(rep, ignored, warned: set, message: str) -> list[str]:
    """Old settings found in a settings file (`ignored`): say `message` once per run, listing those
    not said before (`warned` remembers them). Returns the new ones."""
    new = [k for k in ignored if k not in warned]
    if new:
        warned.update(new)
        rep.warning(message, items=new)
    return new


def room_for(rep, name: str, files) -> bool:
    """Whether a target's photos that are in zip files can be unpacked; when there is no room, the error is said."""
    try:
        zips.check_room(files)
    except zips.NoRoom as e:
        rep.error(f"{name}: {e.strerror}")
        return False
    return True


def paused(rep, message: str, outputs: dict, shown: dict | None = None) -> int:
    """The run stops for a review or a gear check: say what to do, and how to go on (with `shown`,
    the outputs to look at, else all of them). Photos unpacked from zip files stay for the run that goes on."""
    zips.keep()
    rep.review_needed(message, outputs if shown is None else shown)
    rep.run_done("paused", outputs)
    return EXIT_PAUSED


def failed(rep, e: BaseException, outputs: dict) -> int:
    """Any failure as an error event with its stack trace, saved as crash.txt in the session's run
    folder (Reporter.crash); the readable output prints the trace. Ctrl+C is told as what it is."""
    if isinstance(e, KeyboardInterrupt):
        rep.error("cancelled")
    else:
        rep.crash(e)
    rep.run_done("error", outputs)
    return EXIT_FAILED
