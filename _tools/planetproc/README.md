# Planetary processing (planetproc)

Planetary processing turns videos and bursts of photos of a planet into one sharp picture each. It
finds every planet capture in your photo library, keeps the sharpest moments the air allowed,
aligns and stacks them, and sharpens the result. It is for anyone who films Jupiter, Saturn, Mars or
another planet through a telescope.

How each step works, with its sources and the tests that check it, is in
[How planetary processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder named after the planet**, anywhere in your photo library, such as
  `Jupiter/2026-01-10/`, or name the files after it, such as `Imaging/2026-01-10/Jupiter_0300.ser`.
  [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives the rules. A file you process on its
  own needn't be named: planetproc then finds the planet from the capture time and the disc when only one
  fits ([How it works](HOW-IT-WORKS.md#finding-the-planet)). Darks go in a `Darks`
  folder near the captures. A zip file works like a folder
  ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope, and any Barlow lens,
  reducer or star diagonal, as a setup. Planetary processing takes the pixel size and the focal length
  only from there [[1](#ref-astrocore-gearcheck)].

## Quick start

**In AstroProc:** pick **Planetary processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **All stages** and **Pause at the review points** on, and press **Run now**.

The run pauses after the scan so that you can check what it
found (see [Checking the catalogue](#checking-the-catalogue)); then press **Continue**.

**From the command line**, in the `_tools/planetproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m planetproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m planetproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own under `_processed`, such as
`_processed/Jupiter/2026-01-10/<capture>_processed-<date and time>_v<version>/`, with the picture in
`finished/final.png`, and `_processed/index.html` shows every result as a gallery [[2](#ref-planetproc-pipeline-write_outputs)].

## What it reads

- **SER videos** from planetary cameras (SharpCap, FireCapture), mono or colour, 8 or 16 bits, with
  a time for each frame [[3](#ref-astrocore-captures-3)]. A video with no frame times takes its start
  from SharpCap's or FireCapture's settings file beside it, else from its name, else from its header
  [[4](#ref-astrocore-captures-_video_span)].
- **Raw AVI videos**, which keep the camera's colour pattern [[3](#ref-astrocore-captures-3)].
- **Compressed videos** from phones and cameras: MP4 and MOV [[3](#ref-astrocore-captures-3)].
- **Bursts of still photos**: camera raw (CR2, NEF, ARW, DNG and others), JPEG, PNG or TIFF files taken within
  8 seconds of each other, at least 8 of them, become one capture [[5](#ref-planetproc-config-7)]. A photo's time comes from its EXIF data, else from its name
  (`20260110_030005.jpg`) [[6](#ref-astrocore-captures-_taken_time)]. A capture that says nothing of its time has none: its results are
  filed under `undated`, or under the date in its folder's name.

It reads the camera's name from the SER header, from SharpCap's `CameraSettings.txt`, or from the
photos' EXIF data [[3](#ref-astrocore-captures-3)]. Folders that other programs write, such as PIPP's, AutoStakkert's and
RegiStax's, are skipped [[7](#ref-planetproc-config-8)].

## What it does

A run has two **stages**:

1. **Scan** finds every capture and calibration file and writes the catalogue,
   `_processed/catalog.csv` [[8](#ref-planetproc-catalog)].
2. **Process** works through the captures, several at a time when the computer allows it (see
   [Time and memory](#time-and-memory)):
   1. **Calibrate:** subtracts a matching dark (or bias) and removes hot pixels; divides by a flat of
      the same camera and session, if there is one [[9](#ref-planetproc-calibration)].
   2. **Find the planet** in every frame, cut out a square around it, and grade each frame's
      sharpness [[10](#ref-astrocore-imgutil-gradient_energy)].
   3. **Keep within the rotation limit:** a planet turns while you film it. Only the frames from the
      stretch of time in which its turning moves the disc's centre by less than 0.8 pixels are used [[11](#ref-planetproc-stack-_rotation_window-2)].
   4. **Align and stack:** lines every frame up with the best ones, and for a disc of 60 pixels or more
      also small areas of it separately (alignment points). Each area keeps its sharpest frames [[12](#ref-astrocore-stack-local_align_min_px-2)].
   5. **Finish:** lines up the colours, sets the colour of the planet, and sharpens [[13](#ref-planetproc-post-2)].
   6. **Check the gear:** compares the planet's size in pixels with the size your gear setup predicts
      (see [Your gear](#your-gear)).

When a night has several captures of one planet, it also **combines** them (see
[Combined results](#combined-results)).

## Checking the catalogue

With **Pause at the review points** on, the run stops after the scan. Open `_processed/catalog.csv`
(the Results tab opens the folder) and change two columns if you need to [[14](#ref-planetproc-catalog-2)]:

- **`process`:** set it to `no` to leave a capture out. It stays out in later runs too.
- **`planet`:** correct the planet, which sets the colour and the rotation limit.

The `results` and `latest` columns say how many runs a capture has had and where the newest one is.
Then press **Continue**. Later scans keep your edits [[14](#ref-planetproc-catalog-2)].

## Your gear

Planetary processing takes the pixel size and the focal length only from your gear setups. With the
setup left on **Auto**, it picks one for each capture [[15](#ref-planetproc-test_planet_gear-test_folder_override)]:

- the setup you assigned to the capture's folder in the Gear tab;
- else, for a burst of photos whose EXIF data gives a focal length, the lens setup with that focal length;
- else the setup you locked to the camera;
- else, when the camera has several setups (no Barlow, 2x, 3x), the one whose image scale best fits
  the planet's measured size, within 35 % [[16](#ref-astrocore-gearcheck-pick_tolerance)].

It then checks the gear twice, and **pauses** when they disagree, even without review points [[17](#ref-astrocore-gearcheck-scale_tolerance-2)]:

- **After the scan**, the capture's camera against the setup's camera.
- **After the frames are cut out**, the planet's measured diameter in pixels against the size the setup
  predicts for that night. The planet's size comes from JPL Horizons, or a built-in ephemeris when
  offline [[18](#ref-planetproc-config-10)]. More than 10 % off pauses, with the focal length the measurement points to, such as
  "about 2500 mm, not 1250 mm (a Barlow missing from the setup?)" [[17](#ref-astrocore-gearcheck-scale_tolerance-2)].

At a gear pause, fix the setup in the Gear tab and run again, or press **Continue** to use the
setup anyway. Captures that already finished are not processed again [[19](#ref-planetproc-synthetic_check)]. A setup with a star diagonal
mirrors the picture, and the result is flipped back [[20](#ref-planetproc-pipeline)].

With no gear setups at all, it carries on with the pixel size of its built-in camera list, and says
so [[21](#ref-planetproc-test_planet_gear-test_no_gear_file_carries_on)].

## What it makes

Its files are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
previews, plots, labelled pictures and reports [[22](#ref-astrocore-layout)].

Each capture's folder holds [[2](#ref-planetproc-pipeline-write_outputs)]:

| File | What it is |
|---|---|
| `finished/final.png`, `finished/final.tif` | The finished picture, 8-bit and 16-bit, with an sRGB colour profile [[23](#ref-astrocore-colourprofile)] |
| `linear/stack_linear.tif` | The stack before any sharpening or stretching, for your own finishing (*Finishing it yourself*, below) or for WinJUPOS |
| `details/noise_linear.tif` | The stack's noise, measured from two half-stacks, in the same units |
| `details/preview.jpg` | The best single frame, the stack and the finished picture side by side |
| `details/moons_labelled.jpg` | Jupiter: its moons and their shadows by name, with north and east, when they are found in the picture [[24](#ref-planetproc-moons)] |
| `details/reliable_detail.jpg` | Which detail to trust: the finest reliable size, and in amber where the noise wins at that size. The same sentence is in the index and in `report.json` (`detail`) [[25](#ref-planetproc-trust)] |
| `details/quality.png` | Each frame's sharpness grade through the capture: the frames used, the ones left out, and the ones rejected as broken [[26](#ref-planetproc-report-quality_plot)] |
| `details/report.json` | Everything measured and decided: the gear, the frames kept, the finish's settings, warnings, and the central meridian longitudes [[27](#ref-astrocore-planets-central_meridian)] |
| `session.json` | Where the capture came from, the version, and the settings that differed from the defaults |
| `details/session_health.md` | What happened during the capture: cloud, the planet lost or drifting, the seeing changing [[28](#ref-astrocore-health-3)] |
| `details/capture_advice.md` | What to change next time: the focal ratio for your pixel size, exposure, frame count, length [[29](#ref-astrocore-advisor-capture_advice-2)] |
| `linear/best_frames.ser` | With `stack.best_frames` (a share such as `0.25` or `"25%"`, or a number of frames such as `500`): the best frames, cropped and centred on the planet and calibrated but not debayered, in time order with each frame's time, for AutoStakkert!, RegiStax or WinJUPOS. A capture with no frame times (a raw AVI) gets times spread over its length |
| `keep/<share>pct/`, `details/keep_compare.jpg` | With `stack.keep_set` (for example `[10, 25, 50]`): the capture stacked and finished again keeping the best 10, 25 and 50 % of the frames, each in its own folder, and their finished pictures side by side, labelled with the frames each kept. `stack.min_frames` still sets the fewest frames a stack takes. One share in the list works like `stack.keep_fraction` |

`_processed/index.html` shows each capture's newest result, with links to its earlier runs [[2](#ref-planetproc-pipeline-write_outputs)]. It lists them by
planet and night, and an overexposed capture after the others of its night, marked **Overexposed** with
its warning; nothing is left out [[30](#ref-planetproc-report-ranked)].
`_processed/focal_lengths.csv` lists each capture's image scale and effective focal length, measured
from the planet's size; a night whose focal length changed by more than 1 % with one setup is reported
at the end of the run (refocused, or spacing that slipped).
For Jupiter, Saturn and Mars, `report.json`, the log and the index give the **central meridian
longitudes** in the middle of the capture, as WinJUPOS does: Jupiter's System I and II, Saturn's
System III, and Mars's longitude. A derotated result gives them at the time it is turned to [[27](#ref-astrocore-planets-central_meridian)].
**Every run makes a new folder**; nothing is overwritten unless you ask for `--overwrite` [[31](#ref-astrocore-runs-plan_run_folder)].

### Combined results

When a night has two or more captures of one planet, it also writes results that combine them, beside
the captures' own [[32](#ref-planetproc-combine-3)]:

- **Pooled frames** (`combined_<first>-<last>`): captures minutes apart, with the same camera and image
  scale, stacked as one long capture. More frames make a less grainy picture.
- **Across image scales** (`…_scales`): captures with and without a Barlow, combined detail size by
  detail size, so the fine detail comes from the Barlow and the rest is less noisy.
- **Derotated** (`…_derotated`): a whole night's stacks, each turned back to one moment, combined.
  Written when the planet turned visibly between them, or when its turning made the pooled result leave a tenth or more
  of the good frames out: this one uses every capture [[33](#ref-planetproc-derotate-units)]. With `timelapse.gif`, the planet turning, when the night
  shows enough of it.

The last two find how the camera was turned for each capture from the planet's own detail, and line up each
one's colours first [[34](#ref-astrocore-scales-line_up), [35](#ref-planetproc-combine_scales-measure)]. A
capture that can't be lined up is left out, and the warnings name it.

[How it works](HOW-IT-WORKS.md#combining-a-nights-captures) explains each, and when it is written.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[36](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| The stack (untouched) | `linear/stack_linear.tif` | The best frames, calibrated, aligned and stacked. Brightness scaled to fit the file | Sharpening, colour balance and the stretch |
<!-- linear files: end -->

`details/noise_linear.tif` is the stack's own noise, in the same units. The stack is 16-bit, scaled so that
99.95% of its pixels are below 90% of white; a point far brighter than the rest can be cut off.

## The finish

The default finish sharpens the stack to look like pictures someone made by hand with AutoStakkert
and RegiStax: the **reference style** [[37](#ref-planetproc-reference)]. The alternative, the **faithful finish**, restores as much
detail as the data measurably holds and adds no taste of its own [[38](#ref-planetproc-faithful-3)]. It is experimental. Choose it
with the setting `post.style` = `faithful`.

Its limits: how much fine detail it expects comes from Hubble's OPAL maps of each planet, and the
years of those maps differ by about 2x at fine scales, and by up to 7x for Saturn's globe at some
scales (its storms and the hexagon). It uses the year nearest the capture when one is within a year,
else the mean of all years, so its strength at fine scales is uncertain by about that much. Jupiter's
belts and storms change from year to year, so the year chosen matters there too. The planet's colour
comes from fixed published albedos, which don't follow those changes. Saturn's blur is measured on its
limb, except with the rings nearly edge-on, when it falls back on the OPAL maps. Changing the method
would need real captures with a known answer, which the project doesn't have yet [[38](#ref-planetproc-faithful-3)].

- **Less sharpening:** `post.sharpen_strength` (`--strength` on the command line); 1 is like the
  reference.
- **Your own look:** make a reference from one of your stacks and the picture you made of it by hand,
  with the `fit` command (below), then set `post.reference` to the file it writes [[39](#ref-planetproc-reference-2)].
- **Phone videos** and other compressed captures are sharpened a quarter as much, and an overexposed
  disc gently, because there is no detail to bring out in either [[40](#ref-planetproc-post-lossy_strength)].

[How it works](HOW-IT-WORKS.md#the-finish) describes both finishes and their limits.

## Time and memory

By default a run works on several captures at a time: as many as the processor and the free memory allow, and
at most 8, because they all read from the same disk [[41](#ref-astrocore-lucky-sidebyside)]. A first look at a few frames of each capture
tells how much memory it needs [[42](#ref-planetproc-first_look)]: about 400 MB for a small planet in 4K video, and up to about 1.3 GB
for one that fills 800 pixels or more. The captures with the most to read start first. The
processor's other threads measure each capture's frames. One processor thread in eight and an eighth of the
computer's memory are left free, and the work runs below normal priority, so other programs come first
[[43](#ref-astrocore-resources-use)].

`--workers N` sets how many captures are worked on at a time, and `stack.measure_workers` how many processes
measure one capture's frames. The pictures are the same whatever the numbers [[44](#ref-planetproc-side_by_side)]. A
capture's log lines come when it is done.

## Other commands

In AstroProc these are under **Other** on the Run tab.

- **`file`**, *Process one capture file*: one video, or the photos of one burst, from anywhere. The
  results go next to the file [[45](#ref-astrocore-disccli-base-2)]. The planet is read from the folder or the file name, or from
  `--planet` [[46](#ref-planetproc-cli-2)].
- **`post`**, *Sharpen a stack*: finishes a stack you already have, such as AutoStakkert's, without
  stacking again [[47](#ref-planetproc-synthetic_check-2)]. A stack without a run's noise image is finished against noise
  estimated from the sky around the planet [[48](#ref-planetproc-stacknoise)]. The picture goes into the run's `finished` folder, or next to a
  stack from another program.
- **`fit`**, *Learn a look from a hand-made result*: measures one of your stacks and the picture you
  made of it by hand, and writes a reference file [[39](#ref-planetproc-reference-2)]. `--name` says in it what the pair is, such as the
  telescope and camera. Add `--lossy` when the stack is from a compressed capture (a phone or camera video, or JPGs).
- **`nights`**, *Combine Mars across nights*: `planetproc nights RESULT RESULT…` puts results of Mars from
  several nights on the planet's longitude and combines them [[49](#ref-planetproc-nights)]. Give derotated
  results (each night's axis comes from its derotation; a night without one has its axis searched).
  It writes the combined picture at the view of the night with the biggest disc, finished like any
  result, and `map.png`, a map of the ground the nights saw (east longitude across, north up). The
  results go to `mars_nights_processed-<date-time>_v<version>` next to the first one, or `--out`.
- **`list`** shows what a run would process, for picking with `--only`; AstroProc's **Choose…** uses it.
- **`--backend autostakkert`** writes centred, calibrated frames for AutoStakkert instead of stacking.
  Then finish AutoStakkert's result with `post` [[50](#ref-planetproc-pipeline-_autostakkert_handoff)].

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (planet folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --match); default <library>/_processed/<Planet>/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--workers N` | Captures processed side by side (default: as many as the processor and the free memory allow, at most 8). The processor's other threads measure each one's frames |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set post.sharpen_strength=1.3 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--planet NAME` | Only this planet, e.g. Jupiter (repeatable) |
| `--match TEXT` | Only captures whose id (folder/file name) contains this text, e.g. 2022-10 |
| `--kind KIND` | Only this kind of capture: ser, avi, mp4, mov or burst (repeatable) |
| `--limit N` | Process at most N captures (of those still to do) |
| `--only ID` | Process exactly this: a planet (Jupiter), a date folder (Jupiter/2022-10-20) or a capture (Jupiter/2026-01-10/2026-01-10-0300_0_); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--backend {builtin,autostakkert}` | Stacking: built in (default), or export centred frames for AutoStakkert |
| `--sharpen {auto,none}` | Auto (default: the sharpening fitted to hand-made RegiStax results) or none |
| `--strength X` | Sharpening strength multiplier (default 1.0) |
| `--drizzle {auto,1,1.5,2}` | Resolution of the stack (default auto: 1, the camera's own; 1.5 and 2 drizzle) |
| `--keep SHARE` | Share of frames stacked per alignment point: a fraction (0.5), a percentage (50 or 50%), or auto (default: by the frame count, more when the seeing was even) |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--gear-confirmed` | Carry on when a capture's camera or the planet's measured size disagrees with the gear setup |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out, or correct its planet) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

The options of `file`:

<!-- options file: start -->
| Option | What it does |
|---|---|
| `FILE` | A SER/AVI/MP4/MOV file, or image files of one burst |
| `--planet NAME` | The planet (default: from the folder or file name) |
| `--out DIR` | Results folder (default: planetproc_<name> next to the file) |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
| `--overwrite` | Write into the existing results folder instead of a new stamped one |
| `--backend {builtin,autostakkert}` | Stacking: built in (default), or export centred frames for AutoStakkert |
| `--sharpen {auto,none}` | Auto (default: the sharpening fitted to hand-made RegiStax results) or none |
| `--strength X` | Sharpening strength multiplier (default 1.0) |
| `--drizzle {auto,1,1.5,2}` | Resolution of the stack (default auto: 1, the camera's own; 1.5 and 2 drizzle) |
| `--keep SHARE` | Share of frames stacked per alignment point: a fraction (0.5), a percentage (50 or 50%), or auto (default: by the frame count, more when the seeing was even) |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
<!-- options file: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | Photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (name under the library, or an absolute path) |
| `general.targets` | `["Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune"]` | Planet names looked for in folder names (case-insensitive): a capture sits under one of these |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched for captures (* matches any letters): other programs' outputs |
| `general.calibration_dirs` | `["Cameras"]` | Folders holding darks/bias/flats (searched recursively) |
| `general.work_dir` | `null` | Temp folder for frame crops (default: system temp) |
| `general.workers` | `0` | Captures processed side by side: 0 = as many as the processor and free memory allow, leaving some of both, at most 8 |
| `general.review` | `false` | Pause at the review points (same as `run --review`) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.use_horizons` | `true` | Planet sizes from JPL Horizons (cached); False: the built-in ephemeris |

**`burst`**

| Setting | Default | What it does |
|---|---|---|
| `burst.max_gap_s` | `8.0` | Still files further apart than this start a new capture |
| `burst.min_frames` | `8` | Fewer still files than this in a group are not a capture |

**`detect`**

| Setting | Default | What it does |
|---|---|---|
| `detect.min_diameter_px` | `12` | Smaller blobs are not treated as a planet |
| `detect.dark_capture_snr` | `8.0` | Peak/noise below this -> capture is a dark / empty |

**`calibration`**

| Setting | Default | What it does |
|---|---|---|
| `calibration.use_darks` | `true` | Subtract a dark (or bias) of the same camera, size, gain and exposure |
| `calibration.max_exposure_mismatch` | `0.15` | Relative. Usually 0 to 1. Only when `calibration.use_darks` is `true`. |
| `calibration.hot_pixel_sigma` | `6.0` | Hot pixels in the dark (or the frames' median) this far above their neighbours |
| `calibration.max_dark_frames` | `200` | Frames combined into a master dark, bias or flat |
| `calibration.use_flats` | `true` | Divide by a flat of the same camera and frame size (raw captures) |
| `calibration.flat_max_days` | `0.0` | A flat from another session up to this many days away (0: same session only). Usually 0 to 365 days. Only when `calibration.use_flats` is `true`. |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.backend` | `"builtin"` | 'builtin' \| 'autostakkert'. Choices: `"builtin"`, `"autostakkert"`. |
| `stack.preselect_fraction` | `0.6` | Globally best fraction kept for local ranking. Usually 0.05 to 1. |
| `stack.keep_fraction` | `"auto"` | Share of frames each point keeps: 'auto' (by the frame count, more when the seeing was even), or a share (0.5) or percentage (50) to set it |
| `stack.keep_set` | `[]` | Also stack and finish at each of these shares (e.g. [10, 25, 50]: the best 10, 25 and 50 %), each in keep/<share>pct/, with keep_compare.jpg side by side; empty = one stack, at keep_fraction; one share = keep_fraction |
| `stack.min_frames` | `20` | At least this many frames stacked (of a capture that has them) |
| `stack.max_frames` | `1500` | At most this many frames stacked per alignment point |
| `stack.local_align` | `true` | Alignment points over the disc (true: when the disc is 60 px or more; 'force': always; false: one shift per frame) |
| `stack.split_alignment` | `false` | Alignment points on Bayer frames measured on half the pixels, stacked on the other half: no noise aligned onto itself (an honest noise image), at a little detail (the truth test: 0.01-0.03 more error) |
| `stack.ap_size` | `"auto"` | Alignment-point box size in px, or 'auto' |
| `stack.drizzle` | `"auto"` | 1.0, 1.5, 2.0 or 'auto' (1.0: the camera's own resolution) |
| `stack.max_rotation_smear_px` | `0.8` | Limit capture window so planet rotation blurs < this |
| `stack.reference_frames` | `25` | The best frames averaged into the reference the others are aligned to |
| `stack.measure_workers` | `"auto"` | Processes that measure one capture's frames (the slowest part of the stack): 'auto' (as many as the processor and free memory allow; captures processed side by side share them), or a number (1: this process only) |
| `stack.best_frames` | `0` | Also write best_frames.ser: the best frames cropped and centred, in time order with their timestamps, for other stackers and WinJUPOS. 0 = off; a share (0.25) or percentage ("25%"), or a whole number of frames above 1 (500) |

**`combine`**

| Setting | Default | What it does |
|---|---|---|
| `combine.enabled` | `true` | Write a combined result beside the captures' own when two or more fit |
| `combine.max_rotation_blur` | `0.5` | How far the planet may turn across the frames used, in units of the blur (sigma) measured in the stacks: 0.5 costs the finest detail at most a fifth of its contrast, at the disc's centre (Jupiter, 90 mm: 3-5 minutes) |
| `combine.max_gap_min` | `20.0` | Captures starting more than this after the one before aren't grouped |
| `combine.max_scale_difference` | `0.04` | Captures whose planet differs in size by more (a Barlow) are kept apart. Usually 0 to 0.5. |
| `combine.across_scales` | `true` | Also combine the stacks at different image scales (Barlows), resampled to the finest and weighted detail size by detail size (combine_scales.py). Only when `combine.enabled` is `true`. |
| `combine.scales_max_rotation_blur` | `3.0` | ...leaving out stacks whose details turned more than this many blurs (sigma of the finest stack) from its time; nearer ones count less at fine detail the further they turned. Only when `combine.enabled` is `true`; and `combine.across_scales` is `true`. |

**`derotate`**

| Setting | Default | What it does |
|---|---|---|
| `derotate.enabled` | `true` | Write a derotated result when stacks are further apart than the combined results allow |
| `derotate.max_turn_deg` | `30.0` | Stacks whose planet turned more than this from the target's time are left out of the derotated result (Jupiter: 50 min; Mars: 2 h). Usually 1 to 90 deg. Only when `derotate.enabled` is `true`. |
| `derotate.min_turn_blur` | `1.0` | ...and none is written when no stack turned more than this many blurs (sigma) at the disc's centre, unless the rotation made the combined result leave frames out (otherwise that result covers it). Only when `derotate.enabled` is `true`. |
| `derotate.residual` | `0.1` | What derotation leaves of a turn (the globe's shape, the period, the axis), counted as a blur against a stack's fine detail. Usually 0 to 1. Only when `derotate.enabled` is `true`. |
| `derotate.timelapse` | `true` | Also a rotation timelapse (finished/timelapse.gif). Only when `derotate.enabled` is `true`. |
| `derotate.timelapse_step_deg` | `3.0` | A frame every this many degrees of the planet's rotation. Usually 0.5 to 30 deg. Only when `derotate.enabled` is `true`; and `derotate.timelapse` is `true`. |
| `derotate.timelapse_max_frames` | `60` | At most this many timelapse frames. Only when `derotate.enabled` is `true`; and `derotate.timelapse` is `true`. |
| `derotate.timelapse_fps` | `8.0` | Timelapse.gif's frames per second. Usually 1 to 30 frames/s. Only when `derotate.enabled` is `true`; and `derotate.timelapse` is `true`. |

**`post`**

| Setting | Default | What it does |
|---|---|---|
| `post.rgb_align` | `true` | Line up red and blue on green (atmospheric dispersion) |
| `post.style` | `"reference"` | 'reference': look like the hand-made results (below) \| 'faithful' (experimental): the most the data supports, from its measured noise, blur and resolution limit and the planet's true colour (faithful.py), no taste added; its limits are in the README. Choices: `"reference"`, `"faithful"`. |
| `post.white_balance` | `"planet"` | 'planet' (the disc's colour set to the planet's true colour, from its. Choices: `"planet"`, `"reference"`, `"gray"`, `"none"`. |
| `post.reference` | `"auto"` | The hand-made results to look like: 'auto' (the built-in ones) \| 'none' \| a reference file made with: planetproc fit STACK RESULT |
| `post.adapt` | `0.5` | Per-capture fit: how far each capture's sharpening and contrast move from the reference's towards what makes it look like the reference's results (0 = not at all, 1 = fully). Usually 0 to 1. Only when `post.sharpen` is not `"none"`; and `post.style` is `"reference"`; and `post.reference` is not `"none"`. |
| `post.sharpen` | `"auto"` | 'auto' (the reference's sharpening) \| 'none'. Choices: `"auto"`, `"none"`. |
| `post.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = like the hand results). Usually 0 to 3. Only when `post.sharpen` is not `"none"`. |
| `post.denoise` | `1.0` | How strictly noisy detail is left unsharpened (higher = smoother). Usually 0 to 3. |
| `post.saturation` | `1.0` | Colour: 1 = as sharpened, more = stronger. Usually 0 to 3. |
| `post.gamma` | `1.0` | 1 = linear like the hand results; more brightens the mid-tones. Usually 0.5 to 3. |
| `post.label_moons` | `true` | Jupiter: name its moons and their shadows on an extra picture (moons_labelled.jpg) |
| `post.final_scale` | `1.0` | Extra upscale for display output. Usually 0.5 to 4. |
| `post.pad_factor` | `1.6` | Final crop = planet extent * pad. Usually 1 to 4. |

**`autostakkert`**

| Setting | Default | What it does |
|---|---|---|
| `autostakkert.exe` | `null` | Path to AutoStakkert.exe (optional). Only when `stack.backend` is `"autostakkert"`. |
| `autostakkert.wait_for_output_s` | `0` | >0: poll this long for AS!4 output then post-process it. Only when `stack.backend` is `"autostakkert"`. |

**`cameras`**

| Setting | Default | What it does |
|---|---|---|
| `cameras.ZWO ASI224MC` | `{"match": ["ASI224"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI462MC` | `{"match": ["ASI462"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI385MC` | `{"match": ["ASI385"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI120MC` | `{"match": ["ASI120"], "bayer": "GRBG"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI290MC` | `{"match": ["ASI290"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI678MC` | `{"match": ["ASI678"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI585MC` | `{"match": ["ASI585"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI715MC` | `{"match": ["ASI715"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.Player One Neptune-C II` | `{"match": ["Neptune-C"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |

**`planets`**

| Setting | Default | What it does |
|---|---|---|
| `planets.Mercury` | `{"rotation_period_h": 1407.5, "wb_target": [1.05, 1.0, 0.9]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Venus` | `{"rotation_period_h": 96.0, "wb_target": [1.02, 1.0, 0.92]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Mars` | `{"rotation_period_h": 24.623, "wb_target": [1.4, 1.0, 0.72]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Jupiter` | `{"rotation_period_h": 9.928, "wb_target": [1.02, 1.0, 0.95]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Saturn` | `{"rotation_period_h": 10.56, "wb_target": [1.12, 1.0, 0.86], "max_black": 0.2}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Uranus` | `{"rotation_period_h": 17.24, "wb_target": [0.85, 1.0, 1.05]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Neptune` | `{"rotation_period_h": 16.11, "wb_target": [0.75, 0.95, 1.15]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Unknown` | `{"rotation_period_h": 10.0, "wb_target": null}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
<!-- settings: end -->

## Limits

- An **overexposed** capture, with a clipped disc, is only lightly sharpened: the detail isn't in the
  data [[40](#ref-planetproc-post-lossy_strength)].
- The built-in references come from a small telescope, 90 mm across [[37](#ref-planetproc-reference)]. Other telescopes get their
  values scaled to their own blur, which no hand-made result has tested yet. A reference of your own
  (`fit`) is the remedy.
- **Derotation** works one night at a time; `nights` combines Mars's nights afterwards. A round planet
  such as Mars needs features that turn, to find its axis; a quiet Mars may give no derotated result
  [[51](#ref-planetproc-derotate-2)]. `nights` is tested on made-up nights only, and is for Mars alone.
- **Colour** comes from each planet's published brightness in blue, green and red [[52](#ref-planetproc-faithful-albedo)]. To keep the
  camera's own colour, set `post.white_balance` to `none`.

## References

1. <a id="ref-astrocore-gearcheck"></a>Code: [`astrocore/lucky/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py). Test: [`planetproc/tests/test_planet_gear.py`, `test_old_gear_settings_are_ignored`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L291).
2. <a id="ref-planetproc-pipeline-write_outputs"></a>Code: [`planetproc/pipeline.py`, `write_outputs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L351-L354) and [the gallery](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L1121). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py).
3. <a id="ref-astrocore-captures-3"></a>Code: [`astrocore/lucky/captures.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py) and [`astrocore/lucky/sources.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sources.py). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py).
4. <a id="ref-astrocore-captures-_video_span"></a>Code: [`astrocore/lucky/captures.py, _video_span`](https://github.com/mayersjd/AstroProc/blob/38010aa74191353c2c6ff52d9adad38df2fcadd1/_tools/astrocore/astrocore/lucky/captures.py#L267). Test: [`astrocore/tests/test_capture_times.py, test_a_ser_without_frame_times_starts_at_its_header_date`](https://github.com/mayersjd/AstroProc/blob/38010aa74191353c2c6ff52d9adad38df2fcadd1/_tools/astrocore/tests/test_capture_times.py#L73).
5. <a id="ref-planetproc-config-7"></a>[`planetproc/config.py`, `burst`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L40-L41).
6. <a id="ref-astrocore-captures-_taken_time"></a>Code: [`astrocore/lucky/captures.py, _taken_time`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L210) and [`undated_close_ups`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/astrocore/lucky/captures.py#L642). Tests: [`astrocore/tests/test_capture_times.py, test_then_the_name_and_never_the_files_date`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L39) and [`test_files_that_dont_say_when_are_undated`](https://github.com/mayersjd/AstroProc/blob/0cd0ff4ee39dde1c1f08c8c772903ba12bedca88/_tools/astrocore/tests/test_capture_times.py#L114).
7. <a id="ref-planetproc-config-8"></a>[`planetproc/config.py`, `skip_dirs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L28).
8. <a id="ref-planetproc-catalog"></a>[`planetproc/catalog.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/catalog.py#L109).
9. <a id="ref-planetproc-calibration"></a>Code: [`planetproc/calibration.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/calibration.py) and [`astrocore/lucky/calib.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/calib.py). Test: [`planetproc/tests/test_planet_flats.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_flats.py).
10. <a id="ref-astrocore-imgutil-gradient_energy"></a>[`astrocore/lucky/imgutil.py`, `gradient_energy`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/imgutil.py#L63).
11. <a id="ref-planetproc-stack-_rotation_window-2"></a>Code: [`planetproc/stack.py`, `_rotation_window`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stack.py#L247-L261) and [`stack.max_rotation_smear_px`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L72). Test: [`astrocore/tests/test_lucky.py`, `test_the_time_window_is_the_tools`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L76).
12. <a id="ref-astrocore-stack-local_align_min_px-2"></a>Code: [`astrocore/lucky/stack.py`, alignment points from 60 px](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L842) and [the share of frames kept](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L635-L643). Test: [`planetproc/tests/test_noise.py`, `test_the_share_of_frames_kept`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L220).
13. <a id="ref-planetproc-post-2"></a>Code: [`planetproc/post.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py). Test: [`planetproc/tests/test_post.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py).
14. <a id="ref-planetproc-catalog-2"></a>[`planetproc/catalog.py`, your edits](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/catalog.py#L76). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py).
15. <a id="ref-planetproc-test_planet_gear-test_folder_override"></a>Test: [`planetproc/tests/test_planet_gear.py`, the folder's setup](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L191) and [the locked setup](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L173).
16. <a id="ref-astrocore-gearcheck-pick_tolerance"></a>Code: [`astrocore/lucky/gearcheck.py`, `PICK_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L37). Test: [`test_the_measured_scale_chooses_when_no_setup_is_locked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L354).
17. <a id="ref-astrocore-gearcheck-scale_tolerance-2"></a>Code: [`astrocore/lucky/gearcheck.py`, `SCALE_TOLERANCE` and `disc_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L32). Test: [`test_disc_check_ok_and_missing_barlow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L232).
18. <a id="ref-planetproc-config-10"></a>Code: [`planetproc/config.py`, `use_horizons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L36). Tests: [`test_builtin_ephemeris_matches_horizons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L43) and [`test_angular_diameter_offline_uses_builtin`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L73).
19. <a id="ref-planetproc-synthetic_check"></a>Test: [`planetproc/tests/synthetic_check.py`, continuing after a gear pause](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py#L298).
20. <a id="ref-planetproc-pipeline"></a>[`planetproc/pipeline.py`, the flip](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L355).
21. <a id="ref-planetproc-test_planet_gear-test_no_gear_file_carries_on"></a>Test: [`test_no_gear_file_carries_on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L215).
22. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
23. <a id="ref-astrocore-colourprofile"></a>Code: [`astrocore/colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/astrocore/colourprofile.py#L48), with the profiles made by [`dev/make_srgb_icc.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/dev/make_srgb_icc.py#L81) from the sRGB standard (IEC 61966-2-1). Test: [`astrocore/tests/test_colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/tests/test_colourprofile.py#L27).
24. <a id="ref-planetproc-moons"></a>Code: [`planetproc/moons.py`](https://github.com/mayersjd/AstroProc/blob/ee8a02c59b4c6a1d20b44eb456b8db70eba31a4a/_tools/planetproc/planetproc/moons.py). Tests: [`planetproc/tests/test_moons.py`](https://github.com/mayersjd/AstroProc/blob/ee8a02c59b4c6a1d20b44eb456b8db70eba31a4a/_tools/planetproc/tests/test_moons.py).
25. <a id="ref-planetproc-trust"></a>Code: [`planetproc/trust.py`](https://github.com/mayersjd/AstroProc/blob/69bc9852c0d7fd125fe8e86a8c0833eff8a84f04/_tools/planetproc/planetproc/trust.py) and [`planetproc/post.py, _trust`](https://github.com/mayersjd/AstroProc/blob/69bc9852c0d7fd125fe8e86a8c0833eff8a84f04/_tools/planetproc/planetproc/post.py#L849).
26. <a id="ref-planetproc-report-quality_plot"></a>[`planetproc/report.py`, `quality_plot`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/report.py#L62).
27. <a id="ref-astrocore-planets-central_meridian"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd ed., chapters 42 and 43; the poles and rotations of the IAU WGCCRE (2015). Code: [`astrocore/planets.py`, `central_meridian`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/planets.py#L123-L144) and [`planetproc/ephem.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/ephem.py#L77-L105). Tests: [`astrocore/tests/test_central_meridian.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_central_meridian.py#L30-L49) and [`test_central_meridian_in_the_middle_of_a_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L58).
28. <a id="ref-astrocore-health-3"></a>Code: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py). Test: [`astrocore/tests/test_health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_health.py).
29. <a id="ref-astrocore-advisor-capture_advice-2"></a>Code: [`astrocore/advisor.py`, `capture_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L746). Test: [`astrocore/tests/test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L250).
30. <a id="ref-planetproc-report-ranked"></a>Code: [`planetproc/report.py, ranked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/report.py#L138) and [`overexposed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/report.py#L131). Test: [`planetproc/tests/test_overexposed_rank.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_overexposed_rank.py).
31. <a id="ref-astrocore-runs-plan_run_folder"></a>Code: [`astrocore/lucky/runs.py`, `plan_run_folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/runs.py#L79). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py).
32. <a id="ref-planetproc-combine-3"></a>Code: [`planetproc/combine.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine.py), [`combine_scales.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py) and [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py). Tests: [`planetproc/tests/test_combine.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py) and [`test_derotate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py).
33. <a id="ref-planetproc-derotate-units"></a>Code: [`planetproc/derotate.py`, `units`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L439) and [`choose`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L447). Tests: [`planetproc/tests/test_derotate.py`, `test_a_cut_combined_result_gives_way_to_its_captures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L326) and [`test_run_derotates_what_the_rotation_limit_left_out`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L348).
34. <a id="ref-astrocore-scales-line_up"></a>Code: [`astrocore/scales.py, line_up`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/scales.py#L159), [`planetproc/combine_scales.py, on_target_grid`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py#L203) and [`planetproc/derotate.py, turn_like_target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L317). Tests: [`astrocore/tests/test_scales.py, test_a_turned_stack_is_lined_up_by_its_detail`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L77), [`test_stacks_that_show_different_pictures_are_not_lined_up`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L96), [`planetproc/tests/test_combine.py, test_run_combines_across_image_scales`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L324) and [`planetproc/tests/test_derotate.py, test_a_turned_camera_is_undone_before_derotating`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L241).
35. <a id="ref-planetproc-combine_scales-measure"></a>Code: [`planetproc/combine_scales.py, measure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py#L120) and [`planetproc/post.py, align_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L468). Test: [`planetproc/tests/test_combine.py, test_colours_are_lined_up_before_stacks_are_combined`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L291).
36. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
37. <a id="ref-planetproc-reference"></a>Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/reference.py). Test: [`planetproc/tests/test_reference.py`, `test_builtin_reference_and_resolve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L69).
38. <a id="ref-planetproc-faithful-3"></a>Code: [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py). Test: [`planetproc/tests/test_faithful.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py). Experimental: #134.
39. <a id="ref-planetproc-reference-2"></a>Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/reference.py). Test: [`test_fit_command_writes_adds_and_refuses`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L206).
40. <a id="ref-planetproc-post-lossy_strength"></a>Code: [`planetproc/post.py`, `LOSSY_STRENGTH`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L55). Test: [`test_lossy_and_overexposed_are_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L303).
41. <a id="ref-astrocore-lucky-sidebyside"></a>Code: [`astrocore/lucky/sidebyside.py, plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L63), [`run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L115) and [`BYTES_PER_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L29). Tests: [`astrocore/tests/test_sidebyside.py, test_captures_at_a_time_and_the_threads_they_measure_with`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L34), [`test_large_captures_follow_the_free_memory`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L45) [`test_one_large_capture_does_not_hold_back_small_ones`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L65), [`test_the_longest_capture_comes_first`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L83) and [`test_a_stopped_process_loses_no_other_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L124).
42. <a id="ref-planetproc-first_look"></a>Code: [`planetproc/pipeline.py, _side_by_side_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L709) and [`planetproc/stack.py, crop_in_a_few_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stack.py#L88). Test: [`planetproc/tests/test_first_look.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_first_look.py#L31).
43. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
44. <a id="ref-planetproc-side_by_side"></a>Tests: [`planetproc/tests/test_sample_jupiter.py, test_captures_side_by_side_give_the_same_results`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_sample_jupiter.py#L175) and [`astrocore/tests/test_lucky.py, test_measuring_in_worker_processes_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L501).
45. <a id="ref-astrocore-disccli-base-2"></a>Code: [`astrocore/lucky/disccli.py`, `cmd_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disccli.py#L416). Test: [`planetproc/tests/test_sample_jupiter.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_sample_jupiter.py#L45).
46. <a id="ref-planetproc-cli-2"></a>[`planetproc/cli.py`, `--planet`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/cli.py#L203).
47. <a id="ref-planetproc-synthetic_check-2"></a>Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/synthetic_check.py#L351).
48. <a id="ref-planetproc-stacknoise"></a>Code: [`planetproc/stacknoise.py`, `estimate`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stacknoise.py#L115). Test: [`planetproc/tests/test_stacknoise.py`, `test_the_estimate_follows_the_half_stacks_difference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_stacknoise.py#L59).
49. <a id="ref-planetproc-nights"></a>Code: [`planetproc/nights.py, combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L263), [`place`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L217), [`albedo_on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L181), [`lighting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L105) and [`planet_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L314).
50. <a id="ref-planetproc-pipeline-_autostakkert_handoff"></a>[`planetproc/pipeline.py`, the AutoStakkert hand-off](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L516).
51. <a id="ref-planetproc-derotate-2"></a>Code: [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py). Test: [`test_the_axis_is_found_from_the_stacks`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L146).
52. <a id="ref-planetproc-faithful-albedo"></a>A. Mallama, B. Krobusek and H. Pavlov (2017), "Comprehensive wide-band magnitudes and albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33, doi:10.1016/j.icarus.2016.09.023. Code: [`planetproc/faithful.py`, `ALBEDO`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py#L56). Test: [`test_true_colour_from_the_albedos`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L18).
