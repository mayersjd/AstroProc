"""An overexposed capture is listed after the others of its night in index.html, with its warning, and never
left out (#311)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from planetproc import report  # noqa: E402


def _r(rid, planet, start, warnings=(), post=None, date=None):
    return {"id": rid, "planet": planet, "start_utc": start, "date": date or start[:10], "status": "done",
            "warnings": list(warnings), "post": post or {}, "output": f"/nowhere/{rid}"}


def test_overexposed_is_known_from_its_warning_or_its_finish():
    assert report.overexposed(_r("a", "Jupiter", "2026-01-10T03:00", ["overexposed: 30% of the disc is clipped"]))
    assert report.overexposed(_r("b", "Jupiter", "2026-01-10T03:00", post={"overexposed": 0.2}))
    assert report.overexposed(_r("c", "Jupiter", "2026-01-10T03:00", post={"note": "overexposed (20%): gentle"}))
    assert not report.overexposed(_r("d", "Jupiter", "2026-01-10T03:00", ["only 20 frames stacked"]))


def test_an_overexposed_capture_comes_after_the_others_of_its_night():
    rs = [_r("early_over", "Jupiter", "2026-01-10T02:00", ["overexposed: 40% of the disc is clipped"]),
          _r("late", "Jupiter", "2026-01-10T04:00"),
          _r("mid", "Jupiter", "2026-01-10T03:00"),
          _r("next_night", "Jupiter", "2026-01-11T01:00"),
          _r("mars", "Mars", "2026-01-10T01:00", post={"overexposed": 0.3})]
    assert [r["id"] for r in report.ranked(rs)] == ["mid", "late", "early_over", "next_night", "mars"]


def test_the_index_keeps_it_and_says_why(tmp_path):
    rs = [_r("over", "Jupiter", "2026-01-10T02:00", ["overexposed: 40% of the disc is clipped"]),
          _r("good", "Jupiter", "2026-01-10T03:00")]
    page = report.gallery(tmp_path, rs).read_text(encoding="utf-8")
    assert page.index("good") < page.index("<small>over</small>")
    assert "card done overexposed" in page and "<b>Overexposed</b>: listed after the other captures of its night" in page
    assert "40% of the disc is clipped" in page
