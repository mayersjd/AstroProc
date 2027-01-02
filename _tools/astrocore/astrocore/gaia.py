"""Gaia DR3 stars around a position (downloaded, cached), and what their colours say.

* fetch_catalog: RA, Dec, G and BP-RP of the stars in a circle, from VizieR's Gaia DR3 table
  (I/355/gaiadr3) or one of the archives that hold Gaia's own (ESA's, GAVO's), whichever answers
  first. A little more than the circle is downloaded and kept in a cache folder, so a later circle
  inside it (the same field, plate-solved again) needs no download.
* gaia_v: Johnson V from G and BP-RP (cometproc's photometry).
* teff_from_bprp: a star's temperature from BP-RP (deepskyproc's photometric colour).

Needs internet the first time a field is used; without it the tools fall back (and say so).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from pathlib import Path

VIZIER = "https://vizier.cds.unistra.fr/viz-bin/asu-tsv"
# VizieR's mirrors that have Gaia's table, tried in turn when one doesn't answer (Strasbourg, Harvard, Cape Town,
# Pune, Tokyo)
MIRRORS = [VIZIER, "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv", "https://vizier.idia.ac.za/viz-bin/asu-tsv",
           "https://vizier.iucaa.in/viz-bin/asu-tsv", "https://vizier.nao.ac.jp/viz-bin/asu-tsv"]
# VizieR's mirrors for its smaller tables (astrocore.fieldobjects): Beijing's has those, but not Gaia's
TABLE_MIRRORS = [*MIRRORS[:3], "https://vizier.china-vo.org/viz-bin/asu-tsv", *MIRRORS[3:]]
# Archives that aren't VizieR's, so one institute's outage doesn't stop everything: ESA's own and GAVO's in
# Heidelberg, both asked in the Virtual Observatory's ADQL. Address: (table, BP-RP)
ARCHIVES = {"https://gea.esac.esa.int/tap-server/tap/sync": ("gaiadr3.gaia_source", "bp_rp"),
            "https://dc.zah.uni-heidelberg.de/tap/sync": ("gaia.dr3lite", "phot_bp_mean_mag - phot_rp_mean_mag AS bp_rp")}
# every server with Gaia's stars, in the order to ask them: Strasbourg and Harvard, the archives, the other mirrors
SERVERS = [*MIRRORS[:2], *ARCHIVES, *MIRRORS[2:]]
_OFFLINE = ""          # set once no server answered: later fields in the same run don't wait again
_ANSWERED = ""         # the server that answered last: asked first from then on
_DOWN: set[str] = set()  # the servers whose last answer was none: asked last from then on
AT_ONCE = 4            # cones asked for at the same time (few, to go easy on a free service)
MAX_ROWS = 20000       # stars at most in one answer; one that has as many was cut off there


def gaia_v(g: float, bprp: float) -> float:
    """Johnson V from Gaia G and BP-RP (Riello et al. 2021): G - V = -0.02704 + 0.01424 c - 0.2156 c² + 0.01426 c³."""
    c = bprp
    return g - (-0.02704 + 0.01424 * c - 0.2156 * c * c + 0.01426 * c ** 3)


def parse_vizier(text: str) -> list[dict]:
    """Rows of a VizieR asu-tsv answer with RA_ICRS, DE_ICRS, Gmag, BP-RP."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    hdr = next((i for i, ln in enumerate(lines) if "RA_ICRS" in ln), None)
    if hdr is None:
        return []
    ix = _vizier_columns(lines[hdr])
    rows = [_vizier_row(ln.split("\t"), ix) for ln in lines[hdr + 1:]]
    return [r for r in rows if r is not None]


def _vizier_columns(header: str) -> dict:
    """Where each column wanted is in the answer's header line."""
    cols = [c.strip() for c in header.split("\t")]
    return {k: cols.index(k) for k in ("RA_ICRS", "DE_ICRS", "Gmag", "BP-RP") if k in cols}


def _vizier_row(f: list[str], ix: dict) -> dict | None:
    """One star of the answer (its colour NaN when it has none); None without a position and magnitude."""
    try:
        ra, de, g = float(f[ix["RA_ICRS"]]), float(f[ix["DE_ICRS"]]), float(f[ix["Gmag"]])
    except (ValueError, IndexError, KeyError):
        return None
    try:
        c = float(f[ix["BP-RP"]])
    except (ValueError, IndexError, KeyError):
        c = float("nan")
    return {"ra": ra, "dec": de, "g": g, "bprp": c, "v": gaia_v(g, c) if math.isfinite(c) else float("nan")}


TILE_DEG = 1.25         # wider fields are asked for in cones of this radius: one 3-degree cone of Gaia
                        # takes VizieR minutes to answer, a few 1-degree cones seconds each
SPARE = 1.05            # a field asked for in one cone: its radius is this much larger than needed
SPARE_WIDE = 1.02       # a field of several cones: at least this much (they usually cover more anyway)


def _separation(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    """The angle between two directions, degrees."""
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    h = math.sin((d2 - d1) / 2) ** 2 + math.cos(d1) * math.cos(d2) * math.sin((r2 - r1) / 2) ** 2
    return math.degrees(2 * math.asin(min(1.0, math.sqrt(h))))


def _offset(ra: float, dec: float, x: float, y: float) -> tuple[float, float]:
    """The direction hypot(x, y) degrees from (ra, dec), toward x east and y north; right at the poles too."""
    rho, pa = math.radians(math.hypot(x, y)), math.atan2(x, y)
    d0 = math.radians(dec)
    sin_d = math.sin(d0) * math.cos(rho) + math.cos(d0) * math.sin(rho) * math.cos(pa)
    d = math.asin(max(-1.0, min(1.0, sin_d)))
    r = math.atan2(math.sin(pa) * math.sin(rho) * math.cos(d0), math.cos(rho) - math.sin(d0) * sin_d)
    return (ra + math.degrees(r)) % 360.0, math.degrees(d)


def _cones(ra: float, dec: float, radius_deg: float) -> tuple[list[tuple[float, float, float]], float]:
    """The cones to ask for so that a circle is covered with some to spare, and the radius around
    (ra, dec) that they cover without a gap.

    A wide field's cones sit on a triangular grid. No point is further than `reach` from the grid's
    nearest point, so with every grid point up to R + reach from the centre, the circle of radius R
    is covered. Distances on the sky are never longer than on the flat grid, so that holds there too."""
    if radius_deg <= 1.5 * TILE_DEG:
        return [(ra, dec, radius_deg * SPARE)], radius_deg * SPARE
    step = 1.5 * TILE_DEG
    row = step * math.sqrt(3) / 2
    reach = step / math.sqrt(3)
    need = radius_deg * SPARE_WIDE + reach
    n = int(math.ceil(need / row)) + 2
    grid = sorted((math.hypot((i + 0.5 * (j % 2)) * step, j * row), (i + 0.5 * (j % 2)) * step, j * row)
                  for j in range(-n, n + 1) for i in range(-n - 1, n + 1))
    inside = [(x, y) for d, x, y in grid if d <= need]
    return [(*_offset(ra, dec, x, y), TILE_DEG) for x, y in inside], grid[len(inside)][0] - reach


def _servers(servers: list[str] | None = None) -> list[str]:
    """Servers in the order to ask them (Gaia's unless others are given): the one that answered last, then
    the others, those that failed in this run at the end."""
    return sorted(SERVERS if servers is None else servers, key=lambda s: (s != _ANSWERED, s in _DOWN))


def _url(server: str, params: dict) -> str:
    """The address that asks a server for the stars of VizieR's query `params`, in its own language."""
    import urllib.parse
    if server in ARCHIVES:
        table, colour = ARCHIVES[server]
        ra, dec = map(float, params["-c"].split())
        circle = f"CIRCLE('ICRS', {ra:.5f}, {dec:.5f}, {params['-c.rd']})"
        params = {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "MAXREC": params["-out.max"],
                  "QUERY": f"SELECT TOP {params['-out.max']} ra, dec, phot_g_mean_mag, {colour} FROM {table} "
                           f"WHERE 1=CONTAINS(POINT('ICRS', ra, dec), {circle}) "
                           f"AND phot_g_mean_mag < {params['Gmag'].lstrip('<')}"}
    return server + "?" + urllib.parse.urlencode(params)


def _as_vizier(text: str) -> str:
    """An archive's answer (comma-separated) as VizieR writes it, with as many decimals, so that the stars are the
    same whoever sent them. "" for anything but a table of stars."""
    import csv
    table = csv.DictReader(text.splitlines())
    if not {"ra", "dec", "phot_g_mean_mag", "bp_rp"} <= set(table.fieldnames or ()):
        return ""
    rows = ["RA_ICRS\tDE_ICRS\tGmag\tBP-RP"]
    for r in table:
        try:
            row = f"{float(r['ra']):.11f}\t{float(r['dec']):.11f}\t{float(r['phot_g_mean_mag']):.6f}"
        except (KeyError, TypeError, ValueError):
            continue
        try:
            row += f"\t{float(r['bp_rp']):.6f}"
        except (KeyError, TypeError, ValueError):
            row += "\t"                                  # a star without a colour
        rows.append(row)
    return "\n".join(rows) + "\n"


def _has_table(text: str) -> bool:
    """Whether an answer has the table asked for, with or without stars in it. The comments don't count: they repeat
    the question, column names and all, also on a mirror that hasn't got Gaia's table."""
    return any("RA_ICRS" in ln for ln in text.splitlines() if not ln.startswith("#"))


class _Failure(str):
    """Why a server gave no stars. `reached`: it did answer, so the computer gets through to it."""

    reached = False


def why_not(e: Exception) -> str:
    """What went wrong with a server, on one line: some of Python's texts have line breaks (#1778)."""
    return " ".join(f"{type(e).__name__}: {getattr(e, 'reason', e)}".split())


def _failure(text: str, reached: bool) -> _Failure:
    f = _Failure(text)
    f.reached = reached
    return f


def _ask(params: dict, timeout_s: float) -> tuple[str | None, list[_Failure], str]:
    """One query, tried on each server in turn: (answer as VizieR writes it or None, failures, server)."""
    global _ANSWERED
    import urllib.error
    import urllib.parse
    import urllib.request
    errors = []
    for server in _servers():
        host = urllib.parse.urlparse(server).netloc
        try:
            with urllib.request.urlopen(_url(server, params), timeout=timeout_s) as r:
                text = r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - try the next server
            _DOWN.add(server)
            errors.append(_failure(f"{host}: {why_not(e)}",
                                   isinstance(e, urllib.error.HTTPError)))
            continue
        if server in ARCHIVES:
            text = _as_vizier(text)
        if not _has_table(text):
            _DOWN.add(server)
            errors.append(_failure(f"{host}: no Gaia stars in the answer", True))
            continue
        _ANSWERED = server
        _DOWN.discard(server)
        return text, errors, host
    return None, errors, ""


def _no_answer(failures: list[_Failure]) -> str:
    """What to say when no server gave stars. The firewall is worth a look only when none could be reached at all."""
    why = "; ".join(failures)
    if any(f.reached for f in failures):
        return f"no Gaia server gave any stars, though this computer reaches them: try again later ({why})"
    return f"no Gaia server could be reached -- is there a connection, and is Python allowed through the firewall? ({why})"


def _ask_cones(params: dict, cones: list[tuple[float, float, float]],
               timeout_s: float) -> tuple[list[str], list[str]] | None:
    """Each cone's answer, in the cones' order, and the servers that gave them, AT_ONCE cones at a time;
    None when a cone could not be fetched from any server (then Gaia is taken to be offline for the rest
    of the run). While nothing has answered, the first failure stops the rest; once something has, the
    cones that failed are asked for once more."""
    global _OFFLINE
    from concurrent.futures import ThreadPoolExecutor
    got: list = [(None, [], "")] * len(cones)
    answered, stop = threading.Event(), threading.Event()

    def ask(i: int) -> None:
        if stop.is_set():
            return
        ra, dec, rad = cones[i]
        got[i] = _ask(dict(params, **{"-c": f"{ra:.5f} {dec:+.5f}", "-c.rd": f"{rad:.4f}"}), timeout_s)
        if got[i][0] is not None:
            answered.set()
        elif not answered.is_set():
            stop.set()

    for _ in range(2):
        missing = [i for i, g in enumerate(got) if g[0] is None]
        stop.clear()
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(missing))) as pool:
            list(pool.map(ask, missing))
        failed = [g for g in got if g[0] is None]
        if not failed or not answered.is_set():
            break
    if failed:
        errors = next((g[1] for g in failed if g[1]), [])
        _OFFLINE = _no_answer(errors)
        return None
    return [g[0] for g in got], list(dict.fromkeys(g[2] for g in got))


def _merge_answers(texts: list[str]) -> str:
    """One table: the first answer's header, then every answer's rows, each star once."""
    seen, rows, header = set(), [], None
    for text in texts:
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
        h = next((i for i, ln in enumerate(lines) if "RA_ICRS" in ln), None)
        if h is None:
            continue
        if header is None:
            header = lines[h:h + 1]
        for ln in lines[h + 1:]:
            f = ln.split("\t")
            try:
                k = (round(float(f[0]), 5), round(float(f[1]), 5))
            except (ValueError, IndexError):
                continue                               # the units / dashes lines under the header
            if k not in seen:
                seen.add(k)
                rows.append(ln)
    return "\n".join((header or []) + rows) + "\n"


# --------------------------------------------------------------------------- the cache
# One file per download, gaia_<key>.tsv. Its first line says what it covers (COVERS and JSON: ra, dec,
# radius, mag), so any circle inside that is read from it. A file without that line holds exactly the
# request its name was made from.
COVERS = "#covers "


def _params(ra: float, dec: float, radius_deg: float, mag_limit: float) -> dict:
    """The query for the stars in a circle, as VizieR takes it; also what a cache file's name is made from."""
    return {"-source": "I/355/gaiadr3", "-out": "RA_ICRS,DE_ICRS,Gmag,BP-RP", "-c": f"{ra:.5f} {dec:+.5f}",
            "-c.rd": f"{radius_deg:.4f}", "-out.max": str(MAX_ROWS), "Gmag": f"<{mag_limit:.1f}"}


def _cache_file(cache_dir: Path, params: dict) -> Path:
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    return Path(cache_dir) / f"gaia_{key}.tsv"


def _covered(path: Path) -> dict | None:
    """What a cache file says it covers, or None (no such line, or not readable)."""
    try:
        with open(path, encoding="utf-8") as fh:
            line = fh.readline()
        if not line.startswith(COVERS):
            return None
        d = json.loads(line[len(COVERS):])
        return {k: float(d[k]) for k in ("ra", "dec", "radius", "mag")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _cached(ra: float, dec: float, radius_deg: float, mag_limit: float, cache_dir: Path) -> tuple[list[dict], str] | None:
    """(stars, file name) from the smallest download that holds the whole circle down to mag_limit,
    else from the file of exactly this request; None when there is neither."""
    fits = []
    for path in sorted(Path(cache_dir).glob("gaia_*.tsv")):
        c = _covered(path)
        if c and c["mag"] >= round(mag_limit, 1) and _separation(ra, dec, c["ra"], c["dec"]) + radius_deg <= c["radius"]:
            fits.append((c["radius"], c["mag"], path.name, path))
    exact = _cache_file(cache_dir, _params(ra, dec, radius_deg, mag_limit))
    for path in [f[-1] for f in sorted(fits)] + [exact]:
        try:
            stars = parse_vizier(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if stars:
            return stars, path.name
    return None


def _save(path: Path, text: str) -> None:
    """Write a cache file whole or not at all: another run may be reading or writing it. A cache that
    can't be written costs the next run a download, not this one its stars."""
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _within(stars: list[dict], ra: float, dec: float, radius_deg: float, mag_limit: float) -> list[dict]:
    """The stars of a circle down to mag_limit, brightest first: the same list whichever download it
    comes from."""
    lim = round(mag_limit, 1)
    return sorted((s for s in stars if s["g"] < lim and _separation(ra, dec, s["ra"], s["dec"]) <= radius_deg),
                  key=lambda s: (s["g"], s["ra"], s["dec"]))


def fetch_catalog(ra: float, dec: float, radius_deg: float, mag_limit: float, cache_dir: Path | None,
                  timeout_s: float = 120) -> dict:
    """The Gaia stars within radius_deg of (ra, dec) and brighter than mag_limit, brightest first:
    {"ok": True, "stars", "source"}, or {"ok": False, "error"}."""
    got = _cached(ra, dec, radius_deg, mag_limit, cache_dir) if cache_dir else None
    if got:
        stars = _within(got[0], ra, dec, radius_deg, mag_limit)
        if stars:
            return {"ok": True, "stars": stars, "source": f"cache {got[1]}"}
    if _OFFLINE:
        return {"ok": False, "error": _OFFLINE}
    cones, covers = _cones(ra, dec, radius_deg)
    answers = _ask_cones(_params(ra, dec, radius_deg, mag_limit), cones, timeout_s)
    if answers is None:
        return {"ok": False, "error": _OFFLINE}
    texts, hosts = answers
    text = _merge_answers(texts)
    stars = _within(parse_vizier(text), ra, dec, radius_deg, mag_limit)
    if not stars:
        return {"ok": False, "error": "no Gaia stars in the answer"}
    if cache_dir:
        if any(len(parse_vizier(t)) >= MAX_ROWS for t in texts):      # cut off: only good for this request
            _save(_cache_file(cache_dir, _params(ra, dec, radius_deg, mag_limit)), text)
        else:
            head = COVERS + json.dumps({"ra": round(ra, 5), "dec": round(dec, 5), "radius": round(covers - 1e-4, 4),
                                        "mag": round(mag_limit, 1)})
            _save(_cache_file(cache_dir, _params(ra, dec, covers, mag_limit)), head + "\n" + text)
    n = len(texts)
    return {"ok": True, "stars": stars,
            "source": f"Gaia DR3 ({', '.join(hosts)}" + (f", {n} cones)" if n > 1 else ")")}


def teff_from_bprp(bprp: float) -> float:
    """Effective temperature (K) of a dwarf star from its Gaia BP-RP colour, solar metallicity
    (Mucciarelli & Bellazzini 2020: 5040 / T = 0.4929 + 0.5092 c - 0.0353 c^2). The Sun
    (BP-RP 0.82) comes out near 5680 K, an A0 star (0.0) near 10200 K, an M dwarf (2.0) 3700 K.
    Colours outside -0.4 .. 3.5 are clipped; reddening by dust is not removed (it is part of
    how the star looks)."""
    c = min(max(float(bprp), -0.4), 3.5)
    theta = 0.4929 + 0.5092 * c - 0.0353 * c * c
    return 5040.0 / max(theta, 0.2)
