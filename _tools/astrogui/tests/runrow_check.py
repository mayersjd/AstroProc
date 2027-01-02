"""The Results tab's buttons for a run stay on one line (#1754), with real Qt (offscreen): all of them side by side where there is
room, the last ones in a More menu where there isn't, and no More otherwise.

    python tests/runrow_check.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
sys.path[:0] = [str(HERE.parent), str(HERE)]

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.ui.common import apply_dark_theme, set_applies  # noqa: E402
from astrogui.ui.overflow_row import GAP, OverflowRow  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication([])
apply_dark_theme(app)
words = ["Adjust", "Finish it yourself…", "Compare…", "Star run", "Add note…", "Frames…", "Stages…", "Over time…"]
buttons = [QPushButton(w) for w in words]
pressed = []
for b in buttons:
    b.clicked.connect(lambda _on=False, b=b: pressed.append(b.text()))
star, frames, stages = buttons[3], buttons[5], buttons[6]
star.setCheckable(True)
star.toggled.connect(lambda on: star.setText("Starred" if on else "Star run"))
row = OverflowRow(*buttons)
page = QWidget()
lay = QVBoxLayout(page)
lay.setContentsMargins(0, 0, 0, 0)
lay.addWidget(row)
lay.addStretch(1)
page.show()
full = row.sizeHint().width()


def at(width: int) -> list[str]:
    """The row at this width: the words on the line, in order."""
    page.resize(width, 200)
    app.processEvents()
    shown = sorted((b for b in [*buttons, row.more] if b.isVisible()), key=lambda b: b.x())
    ends = [(b.x(), b.x() + b.width()) for b in shown]
    check(all(b.y() == 0 for b in shown) and ends[-1][1] <= width and all(a[1] + GAP <= b[0] for a, b in zip(ends, ends[1:], strict=False)),
          f"at {width} px they are on one line, next to one another: {[b.text() for b in shown]}")
    return [b.text() for b in shown]


def menu() -> dict:
    row.menu.aboutToShow.emit()
    return {a.text(): a for a in row.menu.actions()}


check(at(full) == words and at(1600) == words, "with room for all, all show, and there is no More")
short = at(full - 1)
check(short[-1] == "More" and short[:-1] == words[:len(short) - 1], "one pixel less, and the last ones are in More")
small = at(430)
check(small[:2] == words[:2] and small[-1] == "More" and list(menu()) == words[len(small) - 1:], "the most used stay longest; More has the rest, in order")
check(all(b.height() == row.height() for b in buttons if b.isVisible()) and row.height() < 50, "the row is one button high")
check(page.minimumSizeHint().width() < 150, "and never makes the window wider")

at(260)
menu()["Compare…"].trigger()
check(pressed == ["Compare…"], "an entry of More does what its button does")
menu()["Star run"].trigger()
check(star.isChecked() and menu()["Starred"].isChecked(), "a button that stays down has a tick there")
set_applies(frames, False, "Why it doesn't apply.")
a = menu()["Frames…"]
check(not a.isEnabled() and a.toolTip() == "Why it doesn't apply." and row.menu.toolTipsVisible(), "a greyed one is greyed there, and says why")
set_applies(frames, True)
row.offer(stages, False)
check("Stages…" not in menu() and not row.offers(stages) and "Stages…" not in at(1600), "what the run doesn't have is in neither")
row.offer(stages, True)
check("Stages…" in at(1600), "and comes back with a run that has it")

page.resize(1600, 200)
app.processEvents()
page.activateWindow()
buttons[-1].setFocus(Qt.FocusReason.TabFocusReason)
at(430)
check(app.focusWidget() is row.more, "a button that goes while it has the keyboard's focus gives it to More")
buttons[0].setText("Adjust, in a language with much longer words")
app.processEvents()
check(at(full)[-1] == "More", "a button whose words grow makes the row lay itself out again")
print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)
