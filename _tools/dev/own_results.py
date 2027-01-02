#!/usr/bin/env python3
"""Did a change make your own results better or worse? A check on real photos that stay on your computer (#1289).

The synthetic checks know the right answer, but real photos have faults that nobody thought to draw. This
script measures the pictures of finished runs (star size, sharpness, background, noise, colour), keeps the
numbers on your computer, and compares a later version's with them.

    python dev/own_results.py save before --results D:\\Astrophotography
    python dev/own_results.py save before --library D:\\Astrophotography --tool deepskyproc -- --only "M 42"
    python dev/own_results.py compare before after
    python dev/own_results.py list

`save NAME --results DIR` measures the newest run of each capture that is there already. DIR is a photo
library, its _processed folder or one run's folder. `save NAME --library DIR --tool TOOL` runs the tool first,
the ordinary way: a new run folder in the library's _processed, nothing overwritten, your own gear and site
files. What follows -- goes to the tool's run command.

`compare OLD NEW` lists what moved. What it prints is safe to paste into a pull request: the results are
numbered, with no paths, targets, places or times. --names shows which result is which, for you only.

The numbers are kept in AstroProc's own data folder (own_results), or in --store DIR. They hold your
folders' names, so the script refuses to write them into a git checkout.

Exit code: 0 nothing got worse, 1 something did, 2 the input was wrong or a run failed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
sys.path[:0] = [str(HERE), str(TOOLS_DIR / "astrocore")]
import compare_runs

FORMAT = 1
TOOLS = [t for t in compare_runs.ALL_TOOLS if t != "astroplan"]
# not results: previews, noise and sky maps, masks
SKIP = re.compile(r"^(preview|noise|background|mask|moon_|flatness|contribution)", re.I)
STARS = ("deepskyproc", "cometproc")        # the tools whose pictures have stars to measure
MAX_SIDE = 4000                             # px: the middle of a larger picture is measured
# the numbers: (name, what it is, which way is worse: +1 more, -1 less, 0 either; the change that counts)
METRICS = (("star_size_px", "star size (px)", 1, 0.02),
           ("star_shape", "star elongation", 1, 0.02),
           ("sharpness", "fine detail over the noise", -1, 0.03),
           ("noise", "noise over the picture's range", 1, 0.03),
           ("background", "background over the picture's range", 0, 0.03),
           ("red_green", "red over green", 0, 0.01),
           ("blue_green", "blue over green", 0, 0.01))


# ----------------------------------------------------------------------------------- measuring
def _middle(x):
    h, w = x.shape[:2]
    y0, x0 = max(0, (h - MAX_SIDE) // 2), max(0, (w - MAX_SIDE) // 2)
    return x[y0:y0 + MAX_SIDE, x0:x0 + MAX_SIDE]


def measure(img, stars: bool) -> dict:
    """The numbers of one picture (grey or colour, RGB): see METRICS. A number that can't be had is left out."""
    import numpy as np
    from scipy import ndimage

    from astrocore import stars as _stars
    x = _middle(np.asarray(img)).astype(np.float32)
    if x.ndim == 3:
        x = x[..., :3]
    lum = x.mean(axis=2) if x.ndim == 3 else x
    ok = np.isfinite(lum)
    if ok.sum() < 1000:
        return {}
    lum = np.where(ok, lum, float(np.median(lum[ok])))
    low, bg, high = (float(v) for v in np.percentile(lum[ok], (1, 25, 99.9)))
    span = high - low
    if span <= 0:
        return {}
    noise = _stars.robust_noise(np.where(ok, lum, np.nan))
    out = {"noise": noise / span, "background": (bg - low) / span}
    # detail a few pixels across, where the picture is bright: its power above what the noise alone has there
    band = ndimage.gaussian_filter(lum, 1.0) - ndimage.gaussian_filter(lum, 2.5)
    bright = ok & (lum > bg + 0.2 * span)
    if bright.sum() >= 500 and noise > 0:
        out["sharpness"] = float(np.sqrt(np.mean(band[bright] ** 2))) / noise
    if stars:
        st = _stars.detect(lum, valid=ok, noise_in_valid=True)
        shape = _stars.shape_stats(st)
        if st["count"] >= 10 and math.isfinite(shape["fwhm"]):
            out |= {"star_size_px": shape["fwhm"], "star_shape": shape["elong"]}
    if x.ndim == 3:
        sky = [float(np.median(x[..., c][ok & (lum <= bg)])) for c in range(3)]
        lit = ok & (lum > bg + 0.1 * span) & (lum < bg + 0.8 * span)
        if lit.sum() >= 500:
            r, g, b = (float(np.median(x[..., c][lit])) - sky[c] for c in range(3))
            if g > 0:
                out |= {"red_green": r / g, "blue_green": b / g}
    return {k: round(v, 6) for k, v in out.items() if math.isfinite(v)}


def _read(path: Path):
    """A picture as an array, colours as RGB; None when it can't be read."""
    from astrocore import cvfiles
    x = cvfiles.imread(path)
    return x if x is None or x.ndim == 2 else x[..., 2::-1]


def _tool_of(run: Path) -> str:
    """Which tool made a run, from its session.json ("" when it doesn't say)."""
    try:
        d = json.loads((run / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(d.get("tool") or "") if isinstance(d, dict) else ""


def newest_runs(folder: Path) -> list[Path]:
    """The newest run of each capture under a library, a _processed folder or a run's own folder."""
    from astrocore import runcompare
    if runcompare.parse(folder):
        return [folder]
    base = folder / "_processed" if (folder / "_processed").is_dir() else folder
    return [v[-1] for _k, v in sorted(runcompare.series(base).items())]


def measure_runs(runs: list[Path], say=print) -> list[dict]:
    """One entry a picture: {"tool", "result" (its folder and name without the run's stamp), "kind", "numbers"}."""
    from astrocore import runcompare
    rows = []
    for run in runs:
        tool, info = _tool_of(run), runcompare.parse(run)
        for p in sorted(run.rglob("*.tif")):
            if SKIP.match(p.name) or "calibration" in p.relative_to(run).parts[:-1]:
                continue
            img = _read(p)
            if img is None:
                say(f"  can't be read, left out: {p}")
                continue
            numbers = measure(img, tool in STARS or not tool)
            if numbers:
                rows.append({"tool": tool, "result": "/".join([run.parent.parent.name, run.parent.name, info["base"],
                                                               p.relative_to(run).as_posix()]),
                             "kind": p.stem, "numbers": numbers})
    return rows


# ----------------------------------------------------------------------------------- the store
def store_dir(given: str | None) -> Path:
    """Where the numbers are kept: AstroProc's data folder for this user, or the folder given."""
    if given:
        return Path(given).expanduser().resolve()
    if os.environ.get("ASTROPROC_HOME"):
        base = Path(os.environ["ASTROPROC_HOME"])
    elif os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "AstroProc"
    else:
        base = Path.home() / ".config" / "AstroProc"
    return base / "own_results"


def in_checkout(folder: Path) -> bool:
    """Is the folder (made or not) inside a git checkout, where its files could be committed by mistake?"""
    return any((p / ".git").exists() for p in (folder, *folder.parents))


def _file(store: Path, name: str) -> Path:
    if not re.fullmatch(r"[\w.+-]{1,60}", name) or name.startswith("."):
        raise SystemExit(f"{name!r} can't be a name: use letters, digits, - _ + and .")
    return store / f"{name}.json"


def load(store: Path, name: str) -> dict:
    path = _file(store, name)
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise SystemExit(f"nothing is saved as {name!r}; `list` shows what is") from None
    except ValueError:
        raise SystemExit(f"{name!r} can't be read: save it again") from None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise SystemExit(f"{name!r} was saved by another version of this script: save it again")
    return d


# ----------------------------------------------------------------------------------- comparing
def changes(old: dict, new: dict) -> tuple[list[dict], int, int]:
    """(each number of each result in both, with its relative change and whether it is worse, results only in
    the old, results only in the new)."""
    from astrocore import layout
    a = {(r["tool"], layout.key(r["result"])): r for r in old["results"]}          # a run from before AstroProc 2.0 has its files elsewhere
    b = {(r["tool"], layout.key(r["result"])): r for r in new["results"]}
    rows = []
    for i, k in enumerate(sorted(a.keys() & b.keys()), 1):
        for name, _what, worse_way, counts in METRICS:
            x, y = a[k]["numbers"].get(name), b[k]["numbers"].get(name)
            if x is None or y is None:
                continue
            # a colour or background near zero: compared with the size of a middling one, not with itself
            rel = (y - x) / max(abs(x), 0.05 if worse_way == 0 else 1e-9)
            moved = abs(rel) > counts
            rows.append({"n": i, "tool": k[0], "result": k[1], "kind": a[k]["kind"], "metric": name, "old": x,
                         "new": y, "change": rel, "moved": moved,
                         "worse": moved and (worse_way == 0 or rel * worse_way > 0)})
    return rows, len(a.keys() - b.keys()), len(b.keys() - a.keys())


def table(rows: list[dict], gone: int, fresh: int, names: bool = False) -> str:
    """The comparison in words. Without `names`, nothing in it says whose photos they are."""
    n = len({r["n"] for r in rows})
    out = [f"Own results: {n} results in both, {gone} only in the old, {fresh} only in the new.",
           "Numbers measured on photos that stay on their owner's computer.", "",
           "| Number | Results | Middle change | Largest rise | Largest fall | Worse |", "|---|---|---|---|---|---|"]
    for name, what, _way, counts in METRICS:
        rs = [r for r in rows if r["metric"] == name]
        if rs:
            c = [r["change"] for r in rs]
            out.append(f"| {what} | {len(rs)} | {statistics.median(c):+.1%} | {max(0.0, *c):+.1%} | "
                       f"{min(0.0, *c):+.1%} | {sum(r['worse'] for r in rs)} (over {counts:.0%}) |")
    worse = sorted((r for r in rows if r["worse"]), key=lambda r: -abs(r["change"]))
    what = {m[0]: m[1] for m in METRICS}
    if worse:
        out += ["", "Worse, or moved where neither way is better:"]
        out += [f"- result {r['n']}{' (' + r['result'] + ')' if names else ''}, {r['tool'] or 'unknown tool'}: "
                f"{what[r['metric']]} {r['old']:.4g} -> {r['new']:.4g} ({r['change']:+.1%})" for r in worse[:40]]
        if len(worse) > 40:
            out.append(f"- and {len(worse) - 40} more")
    elif n:
        out += ["", "Nothing got worse."]
    return "\n".join(out)


# ----------------------------------------------------------------------------------- commands
def _run_tool(tool: str, library: Path, extra: list[str]) -> list[Path] | None:
    """Run a tool on the library the ordinary way; the run folders it made, or None when it failed."""
    from astrocore import runcompare
    processed = library / "_processed"
    before = set(runcompare.runs(processed))
    code = subprocess.call([compare_runs.venv_python(tool), "-m", tool, "run", "--root", str(library), *extra],
                           cwd=TOOLS_DIR / tool, env=dict(os.environ, PYTHONUTF8="1"))
    if code:
        print(f"{tool} ended with exit code {code}: nothing saved")
        return None
    return sorted(set(runcompare.runs(processed)) - before)


def save(a) -> int:
    store = store_dir(a.store)
    if in_checkout(store):
        print(f"{store} is inside a git checkout, where your folders' names could be committed by mistake. "
              "Choose another folder with --store.")
        return 2
    path = _file(store, a.name)
    if path.exists() and not a.replace:
        print(f"{a.name!r} is there already: choose another name, or add --replace")
        return 2
    folder = Path(a.results or a.library).expanduser().resolve()
    if not folder.is_dir():
        print(f"no folder at {folder}")
        return 2
    if a.results:
        runs = newest_runs(folder)
    else:
        if not a.tool:
            print("--library needs --tool: which tool to run")
            return 2
        runs = _run_tool(a.tool, folder, a.extra)
        if runs is None:
            return 2
    rows = measure_runs(runs)
    if not rows:
        print("no finished pictures found")
        return 2
    store.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"format": FORMAT, "saved": dt.datetime.now().isoformat(timespec="seconds"),
                                "results": rows}, indent=1), encoding="utf-8")
    print(f"{len(rows)} pictures of {len(runs)} runs measured and saved as {a.name!r} in {store}")
    return 0


def compare(a) -> int:
    store = store_dir(a.store)
    rows, gone, fresh = changes(load(store, a.old), load(store, a.new))
    print(table(rows, gone, fresh, a.names))
    if not rows:
        print("\nThe two have no result in common.")
        return 2
    return 1 if any(r["worse"] for r in rows) else 0


def listing(a) -> int:
    store = store_dir(a.store)
    for p in sorted(store.glob("*.json")):
        d = load(store, p.stem)
        print(f"{p.stem}: {len(d['results'])} pictures, saved {d['saved'].replace('T', ' ')}")
    print(f"kept in {store}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("save", help="measure finished runs and keep the numbers on this computer")
    p.add_argument("name", help="what to call these numbers, e.g. before")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--results", help="a library, its _processed folder or a run's folder: measure what is there")
    g.add_argument("--library", help="a photo library: run --tool on it first (what follows -- goes to the tool)")
    p.add_argument("--tool", choices=TOOLS, help="the tool to run on --library")
    p.add_argument("--replace", action="store_true", help="write over numbers saved under this name")
    p.add_argument("--store", help="keep the numbers in this folder")
    p.set_defaults(func=save)
    p = sub.add_parser("compare", help="what moved between two sets of numbers")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--names", action="store_true", help="say which result is which (not for a pull request)")
    p.add_argument("--store", help="where the numbers are kept")
    p.set_defaults(func=compare)
    p = sub.add_parser("list", help="what is saved")
    p.add_argument("--store", help="where the numbers are kept")
    p.set_defaults(func=listing)
    argv = list(sys.argv[1:] if argv is None else argv)
    cut = argv.index("--") if "--" in argv else len(argv)
    a = ap.parse_args(argv[:cut])
    a.extra = argv[cut + 1:]
    return a.func(a)


if __name__ == "__main__":
    compare_runs._reexec_with_numpy(__file__)
    sys.exit(main())
