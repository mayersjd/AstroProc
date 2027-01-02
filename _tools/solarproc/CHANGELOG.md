# solarproc changelog

## 0.13.0

- **Fix** ([#1726](https://github.com/mayersjd/AstroProc/issues/1726)): a mosaic that ends on the surface no longer has a bright rim along its outer edge, and the rest isn't darkened by it.

**Results change:** such mosaics. Run again from **process**.
- **Breaking change:** a run's files are in three folders ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): `finished`, with `final.png`, `.tif` and `.jpg`; `linear`, with
`stack_linear.tif`; and `details`, with previews, calibration, reports and everything else for checking how it went.
A script of yours that opens a run's files needs the new places: `final.png` is now `finished/final.png`, `stack_linear.tif` is `linear/stack_linear.tif` and `report.json` is `details/report.json`. The interface page
(*Three folders in every result*) has the rule. Runs you already have stay as they are, and a later stage still works on them. Results are unchanged.
- **Fix** ([#1779](https://github.com/mayersjd/AstroProc/issues/1779)): on a white-light close-up or mosaic without the Sun's limb, a sunspot's penumbra is no longer as black as its umbra. What is darker than the surface is drawn in steps down to black instead of cut off. **Results change:** the finished pictures of such close-ups with spots; those without spots stay the same. Run again from **process**.
- **Results change:** with astrocore 3.0: a close-up of the surface is no longer given a limb that it doesn't have ([#1722](https://github.com/mayersjd/AstroProc/issues/1722)), its blur is measured
from its own detail ([#1724](https://github.com/mayersjd/AstroProc/issues/1724)), a mosaic's panels keep their contrast ([#1725](https://github.com/mayersjd/AstroProc/issues/1725)), and captures whose files don't say when they were taken are filed
as undated ([#1728](https://github.com/mayersjd/AstroProc/issues/1728)). Run again from **process**, and from **scan** for the last.

## 0.12.0

- **Breaking change:** solarproc needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only solarproc --rebuild`). Results are unchanged.
- **Breaking change:** `gear` in each capture's `session.json` and `report.json` now holds the gear setup and its numbers once, under `"groups"`. The copies of the one
entry's keys beside it (`setup`, `how`, `camera`, `focal_mm`, `measured_scale_arcsec_px` and the rest), kept since the
record got one layout, are gone, and the record's `format` is 2 ([#1295](https://github.com/mayersjd/AstroProc/issues/1295)).
In a script, read `gear["groups"]["all frames"]["setup"]` where you read `gear["setup"]`. `choice`, `confirmed`, `paused_after`,
`mismatches`, `file` and `note` stay at the top. Earlier runs open as before. Results are unchanged.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip with captures or calibration frames in it counts as a folder of that name. What a run needs is unpacked under `_processed/_unpacked` for one capture at a time, and taken away again. Run setup again: there is a new library to install. Results are unchanged for photos in ordinary folders.
- `info` lists the linear pictures that a run leaves for finishing by hand (`linear_files`), what has been done to each and what is left, and the README has them in a table ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)). Results are unchanged.
- **Fix** ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)): `final.jpg`, `final_inverted.jpg` and `spots.jpg` no longer show steps one brightness level apart in smooth parts. Half a level of noise is added before the rounding to 8 bits.

**Results change:** those JPEGs, by a level or two of 255. Run again from the `process` stage.

## 0.11.1

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entry for 0.11.0 now names the astrocore version that solarproc needs. The program always asked for the right one. Results are unchanged.

## 0.11.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 0.10.3

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 0.10.2

- Its name and description say that it processes H-alpha and Ca-K captures as well as white light; they still said white light only (#1156). Results are unchanged.

## 0.10.1

- **Fix** ([#1149](https://github.com/mayersjd/AstroProc/issues/1149)): the time-lapse of a session with three or more captures, and the one across days, no longer stop with *No module named 'PIL'*. Pillow wasn't among the packages setup installs. Run setup again after the update. Results are unchanged.

## 0.10.0

- H-alpha and Ca-K captures get their own finish: the disc and the prominences beyond the limb are stretched apart and joined at the limb, so faint prominences show beside a disc that keeps its filaments and plage; the picture is in the light's own colour (or grey, or as shot), and `final_inverted` shows the disc as a negative with the prominences as they are. The light comes from the gear setup's filter, or a colour camera's picture. A new `narrowband` section holds the settings. Tried on synthetic captures only so far (#36).

**Results change:** H-alpha and Ca-K captures, which were finished as white light with a warning, now get the narrowband finish and `final_inverted.*`; white-light captures are unchanged.

## 0.9.0

- The sunspot report's group entries are built in a function of their own ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- **A time-lapse of the Sun's rotation, across days** ([#323](https://github.com/mayersjd/AstroProc/issues/323)): after a run, whole-disc captures on several days through
the same filter and camera, turned to the Sun's north (`finish.orientation` solar), one a day (the day's middle capture), become a
`rotation_processed-*` folder beside the date folders, with `timelapse.gif`, `frames/` and `report.json` as for a session. Days
at most `timelapse.days_max_gap` (3) apart, at least `timelapse.days_min` (3) of them; a series is made when the run adds
one of its captures. On by default (`timelapse.days`). These are new pictures. Results are unchanged.
- **A capture's "gear" in `report.json` and `session.json` has one layout shared by every tool** ([#335](https://github.com/mayersjd/AstroProc/issues/335)):
the run's choice and confirmation at the top, and the capture's setup and measurements under "groups" as "all frames". The
keys it had before are still written where they were, and earlier runs are read the same. Results are unchanged.

## 0.8.0

- **Several captures are processed at the same time** ([#948](https://github.com/mayersjd/AstroProc/issues/948)): as many as the
  processor and the free memory allow, leaving some of both, at most 8. The processor's other threads measure each
  capture's frames. The pictures are the same. A capture's log lines come when it is done. New option `--workers` and
  setting `general.workers`: 1 processes one capture after another, as before.

## 0.7.1

- `info` lists the options that only set one of the tool's settings for a run (`setting_flags`), so AstroProc edits them on its Settings tab, not the Run tab (#843). The options themselves are unchanged.

## 0.7.0

- **A session's time-lapse** (#323, new module `timelapse`, with astrocore 1.31.2): after a run, whole-disc captures through the same filter and camera, each starting within `timelapse.max_gap_min` (30) of the one before, at least `timelapse.min_captures` (3), become a `timelapse_processed-*` folder beside them: `timelapse.gif` (`timelapse.fps`, 4) and `frames/frame_NNN.png`, each capture's finished picture placed on the middle capture's disc (moved and scaled) with its brightness matched, so prominences and active regions move without the disc jumping or flickering; `report.json` says how each was placed. On by default (`timelapse.enabled`); new pictures only, each capture's own results are unchanged. A time-lapse across days, with the Sun's rotation, is still to come.

## 0.6.1

- `fit` and `finish.reference` now run on astrocore's shared code (`astrocore.lucky.teach`), which lunarproc's `fit` uses too; they work as before. Needs astrocore 1.28.0 (#324).

## 0.6.0

- `solarproc fit STACK RESULT` learns a look from a picture finished by hand: the sharpening, contrast, limb flattening and gamma of solarproc's own finish that come closest, and the colour it was given, written to a reference file (one set of settings per kind of light, `--light`). `finish.reference` names the file, and captures of that light start from its settings; a setting given explicitly still wins (#321).

## 0.5.0

- The sunspot report (`finish.sunspots`, on by default): spots and groups counted, the relative sunspot number R = 10 × groups + spots, each group's latitude, Carrington longitude and distance from the central meridian from the Sun's P, B0 and L0, its area in millionths of the hemisphere, and `spots.png` / `.jpg` with the groups numbered. It is in `report.json` under `sunspots` (#322).

## 0.4.1

- The finish step's tone stage (`tone`) is split into smaller helpers. Results are unchanged.

## 0.4.0

- A single capture now uses several cores while it stacks: its frames are measured for alignment in worker processes (`stack.measure_workers`, 'auto'), with the same result; needs astrocore 1.27.0 (#133)

## 0.3.0

- Names each capture's cover picture in `cover.json`: the finished picture (`final.jpg`); needs astrocore 1.18.0 (#212)

## 0.2.12

- With astrocore 1.9.0, `stack.best_frames` also writes `best_frames.ser`: the best frames cropped and centred on the disc, in time order with each frame's time, for other stackers (#210).

## 0.2.11

- The Sun named only in a capture's file name (`2026-05-01/sun_0930.ser`) is found; a folder that says Sun or Solar still wins over the file name, so libraries that worked before give the same catalogue. Needs astrocore 1.2.0.

## 0.2.10

- The burst, calibration, stack and mosaic settings, the same in lunarproc, now come from astrocore (`lucky.discconfig`) instead of a copy here; every setting, default, allowed value and help line is unchanged. Needs astrocore 1.1.15.

## 0.2.9

- A SER capture cut short by a crash or a full disk while recording is still stacked from the frames it holds, and now says so in its warnings: "capture cut short: 14 of 80 frames". Needs astrocore 1.1.14.

## 0.2.8

- `solarproc info` says it needs astrocore 1.1.1 or newer, the version it checks for when it starts (it said 1.0). The requirements.txt comment, pyproject.toml and the check agree, and a test in `dev/tests/test_packaging.py` keeps the four in step.

## 0.2.7

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): eclipse frames taken away from your saved site go to eclipseproc. A capture counts as an eclipse by where its frames' GPS puts them (over the saved site), by an eclipse seen there within 17 h when the camera's clock is in another zone than the computer's, or by a folder named for an eclipse ("Total Solar Eclipse"; not "Lunar") within 17 h of one anywhere. Before, only the saved site counted, so a trip's eclipse was stacked as ordinary Sun captures and the gear check paused on the corona. An ordinary Sun capture on an eclipse's day with no such GPS or folder name still goes by the saved site. Warnings no longer say "solar solar eclipse". Needs astrocore 1.1.1.

## 0.2.6

- **Fix**: no SyntaxWarning for an invalid escape in `cli.py`'s docstring on Python 3.12+ (`--help` unchanged).

## 0.2.5

- Needs astrocore 1.0. solarproc stays at 0.x until it has been run on real captures.

## 0.2.4 (2026-12-01)

- **Settings through astrocore**: loading, checking, the non-default settings, the site and the targets are astrocore's `lucky.discconfig`, shared with lunarproc; `config.py` keeps the defaults, the allowed values and the checks of its own finishing options. Nothing in any result changes. Needs astrocore 0.48.

## 0.2.3 (2026-11-27)

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, through `lucky.disctool`, as planetproc): each capture's folder gains `capture_advice.md` and `.json` (and `report.json` `capture_advice`): the f-ratio against the pixel size and against the blur the stack measured, clipping or a dim Sun, long single frames, few frames and the frame rate. Nothing in any result changes. Needs astrocore 0.46.

## 0.2.2 (2026-11-27)

- **Session health report** (astrocore 0.44's `health`, through `lucky.disctool`): each capture's folder gains `session_health.md` and `.json` (and `report.json` `session_health`): cloud passing, frames where the Sun was lost, the seeing worsening or changing steadily through the capture, drift across the frame and jumps, in m:ss from the first frame. In the log. Results unchanged. Needs astrocore 0.44.

## 0.2.1 (2026-11-27)

- **Calibration check of the flat** (astrocore 0.43's `calcheck`, through `lucky.disctool`): a capture's `report.json` `flat` gains `check`, the flat's dust spots (named by where they are) and its session; a flat from another session that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.2.0 (2026-11-21)

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.1.8 (2026-11-19)

- The argument parser, the settings from the arguments and `main` are astrocore's (`astrocore.lucky.discargs`), shared with the other Sun/Moon tool; `cli.py` keeps `info` and the finishing options. Needs astrocore 0.37. Every `--help` text unchanged.

## 0.1.7 (2026-11-19)

- Settings are merged, written and described by astrocore.settings, not copies of it: settings, init-config files and the settings list (with its help lines) are unchanged. A bad setting's message reads like the other tools' ("Unknown setting 'x' in config").

## 0.1.6 (2026-11-19)

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.1.5 (2026-11-19)

- Its events come from `astrocore.lucky.events`, as planetproc's do; its own 134-line copy is gone. Events and results unchanged; `info` still needs no numpy or OpenCV.

## 0.1.4 (2026-11-19)

- The gear and site lookup next to a frozen exe is gone: solarproc has no exe build, so it never ran. Results unchanged.

## 0.1.3 (2026-11-19)

- The camera's "default" setup is now **locked** (astrocore 0.35; `--gear-setup` help and the hold message).

## 0.1.2 (2026-11-18)

- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. Needs astrocore 0.27.

## 0.1.1 (2026-11-18)

On astrocore 0.26's shared Sun and Moon pipeline (with lunarproc 0.1): the stages
(`astrocore.lucky.disctool`), the commands (`astrocore.lucky.disccli`), the sharpening
(`lucky.sharpen.sharpen_disc`) and the turn and crop (`lucky.orient.rotate_crop`) are astrocore's
now, made general from solarproc 0.1's own code; solarproc keeps its settings, its parser and `info`,
and its finish. Results unchanged: the synthetic check's 42 outputs (every picture, stack, report and
session file of all its runs) compared byte for byte before and after. Needs astrocore 0.26.

A video's filter is now also read from a SharpCap or FireCapture settings file (`Filter=`) or a colour
filter named in its file name, so a filter wheel's filter is picked by the gear check (astrocore 0.26).

## 0.1.0 (2026-11-18)

First version: the Sun in white light, with two items brought forward from the roadmap
(eclipse frames go to eclipseproc; full-disc mosaics). Needs astrocore 0.25.

- **scan:** every Sun capture under folders named Sun or Solar: SER, AVI, MP4/MOV, bursts of
  JPEG/TIFF/PNG, camera raw or FITS files, single raws and FITS cubes; darks, bias, flats and
  flat-darks by folder name, SharpCap's frame type or IMAGETYP. Each capture is a whole disc or a
  close-up. `_processed\Sun\catalog.csv` (process = no leaves a capture out).
- **process:** darks or bias, hot pixels and flats (matched by camera, size, gain, exposure and
  session); the lucky-imaging stack (a whole disc followed frame by frame, a close-up registered on its
  granulation); the gear check from the disc's size; sharpening by the blur measured at the limb with
  the limb darkening divided out (on synthetic captures 1.5 px measured, against 3.3 px with it left
  in, which over-sharpened and ringed); limb darkening measured (`a` within 0.05 of the truth) and
  optionally flattened; spot, facula and granulation contrast; neutral, solar or as-shot colour;
  the Sun's north up from the P angle, celestial north up, or as shot (north from the camera's angle,
  or the disc's drift with tracking off); the setup's mirroring undone.
- **Mosaics:** close-ups taken one after another, assembled (astrocore.mosaic), checked against the
  ephemeris disc and finished like a whole disc.
- **Eclipses:** a capture taken during a solar eclipse is handed to eclipseproc with a warning
  (`general.eclipse_frames = handoff`), or processed with the Moon masked (`process`).
- The interface: `info`, `init-config`, `scan`, `process`, `run` (`--review`, `--from`), `list` and
  `--only` (folders, captures, mosaics), `file`; `--gear-setup`, `--gear-confirmed`; every run in its
  own stamped folder; `--json` events (`capture_done` with status ok, failed, no_target, handoff or
  gear_check).
- Tests: `tests/test_solarproc.py` (7) and `tests/synthetic_check.py` (end to end, ALL OK).
