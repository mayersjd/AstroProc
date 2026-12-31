# Changelog

## 2.0.0

- **Breaking change:** astroplan needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only astroplan --rebuild`). Results are unchanged.
- The live planner's part that isn't about planning moved to astrocore ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). Results are unchanged.

## 1.9.3

- **Fix** ([#1476](https://github.com/mayersjd/AstroProc/issues/1476)): the chart of a lunar eclipse draws the Moon at each contact against the shadow where it is at that moment, so the Moon touches the shadow's edge there. It was up to a quarter of the Moon's width off, because the shadow was kept where it is at greatest eclipse. The contact times were right. **Results change:** the eclipse chart's picture; plan or look at the eclipse again to get it.

## 1.9.2

- The command line's options are in a file of their own, `args.py`, and the printed schedule is made by smaller functions ([#1474](https://github.com/mayersjd/AstroProc/issues/1474)). Results are unchanged.

## 1.9.1

- **Fix** ([#1469](https://github.com/mayersjd/AstroProc/issues/1469)): `plan` and `frame` failed for a numbered comet, such as 12P or 24P, because JPL Horizons was asked in a form it doesn't take. **Results change:** such a comet can now be planned and framed; other targets are unchanged.

## 1.9.0

- New command `path` ([#1297](https://github.com/mayersjd/AstroProc/issues/1297)): where to go for an eclipse. For a total, annular or hybrid solar eclipse it gives the centre line, the limits, the path's width, and how long totality or the ring lasts along it, as a table, a map, and files for other map programs (KML and GeoJSON). For a lunar eclipse, a map shows where all of it is seen. `--place` compares places, saved sites or a name with coordinates: the contact times with the Moon's real edge, how long totality lasts, the Sun's height and direction, and the distance to the centre line and the nearest limit. A place without a time zone gets its times in UT, and one outside the path is told to keep the solar filter on. It works offline. The Planner asks for the same with the new `path` request of `serve`. Results are unchanged.
- A page to print for outdoors ([#1299](https://github.com/mayersjd/AstroProc/issues/1299)): `shoot` also writes `shoot.pdf`, with the contact times large, every step with a square to tick, the filter on or off in words, the exposures and the warnings; `plan` and `run` also write `plan.pdf`, the best night of a target on one page: when to shoot, its height through the night, the gear, the field and the calibration frames to take. The pages are black on white, so they can be read under a red light. `--paper` picks A4 or US Letter (setting `print.paper`), and `--with-coordinates` puts the site's coordinates on the page, which are left out otherwise (`print.coordinates`). They need the ReportLab library, which setup installs. The Planner asks for the same with the new `print` request of `serve`. Results are unchanged.
- New command `prepare` ([#1300](https://github.com/mayersjd/AstroProc/issues/1300)): fetch ahead what a trip without internet will need, for your places, nights and targets: positions from JPL Horizons, the comet and asteroid lists, the eclipses ahead, the framing view's sky images and, when it is switched on, the forecast. It says how much there is before it starts, asks for one thing at a time, and lists what is ready, what is missing and how old each part is; `--check` only looks, and `--refresh` fetches positions and lists again. A plan for other nights of the trip, or for a site up to half a degree away, then uses the prepared positions. `plan`, `run` and `eclipses` have `--offline` too. When a kept answer is missing for one eclipse, the others are still worked out, and an eclipse whose view from your site isn't known says so instead of "not seen from your site". The Planner asks what is ready with the new `prepare` request of `serve`. Results are unchanged.
- The night's weather ([#1301](https://github.com/mayersjd/AstroProc/issues/1301)), from [Open-Meteo](https://open-meteo.com/): cloud (low, middle and high), humidity, temperature and dew point, wind and gusts hour by hour, and in words, such as "Clear from 22:00 to 02:00". It is off until `weather.enabled` is true, because it sends your site's position, rounded to 0.1 degree, to that service, which is free for non-commercial use only. Then `sky` and `plan` show it for their nights, and the new command `weather` prints it for one night, with `--compare` for your other saved sites too. A forecast is kept for three hours and its age is shown. Without a network everything else works as before. The Planner asks for the same with the new `weather` request of `serve`. The ranking of targets doesn't change with the weather. Results are unchanged.
- **Fix** ([#1466](https://github.com/mayersjd/AstroProc/issues/1466)): `eclipses`, `sky`, `highlights` and the Planner's Eclipses view missed eclipses, or their last contacts, when the site's time zone is far from UT, because JPL Horizons was asked for the wrong hours. From Sydney, for example, the total solar eclipse of 2028-07-22 wasn't listed. **Results change:** more eclipses and contact times are listed for sites in such time zones; at sites within about two hours of UT nothing changes. Run the command again to get them.

## 1.8.0

- **Fix** ([#1298](https://github.com/mayersjd/AstroProc/issues/1298)): `shoot` works out the start and end of totality with the Moon's real edge, whose mountains and valleys can end totality several seconds sooner than a smooth Moon would (6.9 s at Cádiz on 2 August 2027). The plan's line that puts the eclipse glasses back on comes 5 s before the earlier of the two times, not at the end of a smooth Moon's totality, when the Sun could be back already. Where only one of the two gives totality, or where it lasts less than 20 s, the plan never takes the glasses off, and says why. The bursts for the diamond ring start 10 s before Baily's beads can be seen. `eclipses` gives the real length of totality. New keys in the JSON: `moon_edge` and `contacts_smooth`. The real edge is known for the eclipses of 1980 to 2060; a plan for another year says that its times are for a smooth Moon. **Results change:** the times in the plans and lists of total and annular eclipses: make them again.
- New command `moon` ([#1302](https://github.com/mayersjd/AstroProc/issues/1302)): when a named crater, valley, range or sea of the Moon is well lit, a low Sun over it, while the Moon is up in a dark or twilight sky at your site. For a feature near the Moon's edge it also gives the nights when the Moon is tipped best towards it. With no name, or with `--tonight`, it lists what is on the Moon's day-night line that night. It writes `moon.txt`, `moon.json` and `moon.png`, a picture of the Moon with the features marked, works offline, and has its own `moon` settings. The Planner asks for the same with the new `moon` and `features` requests of `serve`. Needs astrocore 1.63.0. Results are unchanged.

## 1.7.1

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entries for 1.6.1 and 1.7.0 now name the astrocore version that astroplan needs. The program always asked for the right one. Results are unchanged.

## 1.7.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 1.6.1

- The code that brings catalogue positions to the date moved to astrocore, where the other tools use it too (#1287). Results are unchanged. Needs astrocore 1.58.

## 1.6.0

- `frame --filter NAME`, and the Planner tab's Framing view, show what a filter does to a deep-sky target's colours: the
sky picture without and with it (approximate), over the filter's light curve, the camera's colours and the lines of
nebulae and street lamps. In words: what it keeps and dims, how much longer an exposure can get, and how much better
the target stands out. Framings without a filter are as before. Results are unchanged.

## 1.5.0

- `astroplan highlights` lists the coming weeks (`--ahead`, 45 days by default) seen from your site: close pairs of the Moon and the planets, oppositions, Mercury's and Venus's greatest elongations, meteor shower peaks, eclipses and comets forecast to be bright, each with whether and when it can be seen in the dark. It works offline and has `--json`; new settings in `highlights` (#1251). Results are unchanged.
- `astroplan serve` answers `highlights` (start, days, offline), for the Planner tab's Highlights view (#1251). Results are unchanged.

## 1.4.1

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 1.4.0

- Each target in sky.json has a `fill`: how it fills its best setup's field (`fits` from a tenth of the field's
short side up to all of it, `mosaic` beyond it with the panels needed, `small` below, `unknown` without a
size), for the Planner tab's field filter (#28).

## 1.3.38

- `info` lists the options that only set one of the tool's settings for a run (`setting_flags`), so AstroProc edits them on its Settings tab, not the Run tab (#843). The options themselves are unchanged.

## 1.3.37

- Split one kind's line and the comets not up out of the sky summary's list by kind; it writes the same list (#104).

## 1.3.36

- Split the night's conjunctions and the eclipses ahead out of gathering the night's events; it finds the same events (#104).

## 1.3.35

- Split the planning run out of the command line's entry point; every command runs the same (#104).

## 1.3.34

- Split the pole and Sun directions and the shading of a Moon or planet out of drawing its disc; it draws the same pictures (#104).

## 1.3.33

- Split the lunar and solar wording out of the eclipse description; it writes the same lines (#104).

## 1.3.32

- Split reading the clock offset's number out of the sign and error handling; it reads every offset the same (#104).

## 1.3.31

- Split picking the gear setup out of the eclipse shooting plan's setup step; it picks the same setup (#104).

## 1.3.30

- Split working out one eclipse out of the eclipse finder; it finds the same eclipses (#104).

## 1.3.29

- Split the target chart's sky into smaller steps; it draws the same stars, planets and path (#104).

## 1.3.28

- Internal: the settings check's horizon and gear.use checks each have their own helper, with no change in what is accepted or the messages (part of #104).

## 1.3.27

- Internal: the comet and asteroid list update downloads (with its retry) and saves each list in its own helpers, with no change in what it does (part of #104).

## 1.3.26

- Internal: the framing picture's choice of catalogue objects and its bright stars each have their own helper, with no change in the picture (part of #104).

## 1.3.25

- Internal: looking up a position or a named Sun, Moon or planet is done in its own helper, with no change in the targets found (part of #104).

## 1.3.24

- Internal: how well a deep-sky object or a planet suits a setup is worked out in its own helper, with no change in the scores or reasons (part of #104).

## 1.3.23

- Split the tonight chart's drawing into smaller steps; it draws the same (#104).

## 1.3.22

- Split the eclipses command into smaller helpers (no change in behaviour).

## 1.3.21

- Split the shooting plan's text summary into smaller helpers (no change in behaviour).

## 1.3.20

- The `sky` command split: choosing its folder and ending a failed run are functions of their own (#104); the command works the same.

## 1.3.19

- The comet and asteroid catalogue's `parse` split: the names and designations are read in a function of their own (#104); the catalogue reads the same.

## 1.3.18

- Working out how a Sun, Moon or planet disc is drawn on the framing chart is split into smaller helpers. Results are unchanged.

## 1.3.17

- Reading the command-line options into settings is split into smaller helpers. Results are unchanged.

## 1.3.16

- The plan's one-line summary of each night is split into smaller helpers. Results are unchanged.

## 1.3.15

- Split the local solar eclipse work into smaller helpers (no change in behaviour).

## 1.3.14

- The lunar eclipse calculation (`eclipses.lunar`) is split into smaller helpers. Results are unchanged.

## 1.3.13

- The framing picture (`framing.png`) is drawn by smaller helpers. The picture is unchanged.

## 1.3.12

- The night's altitude chart (`altitude_chart`) is split into smaller helpers. The charts are unchanged.

## 1.3.11

- Split the solar eclipse shooting plan into smaller helpers; the plan is unchanged (#104).

## 1.3.10

- Split the night advice into smaller helpers; the notes are unchanged (#104).

## 1.3.9

- The lunar eclipse shooting plan (`shoot.lunar_plan`) is split into smaller helpers (complexity 29 to 8). The plan is unchanged.

## 1.3.8

- Split the sky list's altitude pass into smaller helpers. The sky list is unchanged (#104).

## 1.3.7

- Split the night-by-night plan (plan.nights) into smaller helpers; the plans are unchanged (#104)

## 1.3.6

- Split the command line's main into smaller helpers; every command, message and exit code is unchanged (#104)

## 1.3.5

- Split the field chart into smaller helpers, with the same picture (#104)

## 1.3.4

- Split the framing into smaller helpers, with the same pictures and files (#104)

## 1.3.3

- The observing plan's main function is split into smaller steps; its results are unchanged (#104).

## 1.3.2

- The sky list's main function is split into smaller steps; its results are unchanged (#104).

## 1.3.1

- The sky report's text is built in smaller steps, with no change in what it says (#104)

## 1.3.0

- Names each plan's cover picture in `cover.json`: `best_night.png`; needs astrocore 1.18.0 (#212)

## 1.2.0

- `plan` and `sky` use the site's horizon profile (`site.horizon`, or the saved site's from the Site tab): a target behind it counts as hidden, plan gives each night's hours behind it (`blocked_hours`) and its altitude chart shades it, and sky gives `hours_blocked`. Needs astrocore 1.13.0 (#211)

## 1.1.4

- Retired gear setups (the Gear tab's Retired tick, or one on their camera or optic) are left out of the setups compared, unless `gear.use` (`--gear`) names them; `--setup NAME` for untracked shots still finds them. Needs astrocore 1.8.0 (#215).

## 1.1.3

- An unexpected error in a plan, the sky, a frame, the eclipses or a shooting plan is reported with its stack trace in the error event. Needs astrocore 1.5.0 (#241).

## 1.1.2

- `--site` and `--site-name` on one command line are refused with exit code 2 and "give --site or --site-name, not both". Before, the run planned for the saved site and dropped the typed coordinates without a word.

## 1.1.1

- **Fix** ([#177](https://github.com/mayersjd/AstroProc/issues/177)): identify the lunar eclipse shadow enlargement as Chauvenet's convention and document the 1.7-degree candidate limit. Predictions are unchanged.

## 1.1.0

- **New** ([#84](https://github.com/mayersjd/AstroProc/issues/84)): `astroplan untracked` works out how
long an untracked (fixed-tripod) exposure can be before the stars trail, by the 500 rule and the NPF
rule, for a setup from the gear file (`--setup NAME`: its focal length with any reducer or Barlow, its
f-number, its camera's pixel pitch) or for numbers you give (`--focal`, `--fnumber`, `--pixel-um`).
`--dec` gives the exposure for another part of the sky; without it the celestial equator, the worst
case, is used. `--json` puts the two exposures in `run_start` and `run_done` events on stdout, the
human lines then going to stderr, like the other commands. It writes no files. No other command
changes, and no result changes.

## 1.0.2

- **Fix** ([#14](https://github.com/mayersjd/AstroProc/issues/14)): command-line settings such as `--site` and `--site-name` now override a settings file even when it has no `site` section. Defaults fill what the file leaves out, and unknown keys in the file or on the command line are still refused. `--site LAT,LON[,ELEV]` also wins over a `site.name` saved in the settings file ([#61](https://github.com/mayersjd/AstroProc/issues/61)): the run plans for the typed coordinates instead of silently switching to that saved site.

## 1.0.1

- A possible eclipse (found offline) gives the Moon's distance from the ecliptic in degrees as "°", not "deg",
  in `eclipses.txt` and the Planner's Eclipses list. Nothing else changes.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0; its own number readers (`catalogs._num`, `discs._num`) are astrocore's `values`. No change in any result.

## 0.11.3

- **The sky list split**: `whatsup.run_sky` (174 lines) calls its steps (the orbit lists, the altitudes through the night, the night's events), now functions of their own. Nothing in any result changes.

## 0.11.2

- **Shared ephemerides**: the planets' elements table and Horizons ids are astrocore's `planets`; fixed time zones ('UTC+2') are read by astrocore's `site.fixed_zone`. Every result is unchanged. Needs astrocore 0.55.

## 0.11.1

- **Command-line pieces through astrocore**: `info` and `init-config` from astrocore's `clitools`. The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.11.0

- **A sampling warning before shooting** (astrocore 0.46's `advisor`, the same rules the tools' capture advice uses on your frames). The framing preview's readouts and `plan.txt` judge each setup against `plan.seeing_arcsec`: deep sky, comets and asteroids by how many pixels the seeing spans (under 1.5 undersampled, over 4 oversampled, with the Barlow or reducer factor that would give about 3); planets, the Sun and the Moon by the f-ratio against the pixel size (3-5x the pixel size in um, when the optic's aperture is known). Under- and oversampled setups get a warning in `frame.txt` and the log; `plan.txt` gives the best setup's sampling under the gear ranking, and `plan.json` `sampling`. Needs astrocore 0.46.

## 0.10.0

- **The framing preview shows the Sun, the Moon and the planets from real maps and pictures.** Framing a planet, the Moon or the Sun showed only a field of stars: the sky surveys are pictures of the fixed stars, and a planet isn't in them where it is tonight (Pan-STARRS removes moving objects; DSS2's plates are decades old), so the image was the right patch of sky with nothing at the centre but a faint outline (and nothing at all in the camera views). Now, in `framing.png` and every `camera_*.png` (new `astroplan.discs`), a global map of the body is projected onto its globe as seen at the framing time from JPL Horizons: size, sub-observer point (the face turned to us, the Moon's libration), pole angle, phase and lighting from the Sun's direction, and the gas giants' flattening; Saturn's rings from a ring map, with the globe's shadow and the near side in front. Maps are bundled in `astroplan/data/maps` (1.3 MB; `tools/build_maps.py` remakes them; `CREDITS.txt`): the Moon from NASA SVS's CGI Moon Kit (LRO), Jupiter from Cassini (PIA07782, December 2000, so its spots aren't tonight's), the rest from Solar System Scope (CC BY 4.0). A small disc gets a ring to find it and a magnified inset in the same orientation; a camera view is drawn on a dark sky when there is no sky image. `frame.txt` says what is shown. Needs astrocore 0.42 (Horizons' pole angle and sub-observer point).
- **The Sun from that day's SDO/HMI picture** (Helioviewer, no key; cached per day in `_processed\_calibration\astroplan\sun\`), its limb measured in the picture and turned by the Sun's pole angle; offline with nothing cached, a limb-darkened disc.
- **`--target Sun`** (also "the Sun", "Sol"; Horizons 10): the Sun is a target, framed at its highest that day (`plan` takes its daytime hours), with a solar-filter warning in `frame` and a tip in `plan`. Before, "Sun" was looked up as an asteroid name.
- **Sky images come from NASA's SkyView first, CDS's hips2fits the backup** (astrocore 0.42): hips2fits answered every request with a 404 "page unavailable". `frame.fallback: false` asks only SkyView. Pan-STARRS colour asked for by name (`--survey panstarrs`) still tries hips2fits first, as only it has that survey.

## 0.9.1

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab; the Planner's live reporter takes a warning's `items` too. Needs astrocore 0.41.

## 0.9.0

- **The framing preview gets its sky image from NASA's SkyView when CDS's hips2fits gives none** (astrocore 0.40). DSS2 colour up to 8°, Mellinger's panorama wider, same orientation and scale as before; the picture's credit line names SkyView. Setting `frame.fallback` (default `true`) turns it off. Needs astrocore 0.40.

## 0.8.1

- **The framing preview's sky image downloads where Python can't verify CDS's certificate**. The fix is in astrocore 0.39.2 (certificate fallback through `truststore` and `certifi`); `requirements.txt` gains both, so run `setup_env.bat` (or AstroProc's setup) again to install them. Needs astrocore 0.39.2.

## 0.8.0

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `site.name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.7.2

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.7.1

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.7.0
- **`astroplan frame --target NAME`: a framing preview over a colour sky image**. Every gear
  setup's field drawn over a survey image of the target, north up and east left: Pan-STARRS DR1
  colour for fields up to 1° north of −30°, DSS2 colour for most, Mellinger's colour panorama from
  8° (`frame.survey`, `--survey`). Images are cut out by CDS's hips2fits (no key; its two servers
  tried in turn), cached in `_processed\_calibration\astroplan\sky\`, and reused for any field
  within a quarter-power-of-two step; offline (or with no answer) the cache, else the chart without
  an image.
  - **Any camera angle** (`--angle`, `frame.angle_deg`: where the top of the frame points, degrees
    from north through east). The fields are turned over one north-up image, so a new angle needs no
    download.
  - **Mosaic grid** for the chosen setup (the first `--gear`, else the best suited): `--panels CxR`
    or `auto` (covers the catalogue size), `--overlap PCT`; panel centres in `mosaic.csv` and
    `frame.txt`, numbered on the picture; the angle needing the fewest panels is named.
  - **Readouts** per setup: field, image scale, sampling against `plan.seeing_arcsec` (under- or
    oversampled), the target's size in pixels and share of the frame, and warnings when it is too
    small, too big, or a planet is only a few pixels across.
  - Catalogue objects (OpenNGC, at their size and angle) and bright stars are marked, so the image's
    orientation and scale can be checked at a glance.
  - Pictures: `framing.png` (every setup; the thick edge is the top of the frame) and
    `camera_<setup>.png` (each as its camera sees it: upright, cropped to the sensor, with north
    marked), each from its own close image so a small field keeps its detail.
  - Moving targets at their best time that night, or at `--time HH:MM`.
- **`serve` op `frame`** for AstroProc's new Framing view; `hello` reports the `frame` settings.
- Needs astrocore 0.32 (`astrocore.skyimage`).

## 0.6.1
- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. The shipped `astroplan_settings.json` says so. Needs astrocore
  0.27.

## 0.6.0
- **`astroplan shoot --date YYYY-MM-DD`: a shooting plan for one eclipse**, solar or lunar, from
  your site (offline, with astrocore's `sunmoon`; the eclipse is found on that local date, and one
  that happens while the Sun or Moon is below your horizon is turned down).
  - Solar: set-up, then a partial-phase frame every `shoot.partial_every_min` through the filter.
    Total: the camera's filter comes off `filter_off_before_s` (60 s) before C2 for the diamond
    ring and Baily's beads; chromosphere and prominences after C2 and before C3; corona brackets
    (0.1 to 8 solar radii) as many as fit in totality with `frame_overhead_s` between frames;
    the filter back on `filter_on_after_s` (15 s) after C3. Annular and partial: the filter
    never comes off.
  - Lunar: a frame every `shoot.lunar_every_min`; the exposure follows the umbral magnitude at
    each moment; totality bracketed around the expected Danjon brightness (`--danjon`, L-1 to L+1).
    With a gear setup: the longest exposure that stays sharp (the Moon against the stars on a
    tracking mount, the sky on a fixed tripod; `max_trail_px`), and the ISO that keeps totality
    under it.
  - Exposures from F. Espenak's eclipse exposure guides, t = f^2 / (ISO x 2^Q), bracketed
    `--bracket_stops` either side, as camera shutter speeds (third stops to 30 s, then bulb);
    flagged when faster than the shutter (`fastest_shutter_s`). Partial phases scale with the
    filter's density (`--filter-nd`, 5.0 = Q 8, 4.0 = Q 11). The focal ratio from the gear setup
    (`--gear`) or `--f-ratio`; with a setup, how far the corona fits in the field.
  - Every time also as the camera's clock shows it (`--clock-offset +6m17s`, camera fast).
  - `shoot.txt`, `shoot.csv`, `shoot.json` in `_plans\_eclipses\shoot-<date>_<stamp>_v<version>\`;
    settings section `shoot`. AstroGUI shows it as *Eclipse shooting plan* among the other commands.
  - Checked: Espenak's tables (solar at ISO 100 f/16, lunar at ISO 400 f/8, within half a stop of
    their full-stop rounding); 2024-04-08 from a site on the path (total, 3 min 33 s) and from New York City (partial,
    maximum 15:25 EDT), 2023-10-14 from Albuquerque (annular, 4 min 50 s), 2025-03-14 (total lunar,
    greatest 06:58:40 UT, NASA 06:58:43). `tests/test_shoot.py`.
- The live JPL downloads checked by hand: `update`
  read 1,864 comets and 9,777 asteroids; `plan --target "C/2023 A3"` read Horizons.

## 0.5.2
- Altitudes are now worked out for the date and as seen: J2000 positions (the catalogue, Horizons'
  astrometric positions, the orbit lists, bright stars, meteor radiants) are precessed to the date
  (IAU 1976; `sky.precess`, checked against Meeus's example 21.b to an arcsecond), and refraction
  is added (`sky.refraction`, Saemundsson's formula: about half a degree at the horizon, 5' at
  10°). Before, altitudes were up to about 0.36° off. Rise and set times move by a minute or two;
  near the horizon a target shows about half a degree higher.
- The Sun's altitude for twilight and sunset stays geometric (`sky.sun_alt`), as those limits are
  defined. The Moon's altitude is topocentric with refraction.
- The Moon as a target (`orbits.moon_position`) and the Moon in Moon distances and close pairs are
  put in J2000 like the targets they're compared with (`sky.moon_radec_j2000`).

## 0.5.1
- Code clean-up: `gear.make_setup`, the last use of astrocore's old camera table
  (`astrocore/cameras.py`) in astroplan, is gone. It was used only by the tests since 0.5; they
  now build their setups the way astroplan gets them, from the gear database
  (`astrocore/data/gear_db.json`). No change for users.

## 0.5.0
- The gear comes only from the shared gear file (AstroGUI's Gear tab). `gear.setups`,
  `gear.source` and `gear.file` are gone (ignored with a warning in older settings files), and so
  are `--focal-mm`, `--camera`, `--pixel-um` and `--sensor-mm`. `--gear NAME` / `gear.use` still
  pick some of your setups. With no setups, `plan`, `run` and `sky` stop with exit 2 and say where
  to add them; `serve`'s hello reports it as `gear_error`.

## 0.4.0
- Gear setups come from the shared gear file (`_tools\astro_gear.json`, AstroGUI's Gear tab,
  astrocore 0.7's `gear`) when it has any: focal length with reducers/Barlows, aperture, the
  camera's pixel and sensor size, and fixed tripod vs tracking from the mount. New settings
  `gear.source` ("auto", "shared", "settings") and `gear.file`. `gear.setups` is the fallback, and
  `--focal-mm` still makes a one-off setup. `serve`'s hello says where the setups came from
  (`gear_source`).
- Needs astrocore 0.7.

## 0.3.0
- Eclipses (`eclipses.py`, `astroplan eclipses`). Candidates come from the Moon's distance from
  the ecliptic at each new and full Moon; each one is then worked out with JPL Horizons' Sun and
  Moon.
  - Lunar: contacts, umbral and penumbral magnitudes, and the Moon's altitude at your site.
  - Solar: partial, total, annular or hybrid somewhere on Earth; from your site the contacts,
    magnitude, obscuration, totality or annularity, and the Sun's altitude.
  - Each eclipse visible from your site gets a chart. `sky` lists the eclipses of the next
    `sky.eclipse_months` (12), with any on this night first.
- `astroplan serve`: the live planner for AstroGUI's Planner tab (protocol `astroplan/1`, JSON
  lines; ops hello, sky, plan, eclipses, names, update, quit). `info["interactive"]` announces it.
- `sky.json` includes the eclipses. The `plan` op honours offline (positions are worked out
  locally).

## 0.2.0
- `astroplan sky`: what's up on a night (or at one time with `--time`) from your site, ranked for
  your gear. It covers the planets, the Moon, NGC/IC/Messier objects, comets and asteroids, plus
  the watch list. Outputs: sky.txt, sky.csv, sky.json, sky_map.png (the whole sky) and tonight.png
  (altitudes through the night).
- Events: the Moon (phase, rise/set, next new and full Moon), meteor showers (IMO calendar; peak
  dates from the Sun's longitude, rates from the radiant's height and the Moon), and close pairs of
  planets, the Moon and bright comets.
- Comet and asteroid orbit lists from JPL's Small-Body Database. `sky` refreshes them when they are
  older than `catalogs.refresh_hours` (24); `astroplan update` refreshes them now. Newly
  discovered comets show up without any change to astroplan, and offline the last copy is used.
- Positions worked out locally (`orbits.py`): planets from JPL's approximate elements, comets and
  asteroids from their orbits (elliptic, parabolic, hyperbolic). `plan` falls back to them when
  Horizons can't be reached, and the bright-planet check near a target no longer asks Horizons.
- AstroGUI: `sky` and `update` appear under *Other* (`info.extra_commands`). New `whats_up.bat`.
- New settings sections `sky` and `catalogs`.

## 0.1.0
- First version: cometproc 0.8's planner (`cometproc plan`) as its own tool, generalised to
  every kind of target: comets, asteroids and dwarf planets, planets, the Moon (JPL Horizons),
  deep-sky objects (astrocore's NGC/IC/Messier catalogue, offline) and RA/Dec positions.
- Gear setups (`gear.setups`): each target's plan ranks your camera + optics combinations by how
  well the target fits (field filled, planet disc in pixels, comet coma and tail) and works the
  nights out for the best one. `field.png` draws every setup's field.
- Watch list (`plan.targets`): `astroplan run` (or `run_plans.bat`) plans all of them.
- Shared interface for AstroGUI: `info`, `init-config`, stage `plan`, `run`, `--json` events with
  one session per target, exit codes, stamped plan folders that never overwrite earlier ones.
- Needs astrocore 0.6 (its JPL Horizons client).
