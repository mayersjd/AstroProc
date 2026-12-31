"""The automated part of the documentation audit (_tools/docs/DOCS-AUDIT.md).

    python dev/docs_audit.py              # from _tools: every guide, with each tool's `info`
    python dev/docs_audit.py --no-info    # without running the tools (no settings or --help checks)
    python dev/docs_audit.py --no-citations   # without the citations, which need the git history (CI's lint job checks them)
    python dev/docs_audit.py --json       # the same, as JSON (the release audit's measurements)

It checks what a script can check, and measures what the audit compares from one release to the next:

problems (exit 1 when there are any)
  unknown flag      a `--flag` in a tool's README or HOW-IT-WORKS page that no `add_argument` in the tool (or astrocore's shared
                    options, or the tool's own scripts) defines
  unknown key       a `section.key` in a tool's README or HOW-IT-WORKS page whose section is one of the tool's settings sections
                    but whose key isn't a setting (often a report.json field written like a setting)
  not in the README a command or an option of the tool's `--help` that its README never names (--help and --version aside)
  no help           a setting whose `info` entry has no help text (the Settings tab's About column is blank)
  capture history   a line that reads like someone's own nights or gear ("on a real night", "my telescope",
                    "the 2024 data"): AGENTS.md, *Privacy*
  missing file      a backticked file name (`x.py`, `x.json` ...) found nowhere in the repository
  citations         what `dev/refs.py --check` finds: a key that isn't in the reference library, a pin
                    that isn't found, a hand-numbered [1], or numbers out of date

measurements (no exit code; the audit compares them with the last release's)
  version history   lines that carry a version's history ("since 0.9", "(0.4; was 90)", "before 1.2")
  parentheses       per 1,000 words of prose (code left out); plain technical writing has under about 10
  long sentences    sentences of 40 words or more

Nothing here replaces reading the docs: following them literally, the term check and the writing checks are
done by a person (DOCS-AUDIT.md).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
REPO = TOOLS_DIR.parent

ADD_ARGUMENT = re.compile(r"""add_argument\(\s*((?:["'][^"']+["']\s*[,)]\s*)+)""")
FLAG_IN_CODE = re.compile(r"""["'](--[\w-]+)["']""")
FLAG_IN_DOC = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]+)")
KEY_IN_DOC = re.compile(r"`([a-z_]+\.[a-z_0-9]+)(?:[=`\s:])|--set ([a-z_]+\.[a-z_0-9]+)")
VERSION_HISTORY = re.compile(
    r"\b(?:since|before|until|up to|as of|was|in)\s+(?:[a-z]+\s)?v?\d+\.\d+(?:\.\d+)?\b"
    r"|\(\d+\.\d+(?:\.\d+)?[;),]"
    r"|; was \d", re.IGNORECASE)
CAPTURE_HISTORY = re.compile(
    r"\b(?:my|our) (?:own )?(?:night|nights|capture|captures|telescope|camera|frames|photos|data|library)\b"
    r"|\byour other (?:images|pictures|photos)\b"
    r"|\bon (?:a |two |three )?real (?:night|nights|capture|captures|image|picture)\b"
    r"|\b(?:M|NGC|IC) ?\d+ (?:telescope )?(?:night|nights|picture|stack|stacks|image)\b"
    r"|\breal (?:M|NGC|IC) ?\d+\b"
    r"|\b(?:19|20)\d\d (?:data|nights?)\b"
    r"|\bin the library yet\b", re.IGNORECASE)
FILE_IN_DOC = re.compile(r"`([\w./\\<>-]+\.(?:py|json|csv|txt|md|bat|sh|spec|toml))`")
FENCE = re.compile(r"```.*?```", re.S)
INLINE_CODE = re.compile(r"`[^`]*`")
BLOCK_BREAK = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*|#>]|\d+\.)\s)")


def tools(tools_dir: Path = TOOLS_DIR) -> list[str]:
    """Every tool folder: a package of the same name with a __main__.py (astrogui runs the others)."""
    return sorted(p.name for p in tools_dir.iterdir()
                  if (p / p.name / "__main__.py").is_file() and p.name != "astrogui")


def code_flags(*places: Path) -> set[str]:
    """Every `--flag` an `add_argument` defines in these .py files, or in the .py files under these folders."""
    flags: set[str] = set()
    for place in places:
        files = [place] if place.is_file() else place.rglob("*.py") if place.is_dir() else []
        for f in files:
            if ".venv" in f.parts:
                continue
            for m in ADD_ARGUMENT.finditer(f.read_text(encoding="utf-8", errors="replace")):
                flags |= set(FLAG_IN_CODE.findall(m.group(1)))
    return flags


def doc_flags(text: str) -> set[str]:
    return set(FLAG_IN_DOC.findall(text))


FILE_SUFFIXES = {"txt", "json", "csv", "png", "jpg", "jpeg", "tif", "tiff", "fits", "md", "gif", "mp4", "npz", "npy",
                 "pdf"}
RETIRED = re.compile(r"\b(?:ignored|no longer used|older?|legacy)\b", re.IGNORECASE)


def doc_keys(text: str, sections: set[str]) -> set[str]:
    """`section.key` names in the text whose section is one of the tool's settings sections. File names
    (`plan.txt`) and keys on a line that calls them retired ("ignored", "no longer used") are left out."""
    found = set()
    for line in text.splitlines():
        if RETIRED.search(line):
            continue
        found |= {a or b for a, b in KEY_IN_DOC.findall(line)}
    return {k for k in found if k.split(".")[0] in sections and k.split(".")[-1] not in FILE_SUFFIXES}


LINK_TARGET = re.compile(r"(\]|<)\([^()\s]*\)")      # the (target) of a Markdown link or image: not prose


HTML_TAG = re.compile(r"</?[a-zA-Z][^>\n]*>")            # <a id="ref-..."></a> before a reference: not prose


def prose(text: str) -> str:
    """The text without code blocks and inline code (inline code becomes one word), without the
    targets of links and images, whose parentheses a reader never sees, and without HTML tags."""
    return HTML_TAG.sub("", LINK_TARGET.sub(r"\1", INLINE_CODE.sub("X", FENCE.sub("", text))))


def measure(text: str) -> dict:
    """The writing measurements of one document."""
    p = prose(text)
    words = len(re.findall(r"[A-Za-z]+", p)) or 1
    sentences = [s for block in BLOCK_BREAK.split(p)                  # a heading, list item or table row
                 for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", block))  # ends a sentence too
                 if len(s.split()) > 2]
    lines = text.splitlines()
    return {"lines": len(lines), "words": words,
            "parentheses_per_1000_words": round(1000 * p.count("(") / words, 1),
            "long_sentences": sum(1 for s in sentences if len(s.split()) >= 40),
            "version_history_lines": [i for i, ln in enumerate(lines, 1) if VERSION_HISTORY.search(ln)]}


def capture_lines(text: str) -> list[tuple[int, str]]:
    """Lines that read like capture history; a line about the rule itself ("no capture history") is not."""
    return [(i, ln.strip()) for i, ln in enumerate(text.splitlines(), 1)
            if CAPTURE_HISTORY.search(ln) and "capture history" not in ln.lower()]


def citation_problems(doc: Path, repo: Path = REPO) -> list[str]:
    """A page's citation problems from dev/refs.py: keys missing from the library, pins that aren't found,
    hand-numbered markers, and a page whose numbers are out of date. Only for pages in this repository."""
    if repo.resolve() != REPO.resolve():
        return []
    import refs
    return refs.page_problems(doc)


def missing_files(text: str, known: set[str], code: str = "") -> list[str]:
    """Backticked file names that are neither a file in the repository nor named anywhere in its code (a
    file a run writes is named in the code that writes it), nor a file of yours whose example the repository
    ships (astroplan_settings.json beside astroplan_settings.example.json). Templates with <...> are skipped."""
    out = []
    for name in FILE_IN_DOC.findall(text):
        if "<" in name:
            continue
        base = name.replace("\\", "/").rstrip("/").split("/")[-1]
        stem, dot, ext = base.rpartition(".")
        example = f"{stem}.example.{ext}" if dot else ""      # a file of yours whose example is shipped (#486)
        if base not in known and base not in code and example not in known:
            out.append(name)
    return sorted(set(out))


def tool_python(tool: str, tools_dir: Path = TOOLS_DIR) -> str:
    """The tool's own .venv Python when setup has built it (Scripts\\python.exe on Windows), else this
    Python, which then needs every tool's requirements, as CI has them."""
    for rel in ("Scripts/python.exe", "bin/python"):
        exe = tools_dir / tool / ".venv" / rel
        if exe.is_file():
            return str(exe)
    return sys.executable


def tool_says(tool: str, *args: str, tools_dir: Path = TOOLS_DIR) -> str:
    """What `python -m <tool> <args>` prints; "" when it doesn't run."""
    env = dict(os.environ, COLUMNS="200", PYTHONPATH=os.pathsep.join([str(tools_dir / tool), str(tools_dir / "astrocore")]))
    try:
        return subprocess.run([tool_python(tool, tools_dir), "-m", tool, *args], cwd=tools_dir / tool, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def tool_info(tool: str, tools_dir: Path = TOOLS_DIR) -> dict | None:
    """The tool's `info`, or None when it doesn't run."""
    try:
        return json.loads(tool_says(tool, "info", tools_dir=tools_dir))
    except ValueError:
        return None


COMMANDS_IN_HELP = re.compile(r"^  \{([\w,-]+)\}", re.M)
OPTION_IN_HELP = re.compile(r"^  (?:-\w(?: \S+)?, )?(--[a-z][\w-]*)", re.M)
IN_EVERY_HELP = {"--help", "--version"}


def tool_offers(tool: str, tools_dir: Path = TOOLS_DIR) -> dict[str, set[str]]:
    """Each command of the tool's `--help` with its options."""
    commands = COMMANDS_IN_HELP.search(tool_says(tool, "--help", tools_dir=tools_dir))
    return {c: set(OPTION_IN_HELP.findall(tool_says(tool, c, "--help", tools_dir=tools_dir))) - IN_EVERY_HELP
            for c in (commands.group(1).split(",") if commands else [])}


def not_in_readme(offers: dict[str, set[str]], readme: str) -> list[str]:
    """The commands and options that the README's code (blocks and `spans`) never names, an option with its commands."""
    words = set(re.findall(r"(?<![\w-])[\w-]+", "\n".join([*FENCE.findall(readme), *INLINE_CODE.findall(FENCE.sub("", readme))])))
    where: dict[str, list[str]] = {}
    for command, options in offers.items():
        for o in options - words:
            where.setdefault(o, []).append(command)
    return sorted(c for c in offers if c not in words) + [f"{o} ({', '.join(cs)})" for o, cs in sorted(where.items())]


def repo_files(repo: Path) -> list[Path]:
    """The repository's own files: what git tracks, so the photo folders users keep at the top of a clone
    aren't walked. Without git, every file under _tools and the top-level Markdown."""
    try:
        r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=repo,
                           capture_output=True, timeout=60, check=True)
        names = [n for n in r.stdout.decode("utf-8", "replace").split("\0") if n]
        if names:
            return [repo / n for n in names]
    except (OSError, subprocess.SubprocessError):
        pass
    return [*repo.glob("*.md"), *(p for p in (repo / "_tools").rglob("*") if ".venv" not in p.parts and p.is_file())]


def _settings_facts(info: dict, text: str) -> dict:
    """What a tool's guide says about its settings: keys it doesn't have, how many it has, and those with no help."""
    settings = {s["key"]: s for s in info.get("settings", []) if isinstance(s, dict) and "key" in s}
    sections = {k.split(".")[0] for k in settings}
    return {"unknown_keys": sorted(k for k in doc_keys(text, sections) if k not in settings),
            "settings": len(settings),
            "no_help": sorted(k for k, s in settings.items() if not s.get("help"))}


def _tool_problems(rel: str, tool: str, entry: dict) -> list[str]:
    """The problems a tool's entry shows: unknown flags and settings in its guide, and settings with no help."""
    out = [f"{rel}: unknown flag {f}" for f in entry["unknown_flags"]]
    out += [f"{rel}: {k} is not a setting of {tool}" for k in entry.get("unknown_keys", [])]
    out += [f"{rel}: doesn't name {x}, which is in {tool}'s --help" for x in entry.get("not_in_readme", [])]
    if entry.get("no_help"):
        out.append(f"{tool}: {len(entry['no_help'])} settings without help: "
                   + ", ".join(entry["no_help"][:8]) + (" ..." if len(entry["no_help"]) > 8 else ""))
    return out


def _tool_entry(tool: str, tools_dir: Path, repo: Path, shared: set[str],
                said: tuple[dict | None, dict] | None) -> tuple[dict | None, list[str]]:
    """One tool's entry and its problems, or None for a tool with no guide. said: its info and its --help (tool_offers), None
    when the tools aren't run."""
    readme = tools_dir / tool / "README.md"
    if not readme.is_file():
        return None, []
    pages = [readme, *(tools_dir / tool).glob("HOW-IT-WORKS.md")]    # the guide and its methods page
    text = "\n".join(p.read_text(encoding="utf-8") for p in pages)
    rel = readme.relative_to(repo).as_posix()
    defined = shared | code_flags(tools_dir / tool, *tools_dir.glob("*.py")) | {"--help"}
    entry: dict = {"unknown_flags": sorted(doc_flags(text) - defined)}
    problems = []
    info, offers = said or (None, {})
    if offers:
        entry["not_in_readme"] = not_in_readme(offers, readme.read_text(encoding="utf-8"))
    if info:
        entry.update(_settings_facts(info, text))
    elif said:
        problems.append(f"{tool}: `python -m {tool} info` didn't run, so its settings weren't checked")
    return entry, problems + _tool_problems(rel, tool, entry)


def _doc_pages(tools_dir: Path, repo: Path) -> list[Path]:
    """The Markdown pages to measure: the top-level ones, each tool's guides and the docs folder."""
    docs = sorted({*repo.glob("*.md"), *tools_dir.glob("*.md"), *tools_dir.glob("*/README.md"),
                   *tools_dir.glob("*/HOW-IT-WORKS.md"), *tools_dir.glob("*/DEVELOPING.md"),
                   *(tools_dir / "docs").glob("*.md")})
    # CLAUDE.md points at AGENTS.md; .pytest_cache ...
    return [doc for doc in docs
            if doc.name != "CLAUDE.md" and not any(part.startswith(".") for part in doc.relative_to(repo).parts)]


def _doc_entry(doc: Path, repo: Path, known: set[str], code: str, citations: bool = True) -> tuple[str, dict, list[str]]:
    """One page's path, its measures and its problems."""
    text = doc.read_text(encoding="utf-8")
    rel = doc.relative_to(repo).as_posix()
    m = measure(text)
    m["capture_history"] = capture_lines(text)
    m["missing_files"] = [] if doc.name == "ROADMAP.md" else missing_files(text, known, code)   # plans name files to come
    problems = [f"{rel}:{i}: reads like capture history: {line[:100]}" for i, line in m["capture_history"]]
    problems += [f"{rel}: `{name}` is no file in the repository" for name in m["missing_files"]]
    m["citations"] = citation_problems(doc, repo) if citations else []
    return rel, m, problems + m["citations"]            # each citation problem starts with the page's path


def audit(tools_dir: Path = TOOLS_DIR, repo: Path = REPO, with_info: bool = True, citations: bool = True) -> dict:
    files = repo_files(repo)
    known = {p.name for p in files}
    code = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files
                     if p.suffix in (".py", ".spec", ".bat", ".sh", ".command", ".yml") and p.is_file())
    shared = code_flags(tools_dir / "astrocore" / "astrocore")
    result: dict = {"tools": {}, "docs": {}, "problems": []}
    names = tools(tools_dir)
    with ThreadPoolExecutor() as pool:                      # each tool starts once for every command
        said = dict(zip(names, pool.map(lambda t: (tool_info(t, tools_dir), tool_offers(t, tools_dir)), names), strict=True)) if with_info else {}
    for tool in names:
        entry, problems = _tool_entry(tool, tools_dir, repo, shared, said.get(tool))
        if entry is not None:
            result["tools"][tool] = entry
            result["problems"] += problems
    for doc in _doc_pages(tools_dir, repo):
        rel, m, problems = _doc_entry(doc, repo, known, code, citations)
        result["docs"][rel] = m
        result["problems"] += problems
    return result


def report(result: dict) -> str:
    out = ["Documentation audit (automated part; DOCS-AUDIT.md says what else to check)", ""]
    out.append(f"{'document':48} {'lines':>5} {'paren/1k':>8} {'long':>5} {'versions':>8}")
    for rel, m in result["docs"].items():
        out.append(f"{rel:48} {m['lines']:5} {m['parentheses_per_1000_words']:8} {m['long_sentences']:5} "
                   f"{len(m['version_history_lines']):8}")
    out.append("")
    for tool, t in result["tools"].items():
        if "settings" in t:
            out.append(f"{tool}: {t['settings']} settings, {len(t['no_help'])} without help")
    out.append("")
    out += [f"PROBLEM: {p}" for p in result["problems"]] or ["No problems found."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-info", action="store_true", help="don't run the tools (no settings or --help checks)")
    ap.add_argument("--no-citations", action="store_true", help="leave the citations to dev/refs.py --check")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):          # a Windows console in cp1252 can't print every doc line
        sys.stdout.reconfigure(errors="replace")
    result = audit(with_info=not a.no_info, citations=not a.no_citations)
    print(json.dumps(result, indent=1) if a.json else report(result))
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
