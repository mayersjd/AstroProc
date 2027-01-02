# lunarproc changelog

## 0.13.0

- **Fix** ([#1723](https://github.com/mayersjd/AstroProc/issues/1723)): a close-up that shows part of the Moon's disc is turned to north by how its lit part fits the phase, to within 15 degrees in the test. It
was turned wrong by tens of degrees. When the frame shows too little to tell, or the night side, the picture is left as shot, with a warning. `finish.camera_pa_deg` is still the exact way.

**Results change:** the orientation of such close-ups. Run again from **process**.
- **Fix** ([#1726](https://github.com/mayersjd/AstroProc/issues/1726)): a mosaic that ends on the surface no longer has a bright rim along its outer edge, and the rest isn't darkened by it.

**Results change:** such mosaics. Run again from **process**.
- **Breaking change:** a run's files are in three folders ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): `finished`, with `final.png`, `.tif` and `.jpg`; `linear`, with
`stack_linear.tif`; and `details`, with previews, calibration, reports and everything else for checking how it went.
A script of yours that opens a run's files needs the new places: `final.png` is now `finished/final.png`, `stack_linear.tif` is `linear/stack_linear.tif` and `report.json` is `details/report.json`. The interface page
(*Three folders in every result*) has the rule. Runs you already have stay as they are, and a later stage still works on them. Results are unchanged.
- **Fix** ([#1781](https://github.com/mayersjd/AstroProc/issues/1781)): the report says that the north found from part of the lit side is within about 15 degrees, as the README does; it said 10. Results are unchanged.
- **Results change:** with astrocore 3.0: a close-up of the surface is no longer given a limb that it doesn't have ([#1722](https://github.com/mayersjd/AstroProc/issues/1722)), its blur is measured
from its own detail ([#1724](https://github.com/mayersjd/AstroProc/issues/1724)), a mosaic's panels keep their contrast ([#1725](https://github.com/mayersjd/AstroProc/issues/1725)), and captures whose files don't say when they were taken are filed
as undated ([#1728](https://github.com/mayersjd/AstroProc/issues/1728)). Run again from **process**, and from **scan** for the last.

## 0.12.0

- **Breaking change:** lunarproc needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only lunarproc --rebuild`). Results are unchanged.
- **Breaking change:** `gear` in each capture's `session.json` and `report.json` now holds the gear setup and its numbers once, under `"groups"`. The copies of the one
entry's keys beside it (`setup`, `how`, `camera`, `focal_mm`, `measured_scale_arcsec_px` and the rest), kept since the
record got one layout, are gone, and the record's `format` is 2 ([#1295](https://github.com/mayersjd/AstroProc/issues/1295)).
In a script, read `gear["groups"]["all frames"]["setup"]` where you read `gear["setup"]`. `choice`, `confirmed`, `paused_after`,
`mismatches`, `file` and `note` stay at the top. Earlier runs open as before. Results are unchanged.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip with captures or calibration frames in it counts as a folder of that name. What a run needs is unpacked under `_processed/_unpacked` for one capture at a time, and taken away again. Run setup again: there is a new library to install. Results are unchanged for photos in ordinary folders.
- `info` lists the linear pictures that a run leaves for finishing by hand (`linear_files`), what has been done to each and what is left, and the README has them in a table ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)). Results are unchanged.
- **Fix** ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)): `final.jpg`, `final_labels.jpg` and `earthshine.jpg` no longer show steps one brightness level apart in smooth parts. Half a level of noise is added before the rounding to 8 bits.

**Results change:** those JPEGs, by a level or two of 255. Run again from the `process` stage.

## 0.11.2

- The list of the Moon's features and the sums for them are now astrocore's, which astroplan uses too ([#1302](https://github.com/mayersjd/AstroProc/issues/1302)). Needs astrocore 1.63.0. Results are unchanged.

## 0.11.1

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entry for 0.11.0 now names the astrocore version that lunarproc needs. The program always asked for the right one. Results are unchanged.

## 0.11.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 0.10.3

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 0.10.2

- Asks for astrocore 1.45.0 or newer: it uses parts that older versions don't have, and stopped with an import error or refused a setting with one of those (#1148). Results are unchanged.

## 0.10.1

- The earthshine frames' placement now pads to an even length before cv2.phaseCorrelate (astrocore's `phaseshift.phase_correlate`), which is half a pixel off along an axis whose padded length is odd (#1077).

**Results change:** by up to half a pixel where a picture's padded size is odd.

## 0.10.0

- The named features near the terminator: report.json lists the largest named craters, maria, mountain ranges and valleys that the Sun has just risen or is about to set on (`terminator_features`, from the colongitude and a bundled catalogue of the Moon's larger named features), and with `labels.picture` the finished picture is written again with them named (`final_labels.jpg`). `labels.count` and `labels.sun_max_deg` choose how many and how low the Sun must be (#325).

**Results change:** report.json gains `terminator_features`; the pictures are unchanged, and `final_labels.jpg` is only written when asked for.

## 0.9.0

- **A capture's "gear" in `report.json` and `session.json` has one layout shared by every tool** ([#335](https://github.com/mayersjd/AstroProc/issues/335)):
the run's choice and confirmation at the top, and the capture's setup and measurements under "groups" as "all frames". The
keys it had before are still written where they were, and earlier runs are read the same. Results are unchanged.

## 0.8.0

- **Several captures are processed at the same time** ([#948](https://github.com/mayersjd/AstroProc/issues/948)): as many as the
  processor and the free memory allow, leaving some of both, at most 8. The processor's other threads measure each
  capture's frames. The pictures are the same. A capture's log lines come when it is done. New option `--workers` and
  setting `general.workers`: 1 processes one capture after another, as before.

## 0.7.2

- `info` lists the options that only set one of the tool's settings for a run (`setting_flags`), so AstroProc edits them on its Settings tab, not the Run tab (#843). The options themselves are unchanged.

## 0.7.1

- Fix (#326): `lunarproc run` now makes the earthshine picture of a crescent's bracketed exposures itself, as 0.7.0 meant to (the step only ran when the pipeline was called from Python, not from the command line or AstroProc), and lists it among the run's pictures by its full path.

## 0.7.0

- A run merges a crescent's bracketed exposures by itself (#326): after its captures, `run` and `process` look for crescents through the same filter taken minutes apart at different exposures (settings `earthshine.*`) and merge each set into an `earthshine_processed-*` folder beside the runs, turned to the Moon's north like the run's own pictures.

## 0.6.0

- New `lunarproc earthshine RUN RUN…`: runs of one crescent taken at different exposures are merged into one
picture that shows the earthlit part and the sunlit crescent together (earthshine.png/.tif/.jpg, the merged
earthshine_linear.tif and a report with the earthlit part's brightness against the crescent's). Part of #326.

## 0.5.0

- `lunarproc fit STACK RESULT` learns a look from a picture finished by hand: the sharpening, terminator lift, contrast and gamma of lunarproc's own finish that come closest on the lit part of the disc (and a grey finish when the picture is grey), written to a reference file (one set of settings per kind of light, `--light`). `finish.reference` names the file, and captures of that light start from its settings; a setting given explicitly still wins. Needs astrocore 1.28.0 (#324).

## 0.4.2

- Split the Moon finish's tone step (terminator lift, local contrast, white point) into smaller steps; the pictures come out the same (#104).

## 0.4.1

- Split the finish step (the Moon's report, the lit share check and orientation) into smaller steps; it finishes the same (#104).

## 0.4.0

- A single capture now uses several cores while it stacks: its frames are measured for alignment in worker processes (`stack.measure_workers`, 'auto'), with the same result; needs astrocore 1.27.0 (#133)

## 0.3.0

- Names each capture's cover picture in `cover.json`: the finished picture (`final.jpg`); needs astrocore 1.18.0 (#212)

## 0.2.12

- With astrocore 1.9.0, `stack.best_frames` also writes `best_frames.ser`: the best frames cropped and centred on the disc, in time order with each frame's time, for other stackers (#210).

## 0.2.11

- The Moon named only in a capture's file name (`2026-05-26/moon_2130.ser`) is found; a folder that says Moon or Lunar still wins over the file name, so libraries that worked before give the same catalogue. Needs astrocore 1.2.0.

## 0.2.10

- The burst, calibration, stack and mosaic settings, the same in solarproc, now come from astrocore (`lucky.discconfig`) instead of a copy here; every setting, default, allowed value and help line is unchanged. Needs astrocore 1.1.15.

## 0.2.9

- A SER capture cut short by a crash or a full disk while recording is still stacked from the frames it holds, and now says so in its warnings: "capture cut short: 14 of 80 frames". Needs astrocore 1.1.14.

## 0.2.8

- `lunarproc info` says it needs astrocore 1.1.1 or newer, the version it checks for when it starts (it said 1.0). The requirements.txt comment, pyproject.toml and the check agree, and a test in `dev/tests/test_packaging.py` keeps the four in step.

## 0.2.7

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): a capture in a folder named for an eclipse ("Lunar Eclipse"; not "Solar") within 17 h of a lunar eclipse goes to eclipseproc, as eclipseproc claims such folders, even when its time falls outside the penumbral contacts (a camera clock in another zone). Needs astrocore 1.1.1.

## 0.2.6

- **Fix**: no SyntaxWarning for an invalid escape in `cli.py`'s docstring on Python 3.12+ (`--help` unchanged).

## 0.2.5

- Needs astrocore 1.0. lunarproc stays at 0.x until it has been run on real captures.

## 0.2.4 (2026-12-01)

- **Settings through astrocore**: loading, checking, the non-default settings, the site and the targets are astrocore's `lucky.discconfig`, shared with solarproc; `config.py` keeps the defaults, the allowed values and the checks of its own finishing options. Nothing in any result changes. Needs astrocore 0.48.

## 0.2.3 (2026-11-27)

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, through `lucky.disctool`, as planetproc): each capture's folder gains `capture_advice.md` and `.json` (and `report.json` `capture_advice`): the f-ratio against the pixel size and against the blur the stack measured, clipping or a dim Moon, long single frames, few frames and the frame rate. Nothing in any result changes. Needs astrocore 0.46.

## 0.2.2 (2026-11-27)

- **Session health report** (astrocore 0.44's `health`, through `lucky.disctool`): each capture's folder gains `session_health.md` and `.json` (and `report.json` `session_health`): cloud passing, frames where the Moon was lost, the seeing worsening or changing steadily through the capture, drift across the frame and jumps, in m:ss from the first frame. In the log. Results unchanged. Needs astrocore 0.44.

## 0.2.1 (2026-11-27)

- **Calibration check of the flat** (astrocore 0.43's `calcheck`, through `lucky.disctool`): a capture's `report.json` `flat` gains `check`, the flat's dust spots (named by where they are) and its session; a flat from another session that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.2.0 (2026-11-21)

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.1.7 (2026-11-19)

- The argument parser, the settings from the arguments and `main` are astrocore's (`astrocore.lucky.discargs`), shared with the other Sun/Moon tool; `cli.py` keeps `info` and the finishing options. Needs astrocore 0.37. Every `--help` text unchanged.

## 0.1.6 (2026-11-19)

- Settings are merged, written and described by astrocore.settings, not copies of it: settings, init-config files and the settings list (with its help lines) are unchanged. A bad setting's message reads like the other tools' ("Unknown setting 'x' in config").

## 0.1.5 (2026-11-19)

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.1.4 (2026-11-19)

- Its events come from `astrocore.lucky.events`, as planetproc's do; its own 134-line copy is gone. Events and results unchanged; `info` still needs no numpy or OpenCV.

## 0.1.3 (2026-11-19)

- The gear and site lookup next to a frozen exe is gone: lunarproc has no exe build, so it never ran. Results unchanged.

## 0.1.2 (2026-11-19)

- The camera's "default" setup is now **locked** (astrocore 0.35; `--gear-setup` help and the hold message).

## 0.1.1 (2026-11-18)

- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. Needs astrocore 0.27.

## 0.1.0 (2026-11-18)

First version: the roadmap's first version, with three more queued items brought into it
(filters and colour from a mono camera; the "mineral Moon"; the report of phase, libration and
colongitude) and lunar eclipse frames handed to eclipseproc, as solarproc does solar ones. Needs
astrocore 0.26, whose shared Sun and Moon pipeline (`astrocore.lucky.disctool` and `disccli`) runs
both tools.

- **scan:** every Moon capture under folders named Moon or Lunar: SER, AVI, MP4/MOV, bursts of
  JPEG/TIFF/PNG, camera raw or FITS files, single raws and FITS cubes; darks, bias, flats and
  flat-darks by folder name, SharpCap's frame type or IMAGETYP. Each capture is a whole disc or a
  close-up; its filter from FITS, a capture program's settings, or its file name.
  `_processed\Moon\catalog.csv` (process = no leaves a capture out), with mosaics and colour sets.
- **process:** darks or bias, hot pixels and flats; the lucky-imaging stack (a whole disc at any
  phase followed frame by frame, a close-up registered on its craters); the gear check from the
  Moon's size; sharpening by the blur measured on the lit limb only (on synthetic captures 1.5 px
  measured for 1.5 px true); the stretch (`finish.terminator_lift`): the light's fall-off towards the
  terminator lifted on a log scale, the craters' own shading and the dark night side kept; crater
  contrast; the setup's mirroring undone.
- **Colour:** a colour camera's capture neutral grey (default), natural, mineral (raised by
  `finish.saturation`, the colour smoothed first) or as shot.
- **Colour sets:** a mono camera's R, G and B captures (with L or IR) one after another, each
  processed, registered onto the luminance (turned and shifted, then a smoothed optical flow: on
  synthetic sets 0.3-0.6 px left after the turn and shift, under 0.1 px after), combined (L's detail,
  RGB's colour) and finished as mineral or natural colour.
- **Report:** the phase, libration, colongitude, the axis's and bright limb's position angles, size
  and distance (`report.json`'s `moon`), and the lit share measured against the ephemeris.
- **Orientation:** the Moon's north up from its axis (P), celestial north up, or as shot; north from
  the camera's angle, else the disc's drift with tracking off less the Moon's own motion among the
  stars (about a degree: astrocore's `orient.drift_offset_deg`), else where the lit side lies against
  the bright limb's position angle (any phase but full; mosaics and colour sets too). Synthetic:
  within 0.1 deg from the drift, 0.1 deg from the lit side of a camera turned 25 deg.
- **Mosaics:** close-ups taken one after another, assembled (astrocore.mosaic), checked against the
  ephemeris disc and finished like a whole disc.
- **Lunar eclipses:** a capture taken between the penumbral contacts is handed to eclipseproc with a
  warning (`general.eclipse_frames = handoff`), or processed anyway (`process`).
- The interface: `info`, `init-config`, `scan`, `process`, `run` (`--review`, `--from`), `list` and
  `--only` (folders, captures, mosaics, colour sets), `file`; `--gear-setup`, `--gear-confirmed`;
  `--orientation`, `--terminator-lift`, `--colour`, `--saturation`; every run in its own stamped
  folder; `--json` events (`capture_done` with status ok, failed, no_target, handoff or gear_check).
- Tests: `tests/test_lunarproc.py` (8) and `tests/synthetic_check.py` (end to end, ALL OK).
