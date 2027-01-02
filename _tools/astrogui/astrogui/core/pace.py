"""How wide to draw a picture that follows a moving slider (the Finish tab): as large as this computer can keep up with.
Qt-free."""
from __future__ import annotations

from collections import deque
from statistics import median

SMOOTH_S = 0.1                  # a drawing that takes longer than this doesn't look as if it follows the slider
SMALLER = (1, 2, 4)             # the tool draws at half its largest size, a quarter, and so on


class Pace:
    """The time that each size's last drawings took, and the size that is quick enough."""

    def __init__(self):
        self.took: dict[int, deque] = {}            # width -> the last three, so that a single slow one doesn't count

    def drawn(self, width: int, seconds: float) -> None:
        self.took.setdefault(width, deque(maxlen=3)).append(seconds)

    def expected(self, width: int) -> float:
        """The seconds that a drawing of this width takes; from the nearest size that is known, by its area. 0: not known."""
        if width in self.took:
            return median(self.took[width])
        if not self.took:
            return 0.0
        near = min(self.took, key=lambda w: abs(w - width))
        return median(self.took[near]) * (width / near) ** 2

    def width(self, full: int) -> int:
        """`full`, or as much smaller as it takes to keep up."""
        for f in SMALLER:
            if self.expected(full // f) <= SMOOTH_S:
                return full // f
        return full // SMALLER[-1]
