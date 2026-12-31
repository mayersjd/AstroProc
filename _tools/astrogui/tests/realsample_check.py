"""Try the sample with real photos (#1540): the list of sets, the download when it goes well and when it doesn't (no connection, a
wrong checksum, too little space, Cancel), the folder, the marks and the credit on its results, and the dialog.

    python tests/realsample_check.py

No connection is used: a stand-in answers for GitHub. dev/tests/test_real_samples.py checks how a set is made."""
import errno
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import zipfile
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = Path(tempfile.mkdtemp(prefix="realsample_"))
os.environ["ASTROGUI_HOME"] = str(tmp / "home")

from astrogui.core import gallery, postexport, realsample as S, releaseupdate as R, runs  # noqa: E402

fails = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        fails.append(what)


def zipped(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


STAMP = json.dumps({"id": "orion-nebula-1", "credit": "Ann Example", "licence": "CC BY 4.0"})
FILES = {runs.REAL_STAMP: STAMP, S.GEAR: "{}", S.SITE: "{}", "M42 - Orion Nebula/2026-01-15/Light_01.dng": b"x" * 300_000}


def set_of(data: bytes, **more) -> S.RealSet:
    return S.RealSet(**{"id": "orion-nebula-1", "title": "The Orion Nebula", "tool": "deepskyproc", "about": "15 photos.",
                        "url": R.FROM + "sample-photos-1/orion-nebula-1.zip", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                        "unpacked": 400_000, "results": 1_000_000, "minutes": 1, "credit": "Ann Example", "licence": "CC BY 4.0",
                        "licence_url": "https://creativecommons.org/licenses/by/4.0/", **more})


class GitHub:
    """Answers a download with these bytes, or with an error."""
    def __init__(self, data=b"", error=None):
        self.data, self.error, self.asked = data, error, []

    def open(self, req, timeout=None):
        self.asked.append(req.full_url)
        if self.error:
            raise self.error
        return io.BytesIO(self.data)


def why_not(s, base, **kw) -> str:
    try:
        S.get(s, base, **kw)
    except R.UpdateError as e:
        return f"{type(e).__name__}: {e}"
    return ""


def left(base: Path) -> list[str]:
    return sorted(p.name for p in base.iterdir()) if base.is_dir() else []


# ---------------------------------------------------------------- the list
good = zipped(FILES)
one = set_of(good)
tools = tmp / "_tools"
(tools / "sample_data").mkdir(parents=True)


def listed(*entries) -> list[S.RealSet]:
    (tools / S.LIST).write_text(json.dumps({"sets": list(entries)}), encoding="utf-8")
    return S.read_sets(tools)


entry = dict(vars(one))
check(S.read_sets(tmp / "nowhere") == [], "no list: no sets, and no error")
check(listed(entry) == [one], "an entry is read as it is written")
wrong = [{**entry, "url": "https://example.com/orion-nebula-1.zip"}, {**entry, "url": R.FROM + "v1.9.0/AstroProc.zip"}, {**entry, "sha256": "abc"},
         {**entry, "size": 0}, {**entry, "size": "12"}, {k: v for k, v in entry.items() if k != "credit"}, "text"]
check(listed(*wrong, entry) == [one], "entries from another address, without a checksum, a size or a credit are left out, the others stay")

# ---------------------------------------------------------------- the download
base = tmp / "samples"
web, seen = GitHub(good), []
lib = S.get(one, base, lambda n, of: seen.append((n, of)), opener=web)
check(lib == base / f"real-{one.sha256[:8]}" and (lib / "M42 - Orion Nebula" / "2026-01-15" / "Light_01.dng").stat().st_size == 300_000,
      "a set is downloaded and unpacked into its own folder")
check(not any(w in lib.name.lower() for w in ("orion", "m42", "eclipse", "jupiter")), "whose name can't be taken for a target's")
check(seen and seen[-1] == (len(good), len(good)) and left(base) == [lib.name], "with its progress, and the zip is gone afterwards")
check(S.get(one, base, opener=web) == lib and len(web.asked) == 1, "the second time nothing is downloaded")
check(S.env(lib) == {"ASTRO_GEAR": str(lib / S.GEAR), "ASTRO_SITE": str(lib / S.SITE)}, "its run reads the set's own gear and site")
(lib / S.GEAR).unlink()
(lib / "_processed").mkdir()
(lib / "_processed" / "note.txt").write_text("a result")
check(not S.have(base, one) and S.get(one, base, opener=web) == lib and S.have(base, one), "a folder with files missing is downloaded again")
check((lib / "_processed" / "note.txt").read_text() == "a result", "and the results in it stay")

empty = tmp / "empty"
for what, s, kw, says in (
        ("no connection", one, {"opener": GitHub(error=urllib.error.URLError("no route to host"))}, "no route to host"),
        ("the connection lost half-way", one, {"opener": GitHub(good[:1000])}, "didn't come through whole"),
        ("not published", one, {"opener": GitHub(error=urllib.error.HTTPError(one.url, 404, "Not Found", {}, None))}, "Not Found"),
        ("a wrong checksum", replace(one, sha256="0" * 64), {"opener": GitHub(good)}, "didn't come through whole"),
        ("a full disk", one, {"opener": GitHub(error=OSError(errno.ENOSPC, "No space left on device"))}, "disk is full"),
        ("Cancel", one, {"opener": GitHub(good), "stopped": lambda: True}, "Stopped")):
    said = why_not(s, empty, **kw)
    check(says in said and left(empty) == [], f"{what}: it says so, and leaves nothing behind ({said[:80]})")
for what, files in (("a name that leaves the folder", {**FILES, "../out.txt": "x"}), ("no gear file", {k: v for k, v in FILES.items() if k != S.GEAR}),
                    ("far more than the list says", {**FILES, "big.bin": b"0" * 600_000})):
    data = zipped(files)
    said = why_not(set_of(data), empty, opener=GitHub(data))
    check("laid out" in said and left(empty) == [] and not (tmp / "out.txt").exists(), f"a zip with {what} is refused")
check("free space" in S.room_problem(empty, one, free=1_200_000) and S.room_problem(empty, one, free=9_000_000) == "",
      "too little space for the photos and their results is said before the download")
check(S.room_problem(base, one, free=1_200_000) == "", "and one that is here already needs only the space for its results")

# ---------------------------------------------------------------- its results: whose photos they are
run = lib / "_processed" / "M42 - Orion Nebula" / "2026-01-15_processed-20260116-1200_v1.0.0"
(run / "finished").mkdir(parents=True)
(run / "finished" / "natural.jpg").write_bytes(b"x")
(run / "session.json").write_text(json.dumps({"tool": "deepskyproc", "object": "M42 - Orion Nebula", "nights": ["2026-01-15"], "version": "1.0.0"}))
got = runs.sample_of(run / "finished")
check(got is not None and got.real and got.mark == "Sample photos" and "Ann Example, CC BY 4.0" in got.note and not runs.is_sample(run),
      f"a run on a set is known as one, and isn't called synthetic ({got and got.note})")
check(runs.sample_of(tmp) is None and runs.sample_of(tmp / "home" / "_processed" / "x") is None, "your own photos aren't a sample")
check(runs.summary_lines(runs.summarize(run, lib / "_processed"))[0] == got.note, "the Results tab's summary names whose photos they are")
check(all(x.label.endswith("\nSample photos") for x in gallery.sessions(lib / "_processed")), "and so does the gallery")
f = postexport.facts(run / "finished" / "natural.jpg")
cap = postexport.caption(f).splitlines()
check("Sample photos by Ann Example, CC BY 4.0; cropped." in cap and any(c.startswith("Taken") for c in cap)
      and b"ynthetic" not in postexport.xmp_packet(f), f"a caption for posting has the credit that the licence asks for ({cap})")

# ---------------------------------------------------------------- the dialog
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(1 if fails else 0)
app = QApplication.instance() or QApplication(sys.argv[:1])
import realfonts  # noqa: E402,F401  (offscreen Qt on Windows finds no fonts by itself)
from astrogui.ui.sample_dialog import SampleDialog  # noqa: E402


def wait(pred, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


fresh = tmp / "fresh"
two = replace(one, id="jupiter-1", title="Jupiter", tool="planetproc", sha256="1" * 64)


def dialog(get, sets=((one, ""), (two, "Planetary processing isn't set up yet.")), synthetic=("Deep-sky processing", "")):
    d = SampleDialog(list(sets), synthetic, fresh, get=get)
    d.picked = []
    d.chosen.connect(lambda s, where: d.picked.append((s, where)))
    d.show()
    return d


d = dialog(lambda s, b, p, stop: S.get(s, b, p, stop, GitHub(good)))
words = [b.text() for b, _s in d.choices]
check(len(words) == 3 and "Orion" in words[0] and "Jupiter" in words[1] and "ynthetic" in words[2], f"every set and the synthetic sample ({words})")
check(d.choices[0][0].isChecked() and d.go_btn.text() == "Download and run", "the first real set is chosen, and the button says that it downloads")
check(not d.choices[1][0].isEnabled() and "isn't set up" in d.choices[1][0].toolTip(), "a set whose tool isn't set up is greyed, saying why")
line = d.choices[0][0].accessibleDescription()
check("0 MB to download" in line and "Ann Example, CC BY 4.0" in line and "about 1 minute" in line, f"its size, time, credit and licence are said first ({line})")
check(left(fresh) == [], "nothing is downloaded before a click")
d.go_btn.click()
check(wait(lambda: d.picked) and d.picked[0] == (one, S.library(fresh, one)) and not d.isVisible(), "Download and run: the set and its folder")
d = dialog(None)
check(d.go_btn.text() == "Run" and "Downloaded already" in d.choices[0][0].accessibleDescription(), "the next time it says that it's here already")
d.pick(None)
d.go_btn.click()
check(d.picked == [(None, None)], "the synthetic sample needs no download")

shutil.rmtree(fresh)
d = dialog(lambda s, b, p, stop: S.get(s, b, p, stop, GitHub(error=urllib.error.URLError("no route to host"))))
d.go_btn.click()
check(wait(lambda: "no route to host" in d.step.text()) and not d.picked and d.isVisible(), "no connection: the dialog stays and says why")
check(d.current() == (True, None) and "synthetic" in d.step.text() and d.go_btn.isEnabled() and d.go_btn.text() == "Run",
      "and the synthetic sample is offered, by that name")


def slow(s, b, progress, stopped):
    progress(1_000_000, 4_000_000)
    while not stopped():
        time.sleep(0.01)
    raise R.Stopped("Stopped.")


d = dialog(slow)
d.go_btn.click()
check(wait(lambda: "1 of 4 MB" in d.step.text()) and d.bar.value() == 250 and not d.box.isEnabled() and not d.go_btn.isEnabled(), "its progress shows")
check(d.close_btn.text() == "Cancel", "and the other button is Cancel")
d.close_btn.click()
check(wait(lambda: d.step.text() == "Stopped.") and d.isVisible() and d.box.isEnabled() and d.current()[1] == one, "Cancel stops it and leaves the choice")
d.close_btn.click()
check(not d.isVisible() and not d.picked, "Not now closes it")
d = dialog(None, sets=[], synthetic=("", "None of the tools is set up yet."))
check(not d.go_btn.isEnabled(), "nothing that can be run: the button is greyed")

print(f"\n{'ALL PASSED' if not fails else f'{len(fails)} FAILED'}")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fails else 0)
