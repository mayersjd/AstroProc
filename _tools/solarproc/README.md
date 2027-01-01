# Solar processing (solarproc)

Solar processing turns videos and bursts of photos of the Sun, in white light, H-alpha or Ca-K, into one sharp
picture each.
It finds every Sun capture in your photo library, calibrates and stacks it, sharpens and finishes it, and
joins close-ups taken one after another into a picture of the whole disc. It is for anyone who films the
Sun through a telescope with a solar filter.

> **Safety:** never point a telescope or camera at the Sun without a proper solar filter over the front
> of the optics, or a Herschel wedge. Solar processing only processes the pictures.

How each step works, with its sources and the tests that check it, is in
[How solar processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder whose name says Sun or Solar**, anywhere in your photo library, such as
  `Sun/2026-05-01/`, or say it in the files' names, such as `2026-05-01/sun_0930.ser`.
  [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives the rules. Darks and flats go in
  folders named so near the captures. A zip file works like a folder
  ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope, the solar filter, and
  any Barlow lens, reducer or star diagonal, as a setup. Solar processing takes the gear only from there,
  and checks it against every capture [[1](#ref-astrocore-gearcheck-check_capture-2)].
- **Set your site** in AstroProc's **Site** tab. It is used to find which captures were taken during an
  eclipse.

## Quick start

**In AstroProc:** pick **Solar processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **Pause at the review points** on, and press **Run now**.

The run pauses after the scan so that you can check `catalog.csv`; then press **Continue**.

**From the command line**, in the `_tools/solarproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m solarproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m solarproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own, such as
`_processed/Sun/2026-05-01/<capture>_processed-<date and time>_v<version>/`, with the picture in `finished/final.png`.

## What it reads

In folders whose name says Sun, Solar, Sonne or Soleil (`general.targets`) [[2](#ref-astrocore-captures-detect_target)]:

- **Videos:** SER, AVI, and MP4 or MOV from a camera or a phone.
- **Bursts of stills:** JPEG, TIFF, PNG, camera raw (CR2, CR3, NEF, ARW, DNG and others) or FITS files of
  the same size and exposure, taken within `burst.max_gap_s` of each other. A single raw is a capture too.
- **FITS cubes:** many frames in one file.
- **When each was taken** comes from a video's frame times or settings file, a FITS file's `DATE-OBS`, a photo's EXIF
  data, or the file's name, such as `20260501_093000` [[3](#ref-astrocore-captures-_taken_time)]. Without any of them a capture is filed under
  `undated`, or under the date in its folder's name. Then the Sun's axis and the eclipse check are left out, and close-ups aren't joined
  into a mosaic.
- **Calibration:** darks, bias frames, flats and flat-darks, in folders named so (`darks`, `flats`,
  `dark flats`), or marked by SharpCap's frame type or a FITS file's `IMAGETYP`.

Each capture is a **whole disc** (all of the Sun in the frame) or a **close-up** of its surface.

## What it does

For each capture [[4](#ref-solarproc-finish)]:

| Step | What happens |
|---|---|
| Calibrate | A dark from the same camera, size, gain and exposure, or a bias; hot pixels; a flat from the same session, less its flat-dark, which takes out dust, vignetting and a filter's rings. A dusty flat from another session gives a warning. |
| Stack | A whole disc is followed frame by frame, and the best frames are kept for each part of the disc. A close-up is aligned on its granulation. |
| Check the gear | The disc's measured size against the size the setup and the Sun's distance give. A mismatch pauses the run. |
| Sharpen | The blur, measured across the limb or, in a close-up without one, from its detail, is undone as far as the noise allows. |
| Limb darkening | Always measured, and divided out as far as `finish.flatten_limb` says, from 0 (as it looks) to 1 (an evenly lit disc). |
| Contrast | Sunspots, faculae and granulation are raised by `finish.contrast`. |
| Colour | `neutral` grey, a warm `solar` tint, or `as-shot`. |
| Orientation | `solar` (the Sun's north up), `celestial` (north up, east left) or `as-shot`. |
| Sunspots | Spots and groups counted, the relative sunspot number R, and each group's latitude and longitude (with `finish.sunspots`). |

A star diagonal's or Herschel wedge's mirror image is turned back first. The setup's filter decides how a
capture is processed; with no filter in the setup, the picture's colour is looked at [[5](#ref-astrocore-lightpath-choose)].

**H-alpha and Ca-K** captures get a finish of their own (`narrowband`): the disc and the prominences
beyond the limb are stretched apart and joined at the limb, so faint prominences show beside a disc that
keeps its filaments and plage. The picture is in the light's own colour (`narrowband.colour`: `colour`,
`grey` or `as-shot`), and `final_inverted` shows the disc as a negative with the prominences as they are.
A flat evens an etalon's uneven field, as for white light [[6](#ref-solarproc-narrowband)]. This has been tried on
synthetic captures only.

**Which way is north:** from `finish.camera_pa_deg` when you give the camera's angle; else from the
disc's drift across the frames with the mount's tracking off [[7](#ref-astrocore-disctool-north-2)]. With tracking on and no angle given,
the picture is left as shot, with a warning.

## Mosaics

Close-ups taken one after another, each within `mosaic.max_gap_min` of the one before, with the same
camera, frame size and filter, are a **mosaic** [[8](#ref-astrocore-disctool-process_mosaic-2)]. Each panel is processed as a capture. Then the
panels are aligned on their overlaps, matched in brightness, blended, checked against the Sun's size, and
finished like a whole disc, in `<date>/mosaic_HHMM-HHMM_processed-…/`. A mosaic is turned to north only with
`finish.camera_pa_deg`, since close-ups have no drift to measure.

## Eclipses

A capture taken during a solar eclipse is **left to eclipse processing** (eclipseproc), which makes the
phase composite, the timelapse and the corona [[9](#ref-astrocore-disctool-eclipse_of-2)]. Where it was taken comes from the frames' own GPS,
else from your site. A capture counts when it is:

- between first and last contact at that place (with no site at all: within a few hours of greatest
  eclipse anywhere);
- from frames whose GPS puts them where an eclipse was seen, within 17 hours, since the camera's clock
  may be set to another time zone;
- in a folder named for a solar eclipse, such as `Total Solar Eclipse`, within 17 hours of one anywhere.

Such a capture has the status `handoff` in the catalogue, with a warning. Set
`general.eclipse_frames = process` to stack it here anyway; the Moon's disc is then left out of the stack
and the limb fit.

## What it makes

The files of each result are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
the numbered sunspots, the noise and reports [[10](#ref-astrocore-layout)].

```
_processed/Sun/catalog.csv, catalog.json           the catalogue (set process = no to leave a capture out)
_processed/Sun/<date>/<capture>_processed-<date and time>_v<version>/
    finished/final.png, .tif, .jpg                 the finished picture (TIFF: 16-bit), with an sRGB profile
    details/spots.png, .jpg                        the finished picture with the sunspot groups numbered
    finished/final_inverted.png, .jpg              H-alpha and Ca-K: the disc as a negative, the prominences as they are
    linear/stack_linear.tif                        the stack (32-bit float, linear)
    details/noise_linear.tif                       its noise, in the same units
    details/report.json                            what was done, the gear, the limb, the Sun's P, B0 and L0
    details/session_health.md, .json               what happened during the capture
    details/capture_advice.md, .json               what to change next time
    linear/best_frames.ser                         with stack.best_frames: the best frames, cropped
    session.json                                   what the run is: the tool, its version and the photos
_processed/Sun/<date>/mosaic_HHMM-HHMM_processed-…/ a mosaic, with details/coverage.png
_processed/Sun/<date>/timelapse_processed-…/        a session's time-lapse: finished/timelapse.gif
_processed/Sun/rotation_processed-…/               the Sun's rotation, one capture a day: finished/timelapse.gif
```

- **`stack.best_frames`** (a share such as `0.25` or `"25%"`, or a number of frames such as `500`) also
  writes `best_frames.ser`: the best frames, cropped and centred on the Sun's disc and calibrated but not
  debayered, in time order with each frame's time, for AutoStakkert! or RegiStax.
- **The sunspot report** (in `report.json`, under `sunspots`) counts the spots and their groups and
  gives the relative sunspot number R = 10 × groups + spots, with no observer's factor [[11](#ref-solarproc-spots-report)].
  For each group it gives the number of spots, the area in millionths of the visible hemisphere, and, when the
  picture is turned to the Sun's north, its latitude, Carrington longitude and distance from the central
  meridian (as in `N12E34`). `spots.png` numbers the groups, largest first. The outer 5 % of the
  radius is left out, because spots there can't be told from the dark limb.
- **The session health report** follows each capture from its frames: cloud passing, frames where the
  Sun was lost, the seeing getting worse, and drift across the frame [[12](#ref-astrocore-health-capture_report)]. A close-up has no disc to
  follow, so it gets no drift. It only reports.
- **The capture advice** says what to change next time [[13](#ref-astrocore-advisor-capture_advice)]: the focal ratio against the pixel size.
  A focal ratio 3 to 5 times the pixel size in micrometres samples best; this needs the optic's aperture
  in the Gear tab. It also covers clipping or a dim Sun, single frames longer than 20 ms, too few frames, and a slow frame rate. It
  only advises.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[14](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| The stack (untouched) | `linear/stack_linear.tif` | The best frames, calibrated, aligned and stacked. Brightness scaled to fit the file | Sharpening, colour balance and the stretch |
<!-- linear files: end -->

`details/noise_linear.tif` is the stack's own noise, in the same units.

## Time and memory

By default a run works on several captures at a time: as many as the processor and the free memory allow, and
at most 8, because they all read from the same disk [[15](#ref-astrocore-lucky-sidebyside)]. A capture takes about 800 bytes for each pixel of the disc's square in colour and 550 in mono: up to about 4 GB
for a disc in a frame 2,000 pixels high in colour. The
processor's other threads measure each capture's frames. One processor thread in eight and an eighth of the
computer's memory are left free, and the work runs below normal priority, so other programs come first
[[16](#ref-astrocore-resources-use)].

`--workers N` sets how many captures are worked on at a time, and `stack.measure_workers` how many processes
measure one capture's frames. The pictures are the same whatever the numbers [[17](#ref-solarproc-side_by_side)]. A
capture's log lines come when it is done.

## Other commands

- **`list`** shows the folders, captures and mosaics a run would process, for picking with `--only`;
  AstroProc's **Choose…** uses it.
- **`file FILE…`** processes one capture file, or several images as one burst, from outside the library.
- **`scan`** and **`process`** run one stage each; **`init-config FILE`** writes every setting with its
  default.
- **`fit STACK RESULT`** learns a look from a picture you finished by hand [[18](#ref-solarproc-teach-fit_pair)].
  `STACK` is a run's `stack_linear.tif` (or another unsharpened stack), and `RESULT` is the picture you made
  from it, at the same scale and orientation (a crop is fine, a turn to north isn't). It finds the
  sharpening, contrast, limb flattening and gamma of solarproc's own finish that come closest, and the colour
  you gave it. It writes them to `solarproc_reference.json` next to the result (or `--out`), and adds the
  pair when the file is already there. `--light` says which kind of light the pair is (`white-light`,
  `h-alpha` or `ca-k`), and each kind keeps its own settings. `--noise` names the stack's noise image when it isn't
  the run's own `noise_linear.tif`, and `--name` says in the file what the pair is. Set `finish.reference` to the file, and
  captures of that light start from its settings. A setting you give yourself still wins.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (Sun folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --only); default <library>/_processed/Sun/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--workers N` | Captures processed side by side (default: as many as the processor and the free memory allow, at most 8). The processor's other threads measure each one's frames |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set finish.flatten_limb=0.7 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--only ID` | Process exactly this: a folder (Sun/2026-05-01), a capture (Sun/2026-05-01/sun_0930) or a mosaic (Sun/2026-05-01/mosaic_0930-0945, with its panels); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--match TEXT` | Only captures whose id contains this text, e.g. 2026-05 |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Sun's measured size disagrees with the gear setup |
| `--orientation {solar,celestial,as-shot}` | Solar (the Sun's north up; default), celestial (north up, east left) or as-shot |
| `--flatten-limb X` | Limb darkening divided out, 0 (as it looks; default) to 1 (an evenly lit disc) |
| `--colour {neutral,solar,as-shot}` | Neutral grey (default), a warm solar tint, or the camera's colour |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | The photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (a name under the library, or an absolute path) |
| `general.targets` | `["Sun", "Solar", "Sonne", "Soleil"]` | Folder names (words) that hold Sun captures |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched |
| `general.calibration_dirs` | `["Cameras"]` | Folders of darks, bias and flats (searched as well) |
| `general.work_dir` | `null` | Folder for the frame crops while a capture is stacked (default: system temp) |
| `general.workers` | `0` | Captures processed side by side: 0 = as many as the processor and free memory allow, leaving some of both, at most 8 |
| `general.review` | `false` | Pause at the review point (same as run --review) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.site_lat` | `null` | Observing site, degrees north: narrows the eclipse check to the eclipse as seen there, and gives the Sun's size from there |
| `general.site_name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `general.site_lon` | `null` | Observing site, degrees east (west negative) |
| `general.site_h` | `0.0` | Observing site's height, metres |
| `general.eclipse_frames` | `"handoff"` | A capture taken during a solar eclipse: 'handoff' (not processed here, a warning points to eclipseproc) \| 'process' (stacked anyway, the Moon's disc left out of the stack and the limb fit). Choices: `"handoff"`, `"process"`. |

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
| `finish.sharpen` | `"auto"` | 'auto' (the blur measured at the limb undone, as far as the noise allows) \| 'none'. Choices: `"auto"`, `"none"`. |
| `finish.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = the measured blur undone). Usually 0 to 3. Only when `finish.sharpen` is not `"none"`. |
| `finish.sharpen_cut` | `0.5` | How far past the blur the finest detail is kept (higher = crisper, grainier). Usually 0.2 to 1.2. Only when `finish.sharpen` is not `"none"`; and `finish.sharpen_strength` is not `0`. |
| `finish.noise_k` | `2.0` | How strictly noisy detail is left unsharpened (higher = smoother). Usually 0 to 6. Only when `finish.sharpen` is not `"none"`; and `finish.sharpen_strength` is not `0`. |
| `finish.flatten_limb` | `0.0` | Limb darkening divided out: 0 = the Sun as it looks (darker limb), 1 = an evenly lit disc (more contrast for spots and faculae near the limb). Usually 0 to 1. |
| `finish.contrast` | `1.0` | Sunspot, facula and granulation contrast (local contrast); 0 = none. Usually 0 to 4. |
| `finish.gamma` | `1.0` | 1 = linear; more brightens the mid-tones. Usually 0.6 to 3. |
| `finish.colour` | `"neutral"` | 'neutral' (grey, as white light is) \| 'solar' (a warm yellow tint) \| 'as-shot' (the camera's colour). Choices: `"neutral"`, `"solar"`, `"as-shot"`. |
| `finish.orientation` | `"solar"` | 'solar' (the Sun's north up, from the P angle) \| 'celestial' (north up, east left) \| 'as-shot'. North comes from finish.camera_pa_deg, else the disc's drift (tracking off); when neither is known, as shot. Choices: `"solar"`, `"celestial"`, `"as-shot"`. |
| `finish.camera_pa_deg` | `null` | The position angle of the frame's up direction (deg from north through east), when known; leave empty to measure it from the drift. Usually -180 to 360 deg. |
| `finish.margin` | `0.08` | Space around a whole disc in the finished picture (share of its diameter). Usually 0 to 0.5. |
| `finish.reference` | `""` | A reference file made with `solarproc fit` from pictures finished by hand: each kind of light starts from its settings there (those set here win) |
| `finish.sunspots` | `true` | Count the sunspots and their groups (a relative sunspot number), where each group lies on the Sun, and a picture with the groups numbered |

**`narrowband`**

| Setting | Default | What it does |
|---|---|---|
| `narrowband.enabled` | `true` | An H-alpha or Ca-K capture (the gear setup's filter, or its colour) gets its own finish: the disc and the prominences stretched apart and joined at the limb |
| `narrowband.flatten_limb` | `0.5` | The disc's limb darkening divided out (0 = as it looks, 1 = evenly lit). Usually 0 to 1. Only when `narrowband.enabled` is `true`. |
| `narrowband.contrast` | `1.5` | The chromosphere's detail (filaments, plage, spicules); 0 = none. Usually 0 to 4. Only when `narrowband.enabled` is `true`. |
| `narrowband.gamma` | `1.0` | More brightens the mid-tones, of the disc and the prominences alike. Usually 0.6 to 3. Only when `narrowband.enabled` is `true`. |
| `narrowband.prominence_extent` | `0.15` | How far beyond the limb the prominences are looked for (share of the radius). Usually 0.02 to 1. Only when `narrowband.enabled` is `true`. |
| `narrowband.prominence_level` | `"auto"` | How bright the brightest prominence comes out, as a share of the disc's white (0..1), or 'auto' (0.6). Usually 0 to 1. Only when `narrowband.enabled` is `true`. |
| `narrowband.colour` | `"colour"` | 'colour' (the light's own: H-alpha red-orange, Ca-K violet) \| 'grey' \| 'as-shot' (a colour camera's). Choices: `"colour"`, `"grey"`, `"as-shot"`. Only when `narrowband.enabled` is `true`. |
| `narrowband.inverted` | `true` | Also write final_inverted: the disc turned negative, the prominences as they are. Only when `narrowband.enabled` is `true`. |

**`mosaic`**

| Setting | Default | What it does |
|---|---|---|
| `mosaic.enabled` | `true` | Close-ups taken one after another assembled into a full-disc mosaic |
| `mosaic.max_gap_min` | `15.0` | Panels starting more than this after the one before start a new mosaic. Only when `mosaic.enabled` is `true`. |
| `mosaic.min_panels` | `2` | A mosaic needs at least this many close-ups. Only when `mosaic.enabled` is `true`. |
| `mosaic.rotate` | `true` | Panels may be turned against each other (alt-az mounts, field rotation). Only when `mosaic.enabled` is `true`. |
| `mosaic.brightness` | `"gain_offset"` | 'gain_offset' \| 'gradient' \| 'none': how each panel is matched. Choices: `"gain_offset"`, `"gradient"`, `"none"`. Only when `mosaic.enabled` is `true`. |
| `mosaic.blend` | `"multiband"` | 'multiband' \| 'feather'. Choices: `"multiband"`, `"feather"`. Only when `mosaic.enabled` is `true`. |

**`timelapse`**

| Setting | Default | What it does |
|---|---|---|
| `timelapse.enabled` | `true` | A run turns a session's whole-disc captures into an aligned time-lapse (timelapse_processed-*: timelapse.gif and its frames) |
| `timelapse.max_gap_min` | `30.0` | A capture starting more than this after the one before starts a new session. Only when `timelapse.enabled` is `true`. |
| `timelapse.min_captures` | `3` | A session needs at least this many captures. Only when `timelapse.enabled` is `true`. |
| `timelapse.fps` | `4.0` | Timelapse.gif's frames per second. Usually 1 to 30 frames/s. Only when `timelapse.enabled` is `true`. |
| `timelapse.days` | `true` | A run also turns whole-disc captures on several days, one a day, into a time-lapse of the Sun's rotation (rotation_processed-*), from pictures turned to the Sun's north (finish.orientation solar). Only when `timelapse.enabled` is `true`. |
| `timelapse.days_max_gap` | `3` | A day more than this many days after the one before starts a new series. Only when `timelapse.enabled` is `true`; and `timelapse.days` is `true`. |
| `timelapse.days_min` | `3` | A series across days needs at least this many days. Only when `timelapse.enabled` is `true`; and `timelapse.days` is `true`. |
<!-- settings: end -->

## Limits

- **H-alpha and Ca-K are checked on synthetic captures,** and a separate, longer capture for the prominences
  isn't joined to the disc's.
- **A mosaic's north** needs the camera's angle, `finish.camera_pa_deg`.
- **Tested on synthetic captures:** the end-to-end check builds a drifting whole disc with darks and a
  flat, four mosaic panels, an eclipse capture, and a wrong and a mirrored gear setup [[19](#ref-solarproc-synthetic_check-3)].

## Tests

From the `_tools/solarproc` folder:

| System | Commands |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests`, then `.venv\Scripts\python.exe tests\synthetic_check.py` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests`, then `.venv/bin/python tests/synthetic_check.py` |

`synthetic_check.py` prints `ALL OK` when every check passes.

## References

1. <a id="ref-astrocore-gearcheck-check_capture-2"></a>Code: [`astrocore/lucky/gearcheck.py, check_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L95) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L253). Tests: [`astrocore/tests/test_lucky_sun.py, test_disc_check_against_the_ephemeris`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L162); [`solarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py#L217).
2. <a id="ref-astrocore-captures-detect_target"></a>Code: [`astrocore/lucky/captures.py, detect_target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L73). Test: [`astrocore/tests/test_lucky_sun.py, test_scan_finds_videos_bursts_and_calibration`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L105).
3. <a id="ref-astrocore-captures-_taken_time"></a>Code: [`astrocore/lucky/captures.py, _taken_time`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L210) and [`undated_close_ups`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L642). Tests: [`astrocore/tests/test_capture_times.py, test_then_the_name_and_never_the_files_date`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L39) and [`test_files_that_dont_say_when_are_undated`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L114).
4. <a id="ref-solarproc-finish"></a>Code: [`solarproc/finish.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/finish.py) and [`astrocore/lucky/disctool.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py). Tests: [`solarproc/tests/test_solarproc.py, test_limb_darkening_kept_or_flattened`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L44); [`solarproc/tests/test_solarproc.py, test_crop_rotation_and_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L62).
5. <a id="ref-astrocore-lightpath-choose"></a>Code: [`astrocore/lucky/lightpath.py, choose`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lightpath.py#L67). Test: [`astrocore/tests/test_lucky_sun.py, test_light_path_from_setup_or_picture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L196).
6. <a id="ref-solarproc-narrowband"></a>Code: [`solarproc/narrowband.py, disc_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L41), [`limb_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L67), [`join`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L114) and [`colourise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L124). Tests: [`solarproc/tests/test_narrowband.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_narrowband.py) and [`solarproc/tests/halpha_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/halpha_check.py).
7. <a id="ref-astrocore-disctool-north-2"></a>Code: [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L552) and [`astrocore/lucky/disctool.py, rotation`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L887). Test: [`astrocore/tests/test_lucky_sun.py, test_north_from_drift_and_camera_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L178).
8. <a id="ref-astrocore-disctool-process_mosaic-2"></a>Code: [`astrocore/lucky/disctool.py, process_mosaic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L958) and [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/mosaic.py). Test: [`solarproc/tests/synthetic_check.py, the mosaic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py#L183).
9. <a id="ref-astrocore-disctool-eclipse_of-2"></a>Code: [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L192). Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L211); [`astrocore/tests/test_lucky_sun.py, test_eclipse_handoff_away_from_the_saved_site`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L248).
10. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
11. <a id="ref-solarproc-spots-report"></a>Code: [`solarproc/spots.py, report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/spots.py#L203) and [`solarproc/pipeline.py, _sunspot_report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/pipeline.py#L104). Test: [`solarproc/tests/test_spots.py, test_spots_groups_and_positions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_spots.py#L50).
12. <a id="ref-astrocore-health-capture_report"></a>Code: [`astrocore/health.py, capture_report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L670). Test: [`astrocore/tests/test_health.py, test_capture_cloud_lost_drift_seeing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_health.py#L190).
13. <a id="ref-astrocore-advisor-capture_advice"></a>Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L746). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L63).
14. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
15. <a id="ref-astrocore-lucky-sidebyside"></a>Code: [`astrocore/lucky/sidebyside.py, plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L63), [`run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L115) and [`BYTES_PER_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L29). Tests: [`astrocore/tests/test_sidebyside.py, test_captures_at_a_time_and_the_threads_they_measure_with`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L34), [`test_large_captures_follow_the_free_memory`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L45) [`test_one_large_capture_does_not_hold_back_small_ones`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L65), [`test_the_longest_capture_comes_first`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L83) and [`test_a_stopped_process_loses_no_other_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L124).
16. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
17. <a id="ref-solarproc-side_by_side"></a>Tests: [`solarproc/tests/test_solarproc.py, test_captures_side_by_side_give_the_same_results`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L219) and [`astrocore/tests/test_lucky.py, test_measuring_in_worker_processes_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L501).
18. <a id="ref-solarproc-teach-fit_pair"></a>Code: [`solarproc/teach.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/teach.py#L51), [`astrocore/lucky/teach.py, fit_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L231) and [`astrocore/lucky/teach.py, with_reference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L267). Test: [`solarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_teach.py#L52).
19. <a id="ref-solarproc-synthetic_check-3"></a>Test: [`solarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py).
