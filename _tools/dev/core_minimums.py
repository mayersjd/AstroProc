#!/usr/bin/env python3
"""Does each tool ask for an astrocore that is new enough?

    python dev/core_minimums.py            # exit 1 with one line per problem (CI's lint job runs this)
    python dev/core_minimums.py --only cometproc
    python dev/core_minimums.py --raise    # set the minimum of each tool that needs this astrocore, in all its places

A tool names the oldest astrocore it accepts (`astrocore.require("<tool>", "1.43.0")`). It runs beside the newest
one here, so nothing fails when the tool starts to use something newer and the number is forgotten (#950, #1148).
This reads the tool's code without running it, and astrocore's as it was at that version, from git. It reports:

- an astrocore module that the old version doesn't have;
- a function, class or constant that isn't in the module;
- a keyword argument that the function doesn't take.

A branch can't name a number that astrocore doesn't have yet: `dev/bump.py` gives it one just before the merge. So while
astrocore has changelog fragments (`astrocore/changes/`), a tool whose use is only in the code here is listed as waiting,
and the check passes. Once bump.py has run, the same use is a problem until `--raise` has set the minimum. What isn't in
astrocore here either is a problem at any time.

What it can't see: a new choice for a setting (`stack.rejection`), a new key in a returned dict, or a changed
result. Raise the minimum for those by hand (AGENTS.md, rule 3, names the places).

Standard library only. It needs the history of astrocore/__init__.py, so a shallow clone reports nothing and says so.
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from functools import cache
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent
CORE = "_tools/astrocore/astrocore"
WAITS = TOOLS_DIR / "astrocore" / "changes"         # bump.py's fragments: a change without a number yet
REQUIRE = re.compile(r"""require\(\s*["'](\w+)["'],\s*["'](\d+(?:\.\d+)*)["']\)""")


def _git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=TOOLS_DIR.parent, capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def _releases_of(ref: str) -> dict[tuple[int, ...], str]:
    """The commit that set each of astrocore's versions along one branch."""
    log = _git("log", "--reverse", "--format=%x00%H", "-p", "-U0", "--no-color", "-m", "--first-parent", ref, "--",
               f"{CORE}/__init__.py") or ""
    out: dict[tuple[int, ...], str] = {}
    for part in log.split("\0")[1:]:
        for v in re.findall(r'^\+__version__ = "([\d.]+)"', part, re.M):
            out.setdefault(key(v), part[:40])
    return out


@cache
def releases() -> dict[tuple[int, ...], str]:
    """The commit of each version: main's where main has it, else this branch's.

    A stacked branch can have used one of main's numbers for a change of its own before main released it (#1279);
    what ships under that number is main's. Without origin/main, only this branch's history is read."""
    return {**_releases_of("HEAD"), **_releases_of("origin/main")}


def commit_of(version: str) -> str | None:
    """The commit of that version, or of the first one after it when several were merged at once."""
    got = releases()
    later = sorted(v for v in got if v >= key(version))
    return got[later[0]] if later and min(got) <= key(version) else None


def _names(tree: ast.Module) -> dict[str, ast.AST | None]:
    """What a module defines at its top level, with the function itself where it is one."""
    out: dict[str, ast.AST | None] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update({(a.asname or a.name).split(".")[0]: None for a in node.names})
    stack = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[node.name] = node if isinstance(node, ast.FunctionDef) else None
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                out.update({n.id: None for n in ast.walk(t) if isinstance(n, ast.Name)})
        else:
            stack += [c for c in ast.iter_child_nodes(node) if isinstance(c, ast.stmt)]
    return out


def _here(path: str) -> str | None:
    p = TOOLS_DIR.parent / path
    return p.read_text(encoding="utf-8") if p.is_file() else None


@cache
def module_at(commit: str, module: str) -> dict[str, ast.AST | None] | None:
    """The names in astrocore's `module` ("" for the package itself) at a commit; None when it isn't there."""
    path = module.replace(".", "/")
    for p in ([f"{CORE}/{path}.py", f"{CORE}/{path}/__init__.py"] if path else [f"{CORE}/__init__.py"]):
        text = _git("show", f"{commit}:{p}") if commit else _here(p)
        if text is not None:
            return _names(ast.parse(text))
    return None


def uses(tree: ast.Module) -> list[tuple[int, str, str, ast.Call | None]]:
    """(line, module, name, the call or None) for everything a file takes from astrocore. A name is "" for a module."""
    out = []
    modules: dict[str, str] = {}                    # a local name -> an astrocore module
    funcs: dict[str, tuple[str, str]] = {}          # a local name -> (module, its name there)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.startswith("astrocore."):
                    out.append((n.lineno, a.name[10:], "", None))
                    if a.asname:
                        modules[a.asname] = a.name[10:]
        elif isinstance(n, ast.ImportFrom) and not n.level and (n.module or "").split(".")[0] == "astrocore":
            base = n.module[10:]
            for a in n.names:
                as_module = f"{base}.{a.name}".strip(".")
                if (TOOLS_DIR / "astrocore" / "astrocore" / as_module.replace(".", "/")).with_suffix(".py").is_file():
                    out.append((n.lineno, as_module, "", None))
                    modules[a.asname or a.name] = as_module
                else:
                    out.append((n.lineno, base, a.name, None))
                    funcs[a.asname or a.name] = (base, a.name)
    _calls(tree, modules, funcs, out)
    return out


def _own_names(fn: ast.AST) -> set[str]:
    """The names a function makes its own: its arguments and what it assigns."""
    a = fn.args
    args = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if x}
    return args | {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _calls(node: ast.AST, modules: dict, funcs: dict, out: list) -> None:
    """Add every `module.name` and call below `node` to `out`; a local variable hides a module of its name."""
    if isinstance(node, (ast.FunctionDef, ast.Lambda)):
        own = _own_names(node)
        modules = {k: v for k, v in modules.items() if k not in own}
        funcs = {k: v for k, v in funcs.items() if k not in own}
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules:
        out.append((node.lineno, modules[node.value.id], node.attr, None))
    elif isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name) and f.id in funcs:
            out.append((node.lineno, *funcs[f.id], node))
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in modules:
            out.append((node.lineno, modules[f.value.id], f.attr, node))
    for child in ast.iter_child_nodes(node):
        _calls(child, modules, funcs, out)


def missing(commit: str, module: str, name: str, call: ast.Call | None) -> str | None:
    """What of this use the old astrocore lacks, in words; None when it has it all."""
    where = f"astrocore.{module}".rstrip(".")
    have = module_at(commit, module)
    if have is None:
        return where
    if not name or name.startswith("__"):
        return None
    if name not in have:
        return None if module_at(commit, f"{module}.{name}".strip(".")) is not None else f"{where}.{name}"
    f = have[name]
    if call is None or not isinstance(f, ast.FunctionDef) or f.args.kwarg:
        return None
    takes = {a.arg for a in f.args.posonlyargs + f.args.args + f.args.kwonlyargs}
    new = [k.arg for k in call.keywords if k.arg and k.arg not in takes]
    return f"{where}.{name}({', '.join(k + '=' for k in new)})" if new else None


def minimum(tool: str) -> str | None:
    """The newest astrocore the tool's code asks for."""
    found = [v for p in (TOOLS_DIR / tool / tool).rglob("*.py")
             for t, v in REQUIRE.findall(p.read_text(encoding="utf-8")) if t == tool]
    return max(found, key=key) if found else None


def waiting() -> bool:
    """Whether astrocore has changes that bump.py hasn't given a version yet."""
    return any(WAITS.glob("*.md"))


HERE = ""                                # module_at's "commit" for the files as they are now


def problems(tool: str, at: str | None = None) -> list[str]:
    """What the tool uses that the astrocore of its minimum lacks, or, with at=HERE, the astrocore here."""
    version = minimum(tool)
    if version is None:
        return []
    commit = commit_of(version) if at is None else at
    if commit is None:
        return [f"{tool}: astrocore {version} isn't in the history here"]
    out: dict[str, str] = {}
    for p in sorted((TOOLS_DIR / tool / tool).rglob("*.py")):
        for line, module, name, call in uses(ast.parse(p.read_text(encoding="utf-8"))):
            lacks = missing(commit, module, name, call)
            if lacks:
                out.setdefault(lacks, f"{tool} asks for astrocore {version}, which has no {lacks} "
                                      f"({p.relative_to(TOOLS_DIR).as_posix()}:{line})")
    return list(out.values())


def raise_minimum(tool: str, version: str) -> list[str]:
    """Set the tool's minimum to `version` everywhere it is written: its require() calls, the `requires` text in its
    info and what its docstrings say, pyproject.toml and the comment in requirements.txt. Returns the files changed."""
    old = minimum(tool)
    if old is None or key(old) >= key(version):
        return []
    folder, changed = TOOLS_DIR / tool, []
    number = re.compile(rf"""(astrocore(?:\.require\(\s*["']{tool}["'],\s*["']|\s*>=\s*|\s+)){re.escape(old)}(?![\d.]*\d)""")
    for p in [*sorted((folder / tool).rglob("*.py")), folder / "pyproject.toml", folder / "requirements.txt"]:
        text = p.read_text(encoding="utf-8") if p.is_file() else ""
        new = number.sub(rf"\g<1>{version}", text)
        if new != text:
            p.write_text(new, encoding="utf-8", newline="\n")
            changed.append(p.relative_to(TOOLS_DIR).as_posix())
    return changed


def _raise(found: dict[str, list[str]]) -> int:
    if waiting():
        print("astrocore's changes have no version yet: run dev/bump.py first")
        return 1
    version = re.search(r'^__version__ = "([\d.]+)"', _here(f"{CORE}/__init__.py") or "", re.M).group(1)
    for tool in sorted(t for t, lines in found.items() if lines):
        changed = raise_minimum(tool, version)
        if changed:
            print(f"{tool}: astrocore >= {version} in {', '.join(changed)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--only", default="", help="comma-separated tools")
    ap.add_argument("--raise", action="store_true", dest="set_it",
                    help="set the minimum of each tool that needs a newer astrocore to the version here")
    a = ap.parse_args(argv)
    if (_git("rev-parse", "--is-shallow-repository") or "true").strip() == "true":
        print("SKIP: astrocore minimums: this clone has no history (git fetch --unshallow)")
        return 0
    tools = [t for t in a.only.split(",") if t] or sorted(p.parent.name for p in TOOLS_DIR.glob("*/pyproject.toml"))
    found = {t: problems(t) for t in tools}
    if a.set_it:
        return _raise(found)
    if waiting():
        later = sorted(t for t, lines in found.items() if lines)
        found = {t: problems(t, HERE) for t in tools}         # what even this astrocore lacks
        if later:
            print(f"waiting for astrocore's next version (dev/bump.py, then --raise): {', '.join(later)}")
    lines = [line for ls in found.values() for line in ls]
    print("\n".join(lines) or "astrocore minimums: ok")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
