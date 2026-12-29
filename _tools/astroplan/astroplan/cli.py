"""Command-line entry point (also the contract a GUI wrapper uses).

Commands
  info                      describe this tool as JSON (stages, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  plan --target NAME        when and how to photograph a target from your site with your gear
                            (repeatable; default: the watch list, plan.targets)
  run --root DIR            plan every target on the watch list (or --target ...)
  sky                       what's up on a night (or at --time), ranked for your gear: planets, the Moon,
                            deep sky, comets and asteroids, meteor showers and close pairs
  update                    download the comet and asteroid orbit lists from JPL again
  eclipses                  lunar and solar eclipses in the coming months, worked out for your site
  shoot --date DATE         a shooting plan for the eclipse on that date: what to photograph when, the
                            filter on and off, exposures for your gear, times on your camera's clock
  frame --target NAME       each gear setup's field over a colour sky image of the target: any camera
                            angle (--angle), a mosaic grid (--panels, --overlap), image scale, sampling
  untracked --setup NAME    how long an untracked (fixed-tripod) exposure can be before the stars trail,
                            by the 500 rule and the NPF rule, for a gear setup or for --focal, --fnumber
                            and --pixel-um given directly; --dec for another part of the sky
  serve                     the live planner for AstroProc's Planner tab (JSON lines on stdin/stdout)

Targets: comets ("C/2023 A3", "12P", "C2020 F3 NEOWISE"), planets ("Jupiter"), the Moon, asteroids and
dwarf planets ("4 Vesta", "2024 YR4", "Pluto"), deep-sky objects ("M 42", "NGC 7000", "IC 434",
"Andromeda Galaxy") or a position ("83.82,-5.39", RA and Dec in degrees).

Common options
  --root DIR        photo library (plans go to <DIR>\\_processed\\_plans\\<target>\\)
  --target NAME     a target (repeatable)
  --start DATE      first night, YYYY-MM-DD (default: tonight)
  --days N          nights to plan
  --site LAT,LON    observing site (degrees; west negative)
  --gear NAME       compare only these of your gear setups (repeatable; names from the shared gear file)
  --config FILE     JSON settings (see init-config)
  --set S.K=V       change one setting
  --json            machine-readable events on stdout, one JSON object per line

Exit codes: 0 ok, 1 nothing to plan, 2 bad arguments, 4 a target failed (or no orbit list could be had).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path

from . import __version__
from astrocore import clitools, cover
from .config import SKY_KINDS, describe_settings, load_config, write_default_config

TOOL = "astroplan"
STAGES = ["plan"]
EXIT_OK, EXIT_NOTHING, EXIT_ARGS, EXIT_PAUSED, EXIT_FAILED = 0, 1, 2, 3, 4


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Target planning", "category": "planning",
        "description": "When and how to photograph a target from your site with your gear: comets, asteroids, "
                       "planets, the Moon and deep-sky objects. For every night: the dark hours it is up, how high, "
                       "the Moon, its brightness and size, which of your gear setups frames it best, exposure "
                       "limits for moving targets, and bright stars nearby (JPL Horizons for moving targets; "
                       "needs internet once).",
        "input": {"kind": "folder", "contains": "nothing is read: the photo library is where plans are written "
                                                "(_processed/_plans/)"},
        "default_out": "<library>/_processed/_plans/<target>/plan-<YYYY-MM-DD>_<YYYYMMDD-HHMM>_v<version>",
        "rerun_out": "every plan gets a new stamped folder (earlier plans are kept; --overwrite reuses the newest)",
        "stages": STAGES,
        "review_points": [],
        "commands": ["info", "init-config"] + STAGES + ["run", "sky", "frame", "eclipses", "path", "highlights", "moon", "shoot", "weather", "prepare",
                                                        "untracked", "update", "serve"],
        # a live, interactive view: AstroProc's Planner tab runs `serve` and speaks this protocol to it
        "interactive": {"command": "serve", "protocol": "astroplan/1", "title": "Planner"},
        "extra_commands": [
            {"name": "sky", "title": "What's up tonight",
             "description": "Every target worth photographing on a night (or at one time with --time) from your "
                            "site, ranked for your gear: planets, the Moon, deep-sky objects, comets and asteroids "
                            "(JPL's orbit lists, refreshed daily), plus meteor showers and close pairs.",
             "root": "optional", "outputs": "<library>/_processed/_plans/_sky/"},
            {"name": "frame", "title": "Framing preview",
             "description": "Each of your gear setups' fields over a colour sky image of the target (--target): "
                            "the camera angle (--angle, degrees from north through east), a mosaic grid "
                            "(--panels CxR or auto, --overlap), the image scale, sampling against the seeing, and "
                            "the panels' centres. Sky images from NASA's SkyView, CDS's hips2fits the backup (DSS2 or "
                            "Mellinger colour), downloaded once and cached; the Sun, Moon and planets drawn on them. With "
                            "--filter, the target's colours without and with it (approximate) and its curve.",
             "root": "optional", "outputs": "<library>/_processed/_plans/<target>/frame-<date>_..."},
            {"name": "eclipses", "title": "Eclipses ahead",
             "description": "Lunar and solar eclipses in the coming months (--months), worked out for your site: "
                            "type, contact times, how high the Moon or Sun is, how much of the Sun is covered "
                            "(JPL Horizons; needs internet once).",
             "root": "optional", "outputs": "<library>/_processed/_plans/_eclipses/"},
            {"name": "path", "title": "Where to go for an eclipse",
             "description": "For the eclipse on one date (--date): a solar one's path over the Earth, its centre line, "
                            "limits and how long totality or the ring lasts along it, as a table, a map and files for "
                            "other map programs (KML, GeoJSON); for a lunar one, a map of where all of it is seen. "
                            "Places (--place) are compared: a saved site, or a name with coordinates. Worked out "
                            "offline.",
             "root": "optional", "outputs": "<library>/_processed/_plans/_eclipses/"},
            {"name": "highlights", "title": "Highlights ahead",
             "description": "The coming weeks (--ahead, 45 days by default) seen from your site: close pairs of the Moon "
                            "and the planets, oppositions, Mercury's and Venus's greatest elongations, meteor shower "
                            "peaks, eclipses and comets forecast to be bright, each with whether and when it can be "
                            "seen in the dark. Worked out offline (eclipses confirmed and comets listed with internet).",
             "root": "optional", "outputs": "<library>/_processed/_plans/_highlights/"},
            {"name": "moon", "title": "The Moon's features",
             "description": "When a named crater, valley or range of the Moon is well lit, a low Sun over it, with the "
                            "Moon up at your site in a dark or twilight sky (--nights ahead); for one near the edge, the "
                            "nights when the Moon is tipped best towards it. With no name, what is on the Moon's "
                            "day-night line that night. A picture of the Moon marks them. Worked out offline.",
             "root": "optional", "outputs": "<library>/_processed/_plans/_moon/"},
            {"name": "shoot", "title": "Eclipse shooting plan",
             "description": "For the eclipse on one date (--date): what to photograph when, when the solar filter "
                            "comes off and goes back on, exposures for your gear setup and ISO (F. Espenak's guides, "
                            "bracketed), and every time also as your camera's clock shows it (--clock-offset). "
                            "Worked out offline.",
             "root": "optional", "outputs": "<library>/_processed/_plans/_eclipses/shoot-<date>_..."},
            {"name": "weather", "title": "The night's weather",
             "description": "Cloud, humidity, dew and wind hour by hour through a night at your site, and in words, from "
                            "Open-Meteo; --compare sets your other saved sites beside it. Off until weather.enabled is "
                            "true, because it sends each site's position, rounded to 0.1 degree, to that service, which "
                            "is free for non-commercial use only.",
             "root": "optional", "outputs": "nothing: the forecast is printed"},
            {"name": "prepare", "title": "Prepare for a trip",
             "description": "Fetch ahead what a place without internet will need, for the nights from --start to --end, each "
                            "--place and each --target: positions from JPL Horizons, the comet and asteroid lists, the "
                            "eclipses ahead, the framing view's sky images and, when it is switched on, the forecast; then "
                            "what is ready and what isn't. --check only looks, with no internet.",
             "root": "required", "outputs": "<library>/_processed/_plans/_prepared/, and what it fetches in "
                                            "<library>/_processed/_calibration/astroplan/"},
            {"name": "update", "title": "Update comet and asteroid lists",
             "description": "Download the comet and asteroid orbit lists from JPL's Small-Body Database again "
                            "(sky does it by itself once a day).",
             "root": "optional", "outputs": "<library>/_processed/_calibration/astroplan/orbits/"}],
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done", "session_done",
                   "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to plan", "2": "bad arguments", "4": "a target failed"},
        "requires": ["astrocore >= 1.64.0 (next to astroplan in _tools)"],
        "settings": describe_settings(),
        # the options that only set one setting for a run (#843): a GUI keeps them with the settings
        "setting_flags": {"--days": "plan.days", "--ahead": "highlights.days", "--count": "moon.count", "--nights": "moon.nights", "--step": "eclipse_path.step_min", "--kind": "sky.kinds", "--limit": "sky.limit",
                          "--min-alt": "sky.min_altitude_deg", "--survey": "frame.survey",
                          "--overlap": "frame.overlap_pct", "--filter": "frame.filter", "--iso": "shoot.iso",
                          "--filter-nd": "shoot.filter_nd", "--paper": "print.paper",
                          "--with-coordinates": "print.coordinates"},
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=TOOL, description="Plan when and how to photograph comets, planets, the Moon, "
                                                      "asteroids and deep-sky objects.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="describe this tool as JSON")
    ic = sub.add_parser("init-config", help="write default settings to a JSON file")
    ic.add_argument("file", type=Path)

    def page(sp):
        sp.add_argument("--paper", choices=["a4", "letter"], default=None, help="the paper of the page to print (default print.paper)")
        sp.add_argument("--with-coordinates", action="store_true",
                        help="put the site's coordinates on the page to print (default print.coordinates)")

    def common(sp, root_required: bool):
        sp.add_argument("--root", type=Path, required=root_required, default=None, metavar="DIR",
                        help="photo library (plans go to its _processed/_plans/ folder)")
        sp.add_argument("--target", action="append", default=None, metavar="NAME",
                        help='a target: "C/2023 A3", "Jupiter", "Moon", "4 Vesta", "M 42", "NGC 7000" or RA,Dec '
                             "(repeatable; default: the watch list plan.targets)")
        sp.add_argument("--designation", action="append", default=None, metavar="NAME",
                        help="the same as --target (cometproc plan's option) (repeatable)")
        sp.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="first night (default: tonight)")
        sp.add_argument("--days", type=int, default=None, help="nights to plan (default plan.days)")
        sp.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
        sp.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
        sp.add_argument("--gear", action="append", default=None, metavar="NAME",
                        help="compare only this gear setup, by its name (repeatable; from the shared gear file)")
        sp.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the plan (one target only)")
        sp.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
        sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
        sp.add_argument("--overwrite", action="store_true",
                        help="write into the target's newest plan folder instead of a new one")
        sp.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                        help="change one setting (repeatable; the value is JSON, else text)")
        sp.add_argument("--offline", action="store_true", help="ask nothing of JPL or the forecast: use what was fetched before (see prepare)")
        page(sp)
        return sp
    common(sub.add_parser("plan", help="when and how to photograph a target (JPL Horizons; needs internet once)"),
           root_required=False)
    run = common(sub.add_parser("run", help="plan every target on the watch list (plan.targets) or --target ..."),
                 root_required=True)
    run.add_argument("--from", dest="start_stage", choices=STAGES, default=STAGES[0], help="first stage to run")

    sk = sub.add_parser("sky", help="what's up on a night (or at --time), ranked for your gear")
    sk.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the list goes to its _processed/_plans/_sky/ folder)")
    sk.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    sk.add_argument("--time", default=None, metavar="HH:MM",
                    help="what's up at this local time (after midnight counts as the same night); default: the whole night")
    sk.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    sk.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    sk.add_argument("--kind", action="append", default=None, choices=SKY_KINDS,
                    help="list only this kind of target (repeatable; default sky.kinds)")
    sk.add_argument("--limit", type=int, default=None, help="how many targets sky.txt lists (default sky.limit)")
    sk.add_argument("--min-alt", type=float, default=None, help="lowest altitude that counts (default sky.min_altitude_deg)")
    sk.add_argument("--gear", action="append", default=None, metavar="NAME",
                    help="compare only this gear setup, by its name (repeatable; from the shared gear file)")
    sk.add_argument("--offline", action="store_true", help="don't download the orbit lists, use the last copy")
    sk.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the list")
    sk.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    sk.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    sk.add_argument("--overwrite", action="store_true", help="write into the newest sky folder instead of a new one")
    sk.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    fr = sub.add_parser("frame", help="each gear setup's field over a colour sky image of the target")
    fr.add_argument("--target", required=True, metavar="NAME", help='the target: "M 42", "NGC 7000", "Jupiter", "C/2023 A3", RA,Dec ...')
    fr.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the pictures go to its _processed/_plans/<target>/ folder)")
    fr.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    fr.add_argument("--time", default=None, metavar="HH:MM",
                    help="a moving target's position at this local time (default: its best time that night)")
    fr.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    fr.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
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
    fr.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    fr.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    fr.add_argument("--overwrite", action="store_true", help="write into the target's newest frame folder instead of a new one")
    fr.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    ec = sub.add_parser("eclipses", help="lunar and solar eclipses ahead, worked out for your site")
    ec.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the list goes to its _processed/_plans/_eclipses/ folder)")
    ec.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="from this day (default: today)")
    ec.add_argument("--months", type=float, default=24, help="how far ahead (default 24)")
    ec.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    ec.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    ec.add_argument("--offline", action="store_true", help="ask nothing of JPL: use what was fetched before (see prepare)")
    ec.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the list")
    ec.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    ec.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    ec.add_argument("--overwrite", action="store_true", help="write into the newest eclipses folder instead of a new one")
    ec.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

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
    pa.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    pa.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    pa.add_argument("--overwrite", action="store_true", help="write into the newest folder for that date instead of a new one")
    pa.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    hl = sub.add_parser("highlights", help="the highlights ahead: close pairs, oppositions, elongations, meteor "
                                           "peaks, eclipses and bright comets, seen from your site")
    hl.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the calendar goes to its _processed/_plans/_highlights/ folder)")
    hl.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="from this day (default: today)")
    hl.add_argument("--ahead", type=int, default=None, metavar="DAYS",
                    help="how many days ahead, 1 to 120 (default highlights.days, 45)")
    hl.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    hl.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    hl.add_argument("--offline", action="store_true",
                    help="no internet: the comet list's last copy, and eclipses listed as possible")
    hl.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the calendar")
    hl.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    hl.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    hl.add_argument("--overwrite", action="store_true", help="write into the newest highlights folder instead of a new one")
    hl.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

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
    mo.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    mo.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    mo.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the result")
    mo.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    mo.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    mo.add_argument("--overwrite", action="store_true", help="write into the newest folder for this night instead of a new one")
    mo.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    so = sub.add_parser("shoot", help="a shooting plan for the eclipse on one date (offline)")
    so.add_argument("--date", required=True, metavar="YYYY-MM-DD", help="the eclipse's date (local)")
    so.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the plan goes to its _processed/_plans/_eclipses/ folder)")
    so.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    so.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    so.add_argument("--gear", default=None, metavar="NAME", help="the gear setup to shoot with (from the shared gear file)")
    so.add_argument("--f-ratio", type=float, default=None, help="focal ratio (default: the setup's focal length / aperture)")
    so.add_argument("--iso", type=float, default=None, help="ISO (default shoot.iso)")
    so.add_argument("--filter-nd", type=float, default=None, help="solar filter's optical density (default shoot.filter_nd)")
    so.add_argument("--clock-offset", default=None, metavar="+6m17s",
                    help="camera clock minus true time (camera fast: +); times are also given as the camera shows them")
    so.add_argument("--danjon", type=int, default=None, choices=[0, 1, 2, 3, 4],
                    help="expected brightness of a total lunar eclipse (Danjon L; default shoot.danjon)")
    page(so)
    so.add_argument("--out", type=Path, default=None, metavar="DIR", help="folder for the plan")
    so.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    so.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    so.add_argument("--overwrite", action="store_true", help="write into the newest plan for that date instead of a new one")
    so.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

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

    we = sub.add_parser("weather", help="the night's weather at your site, hour by hour (Open-Meteo; off until weather.enabled is true)")
    we.add_argument("--root", type=Path, default=None, metavar="DIR", help="photo library (forecasts are kept in its _processed)")
    we.add_argument("--start", default=None, metavar="YYYY-MM-DD", help="the night (default: tonight)")
    we.add_argument("--compare", action="store_true", help="your other saved sites too (AstroProc's Site tab)")
    we.add_argument("--site", default=None, metavar="LAT,LON[,ELEV_M]", help="observing site (west negative)")
    we.add_argument("--site-name", default=None, metavar="NAME", help="use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site")
    we.add_argument("--offline", action="store_true", help="don't ask for a forecast, use the last one")
    we.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    we.add_argument("--json", action="store_true", help="JSON-lines events on stdout, the forecast on stderr")
    we.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    sv = sub.add_parser("serve", help="the live planner (AstroProc's Planner tab): JSON requests on stdin")
    sv.add_argument("--root", type=Path, default=None, metavar="DIR", help="photo library")
    sv.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    sv.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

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
    pr.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    pr.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    pr.add_argument("--overwrite", action="store_true", help="write into the newest folder for that night instead of a new one")
    pr.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")

    up = sub.add_parser("update", help="download the comet and asteroid orbit lists from JPL again")
    up.add_argument("--root", type=Path, default=None, metavar="DIR",
                    help="photo library (the lists go to its _processed/_calibration/astroplan/orbits/)")
    up.add_argument("--config", type=Path, default=None, metavar="FILE", help="JSON settings file")
    up.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    up.add_argument("--set", dest="sets", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="change one setting (repeatable; the value is JSON, else text)")
    return p


def _site_overrides(args, over: dict) -> None:
    """--site and --site-name into the settings overrides."""
    if getattr(args, "site", None) and getattr(args, "site_name", None):
        # two sites for one run: fill() would plan for the named one and drop the coordinates
        # without a word (#61), so say so instead of picking one
        raise ValueError("give --site or --site-name, not both")
    if getattr(args, "site", None):
        parts = [float(v) for v in str(args.site).split(",")]
        if len(parts) < 2:
            raise ValueError("--site needs LAT,LON")
        over.setdefault("site", {}).update(latitude=parts[0], longitude=parts[1])
        if len(parts) > 2:
            over["site"]["elevation_m"] = parts[2]
        over["site"]["name"] = ""       # coordinates on the command line win over a saved-site
                                        # name from the settings file (#61): an empty name keeps
                                        # astrocore.site.fill from replacing them with that site's
    if getattr(args, "site_name", None):
        over.setdefault("site", {})["name"] = args.site_name


def _sky_overrides(args, over: dict) -> None:
    """--days, --count, --nights, --kind, --limit and --min-alt into the settings overrides."""
    if getattr(args, "days", None):
        over.setdefault("plan", {})["days"] = args.days
    if getattr(args, "ahead", None):
        over.setdefault("highlights", {})["days"] = args.ahead
    for opt in ("count", "nights"):
        if getattr(args, opt, None) is not None:
            over.setdefault("moon", {})[opt] = getattr(args, opt)
    if getattr(args, "step", None) is not None:
        over.setdefault("eclipse_path", {})["step_min"] = args.step
    if getattr(args, "kind", None):
        over.setdefault("sky", {})["kinds"] = list(dict.fromkeys(args.kind))
    if getattr(args, "limit", None):
        over.setdefault("sky", {})["limit"] = args.limit
    if getattr(args, "min_alt", None) is not None:
        over.setdefault("sky", {})["min_altitude_deg"] = args.min_alt


def _frame_shoot_overrides(args, over: dict) -> None:
    """The frame command's options, the shooting options and the page to print into the settings overrides."""
    if getattr(args, "paper", None):
        over.setdefault("print", {})["paper"] = args.paper
    if getattr(args, "with_coordinates", False):
        over.setdefault("print", {})["coordinates"] = True
    for opt, key in (("angle", "angle_deg"), ("panels", "panels"), ("overlap", "overlap_pct"), ("survey", "survey"),
                     ("filter", "filter")):
        if getattr(args, opt, None) is not None and getattr(args, "command", "") == "frame":
            over.setdefault("frame", {})[key] = getattr(args, opt)
    for opt, key in (("iso", "iso"), ("f_ratio", "f_ratio"), ("filter_nd", "filter_nd"),
                     ("clock_offset", "clock_offset"), ("danjon", "danjon")):
        if getattr(args, opt, None) is not None:
            over.setdefault("shoot", {})[key] = getattr(args, opt)


def settings_from_args(args, rep=None) -> dict:
    """defaults < --config file < command-line options."""
    over: dict = {}
    _site_overrides(args, over)
    _sky_overrides(args, over)
    _frame_shoot_overrides(args, over)
    from astrocore.settings import apply_sets
    apply_sets(over, args.sets)
    s = load_config(args.config, over)
    if getattr(args, "gear", None):
        s["gear"]["use"] = [args.gear] if isinstance(args.gear, str) else list(args.gear)
    from .config import check
    check(s)
    from .config import IGNORED
    if IGNORED and rep is not None:
        rep.warning("settings no longer used: your gear setups come only from AstroProc's Gear tab",
                    items=list(IGNORED))
        IGNORED.clear()
    if getattr(args, "command", "") in ("plan", "run", "sky", "frame"):
        from . import gear as G
        G.setups(s)                       # NoGear (a ValueError) when there are no setups yet
    return s


def plan_folder(base: Path, start: dt.date, overwrite: bool) -> Path:
    """<base>\\plan-<start>_<YYYYMMDD-HHMM>_v<version>, a new one each time (-2, -3 ... within a minute);
    with overwrite the newest existing plan folder."""
    if overwrite and base.is_dir():
        olds = sorted((p for p in base.iterdir() if p.is_dir() and p.name.startswith("plan-")),
                      key=lambda p: p.stat().st_mtime)
        if olds:
            return olds[-1]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    out = base / f"plan-{start.isoformat()}_{stamp}_v{__version__}"
    n = 2
    while out.exists():
        out = base / f"plan-{start.isoformat()}_{stamp}-{n}_v{__version__}"
        n += 1
    return out


def _plan_inputs(args, rep):
    """(settings, start day, wanted targets) for a plan run, or the exit code when the arguments
    don't make one."""
    try:
        settings = settings_from_args(args, rep)
        start = dt.date.fromisoformat(args.start) if args.start else dt.date.today()
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    if args.root is not None and not args.root.is_dir():
        rep.error(f"folder not found: {args.root}")
        return EXIT_ARGS
    wanted = (args.target or []) + (args.designation or [])
    if not wanted:
        wanted = list(settings["plan"]["targets"] or [])
    if not wanted:
        rep.error('which target? --target "C/2023 A3" (or "M 42", "Jupiter" ...), or list them in plan.targets')
        return EXIT_NOTHING if args.command == "run" else EXIT_ARGS
    if args.out and len(wanted) > 1:
        rep.error("--out takes one target")
        return EXIT_ARGS
    return settings, start, wanted


def _resolve_targets(wanted: list[str]) -> tuple[list, list[str]]:
    """(the targets found, a message for each name that matched nothing)."""
    from . import targets as T
    resolved, bad = [], []
    for w in wanted:
        try:
            resolved.append(T.resolve(w))
        except T.UnknownTarget as e:
            bad.append(str(e))
    return resolved, bad


def _plan_one(t, out: Path, start: dt.date, settings: dict, rep, cache: Path, lib: Path, offline: bool):
    """Plan one target: (None, its outputs) when it worked, else (the exit code, None)."""
    from .plan import run_plan
    from .prepare import no_network
    rep.session_start(t.name, t.query, out, start.isoformat())
    rep.stage_start("plan", text=f"observing plan for {t.name} ({t.kind})")
    try:
        s = run_plan(t, start, int(settings["plan"]["days"]), settings, out, rep, cache, lib=lib, offline=offline,
                     fetch=no_network if offline else None)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"{t.name}: plan failed: {type(e).__name__}: {e}")
        rep.stage = None
        rep.session_done("failed", out)
        return EXIT_FAILED, None
    if s["status"] != "ok":
        rep.error(f"{t.name}: {s.get('error', s['status'])}")
        rep.stage = None
        rep.session_done("failed", out)
        return (EXIT_ARGS if s["status"] == "no_site" else EXIT_FAILED), None
    _write_session(out, t, s, settings, start)
    c = cover.pick(s["outputs"].get("images", []), ("best_night",))       # the run's cover (#212)
    rep.stage_done({k: s[k] for k in ("target", "kind", "nights", "observable", "best", "best_setup")},
                   {**s["outputs"], **({"cover": c} if c else {})})
    rep.session_done("ok", out)
    return None, s["outputs"]


def _plan_all(resolved: list, outs: list[Path], start: dt.date, settings: dict, rep, cache: Path, lib: Path,
              offline: bool = False) -> tuple[int, dict, list[str]]:
    """Plan each target: (the exit code, each target's outputs, every image made)."""
    worst = EXIT_OK if resolved else EXIT_ARGS
    done: dict = {}
    images: list[str] = []
    for t, out in zip(resolved, outs, strict=True):
        failed, outputs = _plan_one(t, out, start, settings, rep, cache, lib, offline)
        if failed is not None:
            worst = failed
            continue
        done[t.name] = outputs
        images += outputs["images"]
    return worst, done, images


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code = clitools.info_or_init(args, tool_info, write_default_config)
    if code is not None:
        return code

    if args.command == "serve":
        return serve_command(args)
    from astrocore.events import Reporter
    rep = Reporter(TOOL, json_mode=args.json)
    other = {"untracked": untracked_command, "eclipses": eclipses_command, "shoot": shoot_command,
             "sky": sky_command, "update": update_command, "frame": frame_command,
             "highlights": highlights_command, "moon": moon_command, "path": path_command, "weather": weather_command,
             "prepare": prepare_command}.get(args.command)
    if other is not None:
        return other(args, rep)
    return _plan_command(args, rep)


def _plan_command(args, rep) -> int:
    """The planning run (no subcommand): a plan for each target asked for."""
    got = _plan_inputs(args, rep)
    if isinstance(got, int):
        return got
    settings, start, wanted = got
    resolved, bad = _resolve_targets(wanted)
    lib = (args.root / settings["general"]["output_dirname"]) if args.root else Path.cwd()
    cache = lib / "_calibration" / TOOL / "horizons"
    outs = [args.out or plan_folder(lib / "_plans" / t.folder, start, args.overwrite) for t in resolved]
    rep.run_start(STAGES, args.root or Path.cwd(), lib / "_plans",
                  [{"session": t.name, "kind": t.kind, "out": str(o)} for t, o in zip(resolved, outs, strict=True)])
    for msg in bad:
        rep.error(msg)
    worst, done, images = _plan_all(resolved, outs, start, settings, rep, cache, lib, args.offline)
    if bad and worst == EXIT_OK:
        worst = EXIT_FAILED
    rep.run_done("ok" if worst == EXIT_OK else "error", {"plans": done, "images": images})
    return worst


def weather_command(args, rep) -> int:
    """The night's forecast at the site, and with --compare at the other saved sites (#1301). It writes no plan."""
    from . import weather as W
    from .sky import tzinfo_for
    try:
        settings = settings_from_args(args, rep)
        day = dt.date.fromisoformat(args.start) if args.start else _tonight()
        lib = _library(args, settings)
        site, ws = settings["site"], settings["weather"]
        if site.get("latitude") is None or site.get("longitude") is None:
            raise ValueError("the forecast needs your site: --site LAT,LON, or AstroProc's Site tab")
        if not ws["enabled"]:
            raise ValueError(f"the forecast is off. {W.SENT} To switch it on: --set weather.enabled=true, or the setting of that name")
        places = W.places_to_ask(site, args.compare)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    got = W.for_sites(places, day, settings, lib, args.offline)
    if rep.json_mode:
        rep.run_start(["weather"], "", "")            # it writes no files of its own
    human = sys.stderr if rep.json_mode else sys.stdout
    zones = [tzinfo_for(s.get("timezone") or "local") for s in places]
    print(f"The night of {day.isoformat()}", file=human)
    for w, tzi in zip(got, zones, strict=True):
        print("\n".join(["", *W.lines(w, tzi, ws["units"])]), file=human, flush=True)
    if rep.json_mode:
        rep.run_done("ok", {"sites": got})
    return EXIT_OK


def prepare_command(args, rep) -> int:
    """Fetch ahead what a trip without internet needs, and list what is ready (#1300): prepare.txt and prepare.json."""
    from . import prepare as P
    try:
        settings = settings_from_args(args, rep)
        trip = P.trip_for(settings, _library(args, settings), args.start, args.end, args.place,
                          args.target or settings["plan"]["targets"], args.months, args.refresh)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    first = trip.first.isoformat()
    out = args.out or _new_folder(trip.lib / "_plans" / "_prepared", first, "prepare", args.overwrite)
    name = f"trip {first} to {trip.last.isoformat()}"
    rep.run_start(["prepare"], args.root, out, [{"session": name, "out": str(out)}])
    rep.session_start(name, args.root, out, first)
    rep.stage_start("prepare", text=("what is ready for " if args.check else "preparing for ") + ", ".join(p["name"] for p in trip.places))
    try:
        s = P.run(trip, out, rep, check=args.check)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"prepare failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    rep.stage_done({"ready": s["ready"], "missing": s["missing"]}, s["outputs"])
    if s["result"]["failed"]:                  # what did come is kept, and the list names the rest
        return _session_failed(rep, out, EXIT_FAILED)
    rep.session_done("ok", out)
    rep.run_done("ok", s["outputs"])
    return EXIT_OK


def untracked_command(args, rep) -> int:
    """The 500 and NPF rules for one gear setup, or for numbers given on the command line."""
    from . import untracked as U
    try:
        focal, f_number, pixel_um, what = untracked_inputs(args)
        rule = U.exposures(focal, f_number, pixel_um, args.dec)
    except ValueError as e:
        rep.error(str(e))
        return EXIT_ARGS
    sky_part = "the celestial equator (the worst case)" if not args.dec else f"declination {args.dec:g} deg"
    if rep.json_mode:                             # the two events, and the three lines below on stderr
        rep.run_start(["untracked"], "", "")      # it writes no files: no root and no output folder
    human = sys.stderr if rep.json_mode else sys.stdout
    for line in (f"{what}, {sky_part}",
                 f"  500 rule: {rule['five_hundred_s']:.1f} s",
                 f"  NPF rule: {rule['npf_s']:.1f} s"):
        print(line, file=human, flush=True)
    if rep.json_mode:
        rep.run_done("ok", {**rule, "source": what})
    return EXIT_OK


def untracked_inputs(args) -> tuple[float, float, float, str]:
    """(focal length mm, f-number, pixel pitch um, a line naming where they came from)."""
    given = [args.focal, args.fnumber, args.pixel_um]
    if args.setup:
        if any(v is not None for v in given):
            raise ValueError("--setup takes the numbers from the gear file: drop --focal, --fnumber and --pixel-um")
        return untracked_from_setup(args.setup)
    if any(v is None for v in given):
        raise ValueError("--setup NAME, or all three of --focal, --fnumber and --pixel-um")
    return (float(args.focal), float(args.fnumber), float(args.pixel_um),
            f"{args.focal:g} mm, f/{args.fnumber:g}, {args.pixel_um:g} um pixels")


def untracked_from_setup(name: str) -> tuple[float, float, float, str]:
    """A setup from the shared gear file: its effective focal length (a reducer or Barlow included),
    its f-number, and its camera's pixel pitch."""
    from astrocore import gear as shared
    from . import gear as G
    g, where = G.shared_gear()
    if g is None:
        raise ValueError(f"the gear file can't be read: {where}")
    every = shared.setups(g, retired=True)               # a retired setup can still be named
    found = [s for s in every if s.name.casefold() == str(name).strip().casefold()]
    if not found:
        names = ", ".join(f"'{s.name}'" for s in every) or "none"
        raise ValueError(f"no setup '{name}' in the gear file ({where}); the setups there: {names}")
    s = found[0]
    if not s.aperture_mm:
        raise ValueError(f"setup '{s.name}' has no aperture in the gear file, so there is no f-number for it: "
                         f"pass --fnumber, or add the aperture in AstroProc's Gear tab")
    if not s.pixel_um:
        raise ValueError(f"the camera of setup '{s.name}' has no pixel pitch in the gear file: pass --pixel-um")
    focal, pixel = float(s.focal_mm), float(s.pixel_um)
    f_number = float(s.f_ratio)      # the gear file's own f-number rather than one worked out again here
    return focal, f_number, pixel, f"{s.name}: {focal:g} mm, f/{f_number:.1f}, {pixel:g} um pixels"


def _write_session(out: Path, t, s: dict, settings: dict, start: dt.date) -> None:
    from astrocore.events import write_json
    from .config import DEFAULTS
    changed = {f"{sec}.{k}": v for sec, items in settings.items() for k, v in items.items()
               if DEFAULTS.get(sec, {}).get(k) != v}
    write_json(out / "session.json", {"tool": TOOL, "version": __version__, "target": t.to_dict(),
                                      "first_night": start.isoformat(), "stages": STAGES,
                                      "made": dt.datetime.now().isoformat(timespec="seconds"),
                                      "settings_changed": changed, "outputs": s["outputs"]})


def _library(args, settings) -> Path:
    if args.root is not None and not args.root.is_dir():
        raise ValueError(f"folder not found: {args.root}")
    return (args.root / settings["general"]["output_dirname"]) if args.root else Path.cwd()


def sky_command(args, rep) -> int:
    try:
        settings = settings_from_args(args, rep)
        day = dt.date.fromisoformat(args.start) if args.start else _tonight()
        at = dt.time.fromisoformat(args.time) if args.time else None
        lib = _library(args, settings)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    label = day.isoformat() + (f"_{at.hour:02d}{at.minute:02d}" if at else "")
    out = args.out or _sky_folder(lib / "_plans" / "_sky", label, args.overwrite)
    name = f"sky {day.isoformat()}" + (f" {at.strftime('%H:%M')}" if at else "")
    rep.run_start(["sky"], args.root or Path.cwd(), out, [{"session": name, "out": str(out)}])
    rep.session_start(name, args.root or Path.cwd(), out, day.isoformat())
    rep.stage_start("sky", text=f"what's up {('at ' + at.strftime('%H:%M')) if at else 'on the night of'} {day.isoformat()}")
    from .whatsup import run_sky
    try:
        s = run_sky(settings, day, at, lib, out, rep, offline=args.offline)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"sky failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    if s["status"] != "ok":
        rep.error(s.get("error", s["status"]))
        return _session_failed(rep, out, EXIT_ARGS)
    from astrocore.events import write_json
    write_json(out / "session.json", {"tool": TOOL, "version": __version__, "command": "sky", "night": s["night"],
                                      "time": s["time"], "made": dt.datetime.now().isoformat(timespec="seconds"),
                                      "outputs": s["outputs"]})
    rep.stage_done({k: s[k] for k in ("night", "time", "candidates", "up", "top")}, s["outputs"])
    rep.session_done("ok", out)
    rep.run_done("ok", {"sky": s["outputs"], "images": s["outputs"]["images"]})
    return EXIT_OK


def _sky_folder(base: Path, label: str, overwrite: bool) -> Path:
    """The sky run's folder: with overwrite, the newest sky- folder there is; else a new stamped one."""
    if overwrite and base.is_dir() and any(p.name.startswith("sky-") for p in base.iterdir()):
        return sorted((p for p in base.iterdir() if p.name.startswith("sky-")), key=lambda p: p.stat().st_mtime)[-1]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    out = base / f"sky-{label}_{stamp}_v{__version__}"
    n = 2
    while out.exists():
        out = base / f"sky-{label}_{stamp}-{n}_v{__version__}"
        n += 1
    return out


def _session_failed(rep, out, code: int) -> int:
    """End the session and the run as failed; the exit code."""
    rep.stage = None
    rep.session_done("failed", out)
    rep.run_done("error", {})
    return code


def frame_command(args, rep) -> int:
    from . import targets as T
    try:
        settings = settings_from_args(args, rep)
        day = dt.date.fromisoformat(args.start) if args.start else _tonight()
        at = dt.time.fromisoformat(args.time) if args.time else None
        lib = _library(args, settings)
        t = T.resolve(args.target)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    out = args.out or _new_folder(lib / "_plans" / t.folder, day.isoformat(), "frame", args.overwrite)
    rep.run_start(["frame"], args.root or Path.cwd(), out, [{"session": t.name, "kind": t.kind, "out": str(out)}])
    rep.session_start(t.name, t.query, out, day.isoformat())
    rep.stage_start("frame", text=f"framing {t.name} with your gear")
    from .framing import run_frame
    first = settings["gear"]["use"][0] if settings["gear"]["use"] else None
    try:
        s = run_frame(t, day, at, settings, out, rep, lib, offline=args.offline, setup_name=first)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"frame failed: {type(e).__name__}: {e}")
        rep.stage = None
        rep.session_done("failed", out)
        rep.run_done("error", {})
        return EXIT_FAILED
    if s["status"] != "ok":
        rep.error(s.get("error", s["status"]))
        rep.stage = None
        rep.session_done("failed", out)
        rep.run_done("error", {})
        return EXIT_ARGS if s["status"] == "bad_setup" else EXIT_FAILED
    from astrocore.events import write_json
    write_json(out / "session.json", {"tool": TOOL, "version": __version__, "command": "frame", "target": t.name,
                                      "night": day.isoformat(), "time": args.time,
                                      "made": dt.datetime.now().isoformat(timespec="seconds"), "outputs": s["outputs"],
                                      "settings": settings["frame"]})
    for ln in s["text"]:
        rep.say(ln)
    r = s["result"]
    rep.stage_done({"target": t.name, "chosen": r["chosen"], "panels": len(r["panels"]),
                    "sky_image": (r["sky_image"] or {}).get("label"), "warnings": len(r["warnings"])}, s["outputs"])
    rep.session_done("ok", out)
    rep.run_done("ok", {"frame": s["outputs"], "images": s["outputs"]["images"]})
    return EXIT_OK


def _tonight() -> dt.date:
    """Before noon it is still last night's night."""
    now = dt.datetime.now()
    return (now - dt.timedelta(days=1)).date() if now.hour < 12 else now.date()


def update_command(args, rep) -> int:
    try:
        settings = settings_from_args(args, rep)
        lib = _library(args, settings)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    from . import catalogs
    out = catalogs.cache_dir(lib)
    rep.run_start(["update"], args.root or Path.cwd(), out, [])
    rep.stage_start("update", text="comet and asteroid orbits from JPL's Small-Body Database")
    res = catalogs.update(lib, settings["catalogs"], rep, force=True)
    ok = all(r["error"] is None for r in res.values())
    summary = {k: {"count": r["count"], "updated": r["updated"], "error": r["error"]} for k, r in res.items()}
    for k, r in res.items():
        if r["error"]:
            rep.error(f"{k}: {r['error']}")
    rep.stage_done(summary, {"orbits": str(out)})
    rep.run_done("ok" if ok else "error", {"orbits": str(out)})
    return EXIT_OK if ok else EXIT_FAILED


def _new_folder(base: Path, label: str, prefix: str, overwrite: bool) -> Path:
    if overwrite and base.is_dir():
        olds = sorted((p for p in base.iterdir() if p.name.startswith(prefix + "-")), key=lambda p: p.stat().st_mtime)
        if olds:
            return olds[-1]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    out = base / f"{prefix}-{label}_{stamp}_v{__version__}"
    n = 2
    while out.exists():
        out = base / f"{prefix}-{label}_{stamp}-{n}_v{__version__}"
        n += 1
    return out


def eclipses_command(args, rep) -> int:
    try:
        settings, d0, lib = _eclipse_inputs(args, rep)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    from .sky import tzinfo_for
    tzi = tzinfo_for(settings["site"].get("timezone", "local"))
    start = dt.datetime(d0.year, d0.month, d0.day, tzinfo=tzi)
    out = args.out or _new_folder(lib / "_plans" / "_eclipses", d0.isoformat(), "eclipses", args.overwrite)
    name = f"eclipses {d0.isoformat()} +{args.months:g} months"
    rep.run_start(["eclipses"], args.root or Path.cwd(), out, [{"session": name, "out": str(out)}])
    rep.session_start(name, args.root or Path.cwd(), out, d0.isoformat())
    rep.stage_start("eclipses", text=f"eclipses from {d0.isoformat()} for {args.months:g} months")
    try:
        ecl, images = _write_eclipses(args, settings, d0, start, lib, out, rep)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"eclipses failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    outputs = {"eclipses": str(out / "eclipses.txt"), "json": str(out / "eclipses.json"), "images": images}
    rep.stage_done({"count": len(ecl), "visible": sum(1 for e in ecl if e.get("visible")),
                    "unconfirmed": sum(1 for e in ecl if not e["confirmed"])}, outputs)
    rep.session_done("ok", out)
    rep.run_done("ok", outputs)
    return EXIT_OK


def highlights_command(args, rep) -> int:
    """The highlights ahead (#1251): highlights.txt and highlights.json."""
    try:
        settings, d0, lib = _eclipse_inputs(args, rep, "highlights")
        days = float(settings["highlights"]["days"])
        if not 1 <= days <= 120:
            raise ValueError("--ahead must be 1 to 120 days")
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    from .sky import tzinfo_for
    tzi = tzinfo_for(settings["site"].get("timezone", "local"))
    start = dt.datetime(d0.year, d0.month, d0.day, tzinfo=tzi)
    out = args.out or _new_folder(lib / "_plans" / "_highlights", d0.isoformat(), "highlights", args.overwrite)
    name = f"highlights {d0.isoformat()} +{days:g} days"
    rep.run_start(["highlights"], args.root or Path.cwd(), out, [{"session": name, "out": str(out)}])
    rep.session_start(name, args.root or Path.cwd(), out, d0.isoformat())
    rep.stage_start("highlights", text=f"highlights from {d0.isoformat()} for {days:g} days")
    from . import highlights as HL
    try:
        s = HL.run(settings, start, days, lib, out, rep, offline=args.offline)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"highlights failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    rep.stage_done({k: s[k] for k in ("count", "visible", "by_kind")}, s["outputs"])
    rep.session_done("ok", out)
    rep.run_done("ok", s["outputs"])
    return EXIT_OK


def moon_command(args, rep) -> int:
    """When a feature of the Moon is well lit, or what is on its day-night line (#1302): moon.txt, .json and .png."""
    from . import moon as M
    from .sky import tzinfo_for
    name = " ".join(args.feature).strip() or (args.named or "").strip()
    try:
        settings, day, lib = _eclipse_inputs(args, rep, "the Moon's features", tonight=True)
        if name and args.tonight:
            raise ValueError("give a FEATURE or --tonight, not both")
        if name:
            name = M.resolve(name)["name"]
        tzi = tzinfo_for(settings["site"].get("timezone", "local"))
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    from .framing import _safe
    out = args.out or _new_folder(lib / "_plans" / "_moon", day.isoformat(), _safe(name) if name else "moon", args.overwrite)
    label = f"{name or 'the Moon'} {day.isoformat()}"
    rep.run_start(["moon"], args.root or Path.cwd(), out, [{"session": label, "out": str(out)}])
    rep.session_start(label, args.root or Path.cwd(), out, day.isoformat())
    rep.stage_start("moon", text=f"{name}: when it is well lit" if name else f"the Moon on the night of {day.isoformat()}")
    try:
        s = M.run(settings, name, day, int(settings["moon"]["nights"]), tzi, out, rep)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"moon failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    rep.stage_done({k: s[k] for k in ("feature", "windows")}, s["outputs"])
    rep.session_done("ok", out)
    rep.run_done("ok", s["outputs"])
    return EXIT_OK


def path_command(args, rep) -> int:
    """An eclipse's path over the Earth, or where a lunar one is seen, and places compared (#1297)."""
    from . import trip as T
    try:
        settings = settings_from_args(args, rep)
        text = args.day or args.date
        if not text:
            raise ValueError("give the eclipse's DATE (YYYY-MM-DD): `astroplan eclipses` lists the ones ahead")
        day = dt.date.fromisoformat(text)
        lib = _library(args, settings)
        places = [T.read_place(p) for p in args.place] or T.own_site(settings["site"])
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    out = args.out or _new_folder(lib / "_plans" / "_eclipses", day.isoformat(), "path", args.overwrite)
    label = f"the eclipse of {day.isoformat()}"
    rep.run_start(["path"], args.root or Path.cwd(), out, [{"session": label, "out": str(out)}])
    rep.session_start(label, args.root or Path.cwd(), out, day.isoformat())
    rep.stage_start("path", text=f"where to see the eclipse of {day.isoformat()}")
    try:
        s = T.run(day, places, float(settings["eclipse_path"]["step_min"]), out, rep)
    except T.NoPath as e:
        rep.error(str(e))
        return _session_failed(rep, out, EXIT_NOTHING)
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"path failed: {type(e).__name__}: {e}")
        return _session_failed(rep, out, EXIT_FAILED)
    rep.stage_done({"kind": s["kind"], "type": s["type"], "places": len(s["places"])}, s["outputs"])
    rep.session_done("ok", out)
    rep.run_done("ok", s["outputs"])
    return EXIT_OK


def _eclipse_inputs(args, rep, what: str = "eclipses", tonight: bool = False) -> tuple[dict, dt.date, Path]:
    """The settings, the first day (with `tonight`, the night it is now) and the library for `eclipses`; ValueError
    without a site."""
    settings = settings_from_args(args, rep)
    d0 = dt.date.fromisoformat(args.start) if args.start else (_tonight() if tonight else dt.date.today())
    lib = _library(args, settings)
    if settings["site"].get("latitude") is None or settings["site"].get("longitude") is None:
        raise ValueError(f"{what} need your site: --site LAT,LON (west negative)")
    return settings, d0, lib


def _write_eclipses(args, settings: dict, d0: dt.date, start: dt.datetime, lib: Path, out: Path,
                    rep) -> tuple[list[dict], list]:
    """Find the eclipses, write eclipses.txt, eclipses.json and a chart for each one visible, and
    say the summary; (the eclipses, the charts)."""
    from . import eclipses as E
    from .whatsup import upcoming_eclipses
    tzi = start.tzinfo
    ecl = upcoming_eclipses(settings, start, float(args.months), lib, rep, offline=args.offline)
    out.mkdir(parents=True, exist_ok=True)
    images, lines = [], [f"Eclipses from {d0.isoformat()} for {args.months:g} months, seen from "
                            f"{settings['site']['latitude']:.3f}, {settings['site']['longitude']:.3f} "
                            f"(times {start.tzname()})", ""]
    for e in ecl:
        lines.append(E.describe(e, tzi))
        if e.get("visible"):
            img = E.chart(out / f"eclipse_{e['greatest'].astimezone(tzi):%Y-%m-%d}_{e['kind']}.png", e, tzi)
            if img:
                images.append(img)
    if not ecl:
        lines.append("No eclipses in this time.")
    lines += ["", "Contacts: lunar P1/P4 penumbra, U1/U4 umbra, U2/U3 totality; solar C1/C4 first and last "
                  "contact, C2/C3 totality or annularity. Charts for the eclipses visible from your site."]
    (out / "eclipses.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    from astrocore.events import write_json
    write_json(out / "eclipses.json", {"start": d0.isoformat(), "months": args.months, "site": settings["site"],
                                       "eclipses": [dict(E.jsonable(e, tzi), text=E.describe(e, tzi)) for e in ecl]})
    for ln in lines:
        rep.say(ln)
    return ecl, images


def _gear_pick(settings: dict) -> tuple[list, list]:
    """([the setup to shoot with] or [], every setup): --gear's first, else the only one."""
    from . import gear as G
    use = settings["gear"].get("use") or []
    try:
        all_ = G.all_setups(settings, retired=bool(use))      # a retired setup named in --gear still counts
    except G.NoGear:
        all_ = []
    return [s for s in all_ if s.name in use][:1] or (all_ if len(all_) == 1 else []), all_


def _shoot_setup(settings: dict) -> tuple[str, float, bool, float | None, tuple[float, float] | None]:
    """(name, focal ratio, fixed tripod, arcsec per pixel, field in degrees) of the setup to shoot with:
    --gear, else gear.use's first, else the only one; shoot.f_ratio (--f-ratio) overrides its ratio."""
    f_over = settings["shoot"].get("f_ratio")
    pick, all_ = _gear_pick(settings)
    if not pick:
        if f_over:
            return "(no gear setup)", float(f_over), False, None, None
        names = ", ".join(s.name for s in all_) or "none yet (AstroProc's Gear tab)"
        raise ValueError(f"which gear? --gear NAME (your setups: {names}), or --f-ratio N")
    s = pick[0]
    ratio = float(f_over) if f_over else (s.focal_mm / s.aperture_mm if s.aperture_mm else None)
    if not ratio:
        raise ValueError(f"'{s.name}' has no aperture in the gear file: give --f-ratio (the lens's f-number)")
    scale = 206.265 * s.pixel_um / s.focal_mm
    fov = (math.degrees(s.sensor_mm[0] / s.focal_mm), math.degrees(s.sensor_mm[1] / s.focal_mm))
    return s.name, ratio, s.mount == "fixed", scale, fov


def shoot_command(args, rep) -> int:
    from . import shoot as SH
    from .sky import tzinfo_for
    try:
        settings = settings_from_args(args, rep)
        day = dt.date.fromisoformat(args.date)
        lib = _library(args, settings)
        st = settings["site"]
        if st.get("latitude") is None or st.get("longitude") is None:
            raise ValueError("the plan needs your site: --site LAT,LON (west negative)")
        site = {"lat": float(st["latitude"]), "lon": float(st["longitude"]), "h": float(st.get("elevation_m") or 0)}
        name, ratio, fixed, scale, fov = _shoot_setup(settings)
        opt = settings["shoot"]
        offset = SH.parse_offset(opt.get("clock_offset"))
        tz = settings["site"].get("timezone", "local")
        tzi = None if str(tz).strip().lower() == "local" else tzinfo_for(tz)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        rep.error(f"bad arguments: {e}")
        return EXIT_ARGS
    out = args.out or _new_folder(lib / "_plans" / "_eclipses", day.isoformat(), "shoot", args.overwrite)
    label = f"eclipse shooting plan {day.isoformat()}"
    rep.run_start(["shoot"], args.root or Path.cwd(), out, [{"session": label, "out": str(out)}])
    rep.session_start(label, args.root or Path.cwd(), out, day.isoformat())
    rep.stage_start("shoot", text=f"the eclipse of {day.isoformat()} with '{name}' at f/{ratio:.1f}")
    try:
        plan = SH.make_plan(day, site, ratio, float(opt["iso"]), name, opt, tzi, offset, fixed, scale, fov)
    except SH.NoEclipse as e:
        rep.error(str(e))
        rep.stage = None
        rep.session_done("failed", out)
        rep.run_done("error", {})
        return EXIT_NOTHING
    except Exception as e:  # noqa: BLE001
        rep.crash(e, f"shooting plan failed: {type(e).__name__}: {e}")
        rep.stage = None
        rep.session_done("failed", out)
        rep.run_done("error", {})
        return EXIT_FAILED
    out.mkdir(parents=True, exist_ok=True)
    txt = SH.text(plan, tzi, day)
    (out / "shoot.txt").write_text(txt, encoding="utf-8")
    import csv
    with open(out / "shoot.csv", "w", newline="", encoding="utf-8") as fh:
        rows = SH.rows(plan, tzi)
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    from astrocore.events import write_json
    write_json(out / "shoot.json", SH.jsonable(plan, tzi, day))
    for w_ in plan.warnings:
        rep.warning(w_)
    for ln in txt.splitlines():
        rep.say(ln)
    outputs = {"plan": str(out / "shoot.txt"), "csv": str(out / "shoot.csv"), "json": str(out / "shoot.json"),
               **shoot_page(out, plan, tzi, day, settings, rep), "images": []}
    rep.stage_done({"kind": plan.kind, "type": plan.eclipse_type, "steps": len(plan.steps),
                    "warnings": len(plan.warnings)}, outputs)
    rep.session_done("ok", out)
    rep.run_done("ok", outputs)
    return EXIT_OK


def shoot_page(out: Path, plan, tzi, day: dt.date, settings: dict, rep) -> dict:
    """shoot.pdf, the plan on paper: {"print": its path}, or {} with a warning when it can't be made."""
    from . import printable as P
    try:
        return {"print": P.eclipse_pdf(out / "shoot.pdf", plan, tzi, day, settings["print"], settings["site"].get("name") or "")}
    except Exception as e:  # noqa: BLE001 - the plan itself is written; the page is an extra
        rep.warning(P.failed(e))
        return {}


def serve_command(args) -> int:
    import sys
    try:
        settings = settings_from_args(args)
        lib = _library(args, settings)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        sys.stdout.write(json.dumps({"event": "error", "message": f"bad arguments: {e}"}) + "\n")
        sys.stdout.flush()
        return EXIT_ARGS
    from .serve import Server
    return Server(settings, lib).run()
