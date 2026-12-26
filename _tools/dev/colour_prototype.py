#!/usr/bin/env python3
"""PROTOTYPE for #1290, not part of a release: is a colour balance that knows the camera's and the filter's light
curves better than today's?

    python dev/colour_prototype.py spectra                         # Gaia's measured star spectra, four sky fields
    python dev/colour_prototype.py stacks A.fits B.fits --raw RAW --camera "Canon EOS 4000D" --filter-b optolong-l-pro

`spectra` works out what a camera records of real stars (Gaia DR3's own spectra, downloaded once and kept in
--cache), with a filter and without, balances both, and says how far apart the same star, nebula or galaxy ends up.

`stacks` does it with two of your own plate-solved linear stacks (stack.fits or combined.fits of a deepskyproc
run) of one target, one of them through the filter. It reads them, writes nothing, and prints no path, place or
time. --raw is one raw light frame of the camera, for its colour matrix (--raw-b when B is from another camera).

The ways compared:
  today    each star's black-body colour, the gains read off for a white star, after the colour matrix (#1038)
  curves   the star's colour as this camera with this filter should record it, after the colour matrix (#1290)
  today*   as today, but the gains are found and used before the colour matrix
  curves*  as curves, but before the colour matrix
  matrix   curves*, and a colour matrix of its own for the camera with the filter
  both     today*, and the raw's own matrix changed as the filter changes it
  checked  both, when the stars agree that this filter was in use; else today*
Distances are between the two pictures' shares of red, green and blue, in % (0 = the same colour).
"""
from __future__ import annotations

import argparse
import math
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "astrocore"))
from astrocore import curves, finish, gaia, photocolour, readers, starcolour
from astrocore.platesolve import wcs_from_keys

NM = np.arange(380.0, 721.0, 2.0)
WHITE_K = 5800.0
FIELDS = {"orion": (83.82, -5.39, 30), "pleiades": (56.75, 24.12, 40), "highlat": (148.89, 69.07, 60),
          "cygnus": (314.70, 44.30, 14)}
WAYS = ("today", "curves", "today*", "curves*", "matrix", "both", "checked")
TILT = 0.09         # the stars' colours may stray by so much per magnitude of BP-RP from what the named filter gives


# ------------------------------------------------------------------------------- light, cameras and filters
def black_body(t: float) -> np.ndarray:
    """Photons per nm."""
    return NM ** -4 / np.expm1(1.4388e7 / (NM * t))


def camera(name: str) -> np.ndarray:
    r = curves.camera_response(name)
    if r is None:
        raise SystemExit(f"no light curve for {name}")
    return np.array([r.at(x) for x in NM]).T


def passes(key: str | None) -> np.ndarray:
    if not key or key == "none":
        return np.ones_like(NM)
    c = curves.filter_curve({"name": key, "curve": key})
    if c is None:
        raise SystemExit(f"no light curve for the filter {key}: {', '.join(curves._data()['filters'])}")
    return np.array([c.at(x) or 0.0 for x in NM])


_CMF = np.column_stack([np.interp(NM, starcolour._LAM, starcolour._CMF[:, i]) for i in range(3)])


def seen(s: np.ndarray) -> np.ndarray:
    """Linear sRGB of a spectrum in photons."""
    return ((s / NM) @ _CMF) @ starcolour._XYZ_TO_SRGB.T


def _smooth_lights(n: int = 400) -> np.ndarray:
    r = np.random.default_rng(3)
    out = []
    for _ in range(n):
        wave = 1 + r.uniform(-.7, .7) * np.sin((NM - 380) / r.uniform(60, 200) + r.uniform(0, 6))
        out.append(black_body(r.uniform(3000, 12000)) * np.clip(wave, .05, None))
    return np.array(out)


def matrix_for(rgb: np.ndarray) -> np.ndarray:
    """The best matrix from camera colours (white star = 1, 1, 1) to linear sRGB for smooth spectra; white stays."""
    lights, w = _smooth_lights(), black_body(WHITE_K)
    a, b = lights @ rgb.T / (w @ rgb.T), seen(lights) / seen(w)
    g = a.sum(1, keepdims=True)
    a, b = a / g, b / g
    m = np.zeros((3, 3))
    for i in range(3):
        q = np.linalg.lstsq(np.column_stack([a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]]), b[:, i] - a[:, 0], rcond=None)[0]
        m[i] = 1 - q.sum(), *q
    return m


# ------------------------------------------------------------------------------- the balances
def _ratios(f: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.log(np.column_stack([f[:, 0] / f[:, 1], f[:, 2] / f[:, 1]]))


def by_curves(flux, expected, expected_white):
    """(gains, scatter): the stars' measured against their expected colours; a white star comes out white."""
    d = _ratios(flux) - _ratios(expected)
    d = d[np.isfinite(d).all(1)]
    k, sc, _use = photocolour._clipped_median(d, 10)
    g = np.exp(-(k + _ratios(expected_white[None])[0]))
    return np.array([g[0], 1.0, g[1]]), sc


def by_temperature(flux, bprp):
    e = photocolour.expected_ratios(bprp, WHITE_K)
    lg = np.log(e) - _ratios(flux)
    ok = np.isfinite(lg).all(1)
    k, sc, _use = photocolour._gains_at_white(lg[ok], np.log(e[:, 1] / e[:, 0])[ok], 10)
    return np.array([math.exp(k[0]), 1.0, math.exp(k[1])]), sc


def tilt(flux, expected, bprp) -> float:
    """How far the stars' measured colours drift from the expected ones, from blue stars to red ones."""
    d = _ratios(flux) - _ratios(expected)
    ok = np.isfinite(d).all(1)
    x, out = bprp[ok], []
    for y in d[ok].T:
        use = np.ones(len(y), bool)
        for _ in range(4):
            q = np.polyfit(x[use], y[use], 1)
            left = y - np.polyval(q, x)
            use = np.abs(left) < 3 * 1.4826 * np.median(np.abs(left[use] - np.median(left[use])))
        out.append(q[0])
    return float(np.hypot(*out))


def filter_agrees(flux, bprp, spectra, rgb, plain) -> bool:
    """Whether the stars look as they should through the named filter, and more so than through none."""
    named = tilt(flux, spectra @ rgb.T, bprp)
    return named < TILT and named < tilt(flux, spectra @ plain.T, bprp)


def balanced(way, stars, others, bprp, spectra, wb, m, rgb, plain):
    """(stars, others, scatter) in linear sRGB, balanced `way`. rgb, plain: the camera's
    response with the filter and without."""
    def after(q):
        return (q * wb) @ m.T
    if way == "today":
        g, sc = by_temperature(after(stars), bprp)
        return after(stars) * g, after(others) * g, sc
    if way in ("today*", "both", "checked"):
        g, sc = by_temperature(stars, bprp)
        if way == "both" or (way == "checked" and filter_agrees(stars, bprp, spectra, rgb, plain)):
            m = matrix_for(rgb) @ np.linalg.inv(matrix_for(plain)) @ m
        return (stars * g) @ m.T, (others * g) @ m.T, sc
    exp, white = spectra @ rgb.T, black_body(WHITE_K) @ rgb.T
    if way == "curves":
        g, sc = by_curves(after(stars), after(exp), after(white))
        return after(stars) * g, after(others) * g, sc
    g, sc = by_curves(stars, exp, white)
    use = matrix_for(rgb) if way == "matrix" else m
    return (stars * g) @ use.T, (others * g) @ use.T, sc


def share(v):
    return v / np.sum(v, axis=-1, keepdims=True)


def apart(a, b):
    return 100 * np.linalg.norm(share(a) - share(b), axis=-1)


# ------------------------------------------------------------------------------- Gaia's spectra
def _ask(table: str, columns: str, ra: float, dec: float, r: float, **limits) -> list[list[str]]:
    q = urllib.parse.urlencode({"-source": table, "-out": columns, "-out.max": "unlimited",
                                "-c": f"{ra:.4f}{dec:+.4f}", "-c.rm": r, **limits})
    why = ""
    for server in gaia._servers():
        try:
            with urllib.request.urlopen(f"{server}?{q}", timeout=300) as f:
                rows = [ln.split("\t") for ln in f.read().decode("utf-8", "replace").splitlines()
                        if ln.strip()[:1].isdigit()]
            if rows:
                return rows
            why = "an empty answer"
        except OSError as e:
            why = str(e)
    raise SystemExit(f"Gaia's {table} didn't come ({why})")


def field(name: str, cache: Path) -> tuple[np.ndarray, np.ndarray]:
    """(spectra in photons, BP-RP) of a field's stars brighter than G 14."""
    kept = cache / f"gaia_spectra_{name}.npz"
    if not kept.exists():
        ra, dec, r = FIELDS[name]
        colour = {p[0].strip(): (float(p[1]), float(p[2])) for p in
                  _ask("I/355/gaiadr3", "Source,Gmag,BP-RP", ra, dec, r, Gmag="<15") if p[2].strip()}
        points: dict[str, list] = {}
        for p in _ask("I/355/xpsample", "Source,lambda,Flux", ra, dec, r):
            points.setdefault(p[0].strip(), []).append((float(p[1]), float(p[2])))
        got, bprp = [], []
        for k, v in points.items():
            if len(v) == 343 and k in colour and colour[k][0] < 14:
                nm, f = np.array(sorted(v)).T
                s = np.interp(NM, nm, f)
                if (s > 0).mean() > 0.97:
                    got.append(np.clip(s, 0, None) * NM)
                    bprp.append(colour[k][1])
        cache.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(kept, spectra=np.array(got), bprp=np.array(bprp))
    d = np.load(kept)
    return d["spectra"], d["bprp"]


def of_colour(bprp: np.ndarray, spectra: np.ndarray, known: np.ndarray) -> np.ndarray:
    """A typical spectrum for each star's BP-RP: the mean of the nearest 9 of the known ones."""
    unit = spectra / spectra.sum(1, keepdims=True)
    return np.array([unit[np.argsort(np.abs(known - c))[:9]].mean(0) for c in bprp])


def typical_stars(cache: Path, without: str = "") -> tuple[np.ndarray, np.ndarray]:
    """Known spectra and their BP-RP from every field but `without`. One field alone won't do: far from the
    Milky Way hardly any star is hot, so blue stars were given spectra that are too red."""
    got = [field(n, cache) for n in FIELDS if n != without]
    return np.concatenate([s / s.sum(1, keepdims=True) for s, _ in got]), np.concatenate([c for _, c in got])


def lines(*at) -> np.ndarray:
    s = np.zeros_like(NM)
    for nm, strength in at:
        s[int(np.argmin(np.abs(NM - nm)))] += strength
    return s


def cmd_spectra(a) -> int:
    data = {n: field(n, a.cache) for n in FIELDS}
    s, c = data["highlat"]
    sun = s[(c > .79) & (c < .85)]
    sun = (sun / sun.sum(1, keepdims=True)).mean(0)
    things = {"sun": sun, "red nebula": lines((656, 2.9), (658, .9), (486, 1), (500, 2.5), (496, .8))
              + 2 * black_body(9000) / black_body(9000).sum(),
              "blue nebula": black_body(11000) * (NM / 550) ** -2, "galaxy": black_body(4900)}
    other = np.array(list(things.values()))
    true, model = camera(a.camera), camera(a.assume or a.camera)
    m, wb = matrix_for(true), 1 / (black_body(WHITE_K) @ true.T)
    print(f"{a.camera}" + (f", taken for {a.assume}" if a.assume else "") + f"; star noise {a.noise:.0%}")
    print(f"{'filter':24}{'way':10}" + "".join(f"{k:>13}" for k in things) + f"{'stars (rms)':>13}{'scatter R B':>14}")
    for f in a.filters:
        rows: dict[str, list] = {w: [] for w in WAYS}
        for n, (spec, bprp) in data.items():
            typical = spec if a.own_spectra else of_colour(bprp, *typical_stars(a.cache, n))
            res = {}
            for key in ("none", f):
                lit = true * passes(key)
                noise = np.random.default_rng(5).normal(1, a.noise, (len(spec), 3))
                for w in WAYS:
                    res[key, w] = balanced(w, spec @ lit.T * noise, other @ lit.T, bprp, typical, wb, m,
                                           model * passes(a.wrong_filter if a.wrong_filter and key != "none" else key), model)
            for w in WAYS:
                (s0, o0, _), (s1, o1, sc) = res["none", w], res[f, w]
                d = apart(s1, s0)
                rows[w].append([*apart(o1, o0), math.sqrt(np.nanmean(d ** 2)), *(100 * sc)])
        for w in WAYS:
            v = np.mean(rows[w], axis=0)
            print(f"{f:24}{w:10}" + "".join(f"{x:13.1f}" for x in v[:-2]) + f"{v[-2]:9.1f}{v[-1]:5.1f}")
    return 0


# ------------------------------------------------------------------------------- two real stacks
def _open(path: Path) -> tuple[np.ndarray, object]:
    data, hdr = readers.read_fits_data(path)
    x = np.moveaxis(data, 0, -1) if data.shape[0] == 3 else data
    wcs = wcs_from_keys(hdr)
    if x.ndim != 3 or wcs is None:
        raise SystemExit("each stack has to be a colour stack.fits or combined.fits with its sky coordinates "
                         "(a run that was plate-solved)")
    return np.asarray(x, np.float32), wcs


def _measure(path: Path, stars: list[dict]) -> dict:
    x, wcs = _open(path)
    valid = np.isfinite(x).all(axis=2) & (x != 0).any(axis=2)
    x = np.where(valid[..., None], x, 0)
    sat = (x >= 0.85 * np.percentile(x[valid], 99.999, axis=0)).any(axis=2)
    phot = finish.star_photometry(x, valid, sat, max_stars=1500)
    if phot is None:
        raise SystemExit("fewer than 10 stars found in a stack")
    return {"x": x - finish.sky_levels(x, valid), "valid": valid, "sat": sat, "wcs": wcs,
            "rows": photocolour.match(phot, wcs, stars)}


def _patches(p: dict, rd: np.ndarray, half: int) -> np.ndarray:
    """Mean colours of small squares at sky positions (NaN off the picture, on clipped stars or near its edge)."""
    out = np.full((len(rd), 3), np.nan)
    h, w = p["valid"].shape
    for i, (x, y) in enumerate(p["wcs"].world2pix(rd)):
        if half <= x < w - half and half <= y < h - half:
            box = slice(int(y) - half, int(y) + half + 1), slice(int(x) - half, int(x) + half + 1)
            if p["valid"][box].all() and not p["sat"][box].any():
                out[i] = np.median(p["x"][box].reshape(-1, 3), axis=0)          # (the median: faint stars left out)
    return out


def compare_stacks(a, stars=None) -> dict:
    """{way: (stars' median distance, bright patches' median distance, scatter of B)} and the counts."""
    x, wcs = _open(a.a)
    fld = photocolour.field_of(wcs, x.shape[:2])
    del x
    if stars is None:
        got = gaia.fetch_catalog(fld["ra"], fld["dec"], fld["radius_deg"] * 1.02,
                                 photocolour.mag_limit_for(fld["area_deg2"]), a.cache)
        if not got["ok"]:
            raise SystemExit(got["error"])
        stars = got["stars"]
    pa, pb = _measure(a.a, stars), _measure(a.b, stars)

    def key(r):
        return r["g"], r["bprp"]
    common = sorted({key(r) for r in pa["rows"]} & {key(r) for r in pb["rows"]})
    if len(common) < 20:
        raise SystemExit(f"only {len(common)} stars are in both stacks (20 needed)")
    # bright patches: sky positions on a grid over A, brighter than most of the picture in both
    h, w = pa["valid"].shape
    gx, gy = np.meshgrid(np.linspace(0, w - 1, 60), np.linspace(0, h - 1, 60))
    rd = pa["wcs"].pix2world(np.column_stack([gx.ravel(), gy.ravel()]))
    boxes = [_patches(p, rd, max(3, round(15 / p["wcs"].scale_arcsec))) for p in (pa, pb)]
    bright = np.ones(len(rd), bool)
    for p, v in zip((pa, pb), boxes, strict=True):
        lum = p["x"].mean(axis=2)[p["valid"]]
        noise = 1.4826 * np.median(np.abs(lum - np.median(lum)))
        with np.errstate(invalid="ignore"):
            bright &= (v > 0).all(axis=1) & (v.mean(axis=1) > np.median(lum) + 5 * noise)
    spec, known = typical_stars(a.cache) if a.spectra is None else a.spectra
    out: dict = {"stars": len(common), "patches": int(bright.sum())}
    done: dict = {}
    for side, p, box, raw, cam, filt in ((0, pa, boxes[0], a.raw, a.camera, a.filter_a),
                                         (1, pb, boxes[1], a.raw_b or a.raw, a.camera_b or a.camera, a.filter_b)):
        rows = {key(r): r["flux"] for r in p["rows"]}
        flux, bprp = np.array([rows[k] for k in common]), np.array([k[1] for k in common])
        col = raw if isinstance(raw, dict) else finish.camera_colour(str(raw))
        if col.get("note"):
            raise SystemExit(col["note"])
        for way in WAYS:
            done[side, way] = balanced(way, flux, box[bright], bprp, of_colour(bprp, spec, known),
                                       np.array(col["daylight_wb"]), np.array(col["matrix"]), camera(cam) * passes(filt), camera(cam))
        if filt != "none":
            out["agrees"] = filter_agrees(flux, bprp, of_colour(bprp, spec, known), camera(cam) * passes(filt), camera(cam))
    for way in WAYS:
        (s0, o0, _), (s1, o1, sc) = done[0, way], done[1, way]
        out[way] = (float(np.nanmedian(apart(s1, s0))), float(np.nanmedian(apart(o1, o0))) if bright.any() else math.nan,
                    100 * float(sc.max()))
    return out


def cmd_stacks(a) -> int:
    a.spectra = None
    r = compare_stacks(a)
    print(f"{r['stars']} stars and {r['patches']} bright places in both stacks (safe to share: no names or places)")
    if "agrees" in r:
        print("the stars " + ("agree" if r["agrees"] else "don't agree") + " with the filter that was named")
    print(f"{'way':10}{'stars apart':>13}{'bright places apart':>21}{'scatter in B':>14}")
    for way in WAYS:
        print(f"{way:10}{r[way][0]:12.1f}%{r[way][1]:20.1f}%{r[way][2]:13.1f}%")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("spectra")
    p.add_argument("--camera", default="Canon EOS 600D")
    p.add_argument("--assume", help="work with this camera's curves instead")
    p.add_argument("--wrong-filter", help="work with this filter's curve instead")
    p.add_argument("--own-spectra", action="store_true", help="use each star's own spectrum, not a typical one")
    p.add_argument("--noise", type=float, default=0.02)
    p.add_argument("--filters", nargs="+", default=["optolong-l-pro", "optolong-moon-skyglow", "optolong-cls", "optolong-uhc"])
    p.set_defaults(func=cmd_spectra)
    q = sub.add_parser("stacks")
    q.add_argument("a", type=Path)
    q.add_argument("b", type=Path)
    q.add_argument("--raw", type=Path, required=True)
    q.add_argument("--raw-b", type=Path)
    q.add_argument("--camera", required=True)
    q.add_argument("--camera-b")
    q.add_argument("--filter-a", default="none")
    q.add_argument("--filter-b", default="none")
    q.set_defaults(func=cmd_stacks)
    for s in (p, q):
        s.add_argument("--cache", type=Path, default=Path.home() / ".astroproc-prototype")
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
