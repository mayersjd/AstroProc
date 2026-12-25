"""What a filter does to a target's colours, for the framing view (#1285).

A camera records three colours, and so does a sky survey, while a filter works on the spectrum. So the picture made
here is an estimate and says *approximate*; the filter's curve beside it is exact. What it assumes:

* **the target's light**, by its type (LIGHT_OF): a nebula that glows shines in lines, with the strengths that the
  whole Orion Nebula has as a camera sees it (NEBULA_LIGHT); galaxies, clusters, reflection nebulae and anything
  without a type shine by starlight, taken as a body at the Sun's temperature;
* **the stars in a nebula's field** are small and stand out, so they are told from it (_stars) and get starlight's change;
* **the sky's glow** is broad light, as from the Moon or white lamps. Old street lamps shine in lines, which a
  light-pollution filter blocks better, so the gain in contrast is then larger than shown;
* **the survey's picture** is taken as an ordinary one: its numbers become light by the sRGB curve.

Each colour of the picture is multiplied by the share of it that the filter leaves: astrocore.curves adds up the light,
the filter and the camera's own sensitivity over the wavelengths. Both halves are shown as if exposed until the target
is equally bright, with the sky glow as neutral grey, so a filter that helps shows a darker sky.
"""
from __future__ import annotations

import math
from pathlib import Path

from . import targets as T

LINES, STARLIGHT = "nebula lines", "starlight"
LIGHT_OF = {"emission nebula": LINES, "planetary nebula": LINES, "supernova remnant": LINES, "nebula": LINES,
            "cluster with nebula": LINES}
# (nm, strength with H-beta = 100) of the whole Orion Nebula as observed: Sánchez et al. 2007, tables 1 and 3
NEBULA_LIGHT = ((434.05, 47), (486.13, 100), (495.89, 93), (500.68, 282), (654.80, 21), (656.28, 338), (658.34, 64),
                (671.64, 4.6), (673.08, 6.8))
SUN_K = 5772.0                      # the Sun's effective temperature: IAU 2015 Resolution B3
SOLAR_KINDS = ("white-light", "continuum", "h-alpha", "ca-k")      # filters for the Sun aren't for this view
STAR_PCT = 4.0                      # a star in a nebula's field is narrower than this share of the picture
GLOW_PCT = 85                       # the sky glow drawn is as bright as this percentile of the target's picture
SIDE_PX = 560                       # each half's longer side
CURVE_NM = (380, 720)
UNKNOWN = "Nothing says what this filter passes, so there is no curve and no picture for it."


def starlight(nm: float, kelvin: float = SUN_K) -> float:
    """A black body's light at a wavelength, 1 at 550 nm."""
    x, x0 = 1.4387769e7 / (nm * kelvin), 1.4387769e7 / (550.0 * kelvin)
    return (550.0 / nm) ** 5 * math.expm1(x0) / math.expm1(x)


def light_of(tgt: T.Target) -> str | None:
    """What makes the target's light, NEBULA lines or starlight; None for what this view isn't for (the Sun, Moon,
    planets, comets and asteroids)."""
    if tgt.kind not in (T.DEEPSKY, T.FIXED):
        return None
    return LIGHT_OF.get(tgt.type, STARLIGHT)


# --------------------------------------------------------------------------- the filter
def find(name: str, gear: dict | None) -> dict | None:
    """A filter by its name: yours, else the built-in list's (part of a name will do when one filter has it)."""
    from astrocore import gear as G
    mine = (gear or {}).get("filters") or []
    for f in mine:
        if f.get("name", "").casefold() == name.strip().casefold():
            return f
    hit = G.from_database("filters", name)
    if hit is None:
        hits = G.find("filters", name, limit=2)
        hit = hits[0] if len(hits) == 1 else None
    return hit


def check(name: str, gear: dict | None) -> dict:
    """The filter of that name. Raises ValueError for one that isn't there or is for the Sun."""
    f = find(name, gear)
    if f is None:
        raise ValueError(f"no filter named '{name}' in your gear or the built-in list")
    if f.get("kind") in SOLAR_KINDS:
        raise ValueError(f"{f['name']} is a filter for the Sun; this view is for deep-sky targets")
    return f


def names(gear: dict | None) -> list[dict]:
    """The filters to choose from: yours first, then the built-in list's; not the ones for the Sun."""
    from astrocore import gear as G
    mine = [f for f in (gear or {}).get("filters") or [] if not f.get("retired")]
    have = {f.get("name") for f in mine}
    listed = [f for f in G.database().get("filters", []) if f["name"] not in have]
    return [{"name": f["name"], "mine": i < len(mine)} for i, f in enumerate([*mine, *listed])
            if f.get("kind") not in SOLAR_KINDS]


def _total(spectrum, response, curves) -> float:
    """The share of the light, over the three colours together, that the filter leaves."""
    from astrocore import curves as C
    bare, through = C.recorded(spectrum, response), C.recorded(spectrum, response, curves)
    return sum(through.rgb) / sum(bare.rgb)


def study(f: dict, camera: dict, light: str | None) -> dict:
    """The filter in numbers: what it passes at the lines, and what the camera's colours keep of each light."""
    from astrocore import curves as C
    out = {"name": f.get("name"), "kind": f.get("kind"), "light": light, "camera": camera.get("name")}
    curve = C.filter_curve(f)
    if curve is None:
        return dict(out, how=None)
    out.update(how=curve.how, source=curve.source, lines={k: curve.at(nm) for k, nm in C.NEBULA_LINES.items()},
               lamps={k: [curve.at(nm) for nm in nms] for k, nms in C.LAMP_LINES.items()})
    response = C.camera_response(camera.get("name", ""), camera.get("kind", ""), camera.get("colour", True) is not False)
    if response is None:
        return dict(out, camera_how=None)
    sun = [starlight(nm) for nm in range(300, 1101)]

    def star(nm: float) -> float:
        return sun[int(nm) - 300] if 300 <= nm <= 1100 else 0.0
    out.update(camera_how=response.how, starlight_rgb=C.passed(star, response, [curve]),
               nebula_rgb=C.passed(NEBULA_LIGHT, response, [curve]), sky=_total(star, response, [curve]),
               nebula=_total(NEBULA_LIGHT, response, [curve]))
    return out


def in_words(s: dict, tgt: T.Target) -> list[str]:
    """The study as sentences: what the filter keeps and dims, the exposure and the contrast."""
    if not s.get("how"):
        return [f"{s['name']}: {UNKNOWN}"]

    def pct(v) -> str:
        return "not known" if v is None else f"{v * 100:.0f}%"
    keep = ", ".join(f"{k} {pct(v)}" for k, v in s["lines"].items())
    lamp = ", ".join(f"{k} {pct(max((v for v in vs if v is not None), default=None))}" for k, vs in s["lamps"].items())
    text = [f"{s['name']}: its curve is {s['how']}.", f"Of nebulae's lines it passes {keep}; of street lamps' {lamp}."]
    if s["light"] is None:
        return [*text, "The picture with the filter is for deep-sky targets."]
    if s.get("camera_how") is None:
        return [*text, f"No picture: the colours of {s['camera']} aren't known (a mono camera, or one with its own "
                       "filter replaced)."]
    rgb = s["nebula_rgb"] if s["light"] == LINES else s["starlight_rgb"]
    mine = s["nebula"] if s["light"] == LINES else s["sky"]
    what = "a glowing nebula" if s["light"] == LINES else "starlight"
    text.append(f"{tgt.name} is taken as {what}: the camera keeps {pct(rgb[0])} of its red, {pct(rgb[1])} of its green "
                f"and {pct(rgb[2])} of its blue ({s['camera']}, {s['camera_how']}), before any colour balance.")
    if s["sky"] <= 0 or mine <= 0:
        return [*text, "It passes next to none of this light."]
    text.append(f"The sky's glow from the Moon or white lamps drops to {pct(s['sky'])}, so an exposure can be about "
                f"{_times(1 / s['sky'])} as long before the sky is as bright as without the filter.")
    gain = mine / s["sky"]
    old = " Under old sodium or mercury lamps the gain is larger." if _blocks_lamps(s) else ""
    if gain > 1.15:
        text.append(f"The target then stands out about {_times(gain)} as much from the sky.{old}")
    else:
        text.append(f"The target is dimmed as much as that glow, so it doesn't stand out more.{old}")
    if s["light"] == STARLIGHT and tgt.type.startswith("galax"):
        text.append("Red knots of glowing hydrogen in a galaxy hold up better than the picture shows.")
    return text


def _blocks_lamps(s: dict) -> bool:
    known = [v for vs in s["lamps"].values() for v in vs if v is not None]
    return bool(known) and sum(known) / len(known) < 0.7 * s["sky"]


def _times(x: float) -> str:
    return f"{x:.1f} times" if x < 9.95 else f"{x:.0f} times"


# --------------------------------------------------------------------------- the picture
def _to_light(img):
    import numpy as np
    v = np.asarray(img, np.float32) / 255
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _to_picture(light):
    import numpy as np
    from PIL import Image
    v = np.clip(light, 0, 1)
    v = np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)
    return Image.fromarray(np.round(v * 255).astype(np.uint8))


def _stars(img, light, target_px: float):
    """The part of the light that is stars: what stands out from its surroundings and is narrower than STAR_PCT.
    An opening by reconstruction finds it (Vincent 1993): everything narrow is eroded away, then what is left grows
    back under the picture, so a wide shape returns whole, edges and all. A target about as small as a star, such as
    a planetary nebula, isn't one: the circle of its size in the middle is left out."""
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    k = 2 * max(1, round(STAR_PCT / 200 * max(img.size))) + 1
    grown = img.filter(ImageFilter.MinFilter(k))
    while True:
        more = ImageChops.darker(grown.filter(ImageFilter.MaxFilter(3)), img)
        if ImageChops.difference(more, grown).getbbox() is None:
            break
        grown = more
    stars = np.clip(light - _to_light(grown), 0, None)
    if target_px < 2 * k:
        keep, r = Image.new("L", img.size, 255), max(target_px, 2.0) / 2 * 1.2 + 1
        cx, cy = (img.size[0] - 1) / 2, (img.size[1] - 1) / 2
        ImageDraw.Draw(keep).ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
        stars *= (np.asarray(keep) > 0)[..., None]
    return stars


def recolour(img, s: dict, target_px: float = math.inf):
    """The survey's picture as the camera would show it without and with the filter (two pictures). `target_px` is the
    target's size in it."""
    import numpy as np
    light = _to_light(img)
    sky = np.percentile(light.reshape(-1, 3), 5, axis=0)            # the survey's own background
    target = np.clip(light - sky, 0, None)
    glow = max(0.02, float(np.percentile(target.mean(2), GLOW_PCT)))
    star_rgb = np.array([v or 0 for v in s["starlight_rgb"]], np.float32)
    if s["light"] == LINES:
        stars = _stars(img, light, target_px)
        rgb, level = np.array([v or 0 for v in s["nebula_rgb"]], np.float32), s["nebula"]
        through = np.clip(target - stars, 0, None) * rgb + stars * star_rgb
    else:
        level, through = s["sky"], target * star_rgb
    return _to_picture(target + glow), _to_picture((through + glow * s["sky"]) / level)


def picture(path: Path, img, s: dict, title: str, credit: str, target_px: float = math.inf) -> str:
    """The two halves side by side over the filter's curve; `img` None (no sky image) leaves the curve alone."""
    from PIL import Image, ImageDraw

    from .framing import _font
    k = SIDE_PX / max(img.size) if img is not None else 1.0
    w, h = (max(1, round(img.size[0] * k)), max(1, round(img.size[1] * k))) if img is not None else (SIDE_PX, 0)
    chart_h, head = 250, 30
    out = Image.new("RGB", (2 * w + 30, head + (h + 34 if h else 0) + chart_h + 24), (14, 16, 24))
    d = ImageDraw.Draw(out)
    d.text((10, 7), title[:110], fill=(240, 240, 240), font=_font(15))
    y = head
    if h:
        halves = recolour(img.convert("RGB").resize((w, h), Image.LANCZOS), s, target_px * k)
        for i, (half, text) in enumerate(zip(halves, ("Without the filter", f"With {s['name']}: approximate"), strict=True)):
            x = 10 + i * (w + 10)
            out.paste(half, (x, y))
            d.text((x, y + h + 6), text[:80], fill=(240, 240, 240), font=_font(14))
        y += h + 34
    _curve(d, (10, y, 2 * w + 20, y + chart_h), s)
    d.text((10, out.size[1] - 18), credit[:190], fill=(170, 175, 185), font=_font(11))
    out.save(path)
    return str(path)


def _curve(d, box, s: dict) -> None:
    """The filter's curve over the camera's three colours, with the nebulae's lines and the lamps'."""
    from astrocore import curves as C

    from .framing import _font
    f = _font(12)
    x0, y0, x1, y1 = box[0] + 44, box[1] + 38, box[2] - 10, box[3] - 20
    a, b = CURVE_NM

    def x(nm):
        return x0 + (nm - a) / (b - a) * (x1 - x0)

    def y(v):
        return y1 - v * (y1 - y0)
    for v in (0, 0.5, 1):
        d.line([x0, y(v), x1, y(v)], fill=(52, 58, 72))
        d.text((x0 - 6, y(v)), f"{v:.0%}", fill=(170, 175, 185), font=f, anchor="rm")
    for nm in range(400, b, 50):
        d.text((x(nm), y1 + 4), f"{nm} nm", fill=(170, 175, 185), font=f, anchor="mt")
    resp = s["_response"]
    if resp is not None:
        for name, ink in (("red", (150, 60, 60)), ("green", (60, 130, 70)), ("blue", (70, 90, 170))):
            i = C.COLOURS.index(name)
            d.line([(x(nm), y(min(1, resp.at(nm)[i]))) for nm in range(a, b + 1, 2)], fill=ink, width=2)
    ends = [-1.0, -1.0]
    marks = [(nm, k, (120, 230, 140)) for k, nm in C.NEBULA_LINES.items()]
    marks += [(nm, k, (240, 190, 80)) for k, nms in C.LAMP_LINES.items() for nm in nms]
    for nm, k, ink in sorted(marks):
        d.line([x(nm), y0, x(nm), y1], fill=ink)
        wide = d.textlength(k, font=f)
        at = min(max(x0, x(nm) - wide / 2), x1 - wide)
        row = next((r for r in (1, 0) if at > ends[r] + 5), None)
        if row is not None and k != "N II" and nm not in (576.96, 589.59):       # their neighbours carry the name
            d.text((at, box[1] + 4 + row * 15), k, fill=ink, font=f)
            ends[row] = at + wide
    run = [(x(nm), y(v)) for nm in range(a, b + 1) if (v := s["_curve"].at(nm)) is not None]
    d.line(run, fill=(245, 245, 245), width=3)


def view(path: Path, name: str, gear: dict | None, camera: dict, tgt: T.Target, img, credit: str,
         px_per_rad: float = 0.0) -> dict:
    """The filter's study, words and picture for one target and camera (ValueError: see check). `img` is the frame
    without marks, at `px_per_rad`."""
    from astrocore import curves as C
    f = check(name, gear)
    s = study(f, camera, light_of(tgt))
    words = in_words(s, tgt)
    made = None
    if s.get("how"):
        full = dict(s, _curve=C.filter_curve(f), _response=C.camera_response(
            camera.get("name", ""), camera.get("kind", ""), camera.get("colour", True) is not False))
        show = img if s["light"] is not None and s.get("camera_how") and min(s["nebula"], s["sky"]) > 0 else None
        size = tgt.maj_arcmin / 60 * math.pi / 180 * px_per_rad if math.isfinite(tgt.maj_arcmin) else math.inf
        made = picture(path, show, full, f"{tgt.name}, {camera.get('name')}, {f['name']}", credit, size)
    return dict(s, text=words, picture=made)
