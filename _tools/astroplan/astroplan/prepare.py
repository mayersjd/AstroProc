"""Prepare for a trip (#1300): fetch ahead what a place without internet will need, and say what is there and what isn't.

For places, a span of nights and targets: the orbit lists, the targets' positions from JPL Horizons, the eclipses, the
framing view's sky images and, when it is switched on, the weather. Everything goes where the commands look for it anyway
(_processed/_calibration/astroplan), so `plan`, `sky`, `frame`, `eclipses` and `shoot` then work with no network.

Positions are asked for over the whole span and more, since a plan made on the trip starts on another night: astrocore's
`horizons.covering` cuts the piece it needs. One request goes out at a time, with a pause between two to the same service.
Everything is written beside its place and then moved there, so stopping it leaves no broken file; run again, it goes on
from where it was.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


PAUSE_S = 1.0                   # between two requests to the same service
OLD_DAYS = {"positions": 14, "orbits": 14}       # past this a comet's place and brightness, or the lists, are called old
MAX_NIGHTS = 120                # the longest trip: its positions are about 3 MB for each target and place
READY, MISSING, LATER = "ready", "missing", "later"
WORDS = {"orbits": "Comet and asteroid lists", "positions": "Positions", "eclipses": "Eclipses", "sky": "Sky images",
         "weather": "Weather"}
ROW_BYTES = 330                 # one line of a Horizons table, about
IMAGE_MB = 0.6                  # one sky image, about
BANDS = 3                       # and the requests it takes: its colours come one by one


@dataclass
class Item:
    """One thing the trip needs: whether it is there, how old it is, and how to get it."""
    what: str                                  # a key of WORDS
    name: str                                  # the target, or "" for a place's or the whole trip's
    place: str = ""
    state: str = MISSING                       # READY, MISSING, or LATER: it can't be fetched yet, or not at all
    asked: dt.datetime | None = None
    note: str = ""
    requests: int = 0                          # about how many requests it takes to get
    mb: float = 0.0
    get: Callable | None = None                # get(polite) fetches it

    def age_days(self, now: dt.datetime) -> float | None:
        return (now - self.asked).total_seconds() / 86400 if self.asked else None

    def to_dict(self, now: dt.datetime) -> dict:
        age = self.age_days(now)
        return {"what": self.what, "target": self.name or None, "place": self.place or None, "state": self.state,
                "asked": self.asked.isoformat() if self.asked else None, "age_days": None if age is None else round(age, 2),
                "old": is_old(self, now), "note": self.note}


def is_old(item: Item, now: dt.datetime) -> bool:
    age = item.age_days(now)
    return item.state == READY and age is not None and age > OLD_DAYS.get(item.what, 1e9)


class Polite:
    """Downloads one at a time, with a pause between two requests to the same service. A lock, because a sky image's
    colours are asked for from threads of their own."""

    def __init__(self, sleep=time.sleep, clock=time.monotonic):
        self.sleep, self.clock, self.last, self.count, self.lock = sleep, clock, {}, 0, threading.Lock()

    def one(self, host: str, get: Callable):
        with self.lock:
            since = self.clock() - self.last.get(host, -1e9)
            if since < PAUSE_S:
                self.sleep(PAUSE_S - since)
            self.count += 1
            try:
                return get()
            finally:
                self.last[host] = self.clock()

    def horizons(self, params: dict, timeout_s: float):
        from astrocore import horizons
        return self.one("ssd.jpl.nasa.gov", lambda: horizons._fetch(params, timeout_s))

    def orbits(self, params: dict, timeout_s: float):
        from . import catalogs
        return self.one("ssd-api.jpl.nasa.gov", lambda: catalogs._fetch(params, timeout_s))

    def picture(self, url: str, timeout_s: float) -> bytes:
        from astrocore import skyimage
        return self.one(urllib.parse.urlsplit(url).netloc, lambda: skyimage._download(url, timeout_s))

    def weather(self, url: str, timeout_s: float) -> bytes:
        from . import weather
        return self.one("api.open-meteo.com", lambda: weather._fetch(url, timeout_s))


def no_network(_params, _timeout_s):
    """In place of a request to Horizons while working offline."""
    from astrocore.horizons import NOT_REACHABLE
    return None, f"{NOT_REACHABLE} (offline)"


def folder(lib: Path) -> Path:
    """Where everything fetched is kept: the folder to copy to another computer."""
    return Path(lib) / "_calibration" / "astroplan"


@dataclass
class Trip:
    """What to prepare for."""
    settings: dict
    lib: Path
    places: list[dict]                         # trip.read_place's
    first: dt.date
    last: dt.date
    targets: list
    months: float = 24.0
    refresh: bool = False

    @property
    def nights(self) -> int:
        return (self.last - self.first).days + 1

    def at(self, place: dict) -> dict:
        """The settings with this place as the site."""
        site = {**self.settings["site"], "name": place["name"], "latitude": place["lat"], "longitude": place["lon"],
                "elevation_m": place.get("h") or 0.0, "timezone": place.get("zone") or "UTC"}
        return {**self.settings, "site": site}

    def span(self) -> tuple[dt.datetime, dt.datetime]:
        """The time that positions are fetched for: from two days before the first night, for every time zone, to as long
        after the last as a plan looks ahead."""
        t0 = dt.datetime(self.first.year, self.first.month, self.first.day, tzinfo=dt.timezone.utc) - dt.timedelta(days=2)
        return t0, t0 + dt.timedelta(days=self.nights + max(int(self.settings["plan"]["days"]), 1) + 4)


def trip_for(settings: dict, lib: Path, start: str | None, end: str | None, places: list[str], names: list[str],
             months: float = 24.0, refresh: bool = False) -> Trip:
    """The trip described in words: ISO dates (none: tonight, for plan.days nights), places as `trip.read_place` takes them
    (none: the site in the settings) and targets' names. Raises ValueError."""
    from . import targets as T
    from .cli import _tonight
    from .trip import own_site, read_place
    first = dt.date.fromisoformat(start) if start else _tonight()
    last = dt.date.fromisoformat(end) if end else first + dt.timedelta(days=int(settings["plan"]["days"]) - 1)
    if not 0 <= (last - first).days < MAX_NIGHTS:
        raise ValueError(f"the last night must be 0 to {MAX_NIGHTS - 1} days after the first")
    if not 0 < months <= 120:
        raise ValueError("the months to look for eclipses must be more than 0 and at most 120")
    where = [read_place(p) for p in places] or own_site(settings["site"])
    if not where:
        raise ValueError("where are you going? Name a place (Luxor=25.69,32.64), or set your site in AstroProc's Site tab")
    return Trip(settings, lib, where, first, last, [T.resolve(n) for n in names or []], months, refresh)


# ============================================================================ what the trip needs
def _orbits(trip: Trip) -> Item:
    from . import catalogs as C
    st = C.status(trip.lib)
    there = all(v["fetched"] for v in st.values())
    oldest = min((v["fetched"] for v in st.values() if v["fetched"]), default=None)

    def get(polite):
        C.update(trip.lib, trip.settings["catalogs"], None, force=trip.refresh, fetch=polite.orbits)
    fresh = there and (dt.datetime.now(dt.timezone.utc) - oldest).total_seconds() / 3600 < float(trip.settings["catalogs"]["refresh_hours"])
    return Item("orbits", "", state=READY if there else MISSING, asked=oldest if there else None,
                note=", ".join(f"{k}: {v['count']}" for k, v in st.items()) if there else "What's up lists no comets or asteroids without them",
                requests=0 if fresh and not trip.refresh else 2, mb=0 if fresh and not trip.refresh else 2.0, get=get)


def _positions(trip: Trip, place: dict, tgt) -> Item:
    from astrocore import horizons as H

    from .plan import local_rows, quantities
    s = trip.at(place)
    step, quant, cache = int(s["plan"]["step_min"]), quantities(tgt), folder(trip.lib) / "horizons"
    t0, t1 = trip.span()
    params = H.observer_params(tgt.command, t0, t1, step, s["site"], quant)
    kept = H.find_kept(params, cache, 0.0)
    item = Item("positions", tgt.name, place["name"], READY if kept else MISSING, kept[1] if kept else None)
    if kept is None or trip.refresh:
        item.requests, item.mb = 1, (t1 - t0).total_seconds() / 60 / step * ROW_BYTES / 1e6
    if kept is None:
        rough = local_rows(tgt, t0, t0 + dt.timedelta(hours=1), step, trip.lib)
        item.note = ("until then worked out here, good to a few arcminutes" if rough else
                     "it can't be planned without them: it isn't in the orbit lists here")

    def get(polite):
        if trip.refresh and kept:                 # asked again: the kept answer stays until the new one is there
            kept[0].rename(kept[0].with_suffix(".old"))
        try:
            r = H.query(tgt.command, t0, t1, s["site"], step, float(s["general"]["timeout_s"]), cache, quantities=quant, fetch=polite.horizons)
        finally:
            old = kept[0].with_suffix(".old") if kept else None
            if old is not None and old.exists():
                if kept[0].exists():
                    old.unlink()
                else:
                    old.rename(kept[0])
        if not r["ok"]:
            raise OSError(r["error"])
    item.get = get
    return item


def _eclipses(trip: Trip, place: dict) -> Item:
    from . import eclipses as E
    from .sky import tzinfo_for
    s = trip.at(place)
    start = dt.datetime(trip.first.year, trip.first.month, trip.first.day, tzinfo=tzinfo_for(s["site"]["timezone"])) - dt.timedelta(days=1)
    end = start + dt.timedelta(days=30.44 * trip.months + trip.nights + 1)
    cache, timeout = folder(trip.lib) / "horizons", float(s["general"]["timeout_s"])
    found = E.find(start, end, s["site"], timeout, cache, fetch=no_network)
    lacks = sum(1 for e in found if e["visible"] is None)

    def get(polite):
        got = E.find(start, end, s["site"], timeout, cache, fetch=polite.horizons, pad_min=E.PAD_MIN)
        if any(e["visible"] is None for e in got):
            raise OSError("JPL Horizons didn't answer for every eclipse")
    return Item("eclipses", "", place["name"], MISSING if lacks else READY,
                note=f"{lacks} of {len(found)} not worked out for here" if lacks else f"{len(found)} in {trip.months:g} months",
                requests=4 * lacks, mb=0.12 * 4 * lacks, get=get)


def _sky_lack(tgt, settings: dict, lib: Path) -> list[float]:
    """The widths of the sky images that aren't here for a target that doesn't move; ValueError without gear setups."""
    from .framing import sky_fields, sky_image
    return [f for f in sky_fields(tgt, settings) if sky_image(tgt.ra, tgt.dec, f, settings["frame"], lib, offline=True)[0] is None]


def _sky(trip: Trip, tgt) -> Item:
    """The framing view's sky images for a target that doesn't move."""
    from .framing import sky_image
    fs = trip.settings["frame"]
    item = Item("sky", tgt.name)
    try:
        lack = _sky_lack(tgt, trip.settings, trip.lib)
    except ValueError as e:                    # no gear setups, or a mosaic that is none
        item.state, item.note = LATER, str(e)
        return item
    if not lack:
        item.state, item.note = READY, "for your gear setups as the settings frame them"
        return item

    def get(polite):
        for f in lack:
            img, notes = sky_image(tgt.ra, tgt.dec, f, fs, trip.lib, fetch=polite.picture)
            if img is None:
                raise OSError(notes[-1])
    item.note = "until then the framing view draws its chart without them"
    item.requests, item.mb, item.get = BANDS * len(lack), len(lack) * IMAGE_MB, get
    return item


def _weather(trip: Trip, place: dict, now: dt.datetime) -> Item:
    from . import weather as W
    ws = trip.settings["weather"]
    item = Item("weather", "", place["name"])
    if trip.first > (now + dt.timedelta(days=W.DAYS)).date():
        item.state, item.note = LATER, f"the forecast reaches {W.DAYS} days ahead: prepare again nearer the time"
        return item
    fc = W.forecasts([(place["lat"], place["lon"])], ws, trip.lib, offline=True, now=now)[0]
    if fc["hours"]:
        item.state, item.asked = READY, fc["asked"]

    def get(polite):
        r = W.forecasts([(place["lat"], place["lon"])], ws, trip.lib, fetch=polite.weather)[0]
        if r["note"]:
            raise OSError(r["note"])
    item.requests, item.mb, item.get = (1, 0.05, get) if fc["note"] else (0, 0.0, get)
    return item


def survey(trip: Trip, now: dt.datetime | None = None) -> list[Item]:
    """Everything the trip needs, with what is there already. It asks nothing of any service."""
    now = now or dt.datetime.now(dt.timezone.utc)
    items = [_orbits(trip)]
    for place in trip.places:
        items += [_positions(trip, place, t) for t in trip.targets if t.moving]
        items.append(_eclipses(trip, place))
        if trip.settings["weather"]["enabled"]:
            items.append(_weather(trip, place, now))
    return items + [_sky(trip, t) for t in trip.targets if not t.moving]


def lacking(rows: list[dict], settings: dict, lib: Path, day: dt.date) -> None:
    """Marks the targets of a What's up list (sky.json's) that need the network: row["lacks"] is "positions" for a comet or
    asteroid whose place is only worked out from its orbit, "sky images" for a target the framing view has no picture of."""
    from astrocore import horizons as H

    from . import targets as T
    from .plan import NEAR_DEG, quantities
    t0 = dt.datetime(day.year, day.month, day.day, 12, tzinfo=dt.timezone.utc)
    for row in rows:
        t = T.Target(**{k: v for k, v in row["target"].items() if v is not None})
        if t.kind in (T.COMET, T.ASTEROID):
            params = H.observer_params(t.command, t0, t0 + dt.timedelta(days=1), int(settings["plan"]["step_min"]), settings["site"], quantities(t))
            row["lacks"] = "" if H.find_kept(params, folder(lib) / "horizons", NEAR_DEG) else "positions"
        elif not t.moving:
            row["lacks"] = "sky images" if _sky_lack(t, settings, lib) else ""


# ============================================================================ fetching, and the list
def size(items: list[Item]) -> tuple[int, float]:
    """About how many requests and MB there are to fetch."""
    todo = [i for i in items if i.requests and i.get]
    return sum(i.requests for i in todo), round(max(sum(i.mb for i in todo), 0.1), 1) if todo else 0.0


def fetch(trip: Trip, items: list[Item], rep, polite: Polite) -> list[str]:
    """Gets what is missing (with refresh, everything), one at a time. Returns what went wrong; the rest is still got."""
    todo = [i for i in items if i.requests and i.get]
    n, mb = size(items)
    if not todo:
        rep.info("everything is there already")
        return []
    rep.info(f"about {n} request{'s' if n != 1 else ''} and {mb:.1f} MB to fetch, one at a time")
    wrong = []
    for k, item in enumerate(todo, 1):
        label = title(item)
        rep.progress(k - 1, len(todo), label)
        try:
            item.get(polite)
        except Exception as e:  # noqa: BLE001 - one service that fails leaves the rest to get
            wrong.append(f"{label}: {e}")
            rep.warning(f"{label} didn't come: {e}")
    rep.progress(len(todo), len(todo), "done")
    return wrong


def title(item: Item) -> str:
    return WORDS[item.what] + (f" of {item.name}" if item.name else "") + (f" at {item.place}" if item.place else "")


def _age(item: Item, now: dt.datetime) -> str:
    age = item.age_days(now)
    if age is None:
        return ""
    said = "today" if age < 1 else f"{age:.0f} day{'s' if round(age) != 1 else ''} ago"
    return f" (asked {said}{': prepare again nearer the time' if is_old(item, now) else ''})"


def text(trip: Trip, items: list[Item], now: dt.datetime) -> list[str]:
    """What is there and what isn't, by target and place."""
    n = trip.nights
    where = ", ".join(p["name"] for p in trip.places) or "no place"
    out = [f"{trip.first.isoformat()} to {trip.last.isoformat()} ({n} night{'s' if n != 1 else ''}): {where}", ""]
    for state, head in ((MISSING, "Missing"), (LATER, "Not now"), (READY, "Ready")):
        these = [i for i in items if i.state == state]
        if these:
            out += [head] + [f"  {title(i)}{_age(i, now)}" + (f": {i.note}" if i.note else "") for i in these] + [""]
    moving = [t.name for t in trip.targets if t.moving]
    if moving:
        out += [f"Sky images can't be fetched ahead for what moves ({', '.join(moving)}): the framing view draws its chart without one.", ""]
    out += ["Worked out here with no network at all: the planets, the Moon and its features, eclipse shooting plans and paths.",
            f"To take it to another computer, copy {folder(trip.lib)} to the same place in its photo library."]
    return out


def run(trip: Trip, out: Path, rep, check: bool = False, polite: Polite | None = None, now: dt.datetime | None = None) -> dict:
    """Prepares (or, with check, only looks) and writes prepare.txt and prepare.json into out."""
    from astrocore.events import write_json
    items = survey(trip, now)
    wrong: list[str] = []
    if not check:
        wrong = fetch(trip, items, rep, polite or Polite())
        trip.refresh = False
        items = survey(trip, now)
    now = now or dt.datetime.now(dt.timezone.utc)
    lines = text(trip, items, now)
    out.mkdir(parents=True, exist_ok=True)
    (out / "prepare.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = {"first": trip.first.isoformat(), "last": trip.last.isoformat(), "places": trip.places,
           "targets": [t.name for t in trip.targets], "checked_only": check, "items": [i.to_dict(now) for i in items],
           "failed": wrong, "folder": str(folder(trip.lib))}
    write_json(out / "prepare.json", res)
    for ln in lines:
        rep.say(ln)
    return {"status": "ok", "lines": lines, "result": res, "ready": sum(i.state == READY for i in items),
            "missing": sum(i.state == MISSING for i in items), "outputs": {"text": str(out / "prepare.txt"), "json": str(out / "prepare.json")}}
