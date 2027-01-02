# Lunar processing (lunarproc)

Lunar processing turns videos and bursts of photos of the Moon into one sharp picture each. It finds
every Moon capture in your photo library, calibrates and stacks it, sharpens and finishes it, and reports
the Moon's phase, libration and colongitude. It joins close-ups taken one after another into a picture of
the whole disc, and combines a mono camera's red, green and blue captures into colour. It is for anyone
who films or photographs the Moon through a telescope or a long lens.

How each step works, with its sources and the tests that check it, is in
[How lunar processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder whose name says Moon or Lunar**, anywhere in your photo library, such as
  `Moon/2026-05-26/`, or say it in the files' names, such as `2026-05-26/moon_2130.ser`.
  [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives the rules. Darks and flats go in
  folders named so near the captures. A zip file works like a folder
  ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope or lens, any filters, and
  any Barlow lens, reducer or star diagonal, as a setup. Lunar processing takes the gear only from there,
  and checks it against every capture [[1](#ref-astrocore-gearcheck-check_capture)].
- **Set your site** in AstroProc's **Site** tab. The Moon's size, libration and drift are then worked out
  as seen from your site rather than from the Earth's centre, which differ by up to about 2 % and a degree
  [[2](#ref-lunarproc-pipeline-moon_report)].

## Quick start

**In AstroProc:** pick **Lunar processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **Pause at the review points** on, and press **Run now**.

The run pauses after the scan so that you can check `catalog.csv`; then press **Continue**.

**From the command line**, in the `_tools/lunarproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m lunarproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m lunarproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own, such as
`_processed/Moon/2026-05-26/<capture>_processed-<date and time>_v<version>/`, with the picture in `finished/final.png`.

## What it reads

In folders whose name says Moon, Lunar, Luna, Mond or Lune (`general.targets`) [[3](#ref-astrocore-captures-detect_target)]:

- **Videos:** SER, AVI, and MP4 or MOV from a camera or a phone.
- **Bursts of stills:** JPEG, TIFF, PNG, camera raw (CR2, CR3, NEF, ARW, DNG and others) or FITS files of
  the same size and exposure, taken within `burst.max_gap_s` of each other. A single raw is a capture too.
- **FITS cubes:** many frames in one file.
- **When each was taken** comes from a video's frame times or settings file, a FITS file's `DATE-OBS`, a photo's EXIF
  data, or the file's name, such as `20260501_093000` [[4](#ref-astrocore-captures-_taken_time)]. Without any of them a capture is filed under
  `undated`, or under the date in its folder's name. Then the Moon's phase and libration are left out, and close-ups aren't joined
  into a mosaic.
- **Calibration:** darks, bias frames, flats and flat-darks, in folders named so (`darks`, `flats`,
  `dark flats`), or marked by SharpCap's frame type or a FITS file's `IMAGETYP`.

Each capture is a **whole disc** (all of the Moon in the frame, at any phase) or a **close-up**. Its filter
comes from a FITS file's `FILTER`, a SharpCap or FireCapture settings file, or a word of its file name
that names a colour filter, such as `Moon_221015_R.ser` or `moon_IR685.ser` [[5](#ref-astrocore-lrgb-channel_of)].

## What it does

For each capture [[6](#ref-lunarproc-finish)]:

| Step | What happens |
|---|---|
| Calibrate | A dark from the same camera, size, gain and exposure, or a bias; hot pixels; a flat from the same session, less its flat-dark, which takes out dust and vignetting. A dusty flat from another session gives a warning. |
| Stack | A whole disc, a crescent too, is followed frame by frame, and the best frames are kept for each part of the disc. A close-up is aligned on its craters. |
| Check the gear | The Moon's measured size against the size the setup and the Moon's distance give, crescents too. A mismatch pauses the run. |
| Sharpen | The blur, measured across the **lit** limb only or, in a close-up without one, from its detail, is undone as far as the noise allows. The dark limb and the terminator are no edge of the blur. |
| Lift the terminator | `finish.terminator_lift`, from 0 to 1, lifts the slow fall of the light towards the terminator while each crater keeps its own shading, so that the bright limb and the terminator both read. The night side stays dark. |
| Contrast | Crater and mare detail are raised by `finish.contrast`. |
| Colour | For a colour camera: `neutral` grey, `natural` (its faint true colour), `mineral` (that colour raised by `finish.saturation`), or `as-shot`. |
| Orientation | `lunar` (the Moon's north up), `celestial` (north up, east left) or `as-shot`. |
| Report | The phase, libration in longitude and latitude, colongitude, the position angles of the axis and the bright limb, the size and the distance, in `report.json`. The lit share is measured too, and a warning asks whether the capture's time is right when it disagrees with the ephemeris. |

A star diagonal's mirror image is turned back first. The setup's filters decide how a capture is
processed: IR-pass, red, ND and polarising filters give a grey finish. With no filter in the setup, the
picture's colour is looked at; deep red alone is a red or IR-pass filter on a colour camera [[7](#ref-astrocore-lightpath-guess)].

**Which way is north:** from `finish.camera_pa_deg` when you give the camera's angle. Otherwise it comes
from the disc's drift across the frames with the mount's tracking off, less the Moon's own motion among
the stars. Failing that, it comes from where the lit side lies, at any phase but full, or for a part of the disc, from how its lit part fits the phase, to within 15
degrees in the test [[8](#ref-astrocore-orient-north_from_lit_part)]. When neither can tell, the picture is left as shot, with a warning [[9](#ref-astrocore-disctool-north)].

## Colour from a mono camera

A mono camera's captures through red, green and blue filters are a **colour set** when they are taken one
after another, each within `colour_sets.max_gap_min` of the one before, with the same camera and frame
size [[10](#ref-astrocore-lrgb)]. A luminance (clear, or UV/IR-cut) or an IR-pass capture can be part of the set too.

- Each channel is processed as a capture of its own, in grey.
- The channels are aligned onto the luminance, else green. They are turned and shifted, which takes out
  field rotation between filters on an alt-az mount. Then the small warp left between them is taken out,
  so that crater rims don't come out coloured.
- The colour is balanced so that the Moon's average is grey. With a luminance (or IR), the brightness and
  detail are the luminance's and the colour is from red, green and blue (`colour_sets.lum_weight`).

The set is finished as `colour_sets.colour` (`mineral` by default, or `natural`), in
`<date>/colour_HHMM-HHMM_processed-…/`.

## Mosaics

Close-ups taken one after another, each within `mosaic.max_gap_min` of the one before, with the same
camera, frame size and filter, are a **mosaic** [[11](#ref-astrocore-disctool-process_mosaic)]. Each panel is processed as a capture. Then the
panels are aligned on their overlaps, matched in brightness, blended, checked against the Moon's size, and
finished like a whole disc, in `<date>/mosaic_HHMM-HHMM_processed-…/`. A mosaic is turned to north from
its lit side, or from `finish.camera_pa_deg`.

## Lunar eclipses

A capture taken during a lunar eclipse, between its first and last penumbral contacts, is **left to eclipse
processing** (eclipseproc), which makes the composite of the Earth's shadow and the timelapse [[12](#ref-astrocore-sunmoon-eclipse_at-2)].
The contacts are the same wherever the Moon is up. A capture in a folder named for a lunar eclipse, within
17 hours of one, counts too. Such a capture has the status `handoff` in the catalogue, with a warning. Set
`general.eclipse_frames = process` to stack it here anyway.

## What it makes

The files of each result are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
the labelled picture, the noise and reports [[13](#ref-astrocore-layout)].

```
_processed/Moon/catalog.csv, catalog.json            the catalogue (set process = no to leave a capture out)
_processed/Moon/<date>/<capture>_processed-<date and time>_v<version>/
    finished/final.png, .tif, .jpg                   the finished picture (TIFF: 16-bit), with an sRGB profile
    linear/stack_linear.tif                          the stack (32-bit float, linear)
    details/noise_linear.tif                         its noise, in the same units
    details/final_labels.jpg                         with labels.picture: the features near the terminator, named
    details/report.json                              what was done, the gear, the limb, the phase,
                                                     libration and colongitude
    details/session_health.md, .json                 what happened during the capture
    details/capture_advice.md, .json                 what to change next time
    linear/best_frames.ser                           with stack.best_frames: the best frames, cropped
    session.json                                     what the run is: the tool, its version and the photos
_processed/Moon/<date>/mosaic_HHMM-HHMM_processed-…/  a mosaic, with details/coverage.png
_processed/Moon/<date>/colour_HHMM-HHMM_processed-…/  a colour set
```

- **`stack.best_frames`** (a share such as `0.25` or `"25%"`, or a number of frames such as `500`) also
  writes `best_frames.ser`: the best frames, cropped and centred on the Moon's disc and calibrated but not
  debayered, in time order with each frame's time, for AutoStakkert! or RegiStax.
- **The session health report** follows each capture from its frames: cloud passing, frames where the
  Moon was lost, the seeing getting worse, and drift across the frame [[14](#ref-astrocore-health-capture_report)]. A close-up has no disc to
  follow, so it gets no drift. It only reports.
- **The capture advice** says what to change next time [[15](#ref-astrocore-advisor-capture_advice)]: the focal ratio against the pixel size.
  A focal ratio 3 to 5 times the pixel size in micrometres samples best; this needs the optic's aperture
  in the Gear tab. It also covers clipping or a dim Moon, single frames longer than 20 ms, too few frames, and a slow frame rate. It
  only advises.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[16](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| The stack (untouched) | `linear/stack_linear.tif` | The best frames, calibrated, aligned and stacked. Brightness scaled to fit the file | Sharpening, colour balance and the stretch |
<!-- linear files: end -->

`details/noise_linear.tif` is the stack's own noise, in the same units.

## Time and memory

By default a run works on several captures at a time: as many as the processor and the free memory allow, and
at most 8, because they all read from the same disk [[17](#ref-astrocore-lucky-sidebyside)]. A capture takes about 800 bytes for each pixel of the disc's square in colour and 550 in mono: up to about 4 GB
for a disc in a frame 2,000 pixels high in colour. The
processor's other threads measure each capture's frames. One processor thread in eight and an eighth of the
computer's memory are left free, and the work runs below normal priority, so other programs come first
[[18](#ref-astrocore-resources-use)].

`--workers N` sets how many captures are worked on at a time, and `stack.measure_workers` how many processes
measure one capture's frames. The pictures are the same whatever the numbers [[19](#ref-lunarproc-side_by_side)]. A
capture's log lines come when it is done.

## Other commands

- **`list`** shows the folders, captures, mosaics and colour sets a run would process, for picking with
  `--only`; AstroProc's **Choose…** uses it.
- **`file FILE…`** processes one capture file, or several images as one burst, from outside the library.
- **`scan`** and **`process`** run one stage each; **`init-config FILE`** writes every setting with its
  default.

- **`fit STACK RESULT`** learns a look from a picture you finished by hand [[20](#ref-lunarproc-teach)].
  `STACK` is a run's `stack_linear.tif` (or another unsharpened stack), and `RESULT` is the picture you made
  from it, at the same scale and orientation (a crop is fine, a turn to north isn't). It finds the
  sharpening, terminator lift, contrast and gamma of lunarproc's own finish that come closest on the lit
  part of the disc. It writes them to `lunarproc_reference.json` next to the result (or `--out`), and adds
  the pair when the file is already there. `--light` says which kind of light the pair is
  (`white-light`, `red` or `blue`). `--noise` names the stack's noise image when it isn't the run's own
  `noise_linear.tif`, and `--name` says in the file what the pair is. Set `finish.reference` to the file, and captures of that light start
  from its settings. A setting you give yourself still wins. A grey picture also sets a grey finish; a
  coloured one leaves `finish.colour` as it is.
- **`earthshine RUN RUN…`** merges runs of one crescent taken at different exposures into one picture
  that shows the earthlit part and the sunlit crescent together [[21](#ref-lunarproc-earthshine)]. Give the run
  folders that `run` or `file` made (each has its `stack_linear.tif` and `report.json`). The longest
  exposure sets the frame and the earthlit part; shorter ones fill in where it is clipped. It writes
  `earthshine.png`, `.tif` and `.jpg`, the merged `earthshine_linear.tif` and a `report.json` with the
  brightness of the earthlit part against the crescent, to `earthshine_processed-<date-time>_v<version>`
  next to the first run (or `--out`). The pictures are as shot, not turned to north.
- **A run finds the brackets by itself** (`earthshine.enabled`): after its captures, `run` and `process`
  look for crescents (at most `earthshine.max_illuminated` lit) through the same filter, each starting
  within `earthshine.max_gap_min` of the one before, whose longest exposure is at least
  `earthshine.min_exposure_ratio` times the shortest. Each such set is merged as `earthshine` does, into
  an `earthshine_processed-<date-time>_v<version>` folder beside the runs, and turned to the Moon's north
  like the run's own pictures [[22](#ref-lunarproc-earthshine-run_auto)].

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (Moon folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --only); default <library>/_processed/Moon/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--workers N` | Captures processed side by side (default: as many as the processor and the free memory allow, at most 8). The processor's other threads measure each one's frames |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set finish.terminator_lift=0.7 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--only ID` | Process exactly this: a folder (Moon/2026-05-01), a capture (Moon/2026-05-01/moon_2130), a mosaic (Moon/2026-05-01/mosaic_2130-2145, with its panels) or a colour set (Moon/2026-05-01/colour_2200-2206, with its channels); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--match TEXT` | Only captures whose id contains this text, e.g. 2026-05 |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Moon's measured size disagrees with the gear setup |
| `--orientation {lunar,celestial,as-shot}` | Lunar (the Moon's north up; default), celestial (north up, east left) or as-shot |
| `--terminator-lift X` | How far the dim ground near the terminator is brought up, 0 (as it is) to 1 (default 0.5) |
| `--colour {neutral,natural,mineral,as-shot}` | A colour camera's capture: neutral grey (default), natural, mineral (raised colour) or as shot |
| `--saturation X` | How much 'mineral' raises the colour (default 3) |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.
Copy `lunarproc_settings.example.json` to `lunarproc_settings.json` in the tool's folder to make your own
settings file: AstroProc lists it as a profile, and git ignores it.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | The photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (a name under the library, or an absolute path) |
| `general.targets` | `["Moon", "Lunar", "Luna", "Mond", "Lune"]` | Folder names (words) that hold Moon captures |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched |
| `general.calibration_dirs` | `["Cameras"]` | Folders of darks, bias and flats (searched as well) |
| `general.work_dir` | `null` | Folder for the frame crops while a capture is stacked (default: system temp) |
| `general.workers` | `0` | Captures processed side by side: 0 = as many as the processor and free memory allow, leaving some of both, at most 8 |
| `general.review` | `false` | Pause at the review point (same as run --review) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.site_lat` | `null` | Observing site, degrees north: gives the Moon's size, libration and drift as seen from there (about 2 % and 1 degree from Earth's centre) |
| `general.site_name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `general.site_lon` | `null` | Observing site, degrees east (west negative) |
| `general.site_h` | `0.0` | Observing site's height, metres |
| `general.eclipse_frames` | `"handoff"` | A capture taken during a lunar eclipse: 'handoff' (not processed here, a warning points to eclipseproc) \| 'process' (stacked anyway). Choices: `"handoff"`, `"process"`. |

**`burst`**

| Setting | Default | What it does |
|---|---|---|
| `burst.max_gap_s` | `8.0` | Still files further apart than this start a new capture |
| `burst.min_frames` | `1` | Fewer files than this in a group are left out (1: a single raw is a capture) |

**`calibration`**

| Setting | Default | What it does |
|---|---|---|
| `calibration.use_darks` | `true` | Subtract a dark (or bias) of the same camera, size, gain and exposure |
| `calibration.use_flats` | `true` | Divide by a flat of the same camera and frame size from the session |
| `calibration.max_exposure_mismatch` | `0.15` | A dark's exposure within this share of the capture's. Usually 0 to 1. Only when `calibration.use_darks` is `true`. |
| `calibration.flat_max_days` | `0.0` | A flat from another session up to this many days away (0: same session only). Usually 0 to 365 days. Only when `calibration.use_flats` is `true`. |
| `calibration.hot_pixel_sigma` | `6.0` | Hot pixels in the dark (or the frames' median) this far above their neighbours |
| `calibration.max_frames` | `200` | Frames combined into a master dark or flat |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.keep_fraction` | `"auto"` | Share of frames each alignment point keeps: 'auto' (by the frame count, more when the seeing was even), or a share (0.5) or percentage (50) |
| `stack.preselect_fraction` | `0.6` | The globally best share kept for the ranking per alignment point. Usually 0.05 to 1. |
| `stack.min_frames` | `5` | At least this many frames stacked (of a capture that has them) |
| `stack.max_frames` | `1500` | At most this many frames stacked per alignment point |
| `stack.local_align` | `"auto"` | Alignment points over the disc (auto: when the disc is 60 px or more) |
| `stack.split_alignment` | `false` | Bayer frames: alignment measured on half the pixels, stacked on the other |
| `stack.ap_size` | `"auto"` | Alignment-point box in px, or 'auto' |
| `stack.drizzle` | `"auto"` | 1.0, 1.5, 2.0 or 'auto' (1: the camera's own resolution). Choices: `"auto"`, `1.0`, `1.5`, `2.0`. |
| `stack.reference_frames` | `25` | The best frames averaged into the reference the others are aligned to |
| `stack.measure_workers` | `"auto"` | Processes that measure one capture's frames (the slowest part of the stack): 'auto' (as many as the processor and free memory allow; captures processed side by side share them), or a number (1: this process only) |
| `stack.best_frames` | `0` | Also write best_frames.ser: the best frames cropped and centred, in time order with their timestamps, for other stackers. 0 = off; a share (0.25) or percentage ("25%"), or a whole number of frames above 1 (500) |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.sharpen` | `"auto"` | 'auto' (the blur measured at the lit limb undone, as far as the noise allows) \| 'none'. Choices: `"auto"`, `"none"`. |
| `finish.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = the measured blur undone). Usually 0 to 3. Only when `finish.sharpen` is not `"none"`. |
| `finish.sharpen_cut` | `0.5` | How far past the blur the finest detail is kept (higher = crisper, grainier). Usually 0.2 to 1.2. Only when `finish.sharpen` is not `"none"`; and `finish.sharpen_strength` is not `0`. |
| `finish.noise_k` | `2.0` | How strictly noisy detail is left unsharpened (higher = smoother). Usually 0 to 6. Only when `finish.sharpen` is not `"none"`; and `finish.sharpen_strength` is not `0`. |
| `finish.terminator_lift` | `0.5` | The stretch: how far the dim ground near the terminator is brought up towards the bright limb (0 = as it is, 1 = all of the disc evenly bright); the craters' own shading is kept. Usually 0 to 1. |
| `finish.contrast` | `0.5` | Crater and mare detail (local contrast); 0 = none. Usually 0 to 3. |
| `finish.gamma` | `1.0` | 1 = linear; more brightens the mid-tones. Usually 0.6 to 3. |
| `finish.colour` | `"neutral"` | A colour capture: 'neutral' (grey, as the Moon looks) \| 'natural' (its faint true colour, balanced) \| 'mineral' (that colour raised by finish.saturation: the "mineral Moon") \| 'as-shot' (the camera's colour). Choices: `"neutral"`, `"natural"`, `"mineral"`, `"as-shot"`. |
| `finish.saturation` | `3.0` | How much 'mineral' raises the colour (1 = as natural). Usually 0 to 8. Only when `finish.colour` is `"mineral"`, or `colour_sets.enabled` is `true`; and `finish.colour` is `"mineral"`, or `colour_sets.colour` is `"mineral"`. |
| `finish.colour_smooth_px` | `"auto"` | The colour smoothed over this many px (colour noise), or 'auto' (from finish.saturation). Usually 0 to 30 px. Only when `finish.colour` is `"natural"` or `"mineral"`, or `colour_sets.enabled` is `true`. |
| `finish.orientation` | `"lunar"` | 'lunar' (the Moon's north up, from its axis) \| 'celestial' (north up, east left) \| 'as-shot'. North comes from finish.camera_pa_deg, else the disc's drift (tracking off), else where the lit side lies (any phase but full). Choices: `"lunar"`, `"celestial"`, `"as-shot"`. |
| `finish.camera_pa_deg` | `null` | The position angle of the frame's up direction (deg from north through east), when known; leave empty to measure it. Usually -180 to 360 deg. |
| `finish.margin` | `0.08` | Space around a whole disc in the finished picture (share of its diameter). Usually 0 to 0.5. |
| `finish.reference` | `""` | A reference file made with `lunarproc fit` from pictures finished by hand: each kind of light starts from its settings there (those set here win) |

**`labels`**

| Setting | Default | What it does |
|---|---|---|
| `labels.count` | `12` | How many named features near the terminator report.json lists, the largest first (0 = none): the ones the Sun has just risen or is about to set on. Usually 0 to 60 features. |
| `labels.sun_max_deg` | `10.0` | A feature counts while the Sun stands no higher than this over it (deg). Usually 1 to 45 deg. Only when `labels.count` is not `0`. |
| `labels.picture` | `false` | Also write final_labels.jpg: the finished picture with those features named (a whole disc turned to the Moon's or the sky's north). Only when `labels.count` is not `0`. |

**`mosaic`**

| Setting | Default | What it does |
|---|---|---|
| `mosaic.enabled` | `true` | Close-ups taken one after another assembled into a full-disc mosaic |
| `mosaic.max_gap_min` | `15.0` | Panels starting more than this after the one before start a new mosaic. Only when `mosaic.enabled` is `true`. |
| `mosaic.min_panels` | `2` | A mosaic needs at least this many close-ups. Only when `mosaic.enabled` is `true`. |
| `mosaic.rotate` | `true` | Panels may be turned against each other (alt-az mounts, field rotation). Only when `mosaic.enabled` is `true`. |
| `mosaic.brightness` | `"gain_offset"` | 'gain_offset' \| 'gradient' \| 'none': how each panel is matched. Choices: `"gain_offset"`, `"gradient"`, `"none"`. Only when `mosaic.enabled` is `true`. |
| `mosaic.blend` | `"multiband"` | 'multiband' \| 'feather'. Choices: `"multiband"`, `"feather"`. Only when `mosaic.enabled` is `true`. |

**`earthshine`**

| Setting | Default | What it does |
|---|---|---|
| `earthshine.enabled` | `true` | A run merges a crescent's bracketed exposures into one picture that shows the earthlit part and the sunlit crescent together (earthshine_processed-*) |
| `earthshine.max_gap_min` | `10.0` | A capture starting more than this after the one before starts a new set. Only when `earthshine.enabled` is `true`. |
| `earthshine.min_exposure_ratio` | `2.0` | The longest exposure of a set is at least this many times the shortest. Usually 1 to 1000. Only when `earthshine.enabled` is `true`. |
| `earthshine.max_illuminated` | `0.4` | Only a crescent this lit or less (0.4 = 40 % of the disc). Usually 0 to 1. Only when `earthshine.enabled` is `true`. |

**`colour_sets`**

| Setting | Default | What it does |
|---|---|---|
| `colour_sets.enabled` | `true` | A mono camera's captures through red, green and blue (and luminance or IR-pass) filters, one after another, combined into a colour picture |
| `colour_sets.max_gap_min` | `15.0` | A capture starting more than this after the one before starts a new set. Only when `colour_sets.enabled` is `true`. |
| `colour_sets.rotate` | `true` | The channels may be turned against each other (field rotation). Only when `colour_sets.enabled` is `true`. |
| `colour_sets.local_align` | `true` | What is left between the channels after that (each stack's own small warp) taken out too, so crater rims don't come out coloured. Only when `colour_sets.enabled` is `true`. |
| `colour_sets.lum_weight` | `1.0` | With a luminance (L or IR): its share of the brightness (1 = all of it, 0 = RGB's own). Usually 0 to 1. Only when `colour_sets.enabled` is `true`. |
| `colour_sets.colour` | `"mineral"` | A colour set's colour: 'mineral' \| 'natural' (finish.colour is for colour cameras; a colour set is shot for its colour). Choices: `"mineral"`, `"natural"`. Only when `colour_sets.enabled` is `true`. |
<!-- settings: end -->

## Limits

- **Tested on synthetic captures:** the end-to-end check builds a drifting gibbous Moon with darks and a
  flat, a colour camera turned 25°, and four mosaic panels. It adds an LRGB set with field rotation, a
  lunar eclipse capture and a wrong gear setup [[23](#ref-lunarproc-synthetic_check)]. Reports from real captures are welcome.
- **Feature names** go on the picture only for a whole disc turned to the Moon's or the sky's north
  (`labels.picture`); the report lists the features near the terminator either way.
- **Earthshine needs one capture per exposure:** a run finds a night's bracket by time, filter and
  exposure; captures of the crescent that aren't a bracket, such as two of the same exposure, aren't
  merged. The `earthshine` command, given the runs by hand, doesn't turn the picture to north.
- **A colour set** must be whole discs, or close-ups of one field; mosaics of colour sets aren't assembled.
- **The Moon's ephemeris** is the built-in one, which works offline; JPL Horizons isn't asked.

## Tests

From the `_tools/lunarproc` folder:

| System | Commands |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests`, then `.venv\Scripts\python.exe tests\synthetic_check.py` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests`, then `.venv/bin/python tests/synthetic_check.py` |

`synthetic_check.py` prints `ALL OK` when every check passes.

## References

1. <a id="ref-astrocore-gearcheck-check_capture"></a>Code: [`astrocore/lucky/gearcheck.py, check_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L95) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L253). Tests: [`lunarproc/tests/synthetic_check.py, the check on a gibbous Moon`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/synthetic_check.py#L191); [`lunarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/synthetic_check.py#L301).
2. <a id="ref-lunarproc-pipeline-moon_report"></a>Code: [`lunarproc/pipeline.py, moon_report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L51) and [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py). J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 40, parallax.
3. <a id="ref-astrocore-captures-detect_target"></a>Code: [`astrocore/lucky/captures.py, detect_target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L73). Test: [`astrocore/tests/test_lucky_sun.py, test_scan_finds_videos_bursts_and_calibration`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L105).
4. <a id="ref-astrocore-captures-_taken_time"></a>Code: [`astrocore/lucky/captures.py, _taken_time`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L210) and [`undated_close_ups`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L642). Tests: [`astrocore/tests/test_capture_times.py, test_then_the_name_and_never_the_files_date`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L39) and [`test_files_that_dont_say_when_are_undated`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L114).
5. <a id="ref-astrocore-lrgb-channel_of"></a>Code: [`astrocore/lucky/lrgb.py, channel_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lrgb.py#L50). Tests: [`astrocore/tests/test_lucky_moon.py, test_channel_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L115); [`astrocore/tests/test_lucky_moon.py, test_filters_from_names_and_settings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L188).
6. <a id="ref-lunarproc-finish"></a>Code: [`lunarproc/finish.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/finish.py) and [`lunarproc/pipeline.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py). Tests: [`lunarproc/tests/test_lunarproc.py, test_terminator_lift_brings_up_the_dim_ground`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_lunarproc.py#L44); [`lunarproc/tests/test_lunarproc.py, test_moon_report_and_phase_names`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_lunarproc.py#L97).
7. <a id="ref-astrocore-lightpath-guess"></a>Code: [`astrocore/lucky/lightpath.py, guess`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lightpath.py#L27). Test: [`astrocore/tests/test_lucky_moon.py, test_lightpath_moon_names`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L85).
8. <a id="ref-astrocore-orient-north_from_lit_part"></a>Code: [`astrocore/lucky/orient.py, north_from_lit_part`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/astrocore/lucky/orient.py#L206). Tests: [`astrocore/tests/test_lucky_moon.py, test_north_from_part_of_the_disc`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/tests/test_lucky_moon.py#L75) and [`test_no_north_from_a_part_that_doesnt_say`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/tests/test_lucky_moon.py#L97).
9. <a id="ref-astrocore-disctool-north"></a>Code: [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L552) and [`astrocore/lucky/orient.py, north_from_bright_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/orient.py#L173). Tests: [`astrocore/tests/test_lucky_moon.py, test_north_from_the_lit_side`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L54); [`astrocore/tests/test_lucky_moon.py, test_drift_offset_moon_and_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L69).
10. <a id="ref-astrocore-lrgb"></a>Code: [`astrocore/lucky/lrgb.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lrgb.py). Tests: [`astrocore/tests/test_lucky_moon.py, test_colour_sets_grouped`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L125); [`astrocore/tests/test_lucky_moon.py, test_register_and_combine_lrgb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L151).
11. <a id="ref-astrocore-disctool-process_mosaic"></a>Code: [`astrocore/lucky/disctool.py, process_mosaic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L958) and [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/mosaic.py). Test: [`lunarproc/tests/synthetic_check.py, the mosaic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/synthetic_check.py#L241).
12. <a id="ref-astrocore-sunmoon-eclipse_at-2"></a>Code: [`astrocore/sunmoon.py, eclipse_at`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L908) and [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L192). Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L211); [`lunarproc/tests/synthetic_check.py, the hand-off`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/synthetic_check.py#L269).
13. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
14. <a id="ref-astrocore-health-capture_report"></a>Code: [`astrocore/health.py, capture_report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L670). Test: [`astrocore/tests/test_health.py, test_capture_cloud_lost_drift_seeing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_health.py#L190).
15. <a id="ref-astrocore-advisor-capture_advice"></a>Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L746). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L63).
16. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
17. <a id="ref-astrocore-lucky-sidebyside"></a>Code: [`astrocore/lucky/sidebyside.py, plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L63), [`run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L115) and [`BYTES_PER_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L29). Tests: [`astrocore/tests/test_sidebyside.py, test_captures_at_a_time_and_the_threads_they_measure_with`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L34), [`test_large_captures_follow_the_free_memory`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L45) [`test_one_large_capture_does_not_hold_back_small_ones`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L65), [`test_the_longest_capture_comes_first`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L83) and [`test_a_stopped_process_loses_no_other_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L124).
18. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
19. <a id="ref-lunarproc-side_by_side"></a>Tests: [`lunarproc/tests/test_lunarproc.py, test_captures_side_by_side_give_the_same_results`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_lunarproc.py#L211) and [`astrocore/tests/test_lucky.py, test_measuring_in_worker_processes_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L501).
20. <a id="ref-lunarproc-teach"></a>Code: [`lunarproc/teach.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/teach.py#L50), [`astrocore/lucky/teach.py, fit_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L231) and [`lunarproc/pipeline.py, _with_reference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L170). Test: [`lunarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_teach.py#L48).
21. <a id="ref-lunarproc-earthshine"></a>Code: [`lunarproc/earthshine.py, merge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L198), [`_add`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L166), [`_factor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L137), [`_weight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L148) and [`show`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L235).
22. <a id="ref-lunarproc-earthshine-run_auto"></a>Code: [`lunarproc/earthshine.py, bracket_sets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L285), [`run_auto`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L333) and [`turn_to_north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L322); [`lunarproc/pipeline.py, after_process`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L215). Tests: [`lunarproc/tests/test_earthshine.py, test_a_run_merges_them_and_turns_the_picture_like_its_own`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_earthshine.py#L142) and [`test_a_run_merges_after_the_captures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_earthshine.py#L178).
23. <a id="ref-lunarproc-synthetic_check"></a>Test: [`lunarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/synthetic_check.py).
