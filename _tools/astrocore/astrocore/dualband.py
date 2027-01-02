"""H-alpha and OIII apart, from a colour camera behind a dual-band filter (#1306).

Such a filter lets through two narrow bands, one in the red (H-alpha, or SII) and one in the blue-green (OIII). The red
pixels record nearly only the first and the green and blue ones nearly only the second, but not quite: a camera's green
and blue pixels see a little of the red line too, which matters where OIII is faint and H-alpha is strong. The camera's
light curves (curves.py) say how much of each line every colour records, so the two amounts follow from the three
colours by least squares, each colour weighted by its noise. A camera without curves, such as one with its filter
replaced, gets the simple way: red is the red line, and the mean of green and blue is the blue-green one.

It works on the finished linear stack, in the camera's own colours with the background removed. The demosaic is linear,
so that gives the same as taking every frame apart.

From the two channels comes one more picture, HOO: the red line as red, OIII as green and blue. Its stars get the
colours that they have in the normal picture. Two narrow bands say little about a star's colour.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import curves
from . import layout

RED_LINES = {"H-alpha": 656.3, "SII": 672.4}
BLUE_LINES = {"OIII": 500.7, "H-beta": 486.1}
PASSES = 0.2                    # a line counts as let through from this share on
APART = 4.0                     # the two lines' amounts may be this much noisier than the best colour's, not more
OIII_SHARE = 0.6                # "auto": the brightest OIII nebulosity is brought up to this share of the red line's
OIII_MOST = 4.0                 # but by no more than this
THREE_LINES = (1.0, 8.0)        # the same two for a palette of three lines (SHO): alike, so that no line's colour rules
STAR_ALIKE = (0.25, 0.45)       # light near a star that is like starlight in all lines is the star's: where the weakest line has
                                # less than the first share of the strongest it is nebula, more than the second the star
EDGE_PX = 40                    # the star detection leaves out stars this near the edge, at most
MATCH_PX = 3.0                  # a star of the HOO picture is the same as one of the normal picture within this


@dataclass(frozen=True)
class Lines:
    """What a dual-band filter lets through: the main red line and OIII, and the lines that come with each."""
    red: str
    with_red: tuple[str, ...]
    with_oiii: tuple[str, ...]

    @property
    def palette(self) -> str:
        """The letters of the picture's red, green and blue."""
        return "HOO" if self.red == "H-alpha" else "SOO"

    def label(self, blue: bool) -> str:
        name, more = ("OIII", self.with_oiii) if blue else (self.red, self.with_red)
        return name + (f" (with {' and '.join(more)})" if more else "")


def lines_of(filters: list[dict]) -> Lines | None:
    """The lines that the filters in front of a camera let through together, when they are a dual-band filter: one of
    kind narrowband that passes OIII and a red line. None for anything else."""
    if not any(f.get("kind") == "narrowband" for f in filters):
        return None
    shapes = [c for c in map(curves.filter_curve, filters) if c is not None]
    if not any(f.get("kind") == "narrowband" and curves.filter_curve(f) is not None for f in filters):
        return None

    def through(nm: float) -> bool:
        return float(np.prod([c.at(nm) or 0.0 for c in shapes])) >= PASSES
    red = [n for n, nm in RED_LINES.items() if through(nm)]
    blue = [n for n, nm in BLUE_LINES.items() if through(nm)]
    if not red or "OIII" not in blue:
        return None
    return Lines(red[0], tuple(red[1:]), tuple(b for b in blue if b != "OIII"))


def responses(camera: dict, lines: Lines) -> tuple[np.ndarray | None, str]:
    """How much the camera's red, green and blue record of each line: (3 x 2, each line's strongest colour 1), and
    where it comes from; (None, why) without curves for the camera."""
    r = curves.camera_response(str(camera.get("name") or ""), str(camera.get("kind") or ""),
                               camera.get("colour", True) is not False)
    if r is None:
        return None, f"there is no light curve for the camera ({camera.get('name') or 'not named'})"
    a = np.array([r.at(RED_LINES[lines.red]), r.at(BLUE_LINES["OIII"])], np.float64).T
    if not (a.max(axis=0) > 0).all():
        return None, "the camera's light curve doesn't reach both lines"
    return a / a.max(axis=0), r.how


def weights(response: np.ndarray | None, noise: np.ndarray) -> np.ndarray | None:
    """What to add up of red, green and blue for each line (2 x 3): the least squares that the noise of each colour
    asks for. Without a response the simple way. None when the colours can't tell the two lines apart."""
    if response is None:
        return np.array([[1.0, 0, 0], [0, 0.5, 0.5]])
    w = 1.0 / np.maximum(np.asarray(noise, np.float64), 1e-12) ** 2
    normal = response.T @ (w[:, None] * response)
    if np.linalg.cond(normal / np.sqrt(np.outer(np.diag(normal), np.diag(normal)))) > 1e4:
        return None
    out = np.linalg.solve(normal, response.T * w)
    if (np.sqrt((out ** 2) @ np.asarray(noise, np.float64) ** 2) > APART * np.min(noise)).any() and \
            np.max(noise) < APART * np.min(noise):
        return None
    return out


def separate(raw: np.ndarray, valid: np.ndarray, camera: dict, lines: Lines) -> tuple[np.ndarray, np.ndarray, dict]:
    """The red line and OIII (float32 pictures, each in the units of the colour that records it best) from a linear
    picture in the camera's own colours with its background removed, and what was done."""
    from . import stars
    noise = np.array([stars.robust_noise(np.where(valid, raw[..., k], np.nan)) for k in range(3)])
    response, how = responses(camera, lines)
    w = weights(response, noise)
    if w is None:
        how, response, w = "the camera's colours can't tell the two lines apart", None, weights(None, noise)
    info = {"method": "simple" if response is None else "responses", "curve": how,
            "responses": None if response is None else {c: [round(float(v), 4) for v in row] for c, row in
                                                        zip(("red", "green", "blue"), response, strict=True)},
            "weights": {k: [round(float(v), 4) for v in row] for k, row in zip((lines.red, "OIII"), w, strict=True)}}
    red, oiii = ((raw @ row.astype(np.float32)).astype(np.float32) for row in w)
    red[~valid] = 0
    oiii[~valid] = 0
    return red, oiii, info


def palette_gains(red: np.ndarray, oiii: np.ndarray, valid: np.ndarray, sat, oiii_boost) -> tuple[float, float, dict]:
    """What to multiply the red line and OIII by in the picture. First the stars' light, which is the same kind in
    both bands, is made equal; then OIII is brought up, by oiii_boost or (None) until its brightest nebulosity has
    OIII_SHARE of the red line's."""
    from . import finish
    g, n, _ = finish.star_balance_ex(np.dstack([red, oiii, oiii]), valid, sat)
    r_gain = float(g[0])
    info = {"stars": n, "red": round(r_gain, 3)}
    try:
        boost = max(0.1, float(oiii_boost))
        info["oiii_from"] = "setting"
    except (TypeError, ValueError):
        tops = [_nebula_top(r_gain * red, valid), _nebula_top(oiii, valid)]
        boost = float(np.clip(OIII_SHARE * tops[0] / tops[1], 1.0, OIII_MOST)) if min(tops) > 0 else 1.0
        info["oiii_from"] = "auto"
    info["oiii"] = round(boost, 3)
    return r_gain, boost, info


def balanced(x: np.ndarray, valid: np.ndarray, sat, palette: str = "HOO") -> tuple[np.ndarray, dict]:
    """What to multiply the channels of a mono camera's narrowband palette by: the stars made alike in all three, then
    each channel whose brightest nebulosity has less than OIII_SHARE of the strongest one's brought up to that, by
    OIII_MOST at most (THREE_LINES for a palette of three)."""
    from . import finish
    g, n, _ = finish.star_balance_ex(x, valid, sat)
    tops = np.array([g[k] * _nebula_top(x[..., k], valid) for k in range(3)])
    boost = np.ones(3)
    share, most = THREE_LINES if len(set(palette)) == 3 else (OIII_SHARE, OIII_MOST)
    if tops.max() > 0:
        seen = tops > 0
        boost[seen] = np.clip(share * tops.max() / tops[seen], 1.0, most)
    return (g * boost).astype(np.float32), {"stars": n, "stars_alike": [round(float(v), 4) for v in g],
                                            "strengthened": [round(float(v), 3) for v in boost]}


def catalogue_stars(x: np.ndarray, valid: np.ndarray, m: dict, strengthened, wcs, fs: dict,
                    cache_dir) -> tuple[np.ndarray, dict, int, str]:
    """A palette's measured stars with the colours that Gaia's give them, white where Gaia has none near: (the picture
    with the stars that aren't measured one by one made white, the stars, how many got a colour, why none did).
    strengthened: how much each channel was, as balanced() reports it."""
    from . import gaia, photocolour, starcolour
    if not m["n"]:
        return x, m, 0, "no stars found"
    x = _whiten(x, valid, m, strengthened, starcolour._glow)
    c, known, why = np.ones((m["n"], 3)), np.zeros(m["n"], bool), "no plate solve"
    if wcs is not None:
        fld = photocolour.field_of(wcs, valid.shape)
        got = gaia.fetch_catalog(fld["ra"], fld["dec"], fld["radius_deg"], float(photocolour.mag_limit_for(fld["area_deg2"])), cache_dir)
        why = got.get("error") or "none of its stars is near one of the picture's"
        stars = [s for s in got.get("stars") or [] if np.isfinite(s["bprp"])]
        if stars:
            from scipy.spatial import cKDTree
            at = wcs.world2pix(np.array([[s["ra"], s["dec"]] for s in stars]))
            d, i = cKDTree(at).query(np.column_stack([m["x"], m["y"]]))
            known = d <= MATCH_PX
            ratios = photocolour.expected_ratios(np.array([stars[k]["bprp"] for k in i[known]]), float(fs["eye_reference_k"]))
            c[known] = np.column_stack([ratios[:, 0], np.ones(len(ratios)), ratios[:, 1]])
            c /= c.mean(axis=1, keepdims=True)
    m = {**m, "colour": c * np.nan_to_num(m["flux"], nan=1.0).mean(axis=1, keepdims=True)}
    return x, m, int(known.sum()), why


def _nebula_top(ch: np.ndarray, valid: np.ndarray) -> float:
    """How bright a channel's brightest nebulosity is above its sky; 0 when none stands out."""
    return nebula_range(ch, valid)[1]


def nebula_range(ch: np.ndarray, valid: np.ndarray) -> tuple[float, float]:
    """A channel's sky, and how bright its brightest nebulosity is above that (0 when none stands out)."""
    from . import finish, stars
    big = finish._starless_large(ch, valid)[valid]
    sky, top = np.percentile(big, [25, 99.5])
    spread = 1.4826 * np.median(np.abs(big[big <= np.median(big)] - sky))
    least = max(6 * spread, 0.2 * stars.robust_noise(np.where(valid, ch, np.nan)))
    return float(sky), float(top - sky) if top - sky > least else 0.0


def natural_stars(hoo: np.ndarray, valid: np.ndarray, normal: dict | None, sat,
                  before: np.ndarray, boost: float = 1.0) -> tuple[np.ndarray, dict, int]:
    """The picture's stars, each with the colour it has in the normal picture (`normal`: starcolour.measure_stars() of
    that), white where that picture has no such star: (the picture with the stars that aren't measured one by one made
    white, the stars for starcolour.recolour_stars, how many got a colour). boost: how much OIII was strengthened."""
    from scipy.spatial import cKDTree

    from . import starcolour
    from .starcolour import measure_stars
    none = {"n": 0}
    if not normal or not normal.get("n"):
        return hoo, none, 0
    m = measure_stars(hoo, valid, sat, before=before)
    if not m["n"]:
        return hoo, none, 0
    d, i = cKDTree(np.column_stack([normal["x"], normal["y"]])).query(np.column_stack([m["x"], m["y"]]))
    c = np.asarray(normal["colour"], np.float64)[np.minimum(i, normal["n"] - 1)]
    known = (d <= MATCH_PX) & np.isfinite(c).all(axis=1) & (c > 0).all(axis=1)
    c = np.where(known[:, None], c / np.where(known, c.mean(axis=1), 1.0)[:, None], 1.0)
    m["colour"] = c * np.nan_to_num(m["flux"], nan=1.0).mean(axis=1, keepdims=True)
    return _whiten(hoo, valid, m, (1.0, boost, boost), starcolour._glow), m, int(known.sum())


def _whiten(hoo: np.ndarray, valid: np.ndarray, m: dict, strengthened, glow) -> np.ndarray:
    """The starlight that isn't measured star by star, made white, as it would take on a strengthened line's colour: at the
    edge of the picture, bright stars that run together, and the wide foot of every bright star. Only their light above the smooth glow round them, and
    only where it is starlight by its lines (STAR_ALIKE): like the star's own, or about as strong in all of them but for
    their strengthening, as a saturated star's own light can't be told. A bright knot or rim of nebula keeps its colour."""
    h, w = valid.shape
    where = np.zeros((h, w), bool)
    e = EDGE_PX
    where[:e] = where[-e:] = where[:, :e] = where[:, -e:] = True
    colour = np.empty((h, w, 3), np.float32)              # what a star's light is like in the channels here
    colour[:] = strengthened
    bright = np.flatnonzero(m["peak"] > 100)
    for i in bright[np.argsort(m["peak"][bright], kind="stable")]:
        x, y, r = int(m["x"][i]), int(m["y"][i]), int(np.ceil(1.5 * math.log10(m["peak"][i]) * m["fwhm"]))
        sl = np.s_[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
        where[sl] = True
        own = np.asarray(m["flux"][i], np.float64) if m["starlike"][i] else np.zeros(3)
        colour[sl] = own / own.mean() if np.isfinite(own).all() and own.min() > 0 else strengthened
    where &= valid
    out = hoo.copy()
    half = np.stack([np.repeat(np.repeat(glow(_half(hoo[..., k]), m["fwhm"] / 2), 2, 0), 2, 1) for k in range(3)], axis=-1)
    half = np.pad(half, ((0, h - half.shape[0]), (0, w - half.shape[1]), (0, 0)), mode="edge")
    over = hoo - half
    near = np.stack([_near(over[..., k]) for k in range(3)], axis=-1)

    def like(c):
        own = near / c
        return np.clip(own.min(axis=2), 0, None) / np.maximum(own.max(axis=2), 1e-9)
    alike = np.maximum(like(colour), like(np.asarray(strengthened, np.float32)))
    lo, hi = STAR_ALIKE
    star = np.clip((alike - lo) / (hi - lo), 0, 1)
    level = over.mean(axis=2)
    pick = where & (star > 0) & (level > 0)
    out[pick] = (hoo + star[..., None] * (half + level[..., None] - hoo))[pick]
    return out


def _near(a: np.ndarray) -> np.ndarray:
    """A channel's light round each pixel, so that its noise doesn't decide."""
    import cv2
    return cv2.GaussianBlur(a.astype(np.float32), (0, 0), 1.5)


def _half(a: np.ndarray) -> np.ndarray:
    from .frames import block_mean
    return np.ascontiguousarray(block_mean(a, 2), np.float32)


def _draw(x: np.ndarray, m: dict, valid: np.ndarray, sat, noise: float, palette: str, fs: dict, library, out_dir,
          rep) -> np.ndarray:
    """The stretched picture of the two lines, in finish.palette's colours; with finish.adjustable, what it is drawn from
    is kept."""
    from . import finish, keep, looks
    from .starcolour import recolour_stars
    meta, mix = finish._palette_mix(palette, fs, x, valid, rep)
    if fs["adjustable"]:
        keep.write(out_dir, {"clean": x}, valid, noise, m, {**meta, "filled": bool(fs.get("_filled"))}, keep.LINES_FILE)
    starless, _ = finish._without_stars(fs, x, valid, m, library, rep)
    if mix is not None:
        x, starless, m = mix(x), None if starless is None else mix(starless), mix.stars(m)
    share = None
    if m["n"]:
        x, share, info, _ = recolour_stars(x, valid, sat, fs, fs["star_colour"], fs["star_colour_amount"], measured=m)
        share = share if info["stars_recoloured"] else None
    return looks.draw("natural", x, share, valid, noise, {**fs, "star_reduction": "off"}, m, starless=starless)[0]


def make(raw: np.ndarray, valid: np.ndarray, sat, light: dict, normal: dict | None, wcs, fs: dict, out_dir, rep,
         library=None) -> dict:
    """The two channels' files and the HOO picture, for a stack taken through a dual-band filter: the report's entry,
    with the files written under "files". raw: as separate() takes it; light: finish._light_path; normal: the normal
    picture's stars."""
    from . import finish, render, stars, xmp
    from .chart import wcs_header
    lines = lines_of(light["filters"])
    red, oiii, info = separate(raw, valid, light["camera"], lines)
    names = {"red": lines.label(False), "oiii": lines.label(True)}
    head = {"PROGRAM": finish._program(), "NOTE": "background removed"} | (wcs_header(wcs) if wcs is not None else {})
    files = []
    for ch, name, stem in ((red, names["red"], _stem(lines.red)), (oiii, names["oiii"], "oiii")):
        files.append(render.write_fits(layout.to(out_dir, f"finish/{stem}.fits"), ch, {**head, "FILTER": name}))
    r_gain, boost, gains = palette_gains(red, oiii, valid, sat, fs.get("dualband_oiii"))
    x = np.dstack([r_gain * red, boost * oiii, boost * oiii]).astype(np.float32)
    del red, oiii
    x -= finish.sky_levels(x, valid).astype(np.float32)
    x[~valid] = 0
    before = np.ascontiguousarray(x.mean(axis=2), np.float32)
    half = np.stack([finish._frames.block_mean(x[..., k], 2) for k in range(3)], axis=-1).astype(np.float32)
    if fs["denoise"] > 0:
        x = finish.denoise_builtin(x, valid, fs["denoise"], fs["colour_denoise"])["rgb"]
        x -= finish.sky_levels(x, valid).astype(np.float32)
        x[~valid] = 0
    noise = stars.robust_noise(np.where(valid, x.mean(axis=2), np.nan))
    x, _, _ = finish.clean_background(x, valid, noise, fs, before)
    x, m, n = natural_stars(x, valid, normal, sat, half, boost)
    y = _draw(x, m, valid, sat, noise, lines.palette, fs, library, out_dir, rep)
    stem, hist = lines.palette.lower(), xmp.with_look(lines.palette.lower())
    files.append(render.write_jpeg(layout.to(out_dir, f"finish/{stem}.jpg", layout.FINISHED), y, fs["jpeg_quality"], history=hist))
    if fs["tiff16"]:
        files.append(render.write_tiff16(layout.to(out_dir, f"finish/{stem}.tif", layout.FINISHED), y, history=hist))
    rep.info(f"dual-band filter: {names['red']} and {names['oiii']} taken apart "
             + ("with the camera's light curves" if info["method"] == "responses" else
                f"the simple way ({info['curve']})") + f"; {stem}.jpg has OIII x{boost:.2f}")
    return {"filters": [f.get("name") for f in light["filters"]], "lines": names, "palette": lines.palette, **info,
            "gains": gains, "stars_coloured": n, "files": files}


def _stem(line: str) -> str:
    return line.lower().replace("-", "_")
