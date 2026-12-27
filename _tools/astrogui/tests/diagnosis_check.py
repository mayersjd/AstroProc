"""The picture check in the Results tab (#1249): a run's diagnosis.json files are found and their findings shown,
the settings they name are merged (one set differently by two pictures is left out and said), and Finish again
with these… asks first, then queues one run from finish with those settings over the Run tab's, unstarted.

    QT_QPA_PLATFORM=offscreen python tests/diagnosis_check.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("ASTROGUI_HOME", tempfile.mkdtemp(prefix="astrogui_home_"))

from astrogui.core import diagnosis as D  # noqa: E402

fails: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


def finding(kind, setting=None, now=None, to=None):
    f = {"kind": kind, "level": "change" if setting else "info", "group": "natural", "message": f"{kind} seen."}
    if setting:
        f.update(setting=f"finish.{setting}", now=now, to=to)
    return f


def write_diag(folder: Path, findings: list, look="natural") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / D.FILE
    p.write_text(json.dumps({"format": 1, "kind": "picture", "look": look, "findings": findings}), encoding="utf-8")
    (folder / "diagnosis.md").write_text("# Why\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------- core
base = Path(tempfile.mkdtemp(prefix="diagnosis_check_"))
lib = base / "Photos"
run = lib / "_processed" / "M1" / "combined_processed-20261201-2000_v9.9"
write_diag(run / "300mm" / "finished", [finding("gradient", "background_degree", 2, 3),
                                        finding("soft_stars")])
write_diag(run / "600mm" / "finished", [finding("banding", "deband", False, True),
                                        finding("gradient", "background_degree", 2, 4)])
(run / "session.json").write_text(json.dumps({"tool": "fakeproc", "source": str(lib / "M1")}), encoding="utf-8")
(lib / "M1").mkdir(parents=True)

found = D.find(run)
check([d.picture for d in found] == ["300mm, natural", "600mm, natural"], f"both optics' checks found ({[d.picture for d in found]})")
ch = D.all_changes(found)
check(ch == {"finish": {"deband": True}, "_differ": ["background_degree"]},
      f"the settings merged; one wanted differently by two pictures left out and named ({ch})")
check(D.finding_text(found[0].findings[0]).endswith("Change finish.background_degree from 2 to 3."),
      "a finding says the setting to change")
check(D.source_of(run) == str(lib / "M1"), "the run's photo folder from session.json")
job = D.rerun_job("fakeproc", str(lib / "M1"), {"finish": {"saturation": 1.4, "deband": False}, "stack": {"x": 1}},
                  {"finish": {"deband": True}}, "My profile")
check(job.start_stage == "finish" and job.config == {"finish": {"saturation": 1.4, "deband": True}, "stack": {"x": 1}}
      and job.command == "run", "the run starts at finish, with the changes over the Run tab's settings")
check(D.find(base / "nowhere") == [], "no folder, no check")
bad = base / "bad" / "finished"
bad.mkdir(parents=True)
(bad / D.FILE).write_text("{not json", encoding="utf-8")
check(D.find(base / "bad") == [], "a file that can't be read is left out")


# ---------------------------------------------------------------- the Results tab and the window
def window_part() -> None:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("SKIP: PySide6 is not installed (the window part)")
        return
    app = QApplication.instance() or QApplication([])
    from astrogui.ui import main_window
    tools = base / "_tools"
    shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc")
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"library": str(lib), "tour_seen": True, "tools_dir": str(tools)}), encoding="utf-8")
    w = main_window.MainWindow()
    deadline = time.time() + 60
    while (w._loading or "fakeproc" not in w.tools) and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    rp = w.results_panel
    rp.set_root(lib / "_processed")
    rp.show_folder(run)
    app.processEvents()
    text = rp.diag_lab.text()
    check(not rp.diag_box.isHidden() and "300mm, natural" in text and "Change finish.deband from False to True" in text,
          "the Results tab shows each picture's findings")
    check(not rp.diag_rerun.isHidden(), "with Finish again with these…")
    asked, got = [], []
    w.finish_again = (lambda req, real=w.finish_again: got.append(real(req, ask=lambda t: asked.append(t) or False)))
    rp.rerun_requested.disconnect()
    rp.rerun_requested.connect(w.finish_again)
    before = len(w.queue.jobs)
    rp.request_rerun()
    check(got == [None] and len(w.queue.jobs) == before and "finish.deband: True" in asked[0]
          and "background_degree" in asked[0], "it asks first, naming the changes and what was left out; Not now "
          "queues nothing")
    job = main_window.MainWindow.finish_again(w, {"tool": "fakeproc", "root": str(lib / "M1"),
                                                  "changes": {"finish": {"deband": True}}, "run": str(run)},
                                              ask=lambda t: True)
    added = w.queue.jobs[before:]
    check(job is not None and len(added) == 1 and added[0].start_stage == "finish" and added[0].status == "queued"
          and (added[0].config or {}).get("finish", {}).get("deband") is True,
          "after Add to the queue, one unstarted run from finish with the change")
    empty = lib / "_processed" / "M2" / "2026-12-02_processed-20261202-2000_v9.9"
    write_diag(empty / "finished", [])
    rp.show_folder(empty)
    check(rp.diag_box.isHidden(), "a check that found nothing shows no box")
    write_diag(empty / "finished", [finding("soft_stars")])
    rp.show_folder(empty)
    check(not rp.diag_box.isHidden() and rp.diag_rerun.isHidden(),
          "findings that name no setting are shown without Finish again")
    w.queue.shutdown()
    w.close()


window_part()

print()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
