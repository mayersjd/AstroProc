# AstroProc roadmap

What could come next for the suite and for each tool. Nothing here is promised or scheduled; each
tool's `CHANGELOG.md` says what has been done.

Status words: **idea** (suggested, not yet agreed) and **ask** (needs a decision first). A line with an
issue number and no status word is agreed, and its issue says where it stands. Ideas carry a tag,
`idea (tier N, effort X)`. **Tier 1**: builds on measurements and code the tools already have; the first
candidates to be chosen. **Tier 2**: a good fit, but needs new data, a new view or a new module.
**Tier 3**: hard, niche, or waiting on something. **Effort**: S (one pull request), M (a few), L (a new
module).

**This file and GitHub issues.** This file says *what and why*: direction, ideas not yet chosen, and
what is not planned. GitHub Issues hold *state and discussion*: bugs, and each agreed item as one
issue per pull request, closed by it ("Closes #n"). When an idea is chosen, open an enhancement issue
for it (labels `enhancement` and the tool's name, with the scope in a few lines), put its number on the
line here and take the status word off; do not repeat the status in both places. When it is done, take
the line out. See [`CONTRIBUTING.md`](../CONTRIBUTING.md).

**Real data wanted.** Every tool is tested on synthetic data with known answers; real frames from
cameras and telescopes the maintainer doesn't own are the most useful contribution, and several items
below wait for them (comets, narrowband, smart telescopes, H-alpha Sun, the first real Moon and Sun
captures). How to share them: #31. Reports from macOS and Linux distributions other than Ubuntu are
wanted too (#35).

## Where to start

The current direction is a suite that is easy to try and to contribute to. Each item is described in the
section named.

**The agreed items** are the lines below with an issue number and no status word. Some wait for data or a computer
the maintainer doesn't have, which makes them the best place to help: a comet night from a colour camera (#309,
*cometproc*), H-alpha and Ca-K (#36, *solarproc*), and other cameras' raw files (#34, *eclipseproc*).

**2.0.0** comes after 1.9.0 and is led by the **finishing view** (#1265, *AstroProc*) and **GPU stacking** (#1266,
*astrocore*). The view has recipes from processing guides built in (#1314 to #1317, *AstroProc*). Its
[milestone](https://github.com/mayersjd/AstroProc/milestone/2) has the rest.

**After 2.0.0,** each release has a theme:

| Release | Theme | What it holds |
|---|---|---|
| **2.1.0** | The finishing view for every tool, and the finish on the graphics card | Its [milestone](https://github.com/mayersjd/AstroProc/milestone/6): #1502 to #1508, #1542 |
| **2.2.0** | Truer colour, more cameras | Its [milestone](https://github.com/mayersjd/AstroProc/milestone/7): #1513 to #1520 |
| **2.3.0** | From the telescope to the result by itself | Its [milestone](https://github.com/mayersjd/AstroProc/milestone/8): #1521 to #1529 |
| **2.4.0** | Planets, and science with your pictures | Its [milestone](https://github.com/mayersjd/AstroProc/milestone/9): #1530 to #1537 |

No tier 1 idea is waiting to be chosen.

## The whole suite

- **idea (tier 2, effort M): a Python interface for scripts.** A documented entry point over the
  commands (`astrocore.api`, with the `info` and `--json` events as its types), as Siril's Python
  scripting offers, so people can chain tools and their own steps without parsing output. The reverse of
  *plugins* in the *Ideas pool*: that is outside tools in AstroProc, this is AstroProc inside other
  code.
- **photos straight from zip files** (#1511), for 2.0.0. Open data sets and archived nights come as zips. A zip in the
  library counts as a folder: its photos are listed and sorted in place, then one target at a time is unpacked under
  `_processed`, processed and removed again. Chosen over reading every frame from the zip, because a run reads each
  frame several times and every photo format would need support of its own. After #1267, because the library that reads
  Windows' large zips needs Python 3.11.
- **idea (tier 3, effort S): a macOS download for Intel Macs.** The download is built for Apple silicon; an
  Intel build needs a second runner. Until then an Intel Mac uses the source.
- **settings in layers** (#1506), for 2.1.0. Each layer overrides the one before: tool defaults, then your own
  defaults, then the **gear setup**, then the **target**, then the run's command line. Gear holds what depends on
  the equipment (noise reduction, star reduction, the stretch for short exposures); the target holds what is a
  matter of taste for that object (saturation, how bright the sky is). Today only cometproc has a settings file
  per target folder (`cometproc.json`); the gear layer would sit in the gear file. Every `report.json`
  already lists the options a run used; it should also say which layer each came from, so a result can
  be reproduced. A layer could point to a finish preset (deepskyproc's `preset` command saves them); the
  **finishing view** (see *AstroProc*) is where one would be made by eye.
- **ask (effort S): older runs archived.** Tools ▸ Disk use… shows where the space went; a zip saves space only
  when the originals are removed, and the tools never delete anything today.
- **Later, for finished features:**
  - Optics history: rows for the lucky-imaging tools (the stack's measured blur and seeing per capture)
    and eclipseproc; the session health findings and the capture advice in each row; the drift's
    direction for elongation; a "since this date" marker when a setup was changed on purpose
    (re-collimated, new spacer); the history feeding astroplan's site conditions; deepskyproc's field
    flatness map followed across nights (each stack has its own today).
  - Capture advisor: the read noise for a night with no bias or dark at its ISO (from another night's
    bias, or the camera's published figure); a DSLR's best ISO from its read noise; the session health
    findings turned into advice; the lucky-imaging rules confirmed by planetproc's simulator; combined
    planet results; the advice in the Results tab's summary (today it is a file that opens from there).
  - Bug-report bundle: a button for an older run's folder in the Results tab, the **Check setup**
    report in the zip, and the planner's `plan.json` and `session.json`.
  - Adjustable columns: reorder or hide columns, a "reset columns" menu entry.
  - Framing picture: zoom and pan inside the picture, a pop-out window, the splitter's position
    remembered.
  - Check setup: fix buttons (set up an environment from the window), a check of the free memory, ASTAP
    paths set only in an AstroProc settings profile.

## astrocore

- **GPU stacking, with WebGPU** (#1266), for 2.0.0; the finish later (next line). The heavy steps run on the graphics
  card, as Tachyon Stacker does on Windows: calibration, the warps that align frames, pixel rejection and the
  combine first (the deep-sky, comet and lucky-imaging stacks share this code), then deconvolution and noise
  reduction in the finish. One module in astrocore with a fixed interface and two engines: numpy (today's code,
  always there) and WebGPU through `wgpu-py`, whose compute shaders run on NVIDIA, AMD, Intel and Apple cards
  through Vulkan, DirectX 12 and Metal, with a download of a few MB. A setting (off or auto) picks it; with no
  usable card the tools fall back to the CPU and say so in the report. Results match the CPU's within a stated
  tolerance, checked with `dev/compare_runs.py`. First, a timing test on a real card, copying included, to
  choose the steps to move. Chosen over OpenCL (deprecated by Apple, so Macs would need a second
  engine) and PyTorch (about 2 GB, and a separate install for each card maker). What it costs: WebGPU has no
  FFT library, so deconvolution and noise reduction need one written for it or stay on the CPU at first; it
  works in 32-bit floats only, which the first steps already use in places; and `wgpu-py` is before 1.0, so
  its interface can still change. A new dependency, so optional: installed only when asked for.
- **the finish on the graphics card** (#1505), for 2.1.0: noise reduction and star colour, which take most of a finish, so
  that the finishing view might show them live. A timing test comes first. Deconvolution comes last, because it needs an
  FFT.
- **Gaia DR4** (#1520), for 2.2.0. Photometric colour, the plate solve's distortion and comet magnitudes use
  Gaia DR3 from VizieR. DR4, of December 2026, has low-resolution spectra for far more and fainter stars. First
  the catalogue, once VizieR has it. Then a prototype that sets colour from the stars' own spectra and the
  camera's curves, which could help small fields with few bright stars, and a decision on it. Gaia's licence is
  non-commercial, so the tools go on downloading what they need, and nothing of it is shipped.
- **ask (tier 3, effort L): a noise reduction that learns from the night's own frames.** Trained on a stack's own two
  halves, with no ready-made model. Against it: the tools use no machine learning of their own, the results are hard
  to repeat exactly, and it needs PyTorch (about 2 GB). At most a prototype outside the repository, after #1377.
  **ask:** whether it fits the suite at all.
- **idea (tier 3, effort L): live incremental stacking.** The stacks take two or three passes with
  leave-one-out clipping; an incremental stack needs a different algorithm and gives a worse result.
  The watch folder in *AstroProc* gets most of the benefit.
- **guiding gear** (#1527), for 2.3.0. Guide scopes, off-axis guiders and guide cameras as gear parts, so a
  setup can say what guides it and astroplan can rank mounts by guide scale against the imaging scale.
- **cooling and sensor mode** (#1525), for 2.3.0. A cooled camera's set point, gain and offset, and mono or
  colour, kept with the camera in the setup. deepskyproc would use them to match calibration frames (darks at
  the same temperature, gain and offset) and to warn when they do not match.
- **optical-train spacing check** (#1526), for 2.3.0. Adapters, extension tubes, T-rings, filter wheels and the
  reducer's `backfocus_mm` add up to the real back focus. Warn in the Gear tab and in astroplan when the sum is
  off the value in the gear list (105 mm for the EdgeHD 8's reducer, 146 mm for the larger EdgeHDs', 55 mm for
  most refractors'). Needs the spacing parts as accessories first.
- **idea (tier 3, effort S): focusers and rotators** as accessories; a rotator matters for alt-az mounts
  and for astroplan's framing angle.
- **idea (tier 3, effort M): Hyperstar.** It replaces a Schmidt-Cassegrain's secondary mirror, so the focal
  length and the obstruction both change, and a single focal-length factor doesn't describe it. Give it its
  own accessory kind or optic variant so field of view, sampling and exposure estimates come out right.
  (RASA telescopes need nothing new: they are in the gear list as f/2 optics.)
- **idea (tier 3, effort M): dedicated H-alpha solar scopes** (Lunt, Coronado) with their etalon
  (bandwidth, tuning, blocking filter) as one gear part, once solarproc handles H-alpha.
- **Later, for finished features:**
  - Trail report and healing: the trails marked on the inventory's contact sheets, the session health
    report listing the frames with trails, curved or dashed trails, and eclipseproc's and the lucky-imaging
    tools' frames searched too.
  - Calibration check: the lights side for the lucky-imaging tools and eclipseproc (today only their
    flat is checked), the spots marked on the contact sheets, and a solar filter's rings told apart from
    dust in a solar flat.
  - The limits of the trail search, the calibration check, the session health report and the capture
    advisor (`trails.MIN_Z`, `calcheck.DUST_DEPTH`, `astrocore.health`, `astrocore.advisor`) tuned on more
    real nights as they come in.

## deepskyproc

- **finish like this reference** (#1507), for 2.1.0. The `fit` commands of planetproc, solarproc
  and lunarproc learn a finish from a picture processed by hand. For deep-sky: fit the existing `finish.*`
  options (stretch, saturation, sky level, star colour amount, noise) to a hand-processed picture of the
  same target, then finish new targets in that style, from statistics only: no generative recolouring, and
  the linear data stay untouched.
- **H-alpha joined to a natural-colour picture** (#1513; HaRGB, HaLRGB), for 2.2.0, so that a galaxy's glowing
  regions stand out while its stars and dust keep their colours. A mono camera's filters make RGB, LRGB, HOO and
  SHO pictures today, and H-alpha taken beside RGB stays apart. The starlight in the H-alpha picture has to be
  taken out first (continuum subtraction).
- **real RGB stars in a narrowband picture** (#1514), for 2.2.0. When a night has red, green and blue frames
  beside the narrowband ones, the stars of the HOO and SHO pictures come from them. Today their colours come
  from Gaia, or they are white without a plate solve.
- **a depth report** (#1523), for 2.3.0. How faint a stack goes: its faintest stars and its faintest glow, and
  about how many more hours would go one step deeper. No tool says so today. Goes with *projects and return
  reminders*, below.
- **a new-star check** (#1534), for 2.4.0. Stars in a finished stack that are neither in Gaia nor a known
  asteroid or comet, listed as worth a look. Variable stars, galaxy cores, leftover hot pixels and gaps in Gaia
  beside bright stars have to be told apart, and it never claims a discovery. *Moving-object discovery*
  (*cometproc*) is the larger step.
- **smart-telescope data (Seestar, DWARF and the like)** (#1515), for 2.2.0. Registration already allows field
  rotation, the finish crops to the depth-aware field, and FITS subs are read. Missing: their FITS header quirks
  (a Seestar S50 Pro's frames have no `INSTRUME`: its name is in `CREATOR`), field-rotation edges checked on
  real frames, and short-sub defaults. Needs a few real nights. Their gear is in the built-in list.
- **projects and return reminders** (#1522), for 2.3.0 (with astroplan and AstroProc). A small project file per
  target with a goal in hours; progress from what `_processed` holds; astroplan says when a target you started
  comes back into a good window. Hours per filter wait for the tools to read the filters.
- **idea (tier 2, effort M): gradient correction against a reference survey.** Fit the gradient against
  a survey image of the same field (hips2fits, which astroplan already uses), so an extended nebula
  keeps its outer glow where a polynomial would remove it. PixInsight MultiscaleGradientCorrection with
  its MARS survey data. Optional and cached; offline, the polynomial fit stays.
- **a noise map steering the noise reduction** (#1250). A prototype comes first, and the item is dropped if
  its gain can't be seen. Two half-stacks give a noise map of the result (planetproc already does this); the
  finish then removes noise only where the signal is weak, after the stretch and local contrast have changed
  it. Today the finish follows the sky's noise in coarse blocks, for the noisier edges, and not the noise of
  each part of the target. This is what StarTools' Tracking does, without tracking every edit. Results
  change; compare with a fixed-strength run on the synthetic nights.
- **Later, for finished features:** the session health report's elongation direction (the inventory
  measures no angle yet), a chart of the whole timeline (today only star size and temperature have one),
  the findings in the Results tab's summary (today they are a file that opens from there), a roll-up of a
  planet night's captures and of combined results, and eclipseproc's drift measured from the disc's centre.

## cometproc

Comet features are tested on synthetic nights; crops of real frames of a bright star serve as regression
data for telling a comet from a star.

- **the first real comet night** (#309). Two nights of public frames (a mono camera on a telescope, credited in
  `DATA-CREDITS.md`) run from start to finish, with ASTAP, Horizons and Gaia. Left: the magnitudes and Afρ
  against published values, and a night from a colour camera or a lens.
- **a colour comet from a mono camera** (#1516), for 2.2.0. A night through several filters makes one grey
  picture, with a warning. The comet moves between the filters, so each filter's frames have to be lined up on
  the comet for the coma and on the stars for the sky, and only then joined. Public frames of such a night exist
  (`DATA-CREDITS.md`).
- **idea (tier 2, effort S-M): more trailed stars told from a coma.** The check is set low so no comet is lost; trailed stars
  whose light across the trail is 0.34–0.45 of the average around them still pass (4 of 6 in synthetic
  trials). Comparing with the frame's other stars (their size and trail) would catch more; it needs the
  measure step to pass the stars to the comet detector.
- **idea (tier 2, effort S-M): click to seed the comet.** A very condensed comet can look star-like and
  needs classes set by hand (see *Limitations* in its README). In a track view, click the nucleus in two
  or three frames and locate takes it as the starting position.
- **idea (tier 3, effort L): moving-object discovery and variable-star work.** Finding uncatalogued
  movers, brightness changes of variables or supernovae, a Minor Planet Center report. The aperture
  photometry and Gaia zero point here do the hard part, but reports need astrometry good enough for the
  MPC and an observatory code.
- **star colours matched to Gaia** (#1517), for 2.2.0, with the correction for a light-pollution filter, as
  deepskyproc has them. Now the average star is made white.
- Also shared with deepskyproc: result diagnostics and known objects in the picture (see *deepskyproc*).

## planetproc

- **OPAL curves per filter** (#1519), for 2.2.0, for mono cameras with colour or IR filters, and Mars's curve
  from a colour map rather than its bolometric albedo.
- **a colour planet from a mono camera** (#1518), for 2.2.0. Red, green and blue captures taken one after
  another, joined into one picture, with a luminance or infrared one when there is any. lunarproc has such
  colour sets; planetproc finishes each capture by itself. The planet turns between the filters, so they need
  derotating onto one moment.
- **tests for two defaults** (#170): the share of frames kept and drizzle at the camera's own resolution. A
  first simulated planet didn't settle either, so they stay judgements until a simulation matched to real
  captures can.
- **idea (tier 2, effort S): the truth test's calibration grid** extended below its smallest r0, 11 mm, for
  captures blurrier than any point of today's grid.
- **idea (tier 2, effort S-M): derotation's edges.** The axis of a round planet (Mars) is found from the
  stacks only, and its gibbous phase biases the disc's centre; Saturn's rings in front of the globe are
  turned with it. The ephemeris's pole angle and the camera's angle (where known), the terminator, and
  the rings' own ellipse would each make these sure.
- **idea (tier 3, effort L): the truth test picks each capture's settings.** Simulate a capture matched to this one (its
  image scale, measured seeing, signal-to-noise per scale, frame count) and choose by trying them against
  the known answer: the share of frames kept, alignment points or not, how far the faithful finish
  restores.
- **idea (tier 2, effort M): the capture advice from the simulator.** The rule-based capture advice exists
  (`astrocore.advisor`); confirm and refine its rules with the truth test's simulator for a given setup,
  and choose gain and frame count by trial against the known answer.
- **Saturn's rings and the atmosphere's dispersion in the truth test** (#1533), for 2.4.0: the two parts of the
  faithful finish it hasn't checked (the limb fit with rings; the dispersion smear correction).
- **the faithful finish as the default** (#1532), for 2.4.0, or both styles written side by side. It is marked
  experimental today; the README says what would settle it.
- **derotation of the video frames before stacking** (#1530), for 2.4.0, so a long capture stacks without smear
  (and an alt-az mount's field rotation is removed the same way), not only a night's stacks as today. WinJUPOS
  derotates videos.
- **a WinJUPOS export** (#1531), for 2.4.0. The fitted disc outline, orientation and capture time written in
  WinJUPOS's image-measurement form, so a result can go straight into its maps and the JUPOS database. Check the
  file format's licence and documentation first.
- **planet maps** (#1535), for 2.4.0: cylindrical maps of Jupiter from derotated captures, and turning globes.
  `planetproc nights` draws Mars's map already.
- **a seeing log for planets** (#1536), for 2.4.0: the seeing measured in each capture (in its `report.json`
  today) over nights.
- **Later, for finished features:** a **Mars** reference and more pairs for the others, from other
  cameras and telescopes; colour noise limited the same way as brightness noise, and the sensor's
  sensitivity pattern (flat field), which the sky can't show; the alignment points' bias left out of the
  stack, not only left unsharpened; modelling the seeing for the split's shifts, tried again on captures
  at 100+ frames/s.

## eclipseproc

The 2024-04-08 total eclipse is the real-data check; lunar, annular and partial-only eclipses are
synthetic only so far.

- **more input formats** (#34). JPEG, TIFF and PNG-only sets and FITS or XISF frames from an astronomy camera
  are read, checked on synthetic frames. Left: each of those, and CR3, NEF and ARW raws, tried on real frames.
- **Later, for finished features:** the rest of its calibration on astrocore (masters per ISO, its own
  calibrator) and its session finding (eclipse-specific); the real-time video's Moon and beads for lunar
  eclipses' and short lenses' timelapses.

## Sun and Moon: shared groundwork

- Libration and colongitude seen from a site (geocentric today; up to about a degree different).
- Surface alignment of crops other than the frame's central square.
- The gear check comparing the setup's filter against the image in every tool (solarproc and lunarproc
  do).

## solarproc

The Sun through any solar filter, full disc or close-up, results in `_processed\Sun\<date>\…`. Checked
on synthetic captures only so far.

- **H-alpha and Ca-K** (#36). The disc and the prominences are stretched apart, coloured or grey, with an
  inverted view and flats for an etalon's uneven field, checked on synthetic captures. Left: a check on a
  real capture, and taking the prominences from a separate, longer capture.
- **Later:** the Moon's disc masked on close-ups too when eclipse frames are processed.

## lunarproc

The Moon, any phase, full disc or close-up, results in `_processed\Moon\<date>\…`. Checked on synthetic
captures only so far.

- **idea (tier 3, effort M): a lunation sequence.** Captures from several nights aligned for libration and shown as the
  phases across a month.

## astroplan

- **site conditions: measured sky brightness, and expected star size** (#1524), for 2.3.0. (a) Sky brightness in
  magnitudes per square arcsecond, measured from plate-solved stacks with the Gaia zero point, logged per site:
  a Bortle class without a light-pollution map. (b) The expected star size for a night from the optics history
  against the forecast.
- **what would my gear capture?** (#1537), for 2.4.0: a simulated result in the framing preview, at the setup's
  resolution, seeing and noise.
- **satellite passes among the highlights** (`astroplan highlights`): they need orbital elements from CelesTrak.
  Optional, later.
- **idea (tier 2, effort S-M): faint near-Earth asteroids on close passes** (from JPL's close-approach list), which the
  `catalogs.asteroid_max_h` cut leaves out of `sky` today; and comet magnitudes from recent observations
  instead of the published magnitude law.
- **Later, for finished features:** progress by stage with a Cancel button in the Planner's busy bar;
  tonight's Great Red Spot (the map's is older), the planets' moons, and maps for Pluto and the
  asteroids (still a dot).

## AstroProc (the GUI)

- **idea (tier 2, effort M): a once-over of the settings screen.** Plain names, the common settings first and
  the rest under "Advanced", and one choice where several settings are linked. (Every setting has a line of
  help, a filter finds it, and changed ones are bold with a **Reset**.)
- **idea (tier 2, effort S): default setup names from the imaging train.** A setup with no name gets one built
  from its parts (for example "SCT 2000 mm / L-Pro / reducer x0.63 / camera"), updated as parts change
  and editable by hand; a typed name is never overwritten. A rename must update the folder assignments
  with it. **ask:** the order of the parts.
- **watch folder and unattended runs** (#1521), for 2.3.0. AstroProc watches the folder a capture program
  (N.I.N.A., ASIAIR, SharpCap) writes to, runs the inventory on new frames as they land so bad ones show with
  their reasons by morning, and can run the whole pipeline when frames stop arriving.
- **a calibration library manager** (#1528), for 2.3.0: master darks, flats and bias with age, ISO, temperature
  and where each was used, stale ones flagged; DSLR darks matched by the EXIF sensor temperature.
- **an observing log** (#1529), for 2.3.0: a journal per night built from the runs (targets, gear, hours,
  conditions) and your notes, exportable.
- **idea (tier 2, effort M): optional local AI layer.** Off by default. The tools stay deterministic:
  their structured findings are the interface, and a model you already run locally (Ollama, or any
  OpenAI-compatible local server; nothing bundled, nothing sent online) only phrases them, answers "why"
  questions about a run, or turns "warmer stars, darker sky" into `finish.*` settings shown before they
  are applied. Numbers always come from the tools; no step depends on it; tests use a stand-in server.
- **a finishing view with live edits** (#1265), for 2.0.0. The aim is a basic photo editor made for
  astrophotography, for every tool's results. The first version is for deep-sky and comets: tone and colour
  sliders over a half-size preview, made from the picture just before the stretch and not from a reduced stack,
  whose noise and stars would differ. **Save** writes a full-size finish into a new stamped folder, the original
  untouched, and the settings can be saved as a finish preset and applied to other results. Every change can be undone,
  and a switch shows before and after.
- **recipes in the finishing view**, for 2.0.0, built in with it: methods from processing guides, each with
  sliders for strength. A stretch for faint detail with smaller stars (#1314), HDR for bright cores (#1315),
  the nebula and the stars processed apart (#1316) and narrowband palettes (#1317).
- **a run wizard** (#1543), for 2.0.0: at a tool's first run, and from **Guide me**, it asks where the photos
  are, whether you finish the picture in AstroProc, in another program or not at all, and whether to check the
  frames first. It fills in the Run form.
- **skipping the finish in every tool** (#1542), for 2.1.0: deepskyproc and cometproc can with the wizard;
  planetproc, solarproc, lunarproc and eclipseproc follow.
- **linear files for finishing by hand** (#1539), for 2.0.0: the docs say which linear file is untouched and
  what was done to each, and the Results tab opens it.
- **real sample photos** (#1540), for 2.0.0: **Try the sample**, the README and the guides show real, credited
  data, downloaded when asked for. The synthetic library stays for the tests. A front page that says what is
  done for you and what stays yours goes with it (#1541).
- **the finishing view, further**, for 2.1.0: curves, crop, local contrast and masks (#1504); planets, with RegiStax-style
  sliders for layers of detail (#1502); then the Sun, the Moon and eclipses (#1503).
- **export for print, wallpaper and wide-gamut screens** (#1508), for 2.1.0: 16-bit TIFFs in Display P3 or Adobe RGB with
  their profiles; pictures sized for a print at a chosen DPI with output sharpening; phone and desktop crops.
- **Later, for finished features:** a **Warnings only** filter (or a count-and-jump link) for the log, the
  same bullets for the Results tab's gear warnings and the gear-check pause message; a light theme; a
  search across all documents in the help.

## Clean-up and optimization (whole suite)

What more than one tool needs goes into astrocore, with each tool keeping only what's its own. Each
item is its own pull request, with outputs checked byte for byte before and after
(`dev/compare_runs.py`) where the results should not change.

- **Python 3.11 as the oldest supported version** (#1267), for 2.0.0. Python 3.10 no longer gets fixes. Check setup
  and setup already say that its support ends.
- **the gear record's older keys taken out** (#1295), for 2.0.0: the copies beside `"groups"` in `gear.json`,
  `session.json` and `report.json`. Earlier runs still open.
- **idea (tier 2, effort M): a small test set from real data that everyone can run.** `dev/own_results.py` compares
  results on photos that stay with their owner, so only that person can run it. What is left is a shared set: a few real frames (cropped eclipse raws, a cropped planet SER, a handful of deep-sky subs), each checked
  against saved numbers, so a change that passes the synthetic tests but hurts real results shows. **ask:** which
  frames, and where they may be stored.

- **idea (tier 2, effort M): less memory for each stacking worker.** How many frames the deep-sky and comet
  stacks work on at once is set by the free memory, and each worker process holds sums of its own. Threads
  that share one set would let a computer with little free memory use more of its cores.

## Ideas pool

One line each and not yet sorted: none is chosen. When one is picked, move it to its tool's section with
a fuller description (and, when it is agreed, its issue). A few may partly exist already.

**Medium (effort M)**

- **idea (tier 2, effort M): background extraction preview** with sample points to move by hand.
- **idea (tier 2, effort M): a collimation check** from a defocused star's rings.
- **idea (tier 2, effort S-M): sensor history**: hot-pixel counts per camera over the years.
- **idea (tier 2, effort M): a library tidy helper**: folder names that match the naming rules suggested
  with a preview; nothing moves without confirmation.
- **idea (tier 2, effort M): ISS and satellite transits of the Sun and Moon** in astroplan, from CelesTrak.
- **idea (tier 2, effort M): lunar occultations and conjunction framing** (two bodies in one field) in astroplan.
- **idea (tier 2, effort M): a shared cache of intermediate results** (calibrated frames, registrations)
  keyed by their inputs, built from `reuse_earlier_stages`.
- **idea (tier 2, effort M): accessibility**: colour-blind-safe palettes, and screen-reader labels beyond the
  icon buttons, which have them.

**Large (effort L)**

- **idea (tier 3, effort L): a wide-field and nightscape tool**: Milky Way landscapes with the sky and
  foreground stacked apart, star trails and timelapse frames.
- **idea (tier 3, effort M-L): meteor detection** in wide-field sequences (builds on the trail search, `astrocore.trails`).
- **idea (tier 3, effort M-L): science extras**: sunspot tracking across days (the Sun's rotation), lunar
  crater depths from shadow lengths, exoplanet transits, double-star measurement.
- **idea (tier 3, effort L): a spectroscopy tool**: star spectra from a slitless grating, calibrated in
  wavelength, with lines named.
- **idea (tier 2, effort L): plugins**: AstroProc finds outside tools that follow the interface spec in a plugins folder.
- **idea (tier 3, effort L): a local web view**: run progress, results and the Planner on a phone over the
  home network, with optional phone alerts (ntfy).
- **idea (tier 3, effort L): translations** of the window and the docs.
- **idea (tier 3, effort L): processing on a second computer**: queue from one, run headless on another.
- **idea (tier 3, effort M-L): workflow files**: plan, process, finish with a template and export, saved and run again.
- **idea (tier 3, effort M): combining data shared by file** from other users of one target, with their gear records.

**Code and project**

- **idea (tier 2, effort M): type checking** (pyright or mypy), one tool at a time.
- **Scripts for the release audit** (#1501): the docs checks in CI, the documented commands run as written, passages lost
  in a merge, and small faults that the tests should notice. The audit does these by hand today.
- **idea (tier 2, effort S-M): coverage in CI, and fuzz tests** for the file readers. The release audit
  can measure coverage (`dev/audit_measure.py --coverage`), and damaged and cut-short files have tests; random
  ones don't.
- **idea (tier 2, effort S): checksums for downloaded and bundled data** (maps, catalogues).
- **idea (tier 3, effort M): other ways to install** (pip, winget, Flatpak).
- **idea (tier 2, effort M): synthetic nights beyond deep-sky.** `dev/synthetic_night.py` makes deep-sky
  nights for any gear with known answers ([docs/SYNTHETIC-NIGHT.md](docs/SYNTHETIC-NIGHT.md)); the same for
  planet videos, the Sun and Moon, and comets would let contributors test those tools on gear nobody owns.

## Not planned

Outside what the suite is:

- **Capture control**: automatic framing, guiding, focusing, the plan-to-capture handoff, and switching
  from deep-sky to lucky imaging when the seeing changes mid-session. N.I.N.A., PHD2 and ASIAIR do this,
  and it needs live hardware. The suite reads their output instead (FITS headers; see the watch folder in
  *AstroProc*).
- **Meridian-flip clearance simulation**: needs a 3D model of every mount, tripod, tube and cable setup,
  and a wrong answer can damage equipment. It belongs in the capture software.
- **Dew-heater throttling and power-port control**: hardware control. (A static power-budget or
  cooling-time calculator in the Gear tab is possible but of limited use: tier 3, effort S.)
- **Gear maintenance ledger, cable-routing checklists, desiccant reminders**: not image processing.
- **Storage and NAS handoff, field-drive space alerts**: the operating system's sync tools do this.
- **A printable quick start and a larger docs-site font**: superfluous. The user guide is the quick start,
  and the site's pages can be read and printed from a browser.
- **Signed macOS and Windows downloads**: not worth the effort. Windows warns at the first start, and
  macOS needs its quarantine mark cleared once; [Installing AstroProc](docs/INSTALL.md#the-download) has the steps.
- **Online sharing of sites and recipes** (a community database): needs hosting, moderation and privacy
  care. Several local sites and exported presets share by file.
- **Phone-camera horizon mapper**: a separate mobile app. AstroProc's Site tab reads other programs' horizon
  files instead.
- **A camera clock check from the Sun's, Moon's or a planet's position** (#223): a measured position can't
  tell a wrong clock from the mount's pointing. An eclipse's contact times can, and eclipseproc uses them.
- **A vision model grading stretches**: the finishes are measured, and planetproc's truth test checks them
  against a known answer; a model's opinion adds nothing testable.
