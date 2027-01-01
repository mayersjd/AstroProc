# Comet processing (cometproc)

Comet processing turns a night of comet photos into finished pictures. It finds every comet folder in
your photo library, splits its frames into nights, sorts and grades them by the comet itself, and
calibrates them. Then it stacks every night twice: on the stars, with the comet left out, and on the
comet, with the stars left out. The finished pictures put the two together: a composite, the comet
without stars, a high-dynamic-range (HDR) version, coma structure images, a sky chart and a motion
animation. With a plate solve and the internet, it also measures the comet's magnitude and dust, and
draws a light curve across nights. It is for anyone who photographs comets with a camera on a lens or a
telescope.

How each step works, with its sources and the tests that check it, is in
[How comet processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put each comet's frames in a folder named after it,** starting with its designation, such as
  `C2020 F3 NEOWISE`, `C-2023 A3 Tsuchinshan-ATLAS` or `12P Pons-Brooks`, or with "comet" in the name.
  [Library folders](../docs/LIBRARY.md#comets) gives the rules. A zip file with that name works too
  ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Describe your gear** in AstroProc's **Gear** tab, and **set your site** in its **Site** tab. The pixel
  size, focal length and mirroring come only from the Gear tab [[1](#ref-cometproc-gearcheck)].
- **For the sky checks and the science,** install [ASTAP](https://www.hnsky.org/astap.htm) with a star
  database (D50 suits most comet fields), and have the internet the first time each night is processed,
  for JPL Horizons and Gaia.

## Quick start

**In AstroProc:** pick **Comet processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **All stages** and **Pause at the review points** on, and press **Run now**.

The run pauses after sorting and again after finding the comet (see
[Review points](#review-points)); press **Continue** each time.

**From the command line**, in the `_tools/cometproc` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m cometproc run --root "D:\Astrophotography" --review` |
| macOS and Linux | `.venv/bin/python -m cometproc run --root /data/astro --review` |

Then run the command each pause prints.

**When it has worked**, each night has a folder such as
`_processed/C2020 F3 NEOWISE/2020-07-15_processed-<date and time>_v<version>/finished/composite.jpg`
[[2](#ref-cometproc-cli)].

## What it reads

- **Raw files** from any DSLR or mirrorless camera that LibRaw reads, as deep-sky processing does
  [[3](#ref-astrocore-readers)].
- **FITS frames** from astronomy cameras (NINA, SharpCap, ASIAIR, KStars), colour or mono. `IMAGETYP`
  sorts darks, flats and bias; `DATE-OBS` is taken as UTC [[3](#ref-astrocore-readers)]. XISF frames (`.xisf`, from PixInsight or
  N.I.N.A.) are read the same way.
- **Videos** (SER, AVI, MP4, MOV), averaged into one frame every `video.seconds_per_frame` (5 s)
  [[3](#ref-astrocore-readers)].
- **JPEG, TIFF and PNG photos** in a folder with no raw files, turned back into linear light. Expect less
  than from raw files, since these were already processed in the camera [[3](#ref-astrocore-readers)].

**The comet's designation** for JPL Horizons comes from the folder name: `C2020 F3 NEOWISE` becomes
`C/2020 F3` [[4](#ref-cometproc-synthetic_check-6)]. `--designation "C/2020 F3"` overrides it.

**Settings kept with the photos:** a `cometproc.json` in a comet folder applies to that folder only, so
one tool serves different cameras and observers [[5](#ref-cometproc-cli-folder_config)]. Any setting works there except the gear.
For example:

```json
{"ephemeris": {"designation": "C/2023 A3"},
 "site": {"timezone": "Europe/London"}}
```

The order is: defaults, then `--config`, then the folder's `cometproc.json`, then the command line.

## Site and clock

- **The site** comes from AstroProc's Site tab, `--site LAT,LON` (west negative), `--site-name NAME`, or
  the camera's GPS when none is set [[6](#ref-cometproc-skygeom-site_and_clock)].
- **The camera clock** is taken as this computer's time zone unless `site.timezone` says otherwise, such
  as `"America/New_York"` or `"UTC-5"`. FITS frames that hold UTC, alone or beside the local time, need no setting:
  their own zone is used [[7](#ref-cometproc-skygeom-fits_zone)]. `site.clock_offset_s` corrects a clock that was off. With ASTAP
  and Horizons, the run measures the clock's error from the comet's position and reports it [[8](#ref-cometproc-skycheck-consensus)].
- **JPL Horizons** is asked once per night; its answer is kept in
  `_processed/_calibration/cometproc/horizons/` [[9](#ref-cometproc-ephem)].

## Your gear

Each night is matched to a gear setup, in this order:

- a folder assigned to it in the Gear tab;
- a lens setup for the EXIF focal length;
- a telescope setup whose focal length agrees with a FITS `FOCALLEN`;
- the camera's locked setup, or its only telescope setup. With several and none locked, the image scale measured
while finding the comet chooses, within 35 % [[10](#ref-cometproc-gearcheck-2), [11](#ref-cometproc-test_gear_match)].

The run **pauses** when the gear and the frames disagree [[11](#ref-cometproc-test_gear_match)]:

- **After sorting:** another camera, a lens focal length that isn't the setup's, a FITS focal length that
  fits no setup, or frames no setup matches.
- **After finding the comet:** the image scale, from the plate solve or from the comet's motion against
  Horizons, more than 10 % off the setup's. The message gives the focal length it implies, such as
  "about 800 mm".

**Continue** carries on with the setup (`--gear-confirmed`); or fix the setup and run again. Each frame's
own focal length, from how much its stars had to be scaled, goes in `focal_lengths.csv`, and a change of
more than 1 % over the night gives a warning [[12](#ref-cometproc-test_night-test_frame_focal_csv_and_drift)].

## What it does

A run has five **stages** [[13](#ref-cometproc-cli-2)]:

1. **Inventory** sorts every frame, finds the comet in it, grades it, and plans the calibration. A frame
   whose only bright object is a star, from aiming at a bright star or losing the comet, is rejected. A
   file that can't be read, such as an empty file or a copy cut short, is left out, and the warning
   names it and why.
2. **Calibrate** builds the master bias, dark and flat frames, or takes ready-made ones, as deep-sky processing does.
3. **Locate** finds the comet and the stars in every frame, aligns every frame twice, on the stars and on
   the comet, and checks against JPL Horizons and the plate solve.
4. **Stack** makes the star stack and the comet stack.
5. **Finish** puts them together and makes the pictures and the science.

## Review points

With **Pause at the review points** on, the run stops twice.

**After the inventory**, in the night's folder:

- `details/contact_sheets/` shows every frame, and `reject.jpg` the rejected ones.
- In `details/manifest.csv`, change a frame's `cls` to `light`, `reject` or `skip` to correct it.
- `details/comet.csv` lists each frame's comet: its position, size, elongation and saturated pixels.

Frames whose stars trailed but whose comet is fine stay lights, for the comet stack only.

**After locate**, look at `details/track.jpg`: the reference frame with where the comet sat against the stars in
every frame (green: aligned on the stars; orange: placed from the comet's path) and the fitted path.
`details/track.csv` lists each frame's method, matched stars and weight.

Then press **Continue**, or run the command the pause printed [[14](#ref-cometproc-synthetic_check-7)].

## What it makes

The files of each result are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
previews, charts, calibration, measurements and the lists you can edit [[15](#ref-astrocore-layout)].

Each night's folder, `_processed/<comet>/<date>_processed-<date and time>_v<version>/`, holds [[2](#ref-cometproc-cli)]:

| File | What it is |
|---|---|
| `finished/composite.jpg` | Sharp stars and a sharp comet together |
| `finished/comet.jpg` | The comet without stars |
| `finished/hdr.jpg` | The bright coma compressed, so it keeps its structure |
| `details/finish/composite_chart.jpg` | North, east, the comet's motion and the direction of the Sun. With a plate solve, also the known objects in the field: deep-sky objects, named stars, and other comets and asteroids |
| `details/finish/diagnosis.md`, `.json` | Why the composite looks the way it does, and the `finish` setting to change, to what, as deepskyproc's [picture diagnosis](../deepskyproc/HOW-IT-WORKS.md#why-the-picture-looks-like-this). It changes nothing in the picture |
| (in each picture) | The processing history as XMP: cometproc's version, the look, the finish options and the stacks it came from, by name only |
| `finished/structure_ls.jpg`, `finished/structure_rho.jpg`, `finished/structure_radial.jpg` | The coma's structure, three ways |
| `finished/tail.jpg`, `finished/tail_sun_right.jpg` | The faint tail, as is and turned so the direction away from the Sun points right |
| `finished/animation.gif`, `.mp4` | The comet moving against the stars |
| `finished/tail_series.gif`, `finished/tail_changes.gif` | The tail through the night, and its changes |
| `details/finish/tail_model.jpg` | Dust-tail lines over the composite (with Horizons) |
| `details/finish/science.txt`, `details/finish/photometry_comet.csv` | Magnitudes and Afρ (with a plate solve and Gaia) |
| `linear/*_linear_float32.tif` | The comet, the stars and the composite, linear, for your own processing |
| `details/finish/adjust.npz` | A half-size copy of the comet and the stars from before the stretch, so that the look can be changed at once. It can be deleted: the next finish makes it again. `finish.adjustable` on `false` leaves it out |
| `stacks/stars/`, `stacks/comet/` (`linear/stack_float32.tif`, `linear/stack.fits`) | The stacks aligned on the stars and on the comet, linear. With a plate solve, the star stack's `stack.fits` carries the reference frame's sky coordinates; the comet stack's has none, since it is on the sky only at the reference time |
| `details/track.jpg`, `details/track.csv`, `details/locate.json` | Where the comet was in every frame, and how each was aligned |
| `details/gear.json`, `details/focal_lengths.csv` | The gear check and each frame's focal length |
| `details/session_health.md`, `details/capture_advice.md` | What happened during the night, with how often to refocus (`session_health_focus.png`); what to change next time |

The finished JPEG, PNG and 16-bit TIFF pictures carry an sRGB colour profile, so other programs show their colours
as meant; the linear files carry none [[16](#ref-astrocore-colourprofile)].

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are never
overwritten [[17](#ref-cometproc-synthetic_check-8)]. `--from finish` finishes again with other settings, reusing the stacks.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[18](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| The comet (untouched) | `stacks/comet/linear/stack.fits`, `stacks/comet/linear/stack_float32.tif` | Calibrated, lined up on the comet and stacked with the stars left out | Cropping, filling the stars' holes, removing the gradient, colour calibration, noise reduction and the stretch |
| The stars (untouched) | `stacks/stars/linear/stack.fits`, `stacks/stars/linear/stack_float32.tif` | Calibrated, lined up on the stars and stacked with the comet left out | Cropping, removing the gradient, colour calibration, noise reduction and the stretch |
| Ready to stretch | `linear/composite_linear_float32.tif`, `linear/comet_linear_float32.tif`, `linear/stars_linear_float32.tif` | Cropped, the gradient removed, the colour calibrated and the comet's holes filled and noise reduced. The comet with the stars, the comet and the stars, each in a file | The stretch |
<!-- linear files: end -->

**To skip the finish,** run with `--no-finish`: the run ends with each night's two stacks, and no finished pictures are made. `run --from finish` finishes
it later, in the same folder and with the same pictures as a run in one go [[19](#ref-astrocore-no-finish)].

A comet moves against the stars, so its two stacks are lined up differently, and joining them by hand is the hard part. The `linear/` folder has
them joined.

## The light curve across nights

Each night is stacked on its own, since the comet changes, but its magnitudes and Afρ can be followed
from night to night. `cometproc lightcurve --root DIR` (AstroProc: **Other** → **Light curve across
nights**) takes each night's newest results and writes
`_processed/<comet>/lightcurve_processed-<date and time>_v<version>/` with `finished/lightcurve.png`, and
`lightcurve.csv`, `.txt` and `.json` in `details/` [[20](#ref-cometproc-lightcurve-build)]. A `run` makes it by itself once 2 or more nights have magnitudes
(`lightcurve.min_nights`). Nights without magnitudes are listed with the reason.

The phase angle comes from JPL Horizons and needs internet access [[9](#ref-cometproc-ephem)].

## Choosing how the pictures look

These settings change only the finish, so try them with `--from finish`. On the command line use `--set`,
as in `--set finish.ls_angle_deg=12`; in AstroProc they are in the **Settings** tab:

| To change | Setting |
|---|---|
| Which structure images | `finish.structure` (any of `ls`, `rho`, `radial`) |
| The Larson–Sekanina rotation | `finish.ls_angle_deg` |
| How far the tail is smoothed, and how far it is lifted | `tail.max_smooth_px`, `tail.noise_steps` |
| The tail series' window | `stack.tail_series_min` (minutes; the night must be twice as long) |
| Photometry apertures | `science.aperture_arcsec`, `science.aperture_km` |
| The dust-tail model's grain sizes and dates | `science.betas`, `science.tail_days`, `science.synchrone_days` |

## Better data at the telescope

- **Short exposures help twice:** the comet trails less against the stars, and its centre doesn't
  saturate. A few exposures at a quarter to a half of your normal one fill in a saturated centre, which
  the stack does by itself. The capture advice says how long a sub keeps the inner coma sharp [[21](#ref-astrocore-advisor)].
- **Shoot the comet at its highest.** The capture advice says how high it stood and when that night it was
  highest in the dark. It needs your observing site and the comet's place, from JPL Horizons or a
  plate solve.
- **Take darks and flats the same night.**
- **Check that the comet is in the frame:** near a bright star or planet it is easy to frame the bright
  object instead.
- **Keep the comet in about the same place and re-centre in steps:** each run of frames between
  re-centrings is joined to the others through the stars [[22](#ref-cometproc-test_night-test_one_star_system_across_the_recentring)].

## Time and memory

By default each step uses as many workers as the processor and the free memory allow, and leaves some of
both: one processor thread in eight, and an eighth of the computer's memory. The workers run below normal
priority, so other programs come first [[23](#ref-astrocore-resources-use)]. `--workers N` sets the number by hand. A stack
is the same for any number of workers [[24](#ref-astrocore-stack-split_frames)]. When even one
worker wouldn't fit with the whole frame, the stack is made in bands of rows, which gives the same result
and takes longer [[25](#ref-cometproc-test_stack_bands-test_bands_equal_the_whole_frame)].

## Other commands

- **`list`** shows every comet folder and night a run would process; `--only "C2020 F3 NEOWISE/2020-07-15"`
  (repeatable) picks them. In AstroProc, **Choose…** next to the folder does the same.
- **`inventory`**, **`calibrate`**, **`locate`**, **`stack`** and **`finish`** run one stage.
- **`lightcurve`** makes the light curve of each comet across its processed nights.
- **`adjust`** draws a finished comet's looks again with other settings, live. It is made for a window: it reads requests on
  stdin ([the interface](../astro-pipeline-interface.md#the-tools) has them).
- **`refinish --run FOLDER`** finishes an earlier run's pictures again in a new run folder, from its stacks, with its settings and
  the changes that `--set` gives. **Save picture** in AstroProc's Finish tab uses it. It needs a run finished with AstroProc 2.0 or later.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

Planning a night before you shoot is in the planner, [astroplan](../astroplan/README.md).

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root ROOT` | Photo library or one comet folder |
| `--target TARGET` | Only this comet folder |
| `--night YYYY-MM-DD` | Only this night, named by the date of its evening (repeatable) |
| `--only ID` | Process exactly this: a comet folder name, or FOLDER/YYYY-MM-DD for one of its nights (repeatable; see the list command) |
| `--out OUT` | Results folder for a single night |
| `--config CONFIG` | JSON settings file |
| `--workers WORKERS` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--site LAT,LON[,ELEV_M]` | Observing site for JPL Horizons |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--designation DESIGNATION` | The comet, e.g. "C/2022 E3" |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matching each night's camera, lens and folder |
| `--gear-confirmed` | Carry on when the frames or the measured image scale disagree with the gear setup |
| `--review` | Pause after the inventory and after locate |
| `--from {inventory,calibrate,locate,stack,finish}` | First stage to run |
| `--no-finish` | Leave out the finish stage, to finish the picture yourself: the run ends with the two stacks of each night, one lined up on the comet and one on the stars, linear |
<!-- options run: end -->

## Settings

Every setting, written from the tool's own `info`. Change one for a single run with
`--set SECTION.KEY=VALUE`, or keep a set in a file made by `init-config`:

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.workers` | `0` | 0 = as many as the processor and free memory allow, leaving some of both |
| `general.review` | `false` | Pause at the review points (same as `run --review`) |
| `general.review_points` | `["inventory", "locate"]` | After sorting; after finding the comet and the stars |
| `general.output_dirname` | `"_processed"` | Shared output folder in the library |
| `general.target_match` | `["^[CPDXIA]\\s?[/_-]?\\s?\\d{4}\\s?[A-Z]{1,2}\\d{0,3}\\b", "^\\d{1,4}[PDI]\\b", "\\bcomet\\b"]` | Folder names that are comets (regular expressions) |
| `general.target_include` | `[]` | Extra folder names to treat as comets |
| `general.target_exclude` | `["eclipse", "lunar", "moon", "jupiter", "saturn", "mars", "venus"]` | Folder names that never are, even if they match |
| `general.calibration_dirs` | `["Cameras"]` | Calibration library folders under the library |
| `general.min_session_files` | `5` | A night needs at least this many raw files |
| `general.night_split_hour` | `12` | Camera-clock hour where one night ends and the next begins |
| `general.telescope_label` | `"telescope"` | Optics name for frames with no lens focal length in EXIF |

**`site`**

| Setting | Default | What it does |
|---|---|---|
| `site.latitude` | `null` | Observing site (degrees north), for JPL Horizons; None = Earth's centre |
| `site.name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `site.longitude` | `null` | Degrees east (west is negative) |
| `site.elevation_m` | `0.0` | Height above sea level (m) |
| `site.timezone` | `"local"` | The camera clock's time zone: "local" (this computer's), an IANA name such as "America/New_York", or a fixed offset such as "UTC-5" |
| `site.clock_offset_s` | `0.0` | Add this to the camera clock (if it was fast or slow) |

**`video`**

| Setting | Default | What it does |
|---|---|---|
| `video.seconds_per_frame` | `5.0` | SER/AVI/MP4: average this much video into one frame (comets are faint) |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust "bias"/"dark"/"flat" in folder names |
| `inventory.bias_max_exposure` | `0.001` | Dark-looking frames this short (s) are bias |
| `inventory.min_stars` | `3` | Few stars are normal at long focal lengths: the comet makes a light |
| `inventory.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `inventory.flat_min_snr` | `5.0` | Starless frame with signal >= 5x its noise and ... |
| `inventory.flat_max_exposure` | `5.0` | ... exposure up to 5 s is a flat |
| `inventory.light_min_structure` | `15.0` | ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core) |
| `inventory.exposure_tolerance` | `0.15` | Exposures within +/-15% are stacked together |
| `inventory.contact_sheets` | `true` | Contact sheets of the frames after the inventory |
| `inventory.reject_fwhm_ratio` | `1.5` | Star size above 1.5x the group median: soft (focus, seeing, shake) |
| `inventory.reject_elongation` | `1.6` | Star elongation (major/minor axis) above this: trailing or wind |
| `inventory.reject_elongation_ratio` | `1.3` | ...or 1.3x the group median, whichever is larger |
| `inventory.reject_star_ratio` | `0.5` | Fewer than half the group's median star count: cloud, haze, dew |
| `inventory.reject_background_ratio` | `2.5` | Sky 2.5x brighter than the group median: twilight, Moon, cloud glow |
| `inventory.flat_check` | `true` | Rank candidate flats by how well they explain the lights' vignetting |
| `inventory.flat_check_frames` | `5` | Frames read per candidate flat for that check. Only when `inventory.flat_check` is `true`. |
| `inventory.flat_exposure_check` | `true` | Measure each flat set's level against the target, suggest an exposure |
| `inventory.flat_target_level` | `0.45` | Flats' target level, as a share of the camera's range (black to clip). Usually 0.2 to 0.7. Only when `inventory.flat_exposure_check` is `true`. |
| `inventory.flat_level_low` | `0.2` | Flats below this share of the range are under-exposed ... Usually 0 to 0.5. Only when `inventory.flat_exposure_check` is `true`. |
| `inventory.flat_level_high` | `0.75` | ... and above it over-exposed (the sensor stops being linear). Usually 0.5 to 1. Only when `inventory.flat_exposure_check` is `true`. |
| `inventory.dark_max_lit_adu` | `0.3` | A 'dark' this much brighter (ADU) in the middle than in the corners caught light (cover leak, cloud): rejected, not used as a dark |
| `inventory.comet_min_snr` | `8.0` | A light needs the comet at least this far above the noise (smoothed) |
| `inventory.star_slope` | `-2.2` | An object whose brightness falls off faster than r^-2.2 outside its core is a star's glare, not a coma (a coma: about r^-1) |
| `inventory.reject_nucleus_fwhm_ratio` | `1.6` | Comet's central condensation this much wider than the night's median: soft |
| `inventory.reject_nucleus_elongation` | `1.5` | ... or this elongated (trailing: tracking, wind) ... |
| `inventory.reject_nucleus_elongation_ratio` | `1.25` | ... or this much more elongated than the night's median |
| `inventory.reject_comet_flux_ratio` | `0.5` | Comet fainter than this fraction of the night's median: cloud, haze, dew |

**`calibrate`**

| Setting | Default | What it does |
|---|---|---|
| `calibrate.clip_sigma` | `3.0` | Sigma clipping when combining frames |
| `calibrate.max_frames` | `64` | Use at most this many frames per master (evenly spaced) |
| `calibrate.dark_exposure_tolerance` | `0.15` | A dark matches a light within +/-15% exposure |
| `calibrate.scale_darks` | `true` | No matching dark: bias + dark current scaled from another exposure (the least noisy) |
| `calibrate.min_dark_frames` | `5` | A matching dark set with fewer frames loses to a larger set scaled. Only when `calibrate.scale_darks` is `true`. |
| `calibrate.dark_optimise` | `true` | Fit the dark current to each light (temperature changes, library darks) |
| `calibrate.flat_dust` | `true` | A flat from another session: fill in the dust shadows that the lights don't have |
| `calibrate.flat_min_level` | `0.1` | Flat below this fraction of its peak = outside the image circle. Usually 0 to 1. |
| `calibrate.hot_sigma` | `8.0` | Hot pixels: this many robust sigmas above the master dark's median |
| `calibrate.hot_from_lights` | `true` | Find hot pixels in the median of the lights: with a dark, the ones it doesn't have |
| `calibrate.cold_sigma` | `10.0` | Cold pixels: this many robust sigmas below the master dark's median |
| `calibrate.cold_flat_level` | `0.5` | Cold pixels: below this fraction of their neighbours in the flat (0 = off). Usually 0 to 1. |
| `calibrate.synthetic_flat` | `false` | No flat: fit the vignetting to the lights' own sky and divide by it (approximate; corrects the fall-off toward the corners, not dust) |
| `calibrate.bad_line_fraction` | `0.5` | A row or column with more than this share of bad pixels is dead. Usually 0 to 1. |
| `calibrate.keep_bad_pixel_maps` | `true` | Keep each camera's bad-pixel map; a night with no darks uses it |
| `calibrate.share_library_masters` | `true` | Masters from the calibration library, or from frames in a target's folder that several nights use, are built once and shared |
| `calibrate.workers` | `0` | 0 = as many as the processor and free memory allow, leaving some of both |

**`tail`**

| Setting | Default | What it does |
|---|---|---|
| `tail.enabled` | `true` | Make the tail pictures |
| `tail.sharp_radius` | `1.0` | No smoothing within this many coma radii. Usually 0 to 5. Only when `tail.enabled` is `true`. |
| `tail.max_smooth_px` | `12` | Smoothing (Gaussian sigma, px) far from the coma. Usually 1 to 60 px. Only when `tail.enabled` is `true`. |
| `tail.noise_steps` | `3.0` | Log stretch: the curve's first "unit" is this many times the sky noise (smaller: fainter tail shown, more noise). Usually 0.5 to 20. Only when `tail.enabled` is `true`. |
| `tail.sun_right` | `true` | Also turn the picture so the tail (away from the Sun) points right. Only when `tail.enabled` is `true`. |
| `tail.change_sigma` | `4` | Tail_changes: full black/white at this many times the typical change. Usually 1 to 20. Only when `tail.enabled` is `true`. |

**`science`**

| Setting | Default | What it does |
|---|---|---|
| `science.enabled` | `true` | Make the science outputs |
| `science.photometry` | `true` | V magnitudes against Gaia DR3 (needs a plate solve: ASTAP). Only when `science.enabled` is `true`. |
| `science.mag_limit` | `15.5` | Catalog stars down to this G magnitude. Only when `science.enabled` is `true`; and `science.photometry` is `true`. |
| `science.aperture_arcsec` | `[10, 20, 40, 80]` | Photometry apertures (radius, arcsec). Only when `science.enabled` is `true`; and `science.photometry` is `true`. |
| `science.aperture_km` | `[5000, 10000, 20000, 50000]` | Apertures fixed at the comet (for Afρ). Only when `science.enabled` is `true`; and `science.photometry` is `true`. |
| `science.tail_model` | `true` | Syndynes and synchrones from Horizons' orbit vectors. Only when `science.enabled` is `true`. |
| `science.betas` | `[0.01, 0.03, 0.1, 0.3, 1.0]` | Syndynes: grain sizes as beta = radiation pressure / gravity (big grains: small beta). Only when `science.enabled` is `true`; and `science.tail_model` is `true`. |
| `science.synchrone_days` | `[1, 2, 5, 10, 20, 40]` | Synchrones: dust released this many days before the picture. Only when `science.enabled` is `true`; and `science.tail_model` is `true`. |
| `science.tail_days` | `60` | Dust-tail model: how far back to follow released dust (days). Only when `science.enabled` is `true`; and `science.tail_model` is `true`. |

**`lightcurve`**

| Setting | Default | What it does |
|---|---|---|
| `lightcurve.enabled` | `true` | After a run that finished nights: a light curve of each comet with 2+ nights |
| `lightcurve.min_nights` | `2` | ... with magnitudes (the lightcurve command makes one from any number). Only when `lightcurve.enabled` is `true`. |
| `lightcurve.fit_min_nights` | `3` | Fit both H and n with this many nights spread in distance from the Sun. Only when `lightcurve.enabled` is `true`. |
| `lightcurve.n_fixed` | `4.0` | Otherwise n is held at this (the average comet), and only H is fitted. Only when `lightcurve.enabled` is `true`. |
| `lightcurve.afrho_aperture_km` | `10000` | The Afρ plotted (one of science.aperture_km). Only when `lightcurve.enabled` is `true`. |

**`platesolve`**

| Setting | Default | What it does |
|---|---|---|
| `platesolve.enabled` | `"auto"` | "auto" = when ASTAP is installed; True = warn if it isn't; False = never. Choices: `"auto"`, `true`, `false`. |
| `platesolve.astap_path` | `null` | Astap_cli / astap executable; None = look in the usual places. Only when `platesolve.enabled` is not `false`. |
| `platesolve.database` | `null` | ASTAP star database, e.g. "d50"; None = ASTAP's own choice. Only when `platesolve.enabled` is not `false`. |
| `platesolve.radius_deg` | `10` | Search radius around the comet's position (blind without Horizons). Only when `platesolve.enabled` is not `false`. |
| `platesolve.timeout_s` | `180` | Give ASTAP this long per frame (s). Only when `platesolve.enabled` is not `false`. |
| `platesolve.distortion` | `"auto"` | The lens's distortion in the reference's plate solve: "auto" (from its stars and Gaia's, when they show one) or "off" (a flat projection). Choices: `"auto"`, `"off"`. Only when `platesolve.enabled` is not `false`. |
| `platesolve.max_offset_arcmin` | `3` | Bright object further than this from the ephemeris: not the comet. Only when `platesolve.enabled` is not `false`. |
| `platesolve.frames` | `"auto"` | Which frames to solve: "auto" (the reference, frames not aligned on the stars, and sample_frames others), "all", or "off" (the reference only). Choices: `"auto"`, `"all"`, `"off"`. Only when `platesolve.enabled` is not `false`. |
| `platesolve.sample_frames` | `6` | Frames to solve besides the reference and those not aligned on the stars. Only when `platesolve.enabled` is not `false`; and `platesolve.frames` is `"auto"`. |
| `platesolve.max_clock_error_h` | `14` | A common offset along the comet's path up to this is a camera clock error. Only when `platesolve.enabled` is not `false`. |
| `platesolve.max_star_sky_px` | `3.0` | Star alignment this far (half-res px) from the plate solve: use the solve. Only when `platesolve.enabled` is not `false`. |

**`ephemeris`**

| Setting | Default | What it does |
|---|---|---|
| `ephemeris.enabled` | `true` | Ask JPL Horizons for the comet's position and motion (needs internet) |
| `ephemeris.designation` | `null` | E.g. "C/2022 E3"; None = from the folder name |
| `ephemeris.step_min` | `5` | Ephemeris step. Only when `ephemeris.enabled` is `true`. |
| `ephemeris.timeout_s` | `30` | Wait this long for JPL Horizons (s). Only when `ephemeris.enabled` is `true`. |

**`locate`**

| Setting | Default | What it does |
|---|---|---|
| `locate.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `locate.star_min_peak` | `5.0` | ... and peak at least this many times the pixel noise |
| `locate.max_stars` | `150` | Stars used for registration |
| `locate.max_motion_px_min` | `20.0` | Fastest motion of the comet against the stars expected (full-res px per minute): sets how far apart in time frames can be matched with the comet as a guide |
| `locate.min_matches` | `4` | Matched stars to accept a frame's star alignment |
| `locate.min_matches_guided` | `3` | ... when the comet's position guides the search (few chance matches) |
| `locate.match_tol_px` | `3.0` | Star match tolerance (half-resolution px; trailed stars are loose) |
| `locate.chance_alpha` | `0.01` | A star match must beat what two unrelated fields would share by chance over the search with this probability (0 = off: any match of min_matches stars is taken) |
| `locate.max_rotation_deg_per_hour` | `20.0` | How fast the field may turn (a mount that doesn't track, alt-az) |
| `locate.track_degree` | `2` | Comet path against the stars: polynomial in time (1 = straight, steady) |
| `locate.track_reject_px` | `3.0` | A frame whose comet sits this far off the path (full-res px) has a wrong star alignment: replaced by the path |
| `locate.align_on` | `"nucleus"` | Comet stack: "nucleus" (each frame's measured centre) or "track" (the path). Choices: `"nucleus"`, `"track"`. |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.bands` | `"auto"` | Stack in bands of rows so a large sensor fits in memory: "auto" (only when one worker wouldn't fit whole), or a number (1 = the whole frame at once) |
| `stack.min_frames` | `3` | Fewer usable lights: nothing is stacked |
| `stack.clip_sigma` | `3.0` | Outlier rejection (stars in the comet stack, satellites, hot pixels) |
| `stack.min_clip_frames` | `5` | Rejection only where at least this many frames cover a pixel |
| `stack.interpolation` | `"lanczos"` | "lanczos", "cubic" or "linear". Choices: `"lanczos"`, `"cubic"`, `"linear"`. |
| `stack.saturation_level` | `0.85` | Raw level (fraction of clipping) treated as saturated. Usually 0.5 to 1. |
| `stack.weights` | `"noise"` | "noise" (1/noise^2 after normalisation) or "equal". Choices: `"noise"`, `"equal"`. |
| `stack.comet_mask_scale` | `1.5` | Star stack: each frame's comet is left out to this x the radius of its bright coma (where one frame shows it at 5x its noise). Usually 0.5 to 5. |
| `stack.star_mask_sigma` | `4.0` | Comet stack: stars found in the star stack above this many x its noise ... Usually 2 to 20. |
| `stack.star_mask_px` | `6` | Comet stack: stars (from the star stack) left out, grown by this many px. Usually 0 to 30 px. |
| `stack.pattern_removal` | `true` | Measure the fixed sensor pattern from the lights and remove it |
| `stack.pattern_frames` | `24` | Frames used to measure it (memory: ~16 MB each). Only when `stack.pattern_removal` is `true`. |
| `stack.pattern_min_frames` | `10` | Smaller stacks skip it. Only when `stack.pattern_removal` is `true`. |
| `stack.animation` | `true` | Also stack short runs of frames for the motion animation |
| `stack.animation_frames` | `30` | About this many animation frames. Only when `stack.animation` is `true`. |
| `stack.animation_scale` | `0.25` | Their resolution (fraction of full; memory: ~0.2 GB per worker at 0.25). Usually 0.05 to 1. Only when `stack.animation` is `true`. |
| `stack.workers` | `0` | 0 = as many as the processor and free memory allow, leaving some of both (about 210 bytes per sensor pixel each), at most 16; the stack is the same for any number |
| `stack.tail_series` | `true` | Comet-aligned stacks over time windows (changes in the tail) |
| `stack.tail_series_min` | `20` | Window length; needs a night at least twice as long. Only when `stack.tail_series` is `true`. |
| `stack.tail_series_scale` | `0.5` | Their resolution (fraction of full). Usually 0.05 to 1. Only when `stack.tail_series` is `true`. |
| `stack.sum_precision` | `"auto"` | "double", "single" (less memory), or "auto": single only when memory is short. Choices: `"auto"`, `"double"`, `"single"`. |
| `stack.trails` | `"mask"` | Satellite and plane trails: "mask" (found in each frame while locating and left out of it in both stacks), "report" (found and reported; the clipping alone removes them), "off". A streak through the comet's coma is never one: the comet's own tail and motion are left alone. Choices: `"mask"`, `"report"`, `"off"`. |
| `stack.trail_sigma` | `2.5` | Trail pixels: this many x the noise of the slightly smoothed frame. Only when `stack.trails` is not `"off"`. |
| `stack.trail_min_length` | `0.08` | Shortest trail, as a share of the frame's shorter side. Usually 0.02 to 1. Only when `stack.trails` is not `"off"`. |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.crop` | `"auto"` | "auto" = largest rectangle around the comet with data everywhere, "none". Choices: `"auto"`, `"none"`. |
| `finish.crop_min_depth` | `0.5` | ... where at least this fraction of the frames contributed. Usually 0 to 1. Only when `finish.crop` is `"auto"`. |
| `finish.sky_model` | `"comet"` | "comet": a gradient told from the tail by the directions a tail can have (JPL Horizons), and from the coma by its shape, which are fitted together; "darkest": through the darkest cells only (also used without those directions). Choices: `"comet"`, `"darkest"`. |
| `finish.background_degree` | `2` | Sky model polynomial degree (1 plane .. 4); one more with sky_model "comet". Usually 1 to 4. |
| `finish.background_cells` | `32` | Sky sampled in about this many cells across. Usually 8 to 64. |
| `finish.coma_exclude_scale` | `3.0` | The sky model ignores this x the coma radius around the comet (two thirds of it with sky_model "comet"). Usually 1 to 10. |
| `finish.colour` | `"matrix"` | "matrix" (camera colour matrix + star balance) or "none". Choices: `"matrix"`, `"none"`. |
| `finish.star_white_balance` | `true` | Make the average star white (also removes a filter's tint) |
| `finish.denoise` | `1.0` | Luminance noise reduction (0 = off). Usually 0 to 3. |
| `finish.colour_denoise` | `1.5` | Detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction. Usually 0 to 4. Only when `finish.denoise` is not `0`. |
| `finish.sky_level` | `0.12` | Median brightness (mostly sky) in the pictures (0..1). Usually 0.02 to 0.3. |
| `finish.shadows_mad` | `2.8` | Black point this many MADs below the median. Usually 0 to 8. |
| `finish.saturation` | `1.3` | Colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid). Usually 0 to 3. |
| `finish.hdr_scale` | `0.01` | Hdr look: size of the compressed brightness base (fraction of width). Usually 0.002 to 0.1. Only when `finish.looks` has `"hdr"`; and `finish.hdr_strength` is not `0`. |
| `finish.hdr_strength` | `0.6` | Hdr: how much brighter-than-usual regions are compressed (0..1). Usually 0 to 1. Only when `finish.looks` has `"hdr"`. |
| `finish.stars` | `1.0` | Brightness of the star layer in the composite (0 = comet only). Usually 0 to 2. |
| `finish.looks` | `["composite", "comet", "hdr"]` | Composite: sharp stars + sharp comet; comet: stars removed; hdr: composite with the bright coma compressed |
| `finish.structure` | `["ls", "rho", "radial"]` | Ls: Larson-Sekanina rotational gradient; rho: 1/rho normalised (coma flattened); radial: divided by the mean profile |
| `finish.ls_angle_deg` | `8.0` | Larson-Sekanina rotation. Usually 1 to 45 deg. Only when `finish.structure` has `"ls"`. |
| `finish.ls_shift_px` | `0.0` | ... and radial shift. Usually 0 to 20 px. Only when `finish.structure` has `"ls"`. |
| `finish.annotate` | `true` | Add a small chart: north/east (from Horizons), direction of motion, Sun. Only when `finish.looks` has `"composite"`. |
| `finish.chart_labels` | `["stars", "sharpless", "barnard", "ldn", "abell", "asteroids", "comets"]` | What the chart labels with a plate solve, besides NGC, IC and Messier objects: named stars; the nebula lists of Sharpless, Barnard, Lynds (dark nebulae) and Abell (planetary nebulae); asteroids and other comets. [] = none of them. Only when `finish.annotate` is `true`; and `finish.looks` has `"composite"`; and `finish.chart_max_labels` is not `0`. |
| `finish.chart_max_labels` | `40` | Label at most this many objects (Messier and named ones first); 0 = none. Usually 0 to 200 labels. Only when `finish.annotate` is `true`; and `finish.looks` has `"composite"`. |
| `finish.chart_moving_mag` | `16.0` | Label asteroids and comets of this magnitude or brighter. Usually 6 to 22 mag. Only when `finish.annotate` is `true`; and `finish.looks` has `"composite"`; and `finish.chart_max_labels` is not `0`; and `finish.chart_labels` has `"asteroids"` or `"comets"`. |
| `finish.animation` | `true` | Motion animation (needs the stack stage's animation frames) |
| `finish.animation_fps` | `8` | Frames per second of the animations. Usually 1 to 30 frames/s. Only when `finish.animation` is `true`, or `tail.enabled` is `true`. |
| `finish.animation_width` | `960` | GIF width (MP4 keeps the stacked resolution, up to 1920). Usually 240 to 1920 px. Only when `finish.animation` is `true`. |
| `finish.adjustable` | `true` | Keep adjust.npz, a half-size copy of the comet and the stars from before the stretch, so that the look can be changed at once (about 4 MB per megapixel) |
| `finish.tiff16` | `true` | Also write 16-bit TIFFs of the pictures |
| `finish.jpeg_quality` | `95` | JPEG quality (1-100). Usually 1 to 100. |
<!-- settings: end -->

## Limits

- **Real comets:** the tests use synthetic nights and frames of a bright star. The tool has been tried on public
  frames of one real comet, from a mono camera (see `DATA-CREDITS.md` at the top of the repository). Please report
  what you see on real data.
- **Telling a comet from a star** uses the shape of its brightness profile. A very condensed comet can
  look star-like, and a planet with a big glare comet-like; set the class by hand in `manifest.csv`
  [[26](#ref-cometproc-comet-detect)].
- **Without ASTAP,** north and the image scale come from the comet's motion, so it must move a few pixels
  at least, and the image is taken as not mirrored unless the gear setup says so [[27](#ref-cometproc-skygeom-sky_geometry)].
- **With very few stars** some frames can't be aligned on the stars. They still go into the comet stack,
  aligned on the comet, but not into the star stack [[28](#ref-cometproc-register-fit_track), [29](#ref-cometproc-stack-star_stack)].
- **When tracking keeps the stars nearly still**, Locate can use the repeating pattern to
  align the frames. Check the star stack for warm pixels, which can stay in the same places too [[30](#ref-cometproc-test_night-test_tracking_the_stars_without_dithering)].
- **Magnitudes** from a DSLR's green channel are close to, but not, Johnson V: expect about 0.1 to
  0.2 mag.

## References

1. <a id="ref-cometproc-gearcheck"></a>Code: [`cometproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/gearcheck.py). Test: [`cometproc/tests/test_gear_match.py, test_old_gear_settings_ignored`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_gear_match.py#L104).
2. <a id="ref-cometproc-cli"></a>Code: [`cometproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/cli.py#L1-L31) and [`cometproc/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/stack.py#L1-L31). Test: [`cometproc/tests/synthetic_check.py, the finished files`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L492-L493).
3. <a id="ref-astrocore-readers"></a>Code: [`astrocore/readers.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/readers.py) and [`astrocore/frames.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py).
4. <a id="ref-cometproc-synthetic_check-6"></a>Test: [`cometproc/tests/synthetic_check.py, designations from folder names`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L535).
5. <a id="ref-cometproc-cli-folder_config"></a>Code: [`cometproc/cli.py, FOLDER_CONFIG`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/cli.py#L158) and [`the order`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/cli.py#L127).
6. <a id="ref-cometproc-skygeom-site_and_clock"></a>Code: [`cometproc/skygeom.py, site_and_clock`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skygeom.py#L65).
7. <a id="ref-cometproc-skygeom-fits_zone"></a>Code: [`cometproc/skygeom.py, fits_zone`](https://github.com/mayersjd/AstroProc/blob/6bb69917c877b87b022292b30a34abe0899413a2/_tools/cometproc/cometproc/skygeom.py#L65). Test: [`cometproc/tests/test_skygeom.py, test_the_header_says_the_clocks_zone`](https://github.com/mayersjd/AstroProc/blob/6bb69917c877b87b022292b30a34abe0899413a2/_tools/cometproc/tests/test_skygeom.py#L87).
8. <a id="ref-cometproc-skycheck-consensus"></a>Code: [`cometproc/skycheck.py, consensus`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skycheck.py#L52). Test: [`cometproc/tests/test_skycheck.py, test_clock_error_is_not_a_wrong_object`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_skycheck.py#L144).
9. <a id="ref-cometproc-ephem"></a>J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`cometproc/ephem.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/ephem.py).
10. <a id="ref-cometproc-gearcheck-2"></a>Code: [`cometproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/gearcheck.py) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gearframes.py).
11. <a id="ref-cometproc-test_gear_match"></a>Tests: [`cometproc/tests/test_gear_match.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_gear_match.py).
12. <a id="ref-cometproc-test_night-test_frame_focal_csv_and_drift"></a>Test: [`cometproc/tests/test_night.py, test_frame_focal_csv_and_drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L267).
13. <a id="ref-cometproc-cli-2"></a>Code: [`cometproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/cli.py#L1-L31).
14. <a id="ref-cometproc-synthetic_check-7"></a>Test: [`cometproc/tests/synthetic_check.py, the pause after sorting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L322) and [`after locate`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L345).
15. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
16. <a id="ref-astrocore-colourprofile"></a>Code: [`astrocore/colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/astrocore/colourprofile.py#L48), with the profiles made by [`dev/make_srgb_icc.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/dev/make_srgb_icc.py#L81) from the sRGB standard (IEC 61966-2-1). Test: [`astrocore/tests/test_colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/tests/test_colourprofile.py#L27).
17. <a id="ref-cometproc-synthetic_check-8"></a>Test: [`cometproc/tests/synthetic_check.py, a stamped run folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L328-L329).
18. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
19. <a id="ref-astrocore-no-finish"></a>Code: [`astrocore/clitools.py, run_stages`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/astrocore/astrocore/clitools.py#L69). Tests: [`astrocore/tests/test_clitools.py, test_no_finish_leaves_out_the_finish_and_nothing_else`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/astrocore/tests/test_clitools.py#L132), [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/deepskyproc/tests/synthetic_check.py) and [`cometproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/cometproc/tests/synthetic_check.py).
20. <a id="ref-cometproc-lightcurve-build"></a>Code: [`cometproc/lightcurve.py, build`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/lightcurve.py#L365). Test: [`cometproc/tests/test_lightcurve.py, test_build_writes_outputs_in_a_stamped_folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_lightcurve.py#L126).
21. <a id="ref-astrocore-advisor"></a>Code: [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py). Test: [`cometproc/tests/synthetic_check.py, the capture advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L349-L350).
22. <a id="ref-cometproc-test_night-test_one_star_system_across_the_recentring"></a>Test: [`cometproc/tests/test_night.py, test_one_star_system_across_the_recentring`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L148).
23. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
24. <a id="ref-astrocore-stack-split_frames"></a>Code: [`astrocore/stack.py, split_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L218). Test: [`astrocore/tests/test_stack_bands.py, test_the_stack_is_the_same_for_any_number_of_workers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stack_bands.py#L158).
25. <a id="ref-cometproc-test_stack_bands-test_bands_equal_the_whole_frame"></a>Test: [`cometproc/tests/test_stack_bands.py, test_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_stack_bands.py#L54).
26. <a id="ref-cometproc-comet-detect"></a>Code: [`cometproc/comet.py, detect`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/comet.py#L246).
27. <a id="ref-cometproc-skygeom-sky_geometry"></a>Code: [`cometproc/skygeom.py, sky_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skygeom.py#L248).
28. <a id="ref-cometproc-register-fit_track"></a>Code: [`cometproc/register.py, fit_track`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L304).
29. <a id="ref-cometproc-stack-star_stack"></a>Code: [`cometproc/stack.py, _star_stack`](https://github.com/mayersjd/AstroProc/blob/961bd12b0ddbf4f609ff86650761441f5dc4c522/_tools/cometproc/cometproc/stack.py#L417). Test: [`cometproc/tests/test_star_stack.py, test_a_frame_without_a_star_alignment_is_used_for_the_comet_only`](https://github.com/mayersjd/AstroProc/blob/961bd12b0ddbf4f609ff86650761441f5dc4c522/_tools/cometproc/tests/test_star_stack.py#L91).
30. <a id="ref-cometproc-test_night-test_tracking_the_stars_without_dithering"></a>[Tracked star field test](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L122) and [sensor filter](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L175).
