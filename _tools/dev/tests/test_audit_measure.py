"""dev/audit_measure.py, the release audit's measurements, on made-up code with known answers.

The complexity figures follow radon's rules (radon/visitors.py); on the v1.4.0 audit's commit the script
gives the same counts as the audit's radon run in #95 (170 at grade D or worse, 70 at E, 40 at F)."""
import ast
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_measure as A  # noqa: E402

SOURCE = '''
def plain():
    return 1

def branches(x):
    if x > 2:
        return 1
    elif x > 1:
        return 2
    else:
        return 3

def loops(xs):
    for x in xs:
        pass
    else:
        pass
    while xs:
        xs = xs[1:]

def errors():
    try:
        pass
    except ValueError:
        pass
    except KeyError:
        pass
    else:
        pass
    finally:
        pass

def logic(a, b, c):
    return a and b or c

def comprehensions(xs):
    return [x for x in xs if x if x > 1] + [y for y in xs]

def checks(x):
    assert x and x > 1
    return 1 if x else 2

def outer(x):
    def inner():
        if x:
            return 1
        return 2
    if x:
        return inner()
    return 0

def with_lambda(xs):
    return sorted(xs, key=lambda v: v if v else 0)

def matching(x):
    match x:
        case 1:
            return "one"
        case 2:
            return "two"
        case _:
            return "other"

class Thing:
    def method(self):
        if self:
            return 1
        return 0

    class Inner:
        def hidden(self):
            return 1

if True:
    def guarded():
        return 1
'''

# 1 + if/elif 2; for with else 2 and while 1; two handlers and the else; `or` over an `and`; a
# comprehension with two ifs and one without; an assert (radon doesn't look inside it) and a
# conditional expression; a closure counts on its own; inside a lambda counts; three cases, one of them _
EXPECTED = {"plain": 1, "branches": 3, "loops": 4, "errors": 4, "logic": 3, "comprehensions": 5, "checks": 3,
            "outer": 2, "with_lambda": 2, "matching": 3, "Thing.method": 2, "guarded": 1}


def test_complexity_as_radon_counts_it():
    found = {name: A.complexity(node) for name, node in A.functions(ast.parse(SOURCE).body)}
    assert found == EXPECTED            # no `inner` (a closure) and no `Thing.Inner.hidden`, as in radon


def test_grades():
    assert [A.grade(n) for n in (1, 5, 6, 10, 11, 20, 21, 30, 31, 40, 41, 99)] == list("AABBCCDDEEFF")


def branchy(name: str, decisions: int, padding: int = 0) -> str:
    """A function of complexity 1 + decisions, with padding blank-ish lines to make it long."""
    body = "".join(f"    if x == {i}:\n        x += 1\n" for i in range(decisions))
    body += "".join("    x = x  # padding\n" for _ in range(padding))
    return f"def {name}(x):\n{body}    return x\n"


def make_tools(root: Path) -> Path:
    tools = root / "_tools"
    pkg = tools / "faketool" / "faketool"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    filler = "".join(f"# line {i}\n" for i in range(900))
    (pkg / "core.py").write_text(branchy("tangled", 24) + branchy("long_one", 0, padding=160) + filler)
    (tools / "faketool" / "tests").mkdir()
    (tools / "faketool" / "tests" / "test_core.py").write_text(branchy("test_tangled", 40) + "x = 1\n")
    venv = tools / "faketool" / ".venv" / "lib"
    venv.mkdir(parents=True)
    (venv / "site.py").write_text(branchy("vendored", 50))
    (tools / "notatool").mkdir()
    (tools / "notatool" / "x.py").write_text("x = 1\n")
    (tools / "dev").mkdir()
    (tools / "dev" / "helper.py").write_text(branchy("helper", 2))
    (tools / "run_things.py").write_text(branchy("main", 35))
    return tools


def test_lines_long_modules_and_functions(tmp_path):
    r = A.measure_tree(make_tools(tmp_path))
    assert list(r["tools"]) == ["faketool", "dev", "scripts"]          # notatool has no package
    core_lines = len((tmp_path / "_tools/faketool/faketool/core.py").read_text().splitlines())
    assert r["tools"]["faketool"] == {"code": core_lines, "tests": 2 + 2 * 40 + 1}   # .venv left out
    assert r["tools"]["dev"]["code"] == 6
    assert r["long_modules"] == [{"tool": "faketool", "module": "core.py", "lines": core_lines}]
    by_name = {f["name"]: f for f in r["functions"]}
    assert set(by_name) == {"tangled", "long_one", "main"}            # helper is simple, tests left out
    assert by_name["tangled"]["complexity"] == 25 and by_name["main"]["complexity"] == 36
    assert by_name["long_one"]["lines"] == 162
    assert A.long_counts(r["functions"]) == (1, 1)
    assert A.complexity_counts(r["functions"]) == {"F": 0, "E": 1, "D": 2}


def test_a_file_that_does_not_parse(tmp_path):
    tools = make_tools(tmp_path)
    (tools / "dev" / "broken.py").write_text("def nope(:\n")
    r = A.measure_tree(tools)
    assert len(r["errors"]) == 1 and r["errors"][0].startswith("dev/broken.py")


def test_compare_with_an_older_commit(tmp_path):
    tools = make_tools(tmp_path)
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "before"], check=True)
    core = tools / "faketool" / "faketool" / "core.py"
    core.write_text(core.read_text().replace(branchy("tangled", 24), branchy("tangled", 30))
                    + branchy("fresh", 22))
    (tools / "dev" / "helper.py").write_text(branchy("helper", 21))
    now = A.measure(tools)
    before = A.measure_ref(tmp_path, "HEAD", "_tools")
    assert before["ref"] == "HEAD" and before["commit"]
    worktrees = subprocess.run([*git, "worktree", "list"], capture_output=True, text=True, check=True).stdout
    assert len(worktrees.splitlines()) == 1                             # the temporary one is gone again
    grew = {f["name"]: was for f, was in A.grew(now, before)}
    assert grew == {"tangled": 25, "fresh": None, "helper": None}        # main stayed at 36
    text = A.report(now, before)
    assert "| faketool |" in text and "(+" in text
    assert "| `tangled` | faketool | `core.py` | E 31 | D 25 |" in text
    assert "| `helper` | dev | `helper.py` | D 22 | under 11, or new |" in text


def fake_run_all_tests(tools: Path) -> None:
    (tools / "run_all_tests.py").write_text(
        'SUITES = [("faketool", "faketool", [("unit", ["-m", "pytest", "-q", "tests"], True, False),\n'
        '                                     ("slow", ["-m", "pytest", "tests/test_slow.py"], True, True)]),\n'
        '          ("dev", "dev", [("checks", ["checks.py"], False, False)])]\n'
        'def python_for(name, folder, override):\n'
        '    return ["py"], "fake"\n')


def test_coverage(tmp_path):
    tools = make_tools(tmp_path)
    fake_run_all_tests(tools)
    calls = []

    def runner(argv, **kw):
        calls.append(argv)
        report = next((a.split(":", 1)[1] for a in argv if a.startswith("--cov-report=json:")), None)
        if report:
            Path(report).write_text(json.dumps({"totals": {"percent_covered": 72.6}}))
        return subprocess.CompletedProcess(argv, 0)

    assert A.coverage(tools, [], runner) == {"faketool": "73 %", "dev": "no pytest suite"}
    assert len(calls) == 2 and "--cov=faketool" in calls[1] and "tests/test_slow.py" not in calls[1]
    missing = A.coverage(tools, ["faketool"], lambda argv, **kw: subprocess.CompletedProcess(argv, 1))
    assert missing == {"faketool": "not measured (no pytest-cov)"}


def test_the_comment_without_a_comparison(tmp_path):
    r = A.measure_tree(make_tools(tmp_path))
    r["commit"], r["ruff"] = "abc1234", {"total": 3, "rules": {"PLR2004": 2, "B007": 1}}
    text = A.report(r, cov={"faketool": "73 %"})
    assert text.startswith("## Measurements (`abc1234`)")
    assert "| Modules over 1,000 lines | 1: faketool `core.py`" in text
    assert "| 1 / 1 (faketool `long_one` 162) |" in text
    assert "2 (1 at E or worse, 0 at F; worst `main` (scripts) E 36)" in text
    assert "3 in all; most: `PLR2004` 2, `B007` 1" in text
    assert "| faketool |" in text and "73 % |" in text and "(+" not in text
