"""Do the tests notice a fault? Makes small faults in one module, one at a time, runs its tests after each, and lists the
faults that no test noticed (the release audit, area 5).

    python dev/small_faults.py astrocore/astrocore/deconv.py                        # ten faults, the module's own tests
    python dev/small_faults.py astrocore/astrocore/deconv.py --faults 30 --seed 2   # other places, more of them
    python dev/small_faults.py astrocore/astrocore/deconv.py --since v1.9.0         # only where the code changed since then
    python dev/small_faults.py deepskyproc/deepskyproc/finish.py deepskyproc/tests/test_finish.py deepskyproc/tests/unit_check.py

A fault turns a comparison round, swaps a plus and a minus (or times and divided by), or changes a constant by half. The
working tree is never touched: the tracked files under _tools, as they are now, are copied to a temporary folder first.

With no tests named, the ones run are the test_*.py files that import the module: its own tool's, or else the other tools'. A test
file that isn't a pytest one (unit_check.py) is run as a script. A test that runs far longer than without a fault counts as noticing it.

A person reads the list: some faults change nothing that matters, such as a limit no real value comes near. Check what is
left against the tool's slow end-to-end checks. Exit code 0 when the faults were tried, 1 when the tests fail without one.
"""
from __future__ import annotations

import argparse
import ast
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import docs_audit as A

TOOLS_DIR = Path(__file__).resolve().parents[1]
ROUND = {ast.Lt: ("<", ">="), ast.LtE: ("<=", ">"), ast.Gt: (">", "<="), ast.GtE: (">=", "<"), ast.Eq: ("==", "!="), ast.NotEq: ("!=", "==")}
SWAP = {ast.Add: ("+", "-"), ast.Sub: ("-", "+"), ast.Mult: ("*", "/"), ast.Div: ("/", "*")}


@dataclass(frozen=True)
class Fault:
    start: int          # the bytes of the source that it replaces
    end: int
    old: str
    new: str
    line: int

    def put_in(self, source: bytes) -> bytes:
        return source[:self.start] + self.new.encode() + source[self.end:]


def _is_text(node: ast.AST) -> bool:
    return isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)))


def faults(source: bytes) -> list[Fault]:
    """Every place in the module where a small fault can be made, in the order of the file."""
    tree = ast.parse(source)
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    indices = {id(n) for s in ast.walk(tree) if isinstance(s, ast.Subscript) for n in ast.walk(s.slice)}
    out: list[Fault] = []

    def at(line: int, col: int) -> int:
        return starts[line - 1] + col

    def between(a: ast.expr, b: ast.expr, old: str, new: str) -> None:
        s, e = at(a.end_lineno, a.end_col_offset), at(b.lineno, b.col_offset)
        i = source[s:e].find(old.encode())
        if i >= 0:
            out.append(Fault(s + i, s + i + len(old), old, new, source.count(b"\n", 0, s + i) + 1))

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in ROUND:
            between(node.left, node.comparators[0], *ROUND[type(node.ops[0])])
        elif isinstance(node, ast.BinOp) and type(node.op) in SWAP and not (_is_text(node.left) or _is_text(node.right)):
            between(node.left, node.right, *SWAP[type(node.op)])
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float) and node.value and id(node) not in indices:
            v = node.value * 1.5 if isinstance(node.value, float) else node.value + max(1, node.value // 2)
            s, e = at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)
            out.append(Fault(s, e, source[s:e].decode(), repr(v), node.lineno))
    return sorted((f for f in set(out) if _changes(source, f, tree)), key=lambda f: (f.start, f.new))


def _changes(source: bytes, fault: Fault, tree: ast.AST) -> bool:
    """Whether the fault leaves a program that reads, and another one: not so for a sign inside a comment."""
    a, b = max(0, source.rfind(b"\n", 0, fault.start)), fault.start
    if b"#" not in source[a:b]:
        return True
    try:
        return ast.dump(ast.parse(fault.put_in(source))) != ast.dump(tree)
    except SyntaxError:
        return False


def _imports(source: str, name: str) -> bool:
    """Whether the source imports the module, by any of the ways to write that."""
    for node in ast.walk(ast.parse(source)):
        names = [a.name for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
        if isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
        if any(name in n.split(".") for n in names):
            return True
    return False


def tests_of(module: str, tools_dir: Path = TOOLS_DIR) -> list[str]:
    """The test_*.py files of the module's tool that import the module, or else those of the other tools."""
    path = Path(module)
    name = path.parent.name if path.stem == "__init__" else path.stem
    found = [t.relative_to(tools_dir).as_posix() for t in sorted(tools_dir.glob("*/tests/test_*.py"))
             if _imports(t.read_text(encoding="utf-8"), name)]
    return [t for t in found if t.startswith(f"{path.parts[0]}/")] or found


def copy_tree(to: Path, tools_dir: Path = TOOLS_DIR) -> None:
    """The tracked files under _tools, as they are in the working tree."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=tools_dir, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    for name in filter(None, names.split("\0")):
        if (tools_dir / name).is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tools_dir / name, to / name)


def changed_lines(module: str, since: str, tools_dir: Path = TOOLS_DIR) -> set[int]:
    """The module's lines, as they are in the working tree, that are new or other since the commit or tag."""
    diff = subprocess.run(["git", "diff", "-U0", since, "--", module], cwd=tools_dir, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True).stdout
    hunks = re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff, re.M)
    return {n for start, many in hunks for n in range(int(start), int(start) + int(many or 1))}


def noticed(tests: list[str], copy: Path, tools_dir: Path, limit: float | None) -> str | None:
    """What the first failing test says, or None when all pass. Each runs with its tool's own Python."""
    for test in tests:
        tool = Path(test).parts[0]
        file = str(copy / test)
        args = ["-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", file] if Path(test).name.startswith("test_") else [file]
        path = os.pathsep.join(str(copy / t) for t in dict.fromkeys([tool, "astrocore"]))
        env = dict(os.environ, PYTHONPATH=path, PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen", PYTHONUTF8="1")
        try:
            r = subprocess.run([A.tool_python(tool, tools_dir), *args], cwd=copy / tool, env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=limit)
        except subprocess.TimeoutExpired:
            return f"{test} ran longer than {limit:.0f} s"
        if r.returncode:
            return f"{test}: " + ((r.stdout + r.stderr).strip().splitlines() or ["no output"])[-1]
    return None


def try_faults(module: str, tests: list[str], count: int, seed: int, tools_dir: Path = TOOLS_DIR,
               say=lambda s: None, lines: set[int] | None = None) -> tuple[int, list[Fault]]:
    """How many faults were tried, and those that no test noticed. lines: only in these. RuntimeError when the tests fail without a fault."""
    source = (tools_dir / module).read_bytes()
    places = [f for f in faults(source) if lines is None or f.line in lines]
    chosen = sorted(random.Random(seed).sample(places, min(count, len(places))), key=lambda f: f.start)
    missed = []
    with tempfile.TemporaryDirectory(prefix="small_faults_", ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp)
        copy_tree(copy, tools_dir)
        t0 = time.monotonic()
        say(f"{len(places)} places for a fault in {module}; first {', '.join(tests)} without one")
        failed = noticed(tests, copy, tools_dir, None)
        if failed:
            raise RuntimeError(f"the tests fail without a fault: {failed}")
        limit = 30 + 3 * (time.monotonic() - t0)
        say(f"All pass. Trying {len(chosen)} faults:")
        for fault in chosen:
            (copy / module).write_bytes(fault.put_in(source))
            if noticed(tests, copy, tools_dir, limit) is None:
                missed.append(fault)
                line = source.splitlines()[fault.line - 1].decode("utf-8", "replace").strip()
                say(f"NOT NOTICED  {module}:{fault.line}: {fault.old} made {fault.new} in: {line}")
    return len(chosen), missed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("module", help="the module, from _tools: astrocore/astrocore/deconv.py")
    ap.add_argument("tests", nargs="*", help="its test files, from _tools (default: the test_*.py that name the module)")
    ap.add_argument("--faults", type=int, default=10, help="how many to try (default 10)")
    ap.add_argument("--seed", type=int, default=1, help="another number picks other places")
    ap.add_argument("--since", metavar="TAG", help="only in the lines that changed since this tag or commit")
    a = ap.parse_args(argv)
    module = Path(a.module).as_posix()
    tests = [Path(t).as_posix() for t in a.tests] or tests_of(module)
    for f in [module, *tests]:
        if not (TOOLS_DIR / f).is_file():
            ap.error(f"no such file under {TOOLS_DIR}: {f}")
    if not tests:
        ap.error(f"no test_*.py names {Path(module).stem}: name the test files")
    try:
        lines = changed_lines(module, a.since) if a.since else None
    except subprocess.CalledProcessError as e:
        ap.error(f"git doesn't know {a.since}: {e.stderr.strip()}")
    try:
        tried, missed = try_faults(module, tests, a.faults, a.seed, say=lambda s: print(s, flush=True), lines=lines)
    except RuntimeError as e:
        print(e)
        return 1
    print(f"{tried} tried, {len(missed)} not noticed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
