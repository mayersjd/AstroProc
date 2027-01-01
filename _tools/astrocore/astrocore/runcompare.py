"""What changed between two runs of the same data: the outputs that moved (#230).

After an update, run the sample library again (sample_data/run_samples.py --compare) and this module
lists, for each run the samples made, what differs from the last run before it, so a change in the
results shows up on known data before it meets real nights:

  pictures     (.jpg .jpeg .png .tif .tiff)  the mean difference of their pixels, as a share of full
               scale; a picture that changed size is listed as such
  reports      (.json)  every number that moved by more than a small share (and every word or
               yes/no that changed), by its key path; times, folders and versions are left out
  tables       (.csv)   the same, cell by cell, with the row and column
  files        that are new in the later run, or gone from it

Logs, timings and other files are not compared. Run folders are the tools' archival folders,
<base>_processed-YYYYMMDD-HHMM[-n]_v<version>; a run folder inside another is compared on its own.

    pairs = runcompare.pairs(processed, before)      # each new run with the last run before it
    rep = runcompare.compare(old_run, new_run)       # {"changed": [...], "added": [...], "removed": [...]}
    text = runcompare.markdown(results)

The pictures are read with OpenCV and numpy; everything else uses the standard library.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path

from . import layout

RUN = re.compile(r"^(?P<base>.+)_processed-(?P<stamp>\d{8}-\d{4})(?:-(?P<n>\d+))?_v(?P<version>[\w.+-]+)$")
PICTURES = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
REPORTS = {".json"}
TABLES = {".csv"}
SKIP_FILES = {"stage_times.json", "crash.txt", "session.json", "cover.json"}
SKIP_KEYS = {"time", "seconds", "started", "ended", "updated", "created", "when", "date_run", "version",
             "versions", "elapsed", "duration_s", "stage_seconds", "run", "out", "root", "base", "source",
             "path", "paths", "folder", "file", "files_dir", "crash_file", "log", "tool_version", "python"}
PICTURE_CHANGE = 0.002          # mean pixel difference above 0.2 % of full scale: changed
NUMBER_CHANGE = 0.001           # a number that moved by more than 0.1 % (relative): changed
NUMBER_FLOOR = 1e-9             # ... or by more than this where it is near zero
MAX_DETAILS = 8                 # the most key paths or cells listed for one file
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_PATH = re.compile(r"[\\/]")


# ============================================================================ finding runs
def parse(folder) -> dict | None:
    """A run folder's base name, stamp, number and version (None when it isn't one)."""
    m = RUN.match(Path(folder).name)
    if not m:
        return None
    return {"base": m["base"], "stamp": m["stamp"], "n": int(m["n"] or 1), "version": m["version"]}


def runs(processed) -> list[Path]:
    """Every run folder under a library's _processed folder."""
    processed = Path(processed)
    if not processed.is_dir():
        return []
    return sorted(p for p in processed.rglob("*_processed-*_v*") if p.is_dir() and parse(p))


def _key(p: Path):
    info = parse(p)
    return (info["stamp"], info["n"]) if info else ("", 0)


def series(processed) -> dict[tuple[str, str], list[Path]]:
    """The run folders grouped by what they ran on (their folder and base name), oldest first."""
    out: dict[tuple[str, str], list[Path]] = {}
    for p in runs(processed):
        out.setdefault((str(p.parent), parse(p)["base"]), []).append(p)
    return {k: sorted(v, key=_key) for k, v in out.items()}


def pairs(processed, before=None) -> list[tuple[Path | None, Path]]:
    """Each newest run with the run to compare it with.

    before: the run folders that existed before this round of runs (a set of paths). Then every run
    that is new since then is paired with the newest run of the same data among `before` (None when
    there was none). Without it, each series' newest run is paired with the one before it."""
    known = {str(Path(p)) for p in before} if before is not None else None
    out = []
    for _, rs in sorted(series(processed).items()):
        if known is None:
            if len(rs) >= 2:
                out.append((rs[-2], rs[-1]))
            continue
        old = [r for r in rs if str(r) in known]
        new = [r for r in rs if str(r) not in known]
        if new:
            out.append((old[-1] if old else None, new[-1]))
    return out


# ============================================================================ comparing files
def _files(run: Path) -> dict[str, Path]:
    """The files of a run folder by their path inside it, without nested run folders."""
    out = {}
    for p in run.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(run)
        if any(parse(part) for part in rel.parts[:-1]):
            continue                    # inside a run folder of its own
        out[rel.as_posix()] = p
    return out


def _wanted(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    return name not in SKIP_FILES and suffix in PICTURES | REPORTS | TABLES


def _read_picture(p: Path):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        return None
    img = img.astype(np.float64)
    return img


def picture_change(a: Path, b: Path) -> dict | None:
    """How two pictures differ: None when they don't (or can't be read), else what moved."""
    import numpy as np
    x, y = _read_picture(a), _read_picture(b)
    if x is None or y is None:
        return None if x is None and y is None else {"what": "could not be read in one run"}
    if x.shape != y.shape:
        return {"what": f"size {x.shape[1]}x{x.shape[0]} -> {y.shape[1]}x{y.shape[0]}"}
    a_name = a.suffix.lower()
    if a_name in (".tif", ".tiff") and x.max() <= 1.5 and y.max() <= 1.5:
        scale = 1.0                                               # float data, 0-1
    elif max(x.max(), y.max()) > 255:
        scale = 65535.0 if max(x.max(), y.max()) <= 65535 else float(max(np.abs(x).max(), np.abs(y).max()) or 1)
    else:
        scale = 255.0
    d = np.abs(np.nan_to_num(x) - np.nan_to_num(y)) / scale
    mean = float(d.mean())
    if mean <= PICTURE_CHANGE:
        return None
    return {"what": f"pixels differ by {100 * mean:.2f} % on average (at most {100 * float(d.max()):.0f} %)",
            "mean": mean}


def _skip_key(k: str) -> bool:
    k = str(k).lower()
    return k in SKIP_KEYS or k.endswith(("_path", "_dir", "_file", "_folder", "_time", "_utc_now"))


def _moved(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a != b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return _number_moved(a, b)
    if isinstance(a, str) and isinstance(b, str) and _both_vary(a, b):
        return False
    return a != b


def _number_moved(a: float, b: float) -> bool:
    """Two numbers differ by more than the tolerance (two NaNs are the same)."""
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return False
    tol = max(NUMBER_FLOOR, NUMBER_CHANGE * max(abs(a), abs(b)))
    return abs(a - b) > tol


def _both_vary(a: str, b: str) -> bool:
    """Two texts that are both times, or both paths: those differ from run to run."""
    return bool((_ISO.match(a) and _ISO.match(b)) or (_PATH.search(a) and _PATH.search(b)))


def _show(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    s = json.dumps(v) if isinstance(v, (dict, list)) else str(v)
    return s if len(s) <= 40 else s[:37] + "..."


def json_changes(a, b, path: str = "") -> list[str]:
    """The key paths whose values moved between two JSON documents, as "path: old -> new"."""
    if isinstance(a, dict) and isinstance(b, dict):
        return _dict_changes(a, b, path)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path or '(top)'}: {len(a)} -> {len(b)} items"]
        out: list[str] = []
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            out += json_changes(x, y, f"{path}[{i}]")
        return out
    if _moved(a, b):
        return [f"{path or '(top)'}: {_show(a)} -> {_show(b)}"]
    return []


def _dict_changes(a: dict, b: dict, path: str) -> list[str]:
    """json_changes for two objects: keys new, gone or moved (keys that differ run to run left out)."""
    out: list[str] = []
    for k in sorted(set(a) | set(b), key=str):
        if _skip_key(k):
            continue
        p = f"{path}.{k}" if path else str(k)
        if k not in a:
            out.append(f"{p}: new ({_show(b[k])})")
        elif k not in b:
            out.append(f"{p}: gone (was {_show(a[k])})")
        else:
            out += json_changes(a[k], b[k], p)
    return out


def _num(s: str):
    try:
        return float(s)
    except ValueError:
        return s


def csv_changes(a: Path, b: Path) -> list[str]:
    def rows(p):
        with open(p, newline="", encoding="utf-8-sig") as f:
            return list(csv.reader(f))
    ra, rb = rows(a), rows(b)
    if len(ra) != len(rb):
        return [f"{len(ra)} -> {len(rb)} rows"]
    head = ra[0] if ra else []
    out = []
    for i, (x, y) in enumerate(zip(ra, rb, strict=True)):
        if len(x) != len(y):
            out.append(f"row {i}: {len(x)} -> {len(y)} columns")
            continue
        for j, (u, v) in enumerate(zip(x, y, strict=True)):
            col = head[j] if i and j < len(head) else str(j)
            if i and _skip_key(col):
                continue
            if _moved(_num(u), _num(v)):
                out.append(f"row {i} {col}: {_show(u)} -> {_show(v)}")
    return out


def file_change(rel: str, a: Path, b: Path) -> dict | None:
    """What moved in one file (None when nothing did)."""
    suffix = Path(rel).suffix.lower()
    try:
        if suffix in PICTURES:
            c = picture_change(a, b)
            return {"file": rel, "kind": "picture", **c} if c else None
        if suffix in REPORTS:
            ch = json_changes(json.loads(a.read_text(encoding="utf-8")), json.loads(b.read_text(encoding="utf-8")))
        elif suffix in TABLES:
            ch = csv_changes(a, b)
        else:
            return None
    except (OSError, ValueError, csv.Error) as e:
        return {"file": rel, "kind": "unreadable", "what": f"could not be compared ({type(e).__name__})"}
    if not ch:
        return None
    more = len(ch) - MAX_DETAILS
    return {"file": rel, "kind": "report" if suffix in REPORTS else "table",
            "what": f"{len(ch)} value{'s' if len(ch) != 1 else ''} moved",
            "details": ch[:MAX_DETAILS] + ([f"... and {more} more"] if more > 0 else [])}


_HASH = re.compile(r"(?<![0-9a-f])[0-9a-f]{8,}(?![0-9a-f])")


def _match(wa: set[str], wb: set[str]) -> list[tuple[str, str]]:
    """The files of two runs paired: by their path, else by what they are in either layout (layout.key: a run from
    before AstroProc 2.0 against a new one), with hash-like parts left out (a calibration master named after its inputs'
    fingerprint), where that leaves one file each side."""
    pairs = [(k, k) for k in sorted(wa & wb)]
    ra, rb = {}, {}
    for side, keys in ((ra, wa - wb), (rb, wb - wa)):
        for k in keys:
            side.setdefault(_HASH.sub("#", layout.key(k)), []).append(k)
    for n, ks in ra.items():
        if len(ks) == 1 and len(rb.get(n, ())) == 1:
            pairs.append((ks[0], rb[n][0]))
    return pairs


def compare(old: Path, new: Path) -> dict:
    """What differs between two run folders of the same data."""
    fa, fb = _files(Path(old)), _files(Path(new))
    wa = {k for k in fa if _wanted(k)}
    wb = {k for k in fb if _wanted(k)}
    matched = _match(wa, wb)
    changed = [c for ka, kb in matched if (c := file_change(kb, fa[ka], fb[kb]))]
    seen_a, seen_b = {a for a, _ in matched}, {b for _, b in matched}
    return {"old": str(old), "new": str(new), "old_version": (parse(old) or {}).get("version"),
            "new_version": (parse(new) or {}).get("version"), "changed": changed,
            "added": sorted(wb - seen_b), "removed": sorted(wa - seen_a), "compared": len(matched)}


def compare_all(processed, before=None) -> list[dict]:
    """compare() for every pair (see pairs); a new run with nothing before it is listed with old None."""
    out = []
    for old, new in pairs(processed, before):
        if old is None:
            out.append({"old": None, "new": str(new), "new_version": (parse(new) or {}).get("version"),
                        "changed": [], "added": [], "removed": [], "compared": 0, "first": True})
        else:
            out.append(compare(old, new))
    return out


# ============================================================================ the report
def _where(processed: Path | None, p) -> str:
    p = Path(p)
    if processed is not None:
        try:
            return p.relative_to(processed).as_posix()
        except ValueError:
            pass
    return p.name


def moved(results: list[dict]) -> int:
    """How many runs have something that moved."""
    return sum(bool(r["changed"] or r["added"] or r["removed"]) for r in results)


def _header(versions: dict | None) -> list[str]:
    """The report's title, when it was made and the versions now and at the last comparison."""
    lines = ["# What changed in the sample runs", "",
             f"Compared on {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}."]
    if versions:
        lines += ["", "Versions now: " + ", ".join(f"{k} {v}" for k, v in sorted(versions.items()))]
        if versions.get("_before"):
            lines += ["Versions at the last comparison: " + versions["_before"]]
    return lines


def _run_section(r: dict, processed: Path | None) -> list[str]:
    """One run's part of the report: what it was compared with and what moved."""
    lines = ["", f"## {_where(processed, r['new'])}"]
    if r.get("first"):
        lines.append("A first run of this data: nothing to compare it with yet.")
        return lines
    lines.append(f"Against {_where(processed, r['old'])} (v{r.get('old_version')} -> v{r.get('new_version')}), "
                 f"{r['compared']} files compared.")
    if not (r["changed"] or r["added"] or r["removed"]):
        lines.append("Nothing moved.")
    for c in r["changed"]:
        lines.append(f"- `{c['file']}`: {c['what']}")
        lines += [f"  - {d}" for d in c.get("details", [])]
    if r["added"]:
        lines.append("- New: " + ", ".join(f"`{a}`" for a in r["added"]))
    if r["removed"]:
        lines.append("- Gone: " + ", ".join(f"`{a}`" for a in r["removed"]))
    return lines


def markdown(results: list[dict], processed=None, versions: dict | None = None) -> str:
    processed = Path(processed) if processed else None
    lines = _header(versions)
    if not results:
        return "\n".join(lines + ["", "No runs to compare: run the samples twice (before and after an update)."]) + "\n"
    n = moved(results)
    lines += ["", f"{n} of {len(results)} runs have outputs that moved." if n else
              f"Nothing moved in {len(results)} runs."]
    for r in results:
        lines += _run_section(r, processed)
    return "\n".join(lines) + "\n"
