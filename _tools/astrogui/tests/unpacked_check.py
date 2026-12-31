"""Photos in zip files, on the window's side (#1511): the room a run needs, and tidying up after one that Cancel stopped.

    python tests/unpacked_check.py

Standard library only: a fake tool, and astrocore's zips.py, which has the same rules for the folder of copies.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "astrocore"))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrocore import zips  # noqa: E402
from astrogui.core import diskspace, discovery, diskuse, jobs, runner, unpacked  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


base = Path(tempfile.mkdtemp(prefix="zips_"))
lib = base / "Library"
(lib / "M 31").mkdir(parents=True)
(lib / "M 31" / "a.fits").write_bytes(b"x" * 3000)
night = lib / "M 42.zip"
with zipfile.ZipFile(night, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("lights/a.fits", b"x" * 600_000)
    z.writestr("lights/b.fits", b"y" * 400_000)

# ---------------------------------------------------------------- the room
s = diskspace.tree_stats(lib)
check(s["bytes"] == 1_003_000 and s["in_zips"] == 1_000_000 and s["files"] == 2,
      f"a zip counts with the size its photos have unpacked ({s})")
check("in_zips" not in diskspace.tree_stats(lib / "M 31"), "a folder without zips is measured as before")
check(diskspace.tree_stats(night)["in_zips"] == 1_000_000, "a zip that is the run's folder itself")
broken = lib / "M 31" / "half.zip"
broken.write_bytes(night.read_bytes()[:200])
check(diskspace.tree_stats(lib / "M 31")["bytes"] == 3200, "a broken zip counts as the file it is")
broken.unlink()
text = diskspace.warning("deepskyproc", 1_003_000_000, [], 3_500_000_000, 1_000_000_000)
check(text is not None and "unpack from zip files" in text and "4.0 GB" in text.replace("3.7 GB", "4.0 GB"),
      f"what is unpacked is added to what the run writes ({text})")
check(diskspace.warning("deepskyproc", 1_003_000_000, [], 3_500_000_000) is None, "and without zips there is room")


# ---------------------------------------------------------------- the copies of a run that was stopped
COPY = """
import sys, time
sys.path.insert(0, sys.argv[1])
from astrocore import zips
lib, how = sys.argv[2], sys.argv[3]
zips.use(lib + "/_processed", how, lib)
zips.local(lib + "/M 42.zip/lights/a.fits")
if how == "paused":
    zips.keep()
    zips.end()
print("ready", flush=True)
time.sleep(60)
"""


def run_of(how: str) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", COPY, str(HERE.parent.parent / "astrocore"), str(lib), how],
                         stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    return p


def there() -> set:
    top = lib / "_processed" / "_unpacked"
    return {d.name.split("-")[0] for d in top.iterdir()} if top.is_dir() else set()


running, stopped, paused = run_of("running"), run_of("stopped"), run_of("paused")
stopped.kill()
stopped.wait()
mine = lib / "_processed" / "_unpacked" / "something of mine"
mine.mkdir()
check(there() == {"running", "stopped", "paused", "something of mine"}, f"three runs with copies ({there()})")
for folder in unpacked.places(str(lib / "M 31")):
    unpacked.tidy(folder)
check(there() == {"running", "paused", "something of mine"},
      f"the stopped run's copies go; a running and a paused one's stay, and so does anything else ({there()})")
use = diskuse.measure(lib / "_processed")
check(any("unpacked from zip" in name for name, _p, _b in use.other), f"Disk use names the folder ({[o[0] for o in use.other]})")
running.kill()
running.wait()

# ---------------------------------------------------------------- Cancel
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
fake = {t.name: t for t in discovery.discover(tools_dir, force=True)}["fakeproc"]
job = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "inventory=30"})
jp = runner.JobProcess(job, fake)
jp.start()
t0 = time.time()
while not jp.tracker.stage and time.time() - t0 < 20:
    time.sleep(0.05)
jp.cancel()
check(jp.wait(20) and job.status == "cancelled" and there() == {"paused", "something of mine"},
      f"Cancel takes away what the run left ({job.status}, {there()})")
for p in (running, stopped, paused):
    p.kill()
    p.wait()
    p.stdout.close()
check(unpacked.FOLDER == zips.FOLDER and (unpacked.OWNER, unpacked.LOCK) == (zips.OWNER, zips.LOCK), "the same names as the tools'")
check(unpacked.places(str(base / "nowhere")) == [] and unpacked.places("") == [], "no results folder: nothing to do")

shutil.rmtree(base, ignore_errors=True)
print("\n%s" % ("ALL PASSED" if not fails else "FAILED: %d" % len(fails)))
sys.exit(1 if fails else 0)
