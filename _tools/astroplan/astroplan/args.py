"""The command line's options, one function per command. The commands themselves are in cli.py."""
from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__
from .config import SKY_KINDS

TOOL = "astroplan"
STAGES = ["plan"]


def _site(sp) -> None:
    sp.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    sp.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")


def _config(sp) -> None:
    sp.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")


def _config_json(sp) -> None:
    _config(sp)
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")


def _set(sp) -> None:
    sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")


def _page(sp) -> None:
    """The page to print."""
    sp.add_argument("--paper", choices=["a4", "letter"], default=None, help="the paper of the page to print (default print.paper)")
    sp.add_argument("--with-coordinates", action="store_true",
                    help="put the site's coordinates on the page to print (default print.coordinates)")


def _common(sp, root_required: bool) -> argparse.ArgumentParser:
    """What `plan` and `run` take."""
    sp.add_argument("--root", type=Path, required=root_required, default=None, metavar="DIR",
                    help="photo library (plans go to its _processed/_plans/ folder)")
    sp.add_argument("--target", action="append", default=None, metavar="NAME",
                    help='a target: "C/2023 A3", "Jupiter", "Moon", "4 Vesta", "M 42", "NGC 7000" or RA,Dec '
                         "(repeatable; default: the watch list plan.targets)")
    sp.add_argument("--designation", action="append", default=None, metavar="NAME",
                    help="the same as --target (cometproc plan's option) (repeatable)")
    sp.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="first night (default: tonight)")
    sp.add_argument("--days", type=int, default=None, help="nights to plan (default plan.days)")
    _site(sp)
    sp.add_argument("--gear", action="append", default=None, metavar="NAME",
                    help="compare only this gear setup, by its name (repeatable; from the shared gear file)")
    sp.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the plan (one target only)")
    _config_json(sp)
    sp.add_argument("--overwrite", action="store_true",
                    help="write into the target's newest plan folder instead of a new one")
    _set(sp)
    sp.add_argument("--offline", action="store_true", help="ask nothing of JPL or the forecast: use what was fetched before (see prepare)")
    _page(sp)
    return sp


def _sky(sub) -> None:
    sk = sub.add_parser("sky", help="what's up on a night (or at --time), ranked for your gear")
    sk.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the list goes to its _processed/_plans/_sky/ folder)")
    sk.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    sk.add_argument("--time", default=None, metavar="HH:MM",
                    help="what's up at this local time (after midnight counts as the same night); default: the whole night")
    _site(sk)
    sk.add_argument("--kind", action="append", default=None, choices=SKY_KINDS,
                    help="list only this kind of target (repeatable; default sky.kinds)")
    sk.add_argument("--limit", type=int, default=None, help="how many targets sky.txt lists (default sky.limit)")
    sk.add_argument("--min-alt", type=float, default=None, help="lowest altitude that counts (default sky.min_altitude_deg)")
    sk.add_argument("--gear", action="append", default=None, metavar="NAME",
                    help="compare only this gear setup, by its name (repeatable; from the shared gear file)")
    sk.add_argument("--offline", action="store_true", help="don't download the orbit lists, use the last copy")
    sk.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the list")
    _config_json(sk)
    sk.add_argument("--overwrite", action="store_true", help="write into the newest sky folder instead of a new one")
    _set(sk)


def _frame(sub) -> None:
    fr = sub.add_parser("frame", help="each gear setup's field over a colour sky image of the target")
    fr.add_argument("--target", required=True, metavar="NAME", help='the target: "M 42", "NGC 7000", "Jupiter", "C/2023 A3", RA,Dec ...')
    fr.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the pictures go to its _processed/_plans/<target>/ folder)")
    fr.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    fr.add_argument("--time", default=None, metavar="HH:MM",
                    help="a moving target's position at this local time (default: its best time that night)")
    _site(fr)
    fr.add_argument("--gear", action="append", default=None, metavar="NAME",
                    help="draw only these gear setups (repeatable; the first is the one the mosaic is for)")
    fr.add_argument("--angle", type=float, default=None, help="camera angle in degrees from north through east (default frame.angle_deg)")
    fr.add_argument("--panels", default=None, metavar="CxR", help="mosaic columns x rows, or auto (default frame.panels)")
    fr.add_argument("--overlap", type=float, default=None, metavar="PCT", help="mosaic overlap in percent (default frame.overlap_pct)")
    fr.add_argument("--survey", default=None, choices=["auto", "panstarrs", "dss", "mellinger"], help="sky image survey (default frame.survey)")
    fr.add_argument("--filter", default=None, metavar="NAME",
                    help="also show what this filter does to the target's colours (your gear's or the built-in list's; default frame.filter)")
    fr.add_argument("--offline", action="store_true", help="don't download a sky image: use the cache, else draw without one")
    fr.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the pictures")
    _config_json(fr)
    fr.add_argument("--overwrite", action="store_true", help="write into the target's newest frame folder instead of a new one")
    _set(fr)


def _eclipses(sub) -> None:
    ec = sub.add_parser("eclipses", help="lunar and solar eclipses ahead, worked out for your site")
    ec.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the list goes to its _processed/_plans/_eclipses/ folder)")
    ec.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="from this day (default: today)")
    ec.add_argument("--months", type=float, default=24, help="how far ahead (default 24)")
    _site(ec)
    ec.add_argument("--offline", action="store_true", help="ask nothing of JPL: use what was fetched before (see prepare)")
    ec.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the list")
    _config_json(ec)
    ec.add_argument("--overwrite", action="store_true", help="write into the newest eclipses folder instead of a new one")
    _set(ec)


def _path(sub) -> None:
    pa = sub.add_parser("path", help="where to go for an eclipse: its path over the Earth, and places compared (offline)")
    pa.add_argument("day", nargs="?", metavar="DATE", help="the eclipse's date (YYYY-MM-DD, UT)")
    pa.add_argument("--date", default=None, metavar="YYYY-MM-DD", help="the same as DATE, as an option")
    pa.add_argument("--place", action="append", default=[], metavar="PLACE",
                    help="a place to compare: a saved site's name, or NAME=LAT,LON[,ELEV_M][,ZONE] (west negative; without "
                         "a time zone its times are UT). Repeatable; with none, your own site")
    pa.add_argument("--step", type=float, default=None, metavar="MIN", help="minutes between the points along the path (default eclipse_path.step_min)")
    pa.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the result goes to its _processed/_plans/_eclipses/ folder)")
    pa.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the result")
    _config_json(pa)
    pa.add_argument("--overwrite", action="store_true", help="write into the newest folder for that date instead of a new one")
    _set(pa)


def _highlights(sub) -> None:
    hl = sub.add_parser("highlights", help="the highlights ahead: close pairs, oppositions, elongations, meteor "
                                           "peaks, eclipses and bright comets, seen from your site")
    hl.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the calendar goes to its _processed/_plans/_highlights/ folder)")
    hl.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="from this day (default: today)")
    hl.add_argument("--ahead", type=int, default=None, metavar="DAYS",
                    help="how many days ahead, 1 to 120 (default highlights.days, 45)")
    _site(hl)
    hl.add_argument("--offline", action="store_true",
                    help="no internet: the comet list's last copy, and eclipses listed as possible")
    hl.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the calendar")
    _config_json(hl)
    hl.add_argument("--overwrite", action="store_true", help="write into the newest highlights folder instead of a new one")
    _set(hl)


def _moon(sub) -> None:
    mo = sub.add_parser("moon", help="when a feature of the Moon is well lit, or what is on its day-night line tonight")
    mo.add_argument("feature", nargs="*", metavar="FEATURE",
                    help='a crater, valley, range or sea: Copernicus, "Rupes Recta" (or "Straight Wall"); none: what is '
                         "on the day-night line on the night of --start")
    mo.add_argument("--feature", dest="named", default=None, metavar="NAME", help="the same as FEATURE, as an option")
    mo.add_argument("--tonight", action="store_true", help="what is on the day-night line tonight (the same as no FEATURE)")
    mo.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the result goes to its _processed/_plans/_moon/ folder)")
    mo.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="from this night (default: tonight)")
    mo.add_argument("--nights", type=int, default=None, help="how many nights ahead for a feature, 1 to 400 (default moon.nights)")
    mo.add_argument("--count", type=int, default=None, help="how many features to list for a night (default moon.count)")
    _site(mo)
    mo.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the result")
    _config_json(mo)
    mo.add_argument("--overwrite", action="store_true", help="write into the newest folder for this night instead of a new one")
    _set(mo)


def _shoot(sub) -> None:
    so = sub.add_parser("shoot", help="a shooting plan for the eclipse on one date (offline)")
    so.add_argument("--date", required=True, metavar="YYYY-MM-DD", help="the eclipse's date (local)")
    so.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the plan goes to its _processed/_plans/_eclipses/ folder)")
    _site(so)
    so.add_argument("--gear", default=None, metavar="NAME", help="the gear setup to shoot with (from the shared gear file)")
    so.add_argument("--f-ratio", type=float, default=None, help="focal ratio (default: the setup's focal length / aperture)")
    so.add_argument("--iso", type=float, default=None, help="ISO (default shoot.iso)")
    so.add_argument("--filter-nd", type=float, default=None, help="solar filter's optical density (default shoot.filter_nd)")
    so.add_argument("--clock-offset", default=None, metavar="+6m17s",
                    help="camera clock minus true time (camera fast: +); times are also given as the camera shows them")
    so.add_argument("--danjon", type=int, default=None, choices=[0, 1, 2, 3, 4],
                    help="expected brightness of a total lunar eclipse (Danjon L; default shoot.danjon)")
    _page(so)
    so.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the plan")
    _config_json(so)
    so.add_argument("--overwrite", action="store_true", help="write into the newest plan for that date instead of a new one")
    _set(so)


def _untracked(sub) -> None:
    un = sub.add_parser("untracked",
                        help="how long an untracked exposure can be before the stars trail "
                             "(the 500 and NPF rules)")
    un.add_argument("--setup", default=None, metavar="NAME",
                    help="a setup from the shared gear file: its focal length, f-number and the camera's pixel pitch")
    un.add_argument("--focal", type=float, default=None, metavar="MM", help="focal length in mm (instead of --setup)")
    un.add_argument("--fnumber", type=float, default=None, metavar="N",
                    help="f-number, f/2.8 is 2.8 (instead of --setup)")
    un.add_argument("--pixel-um", type=float, default=None, metavar="UM",
                    help="pixel pitch in um (instead of --setup)")
    un.add_argument("--dec", type=float, default=0.0, metavar="DEG",
                    help="declination of that part of the sky, in degrees (default 0, the celestial equator: "
                         "the worst case)")
    un.add_argument("--json", action="store_true",
                    help="JSON-lines events on stdout, the human lines on stderr")


def _weather(sub) -> None:
    we = sub.add_parser("weather", help="the night's weather at your site, hour by hour (Open-Meteo; off until weather.enabled is true)")
    we.add_argument("--root", type=Path, default=None, metavar="DIR", help="photo library (forecasts are kept in its _processed)")
    we.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    we.add_argument("--compare", action="store_true", help="your other saved sites too (AstroProc's Site tab)")
    _site(we)
    we.add_argument("--offline", action="store_true", help="don't ask for a forecast, use the last one")
    _config(we)
    we.add_argument("--json", action="store_true", help="JSON-lines events on stdout, the forecast on stderr")
    _set(we)


def _serve(sub) -> None:
    sv = sub.add_parser("serve", help="the live planner (AstroProc's Planner tab): JSON requests on stdin")
    sv.add_argument("--root", type=Path, default=None, metavar="DIR", help="photo library")
    _config(sv)
    _set(sv)


def _prepare(sub) -> None:
    pr = sub.add_parser("prepare", help="fetch ahead what a trip without internet will need, and say what is ready")
    pr.add_argument("--root", type=Path, required=True, metavar="DIR", help="photo library (everything is kept in its _processed)")
    pr.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the trip's first night (default: tonight)")
    pr.add_argument("--end", default=None, metavar="YYYY-MM-DD", help="its last night (default: plan.days nights from the first)")
    pr.add_argument("--place", action="append", default=[], metavar="PLACE",
                    help="where you'll be: a saved site's name, or NAME=LAT,LON[,ELEV_M][,ZONE] (west negative). Repeatable; with "
                         "none, your own site")
    pr.add_argument("--target", action="append", default=None, metavar="NAME", help="a target (repeatable; default: the watch list plan.targets)")
    pr.add_argument("--months", type=float, default=24, help="how far ahead to look for eclipses (default 24)")
    pr.add_argument("--check", action="store_true", help="only say what is ready and what is missing; asks nothing of any service")
    pr.add_argument("--refresh", action="store_true", help="fetch positions and lists again, though they are there (a comet's change)")
    pr.add_argument("--gear", action="append", default=None, metavar="NAME", help="sky images for this gear setup only (repeatable)")
    pr.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the list of what is ready")
    _config_json(pr)
    pr.add_argument("--overwrite", action="store_true", help="write into the newest folder for that night instead of a new one")
    _set(pr)


def _update(sub) -> None:
    up = sub.add_parser("update", help="download the comet and asteroid orbit lists from JPL again")
    up.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the lists go to its _processed/_calibration/astroplan/orbits/)")
    _config_json(up)
    _set(up)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Plan when and how to photograph comets, planets, the Moon, "
                                                      "asteroids and deep-sky objects.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path)
    _common(sub.add_parser("plan", help="when and how to photograph a target (JPL Horizons; needs internet once)"),
            root_required=False)
    run = _common(sub.add_parser("run", help="plan every target on the watch list (plan.targets) or --target ..."),
                  root_required=True)
    run.add_argument("--from", dest="start_stage", choices=STAGES, default=STAGES[0], help="first stage to run")
    for add in (_sky, _frame, _eclipses, _path, _highlights, _moon, _shoot, _untracked, _weather, _serve, _prepare, _update):
        add(sub)
    return p
