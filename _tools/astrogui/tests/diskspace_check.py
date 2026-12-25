"""The free-space check before a run (#222): the estimate, the warning, and a run that starts with it.

    python tests/diskspace_check.py

Standard library only, with a fake tool.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import diskspace, discovery, fingerprint, jobs, resultslink, runner  # noqa: E402

fails = []
MB = 1 << 20


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


base = Path(tempfile.mkdtemp(prefix="space_"))

# ---------------------------------------------------------------- measuring
lib = base / "Library"
(lib / "M42" / "Lights").mkdir(parents=True)
(lib / "M42" / "Lights" / "a.fits").write_bytes(b"x" * 3000)
(lib / "M42" / "Lights" / "b.fits").write_bytes(b"x" * 2000)
(lib / ".cache").mkdir()
(lib / ".cache" / "big").write_bytes(b"x" * 9000)
run_folder = lib / "M42" / "2026-01-01_processed-20260101-2000_v1.0"
run_folder.mkdir()
(run_folder / "stack.fits").write_bytes(b"x" * 7000)
(lib / "_processed" / "M42").mkdir(parents=True)
(lib / "_processed" / "M42" / "old.fits").write_bytes(b"x" * 8000)
check(diskspace.tree_size(lib) == 5000, f"the input: photos only, not outputs or hidden folders ({diskspace.tree_size(lib)})")
check(diskspace.tree_size(lib, skip_outputs=False) == 5000 + 7000 + 8000, "everything, when asked")
check(diskspace.tree_size(base / "gone") is None, "a folder that isn't there: unknown")
check(diskspace.tree_size(lib, time_limit=-1) is None, "too slow to measure: unknown")
check(diskspace.output_bytes({"night": str(run_folder), "target": str(lib / "M42")}) == 7000,
      "a run's output: its run folders, not the target folder that holds older runs")
check(diskspace.output_bytes({"target": str(lib / "M42")}) is None, "no run folder: nothing to measure")
asked = []                  # the folder it measured: comparing two readings of a shared disk's free space raced (CI)
_usage = diskspace.shutil.disk_usage
diskspace.shutil.disk_usage = lambda q: (asked.append(Path(q)), _usage(q))[1]
try:
    got = diskspace.free_bytes(base / "not" / "yet")
finally:
    diskspace.shutil.disk_usage = _usage
check(asked == [base] and isinstance(got, int) and got > 0,
      "free space for an output folder not made yet: the disk above it")
check(diskspace.output_place(str(lib), {"--out": str(base / "out")}) == str(base / "out")
      and diskspace.output_place(str(lib), {}) == str(lib), "the output goes to --out, else beside the input")

# ---------------------------------------------------------------- AstroProc inside the library: its Results link (#1208)
class _Entry:
    """A folder entry as Windows gives it for a junction: a folder that isn't a symbolic link."""
    def __init__(self, e):
        self._e, self.name, self.path = e, e.name, e.path

    def is_dir(self, follow_symlinks=True):
        return self._e.is_dir()

    def is_file(self, follow_symlinks=True):
        return self._e.is_file()

    def stat(self, follow_symlinks=True):
        return self._e.stat()


class _Scan:
    def __init__(self, d):
        self._it = _scandir(d)

    def __enter__(self):
        return (_Entry(e) for e in self._it)

    def __exit__(self, *_a):
        self._it.close()


def link(at: Path, to: Path) -> Path:
    """A junction on Windows, else a symbolic link."""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        os.symlink(to, at, target_is_directory=True)
    return at


_scandir = os.scandir
photos = base / "Photos"
(photos / "M78").mkdir(parents=True)
(photos / "M78" / "a.fits").write_bytes(b"x" * 3000)
(photos / "_processed" / "M78").mkdir(parents=True)
(photos / "AstroProc" / "_tools").mkdir(parents=True)
other = base / "Other disk" / "M31"
other.mkdir(parents=True)
(other / "b.fits").write_bytes(b"x" * 400)
link(photos / "M31", other)
if sys.platform != "win32":
    diskspace.os.scandir = _Scan
try:
    job = jobs.Job(tool="fakeproc", root=str(photos))
    before = diskspace.tree_stats(photos)
    check(before["files"] == 2 and before["bytes"] == 3400, f"a target that is a junction to another disk counts ({before})")
    problem = resultslink.ensure(photos / "AstroProc", photos / "_processed")
    results = photos / "AstroProc" / "Results"
    check(problem is None and results.is_dir(), f"AstroProc's own Results link is made ({problem})")
    (photos / "_processed" / "M78" / "stack.fits").write_bytes(b"x" * 9000)
    os.utime(photos / "_processed" / "M78" / "stack.fits", (4e9, 4e9))
    after = diskspace.tree_stats(photos)
    check(after == before, f"a run's results behind the Results link aren't input ({after})")
    check(fingerprint.fingerprint(job, "1", "1", after) == fingerprint.fingerprint(job, "1", "1", before),
          "so the same run again has the same fingerprint")
finally:
    diskspace.os.scandir = _scandir
check(resultslink.leads_to_results(results), "the Results link leads to results")
elsewhere = base / "Out"
(elsewhere / "_tools").mkdir(parents=True)
check(resultslink.leads_to_results(link(elsewhere / "Results", other)), "AstroProc's own link, wherever it leads")
check(resultslink.leads_to_results(link(base / "old results", photos / "_processed")), "any link to _processed")
check(not resultslink.leads_to_results(photos / "M31"), "a link to a photo folder doesn't")
(photos / "_tools").mkdir()
(photos / "Results").mkdir()
check(not resultslink.leads_to_results(photos / "Results"), "nor a real folder named Results")
check(not resultslink.leads_to_results(photos / "gone"), "nor a folder that isn't there")

# ---------------------------------------------------------------- the estimate and the warning
hist = [("deepskyproc", 100 * MB, 200 * MB), ("deepskyproc", 100 * MB, 400 * MB), ("deepskyproc", 100 * MB, 300 * MB),
        ("deepskyproc", 1000, 900000), ("planetproc", 100 * MB, 10 * MB)]
check(diskspace.ratio("deepskyproc", hist) == (3.0, 3), "from earlier runs: the median ratio (tiny runs left out)")
check(diskspace.ratio("eclipseproc", hist) == (diskspace.RULES["eclipseproc"], 0), "no earlier runs: the tool's rule")
check(diskspace.ratio("newproc", []) == (diskspace.DEFAULT_RULE, 0), "an unknown tool: the default rule")
many = [("planetproc", 100 * MB, n * MB) for n in (1, 1, 1, 1, 1, 50, 50, 50, 50, 50)]
check(diskspace.ratio("planetproc", many)[0] == 0.5, "only the newest few runs count")
w = diskspace.warning("deepskyproc", 1024 * MB, hist, 2 * 1024 * MB)
check(w is not None and "3.0 GB" in w and "2.0 GB is free" in w and "3 earlier runs" in w and "going ahead" in w,
      f"short of space: the warning names the space needed and free ({w})")
w = diskspace.warning("eclipseproc", 1024 * MB, [], 1024 * MB)
check(w is not None and "1.5 GB" in w and "rough guess" in w, "with no earlier runs it says the estimate is a guess")
check(diskspace.warning("deepskyproc", 1024 * MB, hist, 4 * 1024 * MB) is None, "enough room: no warning")
check(diskspace.warning("astroplan", 1024 * MB, [], 0) is None, "a tool that writes next to nothing: no check")
check(diskspace.warning("deepskyproc", None, hist, 0) is None and diskspace.warning("deepskyproc", 1, hist, None)
      is None, "nothing to go by: no warning")

# ---------------------------------------------------------------- a run
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
fake = {t.name: t for t in discovery.discover(tools_dir, force=True)}["fakeproc"]
real_free = diskspace.free_bytes


def run(job, history, free):
    events, texts = [], []
    diskspace.free_bytes = lambda where: free
    try:
        jp = runner.JobProcess(job, fake, on_event=events.append, on_text=lambda s, e: texts.append(s),
                               history=history)
        jp.start()
        jp.wait(60)
    finally:
        diskspace.free_bytes = real_free
    return events, texts


j = jobs.Job(tool="fakeproc", root=str(lib))
ev, tx = run(j, [("fakeproc", MB, 10 * MB)], 100)
warned = [e for e in ev if e.get("event") == "message" and e.get("level") == "warning" and "disk space" in e["message"]]
check(len(warned) == 1 and "48.8 KB" in warned[0]["message"] and "100 B is free" in warned[0]["message"],
      f"short of space: the run starts with a warning ({warned[0]['message'] if warned else ev[:2]})")
check(j.status == "done" and j.input_bytes == 5000, f"and goes ahead ({j.status}, input {j.input_bytes})")
check(j.warnings >= 1 and "disk space" in Path(j.log_path).read_text(encoding="utf-8"),
      "the warning is counted and in the log")
check(j.again().input_bytes == 0 and j.again().output_bytes == 0, "Run again measures afresh")

j = jobs.Job(tool="fakeproc", root=str(lib))
ev, tx = run(j, [], 10 ** 15)
check(j.status == "done" and not any("disk space" in (e.get("message") or "") for e in ev), "room enough: no warning")

j = jobs.Job(tool="fakeproc", command="setup", root=str(lib))
check(j.input_bytes == 0, "setup isn't measured")

shutil.rmtree(base, ignore_errors=True)
print(("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
