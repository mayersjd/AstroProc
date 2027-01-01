#!/usr/bin/env python3
"""Prove that a change leaves the tools' results exactly as they were.

Runs a tool at two versions of the code and compares what each wrote, byte for byte where it can:
image pixels exactly, JSON / CSV / text after taking out what changes from run to run anyway (when
it ran, how long it took, the run's own folder names and paths, and, unless asked, tool versions),
the `--json` event stream and the `--help` / `info` text. Anything else must be equal byte for byte.

    python dev/compare_runs.py samples --a main                        # main against your working tree
    python dev/compare_runs.py samples --a main --b feat/x --only planetproc
    python dev/compare_runs.py run --a main --tool deepskyproc --library D:\\Astrophotography -- --only "M 42"
    python dev/compare_runs.py check --a main cometproc/tests/synthetic_check.py
    python dev/compare_runs.py cli --a main                            # --help and info of every tool
    python dev/compare_runs.py zips                                    # the sample library in folders, then in zips
    python dev/compare_runs.py trees OLD_FOLDER NEW_FOLDER             # two folders you made yourself

--a and --b are anything git understands (a branch, a tag, a commit); leave --b out, or give "." for
the working tree as it is, uncommitted changes included. Each version is checked out into a
temporary git worktree and run with the tools' own .venv from this checkout, one worker, the sample
gear and site files (or --gear / --site), so only the code differs.

`samples` runs the same commands as sample_data/run_samples.py, at both versions on the old version's sample
library with that version's sample gear and site files. cometproc and astroplan may need
JPL Horizons. Use --only deepskyproc,planetproc,solarproc,lunarproc,eclipseproc for an offline subset.

`zips` runs one version of the code (yours, or --a) twice: on the sample library, and on the same library with
each target in a zip file (#1511).

`graphics` runs one version of the code (yours, or --a) twice on the sample library: stacked by the processor, then
by the graphics card (#1266), within the tolerance below. Without a card it needs ASTROPROC_GPU_SOFTWARE=1 and a
software driver (Mesa's), and is slow. It fails when the card made no stack.

`run` uses your library in place: its `_processed` folder is renamed to `_processed.compare-hold`
for the two runs and put back afterwards (also after an error or Ctrl+C), so the runs start from
nothing and your results are untouched. Nothing else in the library is written.

`check` runs a test script with `--keep DIR` at both versions and compares the folders it kept
(scripts that support `--keep`: the synthetic checks of cometproc, planetproc, solarproc, lunarproc
and eclipseproc, and eclipseproc's gear, HDR, phase-composite, timelapse, annular and lunar checks).

--tolerance asks another question: not "is it the same?" but "is the difference small enough?". It is for a
second way of doing the same arithmetic, such as stacking on a graphics card, whose last digits differ.
Pictures may then differ by a tenth of their own noise (or --tolerance 0.05, ...), but not in a way that means
something: a shift, an edge, a gradient, a change of brightness or colour. dev/tolerance.py has the rules. A
clean-up or a refactor must pass without it.

Exit code: 0 identical (or within the tolerance), 1 differences, 2 a run failed or the input was wrong. --report FILE also
writes the full comparison as JSON. The comparison rules are in normalise() and VOLATILE_KEYS below:
change them only on purpose, and say so in the pull request.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
REPO = TOOLS_DIR.parent
sys.path.insert(0, str(TOOLS_DIR / "sample_data"))
sys.path.insert(0, str(HERE))
import run_samples
import tolerance

SAMPLE_TOOLS = run_samples.TOOLS
ALL_TOOLS = ["astroplan", "cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc"]
HOLD = "_processed.compare-hold"

# Keys whose values differ between two runs of the same code: left out of every JSON and CSV
# comparison (matched on the last part of the key). Data keys are never listed here: a night's date
# or an exposure time must match.
VOLATILE_KEYS = {"elapsed", "elapsed_s", "extract_s", "stack_s", "seconds", "took_s", "runtime_s", "started", "finished",
                 "start_time", "end_time", "written", "written_at", "created", "created_at", "updated", "mtime",
                 "time_s", "wall_s", "cpu_s", "pid", "host", "hostname", "python", "platform", "run_id",
                 "stage_seconds", "timings"}
VERSION_KEYS = {"version", "tool_version", "versions", "astrocore", "astrocore_version"}
# a run's stamp in folder and file names: *_processed-20261118-2130_v0.1.0, *-20261118-2130-2,
# and astroplan's plan folders: plan-2026-12-10_20261203-1709_v1.0.0
STAMP = re.compile(r"(_processed|_run|_plan)?[-_]20\d{6}-\d{4,6}(-\d+)?(_v\d+(\.\d+){1,3}\w*)?")
# a test's own temporary folder (tempfile.mkdtemp / TemporaryDirectory): /tmp/tmpab12cd34, ...\Temp\tmpab12cd34
TMPDIR = re.compile(re.escape(tempfile.gettempdir()).replace("\\\\", r"[\\/]+") + r"[\\/]+tmp[a-z0-9_]{6,12}", re.I)
# a cache key in a file name (calibration masters, caches): 12 hex digits made from the inputs' paths,
# sizes and times. A test that builds its library afresh in a new temporary folder gets new keys every
# run, so they are taken out; the files they name are still compared.
CACHE_KEY = re.compile(r"_[0-9a-f]{12}(?=(_mask)?\.(npy|npz|json|fits|tif)\b)")
# the folders inside a result that say only which group or stage a file is of: the three of 2.0 (astrocore.layout), and the stages' of before
GROUP_DIRS = re.compile(r"(?<![^\\/\"' ])(finished|linear|details|finish|hdr|ring|lunar|composite|timelapse)[\\/]+(?=[^\\/ ])")
VERSION = re.compile(r"\bv?\d+\.\d+\.\d+(?:[.\w-]*)?\b")
IMAGE = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}
ARRAYS = {".npy", ".npz"}
FITS = {".fits", ".fit", ".fts"}
SKIP_NAMES = {"log.txt", "stage_times.json"}      # timings, different every run
SKIP_SUFFIX = {".log"}
# what an online service answered when it failed ("vizier.cfa.harvard.edu: IncompleteRead(...)"):
# the reason changes from one try to the next, so only that it failed, and where, is compared
ONLINE_ERROR = re.compile(r"\b((?:[a-z0-9-]+\.)+(?:edu|org|net|gov|com|fr|de|uk|in|jp|cn|au|eu|io)): [^;\n\"']*")
# caches of answers from online services (JPL Horizons, Gaia, sky surveys): they hold the service's
# own time stamps, so they are not compared; what the tools made from them is.
CACHE_DIRS = {"horizons", "gaia", "skyimage", "skyview", "hips2fits", "sbdb", "helioviewer"}


# ----------------------------------------------------------------------------------- normalising
class Norm:
    """What to take out of strings: the run's own folders, the current time, versions."""

    moved = False               # --moved: a file that is in another of a result's folders counts as the same file

    def __init__(self, roots: dict[str, str], versions: bool, now: dt.datetime | None = None, zipped: bool = False):
        self.zipped = zipped                    # photos in `M 42.zip` count as the ones in `M 42`
        # longest first, so a library inside a worktree is replaced as the library
        self.roots = sorted(((str(Path(p)), tag) for p, tag in roots.items() if p), key=lambda x: -len(x[0]))
        self.versions = versions
        self.now = now or dt.datetime.now(dt.timezone.utc)

    def text(self, s: str) -> str:
        for p, tag in self.roots:
            for form in {p, p.replace("\\", "/"), p.replace("/", "\\"), p.replace("\\", "\\\\")}:
                s = s.replace(form, tag)
        if self.zipped:
            s = re.sub(r"_[0-9a-f]{12}\b", "_<key>", re.sub(r"\.zip\b", "", s))       # keys are made from the paths
        s = TMPDIR.sub("<tmpdir>", s)
        s = STAMP.sub(lambda m: (m.group(1) or "") + "-<stamp>", s)
        s = CACHE_KEY.sub("_<key>", s)
        s = self._times(s)
        s = ONLINE_ERROR.sub(r"\1: <online error>", s)
        if self.moved:
            s = GROUP_DIRS.sub("", s)
        if not self.versions:
            s = VERSION.sub("<version>", s)
        return s

    def _times(self, s: str) -> str:
        """Timestamps within two days of now are the run's own: replaced. Older ones are data."""
        def iso(m):
            try:
                t = dt.datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
            except ValueError:
                return m.group(0)
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
            return "<now>" if abs((t - self.now).total_seconds()) < 2 * 86400 else m.group(0)
        s = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?", iso, s)
        today = {(self.now + dt.timedelta(days=d)).strftime(f) for d in (-1, 0, 1) for f in ("%Y%m%d", "%Y-%m-%d")}
        for d in today:
            s = re.sub(rf"\b{d}[-_ ]?\d{{4,6}}\b", "<now>", s)
        return s

    def value(self, v, key: str = ""):
        k = key.rsplit(".", 1)[-1].lower()
        if k in VOLATILE_KEYS or (not self.versions and k in VERSION_KEYS):
            return "<volatile>"
        if isinstance(v, dict):
            return {self.text(str(kk)): self.value(vv, str(kk)) for kk, vv in v.items()}
        if isinstance(v, list):
            return [self.value(x, key) for x in v]
        if isinstance(v, str):
            return self.text(v)
        if isinstance(v, (int, float)) and k.endswith(("_epoch", "timestamp")) and abs(v - self.now.timestamp()) < 2 * 86400:
            return "<now>"
        return v


def normalise(path: Path, norm: Norm):
    """A file's content made comparable, by its type. ('pixels', arrays) / ('json', obj) / ('text', str) /
    ('bytes', bytes)."""
    suf = path.suffix.lower()
    if suf in IMAGE:
        return "pixels", _read_image(path)
    if suf in ARRAYS:
        import numpy as np
        if suf == ".npy":
            return "pixels", {"": np.load(path, allow_pickle=False)}
        with np.load(path, allow_pickle=False) as z:
            return "pixels", {k: z[k] for k in z.files}
    if suf in FITS:
        return "fits", _read_fits(path, norm)
    raw = path.read_bytes()
    if suf in (".json", ".geojson"):
        try:
            return "json", norm.value(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            pass
    if suf == ".jsonl":
        return "json", [norm.value(json.loads(ln)) for ln in raw.decode("utf-8").splitlines() if ln.strip()]
    if suf in (".csv", ".tsv"):
        return "json", _read_csv(raw.decode("utf-8-sig"), "\t" if suf == ".tsv" else ",", norm)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "bytes", raw
    if b"\0" in raw[:4096]:
        return "bytes", raw
    text = text.replace("\r\n", "\n")
    if suf == ".wcs":       # ASTAP's solution: its COMMENT lines echo the command line and the solve time
        text = "\n".join(ln for ln in text.split("\n") if not ln.startswith(("COMMENT", "HISTORY")))
    return "text", norm.text(text)


def _read_image(path: Path):
    import numpy as np
    try:
        import cv2
        a = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if a is not None:
            return {"": a}
    except ImportError:
        pass
    from PIL import Image
    with Image.open(path) as im:
        frames = {}
        i = 0
        while True:
            frames[str(i)] = np.asarray(im)
            i += 1
            try:
                im.seek(i)
            except EOFError:
                break
        return frames


def _read_fits(path: Path, norm: Norm):
    raw = path.read_bytes()
    cards, i = [], 0
    while i + 80 <= len(raw):
        card = raw[i:i + 80].decode("latin1")
        i += 80
        key = card[:8].strip()
        if key == "END":
            i = ((i + 2879) // 2880) * 2880
            break
        if key in ("DATE", "DATE-MAP", "CREATOR", "SWCREATE", "PROGRAM", "HISTORY", "CHECKSUM", "DATASUM") \
                and not key.startswith("DATE-OBS"):
            continue
        cards.append(norm.text(card.rstrip()))
    return {"header": cards, "data": raw[i:]}


def _read_csv(text: str, sep: str, norm: Norm):
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    if not rows:
        return []
    head = rows[0]
    out = [[norm.text(h) for h in head]]
    for r in rows[1:]:
        out.append([("<volatile>" if j < len(head) and (head[j].lower() in VOLATILE_KEYS or
                     (not norm.versions and head[j].lower() in VERSION_KEYS)) else norm.text(c))
                    for j, c in enumerate(r)])
    return out


def _same_pixels(a, b) -> tuple[bool, str]:
    """(equal, how they differ) for two images' arrays."""
    import numpy as np
    if a.keys() != b.keys():
        return False, f"different arrays ({sorted(a)} / {sorted(b)})"
    for k in a:
        x, y = a[k], b[k]
        if x.shape != y.shape or x.dtype != y.dtype:
            return False, f"{k or 'image'}: shape/type {x.shape} {x.dtype} / {y.shape} {y.dtype}"
        if not np.array_equal(x, y, equal_nan=x.dtype.kind == "f"):
            d = np.abs(x.astype(np.float64) - y.astype(np.float64))
            n = int(np.count_nonzero(np.nan_to_num(d, nan=1.0)))
            return False, f"{k or 'image'}: {n} of {x.size} values differ (largest {np.nanmax(d):.6g})"
    return True, ""


def _same_fits(a, b) -> tuple[bool, str]:
    """(equal, how they differ) for two FITS files' header cards and data."""
    if a["header"] != b["header"]:
        diff = [f"{x!r} / {y!r}" for x, y in zip(a["header"], b["header"], strict=False) if x != y][:3]
        return False, "header: " + "; ".join(diff or ["different number of cards"])
    return (a["data"] == b["data"]), ("" if a["data"] == b["data"] else "data differs")


def _text_diff(a: str, b: str) -> str:
    """How two different texts differ: the first line that differs, or their line counts."""
    la, lb = a.splitlines(), b.splitlines()
    for n, (x, y) in enumerate(zip(la, lb, strict=False), 1):
        if x != y:
            return f"line {n}: {x[:120]!r} / {y[:120]!r}"
    return f"{len(la)} / {len(lb)} lines"


def _fits_picture(f: dict):
    """The picture in a FITS file read by _read_fits, as an array; None when its data isn't one plain picture."""
    import numpy as np
    card = {c[:8].strip(): c[10:].split("/")[0].strip() for c in f["header"] if c[8:10] == "= "}
    try:
        kind = {8: "u1", 16: ">i2", 32: ">i4", -32: ">f4", -64: ">f8"}[int(card["BITPIX"])]
        shape = [int(card[f"NAXIS{i}"]) for i in range(int(card["NAXIS"]), 0, -1)]
    except (KeyError, ValueError):
        return None
    n = int(np.prod(shape)) * np.dtype(kind).itemsize if shape else 0
    if not n or len(f["data"]) != (n + 2879) // 2880 * 2880:
        return None                                     # no picture, or more than one extension
    a = np.frombuffer(f["data"][:n], kind).reshape(shape)
    return a.astype(a.dtype.newbyteorder("="))


def close_enough(kind: str, a, b, limit: float, jpeg: bool = False) -> tuple[bool, str]:
    """(within the tolerance, the difference in words) for two files that aren't equal."""
    if kind == "pixels":
        return tolerance.pictures(a, b, limit, jpeg)
    if kind == "fits":
        x, y = _fits_picture(a), _fits_picture(b)
        if x is None or y is None or not tolerance.same_value(a["header"], b["header"]):
            return _same_fits(a, b)
        ok, how = tolerance.pictures({"": x}, {"": y}, limit)
        return ok, how or "header: its numbers differ in the last digits"
    if kind in ("json", "text") and tolerance.same_value(a, b):
        return True, "its numbers differ in the last digits"
    return same(kind, a, kind, b)


def same(ka, a, kb, b, limit: float | None = None, jpeg: bool = False) -> tuple[bool, str]:
    """(equal, how they differ). With a limit, (within the tolerance, the difference in words): the words are
    empty only for files that are equal."""
    if ka != kb:
        return False, f"different kinds ({ka} / {kb})"
    if limit is not None:
        ok, how = same(ka, a, kb, b)
        return (ok, how) if ok else close_enough(ka, a, b, limit, jpeg)
    if ka == "pixels":
        return _same_pixels(a, b)
    if ka == "fits":
        return _same_fits(a, b)
    if a == b:
        return True, ""
    if ka == "json":
        return False, _first_json_diff(a, b)
    if ka == "text":
        return False, _text_diff(a, b)
    return False, f"{len(a)} / {len(b)} bytes"


def _first_json_diff(a, b, where="") -> str:
    if type(a) is not type(b):
        return f"{where or '(top)'}: {str(a)[:80]!r} / {str(b)[:80]!r}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                return f"{where}.{k}: only in {'new' if k not in a else 'old'}"
            if a[k] != b[k]:
                return _first_json_diff(a[k], b[k], f"{where}.{k}")
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{where or '(top)'}: {len(a)} / {len(b)} items"
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            if x != y:
                return _first_json_diff(x, y, f"{where}[{i}]")
    if isinstance(a, str) and isinstance(b, str):
        i = next((n for n, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
        lo = max(0, i - 30)
        return f"{where or '(top)'}: ...{a[lo:i + 50]!r} / ...{b[lo:i + 50]!r}"
    return f"{where or '(top)'}: {str(a)[:80]!r} / {str(b)[:80]!r}"


# ----------------------------------------------------------------------------------- comparing
def key_of(rel: str, norm: Norm) -> str:
    return norm.text(rel.replace("\\", "/"))


def compare_trees(old: Path, new: Path, norm_old: Norm, norm_new: Norm, skip_logs: bool = True,
                  limit: float | None = None) -> dict:
    """Pair the files of two folders by path (run stamps taken out) and compare each pair: exactly, or within
    `limit` of the pictures' noise."""
    def files(root: Path, norm: Norm):
        out: dict[str, list[Path]] = {}
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            if skip_logs and (p.name in SKIP_NAMES or p.suffix.lower() in SKIP_SUFFIX):
                continue
            if CACHE_DIRS & {part.lower() for part in p.relative_to(root).parts[:-1]}:
                continue
            out.setdefault(key_of(p.relative_to(root).as_posix(), norm), []).append(p)
        return out
    fa, fb = files(old, norm_old), files(new, norm_new)
    res = {"identical": [], "within": [], "differ": [], "only_old": sorted(set(fa) - set(fb)), "only_new": sorted(set(fb) - set(fa))}
    for k in sorted(set(fa) & set(fb)):
        pa, pb = fa[k], fb[k]
        if len(pa) != len(pb):
            res["differ"].append({"file": k, "how": f"{len(pa)} / {len(pb)} files with this name"})
            continue
        for ok, how in _pair(pa, pb, norm_old, norm_new, limit):
            if ok and not how:
                res["identical"].append(k)
            else:
                res["within" if ok else "differ"].append({"file": k, "how": how})
    return res


def _pair(pa: list[Path], pb: list[Path], norm_old: Norm, norm_new: Norm,
          limit: float | None = None) -> list[tuple[bool, str]]:
    """Compare files that share a name after the stamps are taken out. In the order they were written
    first; when that pairs some differently (two runs of one capture with the same stamp can sort
    either way), each old file is matched with a new one that is the same, if there is one."""
    na = [normalise(x, norm_old) for x in pa]
    nb = [normalise(y, norm_new) for y in pb]
    jpeg = pa[0].suffix.lower() in (".jpg", ".jpeg")
    ordered = [same(*a, *b, limit, jpeg) for a, b in zip(na, nb, strict=True)]
    if len(pa) == 1 or all(ok for ok, _ in ordered):
        return ordered
    free = list(range(len(nb)))
    matched = []
    for a in na:
        found = next(((j, how) for j in free for ok, how in [same(*a, *nb[j], limit, jpeg)] if ok), None)
        if found is None:
            return ordered                          # no matching that makes them all the same
        free.remove(found[0])
        matched.append((True, found[1]))
    return matched


# how long a step took, inside a message: "done in 2s", "took 1.5 min", "(3 s)"
TOOK = re.compile(r"\b(done|finished|took|ran|in) \d+(\.\d+)? ?(ms|s|sec|min|m)\b|(\()\d+(\.\d+)? ?(ms|s|sec|min)(\))")


def compare_streams(name: str, a: str, b: str, norm_a: Norm, norm_b: Norm,
                    limit: float | None = None) -> dict:
    """Two outputs of a command (event lines, --help text): equal after normalising?

    `progress` events are left out: how many there are and their counts depend on how fast the
    machine is (they are sent at most every so often). Every other event must match, in order."""
    def event(obj, norm: Norm):
        if isinstance(obj, dict) and obj.get("event") == "progress":
            return None
        v = norm.value(obj)
        if isinstance(v, dict) and isinstance(v.get("message"), str):
            v["message"] = TOOK.sub(lambda m: f"{m.group(1)} <time>" if m.group(1) else "(<time>)", v["message"])
        return v

    def parse(s: str, norm: Norm):
        lines = []
        for ln in s.replace("\r\n", "\n").splitlines():
            ln = ln.strip()
            for start in ("{", "@ {"):
                if ln.startswith(start):
                    try:
                        e = event(json.loads(ln[len(start) - 1:]), norm)
                    except ValueError:
                        break
                    if e is not None:
                        lines.append(e)
                    break
            else:
                lines.append(norm.text(ln))
        return lines
    pa, pb = parse(a, norm_a), parse(b, norm_b)
    if pa == pb:
        return {"identical": [name], "differ": [], "only_old": [], "only_new": []}
    if limit is not None and tolerance.same_value(pa, pb):
        return {"identical": [], "within": [{"file": name, "how": "its numbers differ in the last digits"}],
                "differ": [], "only_old": [], "only_new": []}
    return {"identical": [], "differ": [{"file": name, "how": _first_json_diff(pa, pb)}], "only_old": [], "only_new": []}


def merge(results: list[dict]) -> dict:
    out = {"identical": [], "within": [], "differ": [], "only_old": [], "only_new": [], "failed": [], "unstable": []}
    for r in results:
        for k in out:
            out[k] += r.get(k, [])
    return out


def report(res: dict, path: str | None, limit: float | None = None) -> int:
    n_same, n_diff, n_within = len(res["identical"]), len(res["differ"]), len(res["within"])
    res["comparison"] = "exact" if limit is None else f"within a tolerance ({limit:g} x the noise)"
    print(f"\nComparison: {res['comparison']}")
    print(f"{n_same} identical, " + (f"{n_within} within the tolerance, " if limit is not None else "") + f"{n_diff} differ, {len(res['only_old'])} only in the old run, "
          f"{len(res['only_new'])} only in the new run, {len(res['failed'])} runs failed")
    for d in res["within"][:60]:
        print(f"  WITHIN   {d['file']}: {d['how']}")
    for d in res["differ"][:60]:
        print(f"  DIFFERS  {d['file']}: {d['how']}")
    for f in res["only_old"][:30]:
        print(f"  ONLY OLD {f}")
    for f in res["only_new"][:30]:
        print(f"  ONLY NEW {f}")
    for f in res["failed"]:
        print(f"  FAILED   {f}")
    if res.get("unstable"):
        print(f"  {len(res['unstable'])} files differ between two runs of the OLD version, so they can't prove "
              "anything and were not compared (UNSTABLE):")
        for f in res["unstable"][:30]:
            print(f"  UNSTABLE {f}")
    if path:
        Path(path).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
        print(f"report: {path}")
    if res["failed"]:
        return 2
    if n_diff or res["only_old"] or res["only_new"]:
        return 1
    result = "WITHIN THE TOLERANCE" if n_within else "IDENTICAL"
    print((f"{result} apart from the UNSTABLE files" if res.get("unstable") else result) if n_same + n_within
          else "nothing compared")
    return 0 if n_same + n_within else 2


# ----------------------------------------------------------------------------------- running
def venv_python(tool: str) -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = TOOLS_DIR / tool / rel
        if p.is_file():
            return str(p)
    return sys.executable


class Checkout:
    """One version of the code: a temporary git worktree, or this checkout itself for '.'."""

    def __init__(self, ref: str, tmp: Path, label: str):
        self.ref, self.label = ref, label
        if ref in (".", "", None):
            self.root, self.temp = REPO, False
        else:
            self.root, self.temp = tmp / f"code-{label}", True
            subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", "-q", str(self.root), ref],
                           check=True)
        self.tools = self.root / "_tools"
        self.sha = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--short", "HEAD"],
                                  capture_output=True, text=True).stdout.strip() + ("" if self.temp else "+working tree")

    def close(self):
        if self.temp:
            subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(self.root)],
                           capture_output=True)

    def env(self, gear: Path, site: Path) -> dict:
        return dict(os.environ, ASTROCORE_PATH=str(self.tools / "astrocore"), ASTRO_GEAR=str(gear),
                    ASTRO_SITE=str(site), PYTHONUTF8="1", PYTHONHASHSEED="0", QT_QPA_PLATFORM="offscreen")

    def run(self, tool: str, args: list[str], gear: Path, site: Path, timeout: int) -> tuple[int, str, str]:
        p = subprocess.run([venv_python(tool), "-m", tool, *args], cwd=self.tools / tool, env=self.env(gear, site),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout, p.stderr


def takes_workers(co: Checkout, tool: str, gear: Path, site: Path) -> bool:
    code, out, _ = co.run(tool, ["run", "--help"], gear, site, 120)
    return code == 0 and "--workers" in out


GEAR_SITE: dict[str, str] = {}


def norm_for(co: Checkout, lib: Path | None, tmp: Path, versions: bool, zipped: bool = False) -> Norm:
    roots = {str(co.root): "<repo>", str(co.tools): "<tools>", str(tmp): "<tmp>", **GEAR_SITE}
    if lib:
        roots[str(lib)] = "<library>"
    return Norm(roots, versions, zipped=zipped)


def _run_commands(co, tool, commands, extra, gear, site, timeout, folder, also) -> tuple[dict, list[dict]]:
    """A tool's commands at one version: ({command: its events}, the ones that failed). What each said is kept in `folder`."""
    events, failed = {}, []
    for command in commands:
        name = tool if command[0] == "run" else f"{tool} {command[0]}"
        args = [*command, "--json", *extra, *((also or {}).get(co.label, []) if command[0] == "run" else [])]
        if command[0] == "run" and takes_workers(co, tool, gear, site) and "--workers" not in extra:
            args += ["--workers", "1"]
        print(f"  {name} at {co.label} ({co.sha}) ...", flush=True)
        code, out, err = co.run(tool, args, gear, site, timeout)
        stem = name.replace(" ", ".")
        (folder / f"{stem}.events.txt").write_text(out, encoding="utf-8")
        (folder / f"{stem}.stderr.txt").write_text(err, encoding="utf-8")
        if code != 0:
            failed.append({"failed": [f"{name} at {co.label}: exit {code}: {err.strip()[-300:]}"]})
        events[name] = out
    return events, failed


def run_tool_pair(cos, tool, lib_for, extra, gear, site, timeout, keep, versions, tmp, *, samples=False,
                  limit=None, zipped=(), also=None) -> dict:
    """Run one tool at both versions on a library and compare _processed and the events. also: more options for one
    label's `run`."""
    results, outs, norms = [], {}, {}
    for co in cos:
        lib = lib_for(co)
        processed = lib / "_processed"
        hold = lib / HOLD
        if hold.exists():
            raise SystemExit(f"{hold} is there from an earlier comparison that stopped: put it back as "
                             f"_processed (or remove it) first")
        if processed.exists():
            processed.rename(hold)
        try:
            commands = run_samples.commands(tool, lib) if samples else [["run", "--root", str(lib)]]
            dest = keep / co.label / tool
            dest.parent.mkdir(parents=True, exist_ok=True)
            events, failed = _run_commands(co, tool, commands, extra, gear, site, timeout, dest.parent, also)
            results += failed
            if processed.exists():
                shutil.move(str(processed), str(dest))
            else:
                dest.mkdir(parents=True, exist_ok=True)
            outs[co.label] = (dest, events)
            norms[co.label] = norm_for(co, lib, tmp, versions, co.label in zipped)
        finally:
            if hold.exists():
                if processed.exists():
                    shutil.rmtree(processed)
                hold.rename(processed)
    (da, ea), (db, eb) = outs["old"], outs["new"]
    r = compare_trees(da, db, norms["old"], norms["new"], limit=limit)
    r["identical"] = [f"{tool}/{x}" for x in r["identical"]]
    r["within"] = [{**d, "file": f"{tool}/{d['file']}"} for d in r["within"]]
    r["differ"] = [{**d, "file": f"{tool}/{d['file']}"} for d in r["differ"]]
    r["only_old"] = [f"{tool}/{x}" for x in r["only_old"]]
    r["only_new"] = [f"{tool}/{x}" for x in r["only_new"]]
    results.append(r)
    for name in ea:
        results.append(compare_streams(f"{name} --json events", ea[name], eb[name], norms["old"], norms["new"], limit))
    return merge(results)


def cli_pair(cos, tools, gear, site, versions, tmp) -> dict:
    results = []
    for tool in tools:
        for args in (["--help"], ["run", "--help"], ["info"]):
            outs = {}
            for co in cos:
                if not (co.tools / tool).is_dir():
                    outs[co.label] = (1, "", f"no {tool} folder")
                    continue
                outs[co.label] = co.run(tool, args, gear, site, 180)
            (ca, oa, _), (cb, ob, _) = outs["old"], outs["new"]
            name = f"{tool} {' '.join(args)}"
            if ca != cb:
                results.append({"differ": [{"file": name, "how": f"exit {ca} / {cb}"}]})
                continue
            results.append(compare_streams(name, oa, ob, norm_for(cos[0], None, tmp, versions),
                                           norm_for(cos[1], None, tmp, versions)))
    return merge(results)


def run_check(a, cos, keep, gear, site, tmp) -> dict:
    """A test script with --keep at both versions. The old version runs twice: what differs between
    those two runs is not reproducible (several workers adding up in whatever order they finish, say)
    and is reported as UNSTABLE instead of being compared."""
    tool = a.script.replace("\\", "/").split("/")[0]
    results, dirs, norms = [], {}, {}
    runs = [(cos[0], "old"), (cos[0], "old-again"), (cos[1], "new")]
    for co, label in runs:
        d = keep / label / "check"
        d.mkdir(parents=True, exist_ok=True)
        print(f"  {a.script} at {label} ({co.sha}) ...", flush=True)
        p = subprocess.run([venv_python(tool), str(co.tools / a.script), "--keep", str(d)], cwd=co.tools / tool,
                           env=co.env(gear, site), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=a.timeout)
        if p.returncode != 0:
            results.append({"failed": [f"{a.script} at {label}: exit {p.returncode}: {p.stdout[-300:]}"]})
        n = norm_for(co, None, tmp, a.versions)
        n.roots.insert(0, (str(d), "<kept>"))
        dirs[label], norms[label] = d, n
    base = compare_trees(dirs["old"], dirs["old-again"], norms["old"], norms["old-again"], limit=a.tolerance)
    unstable = {d["file"] for d in base["differ"]} | set(base["only_old"]) | set(base["only_new"])
    r = compare_trees(dirs["old"], dirs["new"], norms["old"], norms["new"], limit=a.tolerance)
    r["differ"] = [d for d in r["differ"] if d["file"] not in unstable]
    r["within"] = [d for d in r["within"] if d["file"] not in unstable]
    r["only_old"] = [f for f in r["only_old"] if f not in unstable]
    r["only_new"] = [f for f in r["only_new"] if f not in unstable]
    r["unstable"] = sorted(unstable)
    results.append(r)
    return merge(results)


# ----------------------------------------------------------------------------------- commands
def _reexec_with_numpy(script: str = __file__) -> None:
    """The comparison needs numpy (and OpenCV or Pillow for pictures): use a tool's .venv if this Python lacks it."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        for tool in ("deepskyproc", "planetproc", "cometproc"):
            py = venv_python(tool)
            if py != sys.executable:
                os.execv(py, [py, str(Path(script).resolve()), *sys.argv[1:]])
        raise SystemExit("compare_runs needs numpy: run the one-click setup first, or install numpy and opencv") from None


def _limit(s: str) -> float:
    v = float(s)
    if not 0 < v < 1:
        raise argparse.ArgumentTypeError("a share of the noise between 0 and 1, such as 0.1")
    return v


def _parser() -> argparse.ArgumentParser:
    """The command line: samples, run, check, cli and trees, each with the shared options."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, two=True):
        if two:
            p.add_argument("--a", required=True, help="the old version (branch, tag or commit)")
            p.add_argument("--b", default=".", help="the new version; '.' (default) is the working tree")
        p.add_argument("--keep", help="keep both versions' outputs in this folder (default: a temporary one, removed)")
        p.add_argument("--report", help="write the comparison as JSON to this file")
        p.add_argument("--versions", action="store_true",
                       help="also compare version numbers (normally taken out, so a version bump is not a difference)")
        p.add_argument("--moved", action="store_true",
                       help="a file that only moved to another of a result's folders (finished, linear, details, or a stage's) "
                            "is the same file: its contents are compared")
        p.add_argument("--tolerance", nargs="?", type=_limit, const=tolerance.LIMIT, metavar="NOISE",
                       help="ask whether the differences are small enough, not whether there are any: pictures may "
                            f"differ by this share of their own noise (default {tolerance.LIMIT:g})")
    p = sub.add_parser("samples", help="the sample library, tool by tool")
    common(p)
    p.add_argument("--only", default=",".join(SAMPLE_TOOLS))
    p.add_argument("--timeout", type=int, default=3600)
    p = sub.add_parser("zips", help="the sample library in folders against the same one in zip files")
    common(p, two=False)
    p.add_argument("--a", default=".", help="the version of the code; '.' (default) is the working tree")
    p.add_argument("--only", default=",".join(t for t in SAMPLE_TOOLS if t != "astroplan"))
    p.add_argument("--timeout", type=int, default=3600)
    p = sub.add_parser("graphics", help="the sample library stacked by the processor and by the graphics card")
    common(p, two=False)
    p.add_argument("--a", default=".", help="the version of the code; '.' (default) is the working tree")
    p.add_argument("--timeout", type=int, default=3600)
    p.set_defaults(tolerance=tolerance.LIMIT)
    p = sub.add_parser("run", help="one tool on any library (its _processed is set aside and put back)")
    common(p)
    p.add_argument("--tool", required=True, choices=ALL_TOOLS)
    p.add_argument("--library", required=True)
    p.add_argument("--gear", help="gear file for both runs (default: the sample gear file)")
    p.add_argument("--site", help="site file for both runs (default: the sample site file)")
    p.add_argument("--timeout", type=int, default=6 * 3600)
    p.add_argument("extra", nargs=argparse.REMAINDER, help="after --: more arguments for the tool's run command")
    p = sub.add_parser("check", help="a test script's kept outputs (it must take --keep DIR)")
    common(p)
    p.add_argument("script", help="relative to _tools, e.g. cometproc/tests/synthetic_check.py")
    p.add_argument("--timeout", type=int, default=3600)
    p = sub.add_parser("cli", help="--help, run --help and info of every tool")
    common(p)
    p = sub.add_parser("trees", help="two folders you made yourself")
    p.add_argument("old")
    p.add_argument("new")
    common(p, two=False)
    p.add_argument("--with-logs", action="store_true", help="compare log files too (normally skipped: timings)")
    return ap


def _compare_folders(a) -> int:
    """`trees`: two folders made by hand, compared."""
    old, new = Path(a.old).resolve(), Path(a.new).resolve()
    if not (old.is_dir() and new.is_dir()):
        print("both folders must exist")
        return 2
    r = compare_trees(old, new, Norm({str(old): "<root>"}, a.versions), Norm({str(new): "<root>"}, a.versions),
                      skip_logs=not a.with_logs, limit=a.tolerance)
    return report(merge([r]), a.report, a.tolerance)


def _compare_samples(a, cos, gear, site, keep, tmp) -> dict | None:
    """`samples`: each chosen tool on the sample library, then the command lines; None (after saying
    why) for a tool with no sample data."""
    results = []
    for tool in [t.strip() for t in a.only.split(",") if t.strip()]:
        if tool not in SAMPLE_TOOLS:
            print(f"{tool} has no sample data (choose from {', '.join(SAMPLE_TOOLS)})")
            return None

        def lib_for(co, tool=tool):
            # the old version's library, copied afresh to one path for each run: calibration masters
            # and caches are named from the frames' paths, sizes and times, so both runs get the
            # same ones (copytree keeps the times). Each run starts with no _processed.
            src = sample_library(cos[0].tools)
            make_sample(cos[0].tools, src, tool)
            # A root named "library-eclipseproc" is itself an eclipse session,
            # so its results would go outside the library we compare.
            dst = tmp / tool / "library"
            return fresh_copy(src, dst)
        results.append(run_tool_pair(cos, tool, lib_for, [], gear, site, a.timeout, keep, a.versions, tmp, samples=True,
                                     limit=a.tolerance))
    results.append(cli_pair(cos, [t.strip() for t in a.only.split(",") if t.strip()], gear, site, a.versions, tmp))
    return merge(results)


def zip_targets(lib: Path) -> Path:
    """The library with each target's folder packed into a zip of its name, beside its other files; and the calibration
    folder's own folders, since it is found by its exact name."""
    for d in sorted(p for p in lib.iterdir() if p.is_dir() and not p.name.startswith("_")):
        for folder in (sorted(p for p in d.iterdir() if p.is_dir()) if d.name == "Cameras" else [d]):
            with zipfile.ZipFile(folder.with_name(folder.name + ".zip"), "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                for p in sorted(p for p in folder.rglob("*") if p.is_file()):
                    z.write(p, p.relative_to(folder).as_posix())
            shutil.rmtree(folder)
    return lib


def _compare_zips(a, cos, gear, site, keep, tmp) -> dict | None:
    """`zips`: each tool on the sample library, and on the same one with its targets in zip files."""
    results = []
    for tool in [t.strip() for t in a.only.split(",") if t.strip()]:
        def lib_for(co, tool=tool):
            src = sample_library(cos[0].tools)
            make_sample(cos[0].tools, src, tool)
            lib = fresh_copy(src, tmp / tool / "library")
            for f in (p for p in lib.rglob("*") if p.is_file()):
                even = int(f.stat().st_mtime) // 2 * 2                # a zip keeps times to two seconds
                os.utime(f, (even, even))
            return zip_targets(lib) if co.label == "new" else lib
        results.append(run_tool_pair(cos, tool, lib_for, [], gear, site, a.timeout, keep, a.versions, tmp, samples=True,
                                     limit=a.tolerance, zipped=("old", "new")))
    return merge(results)


GRAPHICS = {"old": ["--set", "stack.graphics_card=off"], "new": ["--set", "stack.graphics_card=auto"]}
GRAPHICS_TOOLS = ("deepskyproc",)          # the tools with stack.graphics_card
# what the card made, and the pictures made from it with nothing but sums. The rest is listed and not judged: the finish
# decides pixel by pixel (is this a speck, is this a star?), so a last digit can turn one of its decisions, and the report
# says which engine ran
STACKS = ("stack.fits", "stack_float32.tif", "combined.fits", "combined_float32.tif", "linear_prepared.fits")


def _compare_graphics(a, cos, gear, site, keep, tmp) -> dict | None:
    """`graphics`: the sample library stacked by the processor, and by the graphics card."""
    results = []
    for tool in GRAPHICS_TOOLS:
        def lib_for(co, tool=tool):
            src = sample_library(cos[0].tools)
            make_sample(cos[0].tools, src, tool)
            return fresh_copy(src, tmp / tool / "library")
        r = run_tool_pair(cos, tool, lib_for, [], gear, site, a.timeout, keep, a.versions, tmp, samples=True,
                          limit=a.tolerance, also=GRAPHICS)
        beyond = [d for d in r["differ"] if Path(d["file"]).name not in STACKS]
        r["differ"] = [d for d in r["differ"] if d not in beyond]
        for d in beyond:
            print(f"  not judged  {d['file']}: {d.get('how') or d}")
        results.append(r)
        used = [json.loads(p.read_text(encoding="utf-8")).get("engine", {}).get("used")
                for p in sorted((keep / "new" / tool).rglob("stacks/*/details/report.json"))]
        print(f"  {tool}: {used.count('graphics card')} of {len(used)} stacks made by the graphics card")
        if "graphics card" not in used:
            results.append({"failed": [f"{tool}: the graphics card made no stack"]})
    return merge(results)


def sample_library(tools: Path) -> Path:
    """Where a checkout has its sample library, or makes it: in `library` before #336, which kept it in the
    repository, else wherever that is asked for."""
    kept = tools / "sample_data" / "library"
    return kept if kept.is_dir() else tools / "sample_data" / "synthetic-sample"


def fresh_copy(src: Path, dst: Path) -> Path:
    """The library at dst, as it is at src and nothing else; empty when src isn't there, since a tool that reads no
    photos (astroplan) has no sample frames to make (#1457)."""
    if dst.exists():
        shutil.rmtree(dst)
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        dst.mkdir(parents=True)
    return dst


def make_sample(tools: Path, lib: Path, tool: str) -> None:
    """Make the frames this tool's sample run uses in a checkout's sample library, if they aren't there: the
    library isn't kept in the repository since #336, so a checkout makes it with its own maker. A checkout from
    before that has it already, and its maker can't make one target only, so it is left as it is."""
    maker = tools / "sample_data" / "make_sample_data.py"
    try:
        if "--if-missing" not in maker.read_text(encoding="utf-8"):
            return
    except OSError:
        return
    subprocess.run([sys.executable, str(maker), "--out", str(lib), "--for", tool, "--if-missing"], cwd=tools,
                   check=True, stdout=subprocess.DEVNULL, env=dict(os.environ, PYTHONUTF8="1"))


def _compare_library(a, cos, gear, site, keep, tmp) -> dict | None:
    """`run`: one tool on a library of the user's; None (after saying why) when there is no library."""
    lib = Path(a.library).resolve()
    if not lib.is_dir():
        print(f"no library at {lib}")
        return None
    extra = a.extra[1:] if a.extra[:1] == ["--"] else a.extra
    return run_tool_pair(cos, a.tool, lambda co: lib, extra, gear, site, a.timeout, keep, a.versions, tmp,
                         limit=a.tolerance)


def _compare(a, cos, gear, site, keep, tmp) -> dict | None:
    """The comparison the command asks for, between the two checkouts; None when it can't be run."""
    if a.cmd == "samples":
        return _compare_samples(a, cos, gear, site, keep, tmp)
    if a.cmd == "zips":
        return _compare_zips(a, cos, gear, site, keep, tmp)
    if a.cmd == "graphics":
        return _compare_graphics(a, cos, gear, site, keep, tmp)
    if a.cmd == "run":
        return _compare_library(a, cos, gear, site, keep, tmp)
    if a.cmd == "check":
        return run_check(a, cos, keep, gear, site, tmp)
    return cli_pair(cos, ALL_TOOLS, gear, site, a.versions, tmp)


def main(argv=None) -> int:
    if argv is None:
        _reexec_with_numpy()
    a = _parser().parse_args(argv)
    Norm.moved = a.moved

    if a.cmd == "trees":
        return _compare_folders(a)

    tmp = Path(tempfile.mkdtemp(prefix="compare-"))
    keep = Path(a.keep).resolve() if a.keep else tmp / "outputs"
    cos = []
    try:
        b = getattr(a, "b", a.a)
        cos = [Checkout(a.a, tmp, "old"), Checkout(b, tmp, "new")]
        same_code = {"zips": "old: in folders   new: in zip files", "graphics": "old: the processor   new: the graphics card"}
        print(f"old: {a.a} ({cos[0].sha})   new: {b} ({cos[1].sha})" if a.cmd not in same_code else
              f"{same_code[a.cmd]}   (both at {a.a}, {cos[0].sha})", flush=True)
        # `samples` runs on the old version's library, whose frames match that version's gear and sites (#1145)
        sample = (cos[0].tools if a.cmd == "samples" else TOOLS_DIR) / "sample_data"
        gear = Path(getattr(a, "gear", None) or sample / "sample_gear.json").resolve()
        site = Path(getattr(a, "site", None) or sample / "sample_site.json").resolve()
        GEAR_SITE.update({str(gear): "<gear file>", str(site): "<site file>"})
        res = _compare(a, cos, gear, site, keep, tmp)
        return 2 if res is None else report(res, a.report, a.tolerance)
    except subprocess.TimeoutExpired as e:
        print(f"timed out: {e.cmd}")
        return 2
    finally:
        for co in cos:
            co.close()
        if a.keep:
            print(f"outputs kept in {keep}")
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
