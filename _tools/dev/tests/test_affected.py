"""Which suites a branch lower in a stack runs (dev/affected.py, #1635). No internet: GitHub's answers are made up."""
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOOLS / "dev"), str(TOOLS)]
import affected as A  # noqa: E402
import run_all_tests  # noqa: E402


@pytest.mark.parametrize("path, want", [
    ("_tools/planetproc/planetproc/look.py", "planetproc dev astrogui"),
    ("_tools/planetproc/tests/test_post.py", "planetproc dev"),
    ("_tools/planetproc/changes/12.patch.md", "dev astrogui"),
    ("_tools/astrogui/astrogui/ui/common.py", "astrogui dev"),
    ("_tools/astrocore/tests/test_keep.py", "astrocore dev"),
    ("_tools/dev/bump.py", "dev astrocore astrogui"),
    ("README.md", "dev astrogui"),
    ("_tools/astrocore/astrocore/finish.py", None), ("_tools/run_all_tests.py", None), ("_tools/sample_data/dng.py", None),
    ("_tools/astrogui/tests/gear_records/a.json", None), (".github/workflows/tests.yml", None), ("zensical.toml", None),
    ("_tools/newtool/newtool/cli.py", None), ("_tools/VERSION", None)])
def test_a_files_suites(path, want):
    assert A.suites_for(path) == (set(want.split()) if want else None)


def test_one_shared_file_is_enough_for_every_suite():
    need, why = A.suites(["README.md", "_tools/astrocore/astrocore/finish.py", "_tools/dev/bump.py"])
    assert need is None and "finish.py" in why
    assert A.suites([])[0] is None


def github(own, above, files):
    """GitHub's answers for one branch: its pull requests, those stacked on it, and the changed files."""
    def get(path, **q):
        if path.endswith("/files"):
            return files[(q["page"] - 1) * 100:q["page"] * 100]
        return [{"number": n} for n in (own if "head" in q else above)]
    return get


PLANET = [{"filename": "_tools/planetproc/planetproc/look.py"}]


def test_a_lower_branch_runs_what_it_touches():
    need, why = A.decide("o/r", "b", github([5], [6], PLANET))
    assert need == {"planetproc", "dev", "astrogui"} and "#6 is stacked on #5" in why


@pytest.mark.parametrize("own, above", [([5], []), ([], [6]), ([], []), ([5, 7], [6])])
def test_the_top_and_a_branch_without_a_pull_request_run_everything(own, above):
    assert A.decide("o/r", "b", github(own, above, PLANET))[0] is None


def test_every_page_of_files_is_read_and_too_many_run_everything():
    many = PLANET * 100 + [{"filename": "_tools/astrocore/astrocore/finish.py"}]
    assert A.decide("o/r", "b", github([5], [6], many))[0] is None
    assert A.decide("o/r", "b", github([5], [6], PLANET * A.MAX_FILES))[0] is None


def test_a_moved_file_counts_where_it_was():
    moved = [{"filename": "_tools/planetproc/planetproc/a.py", "previous_filename": "_tools/astrocore/astrocore/a.py"}]
    assert A.decide("o/r", "b", github([5], [6], moved))[0] is None


@pytest.mark.parametrize("within, only", [("", ""), ("astrocore,dev", "astrocore,dev")])
def test_without_an_answer_everything_runs(monkeypatch, tmp_path, capsys, within, only):
    def fail(*_a, **_k):
        raise TimeoutError
    monkeypatch.setattr(A.urllib.request, "urlopen", fail)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    assert A.main(["--repo", "o/r", "--branch", "b", "--within", within]) == 0
    assert (tmp_path / "out").read_text() == f"only={only}\n" and "couldn't be asked" in capsys.readouterr().out


def test_the_short_set_stays_short(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "decide", lambda *_: ({"planetproc", "dev", "astrogui"}, "why"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    A.main(["--repo", "o/r", "--branch", "b", "--within", "astrocore,dev"])
    assert (tmp_path / "out").read_text() == "only=dev\n"


def test_the_suites_exist_and_no_tool_uses_another():
    """What the rules rest on: a tool's code imports no other tool, so a change to it can't break that one's tests."""
    names = {s[0] for s in run_all_tests.SUITES}
    assert names == {*A.TOOLS, "astrocore", "astrogui", "dev", "sample_data"}, "a new suite needs a rule in affected.py"
    imports = re.compile(r"^\s*(?:from|import) (\w+)", re.M)
    for tool in A.TOOLS:
        for f in (TOOLS / tool / tool).rglob("*.py"):
            others = set(imports.findall(f.read_text(encoding="utf-8"))) & (set(A.TOOLS) | {"astrogui"}) - {tool}
            assert not others, f"{f.name} imports {others}: say so in affected.py"
