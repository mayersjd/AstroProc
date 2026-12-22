"""dev/release_notes.py: the suite's version and its rule, and a release's notes, which hold the changes of every
tool whose version moved since the previous v* tag; checked in a small git repository made here."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_notes as rn  # noqa: E402


def write_tool(tools: Path, name: str, version: str, log: str) -> None:
    (tools / name / name).mkdir(parents=True, exist_ok=True)
    (tools / name / name / "__init__.py").write_text(f'"""{name}"""\n__version__ = "{version}"\n', encoding="utf-8")
    (tools / name / "CHANGELOG.md").write_text(f"# Changelog\n\n{log}", encoding="utf-8")


def suite(tools: Path, version: str) -> None:
    (tools / "VERSION").write_text(version + "\n", encoding="utf-8")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True,
                   capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    tools = tmp_path / "_tools"
    write_tool(tools, "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.9.0", "## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "bproc", "2.0.0", "## 2.0.0\n\n- b\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.0.0")
    git(tmp_path, "tag", "v1.0.0")
    # since then (no VERSION file at v1.0.0, as before #898): the window and aproc move (aproc by two versions), bproc doesn't, cproc is new
    write_tool(tools, "astrogui", "1.1.0", "## 1.1.0\n\n- second window\n\n## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.10.0", "## 0.11.0\n\n- not released yet\n\n## 0.10.0\n\n- ten\n\n"
                                          "## 0.9.1\n\n- nine one\n\n## 0.9.0 (2026-01-01)\n\n- a\n")
    write_tool(tools, "cproc", "0.1.0", "## 0.1.0\n\n- new tool\n")
    suite(tools, "1.0.0+dev")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "1.1.0")
    return tmp_path


def test_versions_sort_as_numbers():
    assert rn.version_key("0.10.0") > rn.version_key("0.9.34")
    assert rn.version_key("1.0.0") > rn.version_key("0.25.7")


def test_sections_read_headings_with_dates():
    secs = rn.sections("# Changelog\n\n## 0.2.4 (2026-12-01)\n\n- x\n\n## 0.2.3\n\n- y\n")
    assert secs == [("0.2.4", "- x"), ("0.2.3", "- y")]


def test_previous_tag_is_the_newest_older_suite_tag(repo):
    git(repo, "tag", "planetproc-v9.9.9")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0"
    git(repo, "tag", "v1.1.0")
    assert rn.previous_tag("1.1.0", repo=repo) == "v1.0.0", "this release's own tag is never the previous one"
    assert rn.previous_tag("1.0.0", repo=repo) is None
    assert rn.previous_tag("1.0.0+dev", repo=repo) == "v1.0.0", "between releases, the last release's tag"


def test_the_suite_version_is_read_however_it_was_saved(tmp_path):
    f = tmp_path / "VERSION"
    for raw, want in ((b"1.5.0\n", "1.5.0"), (b"1.5.0+dev\r\n", "1.5.0+dev"), (b"\xef\xbb\xbf1.5.0\r\n", "1.5.0"),
                      (b"1.5\n", None), (b"v1.5.0\n", None), (b"1.5.0-dev\n", None), (b"", None)):
        f.write_bytes(raw)
        assert rn.suite_version(tmp_path) == want, raw
    f.unlink()
    assert rn.suite_version(tmp_path) is None
    assert rn.suite_version(), "the repository's own"
    assert rn.version_key("1.5.0") < rn.version_key("1.5.0+dev") < rn.version_key("1.5.1")


def test_notes_since_the_previous_release(repo):
    text = rn.notes("v1.0.0", root=repo / "_tools", repo=repo)
    assert text.startswith("## What changed since v1.0.0\n")
    assert "### astrogui 1.0.0 → 1.1.0\n\n- second window" in text, "the window is a tool like the others"
    assert "first window" not in text, "only what is newer than the previous release"
    assert "### aproc 0.9.0 → 0.10.0" in text
    assert "**0.10.0**\n\n- ten" in text and "**0.9.1**\n\n- nine one" in text, "every version in between"
    assert "not released yet" not in text and "- a\n" not in text
    assert "### cproc 0.1.0 (new)" in text and "new tool" in text
    assert "Unchanged: bproc 2.0.0." in text
    assert text.index("### astrogui") < text.index("### aproc") < text.index("### cproc")


def test_notes_without_an_earlier_release(repo):
    text = rn.notes(None, root=repo / "_tools", repo=repo)
    assert "- second window" in text and "first window" not in text
    assert "### aproc 0.10.0" in text and "- ten" in text and "nine one" not in text, "only the newest section"
    assert "Unchanged" not in text


def test_steps():
    assert rn.step("1.2.0", "1.2.1") == "patch"
    assert rn.step("1.2.3", "1.3.0") == "minor"
    assert rn.step("1.2.3", "2.0.0") == "major"
    assert rn.step("0.25.7", "0.26.0") == "minor"
    assert rn.step("0.25.7", "1.0.0") == "minor", "0.x to 1.0 is tested on real data, not a break"
    assert rn.step(None, "0.1.0") == "minor", "a new tool"
    assert rn.step("1.0.0", "1.0.0") == "none"


def test_a_minor_step_anywhere_makes_the_release_minor(repo):
    tools = repo / "_tools"
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.1.0")
    assert ok, lines
    assert "aproc 0.9.0 -> 0.10.0: minor" in lines and "cproc (new) -> 0.1.0: minor" in lines
    assert "astrogui 1.0.0 -> 1.1.0: minor" in lines
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.0.1")
    assert not ok and "must be 1.1.0 or higher" in lines[-1]
    assert rn.check("v1.0.0", tools, repo, current="2.0.0")[0], "a major step is the maintainer's choice"


def test_patches_alone_make_a_patch_release(repo):
    tools = repo / "_tools"
    write_tool(tools, "astrogui", "1.0.0", "## 1.0.0\n\n- first window\n")
    write_tool(tools, "aproc", "0.9.1", "## 0.9.1\n\n- fix\n\n## 0.9.0\n\n- a\n")
    shutil.rmtree(tools / "cproc")
    assert rn.check("v1.0.0", tools, repo, current="1.0.1")[0]
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.0.0")
    assert not ok and "must be 1.0.1 or higher" in lines[-1], "a release needs a new version"


def test_a_tools_major_step_is_named_but_not_forced_on_the_suite(repo):
    tools = repo / "_tools"
    write_tool(tools, "bproc", "3.0.0", "## 3.0.0\n\n- breaking\n\n## 2.0.0\n\n- b\n")
    ok, lines = rn.check("v1.0.0", tools, repo, current="1.1.0")
    assert ok and "bproc 2.0.0 -> 3.0.0: major" in lines
    assert any(ln.startswith("Breaking changes in bproc") for ln in lines)


def test_check_between_releases_and_on_a_tag(repo):
    tools = repo / "_tools"
    ok, lines = rn.check("v1.0.0", tools, repo)
    assert ok and "The next release is 1.1.0 or higher" in lines[-1]
    ok, lines = rn.check("v1.0.0", tools, repo, tag="v1.1.0")
    assert not ok and "The tag is v1.1.0" in lines[-1] and "1.0.0+dev" in lines[-1]
    suite(tools, "1.1.0")
    assert rn.check("v1.0.0", tools, repo, tag="v1.1.0")[0]
    suite(tools, "1.1.0+dev")
    ok, lines = rn.check("v1.0.0", tools, repo)
    assert not ok and "fetch the tags" in lines[-1], "v1.1.0 isn't here"
    (tools / "VERSION").unlink()
    assert not rn.check("v1.0.0", tools, repo)[0]
    ok, _ = rn.check(None, tools, repo, current="1.0.0")
    assert ok, "no earlier release: nothing to check"


@pytest.mark.parametrize("args", [["--check"], []])
def test_prints_on_a_windows_console(args):
    """In cp1252, which has no "→" (#899)."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    r = subprocess.run([sys.executable, str(Path(rn.__file__)), *args], capture_output=True, env=env)
    assert r.returncode in (0, 1) and b"Traceback" not in r.stderr, r.stderr.decode("cp1252", "replace")
    assert r.stdout.strip()


def test_suite_version_alone():
    r = subprocess.run([sys.executable, str(Path(rn.__file__)), "--suite-version"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == rn.suite_version()
