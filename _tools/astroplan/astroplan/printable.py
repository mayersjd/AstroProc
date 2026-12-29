"""A plan on paper: shoot.pdf for an eclipse and plan.pdf for a target, to take outdoors (#1299).

Everything is black on white, for a printer without colour and for a red torch, under which red ink disappears. What
the filter is doing is said in words, and FILTER OFF is white on black. The type never shrinks: a long plan goes on to
the next page, with the table's head and the safety line on every page.

The coordinates are left out unless asked for (print.coordinates), because people pass these pages on. The files are
written with ReportLab, in the font that comes with it (Bitstream Vera), so they look the same on every system. A name
with letters which that font lacks is set in a system font that has them.
"""
from __future__ import annotations

import datetime as dt
import functools
import math
import re
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

from . import sky
from . import targets as T

PAPERS = ("a4", "letter")
MARGIN = 40.0                               # points: about 14 mm, more than any printer needs
CONTACTS = {"C1": "The partial eclipse begins", "C2": "begins", "max": "Greatest eclipse", "C3": "ends",
            "C4": "The partial eclipse ends", "P1": "The outer shadow's first touch", "U1": "The partial eclipse begins",
            "U2": "Totality begins", "U3": "Totality ends", "U4": "The partial eclipse ends",
            "P4": "The outer shadow's last touch"}
FILTER_WORDS = {"on": "Filter on", "OFF": "FILTER OFF", "-": ""}
SAFETY = {"total": "Never look at the Sun, or through the camera at it, without a solar filter, except in totality.",
          "solar": "Never look at the Sun, or through the camera at it, without a solar filter, at any moment of this eclipse.",
          "sun": "Never look at the Sun, or through the camera at it, without a solar filter."}


# ============================================================================ the fonts
def _system_fonts() -> list[tuple[str, str]]:
    """Pairs of plain and bold fonts that most systems have, for letters the usual font lacks."""
    return [("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"), ("arial.ttf", "arialbd.ttf"), ("Arial.ttf", "Arial Bold.ttf"),
            ("Arial Unicode.ttf", "Arial Unicode.ttf"), ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf")]


@functools.lru_cache(maxsize=8)
def _font_pair(plain: str, bold: str) -> tuple[str, str] | None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    names = []
    for file in (plain, bold):
        name = "plan-" + Path(file).stem.replace(" ", "")
        try:
            pdfmetrics.registerFont(TTFont(name, file))
        except (TTFError, OSError):
            return None
        names.append(name)
    return names[0], names[1]


def _has(font: str, text: str) -> bool:
    from reportlab.pdfbase import pdfmetrics
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    return all(ord(c) in glyphs or c.isspace() for c in text)


def fonts_for(text: str) -> tuple[str, str]:
    """The plain and the bold font for a page with this text."""
    usual = _font_pair("Vera.ttf", "VeraBd.ttf")
    if _has(usual[0], text):
        return usual
    for pair in _system_fonts():
        got = _font_pair(*pair)
        if got and _has(got[0], text) and _has(got[1], text):
            return got
    return usual


def spelled(text: str, font: str) -> str:
    """The text with letters that the font lacks spelled another way: "\u03b1 Ori" as "alpha Ori", "\u1e2a" as "H"."""
    out = []
    for c in text:
        if _has(font, c):
            out.append(c)
            continue
        plain = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        name = unicodedata.name(c, "")
        if plain and _has(font, plain):
            out.append(plain)
        elif name.startswith("GREEK SMALL LETTER "):
            out.append(name.split()[3].lower())
        else:
            out.append("?")
    return "".join(out)


# ============================================================================ the page
class Page:
    """What a plan's page is made of. Text goes in with the methods; `save` lays it out and writes the PDF."""

    def __init__(self, file: Path, paper: str, title: str, foot: str, words: str):
        from reportlab.lib.pagesizes import A4, letter
        self.file, self.title, self.foot = file, title, foot
        self.size = {"a4": A4, "letter": letter}[paper]
        self.plain, self.bold = fonts_for(words + title + foot)
        self.width = self.size[0] - 2 * MARGIN
        self.story: list = []

    def tall(self, points: float) -> float:
        """A drawing's height: on US Letter, which is shorter than A4, a little less, so a night still fits on one page."""
        return points * (0.8 if self.size[1] < 800 else 1.0)

    def style(self, size: float, bold: bool = False, **kw):
        from reportlab.lib.styles import ParagraphStyle
        return ParagraphStyle(f"s{size}{bold}", fontName=self.bold if bold else self.plain, fontSize=size,
                              leading=size * 1.3, **kw)

    def words(self, text: str, size: float = 9.5, bold: bool = False, **kw):
        from reportlab.platypus import Paragraph
        return Paragraph(escape(spelled(str(text), self.bold if bold else self.plain)), self.style(size, bold, **kw))

    def add(self, text: str, size: float = 9.5, bold: bool = False, **kw) -> None:
        self.story.append(self.words(text, size, bold, **kw))

    def heading(self, text: str) -> None:
        self.add(text, 11.5, True, spaceBefore=9, spaceAfter=3, keepWithNext=1)

    def bullets(self, lines: list[str]) -> None:
        from reportlab.platypus import Paragraph
        self.story += [Paragraph(escape(spelled(ln, self.plain)), self.style(9.5, leftIndent=12, spaceAfter=1.5),
                                 bulletText="\u2022") for ln in lines]

    def boxed(self, head: str, lines: list[str]) -> None:
        """A frame of heavy lines: what has to be read first."""
        self.table([[[self.words(head, 10.5, True), *(self.words(f"\u2022 {ln}", leftIndent=9, firstLineIndent=-9) for ln in lines)]]],
                   [self.width], [("BOX", (0, 0), (-1, -1), 1.6, "black"), ("TOPPADDING", (0, 0), (-1, -1), 5),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])

    def table(self, rows: list, widths: list[float], more: list | None = None, head: int = 0, split: bool = True) -> None:
        from reportlab.lib import colors
        from reportlab.platypus import LongTable, Spacer, TableStyle
        look = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if head:
            look.append(("LINEBELOW", (0, head - 1), (-1, head - 1), 1.2, "black"))
        fix = [(*c[:-1], getattr(colors, c[-1])) if isinstance(c[-1], str) and hasattr(colors, c[-1]) else c for c in more or []]
        self.story += [Spacer(1, 4), LongTable(rows, colWidths=widths, repeatRows=head, style=TableStyle(look + fix),
                                               splitInRow=1 if split else 0)]

    def save(self) -> str:
        from reportlab.platypus import SimpleDocTemplate
        doc = SimpleDocTemplate(str(self.file), pagesize=self.size, leftMargin=MARGIN, rightMargin=MARGIN,
                                topMargin=MARGIN + 4, bottomMargin=MARGIN + 16, title=self.title, author="AstroProc",
                                invariant=1)

        def frame(canvas, d) -> None:
            canvas.saveState()
            canvas.setFont(self.plain, 8)
            y = MARGIN - 8
            canvas.line(MARGIN, y + 12, self.size[0] - MARGIN, y + 12)
            canvas.drawString(MARGIN, y, spelled(self.foot, self.plain))
            canvas.drawRightString(self.size[0] - MARGIN, y, f"Page {d.page}")
            if d.page > 1:
                canvas.drawString(MARGIN, self.size[1] - MARGIN + 6, spelled(self.title, self.plain))
            canvas.restoreState()
        doc.build(self.story, onFirstPage=frame, onLaterPages=frame)
        return str(self.file)


def _ticks(p: Page, times: list[str], width: float, size: float = 9.5):
    """Many times in rows, each with a square to tick."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Flowable
    cell = max(stringWidth(t, p.plain, size) for t in times) + 24
    across = max(1, int(width // cell))
    line = size * 1.55

    class Times(Flowable):
        def __init__(self, items):
            super().__init__()
            self.items = items

        def wrap(self, _w, _h):
            return width, line * -(-len(self.items) // across)

        def split(self, _w, h):
            n = int(h // line) * across
            return [Times(self.items[:n]), Times(self.items[n:])] if 0 < n < len(self.items) else []

        def draw(self):
            top = line * -(-len(self.items) // across)
            self.canv.setFont(p.plain, size)
            for k, t in enumerate(self.items):
                x, y = (k % across) * cell, top - line * (k // across + 1) + 4
                self.canv.rect(x + 1, y - 1, 9, 9)
                self.canv.drawString(x + 14, y, t)
    return Times(times)


def _tick(side: float = 9.0):
    """The empty square beside a step."""
    from reportlab.platypus import Flowable

    class Square(Flowable):
        def wrap(self, _w, _h):
            return side + 2, side + 2

        def draw(self):
            self.canv.setLineWidth(1)
            self.canv.rect(1, 0, side, side)
    return Square()


def where(site: dict, coordinates: bool, lat: str = "latitude", lon: str = "longitude") -> str:
    """The site for a page: its name, with the coordinates only when asked for."""
    name = str(site.get("name") or "").strip()
    at = f"{float(site[lat]):.4f}, {float(site[lon]):.4f}" if coordinates else ""
    return " at ".join(x for x in (name, at) if x)


# ============================================================================ an eclipse
def eclipse_pdf(file: Path, plan, tzi, day: dt.date, options: dict, site_name: str = "") -> str:
    """shoot.pdf: `plan` is shoot.make_plan's."""
    from .shoot import rows, to_local
    title = f"{plan.eclipse_type.capitalize()} {plan.kind} eclipse of {day.isoformat()}"
    solar = plan.kind == "solar"
    foot = SAFETY["total" if plan.eclipse_type == "total" else "solar"] if solar else "No filter is needed for a lunar eclipse."
    place = where(dict(plan.site, name=site_name), bool(options.get("coordinates")), "lat", "lon")
    table = rows(plan, tzi)
    p = Page(file, options.get("paper", "a4"), title, foot,
             " ".join([place, plan.setup, *plan.facts, *plan.warnings, *(f"{r['action']} {r['note']} {r['exposures']}" for r in table)]))
    p.add(title, 17, True, spaceAfter=3)
    tzname = to_local(plan.steps[0].t, tzi).tzname()
    p.add((f"{place}. " if place else "") + f"{plan.setup} at f/{plan.f_ratio:.1f}, ISO {plan.iso:g}. Times are {tzname}.", 10,
          spaceAfter=4)
    _contacts(p, plan, tzi, tzname)
    if plan.warnings:
        p.boxed("Read this first", plan.warnings)
    p.heading("What to do")
    _steps(p, plan, table)
    p.heading("Good to know")
    p.bullets([f[:1].upper() + f[1:] for f in plan.facts])
    p.bullets(["The exposures are starting points from F. Espenak's guides. Haze and a low Sun or Moon need longer ones."])
    return p.save()


def _contacts(p: Page, plan, tzi, tzname: str) -> None:
    from .shoot import to_local
    off = dt.timedelta(seconds=plan.clock_offset_s)
    what = "The ring " if plan.eclipse_type == "annular" else "Totality "
    out = []
    for k, t in plan.contacts.items():
        words = CONTACTS.get(k, k)
        words = what + words if words in ("begins", "ends") else words
        line = [p.words(k if k != "max" else "", 11), p.words(words, 12.5), p.words(f"{to_local(t, tzi):%H:%M:%S}", 15, True)]
        if plan.clock_offset_s:
            line.append(p.words(f"camera {to_local(t + off, tzi):%H:%M:%S}", 11))
        out.append(line)
    cam = 125.0 if plan.clock_offset_s else 0.0
    p.table(out, [32, p.width - 32 - 100 - cam, 100] + ([cam] if cam else []), [("LINEBELOW", (0, 0), (-1, -1), 0.4, "black")])


def _steps(p: Page, plan, table: list[dict]) -> None:
    """The schedule: a square to tick, the time, what to do, the filter in words, and the exposures."""
    solar, cam = plan.kind == "solar", bool(plan.clock_offset_s)
    heads = ["", "Time", *(["Camera"] if cam else []), "Do this", *(["Filter"] if solar else []), "Exposures"]
    widths = [18.0, 62.0, *([58.0] if cam else []), 0.0, *([72.0] if solar else []), 178.0]
    widths[heads.index("Do this")] = p.width - sum(widths)
    out = [[p.words(h, 9, True) for h in heads]]
    marks = [("LINEBELOW", (0, 1), (-1, -1), 0.4, "black")]
    before = last = None                                   # the exposures of the step above, and what it does
    again: list[str] = []                                  # the times of steps like the one above

    def folded() -> None:
        """The steps that only do the last one again: their times, on one row."""
        if again:
            marks.append(("SPAN", (1, len(out)), (-1, len(out))))
            out.append(_same_again(p, last[1] if solar else None, cam, again[:], sum(widths[1:]) - 8, len(heads)))
            again.clear()
    for r, s in zip(table, plan.steps, strict=True):
        now = [(e.label, e.shown, e.note) for e in s.exposures]
        same = (re.sub(r"\d+", "#", s.action), s.filter, s.note, now)
        if now and same == last:
            again.append(r["time"] + (f" ({r['camera']})" if cam else ""))
            before = now
            continue
        folded()
        last = same
        if solar and s.filter == "OFF":
            col = heads.index("Filter")
            marks.append(("BACKGROUND", (col, len(out)), (col, len(out)), "black"))
        out.append(_step(p, r, s, solar, cam, now, now == before))
        before = now
    folded()
    p.table(out, widths, marks, head=1, split=False)


def _same_again(p: Page, filt: str | None, cam: bool, times: list[str], width: float, columns: int) -> list:
    """The row that stands for steps which do the one above it again."""
    words = f", {FILTER_WORDS[filt].lower()}," if filt is not None else ""
    clock = " (the camera's clock in brackets)" if cam else ""
    return ["", [p.words(f"The same again{words} at these {len(times)} times{clock}:", 9), _ticks(p, times, width)],
            *[""] * (columns - 2)]


def _step(p: Page, r: dict, s, solar: bool, cam: bool, shots: list[tuple], unchanged: bool) -> list:
    """One step's row; `unchanged` when its exposures are those of the step above."""
    height = "" if r["alt_deg"] is None else f" ({'Sun' if solar else 'Moon'} {r['alt_deg']:.0f}\u00b0 up)"
    act = [p.words(s.action[:1].upper() + s.action[1:] + height, 9.5)] + ([p.words(s.note, 9)] if s.note else [])
    row = [_tick(), p.words(r["time"], 9.5, True), *([p.words(r["camera"], 9.5)] if cam else []), act]
    if solar:
        row.append(p.words(FILTER_WORDS.get(s.filter, ""), 9, True, **({"textColor": "white"} if s.filter == "OFF" else {})))
    if shots and unchanged:
        return [*row, [p.words("The same as before", 9)]]
    return [*row, [p.words(f"{lab}: {t}" + (f" ({n})" if n else ""), 9) for lab, t, n in shots]]


# ============================================================================ a target
CALIBRATION = {
    "stack": ["15 or more darks: the same exposure and ISO or gain as the lights, at about the same temperature, with "
              "the optics covered.",
              "15 or more flats, before you move the camera, the focus or a filter, at about 45 % of the camera's range.",
              "15 or more bias frames: the shortest exposure, with the optics covered."],
    "video": ["Flats help against dust: a short video of an evenly lit surface, before you move the camera or the focus."],
}


def target_pdf(file: Path, title: str, tgt: T.Target, nights: list[dict], ranking: list[dict], best_lines, options: dict,
               site: dict, ps: dict, tzi) -> str:
    """plan.pdf: the best night on paper. `best_lines(i, night)` gives plan.txt's lines for a night."""
    n = nights[0]
    s = ranking[0]["setup"]
    others = [x["date"] for x in nights[1:]]
    lines = [ln.strip().removeprefix("- ") for ln in best_lines(1, n)[1:] if ln.strip()]
    place = where(site, bool(options.get("coordinates")))
    kind = f"{tgt.kind}{', ' + tgt.type if tgt.type else ''}"
    p = Page(file, options.get("paper", "a4"), f"{title}, night of {n['date']}",
             SAFETY["sun"] if tgt.kind == T.SUN else "Planned with AstroProc.", " ".join([title, kind, place, s.describe(), *lines]))
    p.add(title, 17, True, spaceAfter=2)
    p.add(f"{kind[:1].upper() + kind[1:]}. The night of {n['date']}" + (f", {place}" if place else "")
          + f". Times are {n['best'].astimezone(tzi).tzname()}.", 10, spaceAfter=3)
    clock = lambda t: f"{t.astimezone(tzi):%H:%M}" if t else "-"      # noqa: E731
    p.table([[p.words("Shoot from", 11), p.words(f"{clock(n['obs_from'])} to {clock(n['obs_to'])}", 15, True),
              p.words("Highest", 11), p.words(f"{clock(n['best'])}, {n['alt']:.0f}\u00b0 {sky.compass(n['az'])}", 15, True)]],
            [70, p.width / 2 - 70, 58, p.width / 2 - 58], [("BOX", (0, 0), (-1, -1), 1.2, "black"),
                                                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])
    p.story.append(_height_chart(p, n, ps, tzi, tgt))
    p.heading("The night")
    p.bullets([ln[:1].upper() + ln[1:] for ln in lines])
    if others:
        p.bullets([f"The next best nights: {', '.join(others)}."])
    p.heading("Gear")
    p.bullets([s.describe(), f"It fits {ranking[0]['score'] * 100:.0f} %: {ranking[0]['why']}."])
    cal = None if tgt.kind == T.MOON else CALIBRATION["video" if tgt.kind in (T.PLANET, T.SUN) else "stack"]
    if cal:
        p.heading("Calibration frames")
        p.table([[_tick(), p.words(ln)] for ln in cal], [18, p.width - 18])
    p.heading("The field")
    p.story.append(_field(p, n, s, tgt))
    return p.save()


def _field(p: Page, n: dict, s, tgt: T.Target):
    """The setup's field round the target, with the target's size and the bright stars and planets in it: north up, east
    left, in black lines."""
    from reportlab.lib.colors import black, white
    from reportlab.platypus import Flowable

    from .charts import _projector
    from .gear import _extent_deg
    height, width = p.tall(150.0), p.width
    maj, small = _extent_deg(tgt, n)
    fw, fh = s.field_deg
    reach = max(fh, (maj if math.isfinite(maj) else 0.0)) * 0.62             # degrees from the middle to the top
    k = height / 2 / math.tan(math.radians(reach))
    P = _projector(math.radians(n["ra"]), math.radians(n["dec"]), k, 0)
    pa = math.radians(tgt.pa_deg if math.isfinite(tgt.pa_deg) else 0.0)
    half = lambda deg: k * math.tan(math.radians(deg / 2))                    # noqa: E731
    known = math.isfinite(maj) and maj > 0

    class Field(Flowable):
        def wrap(self, _w, _h):
            return width, height + 14

        def draw(self):
            c = self.canv
            c.translate(width / 2, height / 2 + 14)
            c.setLineWidth(1.6)
            c.rect(-half(fw), -half(fh), half(fw) * 2, half(fh) * 2)
            c.setLineWidth(0.9)
            if known:
                c.saveState()
                c.rotate(math.degrees(pa))                                    # from north (up) through east (left)
                c.ellipse(-half(small), -half(maj), half(small), half(maj))
                c.restoreState()
            c.line(-5, 0, 5, 0)
            c.line(0, -5, 0, 5)
            c.setFont(p.plain, 7.5)
            for x in n["neighbours"]:
                at = P(x["ra"], x["dec"])
                if at and abs(at[0]) < width / 2 - 60 and abs(at[1]) < height / 2 - 6:
                    c.setFillColor(black if x["kind"] == "star" else white)
                    c.circle(at[0], -at[1], 2.4 if x["kind"] == "star" else 4, fill=1)
                    c.setFillColor(black)
                    c.drawString(at[0] + 6, -at[1] - 2.5, spelled(x["name"], p.plain))
            c.setFillColor(black)
            c.drawCentredString(0, -height / 2 - 12, f"{fw:.2f}\u00b0 x {fh:.2f}\u00b0, north up and east left"
                                + (f"; the target is {maj * 60:.0f}' across" if known and maj >= 1 / 60 else ""))
    return Field()


def _height_chart(p: Page, n: dict, ps: dict, tzi, tgt: T.Target):
    """The target's height through the night, in black lines; the time to shoot is the thick part."""
    from reportlab.lib.colors import Color, black, white
    from reportlab.platypus import Flowable
    rows = [x for x in n["samples"] if (x["alt"] > 0 if tgt.kind == T.SUN else x["sun"] < 0)] or n["samples"]
    plain, w, h = p.plain, p.width, p.tall(135.0)

    class Chart(Flowable):
        def wrap(self, _w, _h):
            return w, h + 20

        def draw(self):
            c = self.canv
            left, base, top = 28.0, 14.0, h
            t0, t1 = rows[0]["t"], rows[-1]["t"]
            span = max((t1 - t0).total_seconds(), 1.0)
            x = lambda t: left + (w - left - 6) * (t - t0).total_seconds() / span            # noqa: E731
            y = lambda a: base + (top - base) * min(max(a, 0.0), 90.0) / 90.0                # noqa: E731
            for a, b in zip(rows, rows[1:], strict=False):                                  # twilight in light grey
                if a["sun"] > -18:
                    c.setFillColor(Color(0.86, 0.86, 0.86) if a["sun"] > -6 else Color(0.93, 0.93, 0.93))
                    c.rect(x(a["t"]), base, x(b["t"]) - x(a["t"]) + 0.3, top - base, stroke=0, fill=1)
            c.setFillColor(black)
            c.setFont(plain, 7.5)
            c.setLineWidth(0.3)
            for a in (0, 30, 60, 90):
                c.line(left, y(a), w - 6, y(a))
                c.drawRightString(left - 3, y(a) - 2.5, f"{a}\u00b0")
            t = t0.astimezone(tzi).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
            while t <= t1:
                c.line(x(t), base, x(t), base - 3)
                c.drawCentredString(x(t), base - 11, f"{t:%H:%M}")
                t += dt.timedelta(hours=1 if span < 12 * 3600 else 2)
            c.setDash(2, 2)
            c.line(left, y(float(ps["min_altitude_deg"])), w - 6, y(float(ps["min_altitude_deg"])))
            c.setDash()
            for a, b in zip(rows, rows[1:], strict=False):
                good = n["obs_from"] and n["obs_from"] <= a["t"] and b["t"] <= n["obs_to"]
                c.setLineWidth(3.0 if good else 0.9)
                if a["alt"] > 0 and b["alt"] > 0:
                    c.line(x(a["t"]), y(a["alt"]), x(b["t"]), y(b["alt"]))
            c.setLineWidth(0.8)
            c.setFillColor(white)
            c.circle(x(n["best"]), y(n["alt"]), 3.2, fill=1)
    return Chart()


def failed(error: Exception) -> str:
    """What to say when the page couldn't be written: the rest of the plan stands."""
    if isinstance(error, ModuleNotFoundError):
        return ("the page to print wasn't made: this copy's environment has no reportlab. Set up environment… (Tools menu) "
                "installs it")
    return f"the page to print wasn't made: {type(error).__name__}: {error}"
