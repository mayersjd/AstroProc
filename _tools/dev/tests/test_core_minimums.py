"""dev/core_minimums.py: what a tool uses of astrocore exists in the oldest version it accepts (#1148)."""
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


def test_the_tools_ask_for_enough():
    if (M._git("rev-parse", "--is-shallow-repository") or "true").strip() == "true":
        pytest.skip("a shallow clone: CI's lint job runs the script with the whole history")
    assert M.main([]) == 0
