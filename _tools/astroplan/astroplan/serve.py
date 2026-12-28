"""`astroplan serve`: the live planner behind AstroProc's Planner tab.

One process stays running and answers requests, one JSON object per line on stdin, with one JSON
object per line on stdout (protocol "astroplan/1"). Keeping it running means the catalogue,
the orbit lists and Python itself are loaded once, so a new list takes a fraction of a second.

On start it prints  {"event": "ready", "protocol": "astroplan/1", "version": "..."}.
Requests:           {"id": 7, "op": "...", ...}      answers: {"id": 7, "ok": true, "result": {...},
                                                               "messages": [...]}  or  {"id": 7, "ok": false, "error": "..."}
  hello                          site, gear setups, kinds, orbit-list status, the settings in use
  sky       night, time, kinds, gear, min_alt, limit, offline, set
                                 what's up (sky.json's content + "text" + "images")
  plan      target, start, days, gear, set
                                 one target's nights (plan.json's content + "text" + "images")
  frame     target, night, time, gear (first = the chosen setup), angle, panels, overlap, survey, filter, offline
                                 framing over a colour sky image (frame.json's content + "text" + "images")
  eclipses  start, months        eclipses for the site (with "text" lines)
  highlights start, days, offline
                                 the highlights ahead for the site (highlights.json's "events", each with "text")
  path      date, places, step  where to go for the eclipse on that date (path.json's content + "text" + "images"); a
                                 place is a saved site's name or "NAME=LAT,LON[,ELEV_M][,ZONE]"; none: the site
  print     what, paper, coordinates, ...
                                 a page to print, a PDF: "pdf" and "title". what "plan": the target's best night, with
                                 plan's keys; "shoot": the eclipse on date, at the site or at place (one of path's)
  weather   night, compare, offline
                                 the night's forecast at the site ("sites": one, and with compare the other saved ones
                                 too): "hours", "words", "note" when there is none. Nothing is asked for while
                                 weather.enabled is off
  prepare   start, end, places, targets, months, refresh
                                 what a trip without internet needs, and whether it is here: "items", "text", and how much
                                 there is to fetch ("requests", "mb"). It asks nothing of any service: the ordinary
                                 `prepare` command fetches. (sky with offline: each target's "lacks" says what needs it)
  moon      feature, start, nights
                                 when a feature of the Moon is well lit, or with none what is on the day-night line that
                                 night (moon.json's content + "text" + "images")
  features  query, limit         names of the Moon's features starting with / containing the text (for completion)
  names     query, limit         target names starting with / containing the text (for completion)
  update                         download the orbit lists now
  quit
`set` is {"section.key": value} on top of the settings the server was started with. Pictures are
written to a temporary folder (only the last few answers' are kept); "save to library" is the
ordinary `sky` / `plan` commands.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
import sys
import tempfile
import threading
import traceback
from pathlib import Path

from . import __version__

PROTOCOL = "astroplan/1"
KEEP = 6                       # answers whose pictures are kept


class _Collector:
    """A Reporter stand-in that keeps messages for the answer instead of printing them."""

    def __init__(self):
        self.messages: list[dict] = []

    def info(self, text):
        self.messages.append({"level": "info", "message": str(text)})

    def warning(self, text, items=None):
        msg = {"level": "warning", "message": str(text)}
        if items:
            msg["items"] = [str(i) for i in items]
        self.messages.append(msg)

    def say(self, text=""):
        pass

    error = warning


class Server:
    def __init__(self, settings: dict, lib: Path, out=None):
        self.base_settings = settings
        self.lib = lib
        self.out = out or sys.stdout
        self.tmp = Path(tempfile.mkdtemp(prefix="astroplan-live-"))
        self.answers: list[Path] = []
        self.lock = threading.Lock()
        self.names_cache: list[tuple[str, str]] | None = None

    # ------------------------------------------------------------------ plumbing
    def send(self, obj: dict) -> None:
        from astrocore.events import clean
        line = json.dumps(clean(obj), default=str) + "\n"
        with self.lock:
            self.out.write(line)
            self.out.flush()

    def folder(self, rid) -> Path:
        p = self.tmp / f"answer-{rid}-{dt.datetime.now():%H%M%S%f}"
        p.mkdir(parents=True, exist_ok=True)
        self.answers.append(p)
        while len(self.answers) > KEEP:
            shutil.rmtree(self.answers.pop(0), ignore_errors=True)
        return p

    def settings(self, req: dict) -> dict:
        from .config import check, merge
        s = copy.deepcopy(self.base_settings)
        over: dict = {}
        for key, val in (req.get("set") or {}).items():
            sec, _, name = key.partition(".")
            over.setdefault(sec, {})[name] = val
        if req.get("gear"):
            over.setdefault("gear", {})["use"] = list(req["gear"])
        if req.get("kinds"):
            over.setdefault("sky", {})["kinds"] = list(req["kinds"])
        if req.get("min_alt") is not None:
            over.setdefault("sky", {})["min_altitude_deg"] = float(req["min_alt"])
        if req.get("limit"):
            over.setdefault("sky", {})["limit"] = int(req["limit"])
        if over:
            s = merge(s, over)
        check(s)
        return s

    def run(self, stdin=None) -> int:
        stdin = stdin or sys.stdin
        self.send({"event": "ready", "protocol": PROTOCOL, "version": __version__})
        try:
            for line in stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    req = json.loads(line)
                except ValueError:
                    self.send({"id": None, "ok": False, "error": "not JSON"})
                    continue
                if req.get("op") == "quit":
                    self.send({"id": req.get("id"), "ok": True, "result": {}})
                    break
                if req.get("op") == "weather":          # a service may be slow: nothing else waits for it
                    threading.Thread(target=lambda r=req: self.send(self.handle(r)), daemon=True).start()
                    continue
                self.send(self.handle(req))
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        return 0

    def handle(self, req: dict) -> dict:
        rid, op = req.get("id"), req.get("op")
        rep = _Collector()
        fn = getattr(self, f"op_{op}", None)
        if fn is None:
            return {"id": rid, "ok": False, "error": f"unknown op '{op}'"}
        try:
            res = fn(req, rep)
        except Exception as e:  # noqa: BLE001 - every failure goes back to the GUI
            return {"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(limit=4), "messages": rep.messages}
        if isinstance(res, dict) and res.get("_error"):
            return {"id": rid, "ok": False, "error": res["_error"], "messages": rep.messages}
        return {"id": rid, "ok": True, "op": op, "result": res, "messages": rep.messages}

    # ------------------------------------------------------------------ operations
    def op_hello(self, req, rep) -> dict:
        from . import catalogs as C
        from . import filterview as FV
        from . import gear as G
        from .config import SKY_KINDS
        s = self.base_settings
        st = C.status(self.lib)
        try:
            gear, gear_error = [g.to_dict() for g in G.setups(dict(s, gear=dict(s["gear"], use=[])))], None
        except G.NoGear as e:
            gear, gear_error = [], str(e)
        return {"protocol": PROTOCOL, "version": __version__, "site": s["site"], "library": str(self.lib),
                "gear": gear, "gear_error": gear_error,
                "gear_use": list(s["gear"]["use"]),
                "gear_source": G.shared_gear(s)[1],
                "filters": FV.names(G.shared_gear(s)[0]),
                "kinds": SKY_KINDS, "sky": s["sky"],
                "plan": {k: s["plan"][k] for k in ("days", "min_altitude_deg", "targets")},
                "moon": {"nights": s["moon"]["nights"]}, "weather": {"enabled": s["weather"]["enabled"]},
                "frame": {k: s["frame"][k] for k in ("angle_deg", "overlap_pct", "panels", "survey", "filter")},
                "lists": {k: {"count": v["count"], "age_h": v["age_h"]} for k, v in st.items()}}

    def op_sky(self, req, rep) -> dict:
        from .cli import _tonight
        from .whatsup import run_sky
        s = self.settings(req)
        if float(s["sky"]["eclipse_months"]) > 0:      # live: only this night's eclipse (the Eclipses view has the rest)
            s["sky"]["eclipse_months"] = 1.5 / 30.44
        day = dt.date.fromisoformat(req["night"]) if req.get("night") else _tonight()
        at = dt.time.fromisoformat(req["time"]) if req.get("time") else None
        out = self.folder(req.get("id"))
        r = run_sky(s, day, at, self.lib, out, rep, offline=bool(req.get("offline")), weather_too=False)   # `weather` has it
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = json.loads((out / "sky.json").read_text(encoding="utf-8"))
        res["text"] = (out / "sky.txt").read_text(encoding="utf-8")
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        res["dark"] = _dark_window(s, day)
        if req.get("offline"):
            from .prepare import lacking
            lacking(res["targets"], s, self.lib, day)
        return res

    def op_prepare(self, req, rep) -> dict:
        from . import prepare as P
        s = self.settings(req)
        try:
            trip = P.trip_for(s, self.lib, req.get("start"), req.get("end"), [str(p) for p in req.get("places") or []],
                              [str(t) for t in req.get("targets") or []], float(req.get("months") or 24), bool(req.get("refresh")))
        except ValueError as e:                     # a place, a date or a target that doesn't read
            return {"_error": str(e)}
        now = dt.datetime.now(dt.timezone.utc)
        items = P.survey(trip, now)
        requests, mb = P.size(items)
        return {"items": [i.to_dict(now) for i in items], "text": "\n".join(P.text(trip, items, now)), "requests": requests, "mb": mb}

    def op_plan(self, req, rep) -> dict:
        from . import targets as T
        from .plan import run_plan
        from .prepare import no_network
        s = self.settings(req)
        try:
            t = T.resolve(req.get("target", ""))
        except T.UnknownTarget as e:
            return {"_error": str(e)}
        start = dt.date.fromisoformat(req["start"]) if req.get("start") else dt.date.today()
        days = int(req.get("days") or s["plan"]["days"])
        out = self.folder(req.get("id"))
        cache = self.lib / "_calibration" / "astroplan" / "horizons"
        r = run_plan(t, start, days, s, out, rep, cache, fetch=no_network if req.get("offline") else None, lib=self.lib, offline=True)   # `weather` asks for the forecast
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = json.loads((out / "plan.json").read_text(encoding="utf-8"))
        res["text"] = (out / "plan.txt").read_text(encoding="utf-8")
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        res["print"] = r["outputs"].get("print")
        return res

    def op_weather(self, req, rep) -> dict:
        """The night's forecast at the site, with "compare" at the other saved sites too (#1301)."""
        from . import weather as W
        from .cli import _tonight
        s = self.settings(req)
        site = s["site"]
        if site.get("latitude") is None or site.get("longitude") is None:
            return {"_error": "the forecast needs your site"}
        day = dt.date.fromisoformat(req["night"]) if req.get("night") else _tonight()
        got = W.for_sites(W.places_to_ask(site, bool(req.get("compare"))), day, s, self.lib, bool(req.get("offline")))
        return {"night": day.isoformat(), "sites": got, "units": s["weather"]["units"], "credit": W.CREDIT, "sent": W.SENT}

    def op_print(self, req, rep) -> dict:
        """The page to print for a target (what "plan", as op_plan) or an eclipse (what "shoot")."""
        sets = {**(req.get("set") or {}), "print.coordinates": bool(req.get("coordinates"))}
        if req.get("paper"):
            sets["print.paper"] = req["paper"]
        req = dict(req, set=sets)
        if req.get("what") == "shoot":
            res = self._shoot_page(req, rep)
        else:
            res = self.op_plan(req, rep)
            res = res if res.get("_error") else {"pdf": res.get("print"), "title": res.get("title"), "nights": len(res["best"])}
        if not res.get("_error") and not res.get("pdf"):
            why = next((m["message"] for m in rep.messages if "page to print" in m["message"]), "")
            return {"_error": why or "there is nothing to print: the target isn't up in the dark on any of these nights"}
        return res

    def _shoot_page(self, req, rep) -> dict:
        from . import shoot as SH
        from .cli import _shoot_setup, shoot_page
        from .sky import tzinfo_for
        s = self.settings(req)
        place = req.get("place")
        if place:                                      # one of Where to go, not the settings' site
            s["site"] = {**s["site"], "name": place["name"], "latitude": place["lat"], "longitude": place["lon"],
                         "elevation_m": place.get("h") or 0.0, "timezone": place.get("zone") or "UTC", "horizon": []}
        st = s["site"]
        if st.get("latitude") is None or st.get("longitude") is None:
            return {"_error": "the plan needs your site"}
        day = dt.date.fromisoformat(str(req.get("date")))
        tz = str(st.get("timezone") or "local")
        tzi = None if tz.strip().lower() == "local" else tzinfo_for(tz)
        try:
            name, ratio, fixed, scale, fov = _shoot_setup(s)
            opt = s["shoot"]
            plan = SH.make_plan(day, {"lat": float(st["latitude"]), "lon": float(st["longitude"]), "h": float(st.get("elevation_m") or 0)},
                                ratio, float(opt["iso"]), name, opt, tzi, SH.parse_offset(opt.get("clock_offset")), fixed, scale, fov)
        except ValueError as e:                        # no eclipse there, or no gear to plan it for
            return {"_error": str(e)}
        got = shoot_page(self.folder(req.get("id")), plan, tzi, day, s, rep)
        return {"pdf": got.get("print"), "title": f"Eclipse of {day.isoformat()}"}

    def op_frame(self, req, rep) -> dict:
        from . import targets as T
        from .cli import _tonight
        from .framing import run_frame
        sets = dict(req.get("set") or {})
        for key, name in (("angle", "angle_deg"), ("panels", "panels"), ("overlap", "overlap_pct"), ("survey", "survey"),
                          ("filter", "filter")):
            if req.get(key) is not None:
                sets[f"frame.{name}"] = req[key]
        s = self.settings(dict(req, set=sets))
        try:
            t = T.resolve(req.get("target", ""))
        except T.UnknownTarget as e:
            return {"_error": str(e)}
        day = dt.date.fromisoformat(req["night"]) if req.get("night") else _tonight()
        at = dt.time.fromisoformat(req["time"]) if req.get("time") else None
        out = self.folder(req.get("id"))
        first = (req.get("gear") or [None])[0]
        r = run_frame(t, day, at, s, out, rep, self.lib, offline=bool(req.get("offline")), setup_name=first)
        if r["status"] != "ok":
            return {"_error": r.get("error", r["status"])}
        res = dict(r["result"])
        res["text"] = "\n".join(r["text"])
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        return res

    def op_eclipses(self, req, rep) -> dict:
        from . import eclipses as E
        from .sky import tzinfo_for
        from .whatsup import upcoming_eclipses
        s = self.settings(req)
        tzi = tzinfo_for(s["site"].get("timezone", "local"))
        d0 = dt.date.fromisoformat(req["start"]) if req.get("start") else dt.date.today()
        start = dt.datetime(d0.year, d0.month, d0.day, tzinfo=tzi)
        ecl = upcoming_eclipses(s, start, float(req.get("months") or 24), self.lib, rep, bool(req.get("offline")))
        out = self.folder(req.get("id"))
        items = []
        for e in ecl:
            img = E.chart(out / f"eclipse_{e['greatest']:%Y%m%d}_{e['kind']}.png", e, tzi) if e.get("visible") else None
            items.append(dict(E.jsonable(e, tzi), text=E.describe(e, tzi), image=img))
        return {"eclipses": items}

    def op_highlights(self, req, rep) -> dict:
        from . import highlights as HL
        from .sky import tzinfo_for
        s = self.settings(req)
        tzi = tzinfo_for(s["site"].get("timezone", "local"))
        d0 = dt.date.fromisoformat(req["start"]) if req.get("start") else dt.date.today()
        start = dt.datetime(d0.year, d0.month, d0.day, tzinfo=tzi)
        days = max(1.0, min(120.0, float(req.get("days") or s["highlights"]["days"])))
        if s["site"].get("latitude") is None or s["site"].get("longitude") is None:
            return {"_error": "highlights need your site"}
        out = self.folder(req.get("id"))
        HL.run(s, start, days, self.lib, out, rep, offline=bool(req.get("offline")))
        res = json.loads((out / "highlights.json").read_text(encoding="utf-8"))
        return {"events": res["events"], "notes": res.get("notes") or [], "days": days}

    def op_path(self, req, rep) -> dict:
        from . import trip as T
        s = self.settings(req)
        try:
            places = [T.read_place(str(p)) for p in req.get("places") or []] or T.own_site(s["site"])
            out = self.folder(req.get("id"))
            r = T.run(dt.date.fromisoformat(str(req.get("date"))), places, float(req.get("step") or s["eclipse_path"]["step_min"]), out, rep)
        except ValueError as e:                     # no eclipse then, or a place that doesn't read
            return {"_error": str(e)}
        return {**json.loads((out / "path.json").read_text(encoding="utf-8")), "text": "\n".join(r["lines"]),
                "images": {Path(p).stem: p for p in r["outputs"]["images"]}}

    def op_moon(self, req, rep) -> dict:
        from . import moon as M
        from .cli import _tonight
        from .sky import tzinfo_for
        s = self.settings(req)
        if s["site"].get("latitude") is None or s["site"].get("longitude") is None:
            return {"_error": "the Moon's features need your site"}
        day = dt.date.fromisoformat(req["start"]) if req.get("start") else _tonight()
        nights = max(1, min(400, int(req.get("nights") or s["moon"]["nights"])))
        out = self.folder(req.get("id"))
        try:
            r = M.run(s, str(req.get("feature") or "").strip(), day, nights,
                      tzinfo_for(s["site"].get("timezone", "local")), out, rep)
        except M.UnknownFeature as e:
            return {"_error": str(e)}
        res = json.loads((out / "moon.json").read_text(encoding="utf-8"))
        res["text"] = "\n".join(r["lines"])
        res["images"] = {Path(p).stem: p for p in r["outputs"]["images"]}
        return res

    def op_features(self, req, rep) -> dict:
        from astrocore import moonfeatures as MF

        from . import moon as M
        q = " ".join(MF.plain(str(req.get("query", ""))).lower().split())
        names = [(f["name"], MF.plain(f["name"]).lower()) for f in MF.catalogue() if M.mean_view(f) > -M.REACH_DEG]
        starts = [n for n, low in names if low.startswith(q)]
        inside = [n for n, low in names if q in low and not low.startswith(q)]
        return {"names": (starts + inside)[:int(req.get("limit") or 30)]}

    def op_names(self, req, rep) -> dict:
        q = " ".join(str(req.get("query", "")).lower().split())
        names = self._names()
        starts = [n for n, low in names if low.startswith(q)]
        inside = [n for n, low in names if q in low and not low.startswith(q)]
        return {"names": (starts + inside)[:int(req.get("limit") or 30)]}

    def op_update(self, req, rep) -> dict:
        from . import catalogs as C
        res = C.update(self.lib, self.base_settings["catalogs"], rep, force=True)
        self.names_cache = None
        return {k: {"count": v["count"], "updated": v["updated"], "error": v["error"]} for k, v in res.items()}

    def _names(self) -> list[tuple[str, str]]:
        if self.names_cache is None:
            from astrocore import skycat

            from . import catalogs as C
            from .sky import PLANETS
            names = list(PLANETS) + ["Moon", "Pluto", "Ceres"]
            for o in skycat.catalogue():
                if o.messier:
                    names.append(f"M {o.messier}" + (f" {o.common[0]}" if o.common else ""))
                elif o.common:
                    names.append(f"{o.name} {o.common[0]}")
            for kind in ("comet", "asteroid"):
                b = C.load(self.lib, kind)
                if b is not None:
                    names += b.designations if kind == "comet" else b.names[:3000]
            seen, out = set(), []
            for n in names:
                if n not in seen:
                    seen.add(n)
                    out.append((n, n.lower()))
            self.names_cache = out
        return self.names_cache


def _dark_window(s: dict, day: dt.date) -> dict:
    """Sunset, dusk, dawn and sunrise (local ISO times) for the night, for the GUI's time slider."""
    from .sky import sun_alt, tzinfo_for
    tzi = tzinfo_for(s["site"].get("timezone", "local"))
    lat, lon = float(s["site"]["latitude"]), float(s["site"]["longitude"])
    t0 = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=tzi)
    ts = [t0 + dt.timedelta(minutes=5 * k) for k in range(288)]
    alts = [sun_alt(t, lat, lon) for t in ts]

    def first(cond):
        return next((ts[k].isoformat() for k in range(1, len(ts)) if cond(alts[k - 1], alts[k])), None)
    return {"sunset": first(lambda a, b: a > -0.8 >= b), "dusk": first(lambda a, b: a > -18 >= b),
            "dawn": first(lambda a, b: a <= -18 < b), "sunrise": first(lambda a, b: a <= -0.8 < b)}
