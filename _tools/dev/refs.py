#!/usr/bin/env python3
"""Citations from one reference library, numbered on each page when the page is updated.

    python dev/refs.py                  # renumber every page's citations and rewrite its References list
    python dev/refs.py --check          # exit 1 when a page is out of date or a citation is wrong (CI runs this)
    python dev/refs.py --only deepskyproc/HOW-IT-WORKS.md
    python dev/refs.py --unused         # library entries that no page cites (a problem with --check, as CI runs it)
    python dev/refs.py --sort           # the library's entries put in key order (--check asks for it)
    python dev/refs.py --repin <commit> # pin the library's AstroProc code and tests to another commit
    python dev/refs.py --repin <commit> --key astrocore-inventory-classify_single   # or only some entries

It works like a bibliography in LaTeX or a reference library in Word. Every source lives once, with a key, in
the library (`_tools/docs/references/*.bib`, BibTeX). A page cites by key, and this script numbers the keys in
the order the page first cites them and writes the page's `## References` list from the library (a paragraph
between the heading and the list stays):

    The seeing sets the share of sharp frames [@fried1978].          one source
    ... as the synthetic night shows [@deepskyproc-synthetic; @fried1978].   two sources
    ... [@code:astrocore/inventory.py#classify_single]               AstroProc's own code, pinned for you
    ... [@test:deepskyproc/tests/synthetic_check.py]                 and its tests

After a run the page reads `[[1](#ref-fried1978)]`, and its list `1. <a id="ref-fried1978"></a>D. L. Fried ...`.
The key stays in the link, so the page is both what you edit and what readers see (on GitHub, on the docs site
and in AstroProc's Help tab): cite a new source with `[@key]` anywhere, run the script, and every number on the
page follows. CONTRIBUTING, *Writing docs*, has the rules for what to cite.

The library
  literature.bib  papers, books, standards and web pages. Ordinary BibTeX (paste from ADS, a journal or Zotero);
                  written in one house style. A `crossref` entry cites a chapter or part of another entry and
                  adds its own `note` (written after ": ") or `addendum` (written after ". ").
  astroproc.bib   AstroProc's own code and tests, as `@misc` entries whose `text` is the entry as written,
                  with links `[label](pin:path#anchor)` to code. `commit` pins them; without one, the
                  library's `@string{pin = ...}` does.

A link `pin:<path>#<anchor>` becomes a GitHub link to those lines at the pinned commit. The path is relative
to `_tools/` (`astrocore/inventory.py` is found as `astrocore/astrocore/inventory.py`), or to the top of the
repository when it starts with `/` (`/README.md`). The anchor is found in the file at that commit:
    #name          the line that defines `name` (def, class, or `name =`); `Class.method` for a method
    #"some text"   the first line holding that text (or 'some text'); `#"text"^2` the second such line
    #L12           line 12 (avoid: it can't follow the code to a new commit)
and `+5` after any of them takes 5 lines. No anchor links the whole file.

Standard library only; it reads old commits with `git show`, so in a shallow clone fetch them first.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
REPO = TOOLS_DIR.parent
LIBRARY = TOOLS_DIR / "docs" / "references"
BLOB = "https://github.com/mayersjd/AstroProc/blob/"
KEY = r"[A-Za-z0-9][A-Za-z0-9_.:-]*"
CODE_KEY = r"(?:code|test):[^\s\];#]+(?:#[^\s\];]+)?"
HEADING = "## References"

# ------------------------------------------------------------------------------------------------ BibTeX


@dataclass
class Entry:
    kind: str
    key: str
    fields: dict = field(default_factory=dict)
    where: str = ""


class RefError(Exception):
    """A problem with the library or a page, worded for the person fixing it."""


def _read_value(text: str, i: int, strings: dict, where: str) -> tuple[str, int]:
    """One field value at text[i]: {braced}, "quoted", a number or a @string name, joined with #."""
    parts = []
    while True:
        while text[i].isspace():
            i += 1
        c = text[i]
        if c == "{" or c == '"':
            close = "}" if c == "{" else '"'
            depth, j = 0, i + 1
            while True:
                if j >= len(text):
                    raise RefError(f"{where}: a value that starts here is never closed")
                ch = text[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}" and depth:
                    depth -= 1
                elif ch == close and depth == 0:
                    break
                j += 1
            parts.append(text[i + 1:j])
            i = j + 1
        else:
            m = re.compile(r"[\w.:-]+").match(text, i)
            if not m:
                raise RefError(f"{where}: can't read the value at '{text[i:i + 20]}'")
            word = m.group(0)
            parts.append(word if word.isdigit() else strings.get(word.lower(), JOURNALS.get(word.lower(), word)))
            i = m.end()
        while text[i].isspace():
            i += 1
        if text[i] != "#":
            return "".join(parts), i
        i += 1


def parse_bib(text: str, name: str = "") -> tuple[dict, dict]:
    """The entries ({key: Entry}) and the @string values of one BibTeX file."""
    entries: dict = {}
    strings: dict = {}
    text = re.sub(r"(?m)^[ \t]*%.*$", lambda m: " " * len(m.group(0)), text)   # % comment lines
    for m in re.finditer(r"@(\w+)\s*\{", text):
        kind = m.group(1).lower()
        where = f"{name}:{text.count(chr(10), 0, m.start()) + 1}"
        if kind in ("comment", "preamble"):
            continue
        i = m.end()
        if kind == "string":
            n = re.compile(r"\s*([\w.:-]+)\s*=").match(text, i)
            if not n:
                raise RefError(f"{where}: an @string needs name = value")
            value, _ = _read_value(text, n.end(), strings, where)
            strings[n.group(1).lower()] = value
            continue
        k = re.compile(r"\s*([^,\s]+)\s*,").match(text, i)
        if not k:
            raise RefError(f"{where}: an entry needs a key")
        key = k.group(1)
        if not re.fullmatch(KEY, key):
            raise RefError(f"{where}: key '{key}' may only hold letters, digits and _ . : -")
        if key in entries:
            raise RefError(f"{where}: key '{key}' is already used at {entries[key].where}")
        entry = Entry(kind, key, {}, where)
        i = k.end()
        while True:
            while text[i].isspace() or text[i] == ",":
                i += 1
            if text[i] == "}":
                break
            f = re.compile(r"([\w-]+)\s*=").match(text, i)
            if not f:
                raise RefError(f"{where}: can't read the field at '{text[i:i + 30].strip()}' in '{key}'")
            value, i = _read_value(text, f.end(), strings, where)
            entry.fields[f.group(1).lower()] = value
        entries[key] = entry
    return entries, strings


def load_library(folder: Path | None = None) -> tuple[dict, dict]:
    """Every entry in the library's .bib files, with crossref entries filled from their parents."""
    folder = folder or LIBRARY
    entries: dict = {}
    strings: dict = {}
    for path in sorted(folder.glob("*.bib")):
        got, s = parse_bib(path.read_text(encoding="utf-8"), path.name)
        for key, e in got.items():
            if key in entries:
                raise RefError(f"{e.where}: key '{key}' is already used at {entries[key].where}")
            entries[key] = e
        strings.update(s)
    for e in entries.values():
        parent = e.fields.get("crossref")
        if parent:
            if parent not in entries:
                raise RefError(f"{e.where}: '{e.key}' has crossref '{parent}', which isn't in the library")
            own = e.fields
            e.fields = {k: v for k, v in entries[parent].fields.items() if k not in ("note", "addendum")}
            e.fields.update(own)
            if e.kind == "misc" and entries[parent].kind != "misc":
                e.kind = entries[parent].kind
    return entries, strings


# A few of the journal names ADS writes as macros, so its BibTeX can be pasted as it is.
JOURNALS = {"aj": "The Astronomical Journal", "apj": "The Astrophysical Journal", "apjl": "The Astrophysical Journal",
            "apjs": "The Astrophysical Journal Supplement Series", "aap": "Astronomy & Astrophysics",
            "pasp": "Publications of the Astronomical Society of the Pacific", "icarus": "Icarus",
            "mnras": "Monthly Notices of the Royal Astronomical Society", "solphys": "Solar Physics",
            "jgr": "Journal of Geophysical Research", "josa": "Journal of the Optical Society of America",
            "nat": "Nature", "jbaa": "Journal of the British Astronomical Association"}
ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "c": "\u0327", "v": "\u030c",
           "u": "\u0306", "=": "\u0304", ".": "\u0307", "H": "\u030b", "r": "\u030a"}


def plain(value: str, pages: bool = False) -> str:
    """BibTeX text as plain text: accents, escapes, dashes and the case-keeping braces."""
    import unicodedata
    s = re.sub(r"\\([`'^\"~=.])\s*\{?(\w)\}?", lambda m: m.group(2) + ACCENTS[m.group(1)], value)
    s = re.sub(r"\\([cvuHr])\s*\{(\w)\}", lambda m: m.group(2) + ACCENTS[m.group(1)], s)
    s = re.sub(r"\\([&%$#_])", r"\1", s)
    s = s.replace("\\ss", "ß").replace("\\o", "ø").replace("\\aa", "å").replace("~", "\u00a0")
    s = s.replace("{", "").replace("}", "")
    s = s.replace("---", "\u2014")
    s = s.replace("--", "-" if pages else "\u2013")
    return unicodedata.normalize("NFC", " ".join(s.split()))


def _split_and(value: str) -> list[str]:
    """Names separated by a top-level ' and '."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(value):
        ch = value[i]
        depth += ch == "{"
        depth -= ch == "}"
        if depth == 0 and value[i:i + 5].lower() == " and ":
            out.append(cur)
            cur, i = "", i + 5
            continue
        cur += ch
        i += 1
    return [n.strip() for n in out + [cur] if n.strip()]


def names(value: str) -> str:
    """'Fried, D. L. and others' as 'D. L. Fried et al.'; 'A and B'; 'A, B and C'."""
    people, others = [], False
    for n in _split_and(value):
        if n.lower() == "others":
            others = True
        elif n.startswith("{") and n.endswith("}"):
            people.append(plain(n))
        elif "," in n:
            last, _, first = n.partition(",")
            people.append(plain(f"{first.strip()} {last.strip()}"))
        else:
            people.append(plain(n))
    if others:
        return ", ".join(people) + " et al."
    if len(people) <= 2:
        return " and ".join(people)
    return ", ".join(people[:-1]) + " and " + people[-1]


def link_of(f: dict) -> str:
    """The entry's one link: its DOI, else its ADS page, else its arXiv number, else its URL."""
    if f.get("doi"):
        return f"[doi:{f['doi']}](https://doi.org/{f['doi']})"
    if f.get("adsurl"):
        return f"[{f['adsurl'].rstrip('/').rsplit('/', 1)[-1]}]({f['adsurl']})"
    if f.get("eprint") and f.get("archiveprefix", "arXiv").lower() == "arxiv":
        return f"[arXiv:{f['eprint']}](https://arxiv.org/abs/{f['eprint']})"
    if f.get("url"):
        label = f.get("urllabel") or re.sub(r"^(https?://)?(www\.)?", "", f["url"]).rstrip("/")
        return f"[{label}]({f['url']})"
    return ""


def _field(f: dict, name: str) -> str:
    """A field of an entry as plain text ("" when it has none)."""
    return plain(f.get(name, ""), pages=name == "pages")


def _head_parts(e: Entry) -> list[str]:
    """A References line's start: who and the year, then the title (in italics for a book-like kind,
    in quotes otherwise) and any title addition."""
    f = e.fields
    p = partial(_field, f)
    who = names(f["author"]) if f.get("author") else (names(f["editor"]) + " (ed.)" if f.get("editor") else "")
    italic = e.kind in ("book", "techreport", "manual", "software", "standard", "thesis", "phdthesis",
                        "mastersthesis")
    title = p("title")
    title = (f"*{title}*" if italic else f'"{title}"') if title else ""
    year = f" ({p('year')})" if f.get("year") else ""
    head = [f"{who}{year}", title] if who else [f"{title}{year}"]
    if f.get("titleaddon"):
        head.append(p("titleaddon"))
    return head


def _article_parts(f: dict) -> list[str]:
    """An article's journal, with its volume and number, and its pages."""
    p = partial(_field, f)
    vol = p("volume") + (f"({p('number')})" if f.get("number") else "")
    return [f"*{p('journal')}*" + (f" {vol}" if vol else ""), p("pages")]


def _book_parts(f: dict) -> list[str]:
    """A book's (or manual's, or software's) edition, publisher and ISBN."""
    p = partial(_field, f)
    edition = [f"{p('edition')} edition"] if f.get("edition") else []
    return edition + [p("publisher") or p("organization"), f"ISBN {p('isbn')}" if f.get("isbn") else ""]


def _place_parts(e: Entry) -> list[str]:
    """Where the work appeared, by its kind: the journal, the book or proceedings, the publisher, the
    institution, or for a web page who publishes it."""
    f = e.fields
    p = partial(_field, f)
    if e.kind == "article":
        return _article_parts(f)
    if e.kind in ("incollection", "inbook"):
        return [f"in *{p('booktitle')}*", p("publisher"), p("pages")]
    if e.kind in ("inproceedings", "conference"):
        series = f"{p('series')} {p('volume')}".strip()
        return [f"*{p('booktitle')}*", series, p("pages")]
    if e.kind in ("book", "manual", "software"):
        return _book_parts(f)
    if e.kind in ("techreport", "standard"):
        return [p("institution"), p("number")]
    return [p("organization") or p("howpublished") or p("publisher")]   # online, misc: a web page


def render(e: Entry) -> str:
    """One library entry as a References line (without its number), in the house style."""
    f = e.fields
    if "text" in f:
        out = " ".join(f["text"].split())
    else:
        parts = _head_parts(e) + _place_parts(e) + [link_of(f)]
        out = ", ".join(x for x in parts if x)
    if f.get("note") and "text" not in f:
        out += ": " + " ".join(f["note"].split())
    if f.get("addendum"):
        out = out.rstrip(".") + ". " + " ".join(f["addendum"].split())
    return out if out.endswith((".", "?", "!")) else out + "."


# ------------------------------------------------------------------------------------------------ pins

_SHOW: dict = {}


def git_show(commit: str, path: str) -> list[str] | None:
    """The file's lines at that commit, or None when it isn't there."""
    k = (commit, path)
    if k not in _SHOW:
        r = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True)
        _SHOW[k] = r.stdout.decode("utf-8", "replace").splitlines() if r.returncode == 0 else None
    return _SHOW[k]


def have_commit(commit: str) -> bool:
    r = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True)
    return r.returncode == 0


def find_path(commit: str, path: str) -> str | None:
    """The repository path of `path` at that commit: under _tools/, or the tool's package folder, or the top."""
    if path.startswith("/"):
        tries = [path[1:]]
    else:
        tries = [f"_tools/{path}"]
        tool, _, rest = path.partition("/")
        if rest:
            tries.append(f"_tools/{tool}/{tool}/{rest}")
        tries.append(path)
    for t in tries:
        if git_show(commit, t) is not None:
            return t
    return None


ANCHOR = re.compile(r"""^(?:"(?P<text>[^"]+)"|'(?P<text2>[^']+)'|L(?P<line>\d+)|(?P<name>[A-Za-z_][\w.]*))"""
                    r"(?:\^(?P<nth>\d+))?(?:\+(?P<count>\d+))?$")


def locate(lines: list[str], anchor: str) -> tuple[int, int]:
    """The first and last line (1-based) that an anchor names in a file."""
    m = ANCHOR.match(anchor)
    if not m:
        raise RefError(f"can't read the anchor '#{anchor}'")
    count = int(m.group("count") or 1)
    if m.group("line"):
        start = int(m.group("line"))
        if start > len(lines):
            raise RefError(f"line {start} is past the end of the file ({len(lines)} lines)")
    elif m.group("text") or m.group("text2"):
        text = m.group("text") or m.group("text2")
        text = " ".join(text.split())                       # spaces count as one, as an entry's text is joined
        hits = [i for i, ln in enumerate(lines, 1) if text in " ".join(ln.split())]
        nth = int(m.group("nth") or 1)
        if len(hits) < nth:
            raise RefError(f"no line holds '{text}'" + (f" {nth} times" if nth > 1 else ""))
        start = hits[nth - 1]
    else:
        start, lo = 0, 0
        for part in m.group("name").split("."):
            pat = re.compile(rf"^\s*(?:async\s+def|def|class)\s+{re.escape(part)}\b|"
                             rf"^\s*{re.escape(part)}\s*(?::[^=]*)?=(?!=)")
            hit = next((i for i, ln in enumerate(lines, 1) if i > lo and pat.search(ln)), 0)
            if not hit:
                raise RefError(f"nothing defines `{part}`")
            start = lo = hit
    if start + count - 1 > len(lines):
        raise RefError(f"#{anchor} runs past the end of the file")
    return start, start + count - 1


def pin_url(target: str, commit: str) -> str:
    """The GitHub link for 'path#anchor' at that commit."""
    path, _, anchor = target.partition("#")
    real = find_path(commit, path)
    if real is None:
        raise RefError(f"`{path}` isn't in the repository at {commit[:10]}")
    url = BLOB + commit + "/" + real
    if anchor:
        a, b = locate(git_show(commit, real) or [], anchor)
        url += f"#L{a}" + (f"-L{b}" if b > a else "")
    return url


def resolve_pins(text: str, commit: str, where: str) -> str:
    """Every ](pin:...) or ](<pin:...>) in the text as a pinned GitHub link."""
    def one(m: re.Match) -> str:
        try:
            return "](" + pin_url(m.group(1) or m.group(2), commit) + ")"
        except RefError as err:
            raise RefError(f"{where}: pin:{m.group(1) or m.group(2)}: {err}") from None
    return re.sub(r"\]\((?:<pin:([^>]+)>|pin:([^)\s]+))\)", one, text)


# ------------------------------------------------------------------------------------------------ pages


def code_entry(key: str, commit: str) -> str:
    """The References line for an inline key: [@code:path#name] or [@test:path#name]."""
    kind, _, target = key.partition(":")
    path, _, anchor = target.partition("#")
    name = anchor.split("+")[0].strip('"') if anchor else ""
    label = f"{path}, {name}" if name else path
    return f"{'Code' if kind == 'code' else 'Test'}: [`{label}`]({pin_url(target, commit)})."


def anchor_id(key: str) -> str:
    """The HTML id of a key's entry: 'ref-' and the key, with an inline key's # as ':'."""
    return "ref-" + key.replace("#", ":", 1) if key.startswith(("code:", "test:")) else "ref-" + key


def key_of(anchor: str) -> str:
    key = anchor[4:]
    if key.startswith(("code:", "test:")) and key.count(":") > 1:
        head, _, name = key.rpartition(":")
        key = head + "#" + name
    return key


FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.M | re.S)
INLINE_CODE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
SOURCE_CITE = re.compile(rf"\[\s*@(?:{CODE_KEY}|{KEY})(?:\s*;\s*@(?:{CODE_KEY}|{KEY}))*\s*\]")
DONE_CITE = re.compile(r"\[\[\d+\]\(#ref-[^)\s]+\)(?:,\s*\[\d+\]\(#ref-[^)\s]+\))*\]")
OLD_CITE = re.compile(r"(?<![\[\w])\[(\d{1,3})\](?![(\[])")         # a hand-numbered citation


def _protected(text: str) -> list[tuple[int, int]]:
    """Where code blocks and inline code are: citations there are examples, not citations."""
    spans = [(m.start(), m.end()) for m in FENCE.finditer(text)]
    outside = FENCE.sub(lambda m: " " * len(m.group(0)), text)
    spans += [(m.start(), m.end()) for m in INLINE_CODE.finditer(outside)]
    return spans


def _cites(body: str):
    """Each citation group in the body, in order: (start, end, [keys])."""
    prot = _protected(body)
    found = []
    for rx, done in ((SOURCE_CITE, False), (DONE_CITE, True)):
        for m in rx.finditer(body):
            if any(a <= m.start() < b for a, b in prot):
                continue
            if done:
                keys = [key_of(a) for a in re.findall(r"\(#(ref-[^)\s]+)\)", m.group(0))]
            else:
                keys = [k.strip()[1:] for k in m.group(0)[1:-1].split(";")]
            found.append((m.start(), m.end(), keys))
    return sorted(found)


@dataclass
class Page:
    path: Path
    text: str
    new: str = ""
    problems: list = field(default_factory=list)
    keys: list = field(default_factory=list)


def split_refs(text: str) -> tuple[str, str, str]:
    """(body, the References section, what follows it)."""
    m = re.search(rf"^{re.escape(HEADING)}[ \t]*$", text, re.M)
    if not m:
        return text, "", ""
    nxt = re.search(r"^## ", text[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    return text[:m.start()], text[m.start():end], text[end:]


def _rel(path: Path) -> str:
    """The page's path from the top of the repository (its name, for a page outside it)."""
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return path.name


def _covered(pos: int, prot: list, cites: list) -> bool:
    """Whether this place in the page is inside protected text or inside a citation that was read."""
    return any(a <= pos < b for a, b in prot) or any(a <= pos < b for a, b, _ in cites)


def _stray_cites(body: str, prot: list, cites: list, rel: str) -> list[str]:
    """The old numbered citations, and the [@...] that can't be read, outside protected text."""
    out = []
    for m in OLD_CITE.finditer(body):
        if re.match(r":[ \t]+\S", body[m.end():m.end() + 3]) and body[:m.start()].rsplit("\n", 1)[-1].strip() == "":
            continue                                    # [1]: url, a link definition
        if not _covered(m.start(), prot, cites):
            line = body.count("\n", 0, m.start()) + 1
            out.append(f"{rel}:{line}: [{m.group(1)}] is a number, not a key: cite with [@key]")
    for m in re.finditer(r"\[\s*@[^\]\n]*\]", body):
        if not _covered(m.start(), prot, cites):
            line = body.count("\n", 0, m.start()) + 1
            out.append(f"{rel}:{line}: can't read the citation {m.group(0)}: a key holds letters, digits "
                       f"and _ . : - only, and keys are separated by ;")
    return out


def _cite_order(cites: list) -> list:
    """The keys in the order the page first cites them."""
    order: list = []
    for _, _, keys in cites:
        for k in keys:
            if k not in order:
                order.append(k)
    return order


def _numbered_body(body: str, cites: list, number: dict) -> str:
    """The page's text with each citation written as its numbers, linked to the References list."""
    out, last = [], 0
    for a, b, keys in cites:
        keys = sorted(dict.fromkeys(keys), key=number.get)
        out.append(body[last:a])
        out.append("[" + ", ".join(f"[{number[k]}](#{anchor_id(k)})" for k in keys) + "]")
        last = b
    out.append(body[last:])
    return "".join(out)


def _ref_entry(k: str, library: dict, default: str, rel: str) -> str:
    """One key's References entry, or a RefError saying why it can't be written."""
    if k.startswith(("code:", "test:")):
        if not default:
            raise RefError("the library has no @string{pin = ...} for inline code keys")
        return code_entry(k, default)
    if k not in library:
        raise RefError(f"[@{k}] isn't in the library ({LIBRARY.relative_to(REPO).as_posix()})")
    e = library[k]
    entry = render(e)
    commit = e.fields.get("commit") or default
    if "](pin:" in entry or "](<pin:" in entry:
        entry = resolve_pins(entry, commit, e.where)
    entry = relink(entry, rel)
    if "{{" in entry:
        raise RefError(f"{e.where}: '{k}' holds an unfilled {{{{...}}}} placeholder, not a link")
    return entry


def _ref_lines(page: Page, order: list, number: dict, library: dict, default: str, rel: str) -> list[str]:
    """The References list's lines, with a problem noted on the page for each entry that can't be written."""
    lines = []
    for k in order:
        try:
            entry = _ref_entry(k, library, default, rel)
        except RefError as err:
            page.problems.append(f"{rel}: {err}")
            entry = "?"
        lines.append(f"{number[k]}. <a id=\"{anchor_id(k)}\"></a>{entry}")
    return lines


def _refs_section(section: str, lines: list[str]) -> str:
    """The References section rewritten, keeping any words written between the heading and the list."""
    intro = re.split(r"^\d+\. ", section[len(HEADING):], maxsplit=1, flags=re.M)[0].strip() if section else ""
    return HEADING + "\n\n" + (intro + "\n\n" if intro else "") + "\n".join(lines) + "\n"


def build(path: Path, library: dict, strings: dict) -> Page:
    """The page with its citations numbered and its References list rewritten, and what is wrong with it."""
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    page = Page(path, raw)
    rel = _rel(path)
    body, section, tail = split_refs(text)
    cites = _cites(body)
    page.problems.extend(_stray_cites(body, _protected(body), cites, rel))
    if not cites:
        if section:
            page.problems.append(f"{rel}: has a References list but cites nothing")
        page.new = raw
        return page
    order = _cite_order(cites)
    number = {k: i for i, k in enumerate(order, 1)}
    page.keys = order
    body = _numbered_body(body, cites, number)
    lines = _ref_lines(page, order, number, library, strings.get("pin", ""), rel)
    if not body.endswith("\n\n"):
        body = body.rstrip("\n") + "\n\n"
    new = body + _refs_section(section, lines) + (("\n" + tail) if tail else "")
    page.new = new.replace("\n", "\r\n") if crlf else new
    return page


def relink(entry: str, page_rel: str) -> str:
    """The library's links to repository files (written from the top of the repository) as links from the page."""
    base = os.path.dirname(page_rel) or "."

    def one(m: re.Match) -> str:
        target = m.group(1)
        if re.match(r"^([a-z][a-z0-9+.-]*:|#|/)", target, re.I):
            return m.group(0)
        path, sep, frag = target.partition("#")
        return "](" + os.path.relpath(path, base).replace(os.sep, "/") + sep + frag + ")"
    return re.sub(r"\]\(([^)\s]+)\)", one, entry)


def pages(only: list[str] | None = None) -> list[Path]:
    """Every tracked Markdown page that cites or has a References list."""
    r = subprocess.run(["git", "-C", str(REPO), "ls-files", "*.md"], capture_output=True, text=True)
    out = []
    for rel in r.stdout.split():
        p = REPO / rel
        if only and not any(rel.endswith(o.replace("\\", "/")) for o in only):
            continue
        if "/references/" in rel or not p.is_file():
            continue
        t = p.read_text(encoding="utf-8")
        if re.search(rf"^{re.escape(HEADING)}[ \t]*$", t, re.M) or SOURCE_CITE.search(t):
            out.append(p)
    return out


_LIBRARY: list = []


def missing_commits(library: dict, strings: dict) -> list[str]:
    """The pinned commits this clone doesn't have (a shallow clone), each with the command that fetches it."""
    commits = {e.fields.get("commit") or strings.get("pin") for e in library.values()} | {strings.get("pin")}
    return [f"commit {c[:10]} isn't in this clone: git fetch --depth=1 origin {c}"
            for c in sorted(c for c in commits if c) if not have_commit(c)]


def page_problems(path: Path) -> list[str]:
    """For dev/docs_audit.py: a page's citation problems, and whether it is out of date."""
    if not _LIBRARY:
        try:
            library, strings = load_library()
        except RefError as err:
            _LIBRARY.append(err)
        else:
            _LIBRARY.append((library, strings, missing_commits(library, strings)))
    if isinstance(_LIBRARY[0], RefError):
        return [f"{LIBRARY.relative_to(REPO).as_posix()}: {_LIBRARY[0]}"]
    library, strings, missing = _LIBRARY[0]
    if missing:
        return [f"{_rel(path)}: its citations weren't checked: {missing[0]}"]
    p = build(path, library, strings)
    out = list(p.problems)
    if not out and p.new != p.text:
        out.append(f"{_rel(path)}: citations are out of date: run python dev/refs.py")
    return out


def repin(commit: str, keys: list[str] | None = None) -> int:
    """Move the library's pins (or only these entries') to another commit, after checking that every anchor is
    found there. Whether each claim still holds at that commit is for a person to check (DOCS-AUDIT.md, step 7)."""
    full = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", f"{commit}^{{commit}}"],
                          capture_output=True, text=True)
    if full.returncode:
        say(f"{commit} isn't a commit here (in a shallow clone, fetch it first)")
        return 2
    sha = full.stdout.strip()
    library, _ = load_library()
    unknown = [k for k in keys or [] if k not in library]
    if unknown:
        say("not in the library: " + ", ".join(unknown))
        return 2
    chosen = [library[k] for k in keys] if keys else list(library.values())
    bad = []
    for e in chosen:
        for target in re.findall(r"\]\((?:<pin:([^>]+)>|pin:([^)\s]+))\)", e.fields.get("text", "")):
            t = target[0] or target[1]
            try:
                pin_url(t, sha)
            except RefError as err:
                bad.append(f"{e.where} {e.key}: pin:{t}: {err}")
    if bad:
        say("\n".join(bad) + f"\n{len(bad)} anchors aren't found at {sha[:10]}: fix them, then repin again")
        return 1
    for path in sorted(LIBRARY.glob("*.bib")):
        text = path.read_bytes().decode("utf-8")
        if keys:
            new = text
            for k in keys:
                m = re.search(rf"@\w+\s*\{{\s*{re.escape(k)}\s*,", new)
                if not m:
                    continue
                end = new.find("\n@", m.end())
                end = len(new) if end < 0 else end
                block = re.sub(r"(\bcommit\s*=\s*\{)[0-9a-f]{7,40}(\})", rf"\g<1>{sha}\2", new[m.start():end])
                new = new[:m.start()] + block + new[end:]
        else:
            new = re.sub(r"(\bcommit\s*=\s*\{)[0-9a-f]{7,40}(\})", rf"\g<1>{sha}\2", text)
            new = re.sub(r"(@string\{\s*pin\s*=\s*\{)[0-9a-f]{7,40}(\})", rf"\g<1>{sha}\2", new, flags=re.I)
        if new != text:
            path.write_bytes(new.encode("utf-8"))
    say(f"pinned {', '.join(keys) if keys else 'the library'} to {sha[:10]}; now run python dev/refs.py")
    return 0


def say(line: str) -> None:
    """Print, also on a Windows console that can't show every character."""
    enc = sys.stdout.encoding or "utf-8"
    print(line.encode(enc, "replace").decode(enc, "replace"))


def _sorted_bib(text: str) -> str:
    """A .bib file with its entries in key order, after its comments and @strings."""
    head, *blocks = re.split(r"(?m)^(?=@)", text)
    strings = [b for b in blocks if b.lower().startswith("@string")]
    entries = [b for b in blocks if b not in strings]
    entries.sort(key=lambda b: re.match(r"@\w+\s*\{\s*([^,\s]+)", b)[1].lower())
    return "\n\n".join(b.rstrip() for b in (head, *strings, *entries) if b.strip()) + "\n"


def sort_library() -> int:
    """Put the entries of the library's .bib files in key order."""
    for path in sorted(LIBRARY.glob("*.bib")):
        text = path.read_bytes().decode("utf-8")
        eol = "\r\n" if "\r\n" in text else "\n"
        new = _sorted_bib(text.replace("\r\n", "\n")).replace("\n", eol)
        if new != text:
            path.write_bytes(new.encode("utf-8"))
            say(f"{path.name}: sorted")
    return 0


def out_of_order() -> list[str]:
    """The .bib files whose entries aren't in key order, with the first entry out of place."""
    bad = []
    for path in sorted(LIBRARY.glob("*.bib")):
        keys = re.findall(r"(?m)^@(?!string)\w+\s*\{\s*([^,\s]+)", path.read_text(encoding="utf-8"), flags=re.I)
        late = next((b for a, b in zip(keys, keys[1:], strict=False) if b.lower() < a.lower()), None)
        if late:
            bad.append(f"{path.name}: '{late}' isn't in key order: run python dev/refs.py --sort")
    return bad


def _load_checked():
    """The library and its strings, or None (after saying why) when it can't be read, isn't in key order
    or names commits this clone doesn't have."""
    try:
        library, strings = load_library()
    except RefError as err:
        say(f"PROBLEM: {err}")
        return None
    missing = missing_commits(library, strings) + out_of_order()
    for line in missing:
        say(f"PROBLEM: {line}")
    if missing:
        return None
    return library, strings


def _number_pages(only, library, strings, check: bool) -> tuple[list, list, set]:
    """Each page's citations numbered (written unless check): the problems found, the pages that
    changed and the library keys cited."""
    problems, changed, cited = [], [], set()
    for path in pages(only):
        p = build(path, library, strings)
        problems += p.problems
        cited.update(p.keys)
        if p.problems:
            continue
        if p.new != p.text:
            changed.append(path.relative_to(REPO).as_posix())
            if not check:
                path.write_bytes(p.new.encode("utf-8"))
    return problems, changed, cited


def _say_unused(library, cited: set) -> list[str]:
    """The library entries that no page cites (an entry other entries cross-reference counts as cited)."""
    unused = sorted(set(library) - cited - {e.fields.get("crossref") for e in library.values()})
    say(f"{len(unused)} library entries no page cites" + (":" if unused else "."))
    for k in unused:
        say(f"  {k}  ({library[k].where})")
    return unused


def _outcome(check: bool, problems: list, changed: list) -> int:
    """The pages out of date (with check) or updated, said; the exit code."""
    if check:
        for rel in changed:
            say(f"PROBLEM: {rel}: citations are out of date: run python dev/refs.py")
        if not problems and not changed:
            say("Citations are up to date.")
        return 1 if problems or changed else 0
    say(f"{len(changed)} pages updated" + (": " + ", ".join(changed) if changed else "."))
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Number each page's citations from the reference library.")
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 when a page is out of date")
    ap.add_argument("--only", nargs="+", metavar="PAGE", help="only these pages (the end of their paths)")
    ap.add_argument("--unused", action="store_true", help="list the library entries that no page cites")
    ap.add_argument("--sort", action="store_true", help="put the library's entries in key order")
    ap.add_argument("--repin", metavar="COMMIT", help="pin the library's code and tests to this commit")
    ap.add_argument("--key", nargs="+", metavar="KEY", help="with --repin: only these entries")
    a = ap.parse_args(argv)
    if a.sort:
        return sort_library()
    if a.repin:
        return repin(a.repin, a.key)
    loaded = _load_checked()
    if loaded is None:
        return 1
    library, strings = loaded
    problems, changed, cited = _number_pages(a.only, library, strings, a.check)
    for line in problems:
        say(f"PROBLEM: {line}")
    if a.unused and _say_unused(library, cited) and a.check:
        problems.append("the library has entries that no page cites: take them out, or cite them")
        say(f"PROBLEM: {problems[-1]}")
    return _outcome(a.check, problems, changed)


if __name__ == "__main__":
    sys.exit(main())
