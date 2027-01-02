#!/usr/bin/env python3
"""Setup check ("doctor"): look at what a run quietly depends on, and name the fix for each problem.

    python doctor.py                    everything
    python doctor.py --offline          skip the online services
    python doctor.py --root D:\\Photos   the photo library (default: the one chosen in AstroProc)
    python doctor.py --json             one JSON object per line (what AstroProc's Check setup reads)

Double-click doctor.bat (Windows) or run ./doctor.sh instead: they use a tool's own Python, so
nothing needs to be installed besides what setup made.

It checks:
  * each tool's .venv: it exists, its Python version, every package in requirements.txt imports,
    pytest (for run_all_tests), and the tool starts;
  * ASTAP, and the star database each of your gear setups needs (plate solving; optional);
  * free disk space and that the photo library can be written to;
  * the shared gear and site files;
  * whether the online services answer from this computer, asked with the same Python and the same
    certificates as the tool that uses them (a firewall or antivirus can block one and not another).

Nothing is changed or installed (a small file is written to the library and removed at once, to see
that results can be saved there). Only the standard library is needed here.

Exit code: 0 nothing failed (there may be warnings), 1 something failed, 2 bad arguments.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent          # the tools folder, _tools
WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if WINDOWS else 0

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
GROUPS = ["Tools", "Plate solving", "Disk and library", "Gear and site", "Online services"]

PYTHONS_OK = [(3, 11), (3, 12), (3, 13)]       # what setup_all.py supports
GB = 1024 ** 3
DISK_FAIL_GB, DISK_WARN_GB = 2.0, 20.0

# requirements.txt names whose import name differs
IMPORT_NAMES = {"pillow": "PIL", "opencv-python-headless": "cv2", "pyside6-essentials": "PySide6",
                "imageio-ffmpeg": "imageio_ffmpeg"}
NO_TESTS = {"astrogui"}                  # setup puts pytest in every other tool's .venv


@dataclass
class Check:
    group: str
    name: str
    status: str
    detail: str
    fix: str = ""


def setup_name() -> str:
    """The one-click setup for this system, as found in the AstroProc folder (#1275)."""
    if WINDOWS:
        return "Windows\\setup.bat"
    return "macOS/setup.command" if sys.platform == "darwin" else "./Linux/setup.sh"


def run_setup() -> str:
    return f"Run {setup_name()} in the AstroProc folder (the one holding _tools)."


# --------------------------------------------------------------------------- AstroProc's settings
def app_data_dir() -> Path:
    """AstroProc's own data folder (as astrogui/core/paths.py finds it)."""
    for var in ("ASTROPROC_HOME", "ASTROGUI_HOME"):
        if os.environ.get(var):
            return Path(os.environ[var])
    if WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "AstroProc"
    return Path.home() / ".config" / "AstroProc"


def app_settings() -> dict:
    try:
        data = json.loads((app_data_dir() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def split_command(text: str) -> list[str]:
    parts = shlex.split(text, posix=False)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


# --------------------------------------------------------------------------- running things
def child_env() -> dict:
    env = dict(os.environ)
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        env.pop(k, None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run(argv: list[str], cwd: Path | None = None, timeout: float = 90) -> tuple[int, str, str]:
    """(exit code, stdout, stderr); -1 when it couldn't start or took too long."""
    try:
        r = subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, env=child_env(), creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return -1, "", f"no answer within {timeout:.0f} s"
    except OSError as e:
        return -1, "", str(e)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def json_line(text: str):
    """The last line of `text` that is a JSON object or list (other output may come before it)."""
    for line in reversed(text.strip().splitlines()):
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


# --------------------------------------------------------------------------- tools
@dataclass
class ToolEnv:
    name: str
    folder: Path
    python: list[str] | None          # None: no .venv and no Python set for it
    custom: bool = False


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def tool_envs(tools_dir: Path, overrides: dict[str, str]) -> list[ToolEnv]:
    """Every folder in tools_dir with a requirements.txt and its own package or program (astrocore
    has no .venv: the tools built on it carry its packages)."""
    out = []
    if not tools_dir.is_dir():
        return out
    for folder in sorted(tools_dir.iterdir(), key=lambda p: p.name.lower()):
        if (not folder.is_dir() or folder.name.startswith((".", "_")) or folder.name == "astrocore"
                or not (folder / "requirements.txt").is_file()):
            continue
        override = (overrides.get(folder.name) or "").strip()
        if override:
            out.append(ToolEnv(folder.name, folder, split_command(override), True))
        else:
            vp = venv_python(folder)
            out.append(ToolEnv(folder.name, folder, [str(vp)] if vp.exists() else None))
    return sorted(out, key=lambda t: t.name == "astrogui")


def requirements(folder: Path) -> list[str]:
    try:
        lines = (folder / "requirements.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if ln and not ln.startswith("-"):
            out.append(re.split(r"[<>=!~;\[ ]", ln, maxsplit=1)[0].strip())
    return list(dict.fromkeys(d for d in out if d))     # once each, though markers repeat a name


# run inside the tool's Python: argv = [[distribution, import name], ...]
_PACKAGE_PROBE = r"""
import importlib, json, sys
from importlib.metadata import version, PackageNotFoundError
out = {"python": list(sys.version_info[:3]), "missing": [], "broken": {}}
for dist, mod in json.loads(sys.argv[1]):
    try:
        version(dist)
    except PackageNotFoundError:
        out["missing"].append(dist)
        continue
    if mod:
        try:
            importlib.import_module(mod)
        except BaseException as e:
            out["broken"][dist] = "%s: %s" % (type(e).__name__, e)
print(json.dumps(out))
"""


BUILT_PROGRAMS = ("AstroProc.exe", "AstroProc.app", "AstroProc")   # what the build leaves at the top (setup_all.exe_name)


def ready_made(top: Path) -> bool:
    """A downloaded release: the built program at the top of the AstroProc folder, and not a git clone. It brings
    AstroProc ready-made and is updated by downloading the next release, so the window needs no .venv (#1262)."""
    return not (top / ".git").exists() and any((top / n).exists() for n in BUILT_PROGRAMS)


def _no_venv(env: ToolEnv, gui: bool) -> list[Check]:
    """A tool with no Python to run it: for AstroProc itself fine in a download and a warning in a clone, a failure
    for any other tool."""
    g, name = "Tools", env.name
    if gui:
        if ready_made(env.folder.parent.parent):
            return [Check(g, name, OK, "ready-made program; update it by downloading the next release.")]
        return [Check(g, name, WARN, "no .venv: AstroProc can't be rebuilt after an update.", run_setup())]
    return [Check(g, name, FAIL, "no .venv: its packages aren't set up.",
                  run_setup() + " Or pick the tool in AstroProc and click Set up environment.")]


def _package_checks(env: ToolEnv, info: dict, version: str, again: str, gui: bool) -> list[Check]:
    """A failure when the tool's packages are missing or don't load, or when the tool doesn't start."""
    g, name = "Tools", env.name
    missing = [d for d in info["missing"] if d != "pytest"]
    out_checks: list[Check] = []
    if missing or info["broken"]:
        parts = []
        if missing:
            parts.append("missing " + ", ".join(missing))
        parts += [f"{d} doesn't load ({why})" for d, why in info["broken"].items()]
        out_checks.append(Check(g, name, FAIL, f"Python {version}: " + "; ".join(parts) + ".", again))
    elif not gui and (env.folder / name / "__main__.py").exists():
        code, out, err = run(env.python + ["-m", name, "info"], env.folder)
        if code != 0:
            out_checks.append(Check(g, name, FAIL, f"Python {version}: the tool doesn't start: "
                                    f"{last_line(err) or f'exit {code}'}",
                                    "Update the whole _tools folder together (git pull), then " + again))
    return out_checks


def _python_check(env: ToolEnv, info: dict, version: str) -> list[Check]:
    """A Python that is too old for the tools fails (#1267), one that setup doesn't support is a warning, else the tool's
    Python is ready."""
    g, name = "Tools", env.name
    if tuple(info["python"][:2]) < PYTHONS_OK[0]:
        return [Check(g, name, FAIL, f"Python {version}: AstroProc 2.0.0 and newer need Python 3.11 or newer.",
                      "Choose a newer Python for it in AstroProc settings, or clear that to use the .venv." if env.custom
                      else f"Run setup again: it makes the tool's environment again. Or setup_all.py --only {name} --rebuild")]
    if tuple(info["python"][:2]) not in PYTHONS_OK:
        return [Check(g, name, WARN, f"Python {version}: setup supports 3.11 to 3.13.",
                      f"setup_all.py --only {name} --rebuild")]
    what = "Python set in AstroProc settings" if env.custom else ".venv"
    return [Check(g, name, OK, f"{what} ready (Python {version}).")]


def check_tool(env: ToolEnv) -> list[Check]:
    g, name = "Tools", env.name
    gui = name == "astrogui"
    if env.python is None:
        return _no_venv(env, gui)
    again = ("Check the Python set for it in AstroProc settings (or clear it to use the .venv)." if env.custom
             else run_setup() + f" If that doesn't help: setup_all.py --only {name} --rebuild.")
    dists = requirements(env.folder)
    wanted = [[d, IMPORT_NAMES.get(d.lower(), d.lower().replace("-", "_"))] for d in dists]
    if name not in NO_TESTS:
        wanted.append(["pytest", ""])
    code, out, err = run(env.python + ["-c", _PACKAGE_PROBE, json.dumps(wanted)], env.folder)
    info = json_line(out) if code == 0 else None
    if not isinstance(info, dict):
        return [Check(g, name, FAIL, f"its Python doesn't run: {last_line(err) or f'exit {code}'}", again)]
    version = ".".join(map(str, info["python"]))
    out_checks = _package_checks(env, info, version, again, gui)
    if not out_checks:
        out_checks += _python_check(env, info, version)
    if "pytest" in info["missing"]:
        # OK, not a warning: only AstroProc's own tests use it, so it was counted as a problem that wasn't one
        out_checks.append(Check(g, f"{name}: pytest", OK, "not installed. Not needed to process: only AstroProc's own "
                                "tests (run_all_tests) use it.", run_setup()))
    return out_checks


def _one_pytest_line(checks: list[Check]) -> list[Check]:
    """The tools that miss pytest as one line, not one per tool (seven for a setup without tests): only
    AstroProc's own tests need it."""
    missing = [c for c in checks if c.name.endswith(": pytest")]
    if len(missing) < 2:
        return checks
    names = ", ".join(c.name[:-len(": pytest")] for c in missing)
    first = checks.index(missing[0])
    rest = [c for c in checks if c not in missing]
    rest.insert(first, Check(missing[0].group, "pytest (AstroProc's own tests)", OK,
                             f"not installed for {names}. Not needed to process: only running AstroProc's own "
                             "tests needs it.", missing[0].fix))
    return rest


def check_tools(envs: list[ToolEnv], tools_dir: Path) -> list[Check]:
    if not envs:
        return [Check("Tools", "tools folder", FAIL, f"no tools found in {tools_dir}.",
                      "Set the tools folder (_tools in the AstroProc folder) in AstroProc settings.")]
    with ThreadPoolExecutor(max_workers=len(envs)) as ex:
        return _one_pytest_line([c for checks in ex.map(check_tool, envs) for c in checks])


def python_for(envs: list[ToolEnv], *names: str) -> tuple[str, list[str], bool]:
    """(tool name, its Python, True) for the first of `names` that has one; else this Python."""
    by = {e.name: e for e in envs}
    for n in names:
        if n in by and by[n].python:
            return n, by[n].python, True
    return "doctor", [sys.executable], False


# --------------------------------------------------------------------------- ASTAP
# run inside a tool's Python with astrocore: argv = tools folder, library, [settings sections]
_ASTAP_PROBE = r"""
import json, os, sys
# astrocore as the tools find it: ASTROCORE_PATH, else the folder beside them
sys.path.insert(0, os.environ.get("ASTROCORE_PATH") or os.path.join(sys.argv[1], "astrocore"))
from astrocore.platesolve import find_astap
lib = sys.argv[2] or None
print(json.dumps([[who, find_astap({"platesolve": ps}, lib)] for who, ps in json.loads(sys.argv[3])]))
"""
ASTAP_URL = "https://www.hnsky.org/astap.htm"


def astap_settings(envs: list[ToolEnv]) -> list[tuple[str, dict]]:
    """The default search, plus each tool whose settings file names its own astap_path."""
    out: list[tuple[str, dict]] = [("", {})]
    for e in envs:
        f = e.folder / f"{e.name}_settings.json"
        try:
            ps = json.loads(f.read_text(encoding="utf-8")).get("platesolve") or {}
            if ps.get("astap_path"):
                out.append((e.name, {"astap_path": ps["astap_path"]}))
        except (OSError, ValueError, AttributeError):
            continue
    return out


def star_databases(astap: Path, tools_dir: Path) -> list[str]:
    """Names of the ASTAP star databases (D50, G05 ...) beside the program or in its usual places."""
    try:
        return _load_module(tools_dir, "stardb").installed(astap)
    except Exception:  # noqa: BLE001 - an older astrocore: any database counts, unnamed
        return sorted({f.name.split("_")[0].upper() for f in astap.parent.glob("*_*.*") if f.suffix in (".1476", ".290")})


def gear_fields(tools_dir: Path) -> dict[str, float]:
    """Each gear setup's field height in degrees, the short side of its sensor; those that can't be worked out left out."""
    path = Path(os.environ.get("ASTRO_GEAR") or tools_dir / "astro_gear.json")
    try:
        mod = _load_module(tools_dir, "gear")
        setups = mod.setups(mod.load(path)) if path.is_file() else []
    except Exception:  # noqa: BLE001 - the gear file's own check says what is wrong with it
        return {}
    return {s.name: math.degrees(2 * math.atan(min(s.sensor_mm) / 2 / s.focal_mm)) for s in setups
            if s.sensor_mm and s.focal_mm}


def check_star_databases(astap: Path, have: list[str], tools_dir: Path) -> list[Check]:
    """Which star database each gear setup's field needs, and how to get the ones that are missing (#1303)."""
    name = "star databases for your gear"
    try:
        db = _load_module(tools_dir, "stardb")
        fields = gear_fields(tools_dir)
        got = db.for_gear(fields, have)
    except Exception:  # noqa: BLE001 - an older astrocore has no list of them
        return []
    if not fields:
        return []
    size = lambda s: f"{s} ({fields[s]:.1f}\u00b0 high)"                                                  # noqa: E731
    said = [f"ASTAP takes {n} for {', '.join(size(s) for s, m in got['suits'].items() if m == n)}"
            for n in sorted(set(got["suits"].values()))]
    lacks: dict[str, tuple[dict, list[str]]] = {}
    for s, row in got["lacks"].items():
        lacks.setdefault(row["name"], (row, []))[1].append(size(s))
    said += [f"{n} is missing for {', '.join(who)}" for n, (_row, who) in lacks.items()]
    if got["small"]:
        said.append(f"not needed for {', '.join(got['small'])}: a field that small is for planets, the Moon or the Sun")
    text = "; ".join(said)
    text = text[:1].upper() + text[1:] + "."
    if not lacks:
        return [Check("Plate solving", name, OK, text)]
    return [Check("Plate solving", name, WARN, text, " ".join(db.how_to_get(row, astap) for row, _who in lacks.values()))]


def check_astap(envs: list[ToolEnv], tools_dir: Path, library: str) -> list[Check]:
    g = "Plate solving"
    who, python, own = python_for(envs, "deepskyproc", "cometproc")
    if not own:
        return [Check(g, "ASTAP", SKIP, "not checked: deepskyproc and cometproc have no Python yet.", run_setup())]
    wanted = astap_settings(envs)
    code, out, err = run(python + ["-c", _ASTAP_PROBE, str(tools_dir), library, json.dumps(wanted)])
    found = json_line(out) if code == 0 else None
    if not isinstance(found, list):
        return [Check(g, "ASTAP", WARN, f"couldn't look for it: {last_line(err) or f'exit {code}'}",
                      f"Fix {who} above, then check again.")]
    checks = []
    for tool, path in found:
        name = f"ASTAP ({tool} settings)" if tool else "ASTAP"
        if not path:
            fix = (f"Correct or remove platesolve.astap_path in {tool}_settings.json." if tool else
                   f"Optional: install ASTAP and a star database from {ASTAP_URL}, or set platesolve.astap_path.")
            checks.append(Check(g, name, WARN, "not found: no plate solve, so no photometric colour and some "
                                "sky checks are skipped.", fix))
            continue
        dbs = star_databases(Path(path), tools_dir)
        advice = check_star_databases(Path(path), dbs, tools_dir)
        if dbs:
            checks.append(Check(g, name, OK, f"{path} (star database: {', '.join(dbs)})."))
        elif advice and advice[0].status == WARN:             # which one, and how to get it, comes next
            checks.append(Check(g, name, WARN, f"{path}, but no star database was found for it.",
                                "Get the one named below."))
        else:
            checks.append(Check(g, name, WARN, f"{path}, but no star database was found for it.",
                                f"Download a star database (D50, say) from {ASTAP_URL} and install it into "
                                "ASTAP's folder."))
        checks += advice
    return checks


# --------------------------------------------------------------------------- disk and library
def _disk(name: str, path: Path, usage=shutil.disk_usage) -> Check:
    g = "Disk and library"
    try:
        u = usage(path)
    except OSError as e:
        return Check(g, name, WARN, f"free space unknown for {path}: {e}")
    free = u.free / GB
    text = f"{free:.0f} GB free of {u.total / GB:.0f} GB ({path})." if free >= 10 else \
        f"{free:.1f} GB free of {u.total / GB:.0f} GB ({path})."
    if free < DISK_FAIL_GB:
        return Check(g, name, FAIL, text, "Free some space: a run writes gigabytes of stacks and caches.")
    if free < DISK_WARN_GB:
        return Check(g, name, WARN, text, "A large night can need more than this: free some space.")
    return Check(g, name, OK, text)


def _writable(folder: Path) -> str:
    """"" when a file can be made in `folder`, else why not."""
    try:
        fd, p = tempfile.mkstemp(prefix=".astroproc_check_", dir=folder)
        os.close(fd)
        os.remove(p)
    except OSError as e:
        return str(e)
    return ""


def check_disk(library: str, tools_dir: Path, usage=shutil.disk_usage) -> list[Check]:
    g = "Disk and library"
    checks = []
    lib = Path(library) if library else None
    if lib is None:
        checks.append(Check(g, "photo library", WARN, "not chosen yet.",
                            "Choose it in AstroProc settings (or give --root)."))
    elif not lib.is_dir():
        checks.append(Check(g, "photo library", FAIL, f"{lib} doesn't exist (a drive not connected?).",
                            "Connect the drive, or choose the library again in AstroProc settings."))
    else:
        target = lib / "_processed" if (lib / "_processed").is_dir() else lib
        why = _writable(target)
        if why:
            checks.append(Check(g, "photo library", FAIL, f"results can't be written to {target}: {why}",
                                "Give your account write access to it (Windows: also check Controlled folder "
                                "access in Windows Security), or choose another library."))
        else:
            checks.append(Check(g, "photo library", OK, f"{lib} can be written to."))
        checks.append(_disk("library disk", lib, usage))
    try:
        same = lib is not None and lib.is_dir() and os.stat(lib).st_dev == os.stat(tools_dir).st_dev
    except OSError:
        same = False
    if not same and tools_dir.is_dir():
        checks.append(_disk("tools disk", tools_dir, usage))
    temp = Path(tempfile.gettempdir())
    try:
        seen = {os.stat(p).st_dev for p in (lib, tools_dir) if p and p.is_dir()}
        if os.stat(temp).st_dev not in seen:
            checks.append(_disk("temporary files disk", temp, usage))
    except OSError:
        pass
    return checks


# --------------------------------------------------------------------------- gear and site
def _load_module(tools_dir: Path, name: str):
    """astrocore's gear or site module, loaded from its file (both need only the standard library)."""
    src = tools_dir / "astrocore" / "astrocore" / f"{name}.py"
    if not src.is_file():
        raise ImportError(f"{src} is missing")
    mod_name = f"doctor_astrocore_{name}"
    spec = importlib.util.spec_from_file_location(mod_name, src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def check_gear(tools_dir: Path) -> Check:
    g = "Gear and site"
    path = Path(os.environ.get("ASTRO_GEAR") or tools_dir / "astro_gear.json")
    try:
        mod = _load_module(tools_dir, "gear")
        if not path.is_file():
            return Check(g, "gear file", WARN, f"none yet ({path}).",
                         "Add your cameras, optics and setups in AstroProc's Gear tab.")
        data = mod.load(path)
        # field by field, with where each is in the file (#228); an older astrocore has only validate()
        found = mod.read_problems(path) if hasattr(mod, "read_problems") else {"errors": mod.validate(data),
                                                                                 "unknown": []}
    except Exception as e:  # noqa: BLE001 - unreadable file, broken module
        return Check(g, "gear file", FAIL, f"can't be read: {e}",
                     "Fix the file (the message says where), restore a copy, or update _tools.")
    if found["errors"]:
        return Check(g, "gear file", FAIL, _listed(found["errors"]),
                     "Correct these in AstroProc's Gear tab and save, or in the file at the places named.")
    if found["unknown"]:
        return Check(g, "gear file", WARN, "keys the tools don't use: " + _listed(found["unknown"]),
                     "Check them for typing mistakes in the gear file; the tools ignore them.")
    n = len(data.get("setups") or [])
    if not n:
        return Check(g, "gear file", WARN, "no gear setups: image scales can't be checked.",
                     "Add a setup in AstroProc's Gear tab.")
    return Check(g, "gear file", OK, f"{n} setup{'s' if n != 1 else ''} ({path}).")


def _listed(problems: list[str], most: int = 5) -> str:
    return "; ".join(problems[:most]) + (f" (and {len(problems) - most} more)" if len(problems) > most else "")


def check_site(tools_dir: Path) -> Check:
    g = "Gear and site"
    path = Path(os.environ.get("ASTRO_SITE") or tools_dir / "astro_site.json")
    fix = "Fix it in AstroProc's Site tab, or delete the file and enter your site again."
    try:
        mod = _load_module(tools_dir, "site")
        # field by field, with where each is in the file (#228); an older astrocore has only load_all()
        found = mod.read_problems(path) if hasattr(mod, "read_problems") else {"errors": [], "unknown": []}
        if found["errors"]:
            return Check(g, "site file", FAIL, _listed(found["errors"]), fix)
        data = mod.load_all(path)
    except Exception as e:  # noqa: BLE001
        return Check(g, "site file", FAIL, f"can't be read: {e}", fix)
    if found["unknown"]:
        return Check(g, "site file", WARN, "keys the tools don't use: " + _listed(found["unknown"]),
                     "Check them for typing mistakes in the site file; the tools ignore them.")
    sites = [s for s in data["sites"] if s.get("latitude") is not None and s.get("longitude") is not None]
    if not sites:
        return Check(g, "site file", WARN, "no observing site: the planner and the eclipse, Sun and Moon "
                     "tools can't place things in your sky.", "Enter it in AstroProc's Site tab.")
    # never the coordinates: this report gets pasted into bug reports
    return Check(g, "site file", OK, f"{len(sites)} site{'s' if len(sites) != 1 else ''} saved.")


# --------------------------------------------------------------------------- online services
@dataclass
class Service:
    key: str
    name: str
    tools: tuple[str, ...]          # asked with the first of these tools' Python
    used_for: str
    urls: tuple[str, ...]           # any one answering is enough
    expect: str                     # "text:<needle>" (or several, with | between: any of them), "image" or "json:<key>"
    fallback_certs: bool = False    # the tool also tries other certificate stores (astrocore.skyimage)
    backup_only: bool = False


_VIZIER_Q = ("/viz-bin/asu-tsv?-source=I%2F355%2Fgaiadr3&-out=RA_ICRS%2CDE_ICRS%2CGmag%2CBP-RP"
             "&-c=56.75000+%2B24.11670&-c.rd=0.1000&-out.max=1&Gmag=%3C9.0")
# the servers that astrocore.gaia asks, in its order (test_gaia_mirrors.py checks): VizieR's mirrors with Gaia's table,
# the archives that aren't VizieR's, and the mirrors with the nebula lists
VIZIER_HOSTS = ("vizier.cds.unistra.fr", "vizier.cfa.harvard.edu", "vizier.idia.ac.za", "vizier.iucaa.in", "vizier.nao.ac.jp")
LIST_HOSTS = (*VIZIER_HOSTS[:3], "vizier.china-vo.org", *VIZIER_HOSTS[3:])
_ADQL_Q = ("?REQUEST=doQuery&LANG=ADQL&FORMAT=csv&QUERY=SELECT+TOP+1+ra%2C+dec%2C+phot_g_mean_mag+FROM+{table}+WHERE+"
           "1%3DCONTAINS%28POINT%28%27ICRS%27%2C+ra%2C+dec%29%2C+CIRCLE%28%27ICRS%27%2C+56.75%2C+24.1167%2C+0.1%29%29"
           "+AND+phot_g_mean_mag+%3C+9.0")
ARCHIVE_URLS = ("https://gea.esac.esa.int/tap-server/tap/sync" + _ADQL_Q.format(table="gaiadr3.gaia_source"),
                "https://dc.zah.uni-heidelberg.de/tap/sync" + _ADQL_Q.format(table="gaia.dr3lite"))
_GAIA_URLS = tuple(f"https://{h}{_VIZIER_Q}" for h in VIZIER_HOSTS)
GAIA_URLS = (*_GAIA_URLS[:2], *ARCHIVE_URLS, *_GAIA_URLS[2:])
_LIST_Q = "/viz-bin/asu-tsv?-source=VII%2F20%2Fcatalog&-out=Sh2%2CDiam&-out.max=1"
_SKYVIEW_Q = ("?Position=83.822000%2C-5.391000&Survey=DSS2+Red&Pixels=32&Size=0.500000&Projection=Tan"
              "&Coordinates=J2000&Rotation=0&Return=JPEG")
_HIPS_Q = ("?hips=CDS%2FP%2FDSS2%2Fcolor&width=32&height=32&fov=0.500000&projection=TAN&coordsys=icrs"
           "&ra=83.822000&dec=-5.391000&rotation_angle=0&format=jpg")

SERVICES = [
    # the needles are the tables' header lines: an answer's comments repeat the question, column names and all
    *[Service(f"gaia-{t}", f"Gaia's stars, from {t}", (t,),
              "star colours and magnitudes (deep-sky photometric colour, comet photometry)",
              GAIA_URLS, "text:\nRA_ICRS\tDE_ICRS|ra,dec,phot_g_mean_mag")
      for t in ("deepskyproc", "cometproc")],
    Service("vizier", "VizieR's nebula lists", ("deepskyproc", "cometproc"), "the nebula names on charts",
            tuple(f"https://{h}{_LIST_Q}" for h in LIST_HOSTS), "text:\nSh2\tDiam"),
    Service("skyview", "NASA SkyView", ("astroplan",), "the framing preview's sky picture",
            ("https://skyview.gsfc.nasa.gov/current/cgi/runquery.pl" + _SKYVIEW_Q,), "image", True),
    Service("hips2fits", "CDS hips2fits", ("astroplan",), "the framing preview's backup sky picture",
            ("https://alasky.cds.unistra.fr/hips-image-services/hips2fits" + _HIPS_Q,
             "https://alaskybis.cds.unistra.fr/hips-image-services/hips2fits" + _HIPS_Q), "image", True, True),
    Service("horizons", "JPL Horizons", ("astroplan", "cometproc"), "positions of comets, asteroids and planets",
            ("https://ssd.jpl.nasa.gov/api/horizons.api?format=json&COMMAND=%27499%27&OBJ_DATA=YES&MAKE_EPHEM=NO",),
            "json:result"),
    Service("sbdb", "JPL Small-Body Database", ("astroplan", "deepskyproc", "cometproc"),
            "the planner's comet and asteroid lists, and the asteroids and comets on charts",
            ("https://ssd-api.jpl.nasa.gov/sbdb_query.api?fields=pdes&sb-kind=c&limit=1",), "json:data"),
    Service("helioviewer", "Helioviewer", ("astroplan",), "the day's Sun picture in the framing preview",
            ("https://api.helioviewer.org/v2/getDataSources/",), "json:SDO", True),
]

# Run inside the tool's own Python, so its certificates, proxy settings and firewall rules apply.
# argv = tools folder, {"urls", "expect", "fallback_certs", "timeout"}
_NET_PROBE = r"""
import json, os, socket, ssl, sys, urllib.error, urllib.request
# astrocore as the tools find it: ASTROCORE_PATH, else the folder beside them
sys.path.insert(0, os.environ.get("ASTROCORE_PATH") or os.path.join(sys.argv[1], "astrocore"))
spec = json.loads(sys.argv[2])

def kind(e):
    r = getattr(e, "reason", e)
    if type(e).__name__ == "CertificateProblem" or isinstance(r, ssl.SSLCertVerificationError) \
            or isinstance(e, ssl.SSLCertVerificationError):
        return "certificate"
    if isinstance(e, urllib.error.HTTPError):
        return "proxy" if e.code == 407 else "http"
    text = str(r)
    if "Tunnel connection failed" in text or "ProxyError" in type(r).__name__:
        return "proxy"
    if isinstance(r, socket.gaierror):
        return "dns"
    if isinstance(r, (socket.timeout, TimeoutError)) or "timed out" in text:
        return "timeout"
    if isinstance(r, (ConnectionError, PermissionError)) or isinstance(e, ConnectionError) \
            or getattr(r, "winerror", None) in (10013, 10051, 10053, 10054, 10060, 10061, 10065):
        return "blocked"
    if isinstance(r, ssl.SSLError):
        return "tls"
    return "other"

def fetch(url):
    if spec["fallback_certs"]:
        try:
            from astrocore.skyimage import _download
        except Exception:
            pass
        else:
            return _download(url, spec["timeout"])
    req = urllib.request.Request(url, headers={"User-Agent": "AstroProc (setup check)"})
    with urllib.request.urlopen(req, timeout=spec["timeout"]) as r:
        return r.read()

def good(data):
    how, _, what = spec["expect"].partition(":")
    if how == "image":
        return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"
    if how == "json":
        try:
            return what in json.loads(data.decode("utf-8", "replace"))
        except (ValueError, TypeError):
            return False
    return any(w.encode() in data for w in what.split("|"))

results = []
for url in spec["urls"]:
    host = url.split("/")[2]
    try:
        data = fetch(url)
    except Exception as e:
        why = "HTTP %d" % e.code if isinstance(e, urllib.error.HTTPError) else \
            "%s: %s" % (type(e).__name__, getattr(e, "reason", None) or e)
        results.append([host, kind(e), why])
        continue
    if good(data):
        results.append([host, "ok", ""])
        break
    results.append([host, "answer", "answered, but not with what was asked for"])
print(json.dumps(results))
"""


def network_fix(kind: str, tool: str, python: list[str], host: str) -> str:
    exe = python[0]
    proxy = next((os.environ[k] for k in ("HTTPS_PROXY", "https_proxy") if os.environ.get(k)), "")
    if kind == "certificate":
        return (f"Certificate problem. {run_setup()} It installs truststore and certifi where they're used. "
                "If an antivirus \"web shield\" or a company proxy inspects HTTPS, exclude Python from it, or "
                "point SSL_CERT_FILE at its certificate. Check the computer's date and time too.")
    if kind == "proxy":
        return ("A proxy refused the connection. Check the HTTPS_PROXY environment variable"
                + (" (it is set on this computer)" if proxy else "") + " and the proxy's user name and password.")
    if kind == "dns":
        return (f"The name {host} couldn't be looked up: check the internet connection and DNS "
                "(open the address in a browser).")
    if kind in ("blocked", "timeout"):
        return (f"Probably a firewall or antivirus: allow {exe} ({tool}) to reach {host} on port 443"
                + (", or check the HTTPS_PROXY setting" if proxy else "")
                + ". If a browser can't open it either, the service is down: try later.")
    if kind in ("http", "answer"):
        return "The service answered with an error, so your computer can reach it: try again later."
    if kind == "tls":
        return "The secure connection failed: an antivirus \"web shield\" or proxy is a common cause."
    return f"Open https://{host} in a browser; if that works, check the firewall for {exe}."


def probe_service(svc: Service, envs: list[ToolEnv], tools_dir: Path, timeout_s: float) -> Check:
    g = "Online services"
    tool, python, own = python_for(envs, *svc.tools)
    spec = {"urls": list(svc.urls), "expect": svc.expect, "fallback_certs": svc.fallback_certs,
            "timeout": timeout_s}
    code, out, err = run(python + ["-c", _NET_PROBE, str(tools_dir), json.dumps(spec)],
                         timeout=timeout_s * (len(svc.urls) * 3) + 30)
    results = json_line(out) if code == 0 else None
    if not isinstance(results, list) or not results:
        return Check(g, svc.name, WARN, f"couldn't be asked: {last_line(err) or f'exit {code}'}",
                     f"Fix {tool} above, then check again.")
    return service_check(svc, results, tool, python, own)


def service_check(svc: Service, results: list, tool: str, python: list[str], own: bool) -> Check:
    """The probe's answers ([host, kind, why] each) as one check."""
    g = "Online services"
    note = "" if own else " (asked with this Python: the tool has none yet)"
    answered = next((r for r in results if r[1] == "ok"), None)
    failed = "; ".join(f"{h}: {why}" for h, k, why in results if k != "ok")
    if answered:
        text = f"{answered[0]} answers{note}."
        if failed:
            text += f" Not answering first: {failed}. The tools move on to the next one by themselves."
        return Check(g, svc.name, OK, text)
    # the most telling reason: one the user can do something about, over a server's own trouble
    order = ["certificate", "proxy", "blocked", "timeout", "dns", "tls", "other", "http", "answer"]
    if any(r[1] in ("http", "answer") for r in results):
        # a host that answered at all, even with an error, shows the computer gets through, so other hosts'
        # timeouts or refusals are theirs: no firewall advice (one mirror's odd answer and timeouts elsewhere
        # blamed the firewall: #462). A certificate, proxy or TLS problem is still worth fixing.
        order = ["certificate", "proxy", "tls", "http", "answer", "blocked", "timeout", "dns", "other"]
    host, kind, _why = min(results, key=lambda r: order.index(r[1]) if r[1] in order else len(order))
    text = f"not reachable{note}: {failed}. Used for {svc.used_for}"
    if svc.backup_only:
        return Check(g, svc.name, WARN, text + "; NASA SkyView is asked first, so this matters only when it fails.",
                     network_fix(kind, tool, python, host))
    # a server error is theirs and passes; anything between here and there is worth a red mark
    status = WARN if kind in ("http", "answer") else FAIL
    return Check(g, svc.name, status, text + ".", network_fix(kind, tool, python, host))


def check_online(envs: list[ToolEnv], tools_dir: Path, timeout_s: float) -> list[Check]:
    names = {e.name for e in envs}
    services = [s for s in SERVICES if any(t in names for t in s.tools)]
    if not services:
        return []
    # services that send the same question to the same addresses (Gaia, once from each tool's own Python) ask
    # one after the other: the same query to a mirror twice at once could get one odd answer, and the check
    # then flipped from one run to the next (#462); different services are still asked at the same time
    groups: dict[tuple, list[Service]] = {}
    for s in services:
        groups.setdefault(s.urls, []).append(s)
    done: dict[str, Check] = {}

    def ask(group: list[Service]) -> None:
        for s in group:
            done[s.key] = probe_service(s, envs, tools_dir, timeout_s)
    with ThreadPoolExecutor(max_workers=len(groups)) as ex:
        list(ex.map(ask, groups.values()))
    return [done[s.key] for s in services]


# --------------------------------------------------------------------------- running it all
def steps(tools_dir: Path, library: str, overrides: dict[str, str], offline: bool, timeout_s: float):
    """(group, function returning its checks), in the order they are shown."""
    envs = tool_envs(tools_dir, overrides)
    yield "Tools", lambda: check_tools(envs, tools_dir)
    yield "Plate solving", lambda: check_astap(envs, tools_dir, library)
    yield "Disk and library", lambda: check_disk(library, tools_dir)
    yield "Gear and site", lambda: [check_gear(tools_dir), check_site(tools_dir)]
    if offline:
        yield "Online services", lambda: [Check("Online services", "online services", SKIP, "not checked.")]
    else:
        yield "Online services", lambda: check_online(envs, tools_dir, timeout_s)


def count(checks: list[Check]) -> dict[str, int]:
    return {s: sum(c.status == s for c in checks) for s in (OK, WARN, FAIL, SKIP)}


def summary(n: dict[str, int]) -> str:
    if not n[FAIL] and not n[WARN]:
        return f"All good: {n[OK]} checks passed."
    return (f"{n[FAIL]} problem{'s' if n[FAIL] != 1 else ''}, {n[WARN]} warning{'s' if n[WARN] != 1 else ''}, "
            f"{n[OK]} passed.")


MARKS = {OK: "[ ok ]", WARN: "[warn]", FAIL: "[FAIL]", SKIP: "[skip]"}


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Check what the AstroProc tools depend on, and name the fixes.")
    ap.add_argument("--root", help="the photo library (default: the one chosen in AstroProc)")
    ap.add_argument("--tools", help="the tools folder (default: the folder holding this file)")
    ap.add_argument("--python", action="append", default=[], metavar="TOOL=COMMAND",
                    help="check TOOL with this Python instead of its .venv (repeatable)")
    ap.add_argument("--offline", action="store_true", help="skip the online services")
    ap.add_argument("--timeout", type=float, default=20, help="seconds to wait for each online service (20)")
    ap.add_argument("--json", action="store_true", help="one JSON object per line")
    return ap


def _python_overrides(saved: dict, items: list[str], ap: argparse.ArgumentParser) -> dict[str, str]:
    """The Python to check each tool with: the ones chosen in AstroProc, then --python TOOL=COMMAND."""
    overrides = {k: v for k, v in (saved.get("python") or {}).items() if isinstance(v, str)}
    for item in items:
        name, sep, cmd = item.partition("=")
        if not sep:
            ap.error(f"--python wants TOOL=COMMAND, not {item!r}")
        overrides[name] = cmd
    return overrides


def _utf8_output() -> None:
    """Print in UTF-8 whatever the console's own encoding."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _emit(obj: dict) -> None:
    print(json.dumps(obj), flush=True)


def _group_checks(group: str, fn) -> list[Check]:
    """A group's checks, or one failed check when the group's own code breaks."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - one broken check must not hide the others
        return [Check(group, group, FAIL, f"the check itself failed: {type(e).__name__}: {e}",
                      "Please report this as a bug.")]


def _show(c: Check, as_json: bool) -> None:
    if as_json:
        _emit({"event": "check", **asdict(c)})
        return
    print(f"  {MARKS[c.status]} {c.name}: {c.detail}")
    if c.fix and c.status in (WARN, FAIL):
        print(f"         fix: {c.fix}")


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    args = ap.parse_args(argv)

    _utf8_output()
    saved = app_settings()
    tools_dir = Path(args.tools or HERE).resolve()
    library = args.root if args.root is not None else str(saved.get("library") or "")
    overrides = _python_overrides(saved, args.python, ap)

    done: list[Check] = []
    for group, fn in steps(tools_dir, library, overrides, args.offline, args.timeout):
        if args.json:
            _emit({"event": "group", "group": group})
        else:
            print(f"\n{group}", flush=True)
        for c in _group_checks(group, fn):
            done.append(c)
            _show(c, args.json)
    n = count(done)
    if args.json:
        _emit({"event": "done", "summary": summary(n), **n})
    else:
        print("\n" + summary(n))
    return 1 if n[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
