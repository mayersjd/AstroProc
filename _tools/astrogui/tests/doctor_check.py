"""The setup check: _tools/doctor.py (the checks and their fixes) and AstroProc's Check setup window.

    python tests/doctor_check.py

Made-up tool folders and answers; no network. The window part needs PySide6 (real Qt, offscreen) and
is skipped without it.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
from collections import namedtuple
from contextlib import redirect_stdout
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.pop("ASTROPROC_HOME", None)
os.environ["ASTROGUI_NO_OPEN"] = "1"
for var in ("ASTRO_GEAR", "ASTRO_SITE"):
    os.environ.pop(var, None)
GUI = Path(__file__).resolve().parent.parent
REAL_TOOLS = GUI.parent
sys.path.insert(0, str(GUI))
sys.path.insert(0, str(REAL_TOOLS))

import doctor  # noqa: E402
from astrogui.core import doctor as core  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def by_name(checks):
    return {c.name: c for c in checks}


tmp = Path(tempfile.mkdtemp(prefix="doctorcheck_"))
tools = tmp / "_tools"
(tools / "astrocore" / "astrocore").mkdir(parents=True)
for f in ("gear.py", "site.py"):
    shutil.copy(REAL_TOOLS / "astrocore" / "astrocore" / f, tools / "astrocore" / "astrocore" / f)


def fake_tool(name, requirements="", info_exit=0):
    folder = tools / name
    (folder / name).mkdir(parents=True)
    (folder / "requirements.txt").write_text(requirements)
    (folder / name / "__init__.py").write_text("")
    (folder / name / "__main__.py").write_text(
        f"import sys\nprint('{{}}')\nif {info_exit}: sys.exit('boom: broken tool')\n")


fake_tool("goodproc")
fake_tool("badproc", "no-such-package-xyz>=1  # a comment\n# another\n")
fake_tool("crashproc", info_exit=1)
fake_tool("bareproc")
overrides = {n: f'"{sys.executable}"' for n in ("goodproc", "badproc", "crashproc")}

twice = tools / "markproc"
twice.mkdir()
(twice / "requirements.txt").write_text('Some-Pkg<2; python_version < "3.12"\nSome-Pkg; python_version >= "3.12"\n')
check(doctor.requirements(twice) == ["Some-Pkg"], "a package listed once per Python version is checked once")
shutil.rmtree(twice)

# ---- tools
envs = doctor.tool_envs(tools, overrides)
check([e.name for e in envs] == ["badproc", "bareproc", "crashproc", "goodproc"],
      "tool folders are found (astrocore, with no requirements of its own to run, isn't one)")
# the Python running these checks may be newer than setup supports (CI runs 3.14 too, #116), so it counts
# as supported here; the warning for an unsupported Python is checked below with a stand-in answer
supported = doctor.PYTHONS_OK
doctor.PYTHONS_OK = supported + [tuple(sys.version_info[:2])]
got = by_name(doctor.check_tools(envs, tools))
doctor.PYTHONS_OK = supported
check(got["goodproc"].status == "ok", f"a tool whose Python has what it needs is ok ({got['goodproc'].detail})")
check(got["badproc"].status == "fail" and "no-such-package-xyz" in got["badproc"].detail,
      "a missing package fails and is named")
check(got["crashproc"].status == "fail" and "broken tool" in got["crashproc"].detail,
      "a tool that doesn't start fails with its message")
check(got["bareproc"].status == "fail" and "setup" in got["bareproc"].fix, "no .venv fails; the fix is setup")
no = by_name(doctor.check_tools([doctor.ToolEnv("goodproc", tools / "goodproc", [str(tmp / "nopython")])], tools))
check(no["goodproc"].status == "fail" and "doesn't run" in no["goodproc"].detail, "a Python that doesn't run fails")
check(doctor.check_tools([], tools)[0].status == "fail", "no tools at all fails")
real = doctor.run
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 12, 1], "missing": ["pytest"], "broken": {}}), "")
one = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))
check([c.status for c in one] == ["ok", "ok"] and "pytest" in one[1].name and "Not needed to process" in one[1].detail,
      "missing pytest is not counted as a problem or a warning (processing doesn't need it)")
two = doctor._one_pytest_line([doctor.Check("Tools", n, "ok", "ready") for n in ("aproc", "bproc")]
                              + [doctor.Check("Tools", f"{n}: pytest", "ok", "not installed", "setup") for n in ("aproc", "bproc")])
check(len(two) == 3 and two[2].status == "ok" and "aproc, bproc" in two[2].detail and "process" in two[2].detail,
      f"tools missing pytest are one line, not one each ({[c.name for c in two]})")
# Python 3.10: too old, with the way to a newer one (#1267)
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 10, 12], "missing": [], "broken": {}}), "")
ten = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))
check(len(ten) == 1 and ten[0].status == "fail" and "3.10.12" in ten[0].detail and "3.11" in ten[0].detail
      and "--only x --rebuild" in ten[0].fix, f"a tool on Python 3.10 fails, and the fix makes its .venv again ({ten})")
own = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"], custom=True))
check(own[0].status == "fail" and "settings" in own[0].fix and "--rebuild" not in own[0].fix,
      f"a Python 3.10 chosen in the settings: the fix is to choose another ({own})")
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 11, 9], "missing": [], "broken": {}}), "")
eleven = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))
check([c.status for c in eleven] == ["ok"], f"a tool on Python 3.11: no warning ({[c.status for c in eleven]})")
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 14, 0], "missing": [], "broken": {}}), "")
check(doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))[0].status == "warn",
      "a Python setup doesn't support is a warning")
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 13, 0], "missing": [],
                                            "broken": {"numpy": "ImportError: DLL load failed"}}), "")
b = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))[0]
check(b.status == "fail" and "DLL load failed" in b.detail, "a package that doesn't load fails")
doctor.run = real

# ---- AstroProc itself with no .venv: fine in a download, a warning in a clone (#1262)
for case, made in (("download", ["AstroProc.exe"]), ("clone", ["AstroProc.exe", ".git"]), ("source only", [])):
    top = tmp / f"top_{case.replace(' ', '_')}"
    (top / "_tools" / "astrogui").mkdir(parents=True)
    for n in made:
        (top / n).mkdir() if n == ".git" else (top / n).write_text("")
    c = doctor.check_tool(doctor.ToolEnv("astrogui", top / "_tools" / "astrogui", None))[0]
    want = "ok" if case == "download" else "warn"
    check(c.status == want and (("ready-made" in c.detail) if want == "ok" else ("setup" in c.fix.lower())),
          f"{case}: AstroProc with no .venv is {want} ({c.status}: {c.detail})")

# ---- disk and library
Usage = namedtuple("Usage", "total used free")
lib = tmp / "Photos"
lib.mkdir()
for free, want in ((500, "ok"), (10, "warn"), (1, "fail")):
    c = by_name(doctor.check_disk(str(lib), tools, usage=lambda p: Usage(1000 * doctor.GB, 0, free * doctor.GB)))  # noqa: B023 (used in this iteration)
    check(c["library disk"].status == want, f"{free} GB free is {want}")
c = by_name(doctor.check_disk(str(lib), tools))
check(c["photo library"].status == "ok" and not list(lib.iterdir()),
      "the library is tested for writing and left as it was (no _processed made)")
check(by_name(doctor.check_disk("", tools))["photo library"].status == "warn", "no library chosen: warning")
check(by_name(doctor.check_disk(str(tmp / "gone"), tools))["photo library"].status == "fail",
      "a library that isn't there fails")

# ---- gear and site
check(doctor.check_gear(tools).status == "warn", "no gear file: warning")
(tools / "astro_gear.json").write_text("{not json")
check(doctor.check_gear(tools).status == "fail", "a broken gear file fails")
shutil.copy(REAL_TOOLS / "sample_data" / "sample_gear.json", tools / "astro_gear.json")
g = doctor.check_gear(tools)
check(g.status == "ok", f"the sample library's gear file is ok ({g.detail})")
check(doctor.check_site(tools).status == "warn", "no site file: warning")
(tools / "astro_site.json").write_text("[1]")
check(doctor.check_site(tools).status == "fail", "a broken site file fails")
shutil.copy(REAL_TOOLS / "astro_site.example.json", tools / "astro_site.json")
s = doctor.check_site(tools)
check(s.status == "ok" and "51." not in s.detail, "a saved site is ok, and its coordinates are never reported")
# each problem named with its place in the file (#228)
gear_data = json.loads((REAL_TOOLS / "sample_data" / "sample_gear.json").read_text(encoding="utf-8"))
gear_data["cameras"][0]["pixle_um"] = 3.76
(tools / "astro_gear.json").write_text(json.dumps(gear_data))
g = doctor.check_gear(tools)
check(g.status == "warn" and "'pixle_um'" in g.detail and "cameras, entry 1" in g.detail,
      f"a key the tools don't use is a warning that says where it is ({g.detail})")
gear_data["cameras"][0]["pixel_um"] = "3.76 um"
(tools / "astro_gear.json").write_text(json.dumps(gear_data))
g = doctor.check_gear(tools)
check(g.status == "fail" and "cameras, entry 1" in g.detail and "should be a number" in g.detail,
      f"a wrong type fails with its place in the file ({g.detail})")
site_data = json.loads((REAL_TOOLS / "astro_site.example.json").read_text(encoding="utf-8"))
first = site_data["sites"][0] if "sites" in site_data else site_data
first["elev"] = 10
(tools / "astro_site.json").write_text(json.dumps(site_data))
s = doctor.check_site(tools)
check(s.status == "warn" and "'elev'" in s.detail, f"an unknown site key is a warning ({s.detail})")
first["latitude"] = str(first["latitude"])
(tools / "astro_site.json").write_text(json.dumps(site_data))
s = doctor.check_site(tools)
check(s.status == "fail" and "latitude is text" in s.detail and "51." not in s.detail,
      f"a mistyped latitude fails, named but never shown ({s.detail})")
shutil.copy(REAL_TOOLS / "sample_data" / "sample_gear.json", tools / "astro_gear.json")
shutil.copy(REAL_TOOLS / "astro_site.example.json", tools / "astro_site.json")

# ---- ASTAP
check(doctor.check_astap([], tools, "")[0].status == "skip", "ASTAP isn't looked for without a tool's Python")
astap = tmp / "astap" / "astap_cli"
astap.parent.mkdir()
astap.write_text("")
fake_tool("deepskyproc")
(tools / "deepskyproc" / "deepskyproc_settings.json").write_text(
    json.dumps({"platesolve": {"astap_path": str(tmp / "nowhere")}}))
envs = [doctor.ToolEnv("deepskyproc", tools / "deepskyproc", [sys.executable])]
check(doctor.astap_settings(envs)[1][0] == "deepskyproc", "a tool's own astap_path is checked too")
doctor.run = lambda *a, **k: (0, json.dumps([["", str(astap)], ["deepskyproc", None]]), "")
a = doctor.check_astap(envs, tools, "")
check(a[0].status == "warn" and "star database" in a[0].detail, "ASTAP without a star database: warning")
check(a[1].status == "warn" and "deepskyproc_settings.json" in a[1].fix, "a wrong astap_path names the file to fix")
(astap.parent / "d50_0101.1476").write_text("")
check(doctor.check_astap(envs, tools, "")[0].status == "ok", "ASTAP with a database is ok")

# which star database each gear setup needs (#1303), with the real astrocore's list and the sample gear
real_stars = doctor._load_module(REAL_TOOLS, "stardb")
real_stars.USUAL = ()
load = doctor._load_module
doctor._load_module = lambda folder, name: real_stars if name == "stardb" else load(REAL_TOOLS, name)
a = doctor.check_astap(envs, tools, "")
check([c.name for c in a[:2]] == ["ASTAP", "star databases for your gear"] and "D50" in a[0].detail, f"ASTAP's row names D50 ({a[0].detail})")
check("ASTAP takes D50 for" in a[1].detail and "Sample 300 mm lens (2.2\u00b0 high)" in a[1].detail.split(";")[0]
      and "D80 is missing for Sample 200 mm lens (0.4\u00b0 high)" in a[1].detail and "not needed for Sample planet" in a[1].detail,
      f"the sample gear: D50 for most, D80 for the smallest field, none for the planet ({a[1].detail})")
(astap.parent / "d80_0101.1476").write_text("")
a = doctor.check_astap(envs, tools, "")
check(a[1].status == "ok" and "ASTAP takes D80 for Sample 200 mm lens" in a[1].detail and not a[1].fix, "with D80 too, each has its own")
(astap.parent / "d80_0101.1476").unlink()
(astap.parent / "d50_0101.1476").unlink()
(astap.parent / "g05_0101.290").write_text("")
wide = {"Lens": 14.0, "SCT": 0.4, "Refractor": 1.5}
fields = doctor.gear_fields
doctor.gear_fields = lambda _t: wide
a = doctor.check_star_databases(astap, doctor.star_databases(astap, tools), tools)
check(a[0].status == "warn" and "ASTAP takes G05 for Lens (14.0\u00b0 high)" in a[0].detail and "D80 is missing for SCT" in a[0].detail
      and "D50 is missing for Refractor" in a[0].detail, f"each setup's own database ({a[0].detail})")
check("Get D80 (about 1.2 GB) from https://www.hnsky.org/astap.htm" in a[0].fix and "Get D50 (about 900 MB)" in a[0].fix
      and str(astap.parent) in a[0].fix, f"with its size, its page and its folder ({a[0].fix})")
doctor.gear_fields = lambda _t: {}
check(doctor.check_star_databases(astap, ["D50"], tools) == [], "no gear: no advice")
doctor.gear_fields, doctor._load_module = fields, load
(astap.parent / "g05_0101.290").unlink()
(astap.parent / "d50_0101.1476").write_text("")
doctor.run = real

# the real probes, with a stand-in astrocore laid out as the real one is (_tools/astrocore/astrocore)
os.environ.pop("ASTROCORE_PATH", None)
pkg = tools / "astrocore" / "astrocore"
(pkg / "__init__.py").write_text("")
(pkg / "platesolve.py").write_text(
    f"def find_astap(settings, library):\n    return settings['platesolve'].get('astap_path') or {str(astap)!r}\n")
(pkg / "skyimage.py").write_text("def _download(url, timeout):\n    return b'\\xff\\xd8\\xff stand-in'\n")
a = doctor.check_astap(envs, tools, "")
check(a[0].status == "ok" and str(astap) in a[0].detail, f"ASTAP is found with the tools' astrocore ({a[0].detail})")
sky = doctor.Service("s", "Sky", ("deepskyproc",), "a test", ("http://127.0.0.1:9/x",), "image", True)
check(doctor.probe_service(sky, envs, tools, 5).status == "ok",
      "sky pictures are asked for the way the tools do (astrocore's certificate fallbacks)")

# ---- online services: what each answer becomes
svc = {s.key: s for s in doctor.SERVICES}
c = doctor.service_check(svc["gaia-deepskyproc"], [["vizier.cds.unistra.fr", "http", "HTTP 404"],
                                                   ["vizier.cfa.harvard.edu", "ok", ""]], "deepskyproc",
                         ["py.exe"], True)
check(c.status == "ok" and "cfa.harvard" in c.detail and "404" in c.detail, "a mirror answering is enough")
for kind, word in (("certificate", "truststore"), ("blocked", "firewall"), ("timeout", "firewall"),
                   ("proxy", "HTTPS_PROXY"), ("dns", "DNS")):
    c = doctor.service_check(svc["horizons"], [["ssd.jpl.nasa.gov", kind, "why"]], "astroplan", ["py.exe"], True)
    check(c.status == "fail" and word in c.fix, f"{kind}: a problem whose fix mentions {word}")
c = doctor.service_check(svc["horizons"], [["h", "http", "HTTP 503"]], "astroplan", ["py"], True)
check(c.status == "warn", "the service's own error is a warning")
c = doctor.service_check(svc["hips2fits"], [["h", "blocked", "refused"]], "astroplan", ["py"], True)
check(c.status == "warn", "the backup sky service is never more than a warning")
c = doctor.service_check(svc["gaia-cometproc"], [["a", "http", "HTTP 404"], ["b", "certificate", "bad"]],
                         "cometproc", ["py"], True)
check(c.status == "fail" and "Certificate" in c.fix, "the reason you can fix wins over a server's error")
# one mirror answered oddly and the others timed out: the computer got through, so the service's trouble, not a
# firewall's (#462)
c = doctor.service_check(svc["gaia-cometproc"], [["vizier.cds.unistra.fr", "http", "HTTP 404"],
                                                 ["vizier.cfa.harvard.edu", "answer", "answered, but not ..."],
                                                 ["vizier.iucaa.in", "timeout", "timed out"],
                                                 ["vizier.nao.ac.jp", "timeout", "timed out"]], "cometproc", ["py"], True)
check(c.status == "warn" and "firewall" not in c.fix and "try again later" in c.fix,
      f"a host that answered at all: no firewall advice ({c.fix})")

# services asking the same addresses go one after the other; the rest at the same time (#462)
import threading  # noqa: E402
live: dict[tuple, int] = {}
overlap: list[tuple] = []
order_seen: list[str] = []
lock = threading.Lock()
_probe = doctor.probe_service


def slow_probe(s, *a):
    with lock:
        live[s.urls] = live.get(s.urls, 0) + 1
        if live[s.urls] > 1:
            overlap.append(s.urls)
    time.sleep(0.2)
    with lock:
        live[s.urls] -= 1
        order_seen.append(s.key)
    return doctor.Check("Online services", s.name, doctor.OK, "fine")


doctor.probe_service = slow_probe
try:
    envs_all = [doctor.ToolEnv(t, tools / t, [sys.executable]) for t in ("deepskyproc", "cometproc", "astroplan")]
    t0 = time.time()
    got = doctor.check_online(envs_all, tools, 5)
    took = time.time() - t0
finally:
    doctor.probe_service = _probe
check(not overlap, "the two Gaia rows never ask the same mirrors at the same moment")
check([c.name for c in got] == [s.name for s in doctor.SERVICES], "the rows keep their order")
check(took < 0.2 * len(doctor.SERVICES) - 0.1, f"other services are still asked at the same time ({took:.1f} s)")

# the real probe against a stand-in server: a mirror without the table repeats the question in its comments, which
# isn't an answer; VizieR's table and an archive's are (#1731)
import http.server  # noqa: E402

ANSWERS = {"/echo": "#\n#INFO request=/echo?-out=RA_ICRS,DE_ICRS\n#\n",
           "/vizier": "#\nRA_ICRS\tDE_ICRS\tGmag\tBP-RP\ndeg\tdeg\tmag\tmag\n", "/archive": "ra,dec,phot_g_mean_mag\r\n56.8,24.1,6.3\r\n"}


class StandIn(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(ANSWERS[self.path].encode())

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
threading.Thread(target=server.serve_forever, daemon=True).start()
saved = {k: os.environ.pop(k) for k in list(os.environ) if k.lower().endswith("_proxy")}
at = f"http://127.0.0.1:{server.server_port}"
for paths, status in ((("/echo",), "warn"), (("/echo", "/vizier"), "ok"), (("/echo", "/archive"), "ok")):
    row = doctor.Service("g", "Gaia", ("nobody",), "a test", tuple(at + p for p in paths), svc["gaia-deepskyproc"].expect)
    c = doctor.probe_service(row, [], tools, 10)
    check(c.status == status, f"Gaia's stars from {' then '.join(paths)}: {c.status}")
os.environ.update(saved)
server.shutdown()
server.server_close()

# the real probe, in a real Python, against a port nothing listens on
dead = doctor.Service("dead", "Dead", ("nobody",), "a test", ("http://127.0.0.1:9/x",), "text:x")
saved = {k: os.environ.pop(k) for k in list(os.environ) if k.lower().endswith("_proxy")}
c = doctor.probe_service(dead, [], tools, 5)
os.environ.update(saved)
check(c.status == "fail" and "firewall" in c.fix and "asked with this Python" in c.detail,
      f"a refused connection is read as blocked ({c.detail})")

# ---- the command line
for t in ("badproc", "crashproc", "bareproc", "deepskyproc"):
    shutil.rmtree(tools / t)
out = io.StringIO()
with redirect_stdout(out):
    code = doctor.main(["--tools", str(tools), "--root", str(lib), "--offline", "--json",
                        "--python", f"goodproc={sys.executable}"])
events = [json.loads(ln) for ln in out.getvalue().splitlines()]
check([e["group"] for e in events if e["event"] == "group"] == doctor.GROUPS, "--json: every group, in order")
check(events[-1]["event"] == "done" and code == (1 if events[-1]["fail"] else 0), "--json ends with the totals")
(tools / "astro_gear.json").write_text("{")
with redirect_stdout(io.StringIO()) as out:
    code = doctor.main(["--tools", str(tools), "--root", str(lib), "--offline"])
check(code == 1 and "[FAIL] gear file" in out.getvalue() and "fix:" in out.getvalue(),
      "a problem gives exit code 1 and its fix in the text")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(json.dumps({"library": str(lib)}))
with redirect_stdout(io.StringIO()) as out:
    doctor.main(["--tools", str(tools), "--offline"])
check(str(lib) in out.getvalue(), "without --root, the library chosen in AstroProc is checked")

# ---- AstroProc's side
shutil.copy(REAL_TOOLS / "doctor.py", tools / "doctor.py")
argv = core.command(tools, "", {"goodproc": "py -3.13"}, online=False, python=[sys.executable])
check("--offline" in argv and "goodproc=py -3.13" in argv and argv[argv.index("--root") + 1] == "",
      "AstroProc passes its library, Pythons and the online choice")
try:
    core.command(tmp, "", python=["x"])
    check(False, "a tools folder without doctor.py says so")
except core.DoctorUnavailable as e:
    check("doctor.py" in str(e), "a tools folder without doctor.py says so")
text = core.report_text([{"group": "Tools", "name": "a", "status": "fail", "detail": "d", "fix": "f"}], "s", "1")
check("[Problem] a: d" in text and "Fix: f" in text, "the copied report holds the result and the fix")

events, done = [], []
r = core.DoctorRun(core.command(tools, str(lib), online=False, python=[sys.executable]), tools,
                   events.append, done.append)
r.start()
r.thread.join(60)
check(done == [""] and events and events[-1]["event"] == "done", "a run reads every answer")
done = []
r = core.DoctorRun([sys.executable, "-c", "raise SystemExit('nope')"], tools, events.append, done.append)
r.start()
r.thread.join(60)
check(len(done) == 1 and "nope" in done[0], "a check that stops early says why")

# ---- the window
try:
    from PySide6.QtWidgets import QApplication, QPushButton
except ImportError:
    print("SKIP: PySide6 is not installed (the window part)")
else:
    app = QApplication.instance() or QApplication([])
    from astrogui.ui.main_window import MainWindow
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"tools_dir": str(tools), "library": str(lib)}))

    def wait(cond, secs=60):
        end = time.time() + secs
        while not cond() and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        return cond()

    w = MainWindow()
    check(w.check_action.text() == "Check setup", "the toolbar has Check setup")
    w.check_action.trigger()
    d = w.doctor_dialog
    d.online.setChecked(False)
    d.stop()
    d.start()
    check(d.running and not d.again.isEnabled(), "while checking, Check again waits")
    check(wait(lambda: not d.running), "the check finishes")
    check(d.tree.topLevelItemCount() == len(doctor.GROUPS), "results are grouped")
    check(d.status.text() == d.summary_text and d.summary_text, "the totals are shown")
    first = next(c for c in d.checks if c["status"] == "fail")
    check(d.detail.toPlainText().startswith(first["name"] + ":") and "How to fix it" in d.detail.toPlainText(),
          "the first problem is picked, with its fix")
    d.copy.click()
    check("gear file" in QApplication.clipboard().text(), "Copy report puts the results on the clipboard")
    n = len(d.checks)
    d.again.click()
    check(wait(lambda: not d.running) and len(d.checks) == n, "Check again starts afresh")
    d.again.click()
    d.close()
    check(not d.running and d.run is None, "closing stops a running check")
    w.check_action.trigger()
    check(w.doctor_dialog is d and wait(lambda: not d.running), "opening it again reuses the window and checks")
    d.resize(420, 400)
    app.processEvents()
    check(d.minimumSizeHint().width() <= 420, f"the window can be narrow ({d.minimumSizeHint().width()} px)")
    check(any(b.text() == "Close" for b in d.findChildren(QPushButton)), "it has a Close button")
    d.close()
    w.close()

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
