"""The pages to print (#1299): everything the plan says is on paper, inside the margins, in black on white, and the
coordinates only when asked for. ReportLab's own drawing is recorded, so what is checked is what the file holds."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("reportlab")
from astroplan import cli, printable  # noqa: E402
from astroplan import shoot as SH  # noqa: E402
from astroplan.config import DEFAULTS  # noqa: E402

GEAR = str(Path(__file__).resolve().parents[2] / "sample_data" / "sample_gear.json")
LUXOR = "25.69,32.64,80"
OPT = dict(DEFAULTS["shoot"])
NEW_YORK = "40.71,-74.01"


@pytest.fixture(autouse=True)
def the_sample_gear(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                        # the photo library when no --root says otherwise
    monkeypatch.setenv("ASTRO_GEAR", GEAR)


class Drawn:
    """What went on the pages: (page, x, y, width, size, text) for each run of text, and every colour used."""

    def __init__(self):
        self.runs, self.colours = [], set()

    def text(self) -> str:
        return squeeze(" ".join(r[-1] for r in self.runs))

    def pages(self) -> int:
        return max(r[0] for r in self.runs)


def squeeze(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


@pytest.fixture
def drawn(monkeypatch):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas, textobject
    from reportlab.lib.colors import toColor
    d = Drawn()
    usual = textobject.PDFTextObject._formatText

    def record(self, text):
        c = self._canvas
        x, y = c.absolutePosition(self._x, self._y)
        d.runs.append((c.getPageNumber(), x, y, stringWidth(text, self._fontname, self._fontsize), self._fontsize, text))
        return usual(self, text)
    monkeypatch.setattr(textobject.PDFTextObject, "_formatText", record)
    for cls in (canvas.Canvas, textobject.PDFTextObject):
        for name in ("setFillColor", "setStrokeColor"):
            real = getattr(cls, name)

            def note(self, colour, *a, _real=real, **kw):
                d.colours.add(toColor(colour).rgb())
                return _real(self, colour, *a, **kw)
            monkeypatch.setattr(cls, name, note)
    return d


def run(capsys, *argv) -> dict:
    rc = cli.main([*argv, "--json"])
    lines = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.startswith("{")]
    assert rc == 0, lines[-3:]
    return lines


def shoot(capsys, out, *more, date="2027-08-02", site=LUXOR, zone="Africa/Cairo"):
    ev = run(capsys, "shoot", "--date", date, "--gear", "Sample eclipse", f"--site={site}", "--set",
             f"site.timezone={zone}", "--out", str(out), *more)
    return ev, json.loads((out / "shoot.json").read_text(encoding="utf-8"))


def size_of(pdf: Path) -> tuple[float, float]:
    box = re.search(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", pdf.read_bytes())
    return float(box[1]), float(box[2])


def inside(d: Drawn, size) -> None:
    edge = printable.MARGIN - 1
    for page, x, y, w, _s, text in d.runs:
        assert edge <= x and x + w <= size[0] - edge, (page, text, x, w)
        assert edge - 18 <= y <= size[1] - edge + 8, (page, text, y)


@pytest.mark.parametrize("paper,size", [("a4", (595.28, 841.89)), ("letter", (612.0, 792.0))])
@pytest.mark.parametrize("date,site,zone", [("2027-08-02", LUXOR, "Africa/Cairo"), ("2025-03-14", NEW_YORK, "America/New_York")])
def test_every_step_and_warning_of_the_plan_is_on_the_page(tmp_path, capsys, drawn, paper, size, date, site, zone):
    ev, plan = shoot(capsys, tmp_path, "--paper", paper, "--clock-offset", "+1m12s", date=date, site=site, zone=zone)
    pdf = tmp_path / "shoot.pdf"
    assert ev[-1]["outputs"]["print"] == str(pdf)
    assert size_of(pdf) == pytest.approx(size, abs=0.1)
    text = drawn.text()
    assert plan["steps"] and plan["facts"]
    for s in plan["steps"]:
        assert s["time"] in text and s["camera"] in text, s
        if s["note"]:
            assert squeeze(s["note"]) in text, s
    # a step that only does the one before again gives its time alone; every different one is written out
    kinds = {re.sub(r"\d+", "#", s["action"]) for s in plan["steps"]}
    for kind in kinds:
        assert any(squeeze(s["action"])[1:] in text for s in plan["steps"] if re.sub(r"\d+", "#", s["action"]) == kind), kind
    for w in plan["warnings"]:
        assert squeeze(w) in text, w
    for f in plan["facts"]:
        assert squeeze(f)[1:] in text, f
    inside(drawn, size)
    # the type never shrinks, on however many pages: 8 is the foot's and 9 the smallest in the table
    assert drawn.pages() >= 2 and min(r[4] for r in drawn.runs) >= 8
    foot = printable.SAFETY["total"] if plan["kind"] == "solar" else "No filter is needed for a lunar eclipse."
    assert sum(r[-1] == foot for r in drawn.runs) == drawn.pages(), "the safety line is on every page"
    assert drawn.colours <= {(0, 0, 0), (1, 1, 1)}, "black and white only"


def test_the_filter_is_in_words(tmp_path, capsys, drawn):
    _ev, plan = shoot(capsys, tmp_path)
    assert {s["filter"] for s in plan["steps"]} >= {"on", "OFF"}
    text = drawn.text()
    assert "Filter on" in text and "FILTER OFF" in text


def test_each_tick_square_is_a_step(tmp_path, capsys, monkeypatch):
    from reportlab.pdfgen import canvas
    squares = []
    real = canvas.Canvas.rect
    monkeypatch.setattr(canvas.Canvas, "rect", lambda self, x, y, w, h, *a, **k: (squares.append(1) if w == h == 9 else None,
                                                                                 real(self, x, y, w, h, *a, **k))[1])
    _ev, plan = shoot(capsys, tmp_path)
    assert len(squares) == len(plan["steps"])


def test_the_coordinates_only_when_asked_for(tmp_path, capsys, drawn):
    shoot(capsys, tmp_path / "a")
    assert not re.search(r"25\.69|32\.64", drawn.text())
    assert not re.search(rb"25\.69|32\.64", (tmp_path / "a" / "shoot.pdf").read_bytes())
    drawn.runs.clear()
    shoot(capsys, tmp_path / "b", "--with-coordinates")
    assert "25.6900, 32.6400" in drawn.text()


def target(capsys, out, *more, name="M 42", start="2027-01-10"):
    ev = run(capsys, "plan", "--target", name, "--start", start, "--days", "4", "--site", "51.48,0", "--set",
             "plan.check_planets=false", "--out", str(out), *more)
    return next(iter(ev[-1]["outputs"]["plans"].values())), json.loads((out / "plan.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("paper,size", [("a4", (595.28, 841.89)), ("letter", (612.0, 792.0))])
def test_a_targets_best_night_on_one_page(tmp_path, capsys, drawn, paper, size):
    outputs, plan = target(capsys, tmp_path, "--paper", paper)
    assert size_of(Path(outputs["print"])) == pytest.approx(size, abs=0.1)
    text = drawn.text()
    assert drawn.pages() == 1
    assert plan["best"][0] in text and "Shoot from" in text and "15 or more flats" in text
    assert "51.48" not in text
    inside(drawn, size)
    grey = drawn.colours - {(0, 0, 0), (1, 1, 1)}
    assert all(r == g == b and r > 0.8 for r, g, b in grey), "only twilight's light grey besides black and white"


def test_the_moon_needs_no_calibration_list(tmp_path, capsys, drawn):
    target(capsys, tmp_path, name="moon", start="2027-01-14")
    assert "Calibration frames" not in drawn.text()


def test_nothing_to_print_when_the_target_never_rises(tmp_path, capsys):
    ev = cli.main(["plan", "--target", "80.9,-69.8", "--start", "2027-01-10", "--days", "2", "--site", "51.48,0", "--set",
                   "plan.check_planets=false", "--out", str(tmp_path)])
    capsys.readouterr()
    assert ev in (0, 1) and not (tmp_path / "plan.pdf").exists()


def test_letters_the_font_lacks_are_spelled():
    plain, _bold = printable._font_pair("Vera.ttf", "VeraBd.ttf")
    assert printable.spelled("C\u00e1diz, Troms\u00f8", plain) == "C\u00e1diz, Troms\u00f8"
    assert printable.spelled("\u03b1 Ori, \u1e2aa", plain) == "alpha Ori, Ha"
    assert printable.spelled("\u6771", plain) == "?"
    found = printable.fonts_for("\u6771 \u03b1")
    assert found == printable._font_pair("Vera.ttf", "VeraBd.ttf") or printable._has(found[0], "\u6771 \u03b1")


def test_without_the_library_the_plan_still_stands(tmp_path, capsys, monkeypatch):
    for name in [m for m in sys.modules if m.split(".")[0] == "reportlab"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "reportlab", None)
    ev, _plan = shoot(capsys, tmp_path)
    assert not (tmp_path / "shoot.pdf").exists() and "print" not in ev[-1]["outputs"]
    assert any("no reportlab" in str(e.get("message")) for e in ev)


def test_an_annular_eclipse_never_says_filter_off(tmp_path, capsys, drawn):
    shoot(capsys, tmp_path, date="2027-02-06", site="-38.0,-57.55", zone="America/Argentina/Buenos_Aires")
    text = drawn.text()
    assert "The ring begins" in text and "FILTER OFF" not in text and printable.SAFETY["solar"] in text


def test_the_paper_is_checked():
    from astroplan.config import check, load_config
    cfg = load_config(None)
    cfg["print"]["paper"] = "a5"
    with pytest.raises(ValueError, match="print.paper"):
        check(cfg)


def test_the_same_plan_gives_the_same_file(tmp_path):
    day = dt.date(2027, 8, 2)
    plan = SH.make_plan(day, {"lat": 25.69, "lon": 32.64, "h": 80.0}, 8.0, 100.0, "Lens", OPT, dt.timezone.utc, 0.0, True, None, None)
    a, b = (printable.eclipse_pdf(tmp_path / f, plan, dt.timezone.utc, day, {}) for f in ("a.pdf", "b.pdf"))
    assert Path(a).read_bytes() == Path(b).read_bytes()
