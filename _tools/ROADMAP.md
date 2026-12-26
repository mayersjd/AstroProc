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

The current direction is a suite that is easy to try and to contribute to. Best first; each is described
in the section named.

1. **The items chosen for 1.6.0**, listed in the
   [1.6.0 milestone](https://github.com/mayersjd/AstroProc/milestone/1). The speed work is measured with
   `dev/benchmark.py`.
2. **The other agreed items**: the lines below with an issue number and no status word. Some wait for data or
   a computer the maintainer doesn't have, which makes them the best place to help: a comet night from a
   colour camera (#309, *cometproc*), H-alpha and Ca-K (#36, *solarproc*), and other cameras' raw files (#34,
   *eclipseproc*).

**1.7.0** comes after 1.6.0: an update button (#1280, *AstroProc*), truer colours and a filter preview, a better
sample library, and the groundwork for 2.0.0. Its items are in the
[1.7.0 milestone](https://github.com/mayersjd/AstroProc/milestone/3).

**1.8.0** comes after 1.7.0 and is about the planner: eclipse trips (#1297, *astroplan*), printable plans, working
offline, weather and the Moon. Its items are in the [1.8.0 milestone](https://github.com/mayersjd/AstroProc/milestone/4).

**1.9.0** comes after 1.8.0 and is about filters and wide fields: dual-band colour data (#1306, *deepskyproc*),
mono narrowband, the lens's distortion in the plate solve, a mosaic mode and amp glow. Its items are in the
[1.9.0 milestone](https://github.com/mayersjd/AstroProc/milestone/5).

**2.0.0** comes after 1.9.0 and is led by the **finishing view** (#1265, *AstroProc*) and **GPU stacking** (#1266,
*astrocore*). The view has recipes from processing guides built in (#1314 to #1317, *AstroProc*). Its
[milestone](https://github.com/mayersjd/AstroProc/milestone/2) has the rest.

After those, the other tier 2 ideas. No tier 1 idea is waiting to be chosen.

## The whole suite

- **idea (tier 2, effort M): a Python interface for scripts.** A documented entry point over the
  commands (`astrocore.api`, with the `info` and `--json` events as its types), as Siril's Python
  scripting offers, so people can chain tools and their own steps without parsing output. The reverse of
  *plugins* in the *Ideas pool*: that is outside tools in AstroProc, this is AstroProc inside other
  code.
- **idea (tier 3, effort S): a macOS download for Intel Macs.** The download is built for Apple silicon; an
  Intel build needs a second runner. Until then an Intel Mac uses the source.
- **ask (effort M): default processing settings, by target, by gear setup, or both?** Suggestion: both,
  as layers, each overriding the one before: tool defaults, then your own defaults, then the **gear
  setup**, then the **target**, then the run's command line. Gear holds what depends on the equipment
  (noise reduction, star reduction, the stretch for short exposures); the target holds what is a matter
  of taste for that object (saturation, how bright the sky is). Today only cometproc has a settings file
  per target folder (`cometproc.json`); the gear layer would sit in the gear file. Every `report.json`
  already lists the options a run used; it should also say which layer each came from, so a result can
  be reproduced. A layer could point to a finish preset (deepskyproc's `preset` command saves them); the
  **finishing view** (see *AstroProc*) is where one would be made by eye.
- **a library overview** (#1248). Which folders have never been processed, which were
  last processed by an older tool version (every run is stamped with its version), and a **Process what
  is new** button that queues them. Reads the library and `_processed`; changes nothing.
- **disk use by target** (#1252). `_processed` only grows, since runs are never
  overwritten. A view of how much space each target, tool and run takes.
- **ask (effort S): older runs archived**, after the view above. A zip saves space only when the originals are
  removed, and the tools never delete anything today.
- **a sample library that says it is synthetic** (#1282), in the guides' pictures and captions, the Results tab
  and the library's own folder; and **a brighter sample Jupiter** with natural contrast (#1281).
- **capture advice that says when a target was low in the sky** (#1287). Low targets are dimmer, redder and
  blurrier; neither the advice nor the session health report mentions the target's height today.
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

- **GPU stacking, with WebGPU** (#1266), for 2.0.0; the finish later. The heavy steps run on the graphics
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
- **a faster row-banding correction** (#1263), which runs each time a frame is loaded.
- **more gear in the database** (#1283): filters in more sizes and from more makers, telescopes and Dobsonians,
  smart telescopes, mounts and accessories. Every entry needs a source that shows its numbers.
- **light curves for filters and cameras** (#1284): how much of each colour they pass or record, with the source of
  each curve. The filter preview (#1285, *astroplan*) and star colours from the camera's own response (#1290,
  *deepskyproc*) both need them.
- **idea (tier 3, effort L): live incremental stacking.** The stacks take two or three passes with
  leave-one-out clipping; an incremental stack needs a different algorithm and gives a worse result.
  The watch folder in *AstroProc* gets most of the benefit.
- **idea (tier 2, effort M): guiding gear.** Guide scopes, off-axis guiders and guide cameras as gear
  parts, so a setup can say what guides it and astroplan can rank mounts by guide scale against the
  imaging scale.
- **idea (tier 2, effort M): cooling and sensor mode.** A cooled camera's set point, gain and offset,
  and mono or colour, kept with the camera in the setup. deepskyproc would use them to match calibration
  frames (darks at the same temperature, gain and offset) and to warn when they do not match.
- **idea (tier 2, effort M): optical-train spacing check.** Adapters, extension tubes, T-rings, filter
  wheels and the reducer's `backfocus_mm` add up to the real back focus. Warn in the Gear tab and in
  astroplan when the sum is off the value in the gear list (105 mm for the EdgeHD 8's reducer, 146 mm for
  the larger EdgeHDs', 55 mm for most refractors'). Needs the spacing parts as accessories first.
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

- **result diagnostics, "why does my image look like this?"** (#1249, also cometproc).
  Rules over the finish report and the linear image: black point clipped, a gradient left, banding left,
  a colour cast in the sky, bloated stars. Each finding names the `finish.*` setting to change and offers
  a finish-only re-run. Same findings format as the session health report.
- **idea (tier 2, effort M-L): finish like this reference.** The `fit` commands of planetproc, solarproc
  and lunarproc learn a finish from a picture processed by hand. For deep-sky: fit the existing `finish.*`
  options (stretch, saturation, sky level, star colour amount, noise) to a hand-processed picture of the
  same target, then finish new targets in that style, from statistics only: no generative recolouring, and
  the linear data stay untouched.
- **known objects in your picture** (#1291, also cometproc). After a plate solve, label
  known asteroids and comets (astroplan's JPL orbit lists, marked approximate), named stars, and more
  catalogues than NGC, IC and Messier (Sharpless, LDN, Barnard, Abell; each needs a licence check like
  OpenNGC's), written into `report.json` so AstroProc can show details on click.
- **nights matched colour by colour** (#1286). Integrate brings each night to the reference with one brightness
  factor, so a night shot through more air or haze leaves its redder colour in the combined picture.
- **a mosaic mode of integrate** (#1309), beside its one-scale and inset modes across optics
  (`integrate.across_optics`): panels placed from their plate solutions and their stars, brightness and gradients
  matched, seams blended at every scale, and the panels' flats checked for mismatch before blending.
  `astrocore.mosaic` has the matching and the blending, for the Sun's and Moon's close-ups today. The mosaic
  planner is in *astroplan*.
- **idea (tier 2, effort M): smart-telescope data (Seestar, DWARF and the like).** Registration already
  allows field rotation, the finish crops to the depth-aware field, and FITS subs are read. Missing:
  their FITS header quirks, field-rotation edges checked on real
  frames, and short-sub defaults. Needs a few real nights. Their gear entries come with #1283.
- **idea (tier 2, effort M): projects and return reminders** (with astroplan and AstroProc). A small
  project file per target with a goal in hours; progress from what `_processed` holds; astroplan says
  when a target you started comes back into a good window. Hours per filter wait for the tools to read
  the filters.
- **the lens's distortion in the plate solve** (#1308, also *astrocore*). Fit a SIP polynomial to the plate solve
  and write it with the WCS in the FITS output, for integrate's modes across optics and the mosaic mode (#1309),
  where panels share few stars. Aligning frames and nights already follows the distortion from their own stars.
  Siril 1.4 and APP do both.
- **amp glow kept apart when a dark is scaled** (#1312, also *astrocore*). A dark of another exposure or
  temperature is already scaled, and its dark current fitted to each light. Amp glow doesn't follow the
  dark current, so it needs a part of its own. Pairs with *cooling and sensor mode* in *astrocore*, which
  would choose a matching dark first.
- **spectrophotometric colour (SPCC style)** (#1290, also cometproc). A prototype comes first, and the item is
  dropped if a target's colours with and without a light-pollution filter don't come closer together. A colour fit
  that uses the camera's sensitivity curve and the filter's passband, so a narrow filter or a modified camera gets
  a true colour balance. PixInsight SPCC and, since 1.4, Siril's. Needs the light curves (#1284, *astrocore*).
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
- **dual-band colour-camera data** (#1306). H-alpha and OIII channels separated from a colour camera shot through
  a dual-band filter (named in the gear file), a HOO or similar palette, and the stars' colour kept natural.
  Siril, APP and Seti Astro Suite do this. Separating the two lines well needs the light curves (#1284,
  *astrocore*).
- **mono cameras and narrowband filters** (#1307). Frames grouped by filter and stacked without demosaic, the
  filters' stacks combined as LRGB or a narrowband palette, and star colours restored from Gaia so the stars do
  not go magenta. Public raw frames to check it with are listed in the issue.
- **Later, for finished features:** the session health report's elongation direction (the inventory
  measures no angle yet), a chart of the whole timeline (today only star size and temperature have one),
  the findings in the Results tab's summary (today they are a file that opens from there), a roll-up of a
  planet night's captures and of combined results, and eclipseproc's drift measured from the disc's centre.

## cometproc

Comet features are tested on synthetic nights; crops of real frames of a bright star serve as regression
data for telling a comet from a star.

- **the first real comet night** (#309). Two nights of public frames (a mono camera on a telescope, credited in
  `DATA-CREDITS.md`) run from start to finish, with ASTAP, Horizons and Gaia. Left: the faults they showed that
  are still open (listed in the issue), the magnitudes and Afρ against published values, and a night from a
  colour camera or a lens.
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
- Also shared with deepskyproc: result diagnostics and known objects in the picture (see *deepskyproc*).

## planetproc

- **idea (tier 2, effort M): OPAL curves per filter** for mono cameras with colour or IR filters, and Mars's curve from a
  colour map rather than its bolometric albedo.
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
- **idea (tier 2, effort M): Saturn's rings and the atmosphere's dispersion in the truth test**, the two parts of the
  faithful finish it hasn't checked (the limb fit with rings; the dispersion smear correction).
- **show what's trustworthy** (#1292). In the index and report: the finest scale the data support for each
  result (the faithful finish's supported cut-off) and a map of where the noise wins, so "is this detail
  real?" has an answer on the page.
- **idea (tier 2, effort S): the faithful finish as the default**, or both styles written side by side. It is
  marked experimental today; the README says what would settle it.
- **moons and shadows labelled** (#1293). Jupiter's moons and their shadow transits from the ephemeris, as
  an overlay; also a check of the image's orientation.
- **idea (tier 2, effort M): derotation of the video frames before stacking,** so a long capture stacks
  without smear (and an alt-az mount's field rotation is removed the same way), not only a night's
  stacks as today. WinJUPOS derotates videos.
- **idea (tier 2, effort S-M): a WinJUPOS export.** The fitted disc outline, orientation and capture
  time written in WinJUPOS's image-measurement form, so a result can go straight into its maps and the
  JUPOS database. Check the file format's licence and documentation first.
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

- **eclipse trips** (#1297): the path of a coming eclipse, its centre line and limits, totality's length along it,
  and several places side by side, worked out offline. In time for the total solar eclipse of 2 August 2027.
- **the Moon's real edge in the eclipse plans' contact times** (#1298), as eclipseproc has it
  (`astrocore.lunarlimb`). Near the path's edge totality can end several seconds sooner than for a smooth Moon.
- **printable shooting plans** (#1299): an eclipse or target plan as a one-page PDF to take outdoors.
- **prepare for a trip** (#1300): the positions, orbit lists and sky images for a place and dates fetched ahead,
  and a list of what is still missing, so that the planner works with no network.
- **a weather forecast in the Planner** (#1301), for your saved sites: cloud, humidity, dew and wind through the
  night. Off until switched on, because it sends a rounded position to a forecast service.
- **the Moon's features** (#1302): when a crater or valley is near the line between day and night, and when the
  Moon tips a feature at its edge into view.
- **idea (tier 2, effort M): site conditions: measured sky brightness, and expected star size.** (a) Sky brightness
  in magnitudes per square arcsecond, measured from plate-solved stacks with the Gaia zero point, logged per site:
  a Bortle class without a light-pollution map. (b) The expected star size for a night from the optics history
  against the forecast (#1301).
- **a highlights calendar** (#1251). A look ahead of 30 to 60 days (`astroplan
  highlights`, a view in the Planner tab): close pairs of the Moon and planets, oppositions, greatest
  elongations, bright comets, meteor peaks, each with "Plan this". Satellite passes need orbital
  elements from CelesTrak: optional, later.
- **how a filter changes the target's colours** (#1285), in the framing view: the picture without and with the
  filter, marked approximate because a survey picture has three colours and not a spectrum, beside the filter's
  exact curve. Needs the light curves (#1284, *astrocore*).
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
- **idea (tier 2, effort M): watch folder and unattended runs.** AstroProc watches the folder a capture
  program (N.I.N.A., ASIAIR, SharpCap) writes to, runs the inventory on new frames as they land so bad
  ones show with their reasons by morning, and can run the whole pipeline when frames stop arriving.
- **idea (tier 2, effort M): optional local AI layer.** Off by default. The tools stay deterministic:
  their structured findings are the interface, and a model you already run locally (Ollama, or any
  OpenAI-compatible local server; nothing bundled, nothing sent online) only phrases them, answers "why"
  questions about a run, or turns "warmer stars, darker sky" into `finish.*` settings shown before they
  are applied. Numbers always come from the tools; no step depends on it; tests use a stand-in server.
- **settings that say their range and what they depend on** (#1288). `info` gives neither today. The Settings tab
  could then grey a row that does nothing because of another setting, with the reason, and the finishing view
  needs the ranges for its sliders.
- **Check setup names the star database** (#1303) that ASTAP needs for your gear's fields, and says how to get it.
- **an update button** (#1280) that updates a clone or a download, keeps your own files, and can go back.
- **a finishing view with live edits** (#1265), for 2.0.0. The aim is a basic photo editor made for
  astrophotography, for every tool's results. The first version is for deep-sky and comets: tone and colour
  sliders over a half-size preview, made from the picture just before the stretch and not from a reduced stack,
  whose noise and stars would differ. **Save** writes a full-size finish into a new stamped folder, the original
  untouched, and the settings can be saved as a finish preset and applied to other results.
- **recipes in the finishing view**, for 2.0.0, built in with it: methods from processing guides, each with
  sliders for strength. A stretch for faint detail with smaller stars (#1314), HDR for bright cores (#1315),
  the nebula and the stars processed apart (#1316) and narrowband palettes (#1317, after #1306 and #1307).
- **ask (effort L): the finishing view, further.** After the first version: noise controls, more edits
  (curves, masks, crop, local contrast), and the other tools, with RegiStax-style wavelet layer sliders for
  planets. **ask:** the order.
- **a folder for each system's scripts** (#1275): setup moves into `Windows`, `macOS` and `Linux`, and a download
  carries only its own.
- **an uninstaller** (#1264), in those folders, that never touches photos or results, and a page that says how to
  remove AstroProc.
- **a red night mode** (#1253) for the window, for using the Planner at the telescope.
- **Later, for finished features:** a **Warnings only** filter (or a count-and-jump link) for the log, the
  same bullets for the Results tab's gear warnings and the gear-check pause message; a light theme; a
  search across all documents in the help.

## Clean-up and optimization (whole suite)

What more than one tool needs goes into astrocore, with each tool keeping only what's its own. Each
item is its own pull request, with outputs checked byte for byte before and after
(`dev/compare_runs.py`) where the results should not change.

- **Python 3.11 as the oldest supported version** (#1267), for 2.0.0. Python 3.10 no longer gets fixes. 1.6.0 says
  that its support ends (#1294).
- **the gear record's older keys taken out** (#1295), for 2.0.0: the copies beside `"groups"` in `gear.json`,
  `session.json` and `report.json`. Earlier runs still open.
- **runs compared within a tolerance** (#1289), which GPU stacking needs, and a check of real stacks whose photos
  and numbers stay on your own computer.
- **screenshot tests of the window** (#1304): each tab at a few sizes and scales, against saved pictures, in place
  before the finishing view changes shared parts of the window.
- **idea (tier 2, effort M): a small test set from real data that everyone can run**, after the private check above
  (#1289). A few real frames (cropped eclipse raws, a cropped planet SER, a handful of deep-sky subs), each checked
  against saved numbers, so a change that passes the synthetic tests but hurts real results shows. **ask:** which
  frames, and where they may be stored.

- **idea (tier 2, effort M): less memory for each stacking worker.** How many frames the deep-sky and comet
  stacks work on at once is set by the free memory, and each worker process holds sums of its own. Threads
  that share one set would let a computer with little free memory use more of its cores.
- **faster runs, with the same results.** Where the time goes in full runs on a computer with many cores, the
  largest gain first:
  - the outlier test in a stack's second pass, on fewer rows at a time (#1200, *astrocore*);
  - the stacking workers' sums handed back through shared memory, and one pool for all groups (#1201, *astrocore*);
  - steps that don't need each other at the same time: the videos, the contact pictures, the Moon's direction
    (#1202, *eclipseproc*);
  - the calibration planned on several cores (#1203, *astrocore*).

## Ideas pool

One line each and not yet sorted: none is chosen. When one is picked, move it to its tool's section with
a fuller description (and, when it is agreed, its issue). A few may partly exist already.

**Medium (effort M)**

- **idea (tier 2, effort M): a calibration library manager**: master darks, flats and bias with age, ISO,
  temperature and where each was used, stale ones flagged; DSLR darks matched by the EXIF sensor temperature.
- **idea (tier 2, effort M): background extraction preview** with sample points to move by hand.
- **idea (tier 2, effort M): an observing log**: a journal per night built from the runs (targets, gear,
  hours, conditions) and your notes, exportable.
- **idea (tier 2, effort M): a collimation check** from a defocused star's rings.
- **idea (tier 2, effort S-M): sensor history**: hot-pixel counts per camera over the years.
- **idea (tier 2, effort S-M): a seeing log for planets**: the seeing measured in each capture (in its
  `report.json` today) over nights.
- **idea (tier 2, effort M): a library tidy helper**: folder names that match the naming rules suggested
  with a preview; nothing moves without confirmation.
- **idea (tier 2, effort M): ISS and satellite transits of the Sun and Moon** in astroplan, from CelesTrak.
- **idea (tier 2, effort M): lunar occultations and conjunction framing** (two bodies in one field) in astroplan.
- **idea (tier 2, effort M): a shared cache of intermediate results** (calibrated frames, registrations)
  keyed by their inputs, built from `reuse_earlier_stages`.
- **idea (tier 2, effort M): wide-gamut output**: 16-bit TIFFs in Display P3 or Adobe RGB, with their profiles.
- **idea (tier 2, effort S-M): print and wallpaper export**: sized for a print at a chosen DPI with output
  sharpening, and phone and desktop crops.
- **idea (tier 2, effort M): accessibility**: colour-blind-safe palettes, and screen-reader labels beyond the
  icon buttons, which have them.

**Large (effort L)**

- **idea (tier 3, effort L): a wide-field and nightscape tool**: Milky Way landscapes with the sky and
  foreground stacked apart, star trails and timelapse frames.
- **idea (tier 3, effort M-L): meteor detection** in wide-field sequences (builds on the trail search, `astrocore.trails`).
- **idea (tier 3, effort L): planet maps**: cylindrical maps of Jupiter from derotated captures, and turning
  globes. (`planetproc nights` draws Mars's map.)
- **idea (tier 3, effort M-L): science extras**: sunspot tracking across days (the Sun's rotation), lunar
  crater depths from shadow lengths, exoplanet transits, double-star measurement.
- **idea (tier 3, effort L): a spectroscopy tool**: star spectra from a slitless grating, calibrated in
  wavelength, with lines named.
- **idea (tier 2, effort L): plugins**: AstroProc finds outside tools that follow the interface spec in a plugins folder.
- **idea (tier 3, effort L): a local web view**: run progress, results and the Planner on a phone over the
  home network, with optional phone alerts (ntfy).
- **idea (tier 3, effort L): translations** of the window and the docs.
- **idea (tier 3, effort L): processing on a second computer**: queue from one, run headless on another.
- **idea (tier 3, effort M): what would my gear capture?** A simulated result in the framing preview, at the
  setup's resolution, seeing and noise.
- **idea (tier 3, effort M-L): workflow files**: plan, process, finish with a template and export, saved and run again.
- **idea (tier 3, effort M): combining data shared by file** from other users of one target, with their gear records.

**Code and project**

- **idea (tier 2, effort M): type checking** (pyright or mypy), one tool at a time.
- **idea (tier 2, effort S-M): coverage in CI, and fuzz tests** for the file readers. The release audit
  measures coverage (`dev/audit_measure.py --coverage`), and damaged and cut-short files have tests; random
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
