"""dev/core_minimums.py: what a tool uses of astrocore exists in the oldest version it accepts (#1148).
CI's lint job runs the script on the tools themselves: that needs the whole history, which the test jobs don't fetch."""
import ast
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core_minimums as M  # noqa: E402

OLD = """
LIMIT = 3
def shift(a, b, blur=1.0): ...
class Pool: ...
if LIMIT:
    def inside(): ...
"""


@pytest.fixture
def old(monkeypatch):
    """An old astrocore with one module, stars, and the package itself."""
    have = {"stars": M._names(ast.parse(textwrap.dedent(OLD))), "": {"require": None}}
    monkeypatch.setattr(M, "module_at", lambda commit, module: have.get(module))


def lacks(code: str) -> list[str]:
    found = (M.missing("old", m, n, c) for _line, m, n, c in M.uses(ast.parse(textwrap.dedent(code))))
    return sorted({f for f in found if f})


def test_what_the_old_version_has_is_no_problem(old):
    assert lacks("""
        from astrocore import stars
        from astrocore.stars import Pool, inside
        stars.shift(1, 2, blur=3)
        stars.LIMIT
    """) == []


def test_a_new_module_function_and_argument_are_found(old):
    assert lacks("from astrocore.phaseshift import phase_correlate") == ["astrocore.phaseshift"]
    assert lacks("from astrocore import stars as S\nS.track()") == ["astrocore.stars.track"]
    assert lacks("from astrocore.stars import shift\nshift(1, 2, fast=True)") == ["astrocore.stars.shift(fast=)"]


def test_a_local_variable_hides_a_module_of_its_name(old):
    assert lacks("""
        from astrocore import stars
        def f():
            stars = []
            stars.append(1)
        def g(stars):
            stars.append(1)
    """) == []


def test_versions_are_compared_as_numbers():
    assert M.key("1.10.0") > M.key("1.9.3")


def test_a_number_main_has_is_judged_by_mains_commit(monkeypatch):
    """A stacked branch that used 1.50.0 before main released it (#1279)."""
    def log(*sets):
        return "".join(f'\0{letter * 40}\n+__version__ = "{v}"\n' for letter, v in sets)

    logs = {"HEAD": log(("a", "1.50.0"), ("b", "1.53.0")), "origin/main": log(("c", "1.50.0"))}
    monkeypatch.setattr(M, "_git", lambda *args: logs.get(args[args.index("--first-parent") + 1]))
    M.releases.cache_clear()
    try:
        assert M.commit_of("1.50.0") == "c" * 40
        assert M.commit_of("1.53.0") == "b" * 40  # not on main yet: the branch's
        del logs["origin/main"]
        M.releases.cache_clear()
        assert M.commit_of("1.50.0") == "a" * 40
    finally:
        M.releases.cache_clear()



@pytest.fixture
def suite(monkeypatch, tmp_path):
    """A small suite: astrocore 1.4.0 with a new function, and a tool that asks for 1.3.0 and calls it."""
    core = tmp_path / "_tools" / "astrocore" / "astrocore"
    tool = tmp_path / "_tools" / "ourproc" / "ourproc"
    for d in (core, tool, tmp_path / "_tools" / "astrocore" / "changes"):
        d.mkdir(parents=True)
    (core / "__init__.py").write_text('__version__ = "1.4.0"\n', encoding="utf-8")
    (core / "stars.py").write_text("def track(): ...\n", encoding="utf-8")
    (tool / "__init__.py").write_text('"""Needs astrocore 1.3.0 or newer."""\nimport astrocore\nfrom astrocore import stars\n'
                                      'astrocore.require("ourproc", "1.3.0")\nstars.track()\n', encoding="utf-8")
    (tool / "cli.py").write_text('INFO = {"requires": ["astrocore >= 1.3.0 (next to it)"]}\nOTHER = "1.3.0"\n', encoding="utf-8")
    (tool.parent / "pyproject.toml").write_text('dependencies = ["astrocore>=1.3.0", "numpy>=1.3.0"]\n', encoding="utf-8")
    (tool.parent / "requirements.txt").write_text("numpy>=1.3.0\n# astrocore >= 1.3.0 isn't installed from here\n", encoding="utf-8")
    monkeypatch.setattr(M, "TOOLS_DIR", tmp_path / "_tools")
    monkeypatch.setattr(M, "WAITS", tmp_path / "_tools" / "astrocore" / "changes")
    monkeypatch.setattr(M, "commit_of", lambda version: version)
    monkeypatch.setattr(M, "_git", lambda *args: "false" if args[0] == "rev-parse" else "" if args[-1].endswith("/stars.py") else None)
    M.module_at.cache_clear()
    yield tmp_path / "_tools"
    M.module_at.cache_clear()


def test_a_use_of_code_without_a_number_waits_for_it(suite, capsys):
    fragment = suite / "astrocore" / "changes" / "12.minor.md"
    fragment.write_text("New `stars.track`.", encoding="utf-8")
    assert M.main([]) == 0 and "waiting for astrocore's next version" in capsys.readouterr().out
    assert M.main(["--raise"]) == 1                                     # bump.py comes first
    (suite / "ourproc" / "ourproc" / "more.py").write_text("from astrocore import stars\nstars.gone()\n", encoding="utf-8")
    assert M.main([]) == 1 and "astrocore.stars.gone" in capsys.readouterr().out   # this astrocore hasn't got it either
    (suite / "ourproc" / "ourproc" / "more.py").unlink()
    fragment.unlink()                                                   # bump.py has run
    assert M.main([]) == 1 and "ourproc asks for astrocore 1.3.0, which has no astrocore.stars.track" in capsys.readouterr().out


def test_raise_sets_the_minimum_in_all_its_places(suite, capsys):
    assert M.main(["--raise"]) == 0
    tool = suite / "ourproc"
    assert 'require("ourproc", "1.4.0")' in (text := (tool / "ourproc" / "__init__.py").read_text(encoding="utf-8")) and "astrocore 1.4.0 or" in text
    assert (tool / "ourproc" / "cli.py").read_text(encoding="utf-8").count("1.4.0") == 1          # not every 1.3.0
    assert (tool / "pyproject.toml").read_text(encoding="utf-8") == 'dependencies = ["astrocore>=1.4.0", "numpy>=1.3.0"]\n'
    assert (tool / "requirements.txt").read_text(encoding="utf-8") == "numpy>=1.3.0\n# astrocore >= 1.4.0 isn't installed from here\n"
    assert M.minimum("ourproc") == "1.4.0" and "cli.py" in capsys.readouterr().out
    assert M.main(["--raise"]) == 0 and capsys.readouterr().out == ""
