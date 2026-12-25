# Releases

What each release of AstroProc brings, newest first. A release is one version of the whole suite. Each tool also
has a version and a changelog of its own, which has every change.

Releases up to 1.4.0 are described on the [Releases page](https://github.com/mayersjd/AstroProc/releases).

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
