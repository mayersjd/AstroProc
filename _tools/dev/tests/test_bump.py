"""dev/bump.py: versions from changelog fragments, and the CI check."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bump as B  # noqa: E402


def _tool(root: Path, name: str, version: str, changelog: str = "# Changelog\n\n## {v}\n\n- first\n") -> None:
    (root / name / name).mkdir(parents=True)
    (root / name / name / "__init__.py").write_text(f'"""{name}."""\n__version__ = "{version}"\n', encoding="utf-8")
    (root / name / "CHANGELOG.md").write_text(changelog.format(v=version), encoding="utf-8")


def _frag(root: Path, tool: str, name: str, text: str) -> Path:
    (root / tool / "changes").mkdir(exist_ok=True)
    p = root / tool / "changes" / name
    p.write_text(text, encoding="utf-8")
    return p


@pytest.mark.parametrize(("old", "level", "new"), [
    ("1.1.2", "patch", "1.1.3"), ("1.1.2", "minor", "1.2.0"), ("1.1.2", "major", "2.0.0"),
    ("0.25.8", "patch", "0.25.9"), ("0.25.8", "minor", "0.26.0"), ("0.25.8", "major", "0.26.0"),
    ("1.1.9", "patch", "1.1.10"), ("1.1", "patch", "1.1.1"),
])
def test_raise_version(old, level, new):
    assert B.raise_version(old, level) == new


def test_bump_takes_the_largest_level_and_writes_one_section(tmp_path):
    _tool(tmp_path, "astrocore", "1.1.2")
    _tool(tmp_path, "cometproc", "0.25.8", "# Changelog\n\nIntro line.\n\n## {v}\n\n- old\n")
    _tool(tmp_path, "astroplan", "1.0.1")                                        # no fragments: untouched
    _frag(tmp_path, "astrocore", "46.patch.md", "**Fix** (#46): require() checks the patch number. Results are unchanged.\n")
    _frag(tmp_path, "astrocore", "15.minor.md", "- **Fix** (#15): no SameFileError. Results are unchanged.")
    _frag(tmp_path, "cometproc", "17.patch.md", "Bright frames stay finite. **Results change:** those frames.")

    steps, problems = B.plan(tmp_path)
    assert not problems
    assert {t: (s["old"], s["new"], s["level"]) for t, s in steps.items()} == {
        "astrocore": ("1.1.2", "1.2.0", "minor"), "cometproc": ("0.25.8", "0.25.9", "patch")}
    B.apply(steps, tmp_path)

    assert '__version__ = "1.2.0"' in (tmp_path / "astrocore/astrocore/__init__.py").read_text()
    assert (tmp_path / "astrocore/CHANGELOG.md").read_text() == (
        "# Changelog\n\n## 1.2.0\n\n- **Fix** (#15): no SameFileError. Results are unchanged.\n"
        "- **Fix** (#46): require() checks the patch number. Results are unchanged.\n\n## 1.1.2\n\n- first\n")   # 15 before 46
    assert (tmp_path / "cometproc/CHANGELOG.md").read_text() == (
        "# Changelog\n\nIntro line.\n\n## 0.25.9\n\n- Bright frames stay finite. **Results change:** those frames.\n\n## 0.25.8\n\n- old\n")
    assert not (tmp_path / "astrocore/changes").exists() and not (tmp_path / "cometproc/changes").exists()
    assert '"1.0.1"' in (tmp_path / "astroplan/astroplan/__init__.py").read_text()
    assert B.title(steps) == "astrocore 1.2.0, cometproc 0.25.9"


def test_numbered_fragments_sort_numerically(tmp_path):
    _tool(tmp_path, "astrocore", "1.0.0")
    for n in ("100", "9", "fix-docs"):
        _frag(tmp_path, "astrocore", f"{n}.patch.md", f"entry {n}. Results are unchanged.")
    names = [f.name for f, _ in B.fragments("astrocore", tmp_path)[0]]
    assert names == ["9.patch.md", "100.patch.md", "fix-docs.patch.md"]


def test_bad_fragments_are_reported(tmp_path):
    _tool(tmp_path, "astrocore", "1.0.0")
    _frag(tmp_path, "astrocore", "15.bugfix.md", "x")
    _frag(tmp_path, "astrocore", "16.patch.md", "  \n")
    _frag(tmp_path, "astrocore", "notes.txt", "x")
    _, problems = B.plan(tmp_path)
    assert len(problems) == 3


SAME = "Results are unchanged."
CHANGE = "**Results change:** every finished picture. Run again from the finish stage."
BREAK = "**Breaking change:** `--x` is gone. Use `--y`."


@pytest.mark.parametrize(("tool", "level", "text", "missing"), [
    ("cometproc", "patch", f"Fixed. {SAME}", []),
    ("cometproc", "patch", "Fixed. Results\nare unchanged.", []),                     # wrapped lines
    ("cometproc", "patch", f"Fixed. {CHANGE}", []),
    ("cometproc", "minor", f"New. {CHANGE} Other results are unchanged.", []),
    ("cometproc", "patch", "Fixed.", ["doesn't say whether results change"]),
    ("cometproc", "patch", "Every picture changes.", ["doesn't say whether results change"]),
    ("cometproc", "patch", "Fixed. **Results change:**\n", ["doesn't say whether results change"]),   # which ones?
    ("astrogui", "patch", "A new button.", []),                                      # the window makes no results
    ("cometproc", "major", f"Gone. {BREAK} {SAME}", []),
    ("cometproc", "major", f"Gone. {SAME}", ["needs \"**Breaking change:**"]),
    ("cometproc", "minor", f"Gone. {BREAK} {SAME}", ["its level is major, not minor"]),
    ("astrogui", "major", "Gone.", ["needs \"**Breaking change:**"]),
    ("cometproc", "major", "Gone.", ["doesn't say whether results change", "needs \"**Breaking change:**"]),
])
def test_a_fragment_says_whether_results_change_and_what_breaks(tmp_path, tool, level, text, missing):
    _tool(tmp_path, tool, "1.0.0")
    _frag(tmp_path, tool, f"15.{level}.md", text)
    problems = B.plan(tmp_path)[1]
    assert len(problems) == len(missing), problems
    for problem, want in zip(problems, missing, strict=True):
        assert want in problem and f"changes/15.{level}.md" in problem


def test_the_rules_own_examples_pass():
    """The fragments CONTRIBUTING.md shows as examples are ones bump.py takes."""
    text = (B.REPO / "CONTRIBUTING.md").read_text(encoding="utf-8")
    shown = B.re.findall(r"^```\n_tools/(\w+)/changes/\w+\.(\w+)\.md:\n(.+?)^```", text, B.re.M | B.re.S)
    assert len(shown) == 2
    for tool, level, body in shown:
        assert B.label_problems(tool, level, body) == []


# --verify, on a small git repository: _tools/<tool>/... under a repo root

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    tools = r / "_tools"
    tools.mkdir(parents=True)
    _tool(tools, "eclipseproc", "1.0.1")
    (tools / "VERSION").write_text("1.4.0+dev\n", newline="\n")
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 1\n")
    (tools / "eclipseproc/tests").mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base")
    _git(r, "checkout", "-q", "-b", "feature")
    return r, tools


def test_verify_code_change_needs_a_fragment(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 2\n")
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "no fragment" in problems[0]
    _frag(tools, "eclipseproc", "15.patch.md", "Fixed. Results are unchanged.")
    assert B.verify("main", tools, r) == []


def test_verify_tests_only_needs_nothing(repo):
    r, tools = repo
    (tools / "eclipseproc/tests/test_x.py").write_text("def test(): pass\n")
    assert B.verify("main", tools, r) == []


def test_verify_after_bump_passes_and_a_taken_version_fails(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/cli.py").write_text("x = 2\n")
    _frag(tools, "eclipseproc", "15.patch.md", "Fixed. Results are unchanged.")
    B.apply(B.plan(tools)[0], tools)
    assert B.verify("main", tools, r) == []                                   # 1.0.2 with its section
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "bumped")
    # main moves on to 1.0.2 meanwhile: this branch's 1.0.2 is no longer a raise
    _git(r, "checkout", "-q", "main")
    (tools / "eclipseproc/eclipseproc/__init__.py").write_text('__version__ = "1.0.2"\n')
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-am", "other PR")
    _git(r, "checkout", "-q", "feature")
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "its code changed" in problems[0]


def test_verify_hand_edited_changelog_without_a_raise_fails(repo):
    r, tools = repo
    log = tools / "eclipseproc/CHANGELOG.md"
    log.write_text(log.read_text().replace("## 1.0.1", "## 1.0.2\n\n- hand\n\n## 1.0.1"))
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "CHANGELOG.md changed" in problems[0]


def test_verify_raised_version_needs_its_section(repo):
    r, tools = repo
    (tools / "eclipseproc/eclipseproc/__init__.py").write_text('__version__ = "1.0.2"\n')
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "newest section is 1.0.1" in problems[0]


# the suite's own version (#898): raised only at a release

def _commit(r: Path, message: str) -> None:
    _git(r, "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", message)


def _suite(tools: Path) -> str:
    return (tools / "VERSION").read_bytes().decode()


def _raise(tools: Path, version: str) -> None:
    """eclipseproc at `version`, with its CHANGELOG section."""
    (tools / "eclipseproc/eclipseproc/__init__.py").write_text(f'__version__ = "{version}"\n')
    log = tools / "eclipseproc/CHANGELOG.md"
    log.write_text(log.read_text().replace("# Changelog\n", f"# Changelog\n\n## {version}\n\n- new\n", 1))


@pytest.fixture
def released(repo):
    """`repo`, with main at release 1.4.0 (tagged), and a feature branch from it."""
    r, tools = repo
    _git(r, "checkout", "-q", "main")
    (tools / "VERSION").write_text("1.4.0\n", newline="\n")
    _commit(r, "release")
    _git(r, "tag", "v1.4.0")
    _git(r, "checkout", "-q", "-B", "feature")
    return r, tools


def test_the_first_bump_after_a_release_marks_the_suite_dev(tmp_path):
    (tmp_path / "VERSION").write_bytes(b"1.5.0\r\n")
    assert B.mark_dev(tmp_path) == "1.5.0+dev" and _suite(tmp_path) == "1.5.0+dev\n"
    assert B.mark_dev(tmp_path) is None and _suite(tmp_path) == "1.5.0+dev\n", "said once"


def test_verify_wants_dev_once_a_tool_moved_past_the_release(released):
    r, tools = released
    assert B.verify("main", tools, r) == [] and not B.past_release(tools, r)
    _raise(tools, "1.0.2")
    problems = B.verify("main", tools, r)
    assert len(problems) == 1 and "must say 1.4.0+dev" in problems[0]
    assert B.past_release(tools, r)
    B.mark_dev(tools)
    assert B.verify("main", tools, r) == []


def _write_section(tools: Path) -> None:
    """Replace the line --release leaves to be written."""
    log = tools / "CHANGELOG.md"
    log.write_text(log.read_text().replace(B.TO_WRITE, "Better eclipses."))


def test_release_takes_the_lowest_version_allowed(released):
    r, tools = released
    _raise(tools, "1.0.2")
    B.mark_dev(tools)
    assert B.release("", tools, r)[0] == "1.4.1" and _suite(tools) == "1.4.1\n"
    _raise(tools, "1.1.0")
    (tools / "VERSION").write_text("1.4.0+dev\n", newline="\n")
    assert B.release("1.4.1", tools, r)[0] is None and _suite(tools) == "1.4.0+dev\n", "refused: nothing written"
    assert B.release("", tools, r)[0] == "1.5.0"
    _write_section(tools)
    assert B.verify("main", tools, r) == []
    assert B.release("v2.0.0", tools, r)[0] == "2.0.0", "higher is the maintainer's choice"
    for bad in ("1.5", "1.5.0+dev", "next"):
        assert B.release(bad, tools, r)[0] is None


def test_release_refuses_waiting_fragments_and_a_missing_tag(released):
    r, tools = released
    _raise(tools, "1.1.0")
    B.mark_dev(tools)
    frag = _frag(tools, "eclipseproc", "15.patch.md", "Fixed. Results are unchanged.")
    version, lines = B.release("", tools, r)
    assert version is None and "fragments are waiting in eclipseproc" in lines[0]
    (tools / "VERSION").write_text("1.5.0\n", newline="\n")
    assert "still waiting in eclipseproc" in B.verify("main", tools, r)[0]
    frag.unlink()
    (tools / "VERSION").write_text("1.4.0+dev\n", newline="\n")
    _git(r, "tag", "-d", "v1.4.0")
    version, lines = B.release("", tools, r)
    assert version is None and "fetch the tags" in lines[0]


def test_verify_catches_a_suite_version_that_is_wrong(released):
    r, tools = released
    for text, want in (("1.3.9\n", "is below main's 1.4.0"), ("1.4\n", "isn't one line"), ("", "isn't one line")):
        (tools / "VERSION").write_text(text, newline="\n")
        problems = B.verify("main", tools, r)
        assert len(problems) == 1 and want in problems[0], text
    _raise(tools, "1.1.0")
    (tools / "VERSION").write_text("1.4.1\n", newline="\n")
    assert "must be 1.5.0 or higher" in B.verify("main", tools, r)[0]


def test_release_starts_its_section_and_verify_waits_for_it(released):
    r, tools = released
    log = tools / "CHANGELOG.md"
    log.write_text("# Releases\n\nIntro.\n\n## 1.4.0\n\n- old\n")
    _raise(tools, "1.1.0")
    B.mark_dev(tools)
    B.release("", tools, r)
    assert log.read_text() == f"# Releases\n\nIntro.\n\n## 1.5.0\n\n- {B.TO_WRITE}\n\n## 1.4.0\n\n- old\n"
    assert "still to be written" in B.verify("main", tools, r)[0]
    _write_section(tools)
    assert B.verify("main", tools, r) == []
    B.release("2.0.0", tools, r)
    assert "## 2.0.0\n\n- Better eclipses.\n" in log.read_text() and "1.5.0" not in log.read_text(), "kept, renamed"
    log.write_text("# Releases\n")
    assert "no section says what the release brings" in B.verify("main", tools, r)[0]


def test_a_release_names_every_tool_with_breaking_changes(released):
    r, tools = released
    _raise(tools, "2.0.0")
    B.mark_dev(tools)
    assert B.release("", tools, r)[0] == "1.5.0"
    log = tools / "CHANGELOG.md"
    assert "**Breaking change** in eclipseproc" in log.read_text()
    _write_section(tools)
    assert "still to be written" in B.verify("main", tools, r)[0]
    log.write_text("# Releases\n\n## 1.5.0\n\n- Better.\n")
    assert "eclipseproc has breaking changes" in B.verify("main", tools, r)[0]
    log.write_text("# Releases\n\n## 1.5.0\n\n- **Breaking change** in eclipseproc: `--x` is gone.\n")
    assert B.verify("main", tools, r) == []


def _bump(tools: Path, tool: str, level: str, text: str) -> None:
    _frag(tools, tool, f"15.{level}.md", text)
    steps, problems = B.plan(tools)
    assert not problems
    B.apply(steps, tools)
    B.mark_dev(tools)


def test_a_release_names_a_breaking_change_in_a_tool_at_0x(released):
    """#1047: 0.30.0 goes to 0.31.0 for a break too, so only its label tells."""
    r, tools = released
    _git(r, "checkout", "-q", "main")
    _tool(tools, "cometproc", "0.30.0")
    _commit(r, "cometproc")
    _git(r, "tag", "-f", "v1.4.0")
    _git(r, "checkout", "-q", "-B", "feature")
    _bump(tools, "cometproc", "major", f"Gone. {BREAK} {SAME}")
    assert '"0.31.0"' in (tools / "cometproc/cometproc/__init__.py").read_text()
    assert B.release("", tools, r)[0] == "1.5.0"
    log = tools / "CHANGELOG.md"
    assert f"- **Breaking change** in cometproc: {B.SAY_BREAKS}" in log.read_text()
    log.write_text("# Releases\n\n## 1.5.0\n\n- Better.\n")
    assert "cometproc has breaking changes" in B.verify("main", tools, r)[0]


def test_a_release_names_the_tools_whose_results_change(released):
    r, tools = released
    _bump(tools, "eclipseproc", "patch", f"Fixed. {SAME}")
    assert B.release("", tools, r)[0] == "1.4.1"
    log = tools / "CHANGELOG.md"
    assert "Results change" not in log.read_text(), "nothing changed"
    log.unlink()
    (tools / "VERSION").write_text("1.4.0+dev\n", newline="\n")
    _bump(tools, "eclipseproc", "patch", f"Fixed. {CHANGE}")
    assert B.release("", tools, r)[0] == "1.4.1"
    assert f"- **Results change** in eclipseproc: {B.SAY_RESULTS}" in log.read_text()
    _write_section(tools)
    assert "still to be written" in B.verify("main", tools, r)[0]
    log.write_text(log.read_text().replace(B.SAY_RESULTS, "every corona. Run again."))
    assert B.verify("main", tools, r) == []
