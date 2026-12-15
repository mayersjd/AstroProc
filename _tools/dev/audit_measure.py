#!/usr/bin/env python3
"""The release audit's measurements (_tools/docs/RELEASE-AUDIT.md, *Measurements*), made the same way each time.

    python dev/audit_measure.py                      # from _tools: this checkout, as a Markdown comment
    python dev/audit_measure.py --compare v1.4.0     # with the change since the last audit (a tag or a commit)
    python dev/audit_measure.py --coverage           # also coverage per tool (needs pytest-cov)
    python dev/audit_measure.py --json               # the figures as JSON

The output is the comment the tracking issue gets. What it measures, with the standard library only:

  lines            lines of Python per tool, code and tests apart (tests: anything in a tests folder,
                   test_*.py, conftest.py), and the suite's own scripts in _tools; .venv, build and
                   hidden folders left out
  long modules     code modules over 1,000 lines
  long functions   functions and methods over 100 and over 150 lines (from `def` to the last line)
  complexity       cyclomatic complexity counted the way `radon cc` counts it, for the functions and
                   methods radon lists (closures and test code left out): grade D is 21 to 30, E 31 to
                   40, F 41 and over
  wider ruff rules the totals of `ruff check --select B,C4,SIM,PERF,RUF,PL,ARG` (needs ruff, as the lint does)
  coverage         with --coverage: the quick pytest steps of run_all_tests.py, each with --cov, in the
                   tool's own Python; that Python needs pytest-cov, or the tool's coverage reads "not measured"

--compare checks REF out into a temporary git worktree and measures it the same way (without coverage). Each
figure then shows the change in brackets, and the functions at grade D or worse that are new at D or grew by
5 or more are listed: those are the ones the audit looks at.

Other measurements come from elsewhere: the docs from dev/docs_audit.py, and vulture, the full suite and
pip-audit by hand (RELEASE-AUDIT.md).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
REPO = TOOLS_DIR.parent

SCRIPTS = "scripts"                         # the .py files directly in _tools
WIDE_RULES = "B,C4,SIM,PERF,RUF,PL,ARG"
LONG_MODULE = 1000
LONG_FUNCTION = (100, 150)
GRADES = (("F", 41), ("E", 31), ("D", 21), ("C", 11), ("B", 6), ("A", 1))
KEEP_FROM = 11                              # functions kept in the figures: grade C or worse, or long
GREW = 5
SKIP_DIRS = {".venv", "venv", "build", "dist", "__pycache__", "node_modules"}
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


# ---- complexity, as radon counts it (radon/visitors.py, ComplexityVisitor) ----

def _decisions(node: ast.AST) -> int:
    """What one node adds to its function's complexity, not counting its children."""
    kind = type(node).__name__
    if kind == "Try":                       # radon 6 counts Try (and not TryStar): each handler, and the else
        return len(node.handlers) + bool(node.orelse)
    if kind == "BoolOp":
        return len(node.values) - 1
    if kind in ("If", "IfExp", "Assert"):
        return 1
    if kind == "Match":
        wildcard = any(getattr(case.pattern, "pattern", False) is None for case in node.cases)
        return max(0, len(node.cases) - wildcard)
    if kind in ("For", "While", "AsyncFor"):
        return 1 + bool(node.orelse)
    if kind == "comprehension":
        return 1 + len(node.ifs)
    return 0


def complexity(func: ast.AST) -> int:
    """1 plus the decisions in the body; a function or class defined inside counts on its own (radon #68),
    and radon doesn't look inside an assert."""
    total = 1
    stack = list(func.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (*DEFS, ast.ClassDef)):
            continue
        total += _decisions(node)
        if not isinstance(node, ast.Assert):
            stack.extend(ast.iter_child_nodes(node))
    return total


def functions(nodes: list[ast.stmt], classname: str | None = None):
    """(name, node) of every function radon lists: the module's own and its classes' methods (also inside an
    if or a try), but not closures or the methods of a class inside a class."""
    stack = list(reversed(nodes))
    while stack:
        node = stack.pop()
        if isinstance(node, DEFS):
            yield (f"{classname}.{node.name}" if classname else node.name), node
        elif isinstance(node, ast.ClassDef):
            if classname is None:
                yield from functions(node.body, node.name)
        else:
            stack.extend(reversed(list(ast.iter_child_nodes(node))))


def grade(cc: int) -> str:
    return next(letter for letter, low in GRADES if cc >= low)


# ---- what is measured ----

def groups(tools_dir: Path) -> list[str]:
    """The tools (a folder holding a package of its own name), dev, and the scripts in _tools."""
    names = [d.name for d in sorted(tools_dir.iterdir())
             if d.is_dir() and not d.name.startswith(".") and (d / d.name / "__init__.py").is_file()]
    if (tools_dir / "dev").is_dir():
        names.append("dev")
    return [*names, SCRIPTS]


def python_files(tools_dir: Path, group: str) -> list[Path]:
    if group == SCRIPTS:
        return sorted(tools_dir.glob("*.py"))
    base = tools_dir / group
    return sorted(p for p in base.rglob("*.py")
                  if not any(part in SKIP_DIRS or part.startswith(".") for part in p.relative_to(base).parts))


def is_test(rel: Path) -> bool:
    return "tests" in rel.parts or rel.name.startswith("test_") or rel.name == "conftest.py"


def short_path(rel: Path, group: str) -> str:
    """astrocore/astrocore/finish.py -> finish.py, the way the audit names a module."""
    parts = rel.parts
    for _ in range(2):                      # the tool's folder, then its package
        if len(parts) > 1 and parts[0] == group:
            parts = parts[1:]
    return Path(*parts).as_posix()


def measure_file(path: Path, rel: Path, group: str) -> tuple[int, list[dict], str | None]:
    """Its line count, its functions worth keeping, and an error if it doesn't parse."""
    data = path.read_bytes()
    lines = data.count(b"\n")                # as `wc -l` counts
    try:
        tree = ast.parse(data, filename=str(path))
    except (SyntaxError, ValueError) as e:
        return lines, [], f"{group}/{short_path(rel, group)}: {e}"
    kept = []
    for name, node in functions(tree.body):
        cc, length = complexity(node), node.end_lineno - node.lineno + 1
        if cc >= KEEP_FROM or length > LONG_FUNCTION[0]:
            kept.append({"tool": group, "module": short_path(rel, group), "name": name,
                         "lines": length, "complexity": cc})
    return lines, kept, None


def measure_tree(tools_dir: Path) -> dict:
    result = {"tools": {}, "long_modules": [], "functions": [], "errors": []}
    for group in groups(tools_dir):
        code = tests = 0
        for path in python_files(tools_dir, group):
            rel = path.relative_to(tools_dir)
            if is_test(rel):
                tests += path.read_bytes().count(b"\n")
                continue
            lines, kept, error = measure_file(path, rel, group)
            code += lines
            result["functions"] += kept
            result["errors"] += [error] if error else []
            if lines > LONG_MODULE:
                result["long_modules"].append({"tool": group, "module": short_path(rel, group), "lines": lines})
        result["tools"][group] = {"code": code, "tests": tests}
    result["long_modules"].sort(key=lambda m: -m["lines"])
    result["functions"].sort(key=lambda f: (-f["complexity"], f["tool"], f["module"], f["name"]))
    return result


def ruff_totals(tools_dir: Path) -> dict | None:
    ruff = shutil.which("ruff")
    if not ruff:
        return None
    p = subprocess.run([ruff, "check", ".", "--select", WIDE_RULES, "--statistics", "--exit-zero",
                        "--output-format", "json"], cwd=tools_dir, capture_output=True, text=True)
    try:
        rules = {r["code"] or r["name"]: r["count"] for r in json.loads(p.stdout or "[]")}
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    return {"total": sum(rules.values()), "rules": dict(sorted(rules.items(), key=lambda kv: -kv[1]))}


def measure(tools_dir: Path) -> dict:
    result = measure_tree(tools_dir)
    result["commit"] = git(tools_dir, "rev-parse", "--short", "HEAD")
    result["ruff"] = ruff_totals(tools_dir)
    return result


def git(where: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def measure_ref(repo: Path, ref: str, tools_rel: str = "_tools") -> dict:
    """Measure REF from a temporary worktree, which is removed again afterwards."""
    root = Path(tempfile.mkdtemp(prefix="audit-measure-"))
    shutil.rmtree(root)
    p = subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", "-q", str(root), ref],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"can't check out {ref}: {p.stderr.strip()}\n"
                         f"(a shallow clone may need `git fetch origin {ref}` first)")
    try:
        result = measure(root / tools_rel)
    finally:
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(root)], capture_output=True)
    result["ref"] = ref
    return result


# ---- coverage ----

def coverage(tools_dir: Path, only: list[str], runner=subprocess.run) -> dict[str, str]:
    """Coverage per tool, from run_all_tests.py's quick pytest steps, each run with --cov."""
    spec = importlib.util.spec_from_file_location("run_all_tests", tools_dir / "run_all_tests.py")
    rat = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rat)
    out = {}
    for name, folder, steps in rat.SUITES:
        if (only and name not in only) or name not in groups(tools_dir):
            continue
        args = [a for _label, a, pytest, slow in steps if pytest and not slow]
        out[name] = _cover(rat.python_for(name, tools_dir / folder, None)[0], tools_dir / folder,
                           name, args, runner) if args else "no pytest suite"
    return out


def _cover(py: list[str], folder: Path, name: str, steps: list[list[str]], runner) -> str:
    if runner([*py, "-c", "import pytest_cov"], capture_output=True).returncode != 0:
        return "not measured (no pytest-cov)"
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp, "coverage.json")
        target = "." if name == "dev" else name
        failed = False
        for i, args in enumerate(steps):
            extra = ["--cov-append"] if i else []
            p = runner([*py, *args, f"--cov={target}", *extra, f"--cov-report=json:{report}"],
                       cwd=folder, capture_output=True)
            failed |= p.returncode != 0
        try:
            percent = json.loads(report.read_text(encoding="utf-8"))["totals"]["percent_covered"]
        except (OSError, ValueError, KeyError):
            return "not measured (pytest failed)"
    return f"{percent:.0f} %" + (" (some tests failed)" if failed else "")


# ---- the comment ----

def change(now: int | float, before: int | float | None) -> str:
    if before is None:
        return ""
    d = now - before
    return " (±0)" if d == 0 else f" ({d:+,})"


def complexity_counts(functions_: list[dict]) -> dict[str, int]:
    return {letter: sum(f["complexity"] >= low for f in functions_) for letter, low in GRADES[:3]}


def long_counts(functions_: list[dict]) -> tuple[int, int]:
    return tuple(sum(f["lines"] > n for f in functions_) for n in LONG_FUNCTION)


def grew(now: dict, before: dict) -> list[tuple[dict, int | None]]:
    """Functions at grade D or worse that were below D (or not there) before, or that grew by GREW or more."""
    old = {(f["tool"], f["module"], f["name"]): f["complexity"] for f in before["functions"]}
    out = []
    for f in now["functions"]:
        was = old.get((f["tool"], f["module"], f["name"]))
        low = GRADES[2][1]
        if f["complexity"] >= low and (was is None or was < low or f["complexity"] - was >= GREW):
            out.append((f, was))
    return out


def _lines_table(now: dict, before: dict | None, cov: dict | None) -> list[str]:
    old = (before or {}).get("tools", {})
    head = "| Tool | Lines of code | Lines of tests |" + (" Coverage |" if cov else "")
    out = [head, "|---|---:|---:|" + ("---:|" if cov else "")]
    for tool, t in now["tools"].items():
        o = old.get(tool, {})
        row = (f"| {tool} | {t['code']:,}{change(t['code'], o.get('code', 0) if before else None)} "
               f"| {t['tests']:,}{change(t['tests'], o.get('tests', 0) if before else None)} |")
        out.append(row + (f" {cov.get(tool, '')} |" if cov else ""))
    total = {k: sum(t[k] for t in now["tools"].values()) for k in ("code", "tests")}
    was = {k: sum(t[k] for t in old.values()) for k in ("code", "tests")} if before else {}
    out.append(f"| **total** | **{total['code']:,}**{change(total['code'], was.get('code'))} "
               f"| **{total['tests']:,}**{change(total['tests'], was.get('tests'))} |" + (" |" if cov else ""))
    return out


def _modules_row(now: dict, before: dict | None) -> str:
    mods = now["long_modules"]
    names = ", ".join(f"{m['tool']} `{m['module']}` {m['lines']:,}" for m in mods)
    count = f"{len(mods)}{change(len(mods), len(before['long_modules']) if before else None)}"
    return f"| Modules over {LONG_MODULE:,} lines | {count}" + (f": {names}" if names else "") + " |"


def _functions_rows(now: dict, before: dict | None) -> list[str]:
    n100, n150 = long_counts(now["functions"])
    b100, b150 = long_counts(before["functions"]) if before else (None, None)
    longest = [f for f in now["functions"] if f["lines"] > LONG_FUNCTION[1]]
    names = ", ".join(f"{f['tool']} `{f['name']}` {f['lines']}" for f in longest)
    counts = complexity_counts(now["functions"])
    was = complexity_counts(before["functions"]) if before else {}
    worst = now["functions"][0] if now["functions"] else None
    worst_text = f"; worst `{worst['name']}` ({worst['tool']}) {grade(worst['complexity'])} {worst['complexity']}" \
        if worst else ""
    return [
        f"| Functions over {LONG_FUNCTION[0]} lines / over {LONG_FUNCTION[1]} | {n100}{change(n100, b100)} / "
        f"{n150}{change(n150, b150)}" + (f" ({names})" if names else "") + " |",
        f"| Functions at complexity grade D or worse (as `radon cc -n D`) | {counts['D']}{change(counts['D'], was.get('D'))} "
        f"({counts['E']}{change(counts['E'], was.get('E'))} at E or worse, {counts['F']}{change(counts['F'], was.get('F'))}"
        f" at F{worst_text}) |",
    ]


def _ruff_row(now: dict, before: dict | None) -> str:
    r = now.get("ruff")
    if not r:
        return f"| ruff, wider rules (`{WIDE_RULES}`) | not measured (no ruff) |"
    was = (before or {}).get("ruff") or {}
    top = ", ".join(f"`{code}` {n:,}" for code, n in list(r["rules"].items())[:5])
    return (f"| ruff, wider rules (`{WIDE_RULES}`) | {r['total']:,}{change(r['total'], was.get('total'))} "
            f"in all; most: {top} |")


def _grew_section(now: dict, before: dict) -> list[str]:
    rows = grew(now, before)
    out = ["", f"**At grade D or worse and new there, or grown by {GREW} or more since {before['ref']}:** "
           + (f"{len(rows)}" if rows else "none")]
    if rows:
        out += ["", "| Function | Tool | Module | Now | Before |", "|---|---|---|---:|---:|"]
        out += [f"| `{f['name']}` | {f['tool']} | `{f['module']}` | {grade(f['complexity'])} {f['complexity']} | "
                + (f"{grade(was)} {was}" if was is not None else "under 11, or new") + " |" for f, was in rows]
    return out


def report(now: dict, before: dict | None = None, cov: dict | None = None) -> str:
    title = f"## Measurements (`{now['commit'] or 'working tree'}`"
    title += f", compared with {before['ref']} `{before['commit']}`)" if before else ")"
    out = [title, ""]
    if before:
        out += [f"Changes since {before['ref']} are in brackets.", ""]
    out += _lines_table(now, before, cov)
    out += ["", "| Measure | Value |", "|---|---|", _modules_row(now, before), *_functions_rows(now, before),
            _ruff_row(now, before)]
    if before:
        out += _grew_section(now, before)
    if now["errors"]:
        out += ["", "Not measured (doesn't parse): " + "; ".join(now["errors"])]
    out += ["", "By hand or from other scripts: vulture, the full suite, pip-audit, duplicated functions, "
                "and the docs (`python dev/docs_audit.py`)."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--compare", metavar="REF", help="also measure this tag, branch or commit, and show the change")
    ap.add_argument("--coverage", nargs="*", metavar="TOOL",
                    help="also measure coverage (every tool, or only the ones named); needs pytest-cov")
    ap.add_argument("--json", action="store_true", help="print the figures as JSON")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    now = measure(TOOLS_DIR)
    before = measure_ref(REPO, a.compare) if a.compare else None
    cov = coverage(TOOLS_DIR, a.coverage) if a.coverage is not None else None
    if a.json:
        print(json.dumps({"now": now, "before": before, "coverage": cov}, indent=1))
    else:
        print(report(now, before, cov))
    return 0


if __name__ == "__main__":
    sys.exit(main())
