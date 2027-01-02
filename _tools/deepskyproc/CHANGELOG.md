# Changelog

Results are never overwritten: every run writes its own stamped folder
(`<night>_processed-YYYYMMDD-HHMM_v<version>`, since 0.12 the first run too).

## 3.0.0

- **Fix** ([#1662](https://github.com/mayersjd/AstroProc/issues/1662)): `refinish` warns when `--set` names a setting of a stage before the finish, such as
`stack.min_frames`, says which stage to run from instead, and doesn't record it. It changed nothing before either. Results are unchanged.
- **Fix** ([#1701](https://github.com/mayersjd/AstroProc/issues/1701)): a full disk, a read-only folder, or a table that is open in another program ends a run with one line that says what to
do, instead of a stack trace. So does Ctrl+C on a command line. Results are unchanged.
- **Fix** ([#1730](https://github.com/mayersjd/AstroProc/issues/1730)): the strip that a flat leaves along an edge is taken away also when the flat was used on nights whose framing hardly moved.
Those nights can't tell such a strip from sky, and they counted as evidence that there is none. Each measurement now says how much of
a strip it would have found at each edge, and nights that see less than half don't count there.
**Results change:** deep-sky targets whose flat leaves a strip along an edge. Run again from **integrate**. A flat's measurements from other
targets' earlier runs count again once those targets are run from **stack**.
- **Breaking change:** a run's files are in three folders ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): `finished`, with the natural, HDR and enhanced pictures; `linear`, with
`combined.fits`, `stack.fits` and the prepared stacks; and `details`, with previews, calibration, reports and everything else for checking how it went.
A script of yours that opens a run's files needs the new places: `<optics>/finished/report.json` is now `<optics>/details/finish/report.json`, `<optics>/combined.fits` is `<optics>/linear/combined.fits` and `manifest.csv` is `details/manifest.csv`. The interface page
(*Three folders in every result*) has the rule. Runs you already have stay as they are, and a later stage still works on them. Results are unchanged.
- **Results change:** with astrocore 2.0, which deepskyproc 2.0.0 already needs, and this changelog didn't say so
([#1709](https://github.com/mayersjd/AstroProc/issues/1709)): noise reduction keeps the bright parts of nebulae and galaxies ([#1377](https://github.com/mayersjd/AstroProc/issues/1377)), a high `finish.stretch_level` keeps lifting
the faint parts ([#1578](https://github.com/mayersjd/AstroProc/issues/1578)), nights without darks or with an incomplete one lose their hot pixels
([#1594](https://github.com/mayersjd/AstroProc/issues/1594), [#1617](https://github.com/mayersjd/AstroProc/issues/1617)), a nebula that fills the picture isn't taken for sky
([#1595](https://github.com/mayersjd/AstroProc/issues/1595)), and JPEGs have no contour steps ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)). Run again from **calibrate** for all of them, or from **finish** for
the pictures alone. So do astrocore 3.0's fixes for the brightest stars, the stars at the picture's edge and the faint parts of a nebula that fills the
picture. Darks, flats and masters of another date in a target's folder count from **inventory**.

## 2.0.0

- `finished/` has one more file, `adjust.npz` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): a half-size copy of the picture from before the stretch, about 2 MB per megapixel, so that its look can be changed at once. `finish.adjustable` on `false` leaves it out. Results are unchanged.
- Stacking on the graphics card ([#1266](https://github.com/mayersjd/AstroProc/issues/1266)), off until you turn it on. `graphics --install`
adds the package that it needs, finds your card, checks its answer and times it; then `stack.graphics_card` on `auto` uses it. The
colours, lining up, the outlier test and the sums run on the card, the rest on the processor, and each stack's `report.json` says
which made it. The picture is the same to within about a hundredth of its noise. Results are unchanged.
- **Breaking change:** deepskyproc needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only deepskyproc --rebuild`). Results are unchanged.
- The gear record in `gear.json` and `session.json` says `format` 2, like every tool's. Its keys are the same as before
([#1295](https://github.com/mayersjd/AstroProc/issues/1295)). Results are unchanged.
- Two recipes for `adjust` ([#1314](https://github.com/mayersjd/AstroProc/issues/1314)): **Faint detail**, the curve with its shape and where the highlights begin, and **Smaller stars** by any amount. `finish.star_reduction` takes a number from 0 to 1 as well as `off`, `light` and `strong`. Results are unchanged.
- New setting `finish.hdr_method` ([#1315](https://github.com/mayersjd/AstroProc/issues/1315)): `midtones` shows more fine detail inside bright cores in the `hdr` and `enhanced` pictures than `log`, the default. `adjust` has a recipe for bright cores, with the method, its strength and its size. Results are unchanged.
- New setting `finish.apart` ([#1316](https://github.com/mayersjd/AstroProc/issues/1316)): the nebula and the stars are stretched apart, so that the nebula can be lifted out of the sky while the stars stay small. `finish.apart_stretch`, `finish.apart_brightness` and `finish.apart_colour` are for the stars. `adjust` has a recipe for it. Off by default. Results are unchanged.
- New settings for narrowband pictures' colours ([#1317](https://github.com/mayersjd/AstroProc/issues/1317)): `finish.palette` says which line is red, which green and which blue, or `dynamic`, which mixes them by how bright they are in each place; `finish.palette_ha`, `finish.palette_oiii` and `finish.palette_sii` say how strong each line is. They work on a mono camera's SHO and HOO pictures and on a dual-band filter's HOO picture, and the stars keep their own colours. `adjust` has a recipe for them, and can draw the dual-band picture. Results are unchanged.
- **Fix** ([#1510](https://github.com/mayersjd/AstroProc/issues/1510)): folders named with a catalogue's full name, such as `Barnard 33 - Horsehead`, are processed. A folder that holds photos and isn't named as a target was passed over without a word; `run`, `inventory` and `list` now name it in one line, with how to name it. Results are unchanged for the folders that were found before.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip with a target, a night, or darks, flats and bias frames in it counts as a folder of that name. What a run needs is unpacked under `_processed/_unpacked` for one target at a time, and taken away again. Run setup again: there is a new library to install. Results are unchanged for photos in ordinary folders.
- A finish also writes `linear_prepared.fits` ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)): cropped, the gradient removed and the colour calibrated, but with no noise reduction, for finishing by hand. `finish.linear_prepared` on `false` leaves it out. `info` lists every linear picture that a run leaves (`linear_files`), and the README says what has been done to each. It said before to start from `linear_calibrated`, without saying that its noise is reduced. Results are unchanged.
- **Fix** ([#1585](https://github.com/mayersjd/AstroProc/issues/1585)): `list` works again. It ended in a traceback for every library, so **Choose…** and **Guide me** couldn't show what is in the folder. Results are unchanged.
- New command `adjust` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): draws a finished picture's looks again with other settings of the brightness, colour and local contrast, at half size and at once. It is for AstroProc's window and writes nothing. Results are unchanged.
- `adjust` has noise reduction among its edits ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). The half-size drawing doesn't show it; `refinish` uses it. Results are unchanged.
- New command `refinish` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): finishes an earlier run's pictures again, all of them or one, from the stack and with the settings of that run plus your `--set` and `--preset` changes, in a new run folder. Presets can hold every setting that AstroProc's Finish tab changes, such as `finish.stretch_method`, `finish.apart` and `finish.palette`, and a number for `finish.star_reduction`. Results are unchanged.
- New option `run --no-finish` ([#1543](https://github.com/mayersjd/AstroProc/issues/1543)): every stage but the finish, for finishing the picture yourself. The run ends with each target's nights stacked together, linear, and `run --from finish` finishes it later in the same folder. **Fix:** `integrate` on its own after a finish-only run gets a folder of its own; it wrote its stack beside that run's pictures, which weren't made from it. Results are unchanged.

## 1.36.0

- Mosaics of a target taken in panels ([#1309](https://github.com/mayersjd/AstroProc/issues/1309)): with the new setting `integrate.mosaic` on, each panel is stacked by itself, placed by its plate solve or by the stars it shares with its neighbours, matched in brightness and sky, and joined into one picture without seams, which is finished like any other. Frames are sorted into panels by where their headers say they point, or by folders named `Panel 1`, `Panel 2`. A panel that can't be placed is left out with a warning, and another one says when a flat doesn't seem to fit its panel. Off by default. Without it, a hint says when a night's frames point at several places. Needs astrocore 1.69.0. Results are unchanged.

## 1.35.0

- **Mono cameras: one picture from all your filters** ([#1307](https://github.com/mayersjd/AstroProc/issues/1307)). Frames are sorted by filter, each filter is calibrated with its own flats and stacked by itself, and the filters are lined up and put together: LRGB (or RGB), HOO and SHO, whichever they allow. In LRGB the luminance takes noise out of the colours. In HOO and SHO the weaker lines are strengthened, and the stars get their natural colours from Gaia. Each filter's own stack is kept and finished in grey. **Results change:** nights of a mono camera. Filters were stacked together into one grey picture before. A filter without flats of its own isn't divided by another filter's any more; choose one by hand if you want that. Run again from the first stage. Colour cameras' results are unchanged. Needs astrocore 1.68.

## 1.34.0

- A dark that is scaled to the lights' exposure no longer scales the camera's amp glow with it ([#1312](https://github.com/mayersjd/AstroProc/issues/1312)), when darks of two or more exposures show how the glow grows. With darks of one exposure only, a warning says so. `calibration.json` (`glow`) says what was done. Needs astrocore 1.67.0. **Results change:** for a camera with amp glow, when darks of two or more exposures are at hand and the dark is scaled or fitted to the lights. Run again from the calibrate stage to get them. Without amp glow, and with darks of one exposure only, nothing changes.

## 1.33.0

- A picture taken through a dual-band filter gets more files in `finished/` ([#1306](https://github.com/mayersjd/AstroProc/issues/1306)): `h_alpha.fits` and `oiii.fits`, the two lines apart, and `hoo.jpg` (and `.tif`), a picture with H-alpha in red and OIII in teal and the stars in their normal colours. The filter has to be in the gear setup. Stacks already made work too: run again from the finish stage. `finish.dualband` on `off` leaves the files out, and `finish.dualband_oiii` sets how strong OIII is. Needs astrocore 1.66.0. Results are unchanged: the other pictures stay as they were.

## 1.32.0

- The plate solve of a stack and of the finished picture follows the lens's distortion ([#1308](https://github.com/mayersjd/AstroProc/issues/1308)), when the picture's stars and Gaia's show one: chart labels sit on their objects out to the corners, and the sky coordinates written in the files are right there too. `integrate.across_optics` follows the difference between two optics' distortions in the same way, so that stars no longer double at the corners of the narrower field. New setting `platesolve.distortion`: `off` keeps the flat solution. Needs astrocore 1.65.0. **Results change:** the chart, the sky coordinates and, where it matches more stars, photometric colour (run again from the finish stage; from the stack stage for the stacks' own coordinates), and pictures made with `integrate.across_optics` on (from the integrate stage).

## 1.31.3

- **Fix** ([#1481](https://github.com/mayersjd/AstroProc/issues/1481)): a target taken through more than one optics is now lined up when `integrate.across_optics` is on. The integrations' image scales and plate solves were never found, so the log said "no image scale" and `all_optics` had no picture. Without a plate solve, lining up by the stars alone also works in a rich star field, where it often found no match. **Results change:** only with `integrate.across_optics` set to `align`, `one_scale` or `inset`: `all_optics` now has its report and its picture. Run again from the integrate stage.

## 1.31.2

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entries for 1.28.0, 1.29.0 and 1.30.0 now name the astrocore version that deepskyproc needs. The program always asked for the right one. Results are unchanged.

## 1.31.1

- **Fix** ([#1419](https://github.com/mayersjd/AstroProc/issues/1419)): when two telescope setups fit the photos and the
plate solve chooses one after stacking, the stack's own `report.json` names it too, with its focal length and image
scale. They stayed empty, so the finish's plate solve had to search for the scale, and couldn't warn when the picture
disagreed with the gear. **Results change:** on such nights, the star size in arcseconds in `report.json`, in the optics
history and in the capture advice, and the plate solve in the finish starts from the setup's scale. Pictures stay the
same unless that plate solve failed before. Run again from the stack stage.

## 1.31.0

- **A light-pollution filter in the gear setup now counts for the colours** (#1290). When the stars show that it was in use,
  the colours are corrected with the filter's light curve; the log says so. `finish.filter_colour` on `off` turns it off. The
  setup is read at the finish, so a filter can be added to it afterwards.
- **Photometric colour is steadier with and without a filter:** the balance is found before the camera's colour matrix.
  **Results change:** finished pictures of raw frames with photometric colour: run again from the finish stage. Stacks
  don't change.

## 1.30.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 1.29.0

- **The chart shows what else is in your picture** (#1291): named stars, the Sharpless, Barnard, Lynds and Abell nebulae, and, for a picture from one night, the asteroids and comets that were passing, with their magnitude. `finish.chart_labels` turns each kind off, and `finish.chart_moving_mag` sets how faint an asteroid may be. The lists come from VizieR and JPL the first time (JPL's search can take a minute) and are kept. `report.json` gives each object's place in the picture, type, size and magnitude. **Results change:** `chart.jpg` and `report.json`'s `chart.objects`; the finished pictures are unchanged. Run the finish stage again. Needs astrocore 1.59.

## 1.28.0

- **The capture advice says when the target was low** (#1287): how high it stood from start to end, how much air its light crossed, and when that night, or in which month, it stands higher. The session health report no longer takes stars that grew or dimmed as the target sank for a drifting focus or cloud. This needs your site (AstroProc's Site tab) and a target folder named after a catalogued object, or a plate-solved stack. The heights are also in `session.json`. **Results change:** `capture_advice`, `session_health` and the target's height in `optics_history`; pictures are unchanged. Run again from the stack stage. Needs astrocore 1.58.

## 1.27.0

- Integrate matches a night's brightness in red, green and blue apart when its stars are clearly redder or bluer than the
reference night's, as with a target lower in the sky or behind haze. When the difference looks like a filter instead,
it says so and keeps one factor. `report.json` has the factors as `brightness_factor_rgb`, and what was measured as
`star_colour`. `integrate.brightness_by_colour: false` turns it off. **Results change:** combined pictures of targets
with such nights; run again from the integrate stage.

## 1.26.2

- An unused limit on the flat-edge measurement's frames is taken out: astrocore's stacking sets it ([#1439](https://github.com/mayersjd/AstroProc/issues/1439)). Results are unchanged.

## 1.26.1

- The stack stage's gear check, the run's top level and the line-up across optics are split into smaller functions ([#1433](https://github.com/mayersjd/AstroProc/issues/1433)). Results are unchanged.

## 1.26.0

- `finished/diagnosis.md` says why the natural picture looks the way it does: a clipped black point, a gradient or banding left, a colour cast in the sky, bloated or soft stars, with the `finish` setting to change and to what. The limits come from synthetic pictures; see How it works (#1249). Results are unchanged.
- **Fix** ([#1258](https://github.com/mayersjd/AstroProc/issues/1258)): With `--review`, the command that the pause after the inventory prints keeps `--review`, so a run continued from there pauses after the stack as well; AstroProc's **Continue to the end** is offered there too (#1258). Results are unchanged.
- **Fix** ([#1327](https://github.com/mayersjd/AstroProc/issues/1327)): a flat master over a night's own bias or flat dark got a new name in every run, since its key took that master's path, which lies in the run's folder. It now takes that master's own key, which says what it is made of. So what earlier runs measured of a flat's edges (`integrate.flat_edges`) is found again, a shared flat isn't built again in each run, and `dev/compare_runs.py samples` no longer reports `flat_edges.json` as different. Every flat master gets one new name, and is built once more, at the first run after the update. Results are unchanged.

## 1.25.1

- **Fix** ([#1388](https://github.com/mayersjd/AstroProc/issues/1388)): `--night` with a date that no target folder has no longer says that no
targets were found. It names the nights there are. Results are unchanged.

## 1.25.0

- `integrate.across_optics` gains `"inset"`: the widest field with the narrower ones blended in where they cover it, brightness and background matched and a soft edge, in `all_optics`. The new setting `integrate.inset_scale` picks its image scale: `"base"` (the widest field's, the default) or `"finest"` (the finest field's, so a close-up keeps its detail; it falls back to the widest field's scale, with a warning, when the picture wouldn't fit in memory). The README says when to use which mode (#1227). Asks for astrocore 1.53.0 or newer, which has the setting (#1278).

Results are unchanged unless `integrate.across_optics` is set to `"inset"`.

## 1.24.0

- `integrate.across_optics` gains `"one_scale"`: a target taken through more than one optics also gets one picture from every field, at the widest field's image scale, in `all_optics`, which finish takes like any other optics. Each field's brightness is matched on whole stars and its background on the widest field's, the large scales and the fine detail are each combined by inverse-variance weight (a field blown up from coarser pixels gives no fine detail), and each field fades in from its edge. The default, `"off"`, is unchanged (part of #1227).

Results are unchanged unless `integrate.across_optics` is set to `"one_scale"`.

## 1.23.0

- New setting `integrate.across_optics` (default `"off"`). With `"align"`, a target taken through more than one optics has each optics' integration lined up on the one with the widest field, by their plate solves or by their stars at one image scale (also mirrored), and its brightness matched on whole stars, per colour; the figures go to `all_optics/report.json`, and a warning says when the stars' colours differ (another filter). No picture is made from it yet (part of #1227).

Results are unchanged: the setting is off by default.

## 1.22.0

- With a plate solve, the stacks (`stack.fits`, `stack.xisf`) and the integration (`combined.fits`, `combined.xisf`) carry their sky coordinates, so Siril, PixInsight or GraXpert open them placed on the sky: the stacks from the solve that already checks their image scale (no second solve), the integration from its reference stack, whose pixel grid it keeps. Each stack's `report.json` keeps the solution under `sky` (#1226).

Results are unchanged: the pixels are the same, and nothing changes without ASTAP.

## 1.21.0

- **Fix** ([#1198](https://github.com/mayersjd/AstroProc/issues/1198)): a flat that is about a percent off towards an edge of the frame left a strip of the sky's light there, which the stretch turned purple. It is now taken away when nights are combined, and faint nebula along an edge is left alone. The two are told apart by how they move: nebula moves with the stars, a flat's error stays put on the sensor. Every night that used the same flat counts, and in doubt the strip stays, for example when the frames never moved. `integrate.flat_edges` turns it off. The log and the integration's `report.json` say what was taken away, and each stack's `flat_edges.json` holds what its frames showed.
**Results change:** combined stacks and finished pictures of targets whose flat leaves such a strip. Run again from the stack stage, which measures it.

## 1.20.3

- **No more warning about "two target folders"** for AstroProc's own `Results` link ([#1189](https://github.com/mayersjd/AstroProc/issues/1189)), on Windows with AstroProc inside
the photo library. Results are unchanged.

## 1.20.2

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 1.20.1

- Asks for astrocore 1.47.0 or newer: it uses parts that older versions don't have, and stopped with an import error or refused a setting with one of those (#1148). Results are unchanged.

## 1.20.0

- `finish.stretch_method` (#206, astrocore): `ghs` or `arcsinh` next to the default `natural`, with `finish.ghs_b`, `finish.ghs_lp` and `finish.ghs_hp` for GHS. The README's settings table lists them. Results are unchanged unless `finish.stretch_method` is set.

## 1.19.0

- `stack.rejection` (#204, astrocore): `winsorized`, `esd` or `auto` next to the default `sigma`, which is unchanged. The README's settings table lists it, and each stack's report names the method used. Results are unchanged unless `stack.rejection` is set.

## 1.18.0

- **`gear.json`, and the "gear" in `session.json`, have one layout shared by every tool** ([#335](https://github.com/mayersjd/AstroProc/issues/335)):
the run's choice and confirmation at the top, and each setup under "groups". The keys they had before are still
written where they were, and earlier runs are read the same. Results are unchanged.
- The command line's run is split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- The gear check's plate-solve and per-frame focal-length steps are split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- Combining the nights' stacks (matching each stack's sky and building its weight map) is split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.

## 1.17.0

- **The computer's processor and memory are used by default, and some of both is left for other programs** ([#948](https://github.com/mayersjd/AstroProc/issues/948)):
more workers for every step that uses them, sized from the free memory, where a stack had 3 at most. A stack is the same
for any number of workers. Its last digits can differ from an earlier version's. Needs astrocore 1.36.

## 1.16.0

- `integrate.colour_vignetting` leaves a stack alone when its sky is too faint to show its colour, as in
  exposures of a few seconds through a telescope, and says so in the log. It used to fit changes of several
  hundred percent there and shift the corners' red and blue by up to 5 %. A change under 3 times its own
  error isn't applied either. This changes the combined picture where such stacks took part.
- `stack.weights` accepts `auto`, now the default: quality weights on a night when most frames are much softer
  or more trailed than the best ones, noise weights otherwise.

## 1.15.0

- **Fix** ([#906](https://github.com/mayersjd/AstroProc/issues/906)): stars no longer double or smear toward the edges when nights, or frames of one night, were framed differently. The lens's distortion between the two framings is measured from the stars and followed (`stack.distortion`, on by default). The combined `report.json` gives each stack's `distortion_px` and `worst_zone_px`, and a warning says when part of the field still doesn't line up. Results change for such nights only. Needs astrocore 1.34.0.

## 1.14.2

- `info` lists the options that only set one of the tool's settings for a run (`setting_flags`), so AstroProc edits them on its Settings tab, not the Run tab (#843). The options themselves are unchanged.

## 1.14.1

- **Integrating nights holds less memory** (#328). On three 2-megapixel stacks the integration's peak falls from about 310 bytes a pixel to about 190. At 3000 px wide it falls from 247 to 168, about 4 GB less on a 24-megapixel sensor. Each stack's own arrays are let go before the next is read. The sums and the brightest value are added to in place, and the colour vignetting is taken out in place. A polynomial sky is drawn in bands of rows, and the sums are let go before the files are written. The results are byte for byte the same. `unit_check.py` measures the peak.

## 1.14.0

- **Local normalization per frame** (#331, with astrocore 1.31): `stack.local_normalization` = `plane`, `quadratic` or `smooth` matches each frame's sky to the reference frame's place by place before stacking, so a gradient that moves during the night (the Moon rising, twilight) averages out instead of leaving a trace; `off` (the default) keeps one offset per colour, as before. The stack's `report.json` and log say how much the frames' gradients differed. The synthetic check stacks a night with it. Results change only with the setting on.

## 1.13.0

- **A synthetic flat when there are no flats** (#330, with astrocore 1.30): `calibrate.synthetic_flat` (off by default) fits the vignetting to the lights' own sky for a night with no flats and divides by it, leaving the sky's gradient for the finish. It is marked approximate in the calibration log, `calibration.json`, each stack's `report.json` (`flat`: "synthetic") and `stacks.csv`. Results change only with the setting on.

## 1.12.0

- **Field flatness map** (#329, with astrocore 1.29): each stack's folder gains `flatness.png`, star size by zone across the field with tilt or field curvature (back focus) named, and `flatness_corners.jpg`, the corners, edges and centre at full size side by side; `report.json` → `flatness` and a log line per stack. Results unchanged.

## 1.11.2

- Older CHANGELOG entries that described particular capture nights (targets, lenses, telescope stacks) are reworded to say only what changed in the tool; no code or result changes (#141).

## 1.11.1

- **Fix** ([#47](https://github.com/mayersjd/AstroProc/issues/47)): a later stage run with `--overwrite` continues in the newest run folder, but the log said "new run folder; reusing earlier stages from" that same folder. It now says "continuing in <folder>; reusing its earlier stages". A run in a new folder logs as before. Text only: results are unchanged. Needs astrocore 1.27.35.

## 1.11.0

- `finish.star_layers` writes starless.tif and stars.tif for editing elsewhere, with StarNet when it is found (#207)

## 1.10.0

- stack.drizzle (off by default): Bayer drizzle at 1.5x or 2x for undersampled, dithered fields; the report says how well the night was dithered and warns when it was not enough; the gear check and plate solve use the drizzled scale (#200)

## 1.9.0

- finish.deconvolution: sharpen the linear stack with the star shape measured from its own stars, off by default (#201)

## 1.8.0

- The finished pictures carry their processing history as XMP (tool, version, look, finish options, the stack and the night stacks behind it), readable in photo editors; needs astrocore 1.21.0 (#238)

## 1.7.0

- **How often to refocus** (#233): `session_health.md` charts star size and temperature through the night (`session_health_focus.png`) and suggests a refocus interval in minutes and degrees; manifest.csv gains `temperature_c`. Needs astrocore 1.19.0 (#233)

## 1.6.0

- Names each run's cover picture in `cover.json`: the finished natural look, else a stack's preview; needs astrocore 1.18.0 (#212)

## 1.5.0

- Finish presets: `--preset NAME` (repeatable) applies a named look to a run or the finish stage, and the `preset` command lists, shows, saves (from a finished run's report), deletes, exports and imports them; built-in presets such as `stretch-gentle` and `noise-strong` come with it; needs astrocore 1.16.0 (#198)

## 1.4.0

- `stack.weights` takes `"quality"`: frames are weighted by sharpness, roundness and star count as well as noise (needs astrocore 1.15.0) (#203)

## 1.3.0

- Reads XISF frames (`.xisf`, from PixInsight or N.I.N.A.) like FITS frames, and with `stack.outputs.xisf` or `integrate.outputs.xisf` set to true writes the linear stack and integration as XISF for PixInsight too. Needs astrocore 1.14.0 (#197)

## 1.2.0

- Under- or over-exposed flats are reported in the inventory, with an exposure that would reach the target level (#231). Needs astrocore 1.11.0

## 1.1.0

- Cold pixels and dead rows and columns are found in the darks and flats and repaired; each camera's map is kept for nights with no darks, and the calibration index says which map was used (#205). Needs astrocore 1.10.0

## 1.0.7

- The `jpeg` switch is gone from `stack.outputs` and `integrate.outputs`: nothing read it, and the preview JPEGs are always written because AstroProc and the reviews show them. A settings file that still has it loads as before, with a warning that it is no longer used.

## 1.0.6

- Every setting now has a line of help, so the Settings tab's About column explains them all. Before, 9 had none: `general.target_match`, `general.target_exclude`, `inventory.contact_sheets`, the `outputs` and `jpeg_quality` of stack and integrate, and `finish.tiff16` and `finish.jpeg_quality`. `outputs.jpeg` is marked as not read (#148).

## 1.0.5

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs deepskyproc, for example `.venv\Scripts\python.exe -m deepskyproc run ...`, so it can be pasted as printed. Before, it started with a bare `deepskyproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 1.0.4

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): on Windows, nights of FITS frames (an
astronomy camera, or the sample library) are read again instead of every file being "could not be read".
Needs astrocore 1.1.5. Results elsewhere are unchanged.

## 1.0.3

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15), with astrocore 1.1.3): a later stage run with `--overwrite` into the newest run folder (`run --from calibrate --overwrite`) no longer crashes with `SameFileError` while reusing the earlier stages. Needs astrocore 1.1.3. Results are unchanged.

## 1.0.2

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55), with astrocore 1.1.2): FITS subs from an astronomy camera on a telescope (NINA, ASIAIR, SharpCap, APT) now match your telescope setup by the focal length in their header (`FOCALLEN`, with or without the reducer or Barlow), instead of finding no setup and pausing at the gear check. The gear check no longer calls that focal length a lens on a telescope setup. Results change for such nights: the setup's pixel size and focal length give the image scale, plate-solve hints and reports. No change for DSLR raws.

## 1.0.1

- **Fix**: tzdata is a requirement, so the optics history's local times follow a named site zone on Windows instead of the computer's.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0; `integrate._f` is astrocore's `values.to_float`. No change in any result.

## 0.23.2

- **The integration split**: `integrate_optics` (197 lines) calls its steps (adding the stacks, combining them, writing the files), now functions of their own. Nothing in any result changes.

## 0.23.1

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (a night's run folder and stages, the combined targets and the end of the run are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.23.0

- **Optics history across nights** (astrocore 0.47's `history`). After stacking, each light group's row (the accepted lights' median star size in pixels and arcseconds, elongation, star count and sky level, the setup, the target's altitude and the Moon from the shared site file) goes into the library's `_processed\_calibration\optics_history.csv` (a re-run of the night replaces its row), and `optics_history.md` / `.json` beside `manifest.csv` say whether each setup has drifted against its earlier nights (from 4 nights: star size up 25 %, stars less round, fewer stars), also in the log as warnings. AstroProc's Results tab charts it. Results unchanged. Needs astrocore 0.47.

## 0.22.0

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, the same in every tool). After stacking, `capture_advice.md` (to read) and `capture_advice.json` beside `manifest.csv`, per light group: the sub length against the read noise (the calibrated frames' noise against the group's master bias or dark: "subs of 4 s: the sky's noise is 0.7x the read noise (read-noise limited), so read noise adds 68 % to each frame's noise. Subs of 30 s would lift the sky's noise to 2.0x the read noise"), dithering with an amount from the star size, and the sampling from the measured star size against the image scale. The things to change go in the log too. Nothing in any result changes. Needs astrocore 0.46.

## 0.21.0

- **Satellite and plane trails: reported, and masked before stacking** (astrocore 0.45's `trails`). Each frame is searched for straight streaks while it is measured; streaks at the same place in several frames (spikes, nebula edges, bad columns) are ignored. With `stack.trails` = `mask` (the default) each trail's pixels are left out of its frame before both stacking passes, so a stack too small for the clip (under `stack.min_clip_frames`) or several trails over the same sky can't leak into the result; `report` only reports, `off` skips the search. Each stack's `report.json` → `trails`, `trails.jpg` with the trails drawn, a `trails` map in `maps.npz`, and a log line ("1 of 11 frames carried satellite or plane trails; 0.25 % of pixel values masked before stacking; no frame discarded"). Stacks without trails are unchanged to the bit. Needs astrocore 0.45. Synthetic check: the trails of the 11-, 6- and 3-frame stacks found in their frames only and removed (the 3-frame stack, which can't be clipped, kept 311 ADU of its trail before), none on the night that has none.

## 0.20.0

- **Session health report** (astrocore 0.44's `health`): after the inventory, and again after stacking, `session_health.md` and `.json` in the night's folder tell the night as a timeline per light group: cloud or haze, trailing, soft stars, the sky brightening, the optics cooling, focus drift, gaps, and from the stacks' registration drift without dithering (or frames that hardly moved, or that were dithered), jumps and meridian flips, dimming stars. Listed in the log and in the stages' outputs. Results unchanged. Needs astrocore 0.44. Synthetic check: night 1's steady, undithered drift is found.

## 0.19.0

- **Calibration check: dust and flats against the lights** (astrocore 0.43's `calcheck`). After the inventory, `summary.json`'s `calibration_check`: each group's flat, its age against the lights (a library flat over 30 days away is a warning), a flat that fits the vignetting no better than none, and a library flat that fits clearly better than the one chosen. After stacking, each stack's `report.json` and `stacks\summary.json`: the dust shadows the flat does not cover and the dust the flat carries that the lights no longer have, from the fixed sensor pattern, named by where they are, with the flat set and its age, as warnings with one item per spot, and `calibration_check.jpg` with them ringed. The review pauses after the inventory and after stacking count the warnings. Results unchanged. Needs astrocore 0.43. Synthetic check: the dust shadow the flat misses is found where it is, and only it (the nebula's core is left out).

## 0.18.5

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.18.4

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.18.3

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.18.2

- `refresh_results.bat` asks for the photo library (drop it on the file, or type it) instead of using a fixed `D:\Astrophotography`; the old `ci/` workflow copy is gone (the repository's own workflow runs the tests).

## 0.18.1 — the camera's default setup is now "locked"

- Wording, `gear.json` (`how`: "camera locked") and tests, from astrocore 0.35. Nothing else changes.

## 0.18.0 — the plate solve chooses the setup when no default is ticked

- **The image scale chooses among a camera's telescope setups**. A light group from a camera
  with two or more telescope setups and none its default (one camera on a telescope with and without a
  reducer) no longer pauses after the inventory. It is stacked with the camera's pixel size (no focal
  length yet), then the stack's plate solve chooses the setup: the nearest, when it is clearly the
  nearest (within 35 %), recorded in `gear.json` (`how` "camera, then the image scale", `scale_pick`
  with the measured scale and the runner-up). The plate solve gets the setups' middle scale as its
  hint (a blind try follows). Two setups that fit about equally, none that fits, or no plate solve
  (ASTAP missing, `platesolve.check_stacks` off) pause after stacking and list the setups with their
  scales. Groups that match a default, a folder or a lens setup give the same results as before.
  Needs astrocore 0.33.

## 0.17.1 — the gear check's steps from astrocore

- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. Needs astrocore 0.31.

## 0.17.0 — large sensors: the stack in bands of rows

- With astrocore 0.14: when even one stacking worker wouldn't fit with the frame whole, each group
  is stacked in bands of rows (`stack.bands`, "auto"), with exactly the same result. A 61-megapixel
  camera stacks in 16 GB.
- The stacking workers now follow the measured memory for the camera's actual size (they assumed
  8 megapixels), and the stack uses less memory in any case (see astrocore 0.14).
- Checked: the synthetic nights at 1 and 3 bands with one worker give byte-identical stacks and
  finished pictures.

## 0.16.0 — row banding per frame, focal length per frame

- **Row banding removed from each frame before stacking** (astrocore 0.13, `stack.deband_frames`,
  on): 0.15 removed what was left of it in the finished picture; now each frame's rows are evened
  out before the frames are added, so undithered frames that drifted along the rows no longer
  stack it into streaks. Only frames whose rows clearly stand out from
  their noise are changed. The stack log says how many; `frame_banding` in each stack's report.
- **Each frame's focal length** (`stacks/focal_lengths.csv`: frame, group, time, scale to the
  reference, focal length): from how much its stars had to be scaled to line up with the stack's
  reference frame, whose focal length is the plate-solved one when the stack was solved (else the
  gear's or EXIF's). A summary per group in gear.json and session.json (`frame_focal`); a change of
  more than 1 % over the night (refocused, spacing slipped, zoom knocked) is noted as a warning,
  not a pause. (Frames more than 3 % off the reference don't align at all.)
- Needs astrocore 0.13.

## 0.15.0 — short stacks aligned, colour corners, row banding

- **Short stacks aligned**: short stacks (6-8 frames, spread over several
  pointings, so usable over only a quarter to half of their field) were left out as "too few
  stars": star detection measured the noise with the unusable part counted as zeros and found
  nothing. Now it measures it where the stack is usable (astrocore 0.12), and a stack with fewer
  than the usual 8 matches is accepted with 4 when a stack of the same night agrees on its
  rotation and scale (`aligned_by: "same night"` in the report), so such stacks are now used.
- **Colour vignetting** (`integrate.colour_vignetting`, on): each stack's colour change from the
  middle of the field to its edge (a flat from another night can leave the corners of the sky
  around 1-2 % redder) is measured on the sky and divided out before the stacks are
  combined; green, and so the brightness, untouched. Report: `colour_vignetting` per stack.
  (0.14's finish already hid the pink corner in the pictures; this fixes it in the linear data.)
- **Row banding that changes along the row** (astrocore 0.12's finish): the horizontal streaks left
  by short, undithered frames that drifted along the rows.
- Needs astrocore 0.12.

## 0.14.0 — a cleaner, darker finish

Compared with hand-processed pictures (DSS and an editor), the automatic ones had a brighter,
grainier and blotchier sky, black specks, and stars in solid, clipped colours. With astrocore 0.11:

- **`natural` is new**: the sky about 14-18 of 255 (it was 33) and clean -- where there is only sky,
  brightness and colour are averaged out (`finish.background_smoothing`, `sky_smoothing_px`,
  `sky_grain`); the black specks are gone; faint nebulosity and galaxy arms keep their
  brightness above the darker sky (`finish.stretch_level`). On test targets the sky's grain
  fell 2-3x and its blotches 2x.
- **Stars**: in their true (pale) colour by default (`finish.star_colour = "true"`), without the
  saturation boost (`finish.star_saturation`), cores fading to white; small stars lose their
  red/blue fringes. Stars with a clipped colour channel: 10-20 % -> 1-2 %.
- **Edge tints**: a colour tint along a frame edge (such as a red strip along one side)
  is removed with the sky (`finish.background_colour_detail`).
- **Colour balance**: stars inside a bright nebula are no longer trusted; with too few others, the
  balance this camera gave with its other optics is used (a balance taken from stars mostly
  inside a nebula's glow had turned the nebula's core teal and the field's stars cyan).
- `eye` is no longer made by default (`natural` now shows stars the same way); add it with
  `finish.looks`.
- Needs astrocore 0.11. Only the finish changed: `run --from finish` re-finishes every target in
  about a minute each.

## 0.13.0 — choose targets and nights

- New `list` command: every target and its nights that a run would process, with the newest run
  folder of each (`--json`: an `items` event). AstroGUI's *Choose…* button shows it with tick
  boxes (`info.choose`).
- New `--only ID` (repeatable) on `run` and every stage: a target folder name for all its
  nights, or `TARGET/YYYY-MM-DD` for one night. Exactly what's named is processed (no cross
  product as with `--target` and `--night`).
- A target with only some nights named is **combined from those nights alone**; its
  `session.json` and `integrate.json` list them (`"nights_chosen": true`).
- A combined run only continues in a run folder made from the same nights (before, an integrate
  after a finish-only run wrote into that run's folder), and a finish-only run finishes the
  newest integration made from the target's nights.
- Needs astrocore 0.10.

## 0.12.0 — every run in a stamped folder

- The first run of a night or of `combined` is stamped too: `<night>_processed-<date-time>_v0.12.0`,
  `combined_processed-...` (it used to go in the plain `<night>` / `combined` folder). Plain
  folders from earlier runs are kept and count as the oldest run. `--out DIR` still writes its
  first run to `DIR` as named. Needs astrocore 0.9.

## 0.11.1 — Windows fixes

- Each stack's `maps.npz` is closed as soon as it is read (astrocore 0.8.1's `load_npz`).
  Windows kept the files open, so the end-to-end test couldn't clean up its folder; the same
  could block moving or deleting result folders while deepskyproc was running.
- Plate solving no longer stumbles over ASTAP output in the Windows code page (astrocore 0.8.1).
- Tests: `synthetic_check.py` closes the `maps.npz` files it reads itself (one stayed open
  until the test ended, so Windows couldn't delete the test's folder).
- Needs astrocore 0.8.1. Results are unchanged; a re-run makes `_v0.11.1` folders as usual.

## 0.11.0 — the gear comes from the shared gear file

- **One source of gear**: the pixel size and focal length come only from the shared gear file
  (`_tools\astro_gear.json`, AstroGUI's Gear tab; `ASTRO_GEAR` overrides the path). Each night's
  light groups are matched to a setup (folder override, lens focal length, the camera's default
  setup), or `--gear-setup NAME` names one for the run. The setup gives the plate-solve hints, the
  stack reports' `image_scale_arcsec_px` and `fwhm_arcsec_median` (and `gear_setup`), the FITS
  `FOCALLEN`/`XPIXSZ`/`TELESCOP` keys and the chart's scale. Without a gear file: EXIF and the
  built-in camera list, as before.
- **Removed settings**: `camera.pixel_um` and `platesolve.focal_mm`. In a settings file or `--set`
  they are ignored with one warning ("settings no longer used: the gear comes only from AstroGUI's
  Gear tab").
- **Gear check**, pausing like a review point (exit 3, even without `--review`): after the
  inventory (the frames' EXIF against the setup) and after stacking (each stack plate-solved and
  its image scale compared with the setup's, 10 %, giving the focal length it implies;
  `platesolve.check_stacks`). The message ends with the command to continue (`--from <next stage>`,
  the `--gear-setup` used, `--gear-confirmed`); continuing skips nights and targets already done.
  Recorded in each night's `gear.json` and `session.json`. The finish warns too when its plate
  solve is more than 10 % off.
- New `--gear-setup` and `--gear-confirmed` on `run` and every stage command; `info` lists
  `requires` and the gear options.
- Tests: `tests/gear_check.py`; every test uses its own gear file (`tests/conftest.py`).
- Needs astrocore 0.8.

## 0.10.0 — no more colour blotches in the sky

- **Large colour blotches in the faint sky** (red, green and blue patches a few hundred pixels
  across) are faded: `finish.sky_colour` = `compare` (default: the colour all
  nights agree on is kept, colour that changes from night to night is faded), `smooth` (faded where
  the sky has no brightness to carry colour; used for single-night targets), `neutral` (stronger) or
  `keep`. The comparison is measured while integrating (`maps.npz`), so re-run `--from integrate`.
- **Integration no longer copies one night's sky colour onto the others**: each stack's brightness is
  still matched to the reference with a smooth surface, but its colour only with a quadratic
  (`integrate.colour_match`). Before, the combined picture's large-scale colour was the reference
  night's (closely correlated with it), so adding nights didn't even it out.
- **Photometric colour for wide fields**: Gaia is asked for in ~1.25-degree cones (a 200 mm field
  needs ~20), each answered in seconds, instead of one cone the servers took minutes over; the
  wait per request is 120 s.
- Needs astrocore 0.5.

## 0.9.0 — choosing how the pictures look

- **Picture options** (AstroGUI drop-downs, or `--set`), each a quick `--from finish` away:
  - `finish.star_colour`: `measured` (the camera's colours, as before), `true` (each star's
    temperature colour, pale, as in the eye look; the old value `eye` still works) or `white`;
    `finish.star_colour_amount` from 0 (white) to 1.5 (stronger).
  - `finish.star_reduction`: `off`, `light`, `strong` (smaller stars, nebula untouched).
  - `finish.stretch`: `gentle`, `normal`, `strong` (the faint parts' brightness; `gentle` suits short
    total exposures), and `finish.noise_reduction`: `off`, `light`, `normal`, `strong`. The detailed
    settings behind them (`sky_level`, `shadows_mad`, `denoise`, `colour_denoise`) now default to
    "from the preset" and still win when given.
  - `report.json` of each finish lists the options used.
- **Your own processing is left alone**: folders named like "Manual Processing", "Edits", "Exports",
  "Final", "Backup" or "Temp" are not searched for targets (`general.skip_folders`). 0.8 took hand-processed
  results in such a folder (JPEG/TIFF) for targets and made a second, partial set of
  combined folders. Two target folders with the same name: the top-level one is used, with a warning.
- **Gaia mirrors**: photometric colour asks VizieR's mirrors (Harvard, Pune, Tokyo) when Strasbourg
  doesn't answer, and stops asking for the rest of the run when none does.
- Needs astrocore 0.4.

## 0.8.0 — photometric colour, charts, more inputs

- **Photometric colour calibration** (`finish.colour = "auto"`, the new default): with ASTAP
  installed, the integration is plate-solved and its stars matched to Gaia DR3; their BP-RP
  colours set the red and blue gains (a blue cluster stays blue). `colour_calibration.jpg`
  shows the fit. Without ASTAP or internet the star balance is used as before, and the log says
  why. New settings: `platesolve.*`, `finish.photometric_min_stars`, `finish.photometric_mag_limit`.
- **Annotated chart** (`chart.jpg`): RA/Dec grid, NGC/IC/Messier objects in the field (bundled
  OpenNGC), north/east, scale bar, field and orientation. The plate solve also goes into
  `linear_calibrated.fits` as WCS keywords.
- **FITS subs, JPEG/TIFF/PNG-only folders and SER/AVI/MP4 video** are read (FITS `IMAGETYP`
  sorts darks/flats/bias, also in the calibration library). New setting `video.seconds_per_frame`.
- Needs astrocore 0.3.

## 0.7.1 — code cleanup

- Needs astrocore 0.2 (one camera table with more precise pixel sizes, e.g. 4000D 4.29 µm; reader
  registry; unused code removed). Results otherwise unchanged.

## 0.7.0 — shared core

- The building blocks moved to **astrocore** (`_tools\astrocore`), shared with cometproc:
  frames, stars, calibrate, calib_library, stack, finish, render, starcolour, inventory,
  sessions, events, exifcache, cameras and the default settings (`astrocore/defaults.py`).
  deepskyproc keeps its command line, settings and integration. Results, calibration masters,
  caches and settings are unchanged; the old module names (`deepskyproc.frames` …) still work.
- Settings now carry a description and, where the values are fixed, the choices (for AstroGUI).

## 0.6.0 — other cameras, other folder layouts, sharing

- **More cameras.** Canon CR3 and other raw files are read without `exifread`
  (a built-in metadata reader for CR3, RAF and TIFF-based raws: CR2, NEF, ARW,
  DNG, PEF, ORF, RW2). `exifread` is still used first when installed.
- **Fujifilm X-Trans.** Non-Bayer sensors are binned 3×3 into an ordinary
  RGGB mosaic (2/3 the size, no colour artefacts, calibration stays exact).
- **Image scale.** A camera table (pixel pitch per model) gives arcseconds
  per pixel and the star size in arcseconds in each stack's `report.json`
  and the log, when the lens or telescope focal length is known.
  `camera.pixel_um` overrides the table (now `null` = look it up).
- **Any folder names.** `general.target_mode = "any"` treats every
  top-level folder with raw files as a target, so libraries that don't use
  catalogue names (M42, NGC 7000 ...) work.
- **Calibration anywhere.** Top-level folders named like Darks, Flats, Bias
  or Calibration are calibration libraries too (`general.calibration_auto_dirs`);
  a calibration folder whose path doesn't say bias/dark/flat is classified from
  its frames instead of being skipped.
- **Small sets.** A target with only a few frames (fewer than
  `general.min_session_files` on every night) is still processed and stacked,
  even from a single frame (`general.small_sets`).
- **Memory-aware workers.** Default worker counts allow for free memory as
  well as CPU cores (fewer workers on small machines instead of running out).
- **Sharing.** MIT licence, `pyproject.toml` (`pip install .` gives a
  `deepskyproc` command), CHANGELOG, a GitHub Actions workflow (`ci/`) testing on
  Windows and Linux.
  The tests no longer need `fork`, so they run on Windows; quick unit checks in
  `tests/unit_check.py`.

## 0.5.0 — colour and noise fixes

- Sky neutralisation on a smoothed copy, repeated after noise reduction
  (fixes a red cast on faint fields).
- Noise reduction measures the noise per scale and smooths colour linearly at
  low signal, with a large-scale sky colour average and dark-speck fill
  (a cleaner faint nebula).
- Row/column banding removal checked against a diagonal null (no false fixes).
- Colour balance remembered per camera + optics (`colour_balance.json`) and
  used for fields with unusual stars.
- Integration: saturation weighting and a wider edge feather (fewer streaks
  and seams in wide fields).

## 0.4.0 — "eye" star colours

- New `eye` look: stars coloured as the eye would see their temperature
  (blackbody → CIE 1931 → sRGB).

## 0.3.0 — calibration fixes

- Darks with light leaks are rejected; masters need a minimum frame count.
- Dark optimisation: the dark current is fitted to each light (warmer nights).
- Fixed-pattern removal for drifting (undithered) lights (walking noise).
- Flats weighted by optical throughput; background model starts from a banded
  fit.

## 0.2.0 — finishing stage

- Crop, light-pollution gradient removal, camera colour matrix, star white
  balance, chromatic aberration correction, noise reduction and stretched
  looks (natural, HDR core, enhanced).

## 0.1.0

- Inventory, calibration, stacking and HDR integration of every night of every
  target in a photo library.
