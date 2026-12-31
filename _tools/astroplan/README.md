# The planner (astroplan)

The planner answers the questions before a night out: what can I photograph tonight, when is a target
best, which of my gear setups suits it, how will it sit in the frame, and which eclipses are coming. It
works from your site and your gear, and ranks every target for them. It is for anyone deciding what to
point a camera at.

How each part works, with its sources and the tests that check it, is in
[How the planner works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Set your site** in AstroProc's **Site** tab: latitude, longitude, height and time zone [[1](#ref-astroplan-test_plan-test_site_from_the_shared_site_file)].
- **Describe your gear** in AstroProc's **Gear** tab: cameras, telescopes and lenses, reducers and
  Barlows, mounts, and setups built from them. The planner compares those setups, and takes gear only
  from there; with no setups, `plan` and `sky` stop and say so [[2](#ref-astroplan-gear-all_setups)]. A mount that doesn't track counts
  as a fixed tripod. A setup ticked **Retired** (or on a retired camera or optic) is left out, unless
  `--gear` names it.

## Quick start

**In AstroProc:** open the **Planner** tab. It shows what's up tonight at once, ranked for your gear; see
[The Planner tab](#the-planner-tab).

**From the command line**, in the `_tools/astroplan` folder:

| System | What's up tonight |
|---|---|
| Windows | `.venv\Scripts\python.exe -m astroplan sky --root "D:\Astrophotography"` |
| macOS and Linux | `.venv/bin/python -m astroplan sky --root /data/astro` |

**When it has worked**, the list is in `_processed/_plans/_sky/sky-<night>_<date and time>_v<version>/`,
with `sky.txt` to read and `sky_map.png` showing where everything is.

## What it answers

| Command | What it answers |
|---|---|
| `sky` | **What's up** on a night (`--start`, default tonight) or at one moment (`--time HH:MM`): every target worth photographing that is up, ranked for your gear, with the night's events. |
| `plan --target NAME` | **When to shoot a target**, night by night, and with which setup. Without `--target`, the watch list (`plan.targets`). |
| `frame --target NAME` | **How it sits in the frame:** every setup's field over a colour sky image, with mosaic panels. |
| `eclipses` | **Eclipses ahead** (`--months`, default 24), as seen from your site, with a chart of each. |
| `path DATE` | **Where to go for an eclipse:** its path over the Earth, on a map and as files for other map programs, and places compared (`--place`). |
| `shoot --date DATE` | **A shooting plan for one eclipse:** what to photograph when, the solar filter off and on, and exposures for your gear. |
| `highlights` | **What the coming weeks bring** (`--ahead`, default 45 days), seen from your site: close pairs, oppositions, meteor showers, eclipses and comets. |
| `moon FEATURE` | **When a feature of the Moon is well lit**, with the Moon up at your site. Without a name, what is on its day-night line that night. |
| `weather` | **The night's weather** at your site, hour by hour, and at your other saved sites with `--compare`. Off until you switch it on. |
| `prepare` | **Working without internet:** fetches ahead what a trip will need, and lists what is ready and what is missing. |
| `untracked` | **How long an untracked exposure can be** before the stars trail, by the 500 and NPF rules. |
| `run` | Plans every target on the watch list. |

Targets can be **comets** (`C/2023 A3`, `12P`, `C2020 F3 NEOWISE`), **planets** (`Jupiter`), **the Moon**,
**the Sun**, **asteroids and dwarf planets** (`4 Vesta`, `433 Eros`, `Pluto`), **deep-sky objects** (`M 42`,
`NGC 7000`, `IC 434`, `Andromeda Galaxy`) or a **position** (`83.82,-5.39`: right ascension and declination
in degrees) [[3](#ref-astroplan-targets-resolve)].

### Your horizon

Trees, houses or a hill hide part of the sky. Give the site a horizon profile, a list of azimuth and
altitude points, in AstroProc's Site tab or as `site.horizon` in the settings. A saved site's profile
comes with it. Between the points the horizon is a straight line, all the way round.

With a profile, `plan` and `sky` count a target as up only while it is above the profile as well as
above the lowest altitude:

- `plan` gives each night's hours behind your horizon (`blocked_hours` in plan.csv and plan.json), and
  its altitude chart shades the hidden part of the sky.
- `sky` leaves out targets that stay behind it, and gives each target's `hours_blocked` in sky.json.

### What's up

The sky list holds the planets, the Moon, deep-sky objects, comets and asteroids that are up in the dark
on that night [[4](#ref-astroplan-whatsup-run_sky)]:

- **Deep-sky objects:** every Messier object, every object with a common name, and other NGC and IC
  objects at least `sky.deepsky_min_size_arcmin` across and brighter than `sky.deepsky_max_mag`.
- **Comets and asteroids** from JPL's orbit lists, which are fetched again when they are a day old, so a
  newly found comet appears by itself. Those brighter than `sky.comet_max_mag` or `sky.asteroid_max_mag`
  tonight, and more than 15° from the Sun, are listed.
- **Your watch list** (`plan.targets`), always, marked `*`.
- **The night's events:** the Moon, meteor showers, close pairs of planets, the Moon and bright comets,
  and eclipses.

Each target gets a score, and 100 is the night's best. The score weighs how high the target is during
the best hours of the night, the Moon, how well your best setup frames it, and its brightness and
interest.

### When to shoot a target

`plan` works out, night by night [[5](#ref-astroplan-plan-run_plan)]:

- the dark hours the target is above `plan.min_altitude_deg` and clear of your horizon, how high it
  gets and which way to look;
- its brightness, size, distances and, for a moving target, its distance from the Sun in the sky;
- the Moon's light and distance;
- **which of your setups suits it best**, and how well each is sampled;
- for a moving target, the longest exposure before it trails, on a tracking mount and on a fixed
  tripod, and how often to re-centre it;
- bright stars nearby, as a place to start pointing.

### How it sits in the frame

`frame` draws every setup's field over a colour image of the sky around the target, at the camera angle
you set [[6](#ref-astroplan-framing-run_frame)]:

- **The camera angle** (`--angle`) is where the top of the frame points, in degrees from north through
  east. The thick edge of each field is its top.
- **A mosaic** for the first `--gear` setup: `--panels 3x2` (columns across, rows) or `auto` to cover the
  target, with `--overlap` in percent. The panels' centres are in `mosaic.csv`, and the angle that needs
  the fewest panels is named.
- **Readouts** for each setup: the field, the image scale, the sampling, and the target's size in pixels,
  with a warning when it is too small or too big for the frame.
- **The sky image** comes from NASA's SkyView, or CDS's hips2fits when SkyView has none. `--survey` picks
  the survey. A field is downloaded once and kept; `--offline` uses only what is kept.
- **A filter** (`--filter`, one of yours or of the built-in list) adds `filter.png`: a deep-sky target without and
  with it, over the filter's light curve, your camera's colours and the lines of nebulae and street lamps. The
  words beside it say what the filter keeps and dims, how much longer an exposure can get, and how much better the
  target stands out from the sky. The picture is approximate, the curve isn't
  [[how it works](HOW-IT-WORKS.md#a-filters-effect-on-the-colours)].
- **The Sun, the Moon and the planets** are drawn from real maps on a globe, as seen at that time: their
  size, phase, the face turned to us and the angle of their axis. The Sun is that day's picture from the
  Solar Dynamics Observatory, with a solar-filter warning.

### Eclipses

`eclipses` lists the lunar and solar eclipses ahead: the type, the contact times, how high the Moon or
the Sun is at each, and how much of the Sun is covered from your site [[7](#ref-astroplan-eclipses-find)]. Without the internet,
the possible eclipses are listed without their details, unless you [prepared for the trip](#prepare-for-a-trip). See [how the eclipse search works](HOW-IT-WORKS.md#eclipses)
for the shadow model used in lunar predictions.

`shoot` writes a timed plan for one eclipse, worked out offline [[8](#ref-astroplan-shoot-make_plan)]:

- **Solar, partial phases:** a frame every 5 minutes through the solar filter, with exposures for the
  filter's density (`--filter-nd`).
- **Total solar:** the camera's filter off a minute before second contact, for the diamond ring and
  Baily's beads; the chromosphere, prominences and corona bracketed; the filter back on 15 seconds after
  third contact. Totality's times are worked out with the Moon's real edge, whose mountains and valleys can
  end it several seconds sooner than a smooth Moon would [[9](#ref-astroplan-edge)].
- **Your eyes** keep their eclipse glasses on until totality has begun, and the plan has you put them back on
  5 seconds before it ends. Where totality is shorter than 20 seconds, or close to the limit of the path, where
  the mountains decide whether there is any, the plan never takes the glasses off, and says why.
- **Annular and partial solar:** the filter never comes off.
- **Lunar:** a frame every 10 minutes, with exposures following how deep the Moon is in the Earth's
  shadow, and totality bracketed around the brightness you expect (`--danjon`, 0 dark to 4 bright).
- **Your exposures:** for the setup's focal ratio and ISO 100, or for the `--f-ratio` and `--iso` that you give.
- **Your camera's clock:** with `--clock-offset` (camera minus true time), every time is also given as
  your camera will stamp it.

> **Safety:** never look at the Sun, or point a camera or telescope at it, without a proper solar filter.

### A page to take outdoors

`plan`, `run` and `shoot` also write a PDF to print, black on white so that it can be read under a red light
[[10](#ref-astroplan-printable)]:

- **`shoot.pdf`, one eclipse:** the contact times in large type, then every step with a square to tick, its time (and
  your camera's, with `--clock-offset`), the filter on or off in words, and the exposures. Steps that only do the last
  one again are one row of times. The warnings stand in a frame at the top, and the safety line is on every page. A long
  plan takes more pages, never smaller type.
- **`plan.pdf`, one target:** its best night on a page: when to shoot, its height through the night, the gear, the field
  as a line drawing and the calibration frames to take.

`--paper letter` is for US Letter; A4 is the default. The page gives your site's name but not its coordinates, because
people pass such pages on; `--with-coordinates` adds them.

### Where to go for an eclipse

`path` is for someone who can travel: it shows where an eclipse is seen, and compares places [[11](#ref-astroplan-path)]:

```
python -m astroplan path 2027-08-02 --root "D:\Astrophotography" --place "Luxor=25.69,32.64,80,Africa/Cairo" --place "Cadiz=36.53,-6.29"
```

- **A total, annular or hybrid solar eclipse:** the centre line and the northern and southern limits every `--step`
  minutes (10 by default), how long totality or the ring lasts there, the Sun's height and the path's width. They are in
  a table, on a map (`map.png`), and in `path.kml` and `path.geojson`, which map programs and phone apps open.
- **A lunar eclipse:** a map of where all of it is seen, and where some of it is.
- **Places** (`--place`, as many as you like): a saved site's name, or a name with its latitude and longitude, and its
  height and time zone if you like. For each: the contact times with the Moon's real edge, how long totality lasts, the
  Sun's height and direction, and how far the centre line and the nearest limit are. `places.png` is a map around them.
  With no `--place` it is your own site.
- **Times** at a place are in its own time zone. A place without one gets UT, and the text says so.
- **Outside the path** no time is given for taking a solar filter off, nor on the very limit, where the Moon's mountains
  decide whether there is totality.

`shoot` then plans the eclipse at the place you choose: `--site 25.69,32.64,80 --set site.timezone=Africa/Cairo`. It
works offline. See [how the path is worked out](HOW-IT-WORKS.md#where-to-go-for-an-eclipse).

### Highlights ahead

`highlights` lists what the coming weeks bring, seen from your site [[12](#ref-astroplan-highlights)]:

- **close pairs** of the Moon and the planets, closer than `highlights.close_pair_deg` (3°), at their closest;
- **oppositions** of Mars to Neptune, when a planet is opposite the Sun: up all night and at its biggest;
- **greatest elongations** of Mercury and Venus, their farthest from the Sun in the evening or morning sky;
- **meteor shower peaks**, from the same calendar as `sky`;
- **eclipses**, as `eclipses` lists them;
- **comets** forecast brighter than `highlights.comet_max_mag` (8) at their brightest, from JPL's orbit list
  when one has been downloaded. Their brightness is a forecast, and comets often differ from it by a magnitude
  or more.

Each says whether it can be seen from your site that night in the dark, and when: the hours its body is above
`highlights.min_altitude_deg` (10°) while the Sun is 12° below the horizon or more, or 6° for Mercury and
Venus, which are seen in twilight. Times are in the site's time zone, daylight saving time included. `--ahead`
sets how many days (45 by default, up to 120). It works offline: without the internet the eclipses are listed
as possible, and the comets come from the last orbit list downloaded.

```
python -m astroplan highlights --root "D:\Astrophotography" --ahead 60
```

### The Moon's features

A crater or a valley of the Moon stands out while the Sun is low over it: for a night or two after its sunrise,
and again before its sunset two weeks later. `moon` works out when that happens while the Moon is up at your site
[[13](#ref-astroplan-moon)]:

```
python -m astroplan moon Copernicus --root "D:\Astrophotography"
python -m astroplan moon --tonight --root "D:\Astrophotography"
```

- **With a feature's name:** the times in the next `--nights` (60 by default) when the Sun stands between
  `moon.sun_min_deg` (1°) and `moon.sun_max_deg` (10°) over it, the sky is at least as dark as `moon.darkness` asks
  (civil twilight), and the Moon is above `moon.min_altitude_deg` (15°) and your horizon profile. A part of a name
  is enough when it fits only one feature, and common names work too, such as "Straight Wall" for Rupes Recta.
- **A feature near the Moon's edge**, such as Mare Orientale, is seen well only when the Moon is tipped towards us
  there (libration). For one of those it also lists the five nights with the best view.
- **With no name, or `--tonight`:** the largest features on the Moon's day-night line when the Moon stands highest
  on the night of `--start`; `--count` sets how many (12 by default).
- **For scripts,** `--feature NAME` is the same as the name on its own.

`moon.png` is the Moon at the first of those times, north up, with the features marked. A star diagonal mirrors
that view. It all works offline. See [how the times are worked out](HOW-IT-WORKS.md#the-moons-features).

### The night's weather

`weather` gives the forecast for a night at your site, hour by hour and in words [[14](#ref-astroplan-weather)]: "Clear from 22:00
to 02:00. Dew likely from 01:00: use a dew heater."

It is off until you switch it on, because it sends something. With `weather.enabled` set to `true`, your site's latitude
and longitude, rounded to 0.1 degree (about 11 km), go to [Open-Meteo](https://open-meteo.com/), a forecast service that
is **free for non-commercial use only** [[15](#ref-open-meteo-terms)]. No name, height or time zone goes with them. As with any website, it also sees
your internet address, and its logs can hold the position for up to 90 days [[15](#ref-open-meteo-terms)].

```
python -m astroplan weather --root "D:\Astrophotography" --set weather.enabled=true
```

- **Then `sky` and `plan` show it too:** `sky` for its night, and `plan` for each of the best nights. The forecast
  reaches 16 days ahead; a night after that says so.
- **`--compare`** adds your other saved sites, each in its own time zone. Their positions are sent only then.
- **`weather.units`** is `metric`, or `us` for Fahrenheit and miles per hour.
- **It is kept for three hours** (`weather.refresh_hours`), without the position. With no network the last one is used,
  with the time it was asked for, and one older than a day is marked as old.
- **The ranking of targets doesn't change** with the weather.

How cloud, dew and wind become words is in [how the planner works](HOW-IT-WORKS.md#the-nights-weather).

### Prepare for a trip

A dark site often has no internet. `prepare` fetches ahead what the planner needs from it, for the places, nights and
targets of a trip [[16](#ref-astroplan-prepare)]:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m astroplan prepare --root "D:\Astrophotography" --start 2027-07-30 --end 2027-08-04 --place "Luxor=25.69,32.64,80,Africa/Cairo" --target "C/2023 A3" --target "M 42"` |
| macOS and Linux | `.venv/bin/python -m astroplan prepare --root /data/astro --start 2027-07-30 --end 2027-08-04 --place "Luxor=25.69,32.64,80,Africa/Cairo" --target "C/2023 A3" --target "M 42"` |

- **What it fetches:** each target's positions from JPL Horizons at each place, the comet and asteroid lists, the eclipses
  of the next `--months` (24), the framing view's sky images for your gear setups, and the forecast when it is
  [switched on](#the-nights-weather). A `--place` is a saved site's name or a name with coordinates; with none, it is
  your own site. With no `--target`, the watch list is used.
- **How much:** it says how many requests and megabytes there are before it starts, and asks for one thing at a time with a
  pause between, because the services are free and shared. Stopped half-way, it goes on from there the next time.
- **What is ready:** `prepare.txt` lists what is ready, what is missing and what can't be fetched yet, by target and place,
  with the age of each. A service that didn't answer is named, and the rest is still there. `--check` only makes this
  list and asks nothing of the internet.
- **A comet's place and brightness change.** Positions older than two weeks are marked. `--refresh` fetches positions and
  lists again, so run it once more shortly before you leave.
- **On another computer:** copy the folder that the list names, `_processed/_calibration/astroplan`, to the same place in
  that computer's photo library.

There, `plan`, `run`, `sky`, `frame`, `eclipses` and `highlights` take `--offline`, which asks nothing of the internet. A
plan can start on any night of the trip, and at a site up to half a degree from the place you prepared for; an eclipse
needs the same place. What wasn't prepared still works, with less: a comet's place is worked out from its orbit, and
the framing view draws its chart without a picture. See [how it works](HOW-IT-WORKS.md#preparing-for-a-trip).

### Untracked exposures

Without a tracking mount a star trails once the exposure is long enough. `untracked` gives the two usual
limits, for a setup from the gear file (`--setup NAME`) or for numbers you give (`--focal`, `--fnumber`,
`--pixel-um`) [[17](#ref-astroplan-untracked-npf)]:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m astroplan untracked --focal 24 --fnumber 2.8 --pixel-um 4.3 --dec 40` |
| macOS and Linux | `.venv/bin/python -m astroplan untracked --focal 24 --fnumber 2.8 --pixel-um 4.3 --dec 40` |

- The **500 rule** is 500 divided by the focal length, in seconds. It ignores the camera, so it is a
  rough limit [[18](#ref-price2017)].
- The **NPF rule** also uses the aperture and the pixel pitch, (35 x N + 30 x p) / f, with N the
  f-number, p the pixel pitch in micrometres and f the focal length in millimetres, so a fine-pitch camera
  behind a fast lens gets a shorter exposure [[18](#ref-price2017)].
- `--dec DEG` is the declination of that part of the sky. A star there moves cos(declination) times as
  fast, so its NPF exposure is that much longer. Without `--dec` the celestial equator is used, which is
  the worst case. The 500 rule does not use the declination [[17](#ref-astroplan-untracked-npf)].

`untracked` writes no files and reads no settings file, so it takes no `--config`: it prints the two
numbers. With `--json` they go in the `run_start` and `run_done` events as `five_hundred_s` and `npf_s`,
and the text goes to stderr [[17](#ref-astroplan-untracked-npf)]. For one particular target, the plan already works out `max_exp_fixed_s`.

## The Planner tab

The first time you open AstroProc's **Planner** tab, it starts the planner and keeps it running, so a
change answers in a fraction of a second [[19](#ref-astroplan-serve)]. It uses the planner's settings profile from the
Settings tab and your setups from the Gear tab, and starts again when you change either.

- **Top row:** the night, the gear setups to compare, and *Work offline* for no downloads. **Prepare for a
  trip…** [fetches ahead](#prepare-for-a-trip) what a place without internet will need: press **Check** for what is
  ready and what is missing, and **Prepare** to fetch the rest. While you work offline, a mark in *Kind* shows the targets
  whose positions or sky images aren't on your computer.
- **What's up:** the whole night, or one time with the slider. Tick the kinds of target and set the
  lowest altitude. The table is ranked as `sky` ranks it; below it are the sky map, the altitudes through
  the night, the events and the selected target. Double-click a target to plan it. **Field** keeps the
  targets that fit the best setup's field, need a mosaic, or are too small for it, from each target's
  `fill` in sky.json: its class (`fits` from a tenth of the field's short side up to all of it, `mosaic`
  beyond, `small` below, `unknown` without a size), the fraction of the short side and a mosaic's panels.
- **Target:** type a name, with suggestions, for its nights, its plan, the best night's altitudes and
  its field with your setups.
- **Eclipses:** the eclipses ahead, with a chart of each one you can see. **Where to go**, beside the chart, shows the
  selected eclipse's [path on a map](#where-to-go-for-an-eclipse) and compares the places you add. **Plan this place**
  makes the shooting plan for one, without saving it as a site.
- **Highlights:** the [highlights ahead](#highlights-ahead), with **Plan this**: a planet, the Moon's partner or
  a comet planned from its night in Target, What's up on a meteor shower's night, the Eclipses view for an
  eclipse.
- **Moon:** [a feature of the Moon](#the-moons-features) and the coming times it is well lit, or, with the box empty,
  what is on the day-night line that night.
- **Framing:** a target with your setups' fields, the camera angle, the panels, the overlap and a filter's effect.
- **Save to library** runs the ordinary command as a queued run, so the result is kept in
  `_processed/_plans` and shows up in Results.

## What it makes

```
<library>/_processed/_plans/
  _sky/sky-<night>[_HHMM]_<date and time>_v<version>/       what's up
    sky.txt, sky.csv, sky.json                              the list, every target, and all of it
    sky_map.png                                             the whole sky: zenith in the middle, north up
    tonight.png                                             the best targets' altitudes through the night
  _eclipses/eclipses-<start>_<date and time>_v<version>/   eclipses ahead, with a chart of each
  _eclipses/shoot-<date>_<date and time>_v<version>/       one eclipse's shooting plan
    shoot.txt, shoot.csv, shoot.json                        every step, for reading, a spreadsheet and programs
    shoot.pdf                                               the plan as pages to print
  _eclipses/path-<date>_<date and time>_v<version>/        where to go for one eclipse
    path.txt, path.csv, path.json, places.csv               the path and the places
    path.kml, path.geojson                                  the same for other map programs
    map.png, places.png                                     the whole path; around the places
  _highlights/highlights-<start>_<date and time>_v<version>/  the highlights ahead
    highlights.txt, highlights.json                         the calendar, and each event with when it's seen
  _moon/<feature or moon>-<start>_<date and time>_v<version>/  the Moon's features
    moon.txt, moon.json, moon.png                           the times, all of it, and the Moon with them marked
  <target>/plan-<first night>_<date and time>_v<version>/  one target's nights
    plan.txt, plan.csv, plan.json                           gear ranked, the best nights, every night
    best_night.png, field.png                               the best night's altitudes; the field with your setups
    plan.pdf                                                the best night as a page to print
  <target>/frame-<night>_<date and time>_v<version>/       framing preview
    framing.png, camera_<setup>.png                         every setup over the sky; each as its camera sees it
    filter.png                                              with a filter named: the target without and with it
    mosaic.csv, frame.txt, frame.json                       the panels' centres; the readouts and warnings
```

Every list and plan gets a folder of its own, and earlier ones are kept; `--overwrite` reuses the newest.
Downloads are kept in `_processed/_calibration/astroplan/`: JPL Horizons' answers, the orbit lists, and
the sky images.

## Other commands

- **`update`** downloads the comet and asteroid orbit lists now.
- **`serve`** is the live planner behind the Planner tab.
- **`init-config FILE`** writes every setting with its default.
- **`info`** describes the tool as JSON, for AstroProc.
- **`run --from plan`** does what `run` does: planning is its only stage. Every tool's `run` has the option.

Exit codes: 0 ok; 1 nothing to plan (an empty watch list); 2 bad arguments, an unknown target or no
site; 4 a target failed, or `update` couldn't reach JPL, or something `prepare` asked for didn't come.

## Options

The options of `sky`, written from the tool's own help:

<!-- options sky: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (the list goes to its _processed/_plans/_sky/ folder) |
| `--start YYYY-MM-DD` | The night (default: tonight) |
| `--time HH:MM` | What's up at this local time (after midnight counts as the same night); default: the whole night |
| `--site LAT,LON[,ELEV_M]` | Observing site (west negative) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site |
| `--kind {planet,moon,deep sky,comet,asteroid}` | List only this kind of target (repeatable; default sky.kinds) |
| `--limit LIMIT` | How many targets sky.txt lists (default sky.limit) |
| `--min-alt MIN_ALT` | Lowest altitude that counts (default sky.min_altitude_deg) |
| `--gear NAME` | Compare only this gear setup, by its name (repeatable; from the shared gear file) |
| `--offline` | Don't download the orbit lists, use the last copy |
| `--out DIR` | Folder for the list |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest sky folder instead of a new one |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
<!-- options sky: end -->

The options of `plan`:

<!-- options plan: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (plans go to its _processed/_plans/ folder) |
| `--target NAME` | A target: "C/2023 A3", "Jupiter", "Moon", "4 Vesta", "M 42", "NGC 7000" or RA,Dec (repeatable; default: the watch list plan.targets) |
| `--designation NAME` | The same as --target (cometproc plan's option) (repeatable) |
| `--start YYYY-MM-DD` | First night (default: tonight) |
| `--days DAYS` | Nights to plan (default plan.days) |
| `--site LAT,LON[,ELEV_M]` | Observing site (west negative) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one; not with --site |
| `--gear NAME` | Compare only this gear setup, by its name (repeatable; from the shared gear file) |
| `--out DIR` | Folder for the plan (one target only) |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the target's newest plan folder instead of a new one |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
| `--offline` | Ask nothing of JPL or the forecast: use what was fetched before (see prepare) |
| `--paper {a4,letter}` | The paper of the page to print (default print.paper) |
| `--with-coordinates` | Put the site's coordinates on the page to print (default print.coordinates) |
<!-- options plan: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.
Copy `astroplan_settings.example.json` to `astroplan_settings.json` in the tool's folder to make your own
settings file: AstroProc lists it as a profile, and git ignores it. A site given there,
with `--site` or with `--site-name`, replaces the Site tab's for the planner.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.output_dirname` | `"_processed"` | Results folder in the photo library (plans go to its _plans\ folder) |
| `general.timeout_s` | `30` | Wait this long for JPL Horizons (s) |

**`site`**

| Setting | Default | What it does |
|---|---|---|
| `site.latitude` | `null` | Observing site, degrees north (south is negative) |
| `site.name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `site.longitude` | `null` | Degrees east (west is negative) |
| `site.elevation_m` | `0.0` | Height above sea level (m) |
| `site.timezone` | `"local"` | Times in the plans: "local" (this computer's), an IANA name such as "America/New_York", or a fixed offset such as "UTC-5" |
| `site.horizon` | `[]` | What blocks the sky at the site, [[azimuth, altitude], ...] in degrees (azimuth from north through east): a target below it counts as hidden; empty = the saved site's profile (AstroProc's Site tab), else flat |

**`gear`**

| Setting | Default | What it does |
|---|---|---|
| `gear.use` | `[]` | Which of your gear setups to compare (names); empty = all of them |

**`plan`**

| Setting | Default | What it does |
|---|---|---|
| `plan.targets` | `[]` | Watch list: the targets `run` plans, e.g. ["C/2023 A3", "M 42", "Jupiter"] |
| `plan.days` | `14` | Nights to plan |
| `plan.step_min` | `20` | Time step through each night |
| `plan.min_altitude_deg` | `20` | A target counts as observable above this. Usually 0 to 80 deg. |
| `plan.darkness` | `"auto"` | "astronomical" (Sun below -18), "nautical" (-12), "civil" (-6); "auto": civil for the Moon and planets, nautical for comets brighter than magnitude 5, else astronomical. Choices: `"auto"`, `"astronomical"`, `"nautical"`, `"civil"`. |
| `plan.max_trail_px` | `1.5` | Longest exposure of a moving target: it may move this much against the stars... |
| `plan.seeing_arcsec` | `3.0` | ... or half the seeing, whichever is more |
| `plan.neighbour_deg` | `5` | List bright stars and planets within this distance (at least 2.5 fields) |
| `plan.check_planets` | `true` | Ask Horizons for the planets too (bright neighbours) |
| `plan.best_nights` | `3` | How many nights plan.txt describes |

**`sky`**

| Setting | Default | What it does |
|---|---|---|
| `sky.kinds` | `["planet", "moon", "deep sky", "comet", "asteroid"]` | Which kinds of target to list |
| `sky.min_altitude_deg` | `20` | A target counts as up above this. Usually 0 to 80 deg. |
| `sky.step_min` | `15` | Time step through the night |
| `sky.session_hours` | `3` | A night is rated by a target's best this-many hours (height x Moon) |
| `sky.limit` | `40` | How many targets sky.txt lists (sky.csv has all that are up) |
| `sky.per_kind` | `6` | ... and how many of each kind in its 'By kind' lines |
| `sky.map_labels` | `25` | How many of the best targets sky_map.png marks |
| `sky.deepsky_max_mag` | `10.0` | NGC/IC objects brighter than this (and big enough) are listed; every Messier and named object is listed anyway. Only when `sky.kinds` has `"deep sky"`. |
| `sky.deepsky_min_size_arcmin` | `3.0` | ... and at least this large. Only when `sky.kinds` has `"deep sky"`. |
| `sky.comet_max_mag` | `13.0` | Comets brighter than this tonight are listed. Only when `sky.kinds` has `"comet"`. |
| `sky.asteroid_max_mag` | `11.0` | Asteroids brighter than this tonight are listed. Only when `sky.kinds` has `"asteroid"`. |
| `sky.conjunction_deg` | `3.0` | Planets, the Moon and bright comets closer than this are a close pair |
| `sky.meteor_min_zhr` | `5` | Meteor showers with at least this ZHR are listed |
| `sky.eclipse_months` | `12` | List lunar and solar eclipses this many months ahead (0 = none; worked out with JPL Horizons, cached) |

**`highlights`**

| Setting | Default | What it does |
|---|---|---|
| `highlights.days` | `45` | How many days ahead (1 to 120) |
| `highlights.kinds` | `["close pair", "opposition", "greatest elongation", "meteor shower", "eclipse", "comet"]` | Which kinds of event to list |
| `highlights.close_pair_deg` | `3.0` | The Moon and the planets closer than this (degrees) are a close pair |
| `highlights.comet_max_mag` | `8.0` | Comets forecast brighter than this at their brightest are listed |
| `highlights.min_altitude_deg` | `10` | An event counts as seen when its body is this high in the dark (twilight for Mercury and Venus) |

**`eclipse_path`**

| Setting | Default | What it does |
|---|---|---|
| `eclipse_path.step_min` | `10` | How many minutes apart the points along the centre line are (1 to 60). Usually 1 to 60 min. |

**`moon`**

| Setting | Default | What it does |
|---|---|---|
| `moon.nights` | `60` | How many nights ahead to look for a feature (1 to 400). Usually 1 to 400. |
| `moon.sun_min_deg` | `1.0` | A feature counts as well lit with the Sun at least this high over it... Usually -1 to 20 deg. |
| `moon.sun_max_deg` | `10.0` | ... and at most this high (lower: longer shadows, a shorter time). Usually 1 to 45 deg. |
| `moon.min_altitude_deg` | `15` | The Moon counts as up above this. Usually 0 to 80 deg. |
| `moon.darkness` | `"civil"` | How dark the sky has to be: "civil" (Sun below -6), "nautical" (-12) or "astronomical" (-18). Choices: `"civil"`, `"nautical"`, `"astronomical"`. |
| `moon.count` | `12` | How many features on tonight's day-night line are listed, the largest first. Usually 1 to 40. |

**`print`**

| Setting | Default | What it does |
|---|---|---|
| `print.paper` | `"a4"` | "a4" or "letter" (US Letter). Choices: `"a4"`, `"letter"`. |
| `print.coordinates` | `false` | True puts your site's coordinates on it; without, only its name |

**`shoot`**

| Setting | Default | What it does |
|---|---|---|
| `shoot.iso` | `100` | ISO for the exposures |
| `shoot.f_ratio` | `null` | Focal ratio; None = the gear setup's focal length / aperture |
| `shoot.filter_nd` | `5.0` | The solar filter's optical density (5.0 for viewing film; 3.8-4.0 photo film) |
| `shoot.bracket_stops` | `1` | Whole stops either side of each exposure |
| `shoot.fastest_shutter_s` | `0.00025` | The camera's fastest shutter (1/4000 s) |
| `shoot.clock_offset` | `""` | The camera clock against true time, e.g. "+6m17s" (camera fast) or "-45s" |
| `shoot.setup_min` | `15` | Set up this long before the eclipse begins (min) |
| `shoot.partial_every_min` | `5` | A partial-phase frame every this many minutes |
| `shoot.lunar_every_min` | `10` | A lunar eclipse frame every this many minutes |
| `shoot.filter_off_before_s` | `60` | Total eclipse: the camera's filter comes off this long before C2 (s) |
| `shoot.filter_on_after_s` | `15` | ... and goes back on this long after C3 (s) |
| `shoot.edge_s` | `10` | Totality: chromosphere and prominences this long after C2 / before C3 (s) |
| `shoot.frame_overhead_s` | `1.0` | Time between frames of a bracket (s), for fitting brackets into totality |
| `shoot.danjon` | `2` | Expected brightness of a total lunar eclipse, Danjon L (0 dark - 4 bright). Choices: `0`, `1`, `2`, `3`, `4`. |
| `shoot.max_trail_px` | `1.5` | Lunar eclipse: longest exposure lets the Moon move this many pixels |

**`frame`**

| Setting | Default | What it does |
|---|---|---|
| `frame.survey` | `"auto"` | Sky image: "auto" (DSS2 colour for most fields, Mellinger's panorama from 8 deg), or one of "panstarrs" (hips2fits only), "dss", "mellinger". Choices: `"auto"`, `"panstarrs"`, `"dss"`, `"mellinger"`. |
| `frame.angle_deg` | `0.0` | Camera angle: where the top of the frame points, degrees from north through east (0: north up; 90: east up). Usually -360 to 360 deg. |
| `frame.panels` | `"1x1"` | Mosaic of the chosen setup: columns x rows ("3x2"), or "auto" to cover the target's catalogue size |
| `frame.overlap_pct` | `15` | Mosaic panels overlap by this share of a panel. Usually 0 to 60 %. Only when `frame.panels` is not `"1x1"`. |
| `frame.filter` | `""` | Also show what this filter does to the target's colours: a name from your gear or the built-in list; empty: none |
| `frame.margin` | `1.3` | The sky image reaches this many times past the largest field. Usually 1 to 4. |
| `frame.image_px` | `1200` | The sky image's size to download (pixels on a side) |
| `frame.labels` | `true` | Circle and name catalogue objects and bright stars (checks orientation) |
| `frame.timeout_s` | `60` | Wait this long for the sky image (s) |
| `frame.endpoints` | `[]` | Hips2fits servers (the backup) to try in turn; empty = CDS's two. Only when `frame.fallback` is `true`, or `frame.survey` is `"panstarrs"`. |
| `frame.fallback` | `true` | NASA's SkyView is asked first; when it gives no image, try CDS's hips2fits |

**`weather`**

| Setting | Default | What it does |
|---|---|---|
| `weather.enabled` | `false` | True asks Open-Meteo for it: your position goes there, rounded to 0.1 degree; the service is free for non-commercial use only |
| `weather.units` | `"metric"` | "metric" (Celsius, km/h) or "us" (Fahrenheit, mph). Choices: `"metric"`, `"us"`. Only when `weather.enabled` is `true`. |
| `weather.clear_pct` | `25` | An hour counts as clear with this much cloud or less (%). Usually 0 to 100 %. Only when `weather.enabled` is `true`. |
| `weather.dew_spread_c` | `2.5` | Dew is likely when the air is this close to its dew point (Celsius degrees). Usually 0 to 10. Only when `weather.enabled` is `true`. |
| `weather.gust_ms` | `8.0` | Gusts are mentioned from this speed (m/s). Usually 0 to 40 m/s. Only when `weather.enabled` is `true`. |
| `weather.refresh_hours` | `3` | Ask again when the forecast kept is older than this. Usually 1 to 24. Only when `weather.enabled` is `true`. |
| `weather.timeout_s` | `15` | Wait this long for the service (s). Only when `weather.enabled` is `true`. |

**`catalogs`**

| Setting | Default | What it does |
|---|---|---|
| `catalogs.refresh_hours` | `24` | Download the lists again when they are older than this |
| `catalogs.comet_max_q_au` | `8.0` | Comets with perihelion inside this distance (with a magnitude law) |
| `catalogs.asteroid_max_h` | `11.0` | Asteroids and dwarf planets brighter than this absolute magnitude H |
| `catalogs.timeout_s` | `60` | Wait this long for JPL (s) |
<!-- settings: end -->

## Limits

- **Accurate for planning, not for pointing a mount:** altitudes include the usual refraction, but leave
  out nutation and aberration, which are under a minute of arc [[20](#ref-astroplan-sky-refraction-2)].
- **Comets** are often a magnitude or more off their published brightness law, and their size is guessed
  from their brightness.
- **Deep-sky sizes** are the full extent in the catalogue, not the bright part; M 42 is listed at 90′.
- **Faint asteroids:** those fainter than absolute magnitude 11 aren't in the sky list, even during a
  close pass. `plan --target` works for any of them through Horizons.
- **The weather** is a forecast, and only when [switched on](#the-nights-weather): the ranking of targets doesn't know
  about clouds. Trees and houses are, once you give the site a [horizon profile](#your-horizon); without one the horizon is flat.
- **The planets' maps** in the framing preview show the right size, phase and face, but not tonight's
  weather or spots.
- **The sky images** are survey pictures for framing, not for measuring. They need the internet the
  first time a field is shown, or [prepared](#prepare-for-a-trip).

## Tests

From the `_tools/astroplan` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests` |

The tests use stand-ins for the online services, so they need no internet. The real downloads were checked
by hand.

## Credits

The deep-sky catalogue is OpenNGC, and the orbits are from JPL's Small-Body Database and Horizons. The
meteor showers are from the International Meteor Organization. The sky images are from SkyView and
hips2fits and the surveys behind them, and the planet and Moon maps from NASA missions and Solar System
Scope. The full credits, with their
licences, are in [`DATA-CREDITS.md`](../../DATA-CREDITS.md) and `astroplan/data/maps/CREDITS.txt`.

## References

1. <a id="ref-astroplan-test_plan-test_site_from_the_shared_site_file"></a>Tests: [`astroplan/tests/test_plan.py, test_site_from_the_shared_site_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L377); [`astroplan/tests/test_plan.py, test_plan_needs_site`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L278).
2. <a id="ref-astroplan-gear-all_setups"></a>Code: [`astroplan/gear.py, all_setups`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L89). Test: [`astroplan/tests/test_plan.py, test_shared_gear_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L220).
3. <a id="ref-astroplan-targets-resolve"></a>Code: [`astroplan/targets.py, resolve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/targets.py#L96). Test: [`astroplan/tests/test_plan.py, test_resolve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L67).
4. <a id="ref-astroplan-whatsup-run_sky"></a>Code: [`astroplan/whatsup.py, run_sky`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/whatsup.py#L487) and [`astroplan/catalogs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/catalogs.py). Tests: [`astroplan/tests/test_sky.py, test_sky_night`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L154); [`astroplan/tests/test_sky.py, test_orbit_lists_update_cache_and_parse`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L111).
5. <a id="ref-astroplan-plan-run_plan"></a>Code: [`astroplan/plan.py, run_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/plan.py#L409). Tests: [`astroplan/tests/test_plan.py, test_comet_plan_end_to_end`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L252); [`astroplan/tests/test_plan.py, test_deep_sky_plan_offline`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L283).
6. <a id="ref-astroplan-framing-run_frame"></a>Code: [`astroplan/framing.py, run_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/framing.py#L592) and [`astroplan/discs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/discs.py). Tests: [`astroplan/tests/test_frame.py, test_run_frame_over_a_sky_image`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_frame.py#L129); [`astroplan/tests/test_frame.py, test_moon_map_faces_us_and_is_lit_toward_the_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_frame.py#L267).
7. <a id="ref-astroplan-eclipses-find"></a>Code: [`astroplan/eclipses.py, find`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/eclipses.py#L276). Tests: [`astroplan/tests/test_live.py, test_candidates_find_known_eclipses`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L121); [`astroplan/tests/test_live.py, test_find_with_stand_in_and_offline`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L152).
8. <a id="ref-astroplan-shoot-make_plan"></a>Code: [`astroplan/shoot.py, make_plan`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/astroplan/shoot.py#L505). Tests: [`astroplan/tests/test_shoot.py, test_total_2024_dallas`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_shoot.py#L95); [`astroplan/tests/test_shoot.py, test_annular_2023_albuquerque_keeps_the_filter_on`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_shoot.py#L127).
9. <a id="ref-astroplan-edge"></a>Code: [`astroplan/edge.py, contacts`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/astroplan/edge.py#L78) and [`astroplan/shoot.py, with_real_edge`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/astroplan/shoot.py#L226). Tests: [`astroplan/tests/test_edge.py, test_never_glasses_off_outside_totality`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L73) and [`astroplan/tests/test_edge.py, test_short_totality_keeps_the_glasses_on`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L97).
10. <a id="ref-astroplan-printable"></a>Code: [`astroplan/printable.py, eclipse_pdf`](https://github.com/mayersjd/AstroProc/blob/4fb790bec2dad9c9e826f3c9a270b5fd7645c60e/_tools/astroplan/astroplan/printable.py#L219) and [`target_pdf`](https://github.com/mayersjd/AstroProc/blob/4fb790bec2dad9c9e826f3c9a270b5fd7645c60e/_tools/astroplan/astroplan/printable.py#L319). Tests: [`astroplan/tests/test_printable.py`](https://github.com/mayersjd/AstroProc/blob/4fb790bec2dad9c9e826f3c9a270b5fd7645c60e/_tools/astroplan/tests/test_printable.py).
11. <a id="ref-astroplan-path"></a>Code: [`astroplan/shadow.py, path`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L185), [`limits`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L119) and [`centre`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L83); [`astroplan/trip.py, at_place`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/trip.py#L185) and [`moon_up`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/trip.py#L242); [`astroplan/landmap.py`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/landmap.py). Tests: [`astroplan/tests/test_path.py`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/tests/test_path.py).
12. <a id="ref-astroplan-highlights"></a>Code: [`astroplan/highlights.py, find`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L286), [`close_pairs`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L90), [`oppositions`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L134), [`greatest_elongations`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L166) and [`seen_from`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L256). Tests: [`astroplan/tests/test_highlights.py`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/tests/test_highlights.py).
13. <a id="ref-astroplan-moon"></a>Code: [`astroplan/moon.py, windows`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L109), [`best_tilts`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L143) and [`tonight`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L171). Tests: [`astroplan/tests/test_moon.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/tests/test_moon.py).
14. <a id="ref-astroplan-weather"></a>Code: [`astroplan/weather.py, words`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L196), [`url`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L38) and [`forecasts`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L117). Tests: [`astroplan/tests/test_weather.py`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/tests/test_weather.py).
15. <a id="ref-open-meteo-terms"></a>Open-Meteo, "Terms and Privacy", [open-meteo.com/en/terms](https://open-meteo.com/en/terms).
16. <a id="ref-astroplan-prepare"></a>Code: [`astroplan/prepare.py, survey`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L274), [`Polite`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L62) and [`fetch`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L310). Tests: [`astroplan/tests/test_prepare.py`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/tests/test_prepare.py).
17. <a id="ref-astroplan-untracked-npf"></a>Code: [`astroplan/untracked.py, npf`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/untracked.py#L28) and [`five_hundred`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/untracked.py#L22). Tests: [`astroplan/tests/test_untracked.py, test_npf_matches_the_worked_example`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_untracked.py#L24); [`astroplan/tests/test_untracked.py, test_npf_at_a_declination_divides_by_cos`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_untracked.py#L30); [`astroplan/tests/test_untracked.py, test_cli_prints_both_rules`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_untracked.py#L58).
18. <a id="ref-price2017"></a>A. D. Price (2017), "The NPF Rule: A Formula for Sharp Star Photos Every Time", PetaPixel, [petapixel.com/2017/04/07/npf-rule-formula-sharp-star-photos-every-time](https://petapixel.com/2017/04/07/npf-rule-formula-sharp-star-photos-every-time): the 500 rule, and the NPF rule (35 x aperture + 30 x pixel pitch) / focal length.
19. <a id="ref-astroplan-serve"></a>Code: [`astroplan/serve.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/serve.py). Test: [`astroplan/tests/test_live.py, test_serve_protocol`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L185).
20. <a id="ref-astroplan-sky-refraction-2"></a>Code: [`astroplan/sky.py, refraction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L60). Test: [`astroplan/tests/test_sky.py, test_refraction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L281).
