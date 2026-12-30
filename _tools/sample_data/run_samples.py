#!/usr/bin/env python3
"""Run the tools on the sample library. What the chosen tools use is made first if it isn't there
(make_sample_data.py; the library isn't kept in the repository, #336). Your own gear and site files are NOT used: the run takes sample_gear.json and
sample_site.json from this folder, so it behaves the same on every computer.

    python sample_data/run_samples.py                    # every tool
    python sample_data/run_samples.py --only eclipseproc,cometproc
    python sample_data/run_samples.py --library D:\\Sample\\synthetic-sample
    python sample_data/run_samples.py --compare          # after an update: run, then show what moved
    python sample_data/run_samples.py --compare-only     # what moved between the last two runs
    python sample_data/run_samples.py --real             # the sets of real photos instead (#1540)
    python sample_data/run_samples.py --real jupiter-1   # one of them
    python sample_data/run_samples.py --real --from D:\\sets   # from zip files here, such as dev/real_samples.py made

--real runs each set's tool on the real sample photos that AstroProc's Try the sample offers (real_samples.json). A set is
downloaded the first time, checked, and kept in <this folder>\\real, with its results.

--compare runs the samples and compares each new run with the last run of the same data from before
it (astrocore.runcompare): the pictures whose pixels moved, the numbers in the reports and tables
that moved, and the files that are new or gone. The list is printed and written to
<library>\\_processed\\sample_changes.md (and .json). Run the samples once before you update, and
once with --compare after, to see what the update changed on known data before it meets your own.

Each tool runs with its own .venv if it has one (after the one-click setup), else with this Python,
which then needs every tool's requirements. Results go to <library>\\_processed\\<object>\\<date>...
in a new, stamped folder each time; nothing is overwritten. astroplan's plans go to
<library>\\_processed\\_plans: the watch list in sample_astroplan.json for the nights from
10 January 2026, the eclipses of 2026, and a shooting plan for the sample eclipse.

cometproc and astroplan ask JPL Horizons (internet) for the comet's and the planets' positions the
first time; the answers are kept in <library>\\_processed\\_calibration.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ECLIPSE_SITE = "Hallgrimskirkja, Reykjavik (the sample eclipse)"   # use the saved time zone too
TOOLS = ["deepskyproc", "planetproc", "solarproc", "lunarproc", "eclipseproc", "cometproc", "astroplan"]


def commands(tool: str, lib: Path) -> list[list[str]]:
    """The command lines (after `python -m <tool>`) a tool runs on the sample library."""
    if tool != "astroplan":
        return [["run", "--root", str(lib)]]
    cfg = ["--root", str(lib), "--config", str(HERE / "sample_astroplan.json")]
    return [["run", "--start", "2026-01-10", *cfg],                       # the watch list
            ["eclipses", "--start", "2026-01-01", "--months", "12", *cfg],
            ["shoot", "--date", "2026-08-12", "--site-name", ECLIPSE_SITE,
             "--gear", "Sample eclipse", *cfg]]                            # a plan for the sample eclipse


def python_for(tool: str) -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = ROOT / tool / rel
        if p.is_file():
            return str(p)
    return sys.executable


def sample_env() -> dict:
    """The tools' environment for a sample run: the sample's own gear and site files, from this folder, wherever
    the library is (--library may be a copy elsewhere)."""
    return dict(os.environ, ASTRO_GEAR=str(HERE / "sample_gear.json"), ASTRO_SITE=str(HERE / "sample_site.json"),
                PYTHONUTF8="1")


def make_library(lib: Path, tools: list[str]) -> int:
    """Make the targets these tools' sample runs use in `lib`, if they aren't made yet (#336): with deepskyproc's
    Python (after the one-click setup), which has what make_sample_data.py needs. Its exit code."""
    return subprocess.call([python_for("deepskyproc"), str(HERE / "make_sample_data.py"), "--out", str(lib),
                            "--for", ",".join(tools), "--if-missing"], cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"))


def library_folder() -> Path:
    """The sample library's folder. One made before its name said that it is synthetic (`library`) gets the new
    name (#1282), so that --compare still finds the runs from before an update."""
    new, old = HERE / "synthetic-sample", HERE / "library"
    if not new.exists() and (old / ".sample.json").is_file():
        try:
            old.rename(new)
        except OSError:             # open in another program: a new one is made, and the old one stays
            pass
    return new


def _runcompare():
    sys.path.insert(0, str(ROOT / "astrocore"))
    from astrocore import __version__, runcompare
    return runcompare, __version__


def _can_read_pictures() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def report_changes(lib: Path, before=None) -> int:
    """Compare the sample runs (see --compare), print the list and write sample_changes.md/.json.
    Returns how many runs have outputs that moved. Reading the pictures needs numpy and OpenCV: when
    this Python has neither, the comparison runs in deepskyproc's own Python (after the one-click setup)."""
    import json
    if not _can_read_pictures() and python_for("deepskyproc") != sys.executable:
        cmd = [python_for("deepskyproc"), str(Path(__file__).resolve()), "--library", str(lib), "--compare-only"]
        if before is not None:
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
                json.dump(sorted(str(p) for p in before), f)
            cmd += ["--before", f.name]
        try:
            return subprocess.call(cmd, cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"))
        finally:
            if before is not None:
                Path(f.name).unlink(missing_ok=True)
    rc, core = _runcompare()
    processed = lib / "_processed"
    results = rc.compare_all(processed, before)
    out_json = processed / "sample_changes.json"
    versions = {"astrocore": core}
    try:
        prev = json.loads(out_json.read_text(encoding="utf-8")).get("versions", {})
        if prev.get("astrocore") and prev["astrocore"] != core:
            versions["_before"] = f"astrocore {prev['astrocore']}"
    except (OSError, ValueError):
        pass
    text = rc.markdown(results, processed, versions)
    processed.mkdir(parents=True, exist_ok=True)
    (processed / "sample_changes.md").write_text(text, encoding="utf-8")
    out_json.write_text(json.dumps({"versions": {"astrocore": core}, "runs": results}, indent=2, default=str),
                        encoding="utf-8")
    print("\n" + text)
    print(f"Written to {processed / 'sample_changes.md'}")
    return rc.moved(results)


class _Here:
    """Stands in for the download: the zip files of a folder on this computer, checked like downloaded ones."""
    def __init__(self, folder: Path):
        self.folder = folder

    def open(self, req, timeout=None):
        return open(self.folder / req.full_url.rsplit("/", 1)[1], "rb")


def run_real(which: str, folder: str | None) -> int:
    """--real: each set (or the one named) downloaded if it isn't here, and its tool run on it. The exit code."""
    sys.path.insert(0, str(ROOT / "astrogui"))
    from astrogui.core import realsample
    from astrogui.core.releaseupdate import UpdateError
    sets = [s for s in realsample.read_sets(ROOT) if which in ("all", s.id)]
    if not sets:
        print(f"no set {which!r} (there are {', '.join(s.id for s in realsample.read_sets(ROOT))})")
        return 2
    failed = []
    for s in sets:
        print(f"\n=== {s.title} ({s.tool}), photos by {s.credit}, {s.licence} ===", flush=True)
        try:
            lib = realsample.get(s, HERE / "real", opener=_Here(Path(folder)) if folder else None)
        except UpdateError as e:
            print(e)
            failed.append(s.id)
            continue
        env = dict(os.environ, **realsample.env(lib), PYTHONUTF8="1")
        code = subprocess.call([python_for(s.tool), "-m", s.tool, "run", "--root", str(lib)], cwd=ROOT / s.tool, env=env)
        print(f"Results: {lib / '_processed'}")
        if code != 0:
            failed.append(f"{s.id} (exit {code})")
    if failed:
        print("Did not finish: " + ", ".join(failed))
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--library", help="where the sample library is (default: synthetic-sample in this folder)")
    ap.add_argument("--only", default=",".join(TOOLS), help="comma-separated tools")
    ap.add_argument("--compare", action="store_true",
                    help="after running, show what moved against the last run before this one (after an update)")
    ap.add_argument("--compare-only", action="store_true",
                    help="run nothing: show what moved between each sample's last two runs")
    ap.add_argument("--before", help=argparse.SUPPRESS)      # --compare's runs from before, for a second Python
    ap.add_argument("--real", nargs="?", const="all", metavar="SET",
                    help="run on the sets of real sample photos instead (or on this one), downloaded the first time")
    ap.add_argument("--from", dest="folder", metavar="DIR", help="with --real: take the sets' zip files from this folder, not from GitHub")
    a = ap.parse_args()
    if a.real:
        return run_real(a.real, a.folder)
    lib = Path(a.library).resolve() if a.library else library_folder()
    tools = [t.strip() for t in a.only.split(",") if t.strip()]
    unknown = [t for t in tools if t not in TOOLS]
    if unknown:
        print(f"unknown tool {unknown[0]!r} (choose from {', '.join(TOOLS)})")
        return 2
    if not a.compare_only and make_library(lib, tools) != 0:
        print(f"The sample library could not be made at {lib}: see above.")
        return 2
    if a.compare_only:
        before = None
        if a.before:
            import json
            before = set(json.loads(Path(a.before).read_text(encoding="utf-8")))
        report_changes(lib, before)
        return 0
    before = set(_runcompare()[0].runs(lib / "_processed")) if a.compare else None
    env = sample_env()
    failed = []
    for tool in tools:
        for argv in commands(tool, lib):
            print(f"\n=== {tool} {argv[0]} ===", flush=True)
            code = subprocess.call([python_for(tool), "-m", tool, *argv], cwd=ROOT / tool, env=env)
            if code != 0:
                failed.append(f"{tool} {argv[0]} (exit {code})")
    print()
    if before is not None:
        report_changes(lib, before)
    if failed:
        print("Did not finish: " + ", ".join(failed))
        return 1
    print(f"Done. Results are in {lib / '_processed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
