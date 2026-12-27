#!/usr/bin/env python3
"""The licences of what is packed into the program (licences.py, #1421).

With invented packages, folders and a pretend dpkg: which project each packed file is traced to, on Windows,
macOS and Linux; what THIRD-PARTY-LICENSES.txt says; that a file without a licence text is reported and fails
the release's check; what is left out of the program; and that the texts in licences/ fit the Qt that
requirements.lock installs. Standard library only.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

GUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GUI))
sys.path.insert(0, str(GUI.parent / "dev"))
import build_exe  # noqa: E402
import licence_texts  # noqa: E402
import licences  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print(("ok   " if ok else "FAIL ") + what)
    fails += 0 if ok else 1


class FakeDist:
    """An installed package: a folder with its files."""

    def __init__(self, site: Path, name: str, version: str, files: dict[str, str]):
        from importlib.metadata import PackagePath
        self.site, self.version, self.metadata = site, version, {"Name": name}
        self.files = [PackagePath(f) for f in files]
        for f, text in files.items():
            (site / f).parent.mkdir(parents=True, exist_ok=True)
            (site / f).write_text(text, encoding="utf-8")

    def locate_file(self, f):
        return self.site / f


qt = licence_texts.locked_qt()
with tempfile.TemporaryDirectory(prefix="Ästro Proc ") as tmp:
    root = Path(tmp).resolve()
    site, own = root / "env" / "site-packages", root / "AstroProc"
    (own / "_tools").mkdir(parents=True)
    (own / "README.md").write_text("ours\n", encoding="utf-8")
    dists = [
        FakeDist(site, "PySide6_Essentials", qt, {"PySide6/QtCore.pyd": "", "PySide6/opengl32sw.dll": "", "PySide6/MSVCP140.dll": "",
                                                  "PySide6/Qt/lib/libicuuc.so.73": "", "PySide6/Qt/lib/libQt6Core.so.6": ""}),
        FakeDist(site, "goodlib", "2.1", {"goodlib/__init__.py": "", "goodlib/NOTICE.txt": "not this one\n",
                                          "goodlib-2.1.dist-info/licenses/LICENSE.txt": "Goodlib's licence, © Jane Doe\n",
                                          "goodlib-2.1.dist-info/licenses/vendored/AUTHORS": "And its authors\n"}),
        FakeDist(site, "badlib", "0.1", {"badlib/_b.so": "", "badlib-0.1.dist-info/METADATA": "x"}),
    ]
    owners = licences.package_files(dists)
    packed = [("PySide6\\QtCore.pyd", site / "PySide6/QtCore.pyd", "EXTENSION"),
              ("PySide6/MSVCP140.dll", site / "PySide6/MSVCP140.dll", "BINARY"),
              ("api-ms-win-crt-heap-l1-1-0.dll", root / "sys/api-ms-win-crt-heap-l1-1-0.dll", "BINARY"),
              ("PySide6/Qt/lib/libicuuc.so.73", site / "PySide6/Qt/lib/libicuuc.so.73", "BINARY"),
              ("goodlib", site / "goodlib/__init__.py", "PYMODULE"), ("badlib/_b.so", site / "badlib/_b.so", "EXTENSION"),
              ("help/README.md", own / "README.md", "DATA"), ("libx.so", "libx.so.1", "SYMLINK"),
              ("json", Path(os.path.realpath(json.__file__)), "PYMODULE")]
    found = licences.collect(packed, own, owners)
    check(found.missing == ["badlib/_b.so"], f"a package without a licence file is reported, and nothing else ({found.missing})")
    check({"qt", "microsoft", "icu", "package:goodlib", "python"} <= set(found.parts),
          f"each file is traced to its project ({sorted(found.parts)})")
    check(found.parts["qt"].files == ["PySide6/QtCore.pyd"] and "README.md" not in str(found.parts),
          "a Windows path counts like the others, and AstroProc's own files aren't anyone else's")
    check([n for n, _t in found.parts["package:goodlib"].texts] == ["LICENSE.txt", "AUTHORS"],
          "a package's texts are those in its .dist-info folder, not files of the same name in the package")
    text = licences.render(found)
    check("Goodlib's licence, © Jane Doe" in text and "GNU LESSER GENERAL PUBLIC LICENSE" in text
          and "GNU GENERAL PUBLIC LICENSE" in text and "HarfBuzz" in text, "the list has every text, the LGPL and the GPL too")
    check(f"version {qt}, which are" in text and f"/qt/{qt.rsplit('.', 1)[0]}/{qt}/submodules/" in text and "build_exe.py --force" in text,
          "the notice names Qt's version, where its source is, and how to use a changed Qt")
    check(text.index("* Qt and Qt for Python") < text.index("* goodlib 2.1"), "Qt is first in the list")
    old = FakeDist(root / "old", "PySide6", "6.1.0", {"PySide6/QtGui.pyd": ""})
    check(licences.collect([("PySide6/QtGui.pyd", root / "old/PySide6/QtGui.pyd")], own, licences.package_files([old])).missing
          == ["PySide6/QtGui.pyd"], "Qt of another version than licences/qt.txt is reported")

    # the check the release workflow runs
    made, keep = root / "made", (licences.MADE, licences.MISSING)
    licences.MADE, licences.MISSING = made, made / "missing.json"
    try:
        check(licences.main(["--check"]) == 1, "--check fails before there is a build")
        made.mkdir()
        (made / licences.NAME).write_text(text, encoding="utf-8")
        for missing, code in ((["badlib/_b.so"], 1), ([], 0)):
            (made / "missing.json").write_text(json.dumps(missing), encoding="utf-8")
            check(licences.main(["--check"]) == code, f"--check exits {code} with {len(missing)} files missing a licence")
    finally:
        licences.MADE, licences.MISSING = keep

    # Debian and Ubuntu: the package's copyright file, and the standard texts it names
    doc, common = root / "usr/share/doc/libglib", root / "usr/share/common-licenses"
    doc.mkdir(parents=True)
    common.mkdir(parents=True)
    (doc / "copyright").write_text("On Debian systems see /usr/share/common-licenses/LGPL-2.1.\n", encoding="utf-8")
    (common / "LGPL-2.1").write_text("The LGPL 2.1\n", encoding="utf-8")

    def dpkg(argv, **_k):
        if argv[1] == "-S":
            hit = argv[2] == "/usr/lib/libglib.so.0"
            return subprocess.CompletedProcess(argv, 0 if hit else 1, "local diversion from: /usr/lib/libglib.so.0\nlibglib:amd64: /usr/lib/libglib.so.0\n" if hit else "", "")
        return subprocess.CompletedProcess(argv, 0, "2.72\tglib2.0\t2.72-1", "")

    def no_dpkg(*_a, **_k):
        raise FileNotFoundError("dpkg-query")

    check(licences.debian_package("/lib/libglib.so.0", dpkg) == "libglib:amd64" or os.name == "nt",
          "a library in /lib is found under /usr/lib, where newer systems keep it")
    check(licences.debian_package("/lib/libglib.so.0", no_dpkg) is None, "a system without dpkg gives no package, and no error")
    part = licences._debian("libglib:amd64", root, dpkg)
    check([t for _n, t in part.texts] == ["On Debian systems see /usr/share/common-licenses/LGPL-2.1.\n", "The LGPL 2.1\n"]
          and part.source.endswith("/glib2.0/2.72-1"), "a Debian package brings its copyright file, the text it names, and its source")

    # Homebrew
    keg = root / "opt/Cellar/openssl@3/3.5.0"
    (keg / "lib").mkdir(parents=True)
    (keg / "lib/libssl.3.dylib").write_text("", encoding="utf-8")
    (keg / "LICENSE.txt").write_text("OpenSSL's\n", encoding="utf-8")
    hit = licences._homebrew(str(keg / "lib/libssl.3.dylib").replace("\\", "/")) if os.name != "nt" else ("openssl@3 3.5.0", keg)
    check(hit is not None and hit[0] == "openssl@3 3.5.0" and licences._homebrew_part(*hit).texts[0][1] == "OpenSSL's\n",
          "a Homebrew library has the licence file in its folder")

# --- what is left out ---
check(all(licences.left_out(n) for n in ("libreadline.so.8", "libreadline.8.dylib", "PySide6\\opengl32sw.dll",
                                         "python3.13/lib-dynload/readline.cpython-313-darwin.so"))
      and not any(licences.left_out(n) for n in ("PySide6/Qt6Gui.dll", "libssl.so.3", "PySide6/QtOpenGL.pyd", "readliner.py")),
      "GNU readline and Qt's OpenGL stand-in stay out of the program, and nothing else")
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    check(licences.left_out("libssl-3-x64.dll", str(t / "OpenSSL/bin/libssl-3-x64.dll"), str(t / "Python313"))
          and not licences.left_out("libssl-3-x64.dll", str(t / "Python313/DLLs/libssl-3-x64.dll"), str(t / "Python313"))
          and not licences.left_out("PySide6/plugins/tls/qopensslbackend.dll", str(t / "x/qopensslbackend.dll"), str(t / "Python313")),
          "an OpenSSL that happens to be on the build computer stays out, Python's own stays in")
spec = (GUI / "astrogui.spec").read_text(encoding="utf-8")
check('"readline"' in spec and "licences.left_out" in spec and "licences.write" in spec, "the spec leaves them out and makes the list")

# --- the texts, and where they go ---
check(licence_texts.main(["--check"]) == 0, "licences/qt.txt is for the Qt in requirements.lock (else: dev/licence_texts.py)")
check(all((licences.TEXTS / n).stat().st_size > 5000 for n in ("LGPL-3.0.txt", "GPL-3.0.txt", "qt.txt", "icu.txt", "python.txt")),
      "every text is there")
check(build_exe.LICENCES == licences.NAME
      and {GUI / "licences.py", *(licences.TEXTS / n for n in os.listdir(licences.TEXTS))} <= set(build_exe.source_files(GUI)),
      "build_exe puts the list beside the program, and a changed text means a new build")
p = licences.python_licence()
check(p is None or "PYTHON SOFTWARE FOUNDATION" in p.read_text(encoding="utf-8", errors="replace"), f"Python's own licence was found ({p})")

print("\nALL OK" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
