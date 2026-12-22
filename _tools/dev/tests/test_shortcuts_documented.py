"""Every keyboard shortcut set in AstroProc's code is in the user guide's *Keyboard shortcuts* table (#83), so
the list people read doesn't drift from the window."""
import re
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2]
UI = TOOLS / "astrogui" / "astrogui" / "ui"
GUIDE = TOOLS / "docs" / "USER-GUIDE.md"

# a key in a string literal handed to Qt: QKeySequence("Ctrl+L"), key("F8", ...), setShortcut("Alt+Up"), and a menu
# item's last argument, item(menu, "Quit", ..., "Ctrl+Q")
PATTERNS = [r'QKeySequence\("([^"]+)"\)', r'\bkey\("([^"]+)"', r'setShortcut\("([^"]+)"\)',
            r'item\(.*?,\s*"((?:Ctrl|Alt|Shift|F\d)[^"]*)"\)', r'self\.\w+_btn, -?1, "([^"]+)"',
            r'for seq in \(("[^)]*")\)']


def code_keys() -> set[str]:
    keys = set()
    for f in UI.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        for pat in PATTERNS:
            for found in re.findall(pat, text, re.S):
                keys |= set(re.findall(r'"([^"]+)"', found)) if found.startswith('"') else {found}
    # the window says Enter for Return; both are bound
    return {k.replace("Return", "Enter") for k in keys}


def test_every_shortcut_is_in_the_user_guide():
    text = GUIDE.read_text(encoding="utf-8")
    section = text[text.index("## 8. Keyboard shortcuts"):text.index("## References")]
    listed = set(re.findall(r"\*\*([^*]+)\*\*", section))
    keys = code_keys()
    assert {"Ctrl+L", "F8", "Ctrl+Q", "F1"} <= keys, keys            # the patterns still find them
    missing = sorted(k for k in keys if k not in listed)
    assert not missing, f"shortcuts in the code but not in the user guide's table: {missing}"
