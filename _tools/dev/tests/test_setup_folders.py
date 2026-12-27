"""The one-click setup in a folder for each system (#1275): Windows/setup.bat, macOS/setup.command and
Linux/setup.sh, the last two running the part they share, _tools/setup_uv.sh. Each script works from the AstroProc
folder above it wherever it is started from, the scripts keep their execute bits, the clone keeps the folders, and
each download carries only its own system's folder."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
REPO = TOOLS.parent
SCRIPTS = {"Windows": "setup.bat", "macOS": "setup.command", "Linux": "setup.sh"}
POSIX = sys.platform != "win32"


def test_each_system_has_its_folder_and_the_top_has_no_setup():
    for system, script in SCRIPTS.items():
        assert (REPO / system / script).is_file(), f"{system}/{script}"
    assert (TOOLS / "setup_uv.sh").is_file()
    assert not [p.name for p in REPO.glob("setup.*")], "the setup scripts left the top of the AstroProc folder"


def test_the_scripts_start_from_the_folder_above_them():
    assert 'cd /d "%~dp0.."' in (REPO / "Windows" / "setup.bat").read_text(encoding="utf-8")
    for p in (REPO / "macOS" / "setup.command", REPO / "Linux" / "setup.sh", TOOLS / "setup_uv.sh"):
        assert 'cd "$(dirname "$0")/.." || exit 2' in p.read_text(encoding="utf-8"), p


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("git") is None or not (REPO / ".git").exists(), reason="not a git clone")
def test_the_clone_keeps_the_folders_and_the_execute_bits():
    for system, script in SCRIPTS.items():
        assert _git("check-ignore", "-q", f"{system}/{script}").returncode == 1, f"{system} is ignored"
    modes = {}
    for line in _git("ls-files", "-s", "--", "macOS", "Linux", "_tools/setup_uv.sh").stdout.splitlines():
        mode, _, _, path = line.split(maxsplit=3)
        modes[path] = mode
    for path in ("macOS/setup.command", "Linux/setup.sh", "_tools/setup_uv.sh"):
        assert modes.get(path) == "100755", f"{path} keeps its execute bit ({modes.get(path)})"


def _copy_setup(root: Path) -> None:
    """The real scripts, in an AstroProc folder of their own."""
    for system, script in SCRIPTS.items():
        (root / system).mkdir(parents=True)
        shutil.copy2(REPO / system / script, root / system / script)
    (root / "_tools").mkdir()
    shutil.copy2(TOOLS / "setup_uv.sh", root / "_tools" / "setup_uv.sh")


@pytest.mark.skipif(not POSIX, reason="platform: the macOS and Linux scripts")
@pytest.mark.parametrize("script", ["Linux/setup.sh", "macOS/setup.command"])
def test_macos_and_linux_setup_run_from_another_folder(tmp_path, script):
    """Started from another folder, through a path with a space: uv runs setup_all.py from the AstroProc folder."""
    root = tmp_path / "Astro Proc"
    _copy_setup(root)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text('#!/bin/sh\necho "uv in: $(pwd)"\necho "uv got: $*"\n', encoding="utf-8")
    uv.chmod(0o755)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
    out = subprocess.run(["sh", str(root / script), "--only", "aproc"], cwd=elsewhere, env=env,
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert out.returncode == 0, out.stderr
    assert f"uv in: {root}" in out.stdout or f"uv in: {root.resolve()}" in out.stdout, out.stdout
    assert "uv got: run --python 3.13 --no-project _tools/setup_all.py --only aproc" in out.stdout, out.stdout


def _release_step() -> str:
    """The lines of release.yml that leave the other systems' folders out of a download."""
    text = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    m = re.search(r"\n( *)# only this system's setup folder.*?\n(.*?\n\1test -d \"dist/\$NAME/\$RUNNER_OS\"\n)", text,
                  re.S)
    assert m, "release.yml leaves the other systems' setup folders out"
    return "\n".join(line[len(m.group(1)):] for line in m.group(2).splitlines())


def _bash() -> str | None:
    """The bash the workflow uses. On Windows a plain "bash" starts System32's, the Linux subsystem's launcher, so
    take the one that comes with Git (#1428)."""
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")
    if git is None:
        return None
    for up in Path(git).resolve().parents:
        if (up / "bin" / "bash.exe").is_file():
            return str(up / "bin" / "bash.exe")
    return None


@pytest.mark.skipif(_bash() is None, reason="needs bash, as the workflow does")
@pytest.mark.parametrize("system", list(SCRIPTS))
def test_each_download_carries_only_its_own_folder(tmp_path, system):
    """A dry run of the release step: the download for `system` keeps its folder and _tools, and nothing else."""
    name = "AstroProc-1.6.0-x"
    dl = tmp_path / "dist" / name
    for s, script in SCRIPTS.items():
        (dl / s).mkdir(parents=True)
        (dl / s / script).write_text("", encoding="utf-8")
    (dl / "_tools").mkdir()
    (dl / "_tools" / "setup_uv.sh").write_text("", encoding="utf-8")
    env = {**os.environ, "NAME": name, "RUNNER_OS": system}
    out = subprocess.run([_bash(), "-e", "-c", _release_step()], cwd=tmp_path, env=env, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    assert sorted(p.name for p in dl.iterdir()) == sorted([system, "_tools"])
