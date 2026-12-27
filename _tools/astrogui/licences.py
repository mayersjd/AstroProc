"""The licences of what PyInstaller packs into AstroProc: THIRD-PARTY-LICENSES.txt (#1421).

astrogui.spec calls this in every build, with the list of files that go into the program. Each file is traced to
the project it comes from, and that project's licence text is read from where it is installed:

    a Python package     its own licence files (in its .dist-info folder)
    Qt, Qt for Python    the LGPL and GPL, and what Qt itself uses: the texts in licences/, which dev/licence_texts.py makes
    Python               its LICENSE.txt, and licences/python.txt for what is built into it
    a Linux library      its Debian or Ubuntu package's copyright file, and the standard texts that file names
    Homebrew (macOS)     the licence files in the library's folder

The result goes into the program (Help) and, as build_exe.py places it, beside it. A file nobody's licence is found for
is listed in build/licences/missing.json. A build on your own computer goes on without it: nothing is
passed on there. The release workflow runs `python licences.py --check`, which fails on it.

Only the standard library is imported, and nothing of PyInstaller's.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import sysconfig
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent             # _tools/astrogui
TEXTS = HERE / "licences"
NAME = "THIRD-PARTY-LICENSES.txt"
MADE = HERE / "build" / "licences"
MISSING = MADE / "missing.json"
QT_PACKAGES = {"pyside6-essentials", "pyside6-addons", "pyside6", "shiboken6"}
# Not packed, because the window doesn't use them: GNU readline is under the GPL itself, not the LGPL, and Qt's
# stand-in for a graphics driver (Mesa, 20 MB) is only for programs that draw with OpenGL.
LEFT_OUT = re.compile(r"(^|[/\\])(libreadline[.\d]*\.(so|dylib)[.\d]*|readline\.[^/\\]*(so|pyd)|opengl32sw\.dll)$", re.I)
# PyInstaller also packs, for Qt's networking, whatever OpenSSL it finds on a Windows computer's PATH. The window's
# downloads use Python's own OpenSSL, which can have the same file names: so only another folder's copy is left out.
OPENSSL_DLL = re.compile(r"(^|[/\\])lib(ssl|crypto)-[^/\\]*\.dll$", re.I)
MICROSOFT = re.compile(r"(^|[/\\])(api-ms-win-.*|ucrtbase|vcruntime\d+.*|msvcp\d+.*|concrt\d+.*)\.dll$", re.I)
LICENCE_FILE = re.compile(r"(licen[cs]e|copying|notice|copyright)", re.I)
RULE = "=" * 78


@dataclass
class Part:
    """One project's share of the program."""
    title: str
    version: str = ""
    source: str = ""                                          # where its source code is
    texts: list[tuple[str, str]] = field(default_factory=list)      # (name, text)
    files: list[str] = field(default_factory=list)


@dataclass
class Found:
    parts: dict[str, Part] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)          # packed files with no licence text found

    def add(self, key: str, dest: str, make) -> None:
        """Count `dest` to the part `key`, made by make() the first time. No texts: the file is missing its licence."""
        if key not in self.parts:
            self.parts[key] = make()
        self.parts[key].files.append(dest)
        if not self.parts[key].texts:
            self.missing.append(dest)


def left_out(dest: str, src: str = "", python: str | None = None) -> bool:
    """Whether a packed file (its name in the program, its place on disk) stays out of the program."""
    if LEFT_OUT.search(dest):
        return True
    base = _key(python or sys.base_prefix) + os.sep
    return bool(src and OPENSSL_DLL.search(dest) and not _key(src).startswith(base))


def read(path: Path) -> str:
    raw = path.read_bytes()
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("cp1252", errors="replace")
    return s.replace("\r\n", "\n").strip("\n") + "\n"


def _key(path) -> str:
    """A path to compare: links followed, and case folded where the system does."""
    return os.path.normcase(os.path.realpath(path))


# --- Python packages ---
def _licence_names(dist) -> list:
    """The licence files of an installed package: those in its .dist-info folder."""
    return [f for f in dist.files or [] if ".dist-info" in str(f.parent) and "sboms" not in f.parts
            and (LICENCE_FILE.search(f.name) or "licenses" in f.parts)]


def package_files(dists=None) -> dict[str, object]:
    """{file: the installed package it belongs to}, for every package of this Python."""
    out = {}
    for d in metadata.distributions() if dists is None else dists:
        for f in d.files or []:
            out[_key(d.locate_file(f))] = d
    return out


def _package(dist) -> Part:
    name, version = dist.metadata["Name"], dist.version
    texts = [(f.name, read(Path(dist.locate_file(f)))) for f in _licence_names(dist)]
    return Part(name, version, f"https://pypi.org/project/{name}/{version}/", texts)


def _qt(version: str) -> Part:
    texts = [("GNU Lesser General Public License, version 3", read(TEXTS / "LGPL-3.0.txt")),
             ("GNU General Public License, version 3", read(TEXTS / "GPL-3.0.txt")),
             ("What Qt itself uses", read(TEXTS / "qt.txt"))]
    if text_version("qt.txt") != version:                     # the list is another Qt's
        texts = []
    return Part("Qt and Qt for Python (PySide6, Shiboken)", version, "", texts)


def text_version(name: str) -> str:
    m = re.match(r"\S+ ([0-9][0-9.\-]*)", read(TEXTS / name))
    return m.group(1) if m else ""


# --- Python itself ---
def python_licence() -> Path | None:
    base = Path(sys.base_prefix)
    for p in (Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", base / "LICENSE.txt", base / "LICENSE",
              Path(sysconfig.get_path("stdlib")) / "LICENSE"):
        if p.is_file():
            return p
    return None


def _python() -> Part:
    p = python_licence()
    texts = [("Python's licence", read(p)), ("What is built into Python", read(TEXTS / "python.txt"))] if p else []
    version = "%d.%d.%d" % sys.version_info[:3]
    return Part("Python", version, f"https://www.python.org/downloads/release/python-{version.replace('.', '')}/", texts)


def _microsoft() -> Part:
    return Part("Microsoft Visual C++ runtime and Universal C Runtime", "", "", [("Terms", (
        "Microsoft's own files, unchanged, which programs made with Visual C++ may bring along. Microsoft's terms:\n"
        "https://visualstudio.microsoft.com/license-terms/\n"))])


# --- the system's libraries ---
def debian_package(path: str, run=subprocess.run) -> str | None:
    """The Debian or Ubuntu package that owns `path`, or None (also on a system without dpkg)."""
    real = os.path.realpath(path)
    tries = [path, real]
    tries += [t[4:] if t.startswith("/usr/lib") else "/usr" + t for t in list(tries) if t.startswith(("/usr/lib", "/lib"))]
    for t in dict.fromkeys(tries):
        try:
            p = run(["dpkg-query", "-S", t], capture_output=True, text=True, encoding="utf-8", timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        for line in p.stdout.splitlines() if p.returncode == 0 else ():
            if ": " in line and not line.startswith(("diversion by", "local diversion")):      # a file moved aside
                return line.split(": ", 1)[0].split(",")[0].strip()
    return None


def _debian(package: str, root: Path = Path("/"), run=subprocess.run) -> Part:
    name = package.split(":")[0]
    fmt = "${Version}\t${source:Package}\t${source:Version}"
    p = run(["dpkg-query", "-W", "-f", fmt, package], capture_output=True, text=True, encoding="utf-8", timeout=60)
    version, source, source_version = (p.stdout.split("\t") + ["", "", ""])[:3]
    path = root / "usr/share/doc" / name / "copyright"
    texts = [(f"{name}: copyright", read(path))] if path.is_file() else []
    if texts:          # it names the standard licences by their place on a Debian system: bring those texts too
        for s in sorted(set(re.findall(r"/usr/share/common-licenses/([A-Za-z0-9.\-]*[A-Za-z0-9])", texts[0][1]))):
            t = root / "usr/share/common-licenses" / s
            if t.is_file():
                texts.append((os.path.basename(os.path.realpath(t)), read(t)))
    return Part(name, version, f"https://launchpad.net/ubuntu/+source/{source}/{source_version}" if source else "", texts)


def _homebrew(path: str) -> tuple[str, Path] | None:
    """("openssl@3 3.5.0", its folder) for a library from Homebrew, or None."""
    m = re.match(r"(.*/Cellar/([^/]+)/([^/]+))/", os.path.realpath(path))
    return (f"{m.group(2)} {m.group(3)}", Path(m.group(1))) if m else None


def _homebrew_part(title: str, folder: Path) -> Part:
    name, _, version = title.partition(" ")
    texts = [(f"{name}: {p.name}", read(p)) for p in sorted(folder.iterdir()) if p.is_file() and LICENCE_FILE.search(p.name)]
    return Part(name, version, f"https://formulae.brew.sh/formula/{name}", texts)


# --- all of it ---
def _add_known(found: Found, dest: str, dist) -> bool:
    """Microsoft's runtime, ICU, Qt and the Python packages: False when the file is none of these."""
    if MICROSOFT.search(dest):
        found.add("microsoft", dest, _microsoft)
    elif re.search(r"(^|/)libicu[a-z0-9]+\.so", dest) and dist is not None:
        found.add("icu", dest, lambda: Part("ICU", text_version("icu.txt"), "https://icu.unicode.org/",
                                             [("ICU's licence", read(TEXTS / "icu.txt"))]))
    elif dist is not None and dist.metadata["Name"].lower().replace("_", "-") in QT_PACKAGES:
        found.add("qt", dest, lambda d=dist: _qt(d.version))
    elif dist is not None:
        found.add("package:" + dist.metadata["Name"].lower(), dest, lambda d=dist: _package(d))
    else:
        return False
    return True


def _add_system(found: Found, dest: str, src: str, key: str, python_dirs: list[str]) -> bool:
    """Python itself, a Homebrew formula or a Debian package: False when the file is from none of them."""
    if any(key.startswith(d) for d in python_dirs) or re.search(r"(^|/)(libpython3|python3\d*\.dll|Python$)", dest):
        found.add("python", dest, _python)
    elif (brew := _homebrew(src)) is not None:
        found.add("brew:" + brew[0], dest, lambda b=brew: _homebrew_part(*b))
    elif sys.platform.startswith("linux") and (package := debian_package(src)) is not None:
        found.add("debian:" + package, dest, lambda p=package: _debian(p))
    else:
        return False
    return True


def collect(packed, own: Path, owners: dict | None = None) -> Found:
    """What the program holds, by project. packed: (name in the program, file on disk, ...) for each file; own: the
    AstroProc folder, whose files are AstroProc's (or credited in DATA-CREDITS.md)."""
    owners = package_files() if owners is None else owners
    # the longest first: a package folder can be inside Python's
    python_dirs = [_key(p) + os.sep for p in {sys.base_prefix, sys.base_exec_prefix, sysconfig.get_path("stdlib")}
                   if p not in ("/", "/usr")] + [_key(sysconfig.get_path("stdlib")) + os.sep]
    own_dir, env_dir = _key(own) + os.sep, _key(sys.prefix) + os.sep
    found = Found()
    for entry in packed:
        dest, src = str(entry[0]).replace("\\", "/"), str(entry[1] or "")
        if not src or not os.path.isabs(src):
            continue                                          # made by PyInstaller (a link, an option)
        key = _key(src)
        dist = owners.get(key) or owners.get(os.path.normcase(os.path.abspath(src)))
        if _add_known(found, dest, dist):
            continue
        if key.startswith(own_dir) and not key.startswith(env_dir):
            continue
        if not _add_system(found, dest, src, key, python_dirs):
            found.missing.append(dest)
    return found


QT_NOTICE = """\
AstroProc's window uses Qt and Qt for Python (PySide6), version {version}, which are
Copyright (C) The Qt Company Ltd. and other contributors. They are used under the
GNU Lesser General Public License, version 3. Its text and the GNU General Public
License's, which it builds on, are below. AstroProc doesn't change Qt.

Their source code:
  https://download.qt.io/official_releases/qt/{minor}/{version}/submodules/
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{version}-src/

To use AstroProc with a Qt you changed: AstroProc's own source code and the script that
builds this program are in the _tools folder beside it. Set it up with the script in the
Windows, macOS or Linux folder, put your Qt in _tools/astrogui/.venv, then run
_tools/astrogui/build_exe.py --force with that folder's Python. You may take the program
apart for this, and to find faults in such a change.
"""


def render(found: Found) -> str:
    """THIRD-PARTY-LICENSES.txt: what is inside, the notice for Qt, then each different text once."""
    parts = sorted(found.parts.values(), key=lambda p: (not p.title.startswith("Qt "), p.title.lower()))
    lines = ["The software inside the AstroProc program", "",
             "AstroProc itself is under the MIT licence: the LICENSE file in its folder. The program",
             "(AstroProc.exe, AstroProc.app or AstroProc) also has these projects' software inside, each",
             "under its own licence. The texts follow the list. The data and pictures AstroProc",
             "uses are in DATA-CREDITS.md, and so are the libraries that its tools install by themselves.", ""]
    for p in parts:
        lines.append(f"* {p.title} {p.version}".rstrip() + (f"\n    source: {p.source}" if p.source else ""))
    qt = next((p for p in parts if p.title.startswith("Qt ")), None)
    if qt is not None:
        lines += ["", RULE, "Qt", RULE, "", QT_NOTICE.format(version=qt.version, minor=qt.version.rsplit(".", 1)[0]).rstrip("\n")]
    texts: dict[str, list[str]] = {}
    for p in parts:
        for name, text in p.texts:
            who = texts.setdefault(text, [])
            title = f"{p.title} ({name})"
            if title not in who:
                who.append(title)
    for text, who in texts.items():
        lines += ["", RULE, *who, RULE, "", text.rstrip("\n")]
    return "\n".join(lines) + "\n"


def write(packed, own: Path, folder: Path = MADE) -> Path:
    """Make THIRD-PARTY-LICENSES.txt and missing.json in `folder`; returns the first."""
    found = collect(packed, own)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / NAME).write_text(render(found), encoding="utf-8", newline="\n")
    (folder / MISSING.name).write_text(json.dumps(sorted(set(found.missing)), indent=1) + "\n", encoding="utf-8")
    return folder / NAME


def main(argv: list[str]) -> int:
    if argv != ["--check"]:
        print("usage: python licences.py --check     fails when the last build packed a file without its licence text")
        return 2
    try:
        missing = json.loads(MISSING.read_text(encoding="utf-8"))
        size = (MADE / NAME).stat().st_size
    except (OSError, ValueError) as exc:
        print(f"No licence list from a build: {exc}")
        return 1
    for m in missing:
        print(f"no licence text found for {m}")
    if missing:
        print(f"{len(missing)} packed files without a licence text (DEVELOPING.md, The licences of what is packed).")
        return 1
    print(f"Every packed library has its licence text ({NAME}, {size:,} bytes).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
