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

from astrogui.core import diskspace, discovery, jobs, runner  # noqa: E402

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
