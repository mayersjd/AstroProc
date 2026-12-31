"""Real fonts for the Qt layout checks.

Qt's offscreen platform on Windows looks for fonts in PySide6's own lib/fonts folder, which does not exist.
With no font it draws every character as a square as wide as the font size, about twice the real width, and
the layout checks fail on widths no user ever sees. Import this before the QApplication is made."""
import os
import sys
from pathlib import Path

BUNDLED = Path(__file__).resolve().parent / "screenshots"

if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))


def use_bundled_fonts(home: Path) -> None:
    """On Linux, only the fonts in tests/screenshots, drawn one way (no hinting, no coloured edges), whatever the system
    has: for a check that measures or compares how letters are drawn. Its settings go in the folder `home`. Call it
    before the QApplication is made."""
    if not sys.platform.startswith("linux"):
        return
    conf = Path(home) / "fonts.conf"
    conf.write_text(f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>
<dir>{BUNDLED}</dir><cachedir>{home}/fontcache</cachedir>
<match target="font"><edit name="hinting" mode="assign"><bool>false</bool></edit>
<edit name="rgba" mode="assign"><const>none</const></edit></match></fontconfig>""")
    os.environ["FONTCONFIG_FILE"] = str(conf)


def use_real_fonts(app) -> bool:
    """On Windows, give the app the font it has on a real screen. False when text is not drawn with a real
    (proportional) font, so any width a check measures would be meaningless."""
    from PySide6.QtGui import QFontMetrics

    if sys.platform == "win32":
        font = app.font()
        font.setFamily("Segoe UI")
        app.setFont(font)
    metrics = QFontMetrics(app.font())
    return metrics.horizontalAdvance("i" * 20) < metrics.horizontalAdvance("W" * 20)
