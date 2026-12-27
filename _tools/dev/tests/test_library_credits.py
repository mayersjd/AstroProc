"""Every library a tool's requirements.txt names is credited in DATA-CREDITS.md's *Python libraries*,
so a new one can't be forgotten (#1422)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# the name a library goes by in the credits, where it isn't its package's name
SHOWN_AS = {"pyside6-essentials": "PySide6"}


def required() -> set[str]:
    names = set()
    for f in (ROOT / "_tools").glob("*/requirements.txt"):
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line.split("#")[0])
            if m:
                names.add(m.group(1).lower())
    return names


def credited() -> str:
    text = (ROOT / "DATA-CREDITS.md").read_text(encoding="utf-8")
    m = re.search(r"^## Python libraries\n\n(.*?)\n\n", text, re.S | re.M)
    assert m, "DATA-CREDITS.md has no *Python libraries* section"
    return m.group(1).lower()           # its first paragraph: what setup installs, not what the program carries


def test_every_required_library_is_credited():
    names = required()
    assert {"numpy", "astropy", "psutil"} <= names
    section = credited()
    missing = sorted(n for n in names if SHOWN_AS.get(n, n).lower() not in section)
    assert not missing, f"not in DATA-CREDITS.md, Python libraries: {', '.join(missing)}"
