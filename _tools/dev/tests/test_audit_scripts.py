"""The release audit's scripts on small made-up repositories with known answers: dev/small_faults.py, dev/lost_passages.py
and dev/documented_commands.py."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import documented_commands as D  # noqa: E402
import lost_passages as L  # noqa: E402
import small_faults as F  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Jane Doe", "-c", "user.email=jane@example.org", *args], cwd=repo, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout.strip()


# --------------------------------------------------------------------------- small_faults.py
MODULE = b'''"""Text with 5 < 6 in it."""
LIMIT = 4.0


def clip(x, name="a"):
    y = x + 3        # a note: 1 + 1
    if y > LIMIT:
        return LIMIT * 2
    return "%s" % name + "b" if name[1:] else y
'''


def test_the_places_for_a_fault():
    made = {(f.line, f.old, f.new) for f in F.faults(MODULE)}
    assert made == {(2, "4.0", "6.0"), (6, "+", "-"), (6, "3", "4"), (7, ">", "<="), (8, "*", "/"), (8, "2", "3")}
    for f in F.faults(MODULE):
        compile(f.put_in(MODULE), "clip.py", "exec")


@pytest.fixture
def small_repo(tmp_path):
    tools = tmp_path / "_tools"
    (tools / "faketool" / "faketool").mkdir(parents=True)
    (tools / "faketool" / "tests").mkdir()
    (tools / "faketool" / "faketool" / "__init__.py").write_text("")
    (tools / "faketool" / "faketool" / "clip.py").write_bytes(b"def clip(x):\n    return x if x < 10 else 10\n\n\ndef twice(x):\n    return x * 2\n")
    (tools / "faketool" / "tests" / "test_clip.py").write_text("from faketool.clip import clip\n\n\ndef test_clip():\n    assert clip(3) == 3 and clip(50) == 10\n")
    (tools / "faketool" / "tests" / "test_other.py").write_text("def test_other():\n    assert 'clip' != 'clap'\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    return tools


def test_faults_that_no_test_notices_are_listed(small_repo):
    module = "faketool/faketool/clip.py"
    tests = F.tests_of(module, small_repo)
    assert tests == ["faketool/tests/test_clip.py"]                          # test_other.py only has its name in a text
    before = (small_repo / module).read_bytes()
    tried, missed = F.try_faults(module, tests, 100, 1, small_repo)
    # x < 10 turned round and the 10 returned are noticed; the limit of 15 and twice(), which has no test, are not
    assert tried == 5 and [(f.line, f.old) for f in missed] == [(2, "10"), (6, "*"), (6, "2")]
    assert (small_repo / module).read_bytes() == before                      # the working tree is never touched


def test_faults_only_where_the_code_changed(small_repo):
    module = "faketool/faketool/clip.py"
    git(small_repo, "commit", "-qm", "first")
    path = small_repo / module
    path.write_bytes(path.read_bytes().replace(b"x * 2", b"x * 3") + b"\n\ndef more(x):\n    return x - 1\n")
    lines = F.changed_lines(module, "HEAD", small_repo)
    assert 6 in lines and 10 in lines and 2 not in lines
    tried, missed = F.try_faults(module, ["faketool/tests/test_clip.py"], 100, 1, small_repo, lines=lines)
    assert tried == 4 and [(f.line, f.old) for f in missed] == [(6, "*"), (6, "3"), (10, "-"), (10, "1")]


def test_tests_that_fail_without_a_fault_stop_it(small_repo):
    (small_repo / "faketool" / "tests" / "test_clip.py").write_text("def test_clip():\n    assert False\n")
    with pytest.raises(RuntimeError, match="the tests fail without a fault"):
        F.try_faults("faketool/faketool/clip.py", ["faketool/tests/test_clip.py"], 3, 1, small_repo)


# --------------------------------------------------------------------------- lost_passages.py
def test_a_passage_that_a_merge_dropped(tmp_path):
    doc = tmp_path / "guide.md"

    def commit(text: str, message: str) -> None:
        doc.write_text(text, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-qm", message)

    git(tmp_path, "init", "-q", "-b", "main")
    commit("# Guide\n\nThe first line.\n\nThe end.\n", "start")
    git(tmp_path, "tag", "v1")
    git(tmp_path, "checkout", "-qb", "side")
    commit("# Guide\n\nThe first line.\n\nKeep the dark frames of each camera in a folder [[2](#ref-a)].\n"
           "Long exposures need cooling, and flats need an even light.\n\nThe end.\n", "side")
    git(tmp_path, "checkout", "-q", "main")
    (tmp_path / "other.txt").write_text("x")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "main goes on")
    git(tmp_path, "merge", "-q", "--no-commit", "--no-ff", "side")
    # the merge drops one of the side's lines, and breaks and numbers the other another way
    commit("# Guide\n\nThe first line.\n\n- Long exposures need cooling, and\n  flats need an even light [[3](#ref-b)].\n\nThe end.\n", "merge side")
    found = L.lost("v1", repo=tmp_path)
    assert [x for lines in found.values() for x in lines] == [
        ("guide.md", 5, "Keep the dark frames of each camera in a folder [[2](#ref-a)].")]
    commit(doc.read_text(encoding="utf-8") + "\nKeep the dark frames of each camera in a folder.\n", "back again")
    assert L.lost("v1", repo=tmp_path) == {}


# --------------------------------------------------------------------------- documented_commands.py
DOC = """| Windows | `.venv\\Scripts\\python.exe -m faketool run --root "D:\\Astrophotography"`, then more |
| macOS and Linux | `.venv/bin/python -m faketool run --root /data/astro`, then more |

`python -m pytest` and `faketool run` are not commands to run here.

```
python -m faketool sky --root "D:\\Astrophotography" --place "New York=40.71,-74.01"
```
"""


def test_the_commands_of_a_doc():
    def found(system: str, text: str = DOC) -> list[tuple[int, str]]:
        return [(c.line, c.text.split(" ")[0]) for c in D.commands_in(text, "README.md", ["faketool"], system)]

    assert found("posix") == [(2, ".venv/bin/python"), (7, "python")]
    assert found("nt") == [(1, ".venv\\Scripts\\python.exe"), (7, "python")]
    assert found("posix", DOC.splitlines()[0]) == [(1, ".venv\\Scripts\\python.exe")]          # the only form there is
    assert D.arguments(D.commands_in(DOC, "", ["faketool"], "nt")[1].text, "../a photo folder") == (
        ["sky", "--root", "../a photo folder", "--place", "New York=40.71,-74.01"], True)


TOOL = '''import sys
from pathlib import Path
a = sys.argv[1:]
root = Path(a[a.index("--root") + 1])
if a[0] == "sky":                                     # a relative folder is taken from the wrong place
    (root if root.is_absolute() else Path("results")).mkdir(exist_ok=True)
    ((root if root.is_absolute() else Path("results")) / "sky.txt").write_text("x")
elif "--from" in a:
    (root / "done.txt").write_text(" ".join(a))
else:
    (root / "half.txt").write_text("x")
    print(f'Look at it, then resume with: python -m faketool run --root "{root}" --from stack (or stop here)')
    sys.exit(3)
'''


def test_a_command_that_pauses_goes_on_and_one_that_writes_elsewhere_is_wrong(tmp_path):
    tools = tmp_path / "_tools"
    (tools / "faketool" / "faketool").mkdir(parents=True)
    (tools / "faketool" / "faketool" / "__init__.py").write_text("")
    (tools / "faketool" / "faketool" / "__main__.py").write_text(TOOL)
    run, sky = D.commands_in(DOC, "README.md", ["faketool"], "posix")
    library = tmp_path / "my photos"
    library.mkdir()
    assert D.try_command(run, library, True, tools) == []
    assert (library / "done.txt").read_text().endswith("--from stack")        # the words after it aren't part of the command
    assert D.try_command(sky, library, False, tools) == []
    (library / "sky.txt").unlink()
    problems = D.try_command(sky, library, True, tools)
    assert len(problems) == 2 and problems[0].startswith("nothing new is in the library") and "results/sky.txt" in problems[1]


def test_the_docs_give_a_command_for_every_tool():
    assert {c.tool for c in D.documented()} == set(D.run_samples.TOOLS)
