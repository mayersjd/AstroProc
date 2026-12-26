"""The labels of the dust-tail model's lines (#1389)."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import science as S  # noqa: E402

SKY = {"north_deg": 90.0, "east_deg": 180.0}


def _model(towards_deg, length):
    """Lines that leave the comet as a fan about one direction (counter-clockwise from right on the picture)."""
    def line(turn, n):
        a = math.radians(towards_deg + turn)
        return [(-length * k / n * math.cos(a), length * k / n * math.sin(a)) for k in range(n + 1)]     # east is left
    return {"syndynes": {b: line(6 * i - 20, 6) for i, b in enumerate((0.03, 0.1, 0.3, 1.0))},
            "synchrones": {d: line(8 * i - 15, 9) for i, d in enumerate((5, 10, 20, 40))}}


@pytest.mark.parametrize("towards", range(0, 360, 45))
@pytest.mark.parametrize("length", [150, 5000])
def test_every_label_is_whole_and_clear(tmp_path, monkeypatch, towards, length):
    """Whichever edge the lines cross, and when they end on the picture, each label lies wholly on it, with no
    other label over it."""
    from PIL import ImageDraw
    boxes, real = {}, ImageDraw.ImageDraw.text

    def text(self, xy, t, *a, **k):
        boxes[t] = self.textbbox(xy, t, font=k.get("font"))
        real(self, xy, t, *a, **k)
    monkeypatch.setattr(ImageDraw.ImageDraw, "text", text)
    h, w = 500, 700
    S.draw_tail_model(tmp_path / "t.jpg", np.zeros((h, w, 3)), (340.0, 260.0), _model(towards, length), SKY, 1.0, 90)
    assert {"beta 0.03", "beta 1", "-5 d", "-40 d"} <= set(boxes) and len(boxes) == 9
    b = [v for t, v in boxes.items() if not t.startswith("dust")]
    assert all(x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h for x0, y0, x1, y1 in b)
    for i, p in enumerate(b):
        assert not any(p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3] for q in b[:i])


def test_a_line_off_the_picture_has_no_label():
    assert S._place_label(S._on_picture([(-50, -50), (-20, -90)], (100, 80), 4), (20, 10), 3, (100, 80), [], 1) is None
