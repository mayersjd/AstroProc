# Releases

What each release of AstroProc brings, newest first. A release is one version of the whole suite. Each tool also
has a version and a changelog of its own, which has every change.

Releases up to 1.4.0 are described on the [Releases page](https://github.com/mayersjd/AstroProc/releases).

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
