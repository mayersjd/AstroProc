# Deep-sky processing (deepskyproc)

Deep-sky processing turns a library of nebula, galaxy and star-cluster photos into finished pictures.
It finds every target in your photo library, splits its frames into nights, sorts and grades them,
picks calibration frames, and stacks each night. Then it combines all the nights of a target into one
image and finishes it: crop, gradient removal, colour calibration, noise reduction and stretched
pictures. It also keeps the linear files, for your own processing in Siril, PixInsight or GraXpert.
It is for anyone who photographs the deep sky with a camera on a lens or a telescope.

How each step works, with its sources and the tests that check it, is in
[How deep-sky processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put each target's frames in a folder named after it,** starting with a catalogue designation, such
  as `M42 - Great Orion Nebula` or `NGC 7000`, anywhere in your photo library.
  [Library folders](../docs/LIBRARY.md#deep-sky-objects) gives the rules, and where darks, flats and
  bias frames go. A zip file with that name works too
  ([Photos in zip files](../docs/LIBRARY.md#photos-in-zip-files)).
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope or lens, and any
  reducer or Barlow lens, as a setup. Deep-sky processing takes the pixel size and the focal length
  from there [[1](#ref-deepskyproc-gearcheck)].
- **For photometric colour and a sky chart,** install [ASTAP](https://www.hnsky.org/astap.htm) with a
  star database. Without it, colour comes from the stars' average (see [Colour](#colour)).

## Quick start

**In AstroProc:** pick **Deep-sky processing** on the left. The first time, the **Run** tab asks where your photos are, how you want to
finish the picture, and whether to check the frames first: answer **Yes** to that one, and press **Start**. Later, or after
**Show all options**, keep **All stages** and **Pause at the review points** on, and press **Run now**.

The run pauses after sorting the frames and again after stacking,
so that you can check them (see [Review points](#review-points)); press **Continue** each time.

**From the command line**, in the `_tools/deepskyproc` folder:

| System | First the sorting, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m deepskyproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m deepskyproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each target has a folder under `_processed` with one folder per night and one
for all nights together, such as
`_processed/M42 - Great Orion Nebula/combined_processed-<date and time>_v<version>/telescope/finished/natural.jpg`
[[2](#ref-deepskyproc-cli)].

## What it reads

- **Raw files** from any DSLR or mirrorless camera that LibRaw reads: Canon CR2 and CR3, Nikon NEF,
  Sony ARW, Fujifilm RAF, Olympus ORF, Panasonic RW2, Pentax PEF and DNG [[3](#ref-astrocore-readers-2)]. Fujifilm's X-Trans
  frames are binned 3 × 3 into an ordinary colour pattern, so their results are two thirds the size
  [[4](#ref-deepskyproc-unit_check)].
- **FITS frames** from astronomy cameras (NINA, SharpCap, ASIAIR, APT). The colour pattern, exposure,
  time, gain, camera and focal length come from the header. `IMAGETYP` says which frames are darks,
  flats or bias when no folder name does [[3](#ref-astrocore-readers-2), [5](#ref-deepskyproc-inputs_check)].
- **XISF frames** (`.xisf`), as PixInsight and N.I.N.A. save them, read like FITS frames: from their FITS
  keywords, and from the XISF properties where a keyword is missing. lz4- and zstd-compressed files
  aren't read; save them uncompressed or with zlib.
- **JPEG, TIFF and PNG photos** in a target folder that holds no raw files, as from a phone, turned back
  into linear light [[3](#ref-astrocore-readers-2), [6](#ref-deepskyproc-inputs_check-2)].
- **Videos** (SER, AVI, MP4) in a target folder, averaged into frames of `video.seconds_per_frame`
  (10 s) and then processed like FITS frames [[7](#ref-astrocore-readers-extract_video), [8](#ref-deepskyproc-inputs_check-3)].

FITS, XISF, JPEG and video frames carry no camera colour matrix, so their colour comes from the stars
[[9](#ref-deepskyproc-inputs_check-4)].

## Targets and nights

- **Targets** are folders whose names start with a catalogue designation: M (or Messier), NGC, IC, Sh2 (or
  Sharpless), C (or Caldwell), B (or Barnard), LDN, LBN, vdB, Mel (or Melotte), Cr (or Collinder), Abell, Arp, UGC or PGC. Planet, Moon, Sun, comet and eclipse folders
  are left alone [[10](#ref-astrocore-sessions-is_target_name)].
- **Other folder names:** add them to `general.target_include`, or set `general.target_mode` to `any`
  to make every top-level folder with raw files a target [[10](#ref-astrocore-sessions-is_target_name), [11](#ref-deepskyproc-unit_check-2)].
- **Your own processing is never read:** folders with "manual", "process", "edit", "export", "final" or
  "backup" in their name, and `Temp`, are skipped (`general.skip_folders`). If two target folders
  share a name, the one nearest the top of the library is used, and the log says which was left out
  [[10](#ref-astrocore-sessions-is_target_name), [12](#ref-deepskyproc-unit_check-3)].
- **Nights** come from each frame's time, whatever folders the frames are in. A frame taken before noon
  belongs to the night that began the evening before [[13](#ref-astrocore-frames-night_of)].
- **Small sets:** a target with fewer than 5 frames a night is still processed, even from one frame
  (`general.small_sets`) [[14](#ref-astrocore-sessions)].

To process only some targets or nights, `deepskyproc list --root DIR` shows what a run would process,
and `--only "M42 - Great Orion Nebula/2025-01-03"` (repeatable) picks exactly those. A target with only
some of its nights named is combined from those nights alone [[15](#ref-deepskyproc-synthetic_check-28)]. In AstroProc, **Choose…** next
to the folder does the same with tick boxes.

## What it does

A run has five **stages**:

1. **Inventory** sorts every frame into lights, darks, flats and bias by its folder name or its own
   content, grades the lights, rejects the poor ones, and plans each light group's calibration
   [[16](#ref-deepskyproc-cli-2)]. A file that can't be read, such as an empty file or a copy cut short, is left out, and
   the warning names it and why.
2. **Calibrate** builds the master bias, dark and flat frames [[16](#ref-deepskyproc-cli-2)]. It also maps the bad pixels: hot and
   cold pixels and dead rows and columns, from the dark and the flat. Each camera's map is kept, so a
   night with no darks still has them repaired; `calibration/calibration.json` says which map each
   light group used.
3. **Stack** aligns and stacks each light group of each night [[16](#ref-deepskyproc-cli-2)].
4. **Integrate** combines all nights of a target, per optics. Mixing exposure lengths gives a
   high-dynamic-range result [[16](#ref-deepskyproc-cli-2)].
5. **Finish** crops, removes the gradient, calibrates the colour, reduces the noise and makes the
   stretched pictures [[16](#ref-deepskyproc-cli-2)].

## Review points

With **Pause at the review points** on, the run stops twice.

**After the inventory**, in each night's folder:

- `details/contact_sheets/` shows every frame with its time, exposure, star size and star count, and the
  rejected frames with the reason in red.
- Groups with fewer than `stack.min_frames` frames, test exposures mostly, aren't stacked. One line in the
  log names them; the warnings about darks and flats are for the groups that count.
- In `details/manifest.csv`, change a frame's `cls` column to `light`, `reject`, `skip`, `bias`, `dark` or
  `flat` to correct it.
- In `details/calibration_plan.csv`, change a light group's `bias`, `dark` or `flat` to another set's id (from
  `calibration_sets.json` or the `flat_alternatives` column), or to `none`.

Hand edits in both files survive later inventories [[17](#ref-astrocore-inventory-load_overrides)].

**After stacking**, look at each `stacks/<group>/details/preview.jpg`. To leave a stack out of the combined
image, set `use` to `no` in `stacks/details/stacks.csv` [[18](#ref-astrocore-stack-load_use_flags)].

Then press **Continue**, or run the command the pause printed.

## Your gear

Each night's light groups are matched to a gear setup. With `--gear-setup` left on `auto`, the match is,
in order [[19](#ref-deepskyproc-gearcheck-prepare)]:

- the setup you assigned to the folder in the Gear tab;
- a lens setup whose focal length agrees with the EXIF one;
- a telescope setup whose focal length, with or without its reducer or Barlow lens, agrees with a FITS
  header's `FOCALLEN`;
- for frames with no focal length (a DSLR on a telescope), the camera's locked setup, or its only
  telescope setup;
- with several setups and none locked, the one whose image scale best fits the stack's plate solve,
  within 35 %. The stack's `report.json` then names it, as it does a setup known before.

The gear is checked, and the run **pauses** even without review points when it disagrees [[20](#ref-deepskyproc-gear_check)]:

- **After the inventory:** a different camera; a lens focal length that isn't the setup's; a FITS focal
  length that fits no setup; frames no setup matches.
- **After stacking**, with ASTAP: each stack is plate-solved and its image scale compared with the
  setup's. More than 10 % off pauses, with the focal length the measurement points to, such as "about
  1250 mm" [[21](#ref-deepskyproc-gearcheck-scale_check)].

At a gear pause, fix the setup in the Gear tab and run again, or continue with the command it prints,
which ends in `--gear-confirmed` [[20](#ref-deepskyproc-gear_check)]. Each frame's own focal length, from how much its stars
had to be scaled, goes in `stacks/details/focal_lengths.csv`; a change of more than 1 % over the night gives a
warning [[22](#ref-deepskyproc-gearcheck-frame_focal)].

With no gear setups at all, the focal length comes from EXIF and the pixel size from the built-in
camera list, and nothing pauses [[23](#ref-deepskyproc-gear_check-2)].

## What it makes

The files of each result are in three folders: `finished/`, the pictures to keep and share; `linear/`, the
stacks before any stretch, to finish in another program; and `details/`, for checking how it went:
previews, charts, calibration, reports and the lists you can edit [[24](#ref-astrocore-layout)].

Each night's folder, `_processed/<target>/<date>_processed-<date and time>_v<version>/`, holds [[2](#ref-deepskyproc-cli)]:

| File | What it is |
|---|---|
| `details/manifest.csv` | One row per frame: its measurements, class, grade and notes. You can edit it. |
| `details/calibration_plan.csv` | Each light group's bias, dark and flat. You can edit it. |
| `details/contact_sheets/` | Thumbnails of every frame, by class, and `tiles.json`: where each frame is on its sheet (AstroProc shows why a frame was rejected on hover) |
| `details/session_health.md` | What happened during the night, as a timeline, and how often to refocus (star size against time and temperature, charted in `session_health_focus.png`) |
| `details/capture_advice.md` | What to change next time: sub length, dithering, sampling |
| `stacks/<group>/details/linear/stack_float32.tif`, `linear/stack.fits` | Each light group's linear stack. With a plate solve, `stack.fits` (and stack.xisf) carry its sky coordinates, so Siril, PixInsight or GraXpert open it placed on the sky |
| `stacks/<group>/details/preview.jpg` | A first look at the stack |
| `stacks/<group>/details/sky_cells.npz`, `details/flat_edges.json` | Some frames' skies in coarse cells, and the light that the flat left along the edges according to them. Combining the nights uses both |
| `stacks/<group>/details/flatness.png`, `details/flatness_corners.jpg` | How evenly sharp the stars are across the field, with tilt or field curvature named, and the corners, edges and centre at full size |
| `stacks/details/stacks.csv` | One row per stack; set `use` to `no` to leave one out |

The combined folder, `_processed/<target>/combined_processed-<date and time>_v<version>/<optics>/`,
holds [[2](#ref-deepskyproc-cli)]:

| File | What it is |
|---|---|
| `linear/combined_float32.tif`, `linear/combined.fits` | All nights combined, linear and untouched: start here to finish it all by hand (*Finishing it yourself*, below). With the reference stack plate-solved, `combined.fits` (and `combined.xisf`) carry its sky coordinates |
| `details/contribution.jpg` | Which night's stack dominates where |
| `finished/natural.jpg`, `finished/hdr.jpg`, `finished/enhanced.jpg` | The finished pictures, and 16-bit TIFF copies. Each carries its processing history as XMP: deepskyproc's version, the look, the finish options and the night stacks behind it, by name only; and an sRGB colour profile [[25](#ref-iec61966)], so other programs show its colours as meant [[26](#ref-astrocore-colourprofile)] |
| `linear/linear_calibrated_float32.tif`, `.fits` | Cropped, gradient removed, colour calibrated and noise reduced, still linear |
| `linear/linear_prepared.fits` | The same before the noise reduction, linear |
| `details/finish/adjust.npz` | A half-size copy of the picture from before the stretch, so that its look can be changed at once. It can be deleted: the next finish makes it again. `finish.adjustable` on `false` leaves it out |
| `details/finish/adjust_lines.npz` | Behind a dual-band filter: the same for the picture of its two lines, `hoo.jpg` |
| `linear/h_alpha.fits`, `linear/oiii.fits`, `finished/hoo.jpg` | Behind a dual-band filter: its two lines apart, and a picture of them (*Dual-band filters*, below) |
| `details/finish/chart.jpg` | With a plate solve: a sky grid and what is in the field: NGC, IC and Messier objects, named stars, the Sharpless, Barnard, Lynds and Abell nebulae, and, for a picture from one night, the asteroids and comets that were passing |
| `details/finish/colour_calibration.jpg` | With photometric colour: each matched star's measured against expected colour |
| `details/finish/diagnosis.md`, `.json` | Why the natural picture looks the way it does: a clipped black point, a gradient or banding left, a colour cast in the sky, bloated or soft stars, each with how strong it is and the `finish` setting to change, to what. It changes nothing in the picture; see [How it works](HOW-IT-WORKS.md#why-the-picture-looks-like-this) |

The stack and combined previews are only a first look; the pictures in `finished/` are the result.

**A target taken through more than one optics,** such as a short lens and a telescope, gives one combined
folder per optics. The setting `integrate.across_optics` can also bring them together, in a folder of its own,
`all_optics`, which finish takes like any other:

| Setting | What it makes | When to use it |
|---|---|---|
| `"off"` (the default) | One result per optics, as always | When the fields are separate pictures |
| `"align"` | Only `all_optics/details/report.json`: where each field sits on the widest one, and how bright it is | To check that the fields line up, before choosing |
| `"one_scale"` | One picture at the widest field's image scale, with every field's sky in it | When the fields overlap and the wide view is the picture: the narrow field's depth lowers the noise where it covers |
| `"inset"` | The widest field, with the narrower ones blended in where they cover it | A wide view with a close-up of its main object inside it. With `integrate.inset_scale = "finest"`, at the close-up's image scale, so its detail is kept |

The picture made is matched in brightness and background to the widest field, and each field fades in from
its edge, so no step shows where one ends [[27](#ref-deepskyproc-across-combine)].

`integrate.inset_scale = "finest"` makes far more pixels: they grow with the square of the ratio between the
image scales, so a 200 mm lens with a 900 mm telescope on the same camera means about 20 times as many. When
that wouldn't fit in memory, the inset is made at the widest field's scale, and the log says so.

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are
never overwritten [[28](#ref-deepskyproc-synthetic_check-29)]. A run that starts at a later stage (`--from stack`) reuses the earlier
stages, including your hand edits. `--overwrite` writes into the newest folder instead.

## Finishing it yourself

Every run keeps its picture linear too, which means not stretched: the values are still in proportion to the light. Programs such as Siril, PixInsight and
GIMP open these files. In AstroProc, choose the run in the **Results** tab and press **Finish it yourself…**: it lists them and shows each in
its folder. To start from nothing but the stack, take the untouched one [[29](#ref-astrocore-linearfiles)].

<!-- linear files: start -->
| Picture | File in the run's folder | What has been done to it | What is left |
|---|---|---|---|
| All nights together (untouched) | `*/linear/combined.fits`, `*/linear/combined_float32.tif`, `*/linear/combined.xisf` | Calibrated, lined up and stacked, each stack brought to the same brightness and gradient | Cropping, removing the gradient, colour calibration, noise reduction and the stretch |
| Ready for noise reduction | `*/linear/linear_prepared.fits` | Cropped, banding and colour fringes corrected where there were any, the gradient removed and the colour calibrated | Noise reduction, the colour in the middles of overexposed stars, and the stretch |
| Ready to stretch | `*/linear/linear_calibrated.fits`, `*/linear/linear_calibrated_float32.tif` | As the one before, with the noise reduced, colour blotches in the empty sky evened out and the middles of overexposed stars made grey | The stretch |
| One night (untouched) | `stacks/*/linear/stack.fits`, `stacks/*/linear/stack_float32.tif`, `stacks/*/linear/stack.xisf` | Calibrated, lined up and stacked: one night, camera and exposure time | Cropping, removing the gradient, colour calibration, noise reduction and the stretch |
<!-- linear files: end -->

**To skip the finish,** run with `--no-finish`: the run ends with the nights stacked together, and no finished pictures are made. `run --from finish` finishes
it later, in the same folder and with the same pictures as a run in one go [[30](#ref-astrocore-no-finish)].

`linear_prepared.fits` saves you the crop, the gradient and the colours [[31](#ref-deepskyproc-linear)]; `finish.linear_prepared` on `false` leaves it out. The first file of a line is the one to
take when there is a plate solve: it carries the sky coordinates. AstroProc's **Finish** tab is the third way: it changes the finished
picture's look with sliders.

## Choosing how the pictures look

These settings change only the finish, so trying one takes about a minute per target, with nothing
stacked again. Each try goes into a new folder. In AstroProc they are lists in the **Settings** tab; on
the command line use `--set`, as in `--set finish.stretch=gentle` [[32](#ref-astrocore-finish-stretch_presets)]:

| To change | Setting | Choices |
|---|---|---|
| How bright the sky and faint parts are | `finish.stretch` | `gentle` (darker, quieter sky, for short total exposures), `normal`, `strong` (more faint nebulosity) |
| How much noise is smoothed | `finish.noise_reduction` | `off`, `light`, `normal`, `strong` |
| Colour strength of nebula and sky | `finish.saturation` | 1 as calibrated, 1.25 by default, 1.5 vivid |
| Star colours | `finish.star_colour` | `true` (each star's temperature colour, pale as the eye sees it), `measured` (its camera colour), `white` |
| How bright cores are brought down in `hdr` and `enhanced` | `finish.hdr_method` | `log`, or `midtones` (more fine detail inside the core); `finish.hdr_strength` says how far |
| Smaller stars | `finish.star_reduction` | `off`, `light`, `strong`, or a number from 0 to 1 (0.5 is light, 1 strong) |
| The nebula and the stars stretched apart | `finish.apart` | `true` or `false`. When it is on, the settings above are about the nebula, and `finish.apart_stretch`, `finish.apart_brightness` and `finish.apart_colour` are about the stars |
| Which line has which colour in a narrowband picture | `finish.palette` | `own`, `SHO`, `HSO`, `OHS`, `HOO` or `dynamic` (*Narrowband colours*, below); `finish.palette_ha`, `finish.palette_oiii` and `finish.palette_sii` say how strong each line is |
| Colour blotches in the faint sky | `finish.sky_colour` | `compare` (keep what the nights agree on), `smooth`, `neutral`, `keep` |
| Which pictures | `finish.looks` | any of `natural`, `hdr`, `enhanced`, `eye` |

The three default pictures are `natural`, with a dark sky and stars in their true colour; `hdr`, with
bright cores compressed so they keep their structure; and `enhanced`, `hdr` with more local contrast and
colour. `eye` is `natural` with every star in its true colour, whatever `finish.star_colour` says
[[32](#ref-astrocore-finish-stretch_presets)].

**Presets:** a look you like can be kept under a name and used on other targets. `deepskyproc preset
--save "M42 soft" --run FOLDER` keeps the look options of the newest finished run under FOLDER (its
`report.json`): `stretch`, `noise_reduction`, `saturation`, the star colour and size, `sky_colour`, the
stretch details and `looks`. `--preset "M42 soft"` then applies them to a run or the `finish` stage;
give `--preset` more than once to combine presets, the later one winning. Every choice in the table
above is also a built-in preset: `stretch-gentle`, `noise-strong`, `stars-white` and so on. The order
is the defaults, then `--config`, then the presets, then `--set`, so a run with a preset is the same
run as one with its options typed out. `preset --export NAME --to FILE` writes one small file to pass on,
and `preset --import FILE` adds one, under another name with `--name`. A saved preset of the same name stays as it is unless
you add `--replace`. Presets are kept in `astro_presets.json` in the tools folder (or the
file that `ASTRO_PRESETS` or `--presets-file` names), shared with AstroProc, whose **Run** tab has a **Preset** field and a
**Finish presets** command.

**GraXpert:** if [GraXpert](https://github.com/Steffenhir/GraXpert) is installed, its background
extraction and noise reduction are used instead of the built-in ones (`finish.engine` on `auto`). Any
GraXpert failure falls back to the built-in methods, with a warning [[33](#ref-astrocore-finish-find_graxpert)].

## Colour

With ASTAP installed and an internet connection the first time a field is used, the picture is
plate-solved and its stars' colours are matched to the Gaia catalogue, so a blue cluster stays blue
[[34](#ref-astrocore-photocolour)]. Without it, the average star on dark sky is made white; a field of unusual stars uses the
balance the same camera and optics gave on other targets [[35](#ref-astrocore-finish-choose_balance-2)]. `finish.colour` on `photometric`
warns when the photometric colour can't be done; `matrix` always uses the stars' average.

**A light-pollution filter** changes colours in a way that no balance undoes. Put the filter in the gear setup
(AstroProc's **Gear** tab), and the camera's colour matrix is adjusted by the filter's light curve, so that star
colours come out closer to those without it [[36](#ref-astrocore-filtercolour)]. This happens only when the stars in the picture show that the
filter was in use, so an outdated setup seldom does harm; the log and `details/finish/report.json` (`colour`, `photometric`,
`filter`) say what was done and why. It works with photometric colour, for raw frames of a colour camera and a
filter of moderate strength with a known curve, such as Optolong's L-Pro or a CLS filter. Dual-band and UHC filters
leave too little starlight to do it safely. The setup is read at the finish: after adding a filter, run again from
**finish**. A nebula still looks different through the filter, because its light is. `finish.filter_colour` on `off`
turns this off.

## Dual-band filters

A dual-band filter, such as Optolong's L-eXtreme, lets through the light of glowing hydrogen (H-alpha, deep red) and of
doubly ionised oxygen (OIII, blue-green), and little else. Put it in the gear setup (AstroProc's **Gear** tab), and
the result gets three more files beside the usual ones [[37](#ref-astrocore-dualband)]:

- **`h_alpha.fits` and `oiii.fits`**, in `linear/`: each line by itself, linear, with the background removed, for editing elsewhere;
- **`hoo.jpg` and `hoo.tif`**, in `finished/`: a picture of the two, H-alpha in red and OIII in green and blue together, which is teal. The
  stars have the colours of the natural look. OIII is mostly much fainter than H-alpha, so it is strengthened until it
  shows beside it; `finish.dualband_oiii` sets by how much, and `report.json` (`dual_band`) says what was used.

With a filter for SII and OIII the files are `sii.fits`, `oiii.fits` and `soo.jpg`. The other pictures don't change. It
works on stacks you already have: add the filter to the setup and run again from **finish**. `finish.dualband` on `off`
leaves the three files out. It has been tried on synthetic stacks only.

## Mono cameras

A mono camera takes one filter at a time, and deepskyproc sorts the frames by filter: by the `FILTER` in their headers, as NINA, SharpCap
and ASIAIR write it, or else by the folder they are in (`Ha`, `OIII`, `Luminance`) [[38](#ref-astrocore-monofilter)]. Every filter is calibrated with its
own flats and stacked by itself. Then the filters are lined up and put together, into every picture that they allow
[[39](#ref-deepskyproc-channels)]:

| Folder | From | What it is |
|---|---|---|
| `<optics>+LRGB` | luminance, red, green, blue | Natural colour, with the luminance taking noise out of it. Without luminance it is `+RGB` |
| `<optics>+SHO` | SII, H-alpha, OIII | SII in red, H-alpha in green, OIII in blue |
| `<optics>+HOO` | H-alpha, OIII | H-alpha in red, OIII in green and blue together, which is teal |
| `<optics>+Ha`, `+L` and so on | that filter | The filter's own stack, finished in grey |

They stand side by side in the combined folder. In SHO and HOO the weaker lines are strengthened until their nebulosity shows, and the stars take
their natural colours from Gaia, or are white without a plate solve [[40](#ref-astrocore-dualband-balanced)].

- **Flats:** each filter needs flats of its own. A filter without any is stacked without flats, and the calibration plan says so. To use another
  filter's all the same, write that flat into `calibration_plan.csv` [[41](#ref-astrocore-mono-flats)].
- **Filters with other names** (`L-Pro`, `UV/IR cut`) are stacked by themselves and stay out of the colour pictures.
- **A colour camera behind a filter** isn't sorted by filter: its frames have a Bayer pattern.

It has been tried on synthetic nights and on one public set of raw frames.

## Narrowband colours

In a narrowband picture you choose which line has which colour: in a mono camera's SHO and HOO pictures, and in a dual-band filter's
`hoo.jpg`. The easiest way is AstroProc's **Finish** tab, which shows each change at once under *Narrowband colours*. The settings are:

- **`finish.palette`:** the lines that are red, green and blue, in that order, where S is SII, H is H-alpha and O is OIII: `SHO`, `HSO`, `OHS` or
  `HOO`. `own` leaves each picture as its name says. A palette that needs a line that a picture doesn't have leaves that picture as it is.
- **`dynamic`:** the mix differs from place to place, by how bright the lines are there. Green is H-alpha where H-alpha and OIII are both
  bright, and OIII elsewhere. Red is H-alpha, and with three lines SII where OIII is bright. Blue is OIII. It is after Ludovic Reymond's
  dynamic narrowband combinations on The Coldest Nights [[42](#ref-coldestnights-dynamic)].
- **`finish.palette_ha`, `finish.palette_oiii`, `finish.palette_sii`:** how strong each line is. 1 is as the finish balanced them, 0 leaves
  a line out.

The stars keep their own colours, whatever the mix [[43](#ref-astrocore-palettes)]. With another palette, the picture's file keeps its name: the HOO colours of an SHO
stack are in the `+SHO` folder.

## Mosaics

A target larger than one frame can be taken in **panels**: several pointings that overlap a little. Set `integrate.mosaic` to `on`, and
deepskyproc stacks each panel by itself and joins them into one picture, which is finished like any other. Without it, all frames of an
optics are stacked as one pointing, and when a night's frames point at several places, the log suggests the setting [[44](#ref-astrocore-inventory-mosaic_hint)].

- **Overlap:** let neighbouring panels share about 15 % of their side or more. Their stars there show where each panel goes and
  how bright it is.
- **Which frame is of which panel** comes from the place that the capture program wrote into the header (`RA` and `DEC`, or `OBJCTRA` and
  `OBJCTDEC`). Camera raws have none: put each panel's in a folder named `Panel 1`, `Panel 2` and so on [[45](#ref-astrocore-pointings)].
- **Each panel needs 5 frames or more**, like any stack (`stack.min_frames`), and can have its own nights.
- **ASTAP** isn't needed, but with it, panels are placed by their plate solves, and even those that share few stars find their place
  [[46](#ref-deepskyproc-panels-attitudes)].
- **A panel that can't be placed** is left out, with a warning. When fewer than two can, the picture shows the panel with the longest exposure.
- **Flats:** a flat that doesn't fit its panel makes the seam show. The log says when the stars of two panels disagree from one end of
  their overlap to the other [[47](#ref-deepskyproc-panels-along)].

The mosaic takes the usual place in the combined folder, `<optics>/`, with each panel's own picture in `<optics>/panels/`. `report.json`
gives the stars that each two panels share, how well they lie on each other, and the step in brightness that is left at each seam. When the whole
mosaic wouldn't fit in memory, it is made at half the size or less, with a warning. A mono camera's filters each become a mosaic,
and those are put together as above. [How it works](HOW-IT-WORKS.md#mosaics-off-by-default)

It has been tried on synthetic nights and on one public set of raw frames. To plan the panels, see
[astroplan](../astroplan/README.md).

## Reports about the night

After stacking, three reports are in the night's `details/`. They change no result [[48](#ref-astrocore-health)]:

- **Session health** tells the night as a timeline: cloud or haze, trailing, soft stars, a brightening
  sky, cooling optics, focus drift, gaps, and drift without dithering. It also says how often to refocus,
  or that the stars grew at one moment, after which the focus was worth a check. Stars that grew or dimmed
  only because the target sank are put down to the thicker air, not to the focus or cloud.
- **Capture advice** says which sub length would lift the sky well above the camera's read noise,
  whether and how far to dither, and whether the stars are under- or oversampled, or soft (focus, tracking,
  tilt). It also says how high the target stood, and when that night, or in which month, it stands higher.
  This needs your observing site (AstroProc's Site tab), the camera's clock set to the site's time zone, and
  a target folder named after a catalogued object, such as `M42`, or a plate-solved stack.
- **Optics history** adds one row per light group and night to
  `_processed/_calibration/optics_history.csv`, and flags a setup whose stars have grown, turned less
  round or become fewer since its earlier nights. AstroProc's Results tab draws it.

## Better data at the telescope

The tool repairs a lot, but these help most at capture [[49](#ref-berry2005)]:

- **Dither:** move the mount 10 to 30 px between exposures in a random direction, and at least 3 star
  widths. It turns the sensor's fixed pattern into noise that stacking averages away [[50](#ref-astrocore-advisor-dither_min_px)].
- **Expose the sky well above the read noise.** The capture advice measures this for each night and
  says which sub length would do [[48](#ref-astrocore-health)].
- **Darks:** 15 or more, at about the same temperature, with the optics covered light-tight. Library darks
  at another temperature work too, because each light's dark current is fitted [[51](#ref-astrocore-calibrate-fit_dark-2)].
- **A camera with amp glow** (a soft glow in a corner or along an edge of its darks) needs darks of the lights' own exposure, or of
  two other exposures, so that the glow can be told from the dark current [[52](#ref-astrocore-ampglow)].
- **Flats every session,** without moving the camera, focus or filter between the lights and the flats:
  dust moves, and a flat from another night leaves dust shadows [[49](#ref-berry2005)]. Shadows that only
  the old flat has are filled in (`calibrate.flat_dust`), but new dust in the lights needs a new flat.
- **Change the framing a little now and then,** by a few hundred pixels: it shows which faint light along an edge is
  nebula and which the flat left there, so that only the flat's is taken away (`integrate.flat_edges`)
  [[53](#ref-deepskyproc-flat_edges_check)].
- **Flats at about 45 % of the camera's range:** the inventory measures each flat set and, when it is
  too dark or too bright, warns with an exposure that would reach it (`inventory.flat_target_level`).

## Time and memory

Every frame is read three times while stacking. Each stacking worker needs memory in proportion to the
camera's pixel count [[54](#ref-astrocore-stack-stack_memory)].

By default each step uses as many workers as the processor and the free memory allow, and leaves some of
both: one processor thread in eight, and an eighth of the computer's memory. The workers run below normal
priority, so other programs come first [[55](#ref-astrocore-resources-use)]. `--workers` sets the number by hand. A stack
is the same for any number of workers [[56](#ref-astrocore-stack-split_frames)]. When even one worker wouldn't fit, each light group is
stacked in bands of rows, which gives the same result and takes longer; the log says so [[57](#ref-astrocore-test_stack_bands-test_deepsky_bands_equal_the_whole_frame)].

### Stacking on a graphics card

If the computer has a graphics card, the stack can be made on it. It is off until you turn it on: set `stack.graphics_card` to
`auto`.

This needs one more package, `wgpu`, in deepskyproc's own Python. Setup adds it. If it is missing all the same, or is another
version than AstroProc uses, the next run with `auto` adds it, which needs an internet connection that once
[[58](#ref-astrocore-gpucheck-provide)]. When that fails, or no card can be used, the run goes on with the processor, and a warning says why.

To try the card first, choose **Other** and **Graphics card** on the Run tab, and press **Run now**. Or, in the
`_tools/deepskyproc` folder, run:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m deepskyproc graphics` |
| macOS and Linux | `.venv/bin/python -m deepskyproc graphics` |

It looks for your card, checks its answer against the processor's and times it. With `--install` it adds the package first, if
it's missing.

Each stack then says in the log, and in its `report.json` under `engine`, whether the card or the processor made it, and why. The
processor still reads and calibrates every frame, so a fast card doesn't make a run many times faster. How much it saves depends on
the camera, the card and the disk: stack one night with each setting and compare
`seconds` in the two `report.json`.

- **The picture is the same but for the last digits.** In the tests the card's stack is within about a hundredth of the
  stack's noise of the processor's, where both keep the same frames, and in fewer than 5 of 10,000 pixels one of the two
  leaves out a frame that the other keeps [[59](#ref-astrocore-gpustack-tests)]. A finished picture can differ a little more, because the finish
  decides about specks and stars pixel by pixel.
- **What stays on the processor:** Bayer drizzle, a `stack.rejection` other than `sigma`, and a `stack.interpolation` other than
  `lanczos`. The stack is then made as before.
- **When the card can't finish,** because its memory is full or its driver stops, the processor makes that stack, and a warning
  says so [[59](#ref-astrocore-gpustack-tests)].
- **Which cards:** `wgpu` runs on Windows, Linux and macOS [[60](#ref-wgpu-py)]. The tests run on a driver without a card. Reports from
  Macs and AMD and Intel cards are welcome as [issues](https://github.com/mayersjd/AstroProc/issues).

## Other commands

- **`list`** shows what a run would process, for picking with `--only`.
- **`preset`** lists, shows, saves, deletes, exports and imports finish presets (see *Choosing how the
  pictures look*): `--list`, `--show NAME`, `--save NAME` (with `--run FOLDER` and/or `--option
  finish.KEY=VALUE`), `--delete NAME`, `--export NAME --to FILE`, `--import FILE` (with `--name` to rename it).
- **`adjust`** draws a finished picture's looks again with other settings, live. It is made for a window: it reads requests on
  stdin ([the interface](../astro-pipeline-interface.md#the-tools) has them).
- **`refinish --run FOLDER`** finishes an earlier run's pictures again in a new run folder, with the settings of that run and the changes
  that `--set` and `--preset` give [[61](#ref-astrocore-refinish)]. It takes the stack that the run was finished from, where `run --from finish`
  takes the target's newest. FOLDER is the run's folder, or one of its `finished` folders for that picture alone. **Save picture** in AstroProc's
  Finish tab uses it. It needs a run finished with AstroProc 2.0 or later.
- **`graphics`** looks for a graphics card that can stack, checks it and times it; `--install` adds what that needs (*Stacking on a
  graphics card*, above).
- **`inventory`**, **`calibrate`**, **`stack`**, **`integrate`** and **`finish`** run one stage. `inventory --no-folder-hints` sorts the
  frames by their pixels alone, whatever their folders are called, and `--no-sheets` leaves the contact sheets out.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root ROOT` | Photo library (target folders are found automatically) or one target folder |
| `--target TARGET` | Process only this target folder (repeatable) |
| `--night YYYY-MM-DD` | Process only this night, named by the date of its evening (repeatable) |
| `--only ID` | Process exactly this: a target folder name, or TARGET/YYYY-MM-DD for one of its nights; a target with only some nights named is combined from those alone (repeatable; see the list command) |
| `--out OUT` | Results folder for a single night (default <library>/_processed/<object>/<date>) |
| `--config CONFIG` | JSON settings file |
| `--workers WORKERS` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set stack.clip_sigma=2.5 (repeatable; the value is JSON, else text) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matching each light group's camera, lens and folder |
| `--gear-confirmed` | Carry on when the frames or the measured image scale disagree with the gear setup |
| `--preset NAME` | Apply a named finish preset (repeatable; a later one wins; see the preset command) |
| `--review` | Pause at the review points (after the inventory, after stacking) |
| `--from {inventory,calibrate,stack,integrate,finish}` | First stage to run (e.g. resume after a review) |
| `--no-finish` | Leave out the finish stage, to finish the picture yourself: the run ends with each target's nights stacked together, linear |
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
| `general.review_points` | `["inventory", "stack"]` | Where a review pauses: after sorting, after stacking |
| `general.output_dirname` | `"_processed"` | Shared output folder in the library (as planetproc/eclipseproc) |
| `general.combined_dirname` | `"combined"` | <library>\_processed\<object>\combined\<optics>\ (all nights together) |
| `general.target_match` | `["^(M\|Messier\|NGC\|IC\|Sh\\s?2-?\|Sharpless(\\s?2-)?\|C\|Caldwell\|B\|Barnard\|LDN\|LBN\|vdB\|Mel\|Melotte\|Cr\|Collinder\|Abell\|Arp\|UGC\|PGC)\\s?-?\\d+\\b"]` | Folder names that are targets (regular expressions, case-insensitive): a catalogue designation at the start, e.g. M42, NGC 7000, IC 434, Sh2-155. Only when `general.target_mode` is `"catalogue"`. |
| `general.target_mode` | `"catalogue"` | "catalogue": target folders are named by a catalogue designation (target_match); "any": every top-level library folder with raw files is a target. Choices: `"catalogue"`, `"any"`. |
| `general.target_include` | `[]` | Extra folder names to treat as targets, e.g. ["Night Sky"] |
| `general.target_exclude` | `["^C\\s?\\d{4}", "comet", "eclipse", "lunar", "moon", "jupiter", "saturn", "mars", "venus", "planet", "sun\\b"]` | Folder names that are never targets, even when they match (regular expressions, case-insensitive): comets, eclipses, the Moon, the planets and the Sun, which have tools of their own |
| `general.skip_folders` | `["manual", "process", "\\bedit", "export", "\\bfinal", "backup", "^te?mp$"]` | Folders never searched for targets (regular expressions): your own processing and exports, e.g. a DSS result in a "Manual Processing" folder |
| `general.calibration_dirs` | `["Cameras"]` | Calibration library folders under the library (Bias/Darks/Flats/Dark Flats) |
| `general.calibration_auto_dirs` | `true` | Top-level library folders named like Darks/Flats/Bias/Calibration are calibration libraries too |
| `general.min_session_files` | `5` | A night needs at least this many raw files |
| `general.small_sets` | `true` | A target with no night that big is still processed (stacked from even 1 frame) |
| `general.night_split_hour` | `12` | Camera-clock hour where one night ends and the next begins |
| `general.telescope_label` | `"telescope"` | Optics name for frames with no lens focal length in EXIF |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust "bias"/"dark"/"flat" in folder names |
| `inventory.bias_max_exposure` | `0.001` | Dark-looking frames this short (s) are bias |
| `inventory.min_stars` | `12` | A light frame shows at least this many stars ... |
| `inventory.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `inventory.flat_min_snr` | `5.0` | Starless frame with signal >= 5x its noise and ... |
| `inventory.flat_max_exposure` | `5.0` | ... exposure up to 5 s is a flat |
| `inventory.light_min_structure` | `15.0` | ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core) |
| `inventory.exposure_tolerance` | `0.15` | Exposures within +/-15% are stacked together |
| `inventory.contact_sheets` | `true` | Write contact sheets (a thumbnail of every frame with its class) for the review after the inventory |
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

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.graphics_card` | `"off"` | "auto": stack on the computer's graphics card when it can (other work, and the outlier methods other than "sigma", stay on the processor; the wgpu package that it needs is added when it's missing), or "off". Choices: `"off"`, `"auto"`. |
| `stack.bands` | `"auto"` | Stack in bands of rows so a large sensor fits in memory: "auto" (only when one worker wouldn't fit whole), or a number (1 = the whole frame at once) |
| `stack.min_frames` | `5` | Light groups with fewer frames are not stacked |
| `stack.max_stars` | `150` | Stars used for registration |
| `stack.match_tol_px` | `2.0` | Star match tolerance after alignment (full-res px) |
| `stack.min_matches` | `8` | Matched stars needed to accept a frame's alignment |
| `stack.clip_sigma` | `3.0` | Outlier rejection (satellites, planes, hot pixels, cosmic rays) |
| `stack.min_clip_frames` | `5` | Rejection only where at least this many frames cover a pixel |
| `stack.rejection` | `"sigma"` | How outliers are found: "sigma" (each frame against the mean and spread of the others), "winsorized" (against a centre and spread the outliers can't pull; 3 more passes over the frames), "esd" (each pixel's values tested one by one; the frames are read again for each band of rows, so best for smaller stacks), or "auto" (ESD up to 20 frames, Winsorized above). Choices: `"sigma"`, `"winsorized"`, `"esd"`, `"auto"`. |
| `stack.distortion` | `"auto"` | Lens distortion between framings: "auto" (stars line up to the corners after the camera was moved or turned; used only where the stars show it) or "off" (shift, rotation and scale only); for aligning frames and nights. Choices: `"auto"`, `"off"`. |
| `stack.interpolation` | `"lanczos"` | "lanczos", "cubic" or "linear" (resampling when aligning). Choices: `"lanczos"`, `"cubic"`, `"linear"`. |
| `stack.drizzle` | `"off"` | Bayer drizzle for undersampled fields (short lenses, big pixels): "off", or the stack's scale, 1.5 or 2 (x the sensor's pixels). Each raw sample keeps its own colour and lands where it falls on the finer grid; needs dithered frames. Choices: `"off"`, `1.5`, `2`. |
| `stack.saturation_level` | `0.85` | Raw level (fraction of clipping) treated as saturated. Usually 0.5 to 1. |
| `stack.normalise` | `"stars"` | "stars" (matched star fluxes) or "background" (noise scale). Choices: `"stars"`, `"background"`. |
| `stack.local_normalization` | `"off"` | Each frame's sky matched to the reference's place by place, so a gradient that moves during the night averages out: "off", "plane", "quadratic" or "smooth". Choices: `"off"`, `"plane"`, `"quadratic"`, `"smooth"`. |
| `stack.weights` | `"auto"` | "noise" (1/noise^2 after normalisation), "quality" (also sharpness, roundness, star count), "equal", or "auto" (quality when many frames are much softer or more trailed than the best, else noise). Choices: `"auto"`, `"noise"`, `"quality"`, `"equal"`. |
| `stack.pattern_removal` | `true` | Measure the fixed sensor pattern from the lights and remove it (stops 'walking noise' streaks when frames drift without dithering) |
| `stack.pattern_frames` | `24` | Frames used to measure it (memory: ~16 MB each). Only when `stack.pattern_removal` is `true`. |
| `stack.pattern_min_frames` | `10` | Smaller stacks skip it. Only when `stack.pattern_removal` is `true`. |
| `stack.deband_frames` | `true` | Remove each frame's row banding (DSLR read-out) before stacking; only frames whose rows clearly differ more than noise are changed |
| `stack.trails` | `"mask"` | Satellite and plane trails: "mask" (found in each frame and left out of it before stacking), "report" (found and reported; the clipping alone removes them), "off". Choices: `"mask"`, `"report"`, `"off"`. |
| `stack.trail_sigma` | `2.5` | Trail pixels: this many x the noise of the slightly smoothed frame. Only when `stack.trails` is not `"off"`. |
| `stack.trail_min_length` | `0.08` | Shortest trail, as a share of the frame's shorter side. Usually 0.02 to 1. Only when `stack.trails` is not `"off"`. |
| `stack.outputs` | `{"tiff16": true, "float32": true, "fits": true, "xisf": false}` | The preview JPEGs are always written; xisf: the linear stack for PixInsight too (stack.xisf) |
| `stack.jpeg_quality` | `95` | JPEG quality of the stack's preview pictures (1-100). Usually 1 to 100. |
| `stack.workers` | `0` | 0 = as many as the processor and free memory allow, leaving some of both (about 210 bytes per sensor pixel each), at most 16; the stack is the same for any number |

**`integrate`**

| Setting | Default | What it does |
|---|---|---|
| `integrate.min_star_matches` | `8` | Matched stars to align a stack to the reference |
| `integrate.gradient_match` | `"smooth"` | Matching each stack's sky brightness to the reference: "smooth" surface, "quadratic", "plane", "offset". Choices: `"smooth"`, `"quadratic"`, `"plane"`, `"offset"`. |
| `integrate.colour_match` | `"quadratic"` | Matching each stack's sky colour to the reference (same choices; "smooth" would copy the reference night's large colour blotches onto every stack). Choices: `"quadratic"`, `"smooth"`, `"plane"`, `"offset"`. |
| `integrate.brightness_by_colour` | `true` | Match each stack's brightness to the reference in red, green and blue apart, when its stars are clearly redder or bluer: a target lower in the sky, or haze |
| `integrate.colour_vignetting` | `true` | Even out each stack's colour from the middle of the field to its edge (a flat that doesn't quite match leaves pink or blue corners) |
| `integrate.flat_edges` | `true` | Take away the light that a flat which is a little off leaves along an edge of the frame. Told from faint nebula by whether it stays put on the sensor or moves with the stars, in all the nights that used the flat; in doubt it stays |
| `integrate.saturation_feather_px` | `6` | Soft hand-over where a long exposure saturates (HDR) |
| `integrate.edge_feather_px` | `null` | Each stack's weight fades in over this distance from the edge of its field (None = 8% of the width) |
| `integrate.outputs` | `{"tiff16": true, "float32": true, "fits": true, "xisf": false}` | The preview JPEGs are always written; xisf: the linear integration for PixInsight too (combined.xisf) |
| `integrate.jpeg_quality` | `95` | JPEG quality of the integration's preview pictures (1-100). Usually 1 to 100. |
| `integrate.across_optics` | `"off"` | A target taken through more than one optics: "off" (a result per optics), "align" (also line each up on the widest field and match its brightness: all_optics/details/report.json, no new picture), "one_scale" (also one picture from every optics at the widest field's image scale, in all_optics), "inset" (also the widest field with the others blended in, in all_optics). Choices: `"off"`, `"align"`, `"one_scale"`, `"inset"`. |
| `integrate.mosaic` | `"off"` | "on": frames that point at different places are panels of one large picture: each panel is stacked by itself, and they are joined into one. Choices: `"off"`, `"on"`. |
| `integrate.inset_scale` | `"base"` | The inset's image scale: "base" (the widest field's) or "finest" (the finest field's, when it fits in memory: pixels grow with the ratio squared). Choices: `"base"`, `"finest"`. Only when `integrate.across_optics` is `"inset"`. |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.engine` | `"auto"` | "auto" (GraXpert when installed, else built in), "builtin", "graxpert". Choices: `"auto"`, `"builtin"`, `"graxpert"`. |
| `finish.graxpert_path` | `null` | GraXpert executable; None = look in _tools\\GraXpert, Program Files, PATH. Only when `finish.engine` is `"auto"` or `"graxpert"`. |
| `finish.graxpert_smoothing` | `0.1` | GraXpert background extraction smoothing (0..1). Usually 0 to 1. Only when `finish.engine` is `"auto"` or `"graxpert"`. |
| `finish.graxpert_denoise_strength` | `0.5` | GraXpert AI denoising strength (0..1). Usually 0 to 1. Only when `finish.engine` is `"auto"` or `"graxpert"`; and `finish.denoise` is not `0`; and `finish.denoise` is not `null`, or `finish.noise_reduction` is not `"off"`. |
| `finish.crop` | `"auto"` | "auto" = largest rectangle with data everywhere, "none". Choices: `"auto"`, `"none"`. |
| `finish.crop_min_depth` | `0.3` | ...and at least this fraction of the full integration (when a weight map exists). Usually 0 to 1. Only when `finish.crop` is `"auto"`. |
| `finish.crop_margin` | `0.01` | Trim this fraction more on each side. Usually 0 to 0.2. Only when `finish.crop` is `"auto"`. |
| `finish.background_degree` | `3` | Built-in sky model: polynomial degree (1 plane .. 4); higher follows more, but can eat faint nebulosity that fills the frame. Usually 1 to 4. |
| `finish.background_filled` | `true` | When the nebula or galaxy the target folder is named after covers the whole picture, by its catalogued size: a plane under the darkest parts instead, and a stretch that takes the sky to be darker than the picture's median |
| `finish.background_cells` | `32` | Sky sampled in about this many cells across. Usually 8 to 64. |
| `finish.background_colour_detail` | `true` | Also remove a colour tint the polynomial can't follow (along an edge, in a corner); the sky's brightness and the nebula's colour are left alone |
| `finish.deband` | `true` | Remove row/column banding (Canon read-out pattern) when it stands out |
| `finish.align_colours` | `true` | Correct colour fringes on stars (a lens's lateral chromatic aberration) |
| `finish.colour` | `"auto"` | "auto": star colours matched to Gaia when the picture can be plate-solved (ASTAP installed, Gaia reachable or cached), else the star balance; "photometric": the same, warning when it can't; "matrix": camera colour matrix + star balance; "none". Choices: `"auto"`, `"photometric"`, `"matrix"`, `"none"`. |
| `finish.photometric_min_stars` | `20` | Photometric colour needs at least this many stars matched to Gaia. Usually 5 to 200 stars. Only when `finish.colour` is `"auto"` or `"photometric"`; and `platesolve.enabled` is not `false`. |
| `finish.photometric_mag_limit` | `null` | Faintest Gaia stars downloaded (G); None = from the field size. Usually 8 to 18 mag. Only when `finish.colour` is `"auto"` or `"photometric"`; and `platesolve.enabled` is not `false`. |
| `finish.filter_colour` | `"auto"` | Colours behind a light-pollution filter that the gear setup names: "auto" (the camera's colour matrix is adjusted by the filter's light curve, when the stars' colours agree that it was in use) or "off". Choices: `"auto"`, `"off"`. Only when `finish.colour` is `"auto"` or `"photometric"`; and `platesolve.enabled` is not `false`. |
| `finish.chart` | `true` | Chart.jpg (with a plate solve): RA/Dec grid, NGC/IC/Messier objects, N/E. Only when `platesolve.enabled` is not `false`. |
| `finish.chart_max_labels` | `40` | Label at most this many objects (Messier and named ones first). Usually 0 to 200 labels. Only when `finish.chart` is `true`; and `platesolve.enabled` is not `false`. |
| `finish.chart_labels` | `["stars", "sharpless", "barnard", "ldn", "abell", "asteroids", "comets"]` | What chart.jpg labels besides NGC, IC and Messier: named stars; the nebula lists of Sharpless, Barnard, Lynds (dark nebulae) and Abell (planetary nebulae); asteroids and comets passing on the night (one-night pictures). [] = none of them. Only when `finish.chart` is `true`; and `platesolve.enabled` is not `false`. |
| `finish.chart_moving_mag` | `16.0` | Label asteroids and comets of this magnitude or brighter. Usually 6 to 22 mag. Only when `finish.chart` is `true`; and `platesolve.enabled` is not `false`; and `finish.chart_labels` has `"asteroids"` or `"comets"`. |
| `finish.star_white_balance` | `"auto"` | Make the average star white (also removes a filter's tint): "auto" (the image's stars, unless few or unusual -- then the balance this camera and optics gave on other targets), "image", "equipment", "none". Choices: `"auto"`, `"image"`, `"equipment"`, `"none"`. |
| `finish.balance_min_stars` | `40` | Fewer stars than this: the image's own balance isn't trusted (auto). Usually 10 to 200 stars. Only when `finish.star_white_balance` is not `"none"`. |
| `finish.balance_tolerance` | `1.3` | Own balance differs from the equipment's by more than this factor (auto). Usually 1 to 3. Only when `finish.star_white_balance` is `"auto"`. |
| `finish.deconvolution` | `"off"` | Sharpen with the PSF measured from the stack's own stars (Richardson-Lucy, on the linear picture before noise reduction; clipped stars and the sky's noise are left alone): "off", "light", "normal" or "strong". Choices: `"off"`, `"light"`, `"normal"`, `"strong"`. Only when `finish.deconvolution_iterations` is `null`. |
| `finish.deconvolution_iterations` | `null` | Detailed: Richardson-Lucy iterations; None = from deconvolution (light 6, normal 12, strong 25). Usually 0 to 50. |
| `finish.noise_reduction` | `"normal"` | Noise reduction: "off", "light", "normal" or "strong" (sets denoise and colour_denoise below, unless those are given). Choices: `"off"`, `"light"`, `"normal"`, `"strong"`. Only when `finish.denoise` is `null`, or `finish.colour_denoise` is `null`; and `finish.denoise` is not `0`. |
| `finish.denoise` | `null` | Detailed: luminance noise reduction (0 = off, 1 = normal, 2 = strong); None = from noise_reduction. Usually 0 to 3. |
| `finish.colour_denoise` | `null` | Detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction. Usually 0 to 4. Only when `finish.denoise` is not `0`; and `finish.denoise` is not `null`, or `finish.noise_reduction` is not `"off"`. |
| `finish.looks` | `["natural", "hdr", "enhanced"]` | Also "eye": as natural, stars always in their true colour |
| `finish.star_colour` | `"true"` | Star colours in natural/hdr/enhanced: "true" (from each star's temperature: pale, as the eye sees them), "measured" (each star's average camera colour, vivid) or "white". Choices: `"measured"`, `"true"`, `"white"`. Only when `finish.looks` has `"natural"` or `"hdr"` or `"enhanced"`. |
| `finish.star_colour_amount` | `1.0` | How much star colour (0 = white, 1 = as chosen above, 1.5 = stronger). Usually 0 to 2. Only when `finish.looks` has `"natural"` or `"hdr"` or `"enhanced"`; and `finish.star_colour` is not `"white"`. |
| `finish.star_saturation` | `1.0` | Colour strength of the stars (1 = as painted above; the nebula's is saturation). Usually 0 to 3. Only when `finish.stretch_method` is not `"arcsinh"`. |
| `finish.star_reduction` | `"off"` | Make stars smaller so the nebula stands out: "off", "light" or "strong", or a number from 0 to 1 (0.5 is light, 1 strong). Choices: `"off"`, `"light"`, `"strong"`, or a number from 0 to 1. |
| `finish.star_layers` | `"off"` | Also write a starless and a stars-only picture of the natural look, for editing elsewhere (a screen blend of the two gives the look back): "off", "auto" (StarNet if found, else the classic method), "classic" or "starnet". Choices: `"off"`, `"auto"`, `"classic"`, `"starnet"`. |
| `finish.apart` | `false` | Stretch the nebula and the stars apart: the settings of the stretch then say how the nebula looks, and the three below how the stars do, which are laid back on top. The stars are taken out as star_layers says (StarNet if found, else classic) |
| `finish.apart_stretch` | `null` | Apart: how far the stars' faint glow is lifted, as stretch_level; None = as the nebula's. Usually 0.03 to 0.5. Only when `finish.apart` is `true`. |
| `finish.apart_brightness` | `1.0` | Apart: the stars' brightness (0 = no stars, 1 = as they come out of the stretch). Usually 0 to 1.5. Only when `finish.apart` is `true`. |
| `finish.apart_colour` | `1.0` | Apart: the stars' colour strength (0 = grey, 1 = as they come out of the stretch). Usually 0 to 2. Only when `finish.apart` is `true`. |
| `finish.starnet_path` | `null` | StarNet's command-line program; None = look in _tools\\StarNet, Program Files, PATH. Only when `finish.star_layers` is `"auto"` or `"starnet"`, or `finish.apart` is `true`. |
| `finish.starnet_args` | `["{input}", "{output}", "256"]` | StarNet's arguments ({input}/{output}: 16-bit TIFFs). Only when `finish.star_layers` is `"auto"` or `"starnet"`, or `finish.apart` is `true`. |
| `finish.dualband` | `"auto"` | Behind a dual-band filter (named in the gear setup), also write H-alpha and OIII as pictures of their own and an HOO picture of the two: "auto" or "off". Choices: `"auto"`, `"off"`. |
| `finish.dualband_oiii` | `null` | How much OIII is strengthened in the HOO picture (1 = as strong as the stars' light in it says); None = until faint OIII shows beside H-alpha. Usually 0.1 to 10. Only when `finish.dualband` is `"auto"`. |
| `finish.palette` | `"own"` | The colours of narrowband pictures, a mono camera's or a dual-band filter's HOO: "own" (as each is named), "SHO", "HSO", "OHS", "HOO" (the lines that are red, green and blue: S is SII, H is H-alpha, O is OIII) or "dynamic" (the mix goes by how bright the lines are in each place). Choices: `"own"`, `"SHO"`, `"HSO"`, `"OHS"`, `"HOO"`, `"dynamic"`. |
| `finish.palette_ha` | `1.0` | How strong H-alpha is in them (1 = as balanced, 0 = left out). Usually 0 to 3. |
| `finish.palette_oiii` | `1.0` | How strong OIII is in them. Usually 0 to 3. |
| `finish.palette_sii` | `1.0` | How strong SII is in them. Usually 0 to 3. |
| `finish.eye_reference_k` | `5800` | A star this hot is white: in the eye look (the median star) and in photometric colour (Sun-like); lower = warmer stars. Usually 3000 to 10000 K. Only when `finish.colour` is `"auto"` or `"photometric"`, or `finish.looks` has `"eye"`, or `finish.star_colour` is `"true"`. |
| `finish.eye_colour_scale` | `1.0` | Eye: spread of temperatures (1 = as measured; <1 calmer, >1 stronger). Usually 0 to 2. Only when `finish.looks` has `"eye"`, or `finish.star_colour` is `"true"`. |
| `finish.sky_colour` | `"compare"` | Large colour blotches in the faint sky: "compare" (keep the colour the nights agree on, fade the rest), "smooth" (fade colour where the sky has no brightness to carry it), "neutral" (stronger: only bright nebula keeps its colour) or "keep" (leave as stacked). Choices: `"compare"`, `"smooth"`, `"neutral"`, `"keep"`. |
| `finish.stretch` | `"normal"` | Brightness of the faint parts: "gentle" (darker sky, quieter -- for short total exposures), "normal" or "strong" (sets sky_level and shadows_mad below). Choices: `"gentle"`, `"normal"`, `"strong"`. Only when `finish.sky_level` is `null`, or `finish.shadows_mad` is `null`, or `finish.stretch_level` is `null`. |
| `finish.stretch_method` | `"natural"` | The curve: "natural" (an arcsinh curve, then the sky darkened while the faint parts keep their brightness), "ghs" (the generalised hyperbolic stretch, its contrast greatest at the sky; ghs_b, ghs_lp, ghs_hp below) or "arcsinh" (plain, colour-preserving: every pixel keeps its colour ratios, finish.saturation unused). Choices: `"natural"`, `"ghs"`, `"arcsinh"`. |
| `finish.ghs_b` | `2.0` | Ghs: the curve's shape (-5..15): 0 exponential, 1 harmonic, higher puts the contrast more tightly at the sky, below 0 toward a logarithm (-1). Usually -5 to 15. Only when `finish.stretch_method` is `"ghs"`. |
| `finish.ghs_lp` | `0.0` | Ghs: shadows kept straight below this (0..1 of the black-to-white range). Usually 0 to 1. Only when `finish.stretch_method` is `"ghs"`. |
| `finish.ghs_hp` | `1.0` | Ghs: highlights kept straight above this (lower it to keep star cores from flattening). Usually 0 to 1. Only when `finish.stretch_method` is `"ghs"`. |
| `finish.sky_level` | `null` | Detailed: brightness of the sky in the pictures (0..1; normal 0.07, about 18 of 255); None = from stretch. Usually 0.02 to 0.3. |
| `finish.stretch_level` | `null` | Detailed: how far the faint parts are lifted: the sky's level before it is darkened to sky_level (normal 0.15); None = from stretch. Usually 0.03 to 0.5. Only when `finish.stretch_method` is `"natural"`. |
| `finish.shadows_mad` | `null` | Detailed: black point this many noise levels below the sky (normal 2.8); None = from stretch. Usually 0 to 8. |
| `finish.background_smoothing` | `1.0` | Clean sky in the pictures: where there is only sky (no nebula, galaxy or star), brightness and colour are averaged out (0 = off, 1 = normal, 2 = wider). Usually 0 to 2. |
| `finish.sky_smoothing_px` | `12` | ...over about this many pixels. Usually 2 to 60 px. Only when `finish.background_smoothing` is not `0`. |
| `finish.sky_grain` | `0.25` | ...keeping this much of the sky's own texture (0 = perfectly smooth). Usually 0 to 1. Only when `finish.background_smoothing` is not `0`. |
| `finish.saturation` | `1.25` | Colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid). Usually 0 to 3. Only when `finish.stretch_method` is not `"arcsinh"`. |
| `finish.hdr_method` | `"log"` | Hdr, enhanced: how bright cores are brought down: "log" (their own glow, before the stretch) or "midtones" (after the stretch, by how bright the surroundings are, which shows more fine detail inside a core). Choices: `"log"`, `"midtones"`. Only when `finish.looks` has `"hdr"` or `"enhanced"`; and `finish.hdr_strength` is not `0`. |
| `finish.hdr_scale` | `0.02` | Hdr: size of the brightness 'base' that is compressed (fraction of width). Usually 0.002 to 0.1. Only when `finish.looks` has `"hdr"` or `"enhanced"`; and `finish.hdr_strength` is not `0`. |
| `finish.hdr_strength` | `0.6` | Hdr: how much brighter-than-usual regions are compressed (0..1). Usually 0 to 1. Only when `finish.looks` has `"hdr"` or `"enhanced"`. |
| `finish.enhance_contrast` | `0.6` | Enhanced: local contrast. Usually 0 to 2. Only when `finish.looks` has `"enhanced"`. |
| `finish.enhance_scale_px` | `12` | Enhanced: scale of that contrast (px). Usually 2 to 60 px. Only when `finish.looks` has `"enhanced"`; and `finish.enhance_contrast` is not `0`. |
| `finish.enhance_saturation` | `1.35` | Enhanced: extra colour on top of saturation. Usually 0 to 3. Only when `finish.looks` has `"enhanced"`. |
| `finish.linear_prepared` | `true` | Write linear_prepared.fits: cropped, gradient removed, colour calibrated and not noise reduced, for finishing by hand (12 MB per megapixel) |
| `finish.adjustable` | `true` | Keep adjust.npz, a half-size copy of the picture from before the stretch, so that its look can be changed at once (about 2 MB per megapixel) |
| `finish.tiff16` | `true` | Also write each finished picture as a 16-bit TIFF beside its JPEG |
| `finish.jpeg_quality` | `95` | JPEG quality of the finished pictures (1-100). Usually 1 to 100. |

**`platesolve`**

| Setting | Default | What it does |
|---|---|---|
| `platesolve.enabled` | `"auto"` | "auto" = when ASTAP is installed; True = warn if it isn't; False = never. Choices: `"auto"`, `true`, `false`. |
| `platesolve.astap_path` | `null` | Astap_cli / astap executable; None = look in the usual places. Only when `platesolve.enabled` is not `false`. |
| `platesolve.database` | `null` | ASTAP star database, e.g. "d50"; None = ASTAP's own choice. Only when `platesolve.enabled` is not `false`. |
| `platesolve.radius_deg` | `15` | Search radius around the object the folder is named after. Only when `platesolve.enabled` is not `false`. |
| `platesolve.timeout_s` | `180` | Give ASTAP this long (s). Only when `platesolve.enabled` is not `false`. |
| `platesolve.distortion` | `"auto"` | The lens's distortion in the plate solve: "auto" (from the picture's stars and Gaia's, when they show one) or "off" (a flat projection). Choices: `"auto"`, `"off"`. Only when `platesolve.enabled` is not `false`. |
| `platesolve.check_stacks` | `true` | Plate-solve each stack and check its image scale against the gear setup's. Only when `platesolve.enabled` is not `false`. |

**`video`**

| Setting | Default | What it does |
|---|---|---|
| `video.seconds_per_frame` | `10.0` | SER/AVI/MP4: average this much video into one frame |

**`render`**

| Setting | Default | What it does |
|---|---|---|
| `render.gradient_degree` | `1` | Previews only: sky gradient removed (0 = none, 1 = plane, 2 = quadratic). Usually 0 to 2. |
| `render.stf_target` | `0.2` | Previews: the sky background is stretched to this level. Usually 0.05 to 0.5. |
| `render.stf_shadows_mad` | `2.8` | Previews: black point this many MADs below the background |
| `render.hdr_strength` | `600.0` | HDR preview: asinh softening (higher = more compression of bright cores) |
| `render.colour_saturation` | `1.3` | Previews: colour boost after stretching. Usually 0 to 3. |
<!-- settings: end -->

## Limits

- **Photometric colour** needs ASTAP, a star database and, the first time a field is used, the
  internet. Gaia answers are cached [[34](#ref-astrocore-photocolour)].
- **The fixed sensor pattern** is measured only when the frames moved on the sensor by at least 20 px
  or 4 star widths, whichever is larger; dither to give it room [[62](#ref-astrocore-stack-need)].

## References

1. <a id="ref-deepskyproc-gearcheck"></a>Code: [`deepskyproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/gearcheck.py). Test: [`deepskyproc/tests/gear_check.py, the old settings ignored`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L175).
2. <a id="ref-deepskyproc-cli"></a>Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L1-L31) and [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L46-L54). Test: [`deepskyproc/tests/synthetic_check.py, the combined folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L488).
3. <a id="ref-astrocore-readers-2"></a>Code: [`astrocore/readers.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/readers.py) and [`astrocore/frames.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py).
4. <a id="ref-deepskyproc-unit_check"></a>Test: [`deepskyproc/tests/unit_check.py, X-Trans binning`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L53-L64).
5. <a id="ref-deepskyproc-inputs_check"></a>Test: [`deepskyproc/tests/inputs_check.py, a FITS target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/inputs_check.py#L106-L123).
6. <a id="ref-deepskyproc-inputs_check-2"></a>Test: [`deepskyproc/tests/inputs_check.py, a JPEG-only folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/inputs_check.py#L138-L139).
7. <a id="ref-astrocore-readers-extract_video"></a>Code: [`astrocore/readers.py, extract_video`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/readers.py#L461) and [`the default`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L232).
8. <a id="ref-deepskyproc-inputs_check-3"></a>Test: [`deepskyproc/tests/inputs_check.py, a SER video`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/inputs_check.py#L143-L148).
9. <a id="ref-deepskyproc-inputs_check-4"></a>Test: [`deepskyproc/tests/inputs_check.py, no camera matrix for FITS`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/inputs_check.py#L132-L133).
10. <a id="ref-astrocore-sessions-is_target_name"></a>Code: [`astrocore/sessions.py, is_target_name`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L93) and [`find_targets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L177); the defaults in [`astrocore/defaults.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L19).
11. <a id="ref-deepskyproc-unit_check-2"></a>Test: [`deepskyproc/tests/unit_check.py, any mode`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L124) and [`synthetic_check.py, a 3-frame target in any mode`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L784).
12. <a id="ref-deepskyproc-unit_check-3"></a>Test: [`deepskyproc/tests/unit_check.py, two folders with one name`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L120) and [`none in Manual Processing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L112).
13. <a id="ref-astrocore-frames-night_of"></a>Code: [`astrocore/frames.py, night_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py#L89). Test: [`synthetic_check.py, frames after midnight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L317).
14. <a id="ref-astrocore-sessions"></a>Code: [`astrocore/sessions.py, small sets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L290-L292). Test: [`synthetic_check.py, a 3-frame target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L784).
15. <a id="ref-deepskyproc-synthetic_check-28"></a>Test: [`deepskyproc/tests/synthetic_check.py, some nights chosen`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L714-L715).
16. <a id="ref-deepskyproc-cli-2"></a>Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L1-L31). Test: [`synthetic_check.py, the stages`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L910).
17. <a id="ref-astrocore-inventory-load_overrides"></a>Code: [`astrocore/inventory.py, load_overrides`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L202) and [`load_plan_overrides`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L449). Test: [`synthetic_check.py, a hand edit kept`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L760-L761).
18. <a id="ref-astrocore-stack-load_use_flags"></a>Code: [`astrocore/stack.py, load_use_flags`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L2098).
19. <a id="ref-deepskyproc-gearcheck-prepare"></a>Code: [`deepskyproc/gearcheck.py, prepare`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/gearcheck.py#L75) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gearframes.py). Tests: [`deepskyproc/tests/gear_check.py, matching`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L105-L109).
20. <a id="ref-deepskyproc-gear_check"></a>Test: [`deepskyproc/tests/gear_check.py, a wrong setup pauses`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L220-L224).
21. <a id="ref-deepskyproc-gearcheck-scale_check"></a>Code: [`deepskyproc/gearcheck.py, scale_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/gearcheck.py#L126). Test: [`deepskyproc/tests/gear_check.py, a scale 20 % off`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L257-L259).
22. <a id="ref-deepskyproc-gearcheck-frame_focal"></a>Code: [`deepskyproc/gearcheck.py, frame_focal`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/gearcheck.py#L221). Test: [`deepskyproc/tests/gear_check.py, focal lengths`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L151-L155).
23. <a id="ref-deepskyproc-gear_check-2"></a>Test: [`deepskyproc/tests/gear_check.py, no setups`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L164).
24. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
25. <a id="ref-iec61966"></a>International Electrotechnical Commission (1999), IEC 61966-2-1, *Default RGB colour space: sRGB*.
26. <a id="ref-astrocore-colourprofile"></a>Code: [`astrocore/colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/astrocore/colourprofile.py#L48), with the profiles made by [`dev/make_srgb_icc.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/dev/make_srgb_icc.py#L81) from the sRGB standard (IEC 61966-2-1). Test: [`astrocore/tests/test_colourprofile.py`](https://github.com/mayersjd/AstroProc/blob/23899856fa05afaf1e0832f04559354c3f058389/_tools/astrocore/tests/test_colourprofile.py#L27).
27. <a id="ref-deepskyproc-across-combine"></a>Code: [`deepskyproc/across.py, combine`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L436), [`_background_fit`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L319), [`_band_noise`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L421) and [`write_picture`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L525).
28. <a id="ref-deepskyproc-synthetic_check-29"></a>Test: [`deepskyproc/tests/synthetic_check.py, a re-run in a new folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L654).
29. <a id="ref-astrocore-linearfiles"></a>Code: [`astrocore/linearfiles.py, entry`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/linearfiles.py#L14) and each tool's `info`, such as [`deepskyproc/cli.py, tool_info`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/deepskyproc/cli.py#L74). Tests: [`deepskyproc/tests/test_linear.py, test_info_names_what_a_finish_writes`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L70) and, for the other tools, their `tests/synthetic_check.py` (eclipseproc: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/eclipseproc/tests/hdr_check.py)).
30. <a id="ref-astrocore-no-finish"></a>Code: [`astrocore/clitools.py, run_stages`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/astrocore/astrocore/clitools.py#L69). Tests: [`astrocore/tests/test_clitools.py, test_no_finish_leaves_out_the_finish_and_nothing_else`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/astrocore/tests/test_clitools.py#L132), [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/deepskyproc/tests/synthetic_check.py) and [`cometproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/858b7ce042b8ab91409aba3d04c0fad879b4d3d6/_tools/cometproc/tests/synthetic_check.py).
31. <a id="ref-deepskyproc-linear"></a>Code: [`astrocore/finish.py, _write_prepared`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/finish.py#L2087). Tests: [`deepskyproc/tests/test_linear.py, test_the_prepared_picture_has_the_gradient_removed_and_the_stack_s_own_noise`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L44) and [`deepskyproc/tests/test_linear.py, test_with_no_noise_reduction_the_two_differ_only_in_the_middles_of_overexposed_stars`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L56).
32. <a id="ref-astrocore-finish-stretch_presets"></a>Code: [`astrocore/finish.py, the presets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1637) and [`resolve_options`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1646). Tests: [`astrocore/tests/test_finish_options.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_options.py).
33. <a id="ref-astrocore-finish-find_graxpert"></a>Code: [`astrocore/finish.py, find_graxpert`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L419) and [`run_graxpert`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L456).
34. <a id="ref-astrocore-photocolour"></a>Code: [`astrocore/photocolour.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/photocolour.py) and [`astrocore/gaia.py, fetch_catalog`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gaia.py#L269). Tests: [`astrocore/tests/test_photometric_finish.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py).
35. <a id="ref-astrocore-finish-choose_balance-2"></a>Code: [`astrocore/finish.py, choose_balance`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L730). Test: [`deepskyproc/tests/synthetic_check.py, the balance`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L832-L834).
36. <a id="ref-astrocore-filtercolour"></a>Code: [`astrocore/filtercolour.py, adjustment`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/filtercolour.py#L71) and [`agrees`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/filtercolour.py#L139); used by [`astrocore/photocolour.py, calibrate`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/photocolour.py#L217). Tests: [`astrocore/tests/test_filter_colour.py, test_the_finish_uses_the_filter_when_the_stars_agree`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L188) and [`test_what_is_not_adjusted_says_why`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L104).
37. <a id="ref-astrocore-dualband"></a>Code: [`astrocore/dualband.py, make`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L197) and [`palette_gains`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L117). Test: [`astrocore/tests/test_dualband.py, test_the_finish_writes_both_lines_and_an_hoo_picture`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/tests/test_dualband.py#L114).
38. <a id="ref-astrocore-monofilter"></a>Code: [`astrocore/monofilter.py, of_frame`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/monofilter.py#L72). Tests: [`astrocore/tests/test_monofilter.py, test_the_ways_a_filter_is_written`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L26), [`test_the_header_names_the_filter_or_else_the_folder`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L41) and [`test_a_mono_frame_keeps_every_pixel`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L97).
39. <a id="ref-deepskyproc-channels"></a>Code: [`deepskyproc/channels.py, run`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/deepskyproc/channels.py#L37). Tests: [`deepskyproc/tests/test_channels.py, test_every_picture_that_the_filters_allow`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L20) and [`test_filters_lined_up_and_put_together`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L102).
40. <a id="ref-astrocore-dualband-balanced"></a>Code: [`astrocore/dualband.py, balanced`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/astrocore/dualband.py#L140) and [`catalogue_stars`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/astrocore/dualband.py#L156). Test: [`astrocore/tests/test_dualband.py, test_three_lines_are_brought_up_alike_and_two_keep_the_red_one_ahead`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/tests/test_dualband.py#L145).
41. <a id="ref-astrocore-mono-flats"></a>Code: [`astrocore/calib_library.py, _other_optics`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/calib_library.py#L385) and [`guessed_filter`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/calib_library.py#L394). Tests: [`astrocore/tests/test_monofilter.py, test_each_filter_takes_its_own_flats_only`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L81) and [`test_a_flat_that_names_no_filter_is_the_last_choice_and_says_so`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L90).
42. <a id="ref-coldestnights-dynamic"></a>L. Reymond (2020), *Dynamic Narrowband Combinations with PixelMath*, The Coldest Nights, [thecoldestnights.com](https://thecoldestnights.com/2020/06/pixinsight-dynamic-narrowband-combinations-with-pixelmath/).
43. <a id="ref-astrocore-palettes"></a>Code: [`astrocore/palettes.py, mixed`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/astrocore/palettes.py#L46) and [`mixed_stars`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/astrocore/palettes.py#L53). Tests: [`astrocore/tests/test_palettes.py, test_each_palette_puts_the_lines_where_its_name_says`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L36), [`test_the_dynamic_mix_goes_by_how_bright_the_lines_are`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L54), [`test_a_finish_gives_the_stated_colours`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L111) and [`test_the_stars_keep_their_colour_whatever_the_palette`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L140).
44. <a id="ref-astrocore-inventory-mosaic_hint"></a>Code: [`astrocore/inventory.py, mosaic_hint`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/astrocore/astrocore/inventory.py#L127).
45. <a id="ref-astrocore-pointings"></a>Code: [`astrocore/pointings.py`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/astrocore/astrocore/pointings.py#L76). Test: [`deepskyproc/tests/test_panels.py, test_frames_are_sorted_into_panels_by_where_they_point`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L161) and [`test_raw_files_are_sorted_into_panels_by_their_folders_names`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L169).
46. <a id="ref-deepskyproc-panels-attitudes"></a>Code: [`deepskyproc/panels.py, _attitudes`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L234) and [`_agree`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L169). Test: [`deepskyproc/tests/test_panels.py, test_a_panel_that_cannot_be_placed_is_left_out_by_name`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L135).
47. <a id="ref-deepskyproc-panels-along"></a>Code: [`deepskyproc/panels.py, _along`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L453). Test: [`deepskyproc/tests/test_panels.py, test_a_flat_that_does_not_fit_its_panel_is_said`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L186).
48. <a id="ref-astrocore-health"></a>Code: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py), [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py) and [`astrocore/history.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/history.py). Test: [`synthetic_check.py, the reports`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L449-L450).
49. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
50. <a id="ref-astrocore-advisor-dither_min_px"></a>Code: [`astrocore/advisor.py, the dither advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L65-L67).
51. <a id="ref-astrocore-calibrate-fit_dark-2"></a>Code: [`astrocore/calibrate.py, fit_dark`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L880). Test: [`synthetic_check.py, the dark current fitted to a warmer night`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L477-L479).
52. <a id="ref-astrocore-ampglow"></a>Code: [`astrocore/ampglow.py`](https://github.com/mayersjd/AstroProc/blob/ccb458a22583c74eaa5d45a03a2126114a4f9837/_tools/astrocore/astrocore/ampglow.py). Tests: [`astrocore/tests/test_ampglow.py`](https://github.com/mayersjd/AstroProc/blob/ccb458a22583c74eaa5d45a03a2126114a4f9837/_tools/astrocore/tests/test_ampglow.py).
53. <a id="ref-deepskyproc-flat_edges_check"></a>Tests: [`deepskyproc/tests/flat_edges_check.py, test_strip_or_nebula`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L99), [`test_no_movement`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L121) and [`test_nights_that_see_nothing_dont_count`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L132).
54. <a id="ref-astrocore-stack-stack_memory"></a>Code: [`astrocore/stack.py, STACK_MEMORY`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1300) and [`astrocore/resources.py, stack_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L213).
55. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
56. <a id="ref-astrocore-stack-split_frames"></a>Code: [`astrocore/stack.py, split_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L218). Test: [`astrocore/tests/test_stack_bands.py, test_the_stack_is_the_same_for_any_number_of_workers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stack_bands.py#L158).
57. <a id="ref-astrocore-test_stack_bands-test_deepsky_bands_equal_the_whole_frame"></a>Test: [`astrocore/tests/test_stack_bands.py, test_deepsky_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stack_bands.py#L62).
58. <a id="ref-astrocore-gpucheck-provide"></a>Code: [`astrocore/gpucheck.py, provide`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/astrocore/astrocore/gpucheck.py#L86) and [`_tools/setup_all.py, setup_tool`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/setup_all.py#L109). Tests: [`astrocore/tests/test_gpucheck.py, test_a_real_environment_gets_the_package`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/astrocore/tests/test_gpucheck.py#L151) and [`dev/tests/test_packaging.py, test_setup_adds_the_graphics_card_package`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/dev/tests/test_packaging.py#L77).
59. <a id="ref-astrocore-gpustack-tests"></a>Tests: [`astrocore/tests/test_gpustack.py`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/tests/test_gpustack.py#L105): the card's stack against the processor's, in bands, and a card that fails.
60. <a id="ref-wgpu-py"></a>A. Klein and K. van Golen, *wgpu-py*, WebGPU for Python, [github.com/pygfx/wgpu-py](https://github.com/pygfx/wgpu-py).
61. <a id="ref-astrocore-refinish"></a>Code: [`astrocore/refinish.py, Earlier`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/astrocore/astrocore/refinish.py#L49). Tests: [`deepskyproc/tests/test_refinish.py, test_with_nothing_changed_the_pictures_are_the_same`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/deepskyproc/tests/test_refinish.py#L62) and [`test_changes_come_on_top_and_one_picture_can_be_made_alone`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/deepskyproc/tests/test_refinish.py#L76).
62. <a id="ref-astrocore-stack-need"></a>Code: [`astrocore/stack.py, the movement needed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1522).
