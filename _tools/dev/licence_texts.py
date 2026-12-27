#!/usr/bin/env python3
"""Makes the licence texts that AstroProc's build can't find on the computer it runs on (#1421).

The program that setup builds, and each release download, has other projects' libraries inside. Their licence
texts travel with it in THIRD-PARTY-LICENSES.txt, which astrogui/licences.py puts together at every build from
the installed packages. Some texts aren't in any package: Qt's wheels name their licences but carry no text, and
Python's installers leave out those of the libraries built into Python. This script takes them from the projects' own
sources, at the versions that setup installs, and writes them to astrogui/licences/:

    LGPL-3.0.txt, GPL-3.0.txt    from Qt's source
    qt.txt                       everything Qt itself uses, from the qt_attribution.json files in Qt's source
    icu.txt                      ICU, which comes with Qt for Python on Linux
    python.txt                   what is built into Python: its own list, and bzip2, XZ Utils and ncurses

Usage (from _tools):

    python dev/licence_texts.py            download and write them (about 75 MB, needs internet)
    python dev/licence_texts.py --check    only say whether they fit the versions in astrogui/requirements.lock

Run it after dev/locks.py moved PySide6. Exit codes: 0 fine, 1 --check found a text for another version, or a
download failed. Standard library only.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path, PurePosixPath

TOOLS = Path(__file__).resolve().parents[1]
OUT = TOOLS / "astrogui" / "licences"
LOCK = TOOLS / "astrogui" / "requirements.lock"
GITHUB = "https://raw.githubusercontent.com/"
QT_MODULES = ("qtbase", "qtsvg", "qtimageformats")      # the parts of Qt that the window's program has
# what of Qt's own list isn't in the program: the parts of Qt it leaves out, and Qt's build and test helpers
QT_DOC_MODULES_OUT = {"qtsql", "qttestlib", "qttestinternals_private", None}
QT_PARTS_OUT = {"tools", "tests", "examples"}
PYTHON = "3.13.18"
ICU = "73-2"
BESIDE_PYTHON = (("bzip2", GITHUB + "libarchive/bzip2/bzip2-1.0.8/LICENSE"),
                 ("XZ Utils (liblzma)", GITHUB + "tukaani-project/xz/v5.8.1/COPYING"),
                 ("XZ Utils (liblzma), its 0BSD licence", GITHUB + "tukaani-project/xz/v5.8.1/COPYING.0BSD"),
                 ("ncurses", GITHUB + "mirror/ncurses/master/COPYING"))
RULE = "-" * 78


def locked_qt(lock: Path = LOCK) -> str:
    """The PySide6 version setup installs, which is Qt's version too."""
    m = re.search(r"^pyside6-essentials==([0-9.]+)", lock.read_text(encoding="utf-8"), re.M | re.I)
    if m is None:
        raise ValueError(f"no pyside6-essentials in {lock}")
    return m.group(1)


def text_version(path: Path) -> str:
    """The version in a text's first line ("Qt 6.12.1: ..." -> "6.12.1"), or "" without one."""
    try:
        first = path.read_text(encoding="utf-8").split("\n", 1)[0]
    except OSError:
        return ""
    m = re.match(r"\S+ ([0-9][0-9.\-]*)", first)
    return m.group(1) if m else ""


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=300) as r:   # noqa: S310 - fixed https addresses, above
        return r.read()


def as_text(raw: bytes) -> str:
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("cp1252", errors="replace")
    return "\n".join(ln.rstrip() for ln in s.replace("\r\n", "\n").replace("\f", "\n").split("\n")).strip("\n") + "\n"


def _listed(value) -> list[str]:
    return [value] if isinstance(value, str) else [str(v) for v in value or []]


def qt_entries(files: dict[str, bytes]) -> list[dict]:
    """Everything Qt says it uses, from one source tree ({path: bytes}, paths below its top folder): name, what for,
    licence, copyright and texts. An entry without a text of its own gets the standard one that Qt keeps in LICENSES/."""
    out = []
    for path in sorted(p for p in files if p.endswith("qt_attribution.json")):
        folder = PurePosixPath(path).parent
        data = json.loads(files[path].decode("utf-8"), strict=False)        # Qt breaks lines inside its strings
        for x in data if isinstance(data, list) else [data]:
            if x.get("QDocModule") in QT_DOC_MODULES_OUT or QT_PARTS_OUT & set(_listed(x.get("QtParts"))):
                continue
            named = _listed(x.get("LicenseFile")) + _listed(x.get("LicenseFiles"))
            texts = [t for t in (_inside(files, folder / n) for n in named) if t]
            if not texts:
                texts = [as_text(files[f"LICENSES/{i}.txt"]) for i in re.split(r"\s+(?:AND|OR|WITH)\s+|[()]", x["LicenseId"])
                         if f"LICENSES/{i}.txt" in files]
            if not texts:
                raise ValueError(f"no licence text for {x['Name']} ({path})")
            copyright_ = x.get("Copyright") or ""
            if x.get("CopyrightFile"):
                copyright_ = _inside(files, folder / x["CopyrightFile"]) or copyright_
            out.append({"name": x["Name"], "version": str(x.get("Version", "")), "use": x.get("QtUsage", ""),
                        "licence": x.get("License") or x["LicenseId"], "copyright": "\n".join(_listed(copyright_)).strip(),
                        "texts": texts})
    return out


def _inside(files: dict[str, bytes], path: PurePosixPath) -> str | None:
    parts: list[str] = []
    for p in path.parts:
        if p == "..":
            parts = parts[:-1]
        else:
            parts.append(p)
    raw = files.get("/".join(parts))
    return as_text(raw) if raw is not None else None


def qt_text(version: str, entries: list[dict]) -> str:
    """qt.txt: the list first, then each different text once, with the parts of Qt it covers."""
    lines = [f"Qt {version}: other projects' code inside Qt",
             "", "Taken from the source of " + ", ".join(QT_MODULES) + f" {version}, by _tools/dev/licence_texts.py.",
             "Which of it a program has depends on its system.", ""]
    texts: dict[str, list[str]] = {}
    for e in sorted(entries, key=lambda e: e["name"].lower()):
        title = " ".join(f"{e['name']} {e['version']}".split())
        lines.append(f"* {title}: {e['licence']}. {' '.join(e['use'].split())}".rstrip())
        lines += ["    " + ln.strip() for ln in e["copyright"].splitlines() if ln.strip()]
        for t in e["texts"]:
            who = texts.setdefault(t, [])
            if title not in who:
                who.append(title)
    for t, who in texts.items():
        lines += ["", RULE, "The licence text of: " + "; ".join(who), RULE, "", t.rstrip("\n")]
    return "\n".join(lines) + "\n"


def python_text(license_rst: str, others: list[tuple[str, str]]) -> str:
    """python.txt: the part of Python's own licence page about the software inside it, then `others` (name, text)."""
    start = license_rst.index("Licenses and Acknowledgements for Incorporated Software")
    lines = [f"Python {PYTHON}: other projects' code inside Python", "",
             "From Python's documentation (Doc/license.rst) and the projects' own files, by _tools/dev/licence_texts.py.",
             "Which of it a program has depends on its system.", "", as_text(license_rst[start:].encode("utf-8")).rstrip("\n")]
    for name, text in others:
        lines += ["", RULE, name, RULE, "", text.rstrip("\n")]
    return "\n".join(lines) + "\n"


def qt_source(module: str, version: str) -> dict[str, bytes]:
    """The files of a Qt module's source that can matter here: small ones, nothing written to disk."""
    raw = fetch(f"https://codeload.github.com/qt/{module}/tar.gz/refs/tags/v{version}")
    out = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for m in tar:
            if m.isfile() and m.size < 400_000 and not m.name.endswith((".cpp", ".h", ".c", ".cmake", ".png", ".qml")):
                out[m.name.split("/", 1)[1]] = tar.extractfile(m).read()
    return out


def make(version: str) -> dict[str, str]:
    entries, base = [], {}
    for module in QT_MODULES:
        files = qt_source(module, version)
        base = base or files
        entries += qt_entries({**{k: v for k, v in base.items() if k.startswith("LICENSES/")}, **files})
    icu = as_text(fetch(f"{GITHUB}unicode-org/icu/release-{ICU}/icu4c/LICENSE"))
    return {"LGPL-3.0.txt": as_text(base["LICENSES/LGPL-3.0-only.txt"]),
            "GPL-3.0.txt": as_text(base["LICENSES/GPL-3.0-only.txt"]),
            "qt.txt": qt_text(version, entries),
            "icu.txt": f"ICU {ICU}: International Components for Unicode\n\n{icu}",
            "python.txt": python_text(as_text(fetch(f"{GITHUB}python/cpython/v{PYTHON}/Doc/license.rst")),
                                      [(n, as_text(fetch(u))) for n, u in BESIDE_PYTHON])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The licence texts that no installed package has.")
    ap.add_argument("--check", action="store_true", help="only compare them with astrogui/requirements.lock")
    args = ap.parse_args(argv)
    want = locked_qt()
    if args.check:
        have = text_version(OUT / "qt.txt")
        if have != want:
            print(f"astrogui/licences/qt.txt is for Qt {have or '?'}, and setup installs {want}: run dev/licence_texts.py")
            return 1
        print(f"The licence texts fit Qt {want}.")
        return 0
    try:
        texts = make(want)
    except (OSError, KeyError, ValueError) as exc:
        print(f"The licence texts weren't made: {exc}")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"{name}: {len(text):,} characters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
