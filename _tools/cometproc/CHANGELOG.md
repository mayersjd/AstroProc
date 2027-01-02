# Changelog

## 0.43.0

- **Fix** ([#1662](https://github.com/mayersjd/AstroProc/issues/1662)): `refinish` warns when `--set` names a setting of a stage before the finish, such as
`stack.min_frames`, says which stage to run from instead, and doesn't record it. It changed nothing before either. Results are unchanged.
- **Fix** ([#1679](https://github.com/mayersjd/AstroProc/issues/1679)): a folder that only holds comets is no longer taken for one comet because it has the word "comet" in
its name, such as `Comet photos` with `C2022 E3` and `C2020 F3` in it. The nights of all its comets were mixed, and a comet's own
`cometproc.json` wasn't read.

**Results change:** for comets in such a folder only. Run again from **inventory**.
- **Fix** ([#1681](https://github.com/mayersjd/AstroProc/issues/1681)): a good photo is no longer left out as "comet faint" because the comet's middle looks a pixel smaller in
it. The photos of a night are compared by the comet's light within a circle of one size.

**Results change:** which photos are left out for a faint comet, and how the others are ranked. Run again from **inventory**.
- **Fix** ([#1693](https://github.com/mayersjd/AstroProc/issues/1693)): without a site, the line with the image scale from the comet's motion says that it can be a few per cent off for a near comet. Results are unchanged.
- **Fix** ([#1694](https://github.com/mayersjd/AstroProc/issues/1694)): a star on the border of the area where the comet was left out is no longer cut off in a straight line in the star
layer and the composite.

**Results change:** the star layer and the composite, in such stars only. Run again from **finish**.
- **Fix** ([#1701](https://github.com/mayersjd/AstroProc/issues/1701)): a full disk, a read-only folder, or a table that is open in another program ends a run with one line that says what to
do, instead of a stack trace. So does Ctrl+C on a command line. What stops a run
before its first stage is an `error` event and exit code 4 too; it was a bare stack trace and code 1. Results are unchanged.
- **Fix** ([#1712](https://github.com/mayersjd/AstroProc/issues/1712)): the **Finish** tab's preview of a comet is drawn faster. Results are unchanged.
- **Fix** ([#1732](https://github.com/mayersjd/AstroProc/issues/1732)): the log says that the chart's nebula lists are being looked up before it waits for them.
Results are unchanged.
- **Breaking change:** a run's files are in three folders ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): `finished`, with the composite, the comet, the tail and the animation; `linear`, with
the two stacks and the pictures before the stretch; and `details`, with previews, calibration, reports and everything else for checking how it went.
A script of yours that opens a run's files needs the new places: `finished/finish.json` is now `details/finish/finish.json`, `stacks/comet/stack.fits` is `stacks/comet/linear/stack.fits` and `manifest.csv` is `details/manifest.csv`. The interface page
(*Three folders in every result*) has the rule. Runs you already have stay as they are, and a later stage still works on them. Results are unchanged.
- Two comments in the code name the files' new places ([#1775](https://github.com/mayersjd/AstroProc/issues/1775)). Results are unchanged.
- **Results change:** with astrocore 2.0, which cometproc 0.42.0 already needs, and this changelog didn't say so
([#1709](https://github.com/mayersjd/AstroProc/issues/1709)): noise reduction keeps the bright parts of a comet ([#1377](https://github.com/mayersjd/AstroProc/issues/1377)), and nights without darks or with an incomplete one
lose their hot pixels ([#1594](https://github.com/mayersjd/AstroProc/issues/1594), [#1617](https://github.com/mayersjd/AstroProc/issues/1617)). Run again from **calibrate** for all of them, or from **finish** for the pictures alone.

## 0.42.0

- `finished/` has one more file, `adjust.npz` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): half-size copies of the comet and the stars from before the stretch, about 4 MB per megapixel, so that the look can be changed at once. `finish.adjustable` on `false` leaves it out. Results are unchanged.
- **Breaking change:** cometproc needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only cometproc --rebuild`). Results are unchanged.
- **Breaking change:** `gear.json`, and `gear` in a night's `session.json`, now hold the gear setup and its numbers once, under `"groups"`. The copies of the one
entry's keys beside it (`setup`, `how`, `camera`, `focal_mm`, `measured_scale_arcsec_px` and the rest), kept since the
record got one layout, are gone, and the record's `format` is 2 ([#1295](https://github.com/mayersjd/AstroProc/issues/1295)).
In a script, read `gear["groups"]["all frames"]["setup"]` where you read `gear["setup"]`. `choice`, `confirmed`, `paused_after`,
`mismatches`, `file` and `note` stay at the top. Earlier runs open as before. Results are unchanged.
- Star holes are filled by astrocore's code, which was cometproc's own ([#1316](https://github.com/mayersjd/AstroProc/issues/1316)). Results are unchanged.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip with a comet, a night, or darks, flats and bias frames in it counts as a folder of that name. What a run needs is unpacked under `_processed/_unpacked` for one target at a time, and taken away again. Run setup again: there is a new library to install. Results are unchanged for photos in ordinary folders.
- `info` lists the linear pictures that a run leaves for finishing by hand (`linear_files`), what has been done to each and what is left, and the README has them in a table ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)). Results are unchanged.
- The comet's own light and the sky are no longer taken for stars ([#1580](https://github.com/mayersjd/AstroProc/issues/1580)). Parts of the tail, rings round the coma and bright corners of the picture were left out of the comet's stack with the stars, which showed as dark bites, smooth patches and speckled areas. Stars that touch a streak along the picture's edge are found now.

**Results change:** comet pictures. Run again from **stack**.
- A comet folder's own `cometproc.json` now also decides how its photos are sorted into nights: `general.night_split_hour`, `general.min_session_files` and `general.small_sets` in it did nothing before ([#1591](https://github.com/mayersjd/AstroProc/issues/1591)). It helps with FITS files that hold no local time: they are sorted by UTC, and a night in the Americas can cross 12:00 UTC.

**Results change:** only for a comet folder whose `cometproc.json` holds one of these three settings: its nights can be divided in another way. Run again from **inventory**.
- **Fix** ([#1592](https://github.com/mayersjd/AstroProc/issues/1592)): on a night guided so well that the stars move by less than two pixels, the stars are kept. Nearly all of them were taken for warm pixels, because they stay at one place on the sensor; the frames then couldn't be lined up on them, and there was no star stack, or one with trails. A camera with large pixels or a short telescope makes this likely. Warm pixels are still left out where the field's small movement tells them from stars.

**Results change:** comet pictures of such nights. Run again from **locate**.
- Stars in the finished comet picture no longer have a grainy disc round them ([#1593](https://github.com/mayersjd/AstroProc/issues/1593)): where a star's light ends in the noise, its layer fades out.

**Results change:** finished comet pictures. Run again from **finish**.
- **Fix** ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)): the chart and the tail model no longer show steps one brightness level apart in smooth parts, nor do the other JPEGs (see astrocore). Half a level of noise is added before the rounding to 8 bits.

**Results change:** the finished JPEGs, by a level or two of 255. Run again from the **finish** stage.
- New command `adjust` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): draws a finished comet's looks again with other settings of the brightness, colour, stars and coma, at half size and at once. It is for AstroProc's window and writes nothing. Results are unchanged.
- `adjust` has noise reduction among its edits ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). The half-size drawing doesn't show it; `refinish` uses it. Results are unchanged.
- New command `refinish` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): finishes an earlier run's pictures again from the stacks and with the settings of that run plus your `--set` changes, in a new run folder. Results are unchanged.
- New option `run --no-finish` ([#1543](https://github.com/mayersjd/AstroProc/issues/1543)): every stage but the finish, for finishing the picture yourself. The run ends with each night's two stacks, linear, and `run --from finish` finishes them later in the same folder. **Fix:** `stack` on its own after a finish-only run gets a folder of its own; it wrote its stacks beside that run's pictures, which weren't made from them. Results are unchanged.

## 0.41.1

- **Fix** ([#1494](https://github.com/mayersjd/AstroProc/issues/1494)): where stars were taken out of the comet's picture, and under the stars of the star layer, the filled places got a pattern of up to 1.4 of the camera's units, about as strong as a deep stack's noise, from the way OpenCV fills pictures of decimal numbers. They now look like the sky round them. **Results change:** the comet's pictures where stars were (on the sample night by up to 7 of 255 levels in the composite, and up to 38 in the strongly stretched tail picture), and with less of that pattern the noise reduction differs a little everywhere. Run again from the finish stage.

## 0.41.0

- A mono camera's frames are calibrated with the flats of their own filter ([#1307](https://github.com/mayersjd/AstroProc/issues/1307)), and a warning says when a night's filters were stacked together into one grey picture. **Results change:** nights of a mono camera: each frame keeps the sensor's full detail, where it was smoothed as if it were a colour camera's. Run again from the first stage. Colour cameras' results are unchanged. Needs astrocore 1.68.

## 0.40.0

- A dark that is scaled to the lights' exposure no longer scales the camera's amp glow with it ([#1312](https://github.com/mayersjd/AstroProc/issues/1312)), when darks of two or more exposures show how the glow grows. With darks of one exposure only, a warning says so. `calibration.json` (`glow`) says what was done. Needs astrocore 1.67.0. **Results change:** for a camera with amp glow, when darks of two or more exposures are at hand and the dark is scaled or fitted to the lights. Run again from the calibrate stage to get them. Without amp glow, and with darks of one exposure only, nothing changes.

## 0.39.0

- The plate solve of the reference frame follows the lens's distortion ([#1308](https://github.com/mayersjd/AstroProc/issues/1308)), when its stars and Gaia's show one, so the comet's predicted place, the chart's labels and the stars used for its magnitude are right out to the corners. New setting `platesolve.distortion`: `off` keeps the flat solution. Needs astrocore 1.65.0. **Results change:** the comet's distance from its predicted place, the chart and the science report can change a little for a lens with distortion. Run again from the stack stage to get them.

## 0.38.2

- **Fix** ([#1469](https://github.com/mayersjd/AstroProc/issues/1469)): a numbered comet, such as 12P or 24P, never got its position and motion from JPL Horizons, because Horizons was asked in a form it doesn't take, so the checks, the science report and the dust-tail model that need them were left out. **Results change:** for a numbered comet these are now there, and its positions guide the plate solve, the tracking check and the picture's sky model, so its picture can change a little. Run it again from the start to get them. Other comets are unchanged.

## 0.38.1

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entries for 0.36.0, 0.37.0 and 0.38.0 now name the astrocore version that cometproc needs. The program always asked for the right one. Results are unchanged.

## 0.38.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 0.37.0

- **The comet's chart shows what else is in the picture** (#1291), with a plate solve: deep-sky objects, named stars, and other comets and asteroids with their magnitude. `finish.chart_labels`, `finish.chart_max_labels` and `finish.chart_moving_mag` choose what is labelled. `finish.json` lists each with its place in the picture (`objects`). **Results change:** `composite_chart.jpg` of plate-solved nights; the finished pictures are unchanged. Run the finish stage again. Needs astrocore 1.59.

## 0.36.0

- **The capture advice says how high the comet stood** (#1287), how much air its light crossed, and when that night it was highest in the dark. The session health report no longer takes stars that grew or dimmed as the comet sank for a drifting focus or cloud. This needs your site and the comet's place, from JPL Horizons or a plate solve. The heights are also in `session.json`. **Results change:** `capture_advice`, `session_health` and the comet's height in `optics_history`; pictures are unchanged. Run again from the locate stage. Needs astrocore 1.58.

## 0.35.0

- **Fix** ([#1201](https://github.com/mayersjd/AstroProc/issues/1201)): the star stack and the comet stack share one pool of workers, so the workers start once a run, not once for each stack (with the astrocore that comes with it; an older one starts a pool for each stack, as before). Results are unchanged.
- **Fix** ([#1203](https://github.com/mayersjd/AstroProc/issues/1203)): the calibration plan reads its calibration frames ahead with the inventory's workers (with the astrocore that comes with it), so planning many groups takes less time. The plan is the same. Results are unchanged.
- `finished/diagnosis.md` says why the composite looks the way it does, and which of cometproc's `finish` settings to change, to what, as deepskyproc's picture diagnosis does (#1249). Results are unchanged.
- **Fix** ([#1263](https://github.com/mayersjd/AstroProc/issues/1263)): a frame's row banding is measured once in the stacking, and kept for its later loads (with the astrocore that comes with it). Results are unchanged.
- **Fix** ([#1327](https://github.com/mayersjd/AstroProc/issues/1327)): a flat master over a night's own bias or flat dark got a new name in every run, since its key took that master's path, which lies in the run's folder. It now takes that master's own key, which says what it is made of. So what earlier runs measured of a flat's edges (`integrate.flat_edges`) is found again, a shared flat isn't built again in each run, and `dev/compare_runs.py samples` no longer reports `flat_edges.json` as different. Every flat master gets one new name, and is built once more, at the first run after the update. Results are unchanged.

## 0.34.0

- **Fix** ([#1378](https://github.com/mayersjd/AstroProc/issues/1378)): a saturated star inside a bright comet's coma no longer
passes for the comet's own saturated core. Good frames were rejected as "fades like a star's glare", and the warning
about a saturated centre counted stars. **Results change:** nights of a bright comet with saturated stars near it use
more frames. Run again from the inventory stage.
- **Fix** ([#1379](https://github.com/mayersjd/AstroProc/issues/1379)): a comet in a field with five or more brighter stars is found. When none of
the five strongest objects in a frame looks like a comet, the next fifteen are looked at too. **Results change:** nights
in rich star fields use frames that were rejected as having no comet. Run again from the inventory stage.
- **Fix** ([#1381](https://github.com/mayersjd/AstroProc/issues/1381)): on a well-guided night, stars that stay on the same pixels for a while are
no longer dropped as warm pixels. When the stars show how the field moved, only what stays put on the sensor and not on
the sky is dropped. **Results change:** guided nights with a little drift align on far more stars, and frames that were
placed by the comet's path or a wrong match get their own star alignment. Run again from the locate stage.
- **Fix** ([#1382](https://github.com/mayersjd/AstroProc/issues/1382)): one frame that can't be aligned on the stars no longer costs the
whole night its star stack. Such frames go into the comet stack only, and the log says how many. **Results change:**
nights with such frames get a star stack, a composite with sharp stars and an animation, and their comet stack loses
its star streaks. Run again from the stack stage.
- **Fix** ([#1383](https://github.com/mayersjd/AstroProc/issues/1383)): FITS and XISF frames that hold both the local time and UTC, as N.I.N.A.
writes them, are timed by their own UTC. The local time was converted with this computer's time zone, which is wrong
for a telescope in another one. A zone set in `site.timezone` still wins. **Results change:** for such frames, the
comet's place, chart, distances and dust-tail model from JPL Horizons, by the hours the zones differ. Run again from
the locate stage.
- **Fix** ([#1384](https://github.com/mayersjd/AstroProc/issues/1384)): a wrong camera clock is found from the comet's place even when the
comet is still within `platesolve.max_offset_arcmin` of its predicted one. For a comet that moves 2.7" a minute, an error
of an hour went unnoticed, and the log said that the comet was where the ephemeris puts it. The suggested
`site.clock_offset_s` now also counts an offset that is already set. **Results change:** the reported clock error, its
note and the log. Run again from the locate stage; pictures change only once the clock is corrected.
- **Fix** ([#1385](https://github.com/mayersjd/AstroProc/issues/1385)): the brightest stars are back in the composite. A star whose core is
saturated in every frame was taken out with its glow, and a dark patch with the diffraction spikes round it was left.
**Results change:** the composite, HDR, chart and tail-model pictures and the linear star layer of nights with saturated
stars. Run again from the finish stage.
- **Fix** ([#1386](https://github.com/mayersjd/AstroProc/issues/1386)): stars inside a bright comet's coma, and very bright stars with their glow
and spikes, are left out of the comet stack. They drew streaks across the comet pictures, which looked like jets in the
structure images. **Results change:** the comet stack and every picture made from it, on nights with a bright, wide coma
or a very bright star in the field. Run again from the stack stage.
- **Fix** ([#1388](https://github.com/mayersjd/AstroProc/issues/1388)): `--night` with a date that no comet folder has no longer says that no
comet folders were found. It names the nights there are. Two comet folders with the same name are now also pointed out.
Results are unchanged.
- **Fix** ([#1389](https://github.com/mayersjd/AstroProc/issues/1389)): in `tail_model.jpg`, the label of a line that leaves the picture is no
longer cut off at its edge, and labels no longer lie over each other. **Results change:** only the labels in
`tail_model.jpg`. Run again from the finish stage.
- **Fix** ([#1390](https://github.com/mayersjd/AstroProc/issues/1390)): the chart and the log say which magnitude is JPL Horizons'
prediction, and the chart gives the measured one with its aperture beside it. `science.txt` gives both, and says that a
coma reaching beyond the aperture is brighter than the measured value. **Results change:** the captions in
`composite_chart.jpg` and `science.txt`; `finish.json` also holds the measured magnitude. Run again from the finish stage.
- **New** ([#1392](https://github.com/mayersjd/AstroProc/issues/1392)): a sky gradient no longer shows as a second tail. With north and JPL
Horizons' directions known, the sky model takes every cell of the picture outside the directions that a tail can have,
and fits the coma's own fall-off together with the sky. A bright corner goes, and the tail and the outer coma keep their
light. New setting `finish.sky_model`; `darkest` gives the way before, which is still used on nights without those
directions. In `tail.jpg`, an uneven sky stays dark, and small differences between the colours tint the faint light
less. **Results change:** every finished picture, the linear layers and the tail series; the stacks and the photometry
don't. Run again from the finish stage.
- **Fix** ([#1393](https://github.com/mayersjd/AstroProc/issues/1393)): request the comet's
phase angle from Horizons. **Results change:** the science report and light curve show
the phase angle when Horizons returns it. Rerun from `locate` with internet access,
then rebuild the light curve. Older cached positions still work offline without an angle.
- **Fix** ([#1403](https://github.com/mayersjd/AstroProc/issues/1403)): the finish stage no longer fails for a comet that JPL Horizons
gives no magnitude. The chart leaves it out. **Results change:** such comets get their chart, animation, photometry and
tail model. Run again from the finish stage.
- **Fix** ([#1404](https://github.com/mayersjd/AstroProc/issues/1404)): `--review` pauses after any stage that `general.review_points` names. After
a stage other than inventory and locate, it ended with an error. Results are unchanged.

## 0.33.0

- With a plate solve, the star stack's `stack.fits` carries the reference frame's sky coordinates (it keeps that frame's pixel grid), and its `report.json` the solution under `sky`. The comet stack gets none: it is on the sky only at the reference time (#1226).

Results are unchanged: the pixels are the same.

## 0.32.4

- **The search for photos leaves AstroProc's `Results` link alone** ([#1189](https://github.com/mayersjd/AstroProc/issues/1189)), on Windows with AstroProc inside the photo
library. Results are unchanged.

## 0.32.3

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 0.32.2

- Asks for astrocore 1.45.0 or newer: it uses parts that older versions don't have, and stopped with an import error or refused a setting with one of those (#1148). Results are unchanged.

## 0.32.1

- The star patterns' first shift (refined on the stars after) now pads to an even length before cv2.phaseCorrelate (astrocore's `phaseshift.phase_correlate`), which is half a pixel off along an axis whose padded length is odd (#1077).

Results are unchanged: the stars refine the shift.

## 0.32.0

- Measuring the comet's centre (its sub-pixel peak and the coma's radii) is split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- **`gear.json`, and the "gear" in `session.json`, have one layout shared by every tool** ([#335](https://github.com/mayersjd/AstroProc/issues/335)):
the run's choice and confirmation at the top, and each setup under "groups". The keys they had before are still
written where they were, and earlier runs are read the same. Results are unchanged.

## 0.31.1

- Clipped stars no longer get a dark hole in their middle in fields with few bright stars (shared with deepskyproc).
**Results change:** stacks with stars clipped in every frame, where bright stars are few. Run again from the stack stage.
- A photo without a capture date no longer crashes the run.
Results are unchanged.

## 0.31.0

- **The computer's processor and memory are used by default, and some of both is left for other programs** ([#948](https://github.com/mayersjd/AstroProc/issues/948)): more
workers for the inventory, the locate stage and the stacks, sized from the free memory. A comet or star stack is now the
same for any number of workers. Its last digits can differ from an earlier version's, and now and then a value right at
the clipping limit is kept or left out. Needs astrocore 1.36.

## 0.30.1

- Internal (#333): the stack's per-frame loop is astrocore's (`astrocore.stack.accumulate`, with astrocore 1.31.1); `stack.accumulate` and `stack.exclusion` remain as names for it. The synthetic run's files are identical to before (`dev/compare_runs.py trees`). Results are unchanged.

## 0.30.0

- `calibrate.synthetic_flat` (#330, with astrocore 1.30, off by default): a night with no flats can use the vignetting fitted to the lights' own sky, marked approximate in the calibration log and `calibration.json`. Results change only with the setting on.

## 0.29.41

- The finish works on its stacks in place, lets them go once the comet and star layers are made, and makes the structure pictures without full-frame grids, so on a large sensor it holds about 13 colour frames' worth of memory instead of 24; the pictures are the same, to the bit (part of #328).

## 0.29.40

- Split drawing and labelling the curves, and loading the label font, out of drawing the dust tail model; it draws the same picture (#104).

## 0.29.39

- Split the stretched looks, writing one look and the tail pictures out of making the finished pictures; it makes the same pictures (#104).

## 0.29.38

- Split the trailing check and the soft or faint checks out of grading a comet frame; it grades the same frames (#104).

## 0.29.37

- Split the check of a guided match and the unguided match out of matching stars between two frames; it matches the same frames (#104).

## 0.29.36

- Split the sky check's per-frame look at where the comet is; it keeps, re-finds and drops the same frames (#104).

## 0.29.35

- Split the copy of an earlier run's records when a comet run reuses its stages; it copies the same files (#104).

## 0.29.34

- Internal: the sky check's first plate-solve hint and each frame's solve have their own helpers, with no change in the solves (part of #104).

## 0.29.33

- Internal: the inventory grades each light in its own helper, with no change in which lights are rejected or their notes (part of #104).

## 0.29.32

- Internal: the animation's frame cropping and per-frame colour balancing each have their own helper, with no change in the animation (part of #104).

## 0.29.31

- Internal: each frame's star and comet transforms are worked out in their own helper, with no change in the frame list (part of #104).

## 0.29.30

- Internal: the comet photometry's total magnitude estimate is its own helper, with no change in the results (part of #104).

## 0.29.29

- Internal: the science step's cache folders and its check that the dust-tail model can run each have their own helper, with no change in the results (part of #104).

## 0.29.28

- Split the removal of detections that stay put on the sensor into smaller steps; it removes the same (#104).

## 0.29.27

- Split the comet chart's lines and the compare sheet into smaller steps; they come out the same (#104).

## 0.29.26

- Split the lightcurve command into smaller steps; it runs the same (#104).

## 0.29.25

- Split the batch rotation smoothing into smaller steps; it smooths the same (#104).

## 0.29.24

- Split how the sky checks' results are taken into smaller steps; they are taken the same (#104).

## 0.29.23

- Split the frames' brightness scaling from the coma ring into smaller steps; it scales the same (#104).

## 0.29.22

- Split the choice of the comet's star system into smaller steps; it picks the same (#104).

## 0.29.21

- Split the tail time series step into smaller helpers (no change in behaviour).

## 0.29.20

- Split the finish step's crop around the comet into smaller helpers (no change in behaviour).

## 0.29.19

- Split the light curve's night table builder into smaller helpers (no change in behaviour).

## 0.29.18

- The photometric zero point from catalogue stars is split into smaller helpers. Results are unchanged.

## 0.29.17

- The comet locate stage is split into smaller helpers. Results are unchanged.

## 0.29.16

- Measuring each frame (`measure.measure_frame`) is split into smaller helpers. Results are unchanged.

## 0.29.15

- Joining a night's batches into star systems (`Night.star_systems`) is split into smaller helpers. Results are unchanged.

## 0.29.14

- The end of a run (the gear and review pauses and the automatic light curves) is split into smaller helpers. Messages and results are unchanged.

## 0.29.13

- The per-frame focal length check (`frame_focal`) is split into smaller helpers. Results are unchanged.

## 0.29.12

- The stacking run (`run_stack`) is split into smaller helpers. Results are unchanged.

## 0.29.11

- Split the comet path fit into smaller helpers; alignment is unchanged (#104).

## 0.29.10

- The light curve fit (`lightcurve.fit_law`) is split into smaller helpers (complexity 28 to 7). Its fits are unchanged.

## 0.29.9

- The inventory step (`run_inventory`) is split into smaller helpers (complexity 31 to 4). Its results are unchanged.

## 0.29.8

- Split the light curve chart into smaller helpers. The chart is unchanged (#104).

## 0.29.7

- Split the command line's main into smaller helpers. Every run, message and exit code is unchanged (#104).

## 0.29.6

- Split the stack step's run_one into smaller helpers. Stacks, maps, pictures, reports and log lines are unchanged (#104).

## 0.29.5

- Split the comet finder (comet.detect) into smaller helpers; what it finds is unchanged (#104)

## 0.29.4

- Split the sky geometry (scale and north from the plate solve or the comet's motion) into smaller helpers, with the same results (#104)

## 0.29.3

- Split the stage runner into one function per stage, with the same results (#104)

## 0.29.2

- Split the frame grader into smaller helpers; grades and scores are unchanged (#104)

## 0.29.1

- The science step (photometry, Afρ and the dust-tail model) split into smaller functions, with the same results (#104)

## 0.29.0

- The finished pictures carry their processing history as XMP (tool, version, look, finish options, the stacks they came from), readable in photo editors; needs astrocore 1.21.0 (#238)

## 0.28.0

- **How often to refocus** (#233): `session_health.md` charts star size and temperature through the night (`session_health_focus.png`) and suggests a refocus interval in minutes and degrees; manifest.csv gains `temperature_c`. Needs astrocore 1.19.0 (#233)

## 0.27.0

- Names each run's cover picture in `cover.json`: the finished composite, else a stack's preview; needs astrocore 1.18.0 (#212)

## 0.26.0

- Reads XISF frames (`.xisf`, from PixInsight or N.I.N.A.) like FITS frames. Needs astrocore 1.14.0 (#197)

## 0.25.16

- Under- or over-exposed flats are reported in the inventory, with a suggested exposure (#231). Needs astrocore 1.11.0

## 0.25.15

- Cold pixels and dead rows and columns are repaired too, with the camera's stored map on a night with no darks (#205). Needs astrocore 1.10.0

## 0.25.14

- Frames that can't be read (an empty file, a copy cut short) were left out without a word; the inventory now warns and names each file and why (#237).

## 0.25.13

- An unexpected error in a stage or the light curve is reported with its stack trace, and a night's is saved as `crash.txt` in its run folder. Needs astrocore 1.5.0 (#241).

## 0.25.12

- **Fix** ([#16](https://github.com/mayersjd/AstroProc/issues/16)): on a well-tracked night
without dithering, Locate could mistake every star for a sensor defect. It now tries to align
the repeated pattern when removing it would leave too few frames to match. On longer runs,
it follows slowly drifting stars so fixed points are less likely to skew the measured comet
speed. These nights can now produce a star stack as well as a comet stack.

## 0.25.11

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs cometproc, for example `.venv\Scripts\python.exe -m cometproc run ...`, so it can be pasted as printed. Before, it started with a bare `cometproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 0.25.10

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): on Windows, FITS and JPEG/TIFF/PNG frames
are read in the measuring workers too (they now start through astrocore's `workers.pool()`). Needs astrocore
1.1.5. Results elsewhere are unchanged.

## 0.25.9

- **Fix** ([#17](https://github.com/mayersjd/AstroProc/issues/17)): bright motion-animation frames stay finite. Animation images are stored as float32, so values above float16's 65,504 limit no longer become infinity and break the colour conversion. This also ends half-precision rounding in every animation, so animation pixels can change. The stored animation frames (in memory until they're saved, and `frames.npz` on disk) take twice the space; the stacking arrays don't change.

## 0.25.8

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55), with astrocore 1.1.2): FITS frames from an astronomy camera on a telescope now match your telescope setup by the focal length in their header (`FOCALLEN`, with or without the reducer or Barlow), instead of finding no setup and pausing at the gear check. Results change for such nights (the setup's pixel size and focal length are used). No change for DSLR raws.

## 0.25.7

- Needs astrocore 1.0; its own number readers (`night._f`, `skygeom._f`) are astrocore's `values.to_float`. No change in any result. cometproc stays at 0.x until it has been run on real comet frames.

## 0.25.6

- **Long functions split**: `finish.run_finish` (232 lines), `stack.run_stack` (183), `skycheck.sky_checks` (158) and `skygeom.sky_geometry` (157) call their steps, now functions of their own. Nothing in any result changes.

## 0.25.5

- **Time zones and the camera's GPS through astrocore**: `ephem.to_utc` is astrocore's `site.to_utc` and `ephem.gps_from_tags` reads through `frames.gps_from_tags`. Results are unchanged. Needs astrocore 0.55.
- **GPS altitude below sea level**: the camera's recorded altitude reference is now honoured, and a latitude over 90 or a longitude over 180 from damaged tags no longer gives a site.

## 0.25.4

- **The inventory and the fixed pattern through astrocore**: `run_inventory` is astrocore's inventory steps (as deepskyproc's) with the comet's own measurement, classes, grading and comet.csv; `measure_pattern` is astrocore's with each frame's comet left out. Results unchanged (the synthetic check byte for byte). Needs astrocore 0.53.

## 0.25.3

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (the video extraction, the list command, the stages of a night and the end of the run are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.25.2

- **The gear check through astrocore**: `gearcheck.prepare` and `summary` are astrocore's `gearframes.prepare` and `summary` (shared with eclipseproc). `gear.json` and the messages are unchanged. Needs astrocore 0.49.

## 0.25.1

- **The same result every run with several workers** (with astrocore 0.47.1): the sensor-pattern frames, the inventory's frames and locate's measurements are taken in the frames' order, not the order the workers finish. Its synthetic check (two workers) now writes the same 96 files every run; before, most of its pictures and stacks changed slightly between runs. One worker: unchanged.

## 0.25.0

- **Optics history across nights** (astrocore 0.47's `history`, as deepskyproc 0.23). After locate, the night's row (median star size in pixels and, with the measured image scale, arcseconds; elongation, star count, sky; the solved field's altitude and the Moon from the shared site file) goes into the library's `_processed\_calibration\optics_history.csv`, shared with deepskyproc, and `optics_history.md` / `.json` beside `manifest.csv` say whether the setup has drifted against its earlier nights. Results unchanged. Needs astrocore 0.47.

## 0.24.0

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, as deepskyproc 0.22). After locate, `capture_advice.md` and `.json` beside `manifest.csv`: the sub length against the read noise, dithering, the sampling, and the longest sub before the comet's own motion smears its inner coma (half a star width per sub), which also caps the sub length advised. Nothing in any result changes. Needs astrocore 0.46.

## 0.23.0

- **Satellite and plane trails: reported, and masked in both stacks** (astrocore 0.45's `trails`, as deepskyproc 0.21). Locate searches each frame while it measures it; a line through the comet's inner coma (the larger of 10 px, half the bright coma, 3x the half-light radius and 2x the comet's FWHM, at half resolution) is never a trail, so the comet's tail and its motion are left alone; streaks repeated in several frames are features. `locate.json` → `trails` and each frame's `trails`, `trails.jpg`; with `stack.trails` = `mask` (default) each trail is left out of its frame in the star and the comet stack (`report.json` → `trails_masked_fraction`, a `trails` map in `maps.npz`, `stacks.json` → `trails`). New settings `stack.trails`, `stack.trail_sigma`, `stack.trail_min_length`. Stacks without trails are unchanged. Needs astrocore 0.45. Synthetic check: a satellite trail in one frame is found there only (not the comet's tail), masked in both stacks and gone from the star stack.

## 0.22.0

- **Session health report** (astrocore 0.44's `health`, as deepskyproc 0.20): after the inventory, and again after locate (its star alignment and the stars' brightness), `session_health.md` and `.json` in the night's folder: cloud or haze, trailing, soft stars, the sky brightening, the optics cooling, focus drift, gaps, drift without dithering, jumps and meridian flips. In the log and the stages' outputs. Results unchanged. Needs astrocore 0.44.

## 0.21.0

- **Calibration check: dust and flats against the lights** (astrocore 0.43's `calcheck`, as deepskyproc 0.19). The inventory's `summary.json` gains `calibration_check` (each flat's age, fit, and a better-fitting flat); the stack stage checks each group's fixed pattern (measured with the comet left out) for dust the flat missed, away from bright objects in the star stack: `stacks.json`'s `calibration_check`, warnings with one item per spot, `stacks\calibration_check_<group>.jpg`. The inventory's review pause counts the warnings. Results unchanged. Needs astrocore 0.43.

## 0.20.1

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.20.0

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `site.name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.19.4

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.19.3

- Settings are merged and written by astrocore.settings, not a copy of it. Settings, init-config files and the settings list are unchanged.

## 0.19.2

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.19.1
- The camera's "default" setup is now **locked** (astrocore 0.35): wording, `gear.json` (`how`: "camera locked") and tests.

## 0.19.0
- **The measured image scale chooses the setup when no default is ticked**. A night from a
  camera with two or more telescope setups and none its default no longer pauses after the
  inventory: locate runs with the camera's pixel size (and Mirrored, when the setups agree), and its
  image scale (the plate solve, or the comet's motion and JPL Horizons) chooses the nearest setup
  when it is clearly the nearest (within 35 %), recorded in `gear.json` (`how` "camera, then the
  image scale", `scale_pick`); stack and finish use it. Two setups that fit about equally, none
  that fits, or no measurement pause after locate and list the setups with their scales. Nights
  that match a default, a folder or a lens setup give the same results as before. Needs astrocore
  0.33. Test: `test_gear_match.py`.

## 0.18.3
- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: one frame now reads "1 frame is", not "1 frame are"; a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. Needs astrocore 0.31.

## 0.18.2
- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. The shipped `cometproc_settings.json` says so. Needs astrocore
  0.27.

## Tests only (no new version)
- The end-to-end test's stand-in ASTAP is now started through astrocore 0.14.1's
  `standin.make_program`, so on Windows plate solving is on in the test too: the sky checks, the
  orientation, the plate solve against the gear and the science outputs are checked there as on
  Linux and macOS.
- `tests/test_synthetic.py` loads its `synthetic_check.py` by path under its own name, so a
  `pytest` run from the repository's root (where planetproc has a `synthetic_check` too) uses the
  right one.

## 0.18.1 — the bands from astrocore
- The stack in bands of rows now uses astrocore 0.14's shared pieces (`band_rows`, `warp_rows`,
  `mask_rows`, `add_sums`, `two_pass`, `resources.stack_plan`), which deepskyproc uses too;
  cometproc keeps its own `accumulate` and its measured memory (`stack.STACK_MEMORY`). Results
  unchanged: the synthetic nights, with one worker, at the automatic setting and at 3 bands are
  byte-identical to 0.17.0's.

## 0.18.0 — large sensors: the stack in bands of rows
- **Stacking in bands.** When even one worker wouldn't fit with the frame whole (`stack.bands`
  "auto"; or a number), each band of output rows is stacked on its own, both passes: a worker warps
  and sums only its band (`accumulate`'s `rows`), and the main process puts the bands together. The
  animation sums come from the whole frame with the first band. Results are identical: OpenCV's
  Lanczos warp gives exactly the same pixels for a band of rows; its linear warp (the masks) and
  its linear and cubic image warps round relative to the first row asked for, so those are warped
  whole and the rows taken. Checked on both synthetic nights with 1, 3 and 7 bands (every stack and
  finished picture byte-identical, with one worker), and in `tests/test_stack_bands.py`.
- **Memory, measured** (made-up 12-megapixel frames): a worker needs about 64 + 81/bands bytes per
  pixel (double sums; 64 + 57/bands single), the main process the larger of about 120 and
  32 + 132/bands. `plan_bands` takes the fewest bands with which one worker and the main process fit
  in 85 % of free memory (when nothing fits, the fewest within 5 % of the least); the workers then
  follow the memory at that band size. When one worker fits whole, nothing changes.
- **Less memory in any case:** a frame's arrays are released before the next one is read (two
  frames were held at once); workers' sums are added in place (no third copy); after stacking, the
  maps are saved and released before the pictures are written. The main process at 8 bands went
  from about 153 to 120 bytes per pixel. The numbers are unchanged.
- Each band reads every frame again, so bands take longer; the log says how many are used.

## 0.17.0 — a trailed star isn't a coma
- **A small, elongated halo must be extended across its long axis.** A faint field star trailed in a
  long exposure can fade like a coma along its trail (a real frame, the faint-star test crop: halo out to 12 px,
  slope −1.44) and passed for the comet. For a candidate whose halo reaches less than 20 px and that is
  elongated (1.3 or more), `comet.cross_extent` compares its median profile across the long axis with
  its radial profile at the same radii: about 1 for a coma (0.38 and up for faint, small comets
  with a tail and trailing in synthetic trials), 0.08 for that frame, 0.2–0.45 for synthetic trailed
  stars. Below `CROSS_MIN` (0.3) it is star-like. The limit is low on purpose, so that no comet is
  lost: of 397 synthetic comets none changed; it catches the real faint star and the clearer
  synthetic trailed stars (2 of the 6 that passed before). `cross` is in `detect()`'s candidates.
- Results on the synthetic nights are unchanged (`manifest.csv`, `comet.csv`, `locate.json`,
  `track.csv` identical to 0.16.0, raw and FITS).
- Tests: the expected failure `test_faint_field_star_is_star_like` now passes; a synthetic trailed
  star caught by the new check; small faint comets with a tail (and trailed) checked and kept.

## 0.16.0 — no chance joins of unrelated fields
- **A star match must beat chance.** Frames of an unrelated field (a star used for focusing, half an
  hour before the comet) could be joined to the comet's star system by a chance match of 3–5 stars:
  the comet-guided search widens with the time between frames (up to ±400 px), and between two
  dense fields searched that far some offset always lines up a few stars. Every match `Night.pair`
  accepts (guided, guided with rotations, triangle patterns) must now have at least as many stars
  (within `match_tol_px`) as two unrelated fields would reach by chance only with probability
  `locate.chance_alpha` (0.01; 0 = off) over that search: λ = stars landing in the frame × the
  other frame's star density × πr², the number of independent offsets (and rotations, scales)
  searched, and the Poisson tail (`register.chance_limit`). Sparse fields still join on 3 stars;
  dense fields searched far need about 8–9; a real match of the same field has far more.
- **Fixed: a stale cache in the star matching.** `register.guided_shift` cached each star list's
  FFT by its `id()`, but didn't keep the list: once a night's lists were freed, a later night's
  could get the same ids and be matched against the earlier night's stars (in a test, 191 of 200
  pairs made one after another were aligned wrongly). Only runs that process several nights in one
  go were exposed. The cache now keeps the list with its FFT and checks it on every hit. Found by
  the new tests failing now and then on Python 3.10.
- Results on the synthetic nights are unchanged (`locate.json`, `track.csv`, `focal_lengths.csv`
  identical to 0.15.0, raw and FITS).
- Tests: the strict expected failure `test_unrelated_field_not_joined` now passes, over 8 random
  fields (before: chance joins in 8 of 12 trial fields, now none, and no real pair turned down);
  `chance_limit` against star density and search size.

## 0.15.0 — focal length per frame
- **Each frame's focal length** (`focal_lengths.csv` beside `track.csv`: frame, time, scale to the
  reference, focal length, stars matched, alignment), as deepskyproc 0.16 does for its stacks. locate's alignment
  holds each run of frames at its median scale (smoothed with the rotation), so each star-aligned
  frame's own scale is measured separately (`Night.frame_scales`: a free rotation + scale + shift of
  its stars onto the reference's) and kept in `locate.json` (`scale_to_reference`). The reference's
  focal length is the measured one (plate solve, or the comet's motion and Horizons), else the gear
  setup's. A summary in `gear.json` (`frame_focal`); a change of more than 1 % over the night is a
  warning in the log and `gear.json`'s notes, not a pause.
- Tests: a made-up night whose focal length grows 1.3 % (scales recovered within 0.02 %);
  `focal_lengths.csv` and the drift note; the synthetic night's frames measured at its true scale.

## 0.14.0 — the light curve across nights
- New `lightcurve` command (and AstroGUI *Other* → *Light curve across nights*): each comet's
  newest results of every night (magnitudes, Afρ, r, Δ, phase angle from `science.json` and
  `locate.json`) in `_processed\<comet>\lightcurve_processed-<date-time>_v<version>\`:
  `lightcurve.png` (magnitude and Afρ against date, reduced magnitude against r), `.csv`, `.txt`,
  `.json`. The magnitude law m = H + 5 log Δ + 2.5 n log r is fitted: H and n with 3+ nights spread in
  r, else n held at 4. Nights without magnitudes are listed with the reason.
- After a `run` that finished nights, each of their comets with 2+ nights of magnitudes gets its
  light curve too, as a session of its own ("<comet> light curve").
- New settings: `lightcurve.enabled`, `min_nights`, `fit_min_nights`, `n_fixed`, `afrho_aperture_km`.
- Results folders of deepskyproc's targets in the same `_processed` folder are never taken for
  comets (a comet's night folders have cometproc's `comet.csv`).
- New `tests/test_lightcurve.py`: H and n recovered from made-up nights, n held with two nights,
  the newest run with results used, nights without photometry noted, the command and its events.

## 0.13.2 — locate split up
- `locate.py` (about 780 lines) is split by step, so the alignment steps can be tested on their
  own: `measure.py` (each frame's comet and stars, in worker processes), `night.py` (`Night`: the
  batches, star systems, the comet's system, the sky checks, the path, brightness and transforms,
  one method per step; reads no images), `trackout.py` (`track.csv`, `track.jpg`). `locate.py`
  runs them in order; `run_locate` and `measure_frame` are still importable from it.
- No change to processing: `locate.json` and `track.csv` are byte-identical to 0.13.1's on the
  synthetic nights (raw and FITS).
- New `tests/test_night.py`: the steps on made-up measurements (a drifting, turning mount with a
  re-centring, a starless frame): star alignment within 0.05 px of the truth, one star system
  across the re-centring, the starless frame aligned from the path, the comet's motion, brightness
  scales and weights, the choice of the comet's system. It also records a known weakness as an
  expected failure: frames of an unrelated field (a star used for focusing, 20 minutes earlier)
  can be joined to the comet's by a chance match of a few stars, because the comet-guided search
  looks far between frames far apart in time.

## 0.13.1 — docs
- README brought up to date: run folders are stamped from the first run (the outputs list shows
  `<YYYY-MM-DD>_processed-<date-time>_v<version>` and includes `gear.json` and
  `calibration_sets.json`); where Gaia's answers are cached and what is missing without a plate
  solve or without Gaia; *Limitations* without a stale version number, saying no real comet night
  has been processed yet; the end-to-end test runs on Windows too (plate solving off there); the
  suite's root workflow instead of cometproc's own.
- Removed `cometproc/.github/workflows/tests.yml`, left over from before the suite repository
  (GitHub only runs workflows at the repository root; the root workflow runs cometproc's tests).
- The "`cometproc plan` has moved" message uses a neutral example site and path.
- No change to processing.

## 0.13.0
- New `list` command (every comet folder and its nights, with the newest run folder of each;
  `--json`: an `items` event) and `--only ID` (repeatable): a comet folder name, or
  `FOLDER/YYYY-MM-DD` for one night. AstroGUI's *Choose…* button uses them (`info.choose`).
  Needs astrocore 0.10.

## 0.12.0
- Every run of a night writes its own folder stamped with the date and version, the first run
  too: `2023-02-15_processed-<date-time>_v0.12.0` (it used to go in the plain `2023-02-15`
  folder, which still counts as the oldest run). `--out DIR` still writes its first run to `DIR`
  as named. The rule is astrocore 0.9's `plan_run_folder` (cometproc's own copy is gone); needs
  astrocore 0.9.

## 0.11.1
- Windows fixes, from the first full test run on Windows:
  - `maps.npz`, `star_mask.npz` and the animation and tail `frames.npz` are closed as soon as
    they are read (astrocore 0.8.1's `load_npz`).
  - Plate solving no longer stumbles over ASTAP output in the Windows code page (astrocore 0.8.1).
- Tests: the end-to-end test works on Windows. Its fake raw readers moved to
  `tests/_fake_raw.py` with each frame's metadata in a file beside it, and reach every worker
  through `ASTROCORE_TEST_READERS` (Windows starts workers fresh, so they never saw the readers
  swapped in the test's own process). The same hook registers the FITS readers there, as
  `python -m cometproc` does. Workers now start fresh on every system
  (`COMETPROC_TEST_START=fork` for the old way), and on Windows plate solving is off in the test
  (its stand-in ASTAP is a script Windows can't run).
- Needs astrocore 0.8.1. Results are unchanged.

## 0.11.0
- The gear comes only from the shared gear file (AstroGUI's Gear tab): the `camera` and `optics`
  settings are gone (`camera.pixel_um`, `optics.focal_mm`, `optics.mirrored`, `optics.setup`;
  in older settings files and folder `cometproc.json` files they're ignored with a warning).
- `--gear-setup NAME` (AstroGUI's Run tab; default `auto`) and `--gear-confirmed`.
- Gear check (`gearcheck.py`, `gear.json` per night): after the inventory against the light
  frames' EXIF (camera, lens focal length, telescope vs lens, unmatched frames, frames matching
  different setups), after locate against the measured image scale (plate solve, or the comet's
  motion with Horizons; > 10 % off, with the implied focal length). A disagreement pauses the run
  (exit 3, `review_needed` whose resume command has `--gear-confirmed`) unless confirmed.
  Continuing skips nights that already finished.

## 0.10.0
- Reads your gear from the shared gear file (`astro_gear.json`, AstroGUI's Gear tab; astrocore
  0.7's `gear`). Each night's reference frame is matched to a setup — a folder override, your lens
  setup for the EXIF focal length, or the camera's default telescope setup — for the pixel size,
  focal length (reducers and Barlows included) and mirroring. New setting `optics.setup` ("auto",
  a setup name, or "none"). `camera.pixel_um` and `optics.focal_mm` still win when set. The log
  names the setup; `sky.json` has `gear_setup`.
- Needs astrocore 0.7.

## 0.9.0
- The observing planner moved to its own tool, **astroplan** (`_tools\astroplan`), which plans
  comets as before and also planets, the Moon, asteroids and deep-sky objects, with your gear
  setups ranked for each target. `cometproc plan` is gone (it prints where to find astroplan and
  exits with code 2), and so are `plan_comet.bat` and the `plan.*` settings; a `plan` section in an
  older settings file is ignored. `camera.model` and `camera.sensor_mm` are kept so settings files
  still load, but nothing uses them any more.
- Needs astrocore 0.6: the JPL Horizons client moved there (`cometproc.ephem` keeps its names).
  Requests are unchanged, so cached Horizons answers are still used.

## 0.8.2
- Needs astrocore 0.3: the Gaia download moved there (`cometproc.science` still offers the same
  names). Video frames are grouped one source frame shorter (the group now ends with the last
  frame's exposure), so `video.seconds_per_frame` is met exactly.

## 0.8.1 — code cleanup
- Needs astrocore 0.2. The camera table (pixel and sensor sizes) is astrocore's; cometproc's own
  copies are gone. Its extra readers are registered rather than patched in.
- The locate step is split into one function per step (`_Night` in locate.py); results are
  identical (checked on the synthetic nights).
- Unused imports removed; tests don't open windows.

## 0.8.0
- Built on **astrocore** (`_tools\astrocore`), the code shared with deepskyproc: cometproc no
  longer needs deepskyproc. Its readers (FITS, JPEG, video), plate solving and memory planning
  moved to astrocore too, so other tools can use them. Results, settings and caches unchanged.
- The camera pixel-size lookup falls back to astrocore's larger camera table.

## 0.7.1
- For AstroGUI 0.2: `info` lists `plan` under `extra_commands`, and every setting carries a `help`
  line (from the comments in config.py and deepskyproc's) and, where the values are fixed,
  `choices`.

## 0.7.0
- Tail tools (`tail.*` settings): `tail.jpg` (the comet without stars, smoothed more the further from
  the coma, log stretch that lifts the faint tail), `tail_sun_right.jpg` (turned so the tail, away
  from the Sun, points right), and a comet-aligned time series over `stack.tail_series_min` windows:
  `tail_series.gif/.mp4` and `tail_changes.gif` (each window minus the night's median, in units of
  the local noise: moving ion-tail features show as light/dark pairs).

## 0.6.0
- Science outputs in the finish stage (`science.*` settings):
  - photometry: with a plate solve, stars in the star stack are matched to Gaia DR3 (VizieR, cached),
    giving a V zero point; the comet's V magnitude in apertures fixed in arcseconds and in km at the
    comet, a total-magnitude estimate, `photometry_comet.csv`, `photometry_stars.csv`;
  - Afρ (A'Hearn) in the km apertures, with r, Δ and the phase angle;
  - dust-tail model: syndynes and synchrones from Horizons' orbit vectors, drawn over the composite
    (`tail_model.jpg`); `science.txt` / `science.json` summarise it all.

## 0.5.0
- Per-frame sky checks with ASTAP (optional): the reference, frames not aligned on the stars and a
  sample of the rest are plate solved (`platesolve.frames`). With Horizons, a frame whose tracked
  object isn't the comet is searched again where the comet should be, else left out with the
  reason; a common offset along the comet's path is reported as a camera clock error
  (`site.clock_offset_s`) instead. Frames that share too few stars are aligned through the sky;
  star alignments that disagree with the sky are replaced.

## 0.4.0
- Capture planner: `cometproc plan --designation D` (or `plan_comet.bat`). For each night from
  your site: the dark window and the hours the comet is high enough (with and without the Moon),
  its highest point and direction, brightness, distances, the Moon; your field, how fast the
  comet moves against the stars, the longest exposure before it trails (tracking mount and
  fixed tripod) and how often to re-centre; bright stars and planets nearby, with a warning
  when one could be framed by mistake and the offset from it to the comet. The best nights
  first in plan.txt; plan.csv, plan.json, best_night.png (altitudes), field.png (surroundings).
  Gear from the settings (`camera.model`, `camera.sensor_mm`, `optics.focal_mm`) or
  `--camera`, `--focal-mm`, `--pixel-um`, `--sensor-mm`.

## 0.3.0
- More inputs: FITS subs (colour or mono; IMAGETYP, UTC DATE-OBS, pixel size and site from the
  header), video (SER/AVI/MP4/MOV, averaged into frames every `video.seconds_per_frame`), and
  JPEG/TIFF/PNG from phones or cameras without raw (sRGB curve undone).
- Optional plate solving with ASTAP: image scale, north and mirroring from the reference frame;
  warns when the tracked object isn't where the ephemeris puts the comet, or the comet is
  outside the field; reports the effective focal length. Skipped with a note when ASTAP
  isn't installed.
- Worker counts follow free memory; single-precision sums when memory is short
  (`stack.sum_precision`).
- Comet detection: a faint, small coma-like blob no longer wins over a far brighter star.
- locate.py split: register.py (star matching, path fit) and skygeom.py (Horizons, ASTAP).
- Tests: unit tests, real-frame regression crops, FITS end-to-end run.
- MIT licence.

## 0.2.0
- Tells a comet from a bright star or planet: several bright objects are measured in each frame;
  a coma fades about as 1/r outside its core, a star's glare much faster. Frames with no
  comet-like object are set to reject with the reason (`inventory.star_slope`), and comet.csv
  lists each frame's profile slope and halo colour.
- Settings kept with the photos: `cometproc.json` in a comet folder (designation, site, optics,
  clock, any setting). Precedence: defaults < --config < folder file < command line.
- Observing site from the camera's GPS (EXIF) when none is set.
- Locate warns when the object moves far slower than Horizons says the comet should (needs
  `optics.focal_mm` or a lens focal length, and the camera's pixel size).
- Star mask for the comet stack: higher threshold, no streaks from sensor banding.
- Animation frames at 1/4 resolution (memory).
- Packaging: pyproject.toml (`pip install -e .` gives a `cometproc` command), pytest entry
  point, GitHub Actions workflow.

## 0.1.0
- First version: inventory, calibrate (deepskyproc), locate, stack (star- and comet-aligned),
  finish (composite, starless comet, HDR, Larson-Sekanina / 1/rho / radial, chart, animation).
