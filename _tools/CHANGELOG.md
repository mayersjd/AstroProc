# Releases

What each release of AstroProc brings, newest first. A release is one version of the whole suite. Each tool also
has a version and a changelog of its own, which has every change.

Releases up to 1.4.0 are described on the [Releases page](https://github.com/mayersjd/AstroProc/releases).

## 2.0.0

- **The Finish tab:** change the look of a finished deep-sky or comet picture with sliders, and see it at once. **Save picture**
  writes it at full size into a folder of its own, beside what the run made. There are recipes for faint detail, smaller stars,
  bright cores, the nebula and the stars apart, and the colours of narrowband pictures, and a look can go on other results.
  The picture follows a slider while it moves.
- **Guide me:** a few questions in place of the form, at the first run of each tool.
- **Stacking on the graphics card,** for deep sky and with almost any card. It is off until you turn it on with the setting
  `stack.graphics_card`, and the picture is the same to within about a hundredth of its noise.
- **Photos in zip files** are read as they are. The zip stays as it was.
- **Try the sample** has real photos: a galaxy, a comet, a total solar eclipse and Jupiter.
- **Finish it yourself:** every tool lists the linear pictures that it leaves for Siril, PixInsight and the like, and deep-sky and
  comet runs can stop before the finish.
- **A run's files in three folders:** `finished` has the pictures and videos to keep and share, `linear` the stacks to finish yourself, and
  `details` what is there for checking how it went. The Results tab shows the same three, and says what each file is.
- **The Sun's and the Moon's close-ups** come out better: mosaics keep their contrast and have no bright rim, no limb is found where there is
  none, sharpening follows the picture's own detail, and a part of the Moon's disc is turned to north.
- **Darks, flats and masters in a target's folder** are used whatever date they were taken on.
- **Breaking change** in astrogui, astrocore, astroplan, cometproc, deepskyproc, eclipseproc, lunarproc, planetproc, solarproc: they
  need Python 3.11 or newer. The downloads bring their own. From the source, run setup once after updating: it makes an old
  environment again by itself, and adds a library that the tools now need to read zip files.
- **Breaking change** for scripts in astrocore, cometproc, eclipseproc, lunarproc, planetproc, solarproc: the gear record in
  `gear.json`, `session.json` and `report.json` holds a setup's details once, under `"groups"`, and its `format` is 2. Read
  `gear["groups"]["all frames"]["setup"]` where you read `gear["setup"]`. Earlier runs open as before.
- **Breaking change** for scripts in astrocore, cometproc, deepskyproc, eclipseproc, lunarproc, planetproc, solarproc: a run's files are in the
  folders `finished`, `linear` and `details`. `final.png` is now `finished/final.png`, and `report.json` is `details/report.json`; each
  tool's changelog names more, and the interface page has the rule. Earlier runs stay as they are, open as before, and a later stage
  still works on them.
- **Results change** in astrocore, cometproc, deepskyproc, eclipseproc, lunarproc, planetproc, solarproc:
  - deep sky and comets: noise reduction keeps the detail in the bright parts of nebulae, galaxies and comets, and nights
    without darks, or with darks that miss some hot pixels, have cleaner stacks. Run again from the calibrate stage;
  - deep sky: a nebula or galaxy that fills the whole picture is no longer taken for sky, and its faint outer parts come out brighter;
    the brightest star and the stars at the picture's edge no longer keep a ring of colour. Run deepskyproc again from its finish stage;
  - deep sky: where a flat leaves a strip along an edge, it is taken away in more cases. Run deepskyproc again from its integrate stage;
  - deep sky: targets with darks, flats, bias frames or ready-made masters of another date in their own folder get them now. Run
    deepskyproc again from its first stage;
  - comets: parts of the tail, and the sky at the corners, are no longer left out with the stars, stars have no grainy disc round
    them, and fewer good photos are left out for a faint comet. Run cometproc again from its first stage;
  - comets in a folder that holds several, such as `Comet photos`: each is now processed by itself. Run cometproc again from
    its first stage;
  - total solar eclipses: the exposures are lined up on the Sun on eclipses where the corona alone didn't show how the camera
    stood, and the streamers look has no dark band beside the Moon and is less bold far from it. Run eclipseproc again from its
    `hdr` stage;
  - the Sun and the Moon: close-ups and mosaics, as above, and sunspots that keep their penumbra on a close-up without the limb. Run
    solarproc and lunarproc again from their process stage, and from scan for FITS files without a date in their header;
  - every tool's JPEGs, by a level or two of 255: smooth parts show no contour lines.

  Your earlier results stay as they are.

## 1.9.0

- **Results change** in astrocore, astroplan, cometproc, deepskyproc, eclipseproc:
  - mono cameras: nights taken through filters are sorted by filter, where every filter went into one grey picture before,
    and the camera's full detail is kept, in eclipse and comet pictures too. Run them again from the first stage;
  - deep sky and comets: a camera with amp glow, when a dark of another exposure is scaled to the lights' and darks of two or
    more exposures are at hand. Run again from the calibrate stage;
  - deep sky and comets: bright nebulae and comets lose a faint pattern of horizontal streaks, most of all through an
    H-alpha filter. Run again from the stack stage;
  - deep sky: the labelled chart, the sky coordinates in the files and, a little, the colours that Gaia's stars set, for a
    lens with distortion. Run deepskyproc again from its finish stage;
  - comets: the places where stars were taken out look like the sky around them, where they had a faint pattern. Run
    cometproc again from its finish stage;
  - lunar eclipses: the planner's chart shows the Moon touching the shadow's edge at each contact. The times were right.

  Your earlier results stay as they are.
- **Mono cameras:** one night taken through several filters becomes one colour picture: LRGB or RGB, and HOO or SHO from
  narrowband filters. Each filter is calibrated with its own flats, and its own picture is kept in grey.
- **Dual-band filters:** a colour camera's picture through one is also saved as its H-alpha and its OIII apart, and as an HOO
  picture whose stars keep their natural colours. Name the filter in the Gear tab to get them.
- **Mosaics:** the panels of a large target are joined into one picture without seams, with the setting
  `integrate.mosaic`. It is off until you switch it on, and a hint says when a night's frames point at several places.
- **Sharp labels to the corners:** the plate solve follows the lens's own distortion, so names on the charts sit on their
  objects out to the corners.
- **Darks of another exposure:** the glow that some cameras have in a corner no longer comes back when a dark is scaled.
  Take darks of two exposures or more for it.

## 1.8.0

- **Results change** in astrocore, astroplan, cometproc, deepskyproc:
  - eclipse plans: the start and end of totality now follow the Moon's real mountains and valleys, which can end it several
    seconds sooner than a smooth Moon would. A plan you made before for an eclipse to come should be made again;
  - eclipses ahead: some were missed at sites whose time zone is far from UT, such as the total one of July 2028 from
    Sydney. List them again there;
  - numbered comets, such as 12P or 24P: the planner can plan them, and cometproc gets their position and motion. Run
    cometproc again from the start for such a comet;
  - deep sky: a target taken through more than one telescope or lens now becomes one picture when you ask for it with
    `integrate.across_optics`, which found no match before. Run deepskyproc again from its integrate stage;
  - 52 deep-sky objects that the planner listed but couldn't plan are found by their names, among them the Large
    Magellanic Cloud.

  Your earlier results stay as they are.
- **Where to go for an eclipse:** the Planner shows its path on a map and compares places: when totality starts, how long it
  lasts and how high the Sun stands.
- **To print:** a target's best night, or an eclipse's shooting plan, as a PDF that can be read under a red light.
- **Prepare for a trip:** the Planner fetches ahead what a place without internet will need, and lists what is still
  missing.
- **The Moon's features:** when a crater, valley or range is well lit from your site, and what is on the Moon's day-night line
  on a night.
- **The night's weather:** cloud, dew and wind hour by hour in the Planner, and your sites side by side. It is off until you
  switch it on, because the forecast service gets your site's rough position.
- **Check setup** says which star database ASTAP needs for each of your gear setups.

## 1.7.0

- **Updating from now on:** this is the first version that can update itself, with **Help ▸ Update AstroProc…**. It asks
  first, keeps the version before, and can go back to it. Update to 1.7.0 itself by hand once more.
  [How to update](https://github.com/mayersjd/AstroProc/blob/main/_tools/docs/INSTALL.md).
- **Results change** in astrocore, cometproc, deepskyproc:
  - deep sky: finished pictures of raw frames with colours from Gaia. Run deepskyproc again from its finish stage;
  - deep sky: pictures that combine several nights, when one night's stars are clearly redder or bluer than the
    others'. Run deepskyproc again from its integrate stage;
  - deep sky and comets: the labelled charts, the capture advice, the session health report and the optics history. The
    finished comet pictures stay the same.

  Your earlier results stay as they are.
- **Truer colours:** photometric colour is steadier, and corrects for a light-pollution filter that your gear setup
  names, when the stars show that it was in use. A night with a lower target or some haze is matched to the others in
  each colour.
- **What is in your picture:** click an object in a finished deep-sky or comet picture to see its name, type, size and
  magnitude. Charts also label named stars, more nebulae, and the asteroids and comets that were passing.
- **Planets:** each result says how fine a detail in it can be trusted. Jupiter's moons and their shadows are named on an
  extra picture.
- **Capture advice** says when the target stood low, and when it stands higher.
- **Gear:** the built-in lists are more than twice as long, now with smart telescopes as ready-made setups. The Gear tab
  shows a filter's light curve, and the planner's framing view shows what the filter does to a target's colours.
- **Settings:** a setting that does nothing because of another one is greyed and says which, and a number outside its usual
  range is marked.
- **The sample library:** its results say that they are synthetic, and its nebula is plate-solved when ASTAP is installed.
- **Eclipses:** the three time-lapse videos are written at the same time, where the computer has room for it.

## 1.6.0

- **Breaking change** in astrogui: the one-click setup moved from the top of the AstroProc folder into a folder for
  each system: `Windows\setup.bat`, `macOS/setup.command` and `Linux/setup.sh`. If you use the source, run it once
  from there after `git pull`, which also builds the program again. Change any shortcut or script of your own that
  ran the old one. [How to update](https://github.com/mayersjd/AstroProc/blob/main/_tools/docs/INSTALL.md).
- **Results change** in astrocore, cometproc, deepskyproc, eclipseproc, planetproc:
  - comets: nearly every picture. Run cometproc again from its first stage;
  - deep sky: combined pictures whose flat left a strip along an edge, pictures finished with deconvolution, nights
    with ready-made masters or mixed calibration folders, and FITS or XISF lights stored as numbers from 0 to 1. Run
    deepskyproc again from its first stage;
  - solar eclipses: the streamers look, the diamond-ring pictures, the time-lapses, and the times written on pictures
    and in the health report. Run eclipseproc again from its first stage;
  - planets: finished pictures of very soft discs, and of clean stacks with much fine detail. Run planetproc again
    from `process`.

  Your earlier results stay as they are.
- **Comets:** nights with a bright comet, a rich star field, good guiding or N.I.N.A.'s file names now work, where good
  frames or stars were dropped before. The brightest stars are back in the composite, stars in the coma no longer draw
  streaks through the comet, and an uneven sky no longer looks like a second tail.
- **Deep sky:** a target taken through more than one telescope or lens can become one picture, with the close-up
  blended into the wide field (off by default). A plate-solved stack opens in Siril or PixInsight already placed on
  the sky. Ready-made calibration masters, as PixInsight writes them, are used.
- **Eclipses:** time-lapses use more of your photos, without the coloured specks and tints near totality, and show the right
  time in zones that are half or a quarter of an hour off.
- **The window:** an overview of the whole library, with what was never processed or was made by an older version. A
  look at the disk space that results take, and a reason with a suggested setting when a picture looks wrong. Night
  mode in red, **Export for posting…** with a caption, and a notice when a run finishes, pauses or fails.
- **Updates and removal:** the window says when a newer AstroProc is out. It asks GitHub once a day, and a setting
  turns that off. An uninstaller sits beside the setup, and leaves your photos and results alone.
- **The planner:** a list of the coming weeks' highlights for your site: close pairs, oppositions, meteor showers,
  eclipses and bright comets.
- **Speed:** stacking spends less time on finding outliers, on banding and on handing work between processes, and
  calibration is planned on several cores.
- **Python 3.10** works with every 1.x release. AstroProc 2.0.0 will need Python 3.11 or newer.

## 1.5.0

- **Updating:** if you use the source, run the setup again after `git pull`, because several tools need packages that
  they didn't before. A new download offers to set up the tools when it first starts.
  [How to update](https://github.com/mayersjd/AstroProc/blob/main/_tools/docs/INSTALL.md).
- **Results change** in astrocore, cometproc, deepskyproc, eclipseproc, lunarproc, planetproc, solarproc: nearly every
  picture. Stars, colours and backgrounds in deep-sky and comet pictures; the sharpening, colour and combining of
  planets; the corona, the composite and the time-lapses of eclipses; the alignment of the Sun's and the Moon's
  stacks. To get the new results, run a tool again from its first stage. Your earlier results stay as they are.
- **Deep sky and comets:** stars no longer double toward the edges when nights were framed differently, the finished
  sky is cleaner, stars keep their real colours, and dust from an old flat is repaired. New and off by default:
  drizzle, sharpening from the stars' own shape, starless and stars-only pictures, a synthetic flat, two more
  stretches and more ways to reject outliers. XISF frames are read.
- **Planets:** the sharpening now follows how blurred the capture really is. Combined and derotated results allow
  for a camera that was turned between captures (to add a Barlow, say) and for captures with different exposures.
  Several nights of Mars can be combined.
- **Eclipses:** a video of the whole solar eclipse with totality in real time, finished diamond-ring pictures, a third
  corona look, and a cleaner edge round the Moon. Short lenses, fixed tripods, annular eclipses with a small Sun, and
  sets of only JPEG, TIFF, PNG, FITS or XISF pictures now work. A lunar eclipse can show Earth's shadow.
- **The Sun and the Moon:** H-alpha and Ca-K finishes, a sunspot report and time-lapses of the Sun. Earthshine from a
  crescent's bracketed exposures, and the named features near the Moon's terminator.
- **The window:** a results gallery, a file viewer, a frame browser to accept or reject frames, and a comparison of two
  runs. **Add photos…** copies a camera card into the right folders. The queue can be paused, reordered and started at a
  set time, and the computer stays awake while it works.
- **The planner:** a horizon profile for each site, a filter for targets that fit your field, and the longest exposure
  without tracking.
- **Speed:** the tools use most of the processor and the memory by default, and leave some of both for your other
  programs.
