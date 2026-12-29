"""An annotated chart of a plate-solved picture: what is where.

chart.jpg shows the finished picture (natural look) with
* a grid of right ascension and declination, labelled at the edges;
* the deep-sky objects in the field (skycat: NGC, IC, Messier ...), outlined at their
  catalogue size and orientation and labelled ("M 42 Great Orion Nebula"), and with them what
  fieldobjects adds: named stars, the nebulae of Sharpless, Barnard, Lynds and Abell, and the
  asteroids and comets that were passing;
* north and east arrows (east is counter-clockwise from north on an ordinary picture, clockwise
  on a mirrored one), a scale bar, and a caption with the centre, field size, image scale and
  the orientation.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import fieldobjects as _fieldobjects

RA_STEPS_MIN = [0.25, 0.5, 1, 2, 5, 10, 15, 20, 30, 60, 120, 180, 240]           # minutes of time
DEC_STEPS_ARCMIN = [0.5, 1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600, 900]


def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                    # Pillow older than 10.1
        return ImageFont.load_default()


def _step(span: float, steps: list[float], want: float = 5.0) -> float:
    return min(steps, key=lambda s: abs(span / s - want))


def fmt_ra(deg: float, sec: bool = False) -> str:
    t = (deg % 360) / 15.0
    h = int(t)
    m = (t - h) * 60
    if sec:
        s = (m - int(m)) * 60
        return f"{h:02d}h{int(m):02d}m{s:04.1f}s"
    return f"{h:02d}h{m:04.1f}m".replace(".0m", "m")


def fmt_dec(deg: float, sec: bool = False) -> str:
    sg = "-" if deg < 0 else "+"
    a = abs(deg)
    d = int(a)
    m = (a - d) * 60
    if sec:
        s = (m - int(m)) * 60
        return f"{sg}{d:02d}°{int(m):02d}'{s:04.1f}\""
    return f"{sg}{d:02d}°{round(m):02d}'"


def fmt_angle(arcmin: float) -> str:
    if arcmin >= 120:
        return f"{arcmin / 60:.1f}°"
    if arcmin >= 1:
        return f"{arcmin:.0f}'" if arcmin >= 10 else f"{arcmin:.1f}'"
    return f"{arcmin * 60:.0f}\""


def describe(wcs, shape: tuple[int, int]) -> dict:
    """Centre, field, scale and orientation of a solved picture (for reports and the caption)."""
    h, w = shape
    c = wcs.pix2world(np.array([[w / 2, h / 2]], float))[0]
    s = wcs.scale_arcsec
    north = wcs.north_deg([w / 2, h / 2])
    return {"ra_deg": float(c[0] % 360), "dec_deg": float(c[1]), "ra": fmt_ra(c[0], True), "dec": fmt_dec(c[1], True),
            "scale_arcsec_px": round(float(s), 4), "field_arcmin": [round(w * s / 60, 2), round(h * s / 60, 2)],
            "north_deg_ccw_from_up": round(float(north - 90), 1) % 360, "mirrored": bool(wcs.mirrored)}


def _segments(points: np.ndarray, w: int, h: int):
    """Runs of consecutive points inside the picture."""
    inside = (points[:, 0] >= 0) & (points[:, 0] < w) & (points[:, 1] >= 0) & (points[:, 1] < h) & \
        np.isfinite(points).all(axis=1)
    run = []
    for p, ok in zip(points, inside, strict=True):
        if ok:
            run.append((float(p[0]), float(p[1])))
        elif run:
            yield run
            run = []
    if run:
        yield run


def _grid(draw, wcs, w: int, h: int, font, colour=(110, 150, 200)) -> dict:
    corners = wcs.pix2world(np.array([[0, 0], [w, 0], [0, h], [w, h], [w / 2, 0], [w / 2, h], [0, h / 2],
                                      [w, h / 2], [w / 2, h / 2]], float))
    ra_c, dec_c = corners[8]
    dec_span = (corners[:, 1].max() - corners[:, 1].min()) * 60                      # arcmin
    ras = (corners[:, 0] - ra_c + 180) % 360 - 180
    ra_span = (ras.max() - ras.min()) * 4                                            # minutes of time
    near_pole = abs(dec_c) + dec_span / 120 > 88
    dstep = _step(max(dec_span, 1e-3), DEC_STEPS_ARCMIN) / 60
    rstep = _step(max(ra_span, 1e-3), RA_STEPS_MIN) / 4 if not near_pole else 30.0
    d_lo, d_hi = corners[:, 1].min() - dstep, corners[:, 1].max() + dstep
    r_lo, r_hi = ra_c + ras.min() - rstep, ra_c + ras.max() + rstep
    lines = 0
    # declination circles
    for d in np.arange(math.floor(d_lo / dstep) * dstep, d_hi + dstep / 2, dstep):
        if abs(d) > 90:
            continue
        rr = np.linspace(r_lo, r_hi, 240) if not near_pole else np.linspace(0, 360, 720)
        pts = wcs.world2pix(np.column_stack([rr % 360, np.full_like(rr, d)]))
        for seg in _segments(pts, w, h):
            if len(seg) > 1:
                draw.line(seg, fill=colour, width=1)
                lines += 1
                lx, ly = min(seg, key=lambda p: p[0])                   # label at the left edge
                if lx < 0.15 * w:
                    draw.text((lx + 4, ly - 16), fmt_dec(d), fill=colour, font=font, stroke_width=2,
                              stroke_fill=(0, 0, 0))
    # hour circles
    for r in np.arange(math.floor(r_lo / rstep) * rstep, r_hi + rstep / 2, rstep):
        dd = np.linspace(max(d_lo, -89.9), min(d_hi, 89.9), 240)
        pts = wcs.world2pix(np.column_stack([np.full_like(dd, r % 360), dd]))
        for seg in _segments(pts, w, h):
            if len(seg) > 1:
                draw.line(seg, fill=colour, width=1)
                lines += 1
                lx, ly = max(seg, key=lambda p: p[1])                   # label at the bottom edge
                if ly > 0.85 * h:
                    draw.text((lx + 4, ly - 20), fmt_ra(r), fill=colour, font=font, stroke_width=2,
                              stroke_fill=(0, 0, 0))
    return {"lines": lines, "ra_step_min": rstep * 4, "dec_step_arcmin": dstep * 60}


def _ellipse(cx, cy, a, b, ang_deg, n=72):
    t = np.linspace(0, 2 * math.pi, n)
    th = math.radians(ang_deg)
    x = a * np.cos(t)
    y = b * np.sin(t)
    # angle is counter-clockwise from +x on the picture (y down)
    return list(zip(cx + x * math.cos(th) + y * math.sin(th), cy - x * math.sin(th) + y * math.cos(th), strict=True))


def _arrow(draw, x0, y0, ang_deg, length, colour, label, font):
    th = math.radians(ang_deg)
    x1, y1 = x0 + length * math.cos(th), y0 - length * math.sin(th)
    draw.line([(x0, y0), (x1, y1)], fill=colour, width=3)
    for da in (150, -150):
        t2 = th + math.radians(da)
        draw.line([(x1, y1), (x1 + 0.25 * length * math.cos(t2), y1 - 0.25 * length * math.sin(t2))],
                  fill=colour, width=3)
    lx, ly = x0 + (length + 14) * math.cos(th), y0 - (length + 14) * math.sin(th)
    draw.text((lx, ly), label, fill=colour, font=font, anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))


def _object_colour(obj) -> tuple[int, int, int]:
    """A catalogue object's outline colour: Messier gold, nebulae green, dark nebulae sand, galaxies violet,
    asteroids and comets orange, named stars white, others blue."""
    if obj.messier:
        return (255, 210, 90)
    if obj.type in ("Ast", "Com"):
        return (255, 150, 80)
    if obj.type == "*":
        return (240, 240, 240)
    if getattr(obj, "source", "") and obj.type == "DrkN":
        return (215, 185, 140)
    if obj.type in ("HII", "EmN", "Neb", "RfN", "Cl+N", "SNR", "PN", "DrkN"):
        return (150, 230, 150)
    return (220, 170, 255) if obj.type.startswith("G") else (160, 210, 255)


def _outline(draw, o: dict, w: int, h: int, fs: int, col) -> list[tuple[float, float]]:
    """The object's mark, and where its label may go, best place first. A star gets a small ring, an asteroid
    or comet a cross with an open middle, the rest their catalogue ellipse; an object larger than the picture
    gets none."""
    x, y, kind = o["x"], o["y"], o["obj"].type
    if kind in ("Ast", "Com"):
        r = 0.9 * fs
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            draw.line([(x + 0.5 * r * dx, y + 0.5 * r * dy), (x + 1.5 * r * dx, y + 1.5 * r * dy)], fill=col, width=2)
        a = b = r
    elif kind == "*":
        a = b = 0.7 * fs
        draw.ellipse([x - a, y - a, x + a, y + a], outline=col, width=1)
    else:
        a = max(o["maj_px"] / 2, 7.0)
        b = max(o["min_px"] / 2, 7.0) if o["min_px"] > 0 else a
        if max(a, b) > 0.6 * max(w, h):
            return [(x + 10, y - fs - 4), (x + 10, y + 4)]
        pts = _ellipse(x, y, a, b, o["angle_deg"])
        draw.line(pts + [pts[0]], fill=col, width=2)
    # beside the outline's top-right, else at its other corners, else inside it
    return [(x + 0.72 * a + 4, y - 0.72 * b - fs - 2), (x + 0.72 * a + 4, y + 0.72 * b + 2),
            (x - 0.72 * a - 4, y - 0.72 * b - fs - 2), (x - 0.72 * a - 4, y + 0.72 * b + 2), (x + 6, y - fs - 4)]


def _plain(text: str) -> str:
    """A label in letters that the chart's font has: accents taken off."""
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return "".join(c if ord(c) < 256 else {"\u2019": "'", "\u02bb": "'"}.get(c, "?") for c in t)


def _draw_object(draw, o: dict, w: int, h: int, fs: int, font, taken: list) -> None:
    """One object on the chart: its mark and its label (an object larger than the picture says that it fills
    the field). taken: the boxes of the labels so far, which this one keeps clear of where it can."""
    col = _object_colour(o["obj"])
    label = _plain(o["obj"].label)
    if max(o["maj_px"], o["min_px"]) / 2 > 0.6 * max(w, h):
        label += " (fills the field)"
    places = _outline(draw, o, w, h, fs, col)
    tw = draw.textlength(label, font=font)
    best = None
    for i, (tx, ty) in enumerate(places):
        tx = tx - tw if i in (2, 3) else tx
        if not (0 <= tx and tx + tw <= w and 0 <= ty <= h - fs):
            continue
        box = (tx, ty, tx + tw, ty + 1.2 * fs)
        if best is None:
            best = box
        if not any(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3] for t in taken):
            best = box
            break
    if best is None:
        tx = min(max(o["x"] + 6, 4), max(4, w - tw - 4))
        ty = min(max(o["y"] - fs - 4, 4), h - fs - 4)
        best = (tx, ty, tx + tw, ty + 1.2 * fs)
    taken.append(best)
    draw.text(best[:2], label, fill=col, font=font, stroke_width=2, stroke_fill=(0, 0, 0))


def draw_objects(draw, objs: list[dict], w: int, h: int, fs: int, font) -> None:
    """Every object of fieldobjects.in_field on a picture of w x h pixels, their labels kept apart where possible."""
    taken: list = []
    for o in objs:
        _draw_object(draw, o, w, h, fs, font, taken)


def draw_chart(img01: np.ndarray, wcs, path: Path, title: str = "", max_width: int = 2400,
               max_labels: int = 40, quality: int = 92, extra=(), note: str = "") -> dict:
    """Write chart.jpg. img01: the picture (H, W, 3) in 0..1, in the pixels of wcs. extra: more objects than
    skycat's (fieldobjects.gather); note: a line under the caption."""
    from PIL import Image, ImageDraw
    h0, w0 = img01.shape[:2]
    f = min(1.0, max_width / w0)
    im = Image.fromarray((np.clip(img01, 0, 1) * 255 + 0.5).astype(np.uint8))
    if f < 1.0:
        im = im.resize((max(1, round(w0 * f)), max(1, round(h0 * f))), Image.LANCZOS)
    w, h = im.size
    sw = wcs.scaled(w / w0, 0.5 * w / w0 - 0.5)
    draw = ImageDraw.Draw(im)
    fs = max(13, w // 110)
    font, small, big = _font(fs), _font(max(11, int(fs * 0.85))), _font(int(fs * 1.35))

    grid = _grid(draw, sw, w, h, small)

    objs = _fieldobjects.in_field(sw, (h, w), list(extra), max_labels)
    draw_objects(draw, objs, w, h, fs, font)

    # compass, bottom right
    cx, cy = w - 5 * fs, h - 5 * fs
    north = sw.north_deg([cx, cy])
    east = sw.east_deg([cx, cy])
    _arrow(draw, cx, cy, north, 3 * fs, (255, 255, 255), "N", font)
    _arrow(draw, cx, cy, east, 2 * fs, (200, 200, 200), "E", font)

    # scale bar, bottom left
    s_arcmin = sw.scale_arcsec / 60
    nice = min([0.25, 0.5, 1, 2, 5, 10, 15, 20, 30, 60, 120, 300], key=lambda v: abs(v / s_arcmin - 0.15 * w))
    bl = nice / s_arcmin
    x0, y0 = 2 * fs, h - 3 * fs
    draw.line([(x0, y0), (x0 + bl, y0)], fill=(255, 255, 255), width=3)
    for xx in (x0, x0 + bl):
        draw.line([(xx, y0 - 6), (xx, y0 + 6)], fill=(255, 255, 255), width=3)
    draw.text((x0 + bl / 2, y0 - fs), fmt_angle(nice), fill=(255, 255, 255), font=font, anchor="mm",
              stroke_width=2, stroke_fill=(0, 0, 0))

    info = describe(wcs, (h0, w0))
    caption = (f"centre RA {info['ra']}  Dec {info['dec']}   field {fmt_angle(info['field_arcmin'][0])} x "
               f"{fmt_angle(info['field_arcmin'][1])}   {info['scale_arcsec_px']:.2f}\"/px   north "
               f"{round(info['north_deg_ccw_from_up']) % 360}° from up" + ("   mirrored" if info["mirrored"] else ""))
    y = fs
    if title:
        draw.text((2 * fs, y), title, fill=(255, 255, 255), font=big, stroke_width=3, stroke_fill=(0, 0, 0))
        y += int(fs * 1.9)
    draw.text((2 * fs, y), caption, fill=(230, 230, 230), font=small, stroke_width=2, stroke_fill=(0, 0, 0))
    if note:
        draw.text((2 * fs, y + int(fs * 1.3)), note, fill=(230, 230, 230), font=small, stroke_width=2, stroke_fill=(0, 0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, quality=quality)
    return {"path": str(path), "objects": [_fieldobjects.record(o, w0 / w) for o in objs],
            "grid": grid, **info}


WCS_KEYS = ("CTYPE1", "CTYPE2", "CUNIT1", "CUNIT2", "CRVAL1", "CRVAL2", "CRPIX1", "CRPIX2", "CD1_1", "CD1_2",
            "CD2_1", "CD2_2", "CDELT1", "CDELT2", "CROTA1", "CROTA2", "PC1_1", "PC1_2", "PC2_1", "PC2_2",
            "EQUINOX", "RADESYS",       # what a file's old sky coordinates may be written with
            *(f"{k}_ORDER" for k in ("A", "B", "AP", "BP")),
            *(f"{k}_{i}_{j}" for k in ("A", "B", "AP", "BP") for i in range(6) for j in range(6 - i)))


def sky_record(wcs, shape, how: str) -> dict:
    """A solution as a report keeps it: the WCS (as_dict, in the picture's own pixels), the field's centre,
    the image scale and how it was found."""
    h, w = shape[:2]
    ra, dec = wcs.pix2world([(w - 1) / 2, (h - 1) / 2])[0]
    return {"wcs": wcs.as_dict(), "centre_ra_deg": round(float(ra), 6), "centre_dec_deg": round(float(dec), 6),
            "scale_arcsec_px": round(float(wcs.scale_arcsec), 5), "mirrored": bool(wcs.mirrored), "from": how}


def add_sky(paths, wcs) -> list[str]:
    """The solution's keywords written into each existing FITS or XISF file (its pixels unchanged); the files
    written."""
    from .render import add_keywords
    done = []
    for p in paths:
        if Path(p).exists():
            add_keywords(p, wcs_header(wcs), drop=WCS_KEYS)
            done.append(str(p))
    return done


def wcs_header(wcs) -> dict:
    """FITS WCS keywords for a picture written top row first (astrocore.render.write_fits):
    FITS pixel (i, j) is picture (x + 1, y + 1)."""
    from .platesolve import sip_keys
    d = wcs.as_dict()
    end = "-SIP" if d.get("sip") else ""
    return {"CTYPE1": "RA---TAN" + end, "CTYPE2": "DEC--TAN" + end, "CUNIT1": "deg", "CUNIT2": "deg",
            "CRVAL1": d["crval"][0], "CRVAL2": d["crval"][1], "CRPIX1": d["crpix"][0], "CRPIX2": d["crpix"][1],
            "CD1_1": d["cd"][0][0], "CD1_2": d["cd"][0][1], "CD2_1": d["cd"][1][0], "CD2_2": d["cd"][1][1],
            "EQUINOX": 2000.0, "RADESYS": "ICRS", **sip_keys(d.get("sip"))}
