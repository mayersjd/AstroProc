"""Every tool's pyproject.toml lists what its requirements.txt installs, and its astrocore minimum
is the one its code asks for (astrocore.require), so a pip install of a tool gets what setup gives.
The minimum is the same in the four places AGENTS.md names (#63)."""
import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
WITH_PYPROJECT = sorted(p.parent.name for p in TOOLS.glob("*/pyproject.toml"))


def _requirements(tool: str) -> list[str]:
    out = []
    for line in (TOOLS / tool / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            out.append(line.replace('"', "'"))
    return out


def _required_astrocore(tool: str) -> str | None:
    """The highest minimum any require() call in the tool's package asks for (a file may ask for less)."""
    found = []
    for f in sorted((TOOLS / tool / tool).glob("*.py")):
        for m in re.finditer(r'require\("' + tool + r'", "([\d.]+)"\)', f.read_text(encoding="utf-8")):
            found.append(m.group(1))
    return max(found, key=lambda v: [int(p) for p in v.split(".")]) if found else None


def test_every_tool_has_a_pyproject():
    tools = sorted(p.parent.name for p in TOOLS.glob("*/requirements.txt"))
    assert WITH_PYPROJECT == tools


def test_the_oldest_python_is_the_same_everywhere(monkeypatch):
    """What each tool asks for, what setup refuses, what Check setup calls too old, what the lock files are made for and
    what CI's required check runs (#1267)."""
    asked = {tomllib.loads((TOOLS / t / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
             for t in WITH_PYPROJECT}
    assert len(asked) == 1
    oldest = asked.pop().removeprefix(">=")
    for place in (TOOLS, TOOLS / "dev"):
        monkeypatch.syspath_prepend(str(place))
    import doctor
    import locks
    import setup_all
    assert locks.OLDEST_PYTHON == oldest
    assert ".".join(map(str, setup_all.OLDEST)) == ".".join(map(str, doctor.PYTHONS_OK[0])) == oldest
    workflow = TOOLS.parent / ".github" / "workflows" / "tests.yml"
    if workflow.is_file():      # (a release's download has no workflows)
        assert f'"{oldest}"' in workflow.read_text(encoding="utf-8")


def test_setup_makes_an_environment_with_too_old_a_python_again(tmp_path, monkeypatch):
    """A tool that 1.x set up with Python 3.10 gets a new .venv from an ordinary setup; one on 3.11 keeps its own."""
    monkeypatch.syspath_prepend(str(TOOLS))
    import setup_all
    ran = []
    monkeypatch.setattr(setup_all, "run", lambda argv, cwd: ran.append(argv) or 0)
    for name, cfg, again in (("uvs", "uv = 0.9.1\nversion_info = 3.10.12\n", True), ("pythons", "version = 3.10.4\n", True),
                             ("newer", "version_info = 3.11.2\n", False), ("unknown", "home = /usr\n", False)):
        folder = tmp_path / name
        python = setup_all.venv_python(folder)
        python.parent.mkdir(parents=True)
        python.write_text("", encoding="utf-8")
        (folder / ".venv" / "pyvenv.cfg").write_text(cfg, encoding="utf-8")
        ran.clear()
        assert setup_all.setup_tool("uv", folder, "3.13", rebuild=False)
        assert (["uv", "venv", "--seed", "--python", "3.13", ".venv"] in ran) == again, name
        assert python.exists() != again, name


def test_setup_adds_the_graphics_card_package(tmp_path, monkeypatch, capsys):
    """The tools with stack.graphics_card get it, and are set up all the same where it can't be had (#1719)."""
    monkeypatch.syspath_prepend(str(TOOLS))
    monkeypatch.syspath_prepend(str(TOOLS / "dev"))
    import compare_runs
    import setup_all
    with_card = tuple(t for t in WITH_PYPROJECT if (TOOLS / t / t / "config.py").is_file()
                      and '"stack.graphics_card"' in (TOOLS / t / t / "config.py").read_text(encoding="utf-8"))
    assert with_card and setup_all.GRAPHICS_TOOLS == compare_runs.GRAPHICS_TOOLS == with_card
    for works in (True, False):
        ran = []
        monkeypatch.setattr(setup_all, "run", lambda argv, cwd, ran=ran, works=works:
                            ran.append(argv) or int(str(setup_all.GRAPHICS) in argv and not works))
        for name in ("planetproc", with_card[0]):
            ran.clear()
            assert setup_all.setup_tool("uv", tmp_path / name, "3.13", rebuild=False, tests=False)
            assert [str(setup_all.GRAPHICS) in argv for argv in ran] == [False, False] + [True] * (name in with_card), name
        assert ("couldn't be added" in capsys.readouterr().out) is not works


@pytest.mark.parametrize("site", ["Lib/site-packages", "lib/python3.13/site-packages"])
def test_setup_keeps_the_graphics_card_package(tmp_path, monkeypatch, site):
    """In another tool's .venv too, also when setup makes it again; the rest don't get it."""
    monkeypatch.syspath_prepend(str(TOOLS))
    import setup_all
    ran = []
    monkeypatch.setattr(setup_all, "run", lambda argv, cwd: ran.append(argv) or 0)
    for name, has in (("with", True), ("without", False)):
        folder = tmp_path / name
        (folder / ".venv" / site / ("wgpu" if has else "numpy")).mkdir(parents=True)
        for rebuild in (False, True):
            ran.clear()
            assert setup_all.has_graphics(folder) == has
            assert setup_all.setup_tool("uv", folder, "3.13", rebuild=rebuild)
            assert any(str(setup_all.GRAPHICS) in argv for argv in ran) == has, (name, rebuild)
            (folder / ".venv" / site / ("wgpu" if has else "numpy")).mkdir(parents=True, exist_ok=True)


def test_sample_data_borrows_a_python_with_both_dng_readers(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    from run_all_tests import BORROW

    assert BORROW["sample_data"]
    for tool in BORROW["sample_data"]:
        packages = {re.split(r"[<>=!~;]", req)[0].strip().lower() for req in _requirements(tool)}
        assert {"rawpy", "exifread"} <= packages, tool


@pytest.mark.parametrize("tool", [t for t in WITH_PYPROJECT if t.endswith("proc")])
def test_every_processing_tool_can_read_exif(tool):
    """astrocore goes on without exifread, so a tool whose own .venv lacks it quietly loses every photo's
    time, exposure and camera (#983). CI's one environment has it from the other tools."""
    assert "exifread" in {re.split(r"[<>=!~;]", req)[0].strip().lower() for req in _requirements(tool)}


# the package a module comes from, where the names differ
PACKAGE_OF = {"cv2": "opencv-python-headless", "PIL": "pillow", "PySide6": "pyside6-essentials",
              "shiboken6": "pyside6-essentials", "yaml": "pyyaml"}


@pytest.mark.parametrize("tool", WITH_PYPROJECT)
def test_every_package_a_tool_imports_is_in_its_requirements(tool):
    """CI runs every tool in one environment, so a package that only another tool lists is there; a tool's own .venv
    lacks it (#1149: solarproc's time-lapse had no Pillow). An import inside a try is an optional one."""
    listed = {re.split(r"[<>=!~;\[]", req)[0].strip().lower() for req in _requirements(tool)}
    missing = {}
    for f in sorted((TOOLS / tool / tool).rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        optional = {id(n) for t in ast.walk(tree) if isinstance(t, ast.Try) for b in t.body for n in ast.walk(b)}
        for n in ast.walk(tree):
            names = ([a.name for a in n.names] if isinstance(n, ast.Import) else
                     [n.module] if isinstance(n, ast.ImportFrom) and not n.level and n.module else [])
            for top in {x.split(".")[0] for x in names} - sys.stdlib_module_names - {tool, "astrocore"}:
                if id(n) not in optional and PACKAGE_OF.get(top, top).lower() not in listed:
                    missing.setdefault(top, f"{f.name}:{n.lineno}")
    assert not missing, f"{tool}/requirements.txt lacks {missing}"


@pytest.mark.parametrize("tool", [t for t in WITH_PYPROJECT if t in ("planetproc", "solarproc", "lunarproc")])
def test_the_tools_that_take_bursts_can_read_camera_raw(tool):
    """Their shared catalogue makes a capture of a burst of raw photos, and lists each as unreadable without rawpy (#1150)."""
    assert "rawpy" in {re.split(r"[<>=!~;]", req)[0].strip().lower() for req in _requirements(tool)}


@pytest.mark.parametrize("tool", WITH_PYPROJECT)
def test_dependencies_match_requirements(tool):
    deps = tomllib.loads((TOOLS / tool / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    others = [d.replace('"', "'") for d in deps if not d.startswith("astrocore")]
    assert others == _requirements(tool)
    need = _required_astrocore(tool)
    core = [d for d in deps if d.startswith("astrocore")]
    assert core == ([f"astrocore>={need}"] if need else [])


def _require_calls(tool: str) -> list[str]:
    return [m.group(1) for f in sorted((TOOLS / tool / tool).glob("*.py"))
            for m in re.finditer(r'require\("' + tool + r'", "([\d.]+)"\)', f.read_text(encoding="utf-8"))]


@pytest.mark.parametrize("tool", WITH_PYPROJECT)
def test_one_astrocore_minimum_in_the_four_places(tool):
    """Its require() calls, the comment in its requirements.txt and the `requires` text of its info all
    name the minimum that pyproject.toml has (checked above): solarproc's info said 1.0 while it refused
    anything older than 1.1.1, and one of planetproc's require() calls still asked for 1.1."""
    need = _required_astrocore(tool)
    if need is None:                   # astrocore itself
        return
    assert set(_require_calls(tool)) == {need}, _require_calls(tool)
    comments = re.findall(r"^#.*astrocore >= ([\d.]+)", (TOOLS / tool / "requirements.txt").read_text(encoding="utf-8"),
                          re.M)
    assert comments == [need], (tool, comments)
    info = re.findall(r'"astrocore >= ([\d.]+) \(next to', (TOOLS / tool / tool / "cli.py").read_text(encoding="utf-8"))
    assert info == [need], (tool, info)
