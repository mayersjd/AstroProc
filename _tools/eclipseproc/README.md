# Eclipse processing (eclipseproc)

Eclipse processing turns photos of a solar or lunar eclipse into finished pictures. It finds the
eclipse sessions in your photo library and sorts their frames, then calibrates them. From a total
eclipse it builds a high-dynamic-range (HDR) corona and the diamond rings; from an annular eclipse, the
ring of fire and Baily's beads; from a lunar eclipse, the HDR Moon. Every eclipse also gets a composite
of its phases and timelapse videos. It is for anyone who photographed an eclipse with a camera on a
lens or a telescope.

How each step works, with its sources and the tests that check it, is in
[How eclipse processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Keep the eclipse's frames in one folder,** anywhere in your photo library. A name with "eclipse"
  finds it, and so does the date alone (see [What it finds](#what-it-finds)).
  [Library folders](../docs/LIBRARY.md#eclipses) says where darks, flats and bias frames go. A zip file
  works like a folder ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Set your observing site** in AstroProc's **Site** tab, or let the camera's GPS give it (see
  [Your site](#your-site)). Without a site the phase composite still runs, but without the Sun's real
  track or exact contact times.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the lens or telescope, and any
  reducer, Barlow lens or star diagonal. The pixel size and focal length come only from there [[1](#ref-eclipseproc-gearcheck-2)].

## Quick start

**In AstroProc:** pick **Eclipse processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **All stages** and **Pause at the review points** on, and press **Run now**.

The run stops after sorting so that you can check it (see [Review](#review)); press **Continue**.

**From the command line**, in the `_tools/eclipseproc` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m eclipseproc run --root "D:\Astrophotography"` |
| macOS and Linux | `.venv/bin/python -m eclipseproc run --root /data/astro` |

**When it has worked**, each eclipse has a folder such as
`_processed/Solar Eclipse/2024-04-08_processed-<date and time>_v<version>/`, with its pictures and videos
in `finished/` [[2](#ref-eclipseproc-cli)].

## What it finds

- **Solar eclipses:**
  - every folder whose name contains "eclipse", but not "lunar", and holds raw files, FITS files, or only
    JPEG, TIFF or PNG pictures;
  - any other folder whose frames were taken during a solar eclipse and show the Sun, whatever it is
    called, such as `Sun/2024-04-08` or `Backyard`. Daylight photos and night-sky frames from the same
    day are left alone. `general.solar_by_date` turns this off [[3](#ref-eclipseproc-sessions-find_sessions-2), [4](#ref-eclipseproc-solar_date_check)].
- **Lunar eclipses:** any folder of short exposures, 8 s or less, taken during a lunar eclipse. A
  deep-sky folder from the same night, with long exposures, is left alone, and so is a Moon folder from
  an ordinary night. `general.lunar_sessions` turns this off [[3](#ref-eclipseproc-sessions-find_sessions-2), [5](#ref-eclipseproc-lunar_check-2)].
- **Subfolders** named like a session's parts (`lights`, `darks`, `flats`, `bias`) belong to it.
- **Other outings in the same folder,** such as the Sun a week later, are set aside as `other`, with a
  note. Calibration frames from other days stay, since flats are often taken the next day [[6](#ref-eclipseproc-inventory-set_aside_other_days-2)].

## What it reads

- **Camera raws** (CR2, CR3, NEF, ARW, DNG and others), with a JPEG of the same name taken as its pair.
- **FITS and XISF** from an astronomy camera, colour or mono; the time comes from `DATE-OBS` and the
  exposure from `EXPTIME`.
- **Only JPEG, TIFF or PNG pictures,** when a folder named as an eclipse holds nothing else. The camera's
  brightness curve is undone as if it were sRGB's, so brightness and colour are close but not exact, and
  an 8-bit JPEG holds far less range than a raw. A picture with no EXIF has no exposure time: all such
  pictures are taken as one exposure, and the run says so [[7](#ref-eclipseproc-formats)].

CR3, NEF and ARW, JPEG-only and FITS sets have so far been tried on synthetic frames only.

`eclipseproc list --root DIR` shows every eclipse a run would process, and its newest run folder.
`--only "Solar Eclipse/2024-04-08"` (repeatable) picks eclipses by their results folder;
`--only "Lunar Eclipse"` picks every lunar eclipse. In AstroProc, **Choose…** next to the folder does the
same with tick boxes [[8](#ref-eclipseproc-cli-2)].

## Eclipse types

| | Total | Annular | Partial only |
|---|---|---|---|
| Frames sorted into | partial, contact, totality | partial, contact, annular | partial |
| Stage 3 makes | the HDR corona and diamond rings | the ring of fire and Baily's beads | nothing |
| The composite's centre | the corona | the ring of fire | the deepest phase |
| The camera clock is set by | the middle of totality | greatest eclipse | the frames showing the least Sun |

The type comes from `general.eclipse_type` when set, else from the ephemeris at your site, else from the
frames themselves [[9](#ref-eclipseproc-inventory)]. The tests run the whole tool on a synthetic annular eclipse and a
partial-only one [[10](#ref-eclipseproc-annular_check-2)].

## Your site

The phase composite needs to know where you were, to draw the Sun's track and find the exact contact
times [[11](#ref-eclipseproc-composite)]. In order, the site comes from:

1. a site set in a config file or on the command line, such as
   `--set general.site_lat=51.48 --set general.site_lon=0.0` (latitude north positive, longitude east
   positive; the example is the Royal Observatory, Greenwich);
2. a site you locked in AstroProc's **Site** tab;
3. the saved site nearest the frames' GPS, within 25 km;
4. the camera's GPS itself, when no site is set;
5. the first saved site, with a warning to add the place [[12](#ref-eclipseproc-site-session_site)].

When a site is set and the frames' GPS is more than 25 km away, the set site is kept, with a warning
giving the distance. `general.site_from_gps` changes this: `auto` (the default) as described, `prefer`
for the GPS over the set site, `off` to ignore the GPS [[12](#ref-eclipseproc-site-session_site), [13](#ref-eclipseproc-site_gps_check)]. Each eclipse's `session.json`
records the site used and where it came from.

## Your gear

Each eclipse is matched to a gear setup: a folder assigned to it in the Gear tab, else a lens setup for
the EXIF focal length, else the camera's locked setup, else its only telescope setup. With several and
none locked, the image scale measured from the eclipse chooses, within 35 % [[14](#ref-eclipseproc-gearcheck-3)]. `--gear-setup`
names one for a run.

The run **pauses** when the gear and the frames disagree [[15](#ref-eclipseproc-gear_check-2)]:

- **After sorting:** another camera, a lens focal length that isn't the setup's, or frames no setup
  matches; and the image scale. The Moon's radius in totality, or the Sun's in the partial phases,
  against its size from the ephemeris gives the scale, and more than 10 % off the setup's pauses.
- **After stage 3, for a lunar eclipse:** the Moon's size in every frame, the same way.
- **After the composite:** mirroring. The composite finds from the eclipse's geometry whether the
  pictures are mirrored, as through a star diagonal. Clearly mirrored on a setup not ticked **Mirrored**
  pauses; clearly not mirrored on one that is ticked only warns [[16](#ref-eclipseproc-mirror_check)].

The message says what disagrees and the focal length the measurement implies, such as "about 800 mm".
It ends with the command that carries on anyway, which uses `--gear-confirmed`; AstroProc's **Continue**
runs it. Or fix the setup in the Gear tab and run again.

Each frame's own focal length, from the Sun's or the Moon's size in it, goes in `focal_lengths.csv`. A
change of more than 1 % over the session gives a warning [[17](#ref-eclipseproc-frame_focal_check-2)].

## Review

With `--review`, or **Pause at the review points** in AstroProc, the run stops after sorting. Look at
`details/contact_sheets/` in the eclipse's folder. To correct a frame, change its `cls` cell in `details/manifest.csv`;
`skip` leaves it out. Then press **Continue**, or run the command the pause printed. Hand edits survive
sorting again [[18](#ref-eclipseproc-inventory-load_overrides)].

## What it makes

Its files are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
calibration, contact sheets, reports and the list you can edit [[19](#ref-astrocore-layout)].

Each eclipse's folder, `_processed/Solar Eclipse/<date>_processed-<date and time>_v<version>/`, holds
[[2](#ref-eclipseproc-cli)]:

| File | What it is |
|---|---|
| `details/manifest.csv` | One row per frame: its EXIF, measurements, class and notes. You can edit it. |
| `details/summary.json` | Counts, the totality window, exposure runs and the image scale |
| `details/gear.json`, `details/focal_lengths.csv` | The gear check and each frame's focal length |
| `details/session_health.md`, `details/capture_advice.md` | Cloud and gaps during the session, in local time when the observing site is known, else on the camera's clock; exposure advice for next time |
| `details/contact_sheets/` | Thumbnails of every frame, by class |
| `finished/corona_natural_black-moon.jpg` and `_earthshine.jpg` | The corona as the eye saw it, with a black Moon or the Moon lit by earthshine. The earthshine pictures are made only when the Moon's surface shows in the longest exposures; the log says which |
| `finished/corona_enhanced_*.jpg` | The gentle enhanced look: the corona's fine structure brought out |
| `finished/corona_streamers_*.jpg` | The streamers look: streamers brought out further from the Moon, and only detail that stands above the noise |
| `linear/corona_linear_float32.tif` | The linear HDR data, for Siril or PixInsight |
| `linear/earthshine_*_float32.tif` | The Moon's surface lit by earthshine, as it was stacked, when it shows |
| `details/hdr/brightness_matching.jpg` | How much each exposure run was brightened or dimmed to match the others, for finding haze or a run that doesn't fit |
| `finished/contacts/` | The diamond rings and Baily's beads, photograph by photograph |
| `finished/diamond_ring_C2`, `diamond_ring_C3` (.tif, .jpg) | A finished picture of each photographed diamond ring on the HDR corona. It joins photographs taken at different moments (`details/hdr/diamond_ring.md` says which) |
| `finished/ring_natural.jpg`, `finished/ring_enhanced.jpg`, `finished/beads_C2.jpg`, `finished/beads_C3.jpg` | An annular eclipse's ring of fire and beads |
| `finished/phases/` | Each phase that the pictures and videos below are made from |
| `finished/phases_sky.jpg` | The phases along the Sun's real track across your sky |
| `finished/phases_arc.jpg` | The phases on an arc around the centre |
| `finished/phases_shadow.jpg` | A lunar eclipse's Moons against Earth's shadow, drawing the umbra's edge |
| `finished/*_stepping.mp4` and `.gif` | Photographs only, the gaps between bursts cut out |
| `finished/*_smooth.mp4` and `.gif` | An even clock, with frames rendered where no photograph is near |
| `finished/eclipse_realtime.mp4` | A solar eclipse from first to last contact in one video to share, with totality in real time. Interpolated frames are marked |

The finished JPEG, PNG and 16-bit TIFF pictures carry an sRGB colour profile, so other programs show their colours
as meant; the linear files carry none [[20](#ref-astrocore-colourprofile)].

A lunar eclipse's folder, under `_processed/Lunar Eclipse/`, has the Moon in place of the corona: in `finished/`,
`moon_totality_natural.jpg`, `moon_totality_enhanced.jpg` and `moon_partial_*`, and every merged moment in
`details/lunar/moments/` [[2](#ref-eclipseproc-cli)].

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are
never overwritten [[21](#ref-eclipseproc-calibration_check-2)]. A run from a later stage (`--from hdr`) reuses the earlier stages'
sorting and calibration masters, and records which folder they came from. `--overwrite` writes into the
newest folder instead. Calibrated frames are never written to disk; the masters, about 1 GB, are all
that is kept.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[22](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| The corona (untouched) | `linear/corona_linear_float32.tif` | All exposures of totality calibrated, lined up and merged into one picture, white balanced and cropped to what they cover | Bringing out the corona's structure, noise reduction and the stretch |
<!-- linear files: end -->

Only a total solar eclipse has one: the other pictures are made straight from the photographs.

## Choosing how the pictures look

These settings change only the stage that makes the picture, so rerun from that stage, such as
`--from hdr`. On the command line use `--set`, as in `--set hdr.natural_gamma=0.9`; in AstroProc they are
in the **Settings** tab [[23](#ref-eclipseproc-config)]:

| To change | Setting |
|---|---|
| How far out the natural corona keeps its inner structure | `hdr.natural_compression_radius` (in lunar radii) and `hdr.natural_radial_compression` |
| How much the natural corona brings out streamers and loops | `hdr.natural_local_contrast`, `hdr.natural_local_contrast_scale` (in lunar radii) |
| The enhanced corona's strength, colour and smoothing | `hdr.enhanced_strength`, `hdr.enhanced_saturation`, `hdr.enhanced_denoise` |
| Where the corona fades out at the edge of the data | `hdr.fade_snr`, `hdr.fade_edge` |
| Which pictures, which Moon, and how big the black Moon is | `hdr.looks`, `hdr.moon`, `hdr.moon_disk` |
| How the phases are laid out and turned | `composite.layouts`, `composite.orientation` (`zenith`, `north` or `camera`) |
| A lunar eclipse's phases: each toned on its own, or on one scale | `composite.lunar_brightness` (`each` or `true`) |
| How dark the umbra is beside the sunlit Moon | `lunar.shadow_level` |
| Which videos, and their size | `timelapse.versions`, `timelapse.width`, `timelapse.height`, `timelapse.fps` |
| The real-time video's pace | `timelapse.realtime_partial_speed` (1 shows the whole eclipse in real time) and `timelapse.realtime_pad_s` |

`--resolution half` makes the HDR stage faster and lighter, at half the resolution.

The times on the pictures are local. The observing site's time zone is used when it has one, or set `general.timezone`
to a name such as `America/New_York`. Without either, the zone nearest to the camera clock's time is taken, also a
half-hour one near the site. Set it if the camera was on another zone's time.

## Time and memory

By default each step uses as many workers as the processor and the free memory allow, and leaves some of
both: one processor thread in eight, and an eighth of the computer's memory [[24](#ref-astrocore-resources-use)]. How many fit is worked out
from the camera's pixel count and what the step needs for each pixel, measured beforehand [[25](#ref-eclipseproc-workers-count)].
Stacking the HDR runs needs the most, about 2.8 GB for each worker with an 18-megapixel camera. The workers
run below normal priority, so other programs come first.

`--workers N` sets the number by hand for every stage, and each stage has a `workers` setting of its own. The
pictures are the same for any number of workers [[26](#ref-eclipseproc-workers_check)].

## Other commands

- **`list`** shows every eclipse a run would process.
- **`inventory`**, **`calibrate`**, **`hdr`**, **`composite`** and **`timelapse`** run one stage. `inventory --no-folder-hints` sorts the
  frames by their pixels alone, whatever their folders are called, and `--no-sheets` leaves the contact sheets out.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (eclipse folders are found automatically) or one eclipse folder |
| `--session DIR` | Process only this eclipse folder (repeatable) |
| `--only ID` | Process exactly this eclipse, e.g. "Solar Eclipse/2024-04-08", or every one of a kind ("Lunar Eclipse") (repeatable; see the list command) |
| `--out DIR` | Results folder for a single session (default <library>/_processed/<object>/<date>) |
| `--config FILE` | JSON settings file |
| `--workers N` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set hdr.save_run_maps=true; the value is JSON, else text (repeatable) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matched for each session (folder, lens focal length, the camera's locked setup) |
| `--gear-confirmed` | Carry on when the frames' EXIF or the measured image scale disagree with the gear setup |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--review` | Pause after the inventory for review |
| `--from {inventory,calibrate,hdr,composite,timelapse}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, written from the tool's own `info`. Change one for a single run with
`--set SECTION.KEY=VALUE`, or keep a set in a file made by `init-config`:

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.workers` | `0` | Parallel processes for the inventory; 0 = as many as the processor and the free memory allow, leaving some of both. |
| `general.eclipse_type` | `"auto"` | Auto: from the observing site if set, else from the frames (corona or ring of fire). Or force total, annular or partial (outside the central path). Choices: `"auto"`, `"total"`, `"annular"`, `"partial"`. |
| `general.review_after_inventory` | `false` | Pause after sorting the frames so you can check contact sheets and manifest.csv. |
| `general.output_dirname` | `"_processed"` | Shared results folder in the photo library. |
| `general.object_name` | `"Solar Eclipse"` | Results go to <library>/_processed/<this name>/<date>. |
| `general.session_match` | `["eclipse"]` | Folders whose name contains any of these words are eclipse sessions. |
| `general.session_exclude` | `["lunar"]` | ...unless their name contains any of these words. |
| `general.lunar_sessions` | `true` | Also process folders (any name) whose raw frames were taken during a lunar eclipse (checked against the ephemeris). |
| `general.solar_by_date` | `true` | Also process folders (any name) whose raw frames were taken during a solar eclipse (seen anywhere on Earth, from the ephemeris) and show the Sun; a folder whose path says sun, solar or eclipse needs only the dates. |
| `general.lunar_object_name` | `"Lunar Eclipse"` | Lunar eclipse results go to <library>/_processed/<this name>/<date>. |
| `general.min_session_files` | `10` | A session needs at least this many raw files. |
| `general.site_lat` | `null` | Observing site latitude, degrees north. Needed for the Sun's sky track, contact times and zenith-up pictures. |
| `general.site_lon` | `null` | Observing site longitude, degrees east (west is negative). |
| `general.site_height_m` | `0.0` | Observing site height above sea level, metres. |
| `general.site_from_gps` | `"auto"` | Where the frames' own GPS (phones, cameras with GPS) is used: auto = when no site is set, and a warning when it is more than 25 km from the site that is set; prefer = the GPS wins over the settings' site; off = never. Choices: `"auto"`, `"prefer"`, `"off"`. |
| `general.site_name` | `""` | Use this saved site (a name from AstroProc's Site tab) for the run, over the locked site and the GPS matching; empty = automatic (the locked site, else the saved site nearest the frames' GPS, else the first). |
| `general.timezone` | `null` | Time zone of the site (IANA name, e.g. America/New_York) for the time labels, daylight saving included; empty = the zone nearest to the camera clock's time. |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust 'bias', 'dark' and 'flat' in folder names when sorting frames. |
| `inventory.bias_max_exposure` | `0.0005` | Dark-looking frames this short (seconds) count as bias frames. |
| `inventory.max_run_gap` | `5.0` | Seconds between frames of one exposure run (bracket); a longer gap starts a new run. |
| `inventory.contact_pad` | `10.0` | Seconds inside each end of totality still treated as contact (diamond ring, beads). |
| `inventory.contact_margin` | `20.0` | Seconds outside each end of totality treated as contact. |
| `inventory.contact_sheets` | `true` | Make contact sheets (thumbnail pages) of each class of frame for the review. |

**`calibrate`**

| Setting | Default | What it does |
|---|---|---|
| `calibrate.clip_sigma` | `3.0` | Outlier rejection (sigma) when combining calibration frames. |
| `calibrate.max_frames` | `64` | Use at most this many frames per master (evenly spaced). |
| `calibrate.dark_exposure_tolerance` | `0.15` | A dark matches a light frame within this fraction of its exposure (0.15 = +/-15%). Usually 0 to 1. |
| `calibrate.flat_min_level` | `0.1` | Flat below this fraction of its peak counts as outside the image circle. Usually 0 to 1. |
| `calibrate.flat_iso_match` | `false` | On: use flats with the light frame's ISO. Off: the most uniform flat for all. |
| `calibrate.workers` | `0` | Parallel processes for calibration, a master each; 0 = as many as the processor and the free memory allow, leaving some of both. For an 18-megapixel camera each needs about 1.4 GB. |

**`hdr`**

| Setting | Default | What it does |
|---|---|---|
| `hdr.resolution` | `"full"` | Full: demosaiced, full detail. half: 2x2 superpixels, faster and less memory. Choices: `"full"`, `"half"`. |
| `hdr.looks` | `["natural", "enhanced", "streamers"]` | Corona pictures to make: natural (as seen), enhanced (gentle: fine structure brought out) and streamers (strong, and only detail that stands above the noise). Choices: `["natural", "enhanced", "streamers"]`, `["natural", "enhanced"]`, `["natural", "streamers"]`, `["natural"]`, `["enhanced"]`, `["streamers"]`. |
| `hdr.moon` | `["black", "earthshine"]` | Moon in the corona pictures: black, and/or showing earthshine detail. Choices: `["black", "earthshine"]`, `["black"]`, `["earthshine"]`. |
| `hdr.moon_disk` | `"moon"` | Size of the black Moon: moon (as at mid-totality), sun (down to the solar limb wherever the frames near the contacts recorded it, which no single moment showed) or prominences (the same, only under prominences). Choices: `"moon"`, `"sun"`, `"prominences"`. |
| `hdr.outputs` | `{"tiff16": true, "jpeg": true, "float32": true}` | File types: 16-bit TIFF, JPEG and 32-bit float TIFF (linear data). |
| `hdr.contacts` | `true` | Also make diamond-ring and Baily's-beads pictures from the contact frames. |
| `hdr.diamond_ring` | `true` | Also make a finished picture of each photographed diamond ring on the HDR corona. It joins photographs taken at different moments. |
| `hdr.crop` | `"auto"` | Auto: crop to the area with data. none: keep the full frame. Choices: `"auto"`, `"none"`. |
| `hdr.min_cc` | `0.5` | Frames aligning worse than this correlation (0-1) are left out. Usually 0 to 1. |
| `hdr.moon_tol_px` | `1.5` | Frames whose Moon disagrees with the Moon's track by more than this (pixels) are left out. |
| `hdr.moon_direction` | `"auto"` | How the Moon's direction over the Sun is found, for placing frames by the Moon: auto (the partial phases, which show the camera's angle on the sky, or the direction for which prominences and other detail next to the limb agree between the exposure runs; when the two differ, the one under which the corona drifts less; needs the Moon's speed) or fit (from the aligned frames only). Choices: `"auto"`, `"fit"`. |
| `hdr.moon_speed` | `"auto"` | Speed of the Moon's track against the Sun, which places the frames that can't be aligned on the corona: auto (from the ephemeris when the site is known, else fitted to the aligned frames), fit, or a number in lunar radii per second. |
| `hdr.moon_margin_px` | `4` | Extra pixels excluded around the Moon's edge when stacking. |
| `hdr.moon_rim` | `0.012` | Width, as a fraction of the Moon's radius, of the band past the Moon's edge (and its margin) where each frame's weight rises from 0 to full, because the blurred edge darkens the corona there. 0 turns it off. Usually 0 to 0.1. |
| `hdr.moon_edge_correction` | `true` | Measure how much seeing and the optics blur the dark Moon into the corona (where one run's Moon edge overlaps corona another run sees clear) and correct each frame's corona next to its Moon for it, so no dark ring hugs the black Moon. |
| `hdr.moon_refine` | `true` | Refine each frame's Moon centre from where its dark edge is, at the frame's own resolution, before placing and stacking it; the coarse fit can sit a few pixels off-centre. |
| `hdr.min_flat` | `0.35` | Ignore pixels where the flat is below this (the fringe of the image circle). Usually 0 to 1. |
| `hdr.saturation_taper` | `[0.5, 0.85]` | Raw levels [from, to] over which a pixel's weight falls from 1 to 0 as it nears saturation. |
| `hdr.edge_feather_px` | `96` | Weights ramp up over this many pixels from any edge of a run's coverage (hides seams and thin arcs next to the Moon). |
| `hdr.linearity_check` | `true` | Find where each exposure run's response bends and hand over to shorter exposures below that. |
| `hdr.gain_match_scale` | `0.08` | Smoothing (lunar radii) of the brightness matching between exposure runs; 0 = off. Usually 0 to 0.5. |
| `hdr.natural_radial_compression` | `0.3` | Natural look: 0 = pure tone curve; higher evens out the corona's steep radial falloff. Usually 0 to 1. |
| `hdr.natural_compression_radius` | `2.2` | Natural look: the radial compression stops here (lunar radii), so the sky stays dark. Usually 1.2 to 6 lunar radii. |
| `hdr.fade_snr` | `[6.0, 25.0]` | Pictures fade to black as the signal-to-noise ratio falls from the 2nd value to the 1st. |
| `hdr.fade_edge` | `0.25` | ...and over this distance (lunar radii) inside the edge of the data, measured toward the Sun. Usually 0 to 1. |
| `hdr.edge_shape` | `"data"` | The edge the corona fades out to: data (where the data ends, in each direction) or circle (one radius around the Sun, as far as the data reaches in its shortest direction, so no direction shows more corona than another). Choices: `"data"`, `"circle"`. |
| `hdr.edge_circle_radius` | `0.0` | With hdr.edge_shape circle: the circle's radius at most (lunar radii); 0 = as far as the data reaches all round. Usually 0 to 10 lunar radii. Only when `hdr.edge_shape` is `"circle"`. |
| `hdr.clip_sigma` | `2.5` | Outlier rejection (sigma) within each exposure run (satellites, hot pixels). |
| `hdr.alpha_adu_per_e_iso100` | `0.42` | Sensor gain at ISO 100 (ADU per electron), for noise weighting. |
| `hdr.natural_softness` | `1.0` | Natural look: above 1 brighter outer corona, below 1 more contrast. Usually 0.2 to 5. |
| `hdr.natural_gamma` | `1.0` | Natural look: gamma on the final tones (above 1 darker midtones, below 1 brighter). Usually 0.4 to 2.5. |
| `hdr.natural_saturation` | `1.0` | Natural look: colour saturation (0 = grey). Usually 0 to 3. |
| `hdr.natural_local_contrast` | `1.5` | Natural look: how strongly streamers and loops are brought out (0 = off, the plain tone curve). Usually 0 to 4. Only when `hdr.looks` has `"natural"`. |
| `hdr.natural_local_contrast_scale` | `0.15` | Natural look: the largest structures brought out (lunar radii). Usually 0.02 to 1 lunar radii. Only when `hdr.looks` has `"natural"`; and `hdr.natural_local_contrast` is not `0`. |
| `hdr.natural_white_cap` | `3.5` | Natural look: the white point is the brightest pixels, but at most this many times the inner corona's brightest (1.05 to 1.3 lunar radii), so the chromosphere and prominences don't set the brightness of the whole picture. 0 = off. Usually 0 to 20. |
| `hdr.enhanced_strength` | `1.0` | Gentle enhanced look: how strongly fine structure is brought out. Usually 0 to 3. Only when `hdr.looks` has `"enhanced"`. |
| `hdr.enhanced_scales` | `[2, 6, 18]` | Gentle enhanced look: structure sizes (pixels) brought out. Only when `hdr.looks` has `"enhanced"`. |
| `hdr.enhanced_saturation` | `0.5` | Gentle enhanced and streamers looks: colour saturation (0 = grey). Usually 0 to 3. Only when `hdr.looks` has `"enhanced"` or `"streamers"`. |
| `hdr.enhanced_denoise` | `0.001` | Gentle enhanced look: smooth only where the noise per pixel is above this (log brightness, 0.001 = 0.1 %); lower is smoother with less faint fine detail, 0 turns it off. Usually 0 to 0.02. Only when `hdr.looks` has `"enhanced"`, or `hdr.looks` has `"natural"`; and `hdr.looks` has `"enhanced"`, or `hdr.natural_local_contrast` is not `0`. |
| `hdr.streamers_strength` | `1.0` | Streamers look: how strongly the detail is shown (1 = as designed, 0.5 = half). Usually 0 to 3. Only when `hdr.looks` has `"streamers"`. |
| `hdr.earthshine_runs` | `3` | The longest exposure runs used for the earthshine Moon. Usually 1 to 10 runs. Only when `hdr.moon` has `"earthshine"`. |
| `hdr.earthshine_levels` | `[0.02, 0.22]` | Earthshine Moon: picture brightness (0-1) of its darkest and brightest parts. Only when `hdr.moon` has `"earthshine"`. |
| `hdr.earthshine_check` | `true` | Make the pictures with the earthshine Moon only when its surface matches a map of the Moon. Off: make them whatever the long exposures hold, reflections included. Only when `hdr.moon` has `"earthshine"`. |
| `hdr.jpeg_quality` | `95` | JPEG quality (1-100). Usually 1 to 100. |
| `hdr.keep_work` | `false` | Keep the per-run stacks in details/hdr/_work (large; for diagnosis). |
| `hdr.save_run_maps` | `false` | Save small per-run maps (brightness, coverage, level, gain, speckle excess) for diagnosis. |
| `hdr.workers` | `0` | Parallel processes for the HDR stage; 0 = as many as the processor and the free memory allow, leaving some of both. Stacking the runs needs the most: for an 18-megapixel camera each needs about 2.8 GB at full resolution and 1.2 GB at half. |

**`ring`**

| Setting | Default | What it does |
|---|---|---|
| `ring.max_frames` | `12` | Annular eclipse: the sharpest this many frames are stacked into the ring of fire. |
| `ring.max_motion_px` | `1.0` | ...all taken while the Moon moves at most this far across the Sun (full-resolution pixels), so its edge stays sharp. |
| `ring.bead_frames` | `6` | Frames shown around each internal contact (Baily's beads) in beads_C2/beads_C3. |
| `ring.enhanced_strength` | `1.0` | Ring_enhanced: how strongly sunspots and faculae are brought out (limb darkening is divided out). Usually 0 to 3. |
| `ring.colour` | `null` | Colour of the Sun in the ring pictures; empty = the composite's colour. Choices: `null`, `"orange"`, `"yellow"`, `"white"`. |

**`lunar`**

| Setting | Default | What it does |
|---|---|---|
| `lunar.bracket_gap_s` | `30.0` | Lunar eclipse: frames taken closer together than this (seconds) are one moment, merged into one HDR picture. |
| `lunar.max_bracket_s` | `120.0` | ...and one moment spans at most this many seconds (the shadow moves). |
| `lunar.shadow_level` | `0.18` | Display brightness of the deepest shadow, with the sunlit part at 1: higher shows more of the umbra, lower keeps the contrast. Usually 0.02 to 0.6. |
| `lunar.saturation` | `1.25` | Natural look: colour saturation (1 = as merged, white-balanced on the sunlit Moon). Usually 0 to 3. |
| `lunar.enhanced_saturation` | `1.6` | Enhanced look: colour saturation, to bring out the umbra's red. Usually 0 to 3. |
| `lunar.enhanced_detail` | `0.6` | Enhanced look: how strongly fine detail (craters, maria) is brought out. Usually 0 to 2. |
| `lunar.partial_coverage` | `0.7` | The partial-phase picture is the moment with the umbra over about this fraction of the Moon. Usually 0 to 1. |

**`composite`**

| Setting | Default | What it does |
|---|---|---|
| `composite.phases` | `10` | Number of partial phases in the composites (half before totality, half after). Usually 2 to 40 phases. |
| `composite.layouts` | `["sky", "arc"]` | Sky: suns along the Sun's track across the sky. arc: suns in an arc around totality. Choices: `["sky", "arc"]`, `["sky"]`, `["arc"]`. |
| `composite.orientation` | `"zenith"` | Zenith: as seen, zenith up. north: celestial north up. camera: as the camera was turned. Choices: `"zenith"`, `"north"`, `"camera"`. |
| `composite.lunar_brightness` | `"each"` | Lunar eclipse: each phase shown as its own HDR picture (each), or all on one brightness scale so the Moon darkens as it did (true). Choices: `"each"`, `"true"`. |
| `composite.lunar_shadow` | `"outline"` | Lunar eclipse: one more composite with each Moon where it was against the centre of Earth's shadow, north up and on one brightness scale, so the dark parts draw the umbra's outline; with the umbra drawn as a circle (outline), without it (plain), or not made (off). Choices: `"outline"`, `"plain"`, `"off"`. |
| `composite.centre` | `"auto"` | Auto: the HDR corona (total eclipse), the ring of fire (annular), the greatest-eclipse phase (partial only) or mid-totality (lunar) in the centre. none: leave it out. Choices: `"auto"`, `"none"`. |
| `composite.colour` | `"orange"` | Colour of the Sun's disc in the partial phases. Choices: `"orange"`, `"yellow"`, `"white"`. |
| `composite.disk_radius_px` | `200` | The Sun's radius in the composites, pixels. Usually 40 to 600 px. |
| `composite.spacing` | `1.25` | Sky layout: distance between neighbouring suns, in Sun diameters. Usually 1 to 3 Sun diameters. |
| `composite.corona_clearance` | `2.4` | Free space kept for the corona, in Sun radii from its centre. Usually 1 to 6 Sun radii. |
| `composite.arc_radius` | `4.3` | Arc layout: distance of the suns from the centre, in Sun radii. Usually 2 to 10 Sun radii. Only when `composite.layouts` has `"arc"`. |
| `composite.labels` | `true` | Print the local time under each sun. |
| `composite.stack_window_s` | `30` | Frames within this many seconds of each chosen time are stacked. |
| `composite.max_frames` | `10` | ...at most this many. |
| `composite.faint_window_s` | `90` | The same window for faint frames (thin cloud, short exposures), used when max_frames would leave a noisy picture. |
| `composite.faint_max_frames` | `60` | ...and their largest number. As many are taken as bring the noise to 1 % of the Sun's brightness. |
| `composite.sample_points` | `[0.12, 0.9]` | First and last phase as a fraction of the way from first contact to totality (and back). |
| `composite.camera_utc_offset_hours` | `null` | Camera clock's UTC offset; only needed when there are no totality frames to set the clock. |
| `composite.jpeg_quality` | `95` | JPEG quality (1-100). Usually 1 to 100. |
| `composite.workers` | `0` | Parallel processes for the composite stage; 0 = as many as the processor and the free memory allow, leaving some of both. |

**`timelapse`**

| Setting | Default | What it does |
|---|---|---|
| `timelapse.versions` | `["stepping", "smooth", "realtime"]` | Stepping: photographs only, gaps between bursts cut out. smooth: even clock, gaps rendered (and marked). realtime: the whole solar eclipse from first to last contact in one MP4, totality in real time, interpolated frames marked. Choices: `["stepping", "smooth", "realtime"]`, `["realtime"]`, `["stepping", "smooth"]`, `["stepping"]`, `["smooth"]`. |
| `timelapse.width` | `1920` | Video width, pixels. Usually 640 to 3840 px. |
| `timelapse.height` | `1080` | Video height, pixels. Usually 360 to 2160 px. |
| `timelapse.fps` | `24` | Video frames per second. Usually 10 to 60 frames/s. |
| `timelapse.partial_seconds` | `24` | Smooth version: video seconds for the partial phases (both sides together). Usually 2 to 120 s. Only when `timelapse.versions` has `"smooth"`. |
| `timelapse.totality_seconds` | `12` | Video seconds from shortly before second contact to shortly after third (totality, or the ring of fire). Usually 2 to 60 s. |
| `timelapse.totality_pad_s` | `20` | Annular eclipse: the ring's section starts and ends this many seconds of eclipse outside annularity. A total eclipse's section starts and ends with its photographs. |
| `timelapse.realtime_partial_speed` | `60` | Realtime version: the partial phases run this many times faster than they happened. 1 shows the whole eclipse in real time (over two hours). Usually 1 to 300. Only when `timelapse.versions` has `"realtime"`. |
| `timelapse.realtime_pad_s` | `60` | Realtime version: real time starts this many seconds before second contact and ends as long after third. Only when `timelapse.versions` has `"realtime"`. |
| `timelapse.step_hold_frames` | `3` | Stepping version: video frames each short stack is shown. Usually 1 to 30 frames. Only when `timelapse.versions` has `"stepping"`. |
| `timelapse.step_dissolve_frames` | `3` | Stepping version: video frames dissolving into the next stack (0 = hard cut). Usually 0 to 30 frames. Only when `timelapse.versions` has `"stepping"`. |
| `timelapse.frames_per_step` | `6` | How finely a burst of partial-phase photographs is cut into short stacks: a stack has at least half this many (more: less noise, fewer steps). In an annular eclipse, the most ring-of-fire frames in one stack. |
| `timelapse.max_frames_per_step` | `25` | A short stack uses all the photographs taken during its step, up to this many. Fewer runs faster and is noisier. |
| `timelapse.centre_stack_s` | `4.0` | Annular eclipse: ring-of-fire and contact frames taken within this many seconds are stacked together (the ring changes quickly near the contacts). |
| `timelapse.lunar_model` | `true` | Lunar eclipse, smooth version: between the photographs, draw Earth's shadow where it was at each instant, from a model of the shadow fitted to the photographs (the frames are marked as rendered). Off: each photo is held and dissolves into the next. Only when `timelapse.versions` has `"smooth"`. |
| `timelapse.lunar_photo_hold` | `0.15` | Lunar eclipse, smooth version with the shadow model: each photograph is shown for this fraction of the time to its neighbours on either side, then the model's frames take over. Usually 0 to 1. Only when `timelapse.versions` has `"smooth"`; and `timelapse.lunar_model` is `true`. |
| `timelapse.lunar_dissolve` | `0.25` | Lunar eclipse, smooth version: each photo is held and dissolves into the next over this fraction of the time between them (1 = a continuous cross-fade). Usually 0 to 1. Only when `timelapse.versions` has `"smooth"`. |
| `timelapse.max_steps_per_burst` | `4` | A burst of partial-phase frames gives at most this many stacks, unless they would last longer than timelapse.max_step_s. |
| `timelapse.max_step_s` | `30` | The longest time, in seconds, that a short stack of the partial phases covers. A longer burst, such as photographs taken at a steady pace, is cut into as many stacks as it takes. More: fewer steps and a faster run, but the Moon's edge blurs. |
| `timelapse.burst_gap_s` | `30` | Frames further apart than this many seconds start a new burst. |
| `timelapse.sun_radius` | `0.18` | The Sun's radius as a fraction of the video's height. Usually 0.05 to 0.45. |
| `timelapse.corona_fade` | `"auto"` | Auto: the corona fades out where its data ends in each direction. Or a circle, [from, to] in Sun radii, e.g. [2.3, 2.9]. |
| `timelapse.orientation` | `"zenith-fixed"` | Zenith-fixed: zenith up at mid-eclipse, held (sunspots don't turn). zenith: turning with the sky. north: celestial north up. camera: as shot. Choices: `"zenith-fixed"`, `"zenith"`, `"north"`, `"camera"`. |
| `timelapse.colour` | `null` | Colour of the Sun's disc in the partial phases; empty = the composite's colour. Choices: `null`, `"orange"`, `"yellow"`, `"white"`. |
| `timelapse.overlay` | `"time+phase"` | Text on the video: local time and phase, time only, or none. Choices: `"time+phase"`, `"time"`, `"none"`. |
| `timelapse.mp4` | `true` | Write MP4 (H.264) videos. |
| `timelapse.gif` | `true` | Write animated GIFs. |
| `timelapse.gif_width` | `640` | GIF width, pixels. Usually 160 to 1280 px. Only when `timelapse.gif` is `true`. |
| `timelapse.gif_fps` | `12` | GIF frames per second. Usually 2 to 30 frames/s. Only when `timelapse.gif` is `true`. |
| `timelapse.frame_images` | `false` | Also save every video frame as PNG (many files). |
| `timelapse.workers` | `0` | Parallel processes for the timelapse stage; 0 = as many as the processor and the free memory allow, leaving some of both. |
<!-- settings: end -->

## Limits

- **The real-time video** needs your site, and for a total eclipse the HDR corona; without them it is left out, with a warning.
  Nearly every frame between contacts is a drawing made from your photographs, not a photograph, so the video says so on
  each one [[27](#ref-eclipseproc-realtime)].
- **The camera clock** is found from the eclipse itself, but a lunar eclipse's is checked only to within
  a minute, against a solar eclipse's few seconds [[28](#ref-eclipseproc-lunar_check-3), [29](#ref-eclipseproc-composite_check-2)].
- **Mirroring** on a central total or annular eclipse can't be told from the photographs: the gear
  setup's **Mirrored** box decides [[16](#ref-eclipseproc-mirror_check)].

## References

1. <a id="ref-eclipseproc-gearcheck-2"></a>Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/gearcheck.py). Test: [`eclipseproc/tests/gear_check.py, old camera settings ignored`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/gear_check.py#L184).
2. <a id="ref-eclipseproc-cli"></a>Code: [`eclipseproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/cli.py#L1-L31). Test: [`eclipseproc/tests/calibration_check.py, the run folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/calibration_check.py#L228).
3. <a id="ref-eclipseproc-sessions-find_sessions-2"></a>Code: [`eclipseproc/sessions.py, find_sessions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L88), [`solar_session`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L251) and [`lunar_session`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L128).
4. <a id="ref-eclipseproc-solar_date_check"></a>Test: [`eclipseproc/tests/solar_date_check.py, sessions found by date`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/solar_date_check.py#L172-L173).
5. <a id="ref-eclipseproc-lunar_check-2"></a>Test: [`eclipseproc/tests/lunar_check.py, one lunar session among other nights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L162).
6. <a id="ref-eclipseproc-inventory-set_aside_other_days-2"></a>Code: [`eclipseproc/inventory.py, set_aside_other_days`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L203). Test: [`eclipseproc/tests/mixed_dates_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/mixed_dates_check.py).
7. <a id="ref-eclipseproc-formats"></a>Code: [`eclipseproc/inventory.py, discover`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L91), [`eclipseproc/sessions.py, _frame_exts`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L67) and [`eclipseproc/frames.py, process_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/frames.py#L302). Test: [`eclipseproc/tests/formats_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/formats_check.py).
8. <a id="ref-eclipseproc-cli-2"></a>Code: [`eclipseproc/cli.py, list and --only`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/cli.py#L74).
9. <a id="ref-eclipseproc-inventory"></a>Code: [`eclipseproc/inventory.py, eclipse_type`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L288).
10. <a id="ref-eclipseproc-annular_check-2"></a>Test: [`eclipseproc/tests/annular_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/annular_check.py).
11. <a id="ref-eclipseproc-composite"></a>Code: [`eclipseproc/composite.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L1-L23).
12. <a id="ref-eclipseproc-site-session_site"></a>Code: [`eclipseproc/site.py, session_site`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/site.py#L84).
13. <a id="ref-eclipseproc-site_gps_check"></a>Test: [`eclipseproc/tests/site_gps_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/site_gps_check.py) and [`site_saved_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/site_saved_check.py).
14. <a id="ref-eclipseproc-gearcheck-3"></a>Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/gearcheck.py) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gearframes.py).
15. <a id="ref-eclipseproc-gear_check-2"></a>Test: [`eclipseproc/tests/gear_check.py, a pause after sorting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/gear_check.py#L132-L146).
16. <a id="ref-eclipseproc-mirror_check"></a>Test: [`eclipseproc/tests/mirror_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/mirror_check.py).
17. <a id="ref-eclipseproc-frame_focal_check-2"></a>Test: [`eclipseproc/tests/frame_focal_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/frame_focal_check.py).
18. <a id="ref-eclipseproc-inventory-load_overrides"></a>Code: [`eclipseproc/inventory.py, load_overrides`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L394). Test: [`eclipseproc/tests/synthetic_check.py, a hand override`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/synthetic_check.py#L193).
19. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
20. <a id="ref-astrocore-colourprofile"></a>Code: [`astrocore/colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/astrocore/colourprofile.py#L48), with the profiles made by [`dev/make_srgb_icc.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/dev/make_srgb_icc.py#L81) from the sRGB standard (IEC 61966-2-1). Test: [`astrocore/tests/test_colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/tests/test_colourprofile.py#L27).
21. <a id="ref-eclipseproc-calibration_check-2"></a>Test: [`eclipseproc/tests/calibration_check.py, a re-run in a new folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/calibration_check.py#L249).
22. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
23. <a id="ref-eclipseproc-config"></a>Code: [`eclipseproc/config.py, the settings' help`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/config.py#L202).
24. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
25. <a id="ref-eclipseproc-workers-count"></a>Code: [`eclipseproc/workers.py, count`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/workers.py#L32) and [`BYTES_PER_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/workers.py#L15). Test: [`eclipseproc/tests/workers_check.py, check_counts`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/workers_check.py#L56).
26. <a id="ref-eclipseproc-workers_check"></a>Code: [`eclipseproc/render.py, earthshine_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L771), the only step that shares one stack's frames among workers. Test: [`eclipseproc/tests/workers_check.py, check_earthshine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/workers_check.py#L129).
27. <a id="ref-eclipseproc-realtime"></a>Code: [`eclipseproc/realtime.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py). Test: [`eclipseproc/tests/realtime_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py).
28. <a id="ref-eclipseproc-lunar_check-3"></a>Test: [`eclipseproc/tests/lunar_check.py, the clock`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L209).
29. <a id="ref-eclipseproc-composite_check-2"></a>Test: [`eclipseproc/tests/composite_check.py, the clock`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/composite_check.py#L176).
