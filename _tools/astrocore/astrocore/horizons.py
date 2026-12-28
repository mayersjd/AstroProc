"""JPL Horizons: observer tables and state vectors for any body (comets, asteroids, planets,
the Moon), shared by cometproc (where it began) and astroplan.

* query(command, ...): an observer table between two UTC times. `command` is Horizons' own:
  "DES=C/2022 E3;CAP;NOFRAG" or "DES=12P;CAP;NOFRAG" (a comet: its orbit nearest the time, no fragments),
  "1;" (asteroid number 1, Ceres), "Vesta;" (a small body by name), "599" (Jupiter),
  "301" (the Moon). comet_command() and small_body_command() build them.
* parse(text): rows of {"time", "ra", "dec", "ra_rate", "dec_rate", "tmag", "r", "delta", "sot",
  "phase", "psang", "psamv", "ang_diam", "illum", "obs_sub_lon", "obs_sub_lat", "sun_sub_lon",
  "sun_sub_lat", "np_ang"} (NaN where Horizons gave nothing; the last five from quantities 14, 15
  and 17, which astrocore.sunmoon asks for).
* at(rows, t), motion(row): interpolation and sky motion.
* vectors(command, ...): heliocentric state vectors (the dust-tail model).

* covering(command, ...): rows from a kept answer for a longer time, for working without a network (#1300).

Answers are cached in the folder the caller gives (each tool keeps its own under
<library>\\_processed\\_calibration\\<tool>\\horizons\\), so re-runs work offline.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

NOT_REACHABLE = "Horizons not reachable"       # how the error starts when no answer came
API = "https://ssd.jpl.nasa.gov/api/horizons.api"

# 1 astrometric RA/Dec, 3 rates, 9 magnitude, 19 r, 20 delta, 23 elongation, 27 position angles
DEFAULT_QUANTITIES = "1,3,9,19,20,23,27"
# ... plus 10 illuminated fraction, 13 angular diameter, 14 sub-observer point (its latitude is Saturn's ring
# opening), 17 north pole position angle, 24 phase angle (planets, the Moon, the Sun, asteroids)
DISC_QUANTITIES = "1,3,9,10,13,14,17,19,20,23,24,27"


def designation_from_name(name: str) -> str | None:
    """A comet designation at the start of a name: 'C2020 F3 NEOWISE' -> 'C/2020 F3', 'C/2023 A3' -> same,
    '12P Pons-Brooks' -> '12P'; None if it doesn't look like one."""
    m = re.match(r"^\s*([CPDXIA])\s?[/_-]?\s?(\d{4})\s?([A-Z]{1,2}\d{0,3})\b", name)
    if m:
        return f"{m[1]}/{m[2]} {m[3]}"
    m = re.match(r"^\s*(\d{1,4})([PDI])\b", name)
    if m:
        return f"{int(m[1])}{m[2]}"
    return None


def comet_command(des: str) -> str:
    """Horizons COMMAND for a comet designation ("C/2022 E3", "12P"). A numbered one needs DES= too: Horizons answers
    "12P;CAP;NOFRAG" with "Missing operator" (#1469)."""
    return f"DES={des};CAP;NOFRAG"


def small_body_command(name: str) -> str:
    """Horizons COMMAND for an asteroid or dwarf planet: "1 Ceres" / "1" -> "1;", "2024 YR4" ->
    "DES=2024 YR4;", "Vesta" -> "Vesta;"."""
    name = name.strip()
    if re.fullmatch(r"\d{4}\s?[A-Z]{2}\d{0,3}", name):              # provisional: 2024 YR4
        return f"DES={name[:4]} {name[4:].strip()};"
    m = re.fullmatch(r"\(?(\d+)\)?(?:\s+\D.*)?", name)               # numbered: 4, (4) Vesta, 433 Eros
    if m:
        return f"{int(m[1])};"
    return f"{name};"


def observer_params(command: str, start: dt.datetime, stop: dt.datetime, step_min: int, site: dict,
                    quantities: str = DEFAULT_QUANTITIES) -> dict:
    p = {"format": "json", "COMMAND": f"'{command}'", "OBJ_DATA": "'NO'", "MAKE_EPHEM": "'YES'",
         "EPHEM_TYPE": "'OBSERVER'", "START_TIME": f"'{start:%Y-%m-%d %H:%M}'",
         "STOP_TIME": f"'{stop:%Y-%m-%d %H:%M}'", "STEP_SIZE": f"'{max(1, int(step_min))} m'",
         "QUANTITIES": f"'{quantities}'", "ANG_FORMAT": "'DEG'", "CSV_FORMAT": "'YES'",
         "EXTRA_PREC": "'YES'", "TIME_DIGITS": "'SECONDS'"}
    if site.get("latitude") is not None and site.get("longitude") is not None:
        p.update(CENTER="'coord@399'", COORD_TYPE="'GEODETIC'",
                 SITE_COORD=f"'{float(site['longitude']):.5f},{float(site['latitude']):.5f},"
                            f"{float(site.get('elevation_m') or 0) / 1000:.4f}'")
    else:
        p["CENTER"] = "'500@399'"
    return p


def _fetch(params: dict, timeout_s: float) -> tuple[str | None, str | None]:
    import urllib.parse
    import urllib.request
    url = API + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 - offline, blocked, server error
        return None, f"{NOT_REACHABLE} ({type(e).__name__}: {e})"
    if "error" in body:
        return None, f"Horizons: {body['error']}"
    return body.get("result", ""), None


def query(command: str, start_utc: dt.datetime, stop_utc: dt.datetime, site: dict, step_min: int = 5,
          timeout_s: float = 30, cache_dir: Path | None = None, quantities: str = DEFAULT_QUANTITIES,
          fetch=None, near_deg: float | None = None) -> dict:
    """Horizons observer table between two UTC times. Returns {"ok", "rows", "source", "target",
    "center"} or {"ok": False, "error"}. `fetch(params, timeout_s) -> (text, error)` replaces the
    web request (tests). With `near_deg`, when Horizons can't be reached a kept answer for a longer time will do
    (`covering`), for a site this near; the answer then has "asked", when that was."""
    start = (start_utc - dt.timedelta(minutes=step_min)).replace(second=0, microsecond=0, tzinfo=None)
    stop = (stop_utc + dt.timedelta(minutes=2 * step_min)).replace(second=0, microsecond=0, tzinfo=None)
    params = observer_params(command, start, stop, step_min, site, quantities)
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir / f"{key}.json" if cache_dir else None
    text, source = None, "horizons"
    if cached and cached.exists():
        try:
            text = json.loads(cached.read_text(encoding="utf-8"))["result"]
            source = f"cache {cached.name}"
        except (OSError, ValueError, KeyError):
            text = None
    if text is None:
        text, err = (fetch or _fetch)(params, timeout_s)
        if err:
            got = covering(params, cache_dir, near_deg) if near_deg is not None and err.startswith(NOT_REACHABLE) else None
            return got or {"ok": False, "error": err}
    try:
        rows = parse(text)
    except ValueError as e:
        return {"ok": False, "error": f"Horizons answer not understood: {e}"}
    if cached and source == "horizons":
        _keep(cached, params, text)
    target = re.search(r"Target body name:\s*(.+?)\s{2,}", text)
    return {"ok": True, "rows": rows, "source": source, "target": target[1].strip() if target else command,
            "center": "topocentric" if "coord@399" in params["CENTER"] else "geocentric"}


def _keep(file: Path, params: dict, text: str) -> None:
    """Write an answer to the cache, beside and then moved, so that a stopped write leaves no broken file. When it was
    asked for stands before the long result, where `_kept` finds it without reading the rest."""
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_text(json.dumps({"params": params, "asked": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                "result": text}), encoding="utf-8")
    part.replace(file)


# --------------------------------------------------------------------------- without a network

def _kept(file: Path) -> tuple[dict, dt.datetime] | None:
    """A cached answer's request and when it was asked, from the start of the file."""
    try:
        with open(file, encoding="utf-8") as fh:
            head = fh.read(4096)
        params, end = json.JSONDecoder().raw_decode(head[head.index("{", 1):])
        rest = head[head.index("{", 1) + end:]
        m = re.match(r'\s*,\s*"asked":\s*"([^"]+)"', rest)          # (kept before 1.8.0: the file's own time)
        return params, dt.datetime.fromisoformat(m[1]) if m else dt.datetime.fromtimestamp(file.stat().st_mtime, dt.timezone.utc)
    except (OSError, ValueError, IndexError):
        return None


def _span(params: dict) -> tuple[dt.datetime, dt.datetime, int]:
    a, b = (dt.datetime.strptime(params[k].strip("'"), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
            for k in ("START_TIME", "STOP_TIME"))
    return a, b, int(params["STEP_SIZE"].strip("'").split()[0])


def _same_question(want: dict, have: dict, near_deg: float) -> bool:
    """Whether a kept answer is for the same body and values, over all of the time wanted at the same step or a finer
    one, for a site within near_deg in latitude and longitude."""
    if any(want.get(k) != have.get(k) for k in ("COMMAND", "QUANTITIES", "CENTER", "EPHEM_TYPE")):
        return False
    (a, b, step), (c, d, fine) = _span(want), _span(have)
    if not (c <= a and b <= d and fine <= step):
        return False
    here, there = ([float(x) for x in p.get("SITE_COORD", "'0,0,0'").strip("'").split(",")] for p in (want, have))
    return all(abs(x - y) <= near_deg + 1e-9 for x, y in zip(here[:2], there[:2], strict=True))


def find_kept(params: dict, cache_dir: Path | None, near_deg: float) -> tuple[Path, dt.datetime] | None:
    """The newest kept answer that covers this request, and when it was asked."""
    best = None
    for f in sorted(Path(cache_dir).glob("*.json")) if cache_dir and Path(cache_dir).is_dir() else []:
        got = None if f.name.startswith("vec_") else _kept(f)
        try:
            if got and _same_question(params, got[0], near_deg) and (best is None or got[1] > best[1]):
                best = (f, got[1])
        except (KeyError, ValueError, AttributeError):
            continue
    return best


def covering(params: dict, cache_dir: Path | None, near_deg: float) -> dict | None:
    """The answer to a request from a kept one that covers it, at the times asked for: rows that fall on the kept
    ones as they are, others between two of them. None when nothing covers it."""
    best = find_kept(params, cache_dir, near_deg)
    if best is None:
        return None
    try:
        text = json.loads(best[0].read_text(encoding="utf-8"))["result"]
        rows = parse(text)
    except (OSError, ValueError, KeyError):
        return None
    start, stop, step = _span(params)
    near = [r for r in rows if start - dt.timedelta(hours=1) <= r["time"] <= stop + dt.timedelta(hours=1)]
    exact = {r["time"]: r for r in near}
    times = [start + dt.timedelta(minutes=step * k) for k in range(int((stop - start).total_seconds() // (60 * step)) + 1)]
    target = re.search(r"Target body name:\s*(.+?)\s{2,}", text)
    return {"ok": True, "rows": [exact.get(t) or at(near, t) for t in times], "source": f"kept {best[0].name}", "asked": best[1],
            "target": target[1].strip() if target else params["COMMAND"].strip("'"),
            "center": "topocentric" if "coord@399" in params["CENTER"] else "geocentric"}


_DATE_FORMATS = ("%Y-%b-%d %H:%M:%S.%f", "%Y-%b-%d %H:%M:%S", "%Y-%b-%d %H:%M")

# Each value's column in the observer table: its key, and the header's start ("=" + name: the whole header).
_COLUMNS = (("ra", "R.A."), ("dec", "DEC"), ("ra_rate", "dRA"), ("dec_rate", "d(DEC)"), ("r", "=r"),
            ("delta", "=delta"), ("sot", "S-O-T"), ("phase", "S-T-O"), ("psang", "=PsAng"),
            ("psamv", "=PsAMV"), ("ang_diam", "Ang-diam"), ("illum", "Illu"),
            ("obs_sub_lon", "ObsSub-LON"), ("obs_sub_lat", "ObsSub-LAT"),
            ("sun_sub_lon", "SunSub-LON"), ("sun_sub_lat", "SunSub-LAT"), ("np_ang", "NP.ang"))


def _column(cols: list[str], name: str) -> int | None:
    """The first column whose header starts with name (or is it, for "=" + name)."""
    if name.startswith("="):
        return next((i for i, c in enumerate(cols) if c == name[1:]), None)
    return next((i for i, c in enumerate(cols) if c.startswith(name)), None)


def _columns(cols: list[str]) -> dict:
    """Each value's column index (None when the table hasn't it); tmag is T-mag, else APmag."""
    ix = {k: _column(cols, name) for k, name in _COLUMNS}
    tm = _column(cols, "T-mag")
    ix["tmag"] = tm if tm is not None else _column(cols, "APmag")
    return {k: ix[k] for k in ("ra", "dec", "ra_rate", "dec_rate", "tmag", "r", "delta", "sot", "phase",
                               "psang", "psamv", "ang_diam", "illum", "obs_sub_lon", "obs_sub_lat",
                               "sun_sub_lon", "sun_sub_lat", "np_ang")}


def _row_time(text: str) -> dt.datetime | None:
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
    return None


def _value(f: list[str], i: int | None) -> float:
    try:
        return float(f[i]) if i is not None else float("nan")
    except (ValueError, IndexError):
        return float("nan")


def _rows(body: str, ix: dict) -> list[dict]:
    """The table's rows with a readable time; a value that isn't a number is NaN."""
    rows = []
    for ln in body.strip().splitlines():
        f = [x.strip() for x in ln.split(",")]
        t = _row_time(f[0]) if f and f[0] else None
        if t is not None:
            rows.append({"time": t} | {k: _value(f, i) for k, i in ix.items()})
    return rows


def parse(text: str) -> list[dict]:
    """Rows of a CSV observer table: time (UTC), ra, dec (deg), ra_rate, dec_rate (arcsec/h, RA*cosD),
    tmag, r, delta (au), sot (deg), phase (deg), psang, psamv (deg), ang_diam (arcsec), illum (%),
    obs_sub_lon/lat, sun_sub_lon/lat (deg; the sub-observer and sub-solar points), np_ang (deg; the
    position angle of the target's north pole)."""
    if "$$SOE" not in text:
        tail = " ".join(text.strip().splitlines()[-6:])[:400]
        raise ValueError(tail or "no ephemeris in the answer")
    head, body = text.split("$$SOE", 1)
    body = body.split("$$EOE", 1)[0]
    hdr = next((ln for ln in reversed(head.splitlines()) if "Date" in ln and "," in ln), "")
    rows = _rows(body, _columns([c.strip() for c in hdr.split(",")]))
    if not rows:
        raise ValueError("empty ephemeris")
    return rows


def at(rows: list[dict], t: dt.datetime) -> dict:
    """Values linearly interpolated at time t (UTC)."""
    ts = [r["time"] for r in rows]
    if t <= ts[0]:
        return dict(rows[0])
    if t >= ts[-1]:
        return dict(rows[-1])
    j = next(i for i in range(1, len(ts)) if ts[i] >= t)
    a, b = rows[j - 1], rows[j]
    f = (t - a["time"]).total_seconds() / max((b["time"] - a["time"]).total_seconds(), 1e-9)
    out = {"time": t}
    for k in a:
        if k == "time":
            continue
        va, vb = a[k], b[k]
        if k in ("ra", "psang", "psamv", "obs_sub_lon", "sun_sub_lon", "np_ang"):   # angles: across 360
            d = (vb - va + 180) % 360 - 180
            out[k] = (va + f * d) % 360
        else:
            out[k] = va + f * (vb - va)
    return out


def motion(row: dict) -> dict:
    """Sky motion: speed (arcsec/min) and position angle (deg, north through east)."""
    ra, de = row.get("ra_rate", float("nan")), row.get("dec_rate", float("nan"))
    speed = math.hypot(ra, de) / 60.0
    pa = math.degrees(math.atan2(ra, de)) % 360
    return {"speed_arcsec_min": speed, "pa_deg": pa}


def vectors(command: str, start_utc: dt.datetime, stop_utc: dt.datetime, step: str, timeout_s: float = 30,
            cache_dir: Path | None = None, fetch=None) -> dict:
    """Heliocentric state vectors (ICRF equatorial, AU and AU/day) from Horizons: rows of
    {"time", "jd", "r": (x, y, z), "v": (vx, vy, vz)}. command: e.g. "DES=C/2022 E3;CAP;NOFRAG" or "399"."""
    p = {"format": "json", "COMMAND": f"'{command}'", "OBJ_DATA": "'NO'", "MAKE_EPHEM": "'YES'",
         "EPHEM_TYPE": "'VECTORS'", "CENTER": "'500@10'", "REF_PLANE": "'FRAME'", "REF_SYSTEM": "'ICRF'",
         "VEC_TABLE": "'2'", "OUT_UNITS": "'AU-D'", "CSV_FORMAT": "'YES'", "VEC_LABELS": "'NO'",
         "START_TIME": f"'{start_utc:%Y-%m-%d %H:%M}'", "STOP_TIME": f"'{stop_utc:%Y-%m-%d %H:%M}'",
         "STEP_SIZE": f"'{step}'"}
    key = hashlib.sha1(json.dumps(p, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir / f"vec_{key}.json" if cache_dir else None
    text = None
    if cached and cached.exists():
        try:
            text = json.loads(cached.read_text(encoding="utf-8"))["result"]
        except (OSError, ValueError, KeyError):
            text = None
    fresh = text is None
    if fresh:
        text, err = (fetch or _fetch)(p, timeout_s)
        if err:
            return {"ok": False, "error": err}
    try:
        rows = parse_vectors(text)
    except ValueError as e:
        return {"ok": False, "error": f"Horizons answer not understood: {e}"}
    if cached and fresh:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps({"params": p, "result": text}), encoding="utf-8")
    return {"ok": True, "rows": rows}


def parse_vectors(text: str) -> list[dict]:
    if "$$SOE" not in text:
        raise ValueError(" ".join(text.strip().splitlines()[-4:])[:300] or "no vectors in the answer")
    body = text.split("$$SOE", 1)[1].split("$$EOE", 1)[0]
    rows = []
    for ln in body.strip().splitlines():
        f = [x.strip() for x in ln.split(",")]
        if len(f) < 8:
            continue
        try:
            jdv = float(f[0])
            x, y, z, vx, vy, vz = (float(v) for v in f[2:8])
        except ValueError:
            continue
        t = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc) + dt.timedelta(days=jdv - 2451545.0)
        rows.append({"time": t, "jd": jdv, "r": (x, y, z), "v": (vx, vy, vz)})
    if not rows:
        raise ValueError("empty vector table")
    return rows
