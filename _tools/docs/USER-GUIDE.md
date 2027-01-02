# AstroProc user guide

This guide takes you from a fresh install to your first results: sample photos, then your own
photos. It uses AstroProc's window throughout. Every tool can also run from the command line; each
tool's guide shows how.

**Before you start:** install AstroProc and let it set up its tools, as [Install](INSTALL.md)
says. The words this guide uses are explained in the [glossary](GLOSSARY.md).

You can read this guide, and every other, inside AstroProc: choose **Help ▸ User guide**, or press F1.

## 1. Try the sample photos

Choose **Help ▸ Try the sample…**, or **Try the sample** on the last step of the tour. It offers small sets of
**real photos**, and a synthetic sample that needs no download:

| Sample | What is in it | Tool | Download |
|---|---|---|---|
| The Whirlpool Galaxy (M51) | 24 photos of 5 minutes through red, green and blue filters, with a master dark and master flats, from a mono camera | Deep-sky processing | 28 MB |
| Jupiter | 400 frames of video, from a colour planetary camera | Planetary processing | 23 MB |
| The total solar eclipse of 8 April 2024 | 74 photos, from the first partial phases to the last, with darks, flats and bias frames, from a DSLR | Eclipse processing | 59 MB |
| Comet C/2022 E3 (ZTF) | 30 photos of 60 s, with a master dark and a master flat, from a mono camera, so the pictures are grey | Comet processing | 51 MB |
| Synthetic sample | Made-up photos of a nebula | Deep-sky processing | none |

Pick one and press **Download and run**. When the run ends, the **Results** tab shows what it made. Your library, gear
and site are not touched: each set is kept in AstroProc's own folder, with the gear that took it [[1](#ref-astrogui-try-sample)].

- **The download** comes from AstroProc's releases on GitHub, is checked, and is needed only once. Without a connection, the
  synthetic sample is offered instead [[2](#ref-astrogui-real-samples)].
- **Jupiter and the eclipse** were taken through a telescope of 90 mm aperture, the galaxy and the comet through one of 254 mm. They are cropped,
  and all but Jupiter's are also made smaller, so the results are smaller than your own will be.
- **They are as they were taken,** so a run can warn about them. Thin cloud passed during the eclipse, for one.
  The warnings say what they mean and what to do next time. Only the galaxy's and the comet's hot pixels were taken out.
- **The photos have a licence** that lets you share them, and pictures made from them, as long as you name the photographer.
  AstroProc marks the results **Sample photos** and puts the credit in the caption that **Export for posting…** writes.
- **To finish the galaxy yourself,** open its result in the **Finish** tab.

![Finished pictures of real photos: the Whirlpool Galaxy, Jupiter and the solar corona](images/real-results.jpg)

![The phases of the total solar eclipse of 8 April 2024, from the first to the last](images/real-eclipse.jpg)

![Comet C/2022 E3 (ZTF): its bright head, a broad dust tail and a thin gas tail to the right, among stars](images/real-comet.jpg)

*What the tools make from the real sample photos, with their own settings. Photos: Jupiter and the eclipse by Joshua Mayersky; the
[galaxy](https://erellaz.com/moana/open-datasets/m51-the-whirlpool-galaxy/) and the [comet](https://erellaz.com/moana/open-datasets/comet-c2022-e3-ztf/) by the Moana Project. All [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), cropped.*

### The synthetic sample library

AstroProc also comes with a **synthetic** sample library: made-up photos of a nebula, Jupiter, the Moon, the
Sun, a total solar eclipse and a comet. Every picture in it was made by a script with a known
answer, so you can see whether a tool did its job. None of it is a real photo [[3](#ref-sample_data-make_sample_data-2)].

The synthetic sample isn't stored as photos: a script makes them, the same every time, the first time they're
needed, which takes a few seconds for each target. Wherever AstroProc shows a result made from them, it says
**Synthetic sample**: in the Results tab, in the pictures below, and in the caption that **Export for
posting…** writes [[4](#ref-astrogui-synthetic-sample)].

**In the window,** the synthetic sample of **Try the sample** is its nebula. If the free program
ASTAP is installed, the run also finds where in the sky the picture is, and draws a chart of it [[5](#ref-astrogui-sample-solve)].

**Another tool on the synthetic sample:** in the `_tools` folder, run

| System | Command |
|---|---|
| Windows | `deepskyproc\.venv\Scripts\python.exe sample_data\run_samples.py --only lunarproc` |
| macOS and Linux | `deepskyproc/.venv/bin/python sample_data/run_samples.py --only lunarproc` |

with the name of any tool. It makes the frames that tool uses in `_tools/sample_data/synthetic-sample` and runs the tool on
them. Without `--only`, it does so for every tool. Once the frames are there, you can also pick the tool on the left,
press **Browse…** on the **Run** tab, choose `_tools/sample_data/synthetic-sample`, and press **Start** (**Run now**, when the tab
shows all its options).
The sample's cameras are not in your gear, so the tool may pause at its gear check and say so.
Press **Continue** to carry on.

What is in the synthetic library [[3](#ref-sample_data-make_sample_data-2)]:

| Folder in `_tools/sample_data/synthetic-sample` | What is in it | Tool |
|---|---|---|
| `NGC 9999 - Sample Nebula/2026-01-15` | 8 exposures of 120 s of a star field with a nebula, with darks, flats and bias frames | Deep-sky processing |
| `Jupiter/2026-01-10` | A video of 80 frames of Jupiter, and a dark | Planetary processing |
| `Moon/2026-05-26` | A video of 30 frames of the Moon, with darks and a flat | Lunar processing |
| `Sun/2026-05-01` | A video of 30 frames of the Sun with three groups of spots, with darks and a flat | Solar processing |
| `Total Eclipse/2026-08-12` | 54 raw photos from a camera on a small telescope, from the partial phases to the corona, with flats, darks and bias frames | Eclipse processing |
| `C2020 F3 NEOWISE/2020-07-18` | 23 raw photos of comet NEOWISE through a 200 mm lens, one of them under passing cloud | Comet processing |

The sample's comet moves along the real comet's path among real stars [[6](#ref-sample_data-sample_comet)], and the eclipse is the
real one of 12 August 2026, seen from Reykjavík [[7](#ref-sample_data-sample_eclipse)]. The Moon is NASA's LRO map of its surface,
turned and lit as it was from Greenwich on 26 May 2026, and Jupiter is Cassini's map, turned to the face it
showed on 10 January 2026 (its spots are where they were in 2000). The Sun has the limb darkening,
granulation, faculae and spots with a penumbra of white light, at their real sizes. The nebula is made up,
with structure at every scale and dark dust lanes, but its stars are real: the Two Micron All Sky Survey's
stars [[8](#ref-skrutskie2006)] around RA 105°, Dec +35° in Auriga. The survey measured them in infrared light, so their brightness
and colour in the photos are estimates [[9](#ref-sample_data-sample_stars)].

![Synthetic sample: the finished pictures of four tools on the sample library](images/sample-results.jpg)

![Synthetic sample: the eclipse's phase composite and corona, and the comet](images/sample-eclipse-comet.jpg)

*Synthetic samples: what the tools make from the sample library's made-up photos.*

The sample's pictures are small and plain on purpose. They show that each step works: the stack
recovers the shapes that were put into the frames, and the calibration takes out what the camera
and the optics added.

**When there's a new version.** Once a day AstroProc asks GitHub whether a newer release is out. When
one is, a line at the bottom of the window says so, with **What's new** and **Update…**, which
says what it would do and asks first; **Skip this version** hides it until the next one. Nothing about your computer or your
photos is sent, and **New versions** in **File ▸ AstroProc settings…** turns the check off
[[10](#ref-astrogui-updatecheck)].

**What an update changed.** Because the synthetic sample never changes, it shows what a new version does
differently before your own nights meet it. Run it once before you update, then once after
with `--compare`, in the `_tools` folder:

| System | Command |
|---|---|
| Windows | `deepskyproc\.venv\Scripts\python.exe sample_data\run_samples.py --compare` |
| macOS and Linux | `deepskyproc/.venv/bin/python sample_data/run_samples.py --compare` |

Each tool's new run is compared with its last run from before: the pictures whose pixels moved, the
numbers in the reports and tables that moved (a star size, a frame count), and the files that are new
or gone. Times, folders and version numbers are left out, since they always differ. The list is
printed and kept in `_tools/sample_data/synthetic-sample/_processed/sample_changes.md`. "Nothing moved" means
the update left the results as they were; anything listed is worth a look in the changelog.
`--compare-only` runs nothing and compares each sample's last two runs.

## 2. Choose your photo library

Your photo library is the folder that holds your astro photos and videos. It can be on any drive, and
it can be organised your way, as long as the folder names tell the tools what is in them:

- a deep-sky object's folder starts with its catalogue name: `M42 - Orion Nebula`, `NGC 7000`;
- planets, the Sun and the Moon: a folder on the way to the files is named after them: `Jupiter`,
  `Sun`, `Moon`;
- a comet's folder starts with its designation, such as `C2020 F3 NEOWISE`, or contains "comet";
- an eclipse's folder contains "eclipse".

A zip file named like such a folder works like the folder; you don't have to unpack it.

[Library folders](LIBRARY.md) gives each tool's rules, with examples, and where to keep darks, flats
and bias frames.

To choose it, choose **File ▸ AstroProc settings…**, and pick the folder under
*Photo library*. AstroProc asks for it on its first start. Nothing is copied or moved.

Photos still on a camera card or in a download folder? **Add photos…** in the Run tab copies them into
the library for you: you choose the files, say what they are and name the target, and it makes the
folders.

## 3. Describe your gear and your site

The tools measure your pictures in pixels. To turn that into sizes on the sky, and to check that
nothing is off, they need to know your equipment and where you are.

- **Gear tab:** add your camera and your telescope or lens, then a **setup** that puts them together,
  with any reducer, Barlow lens or filter you use. You can add several setups. Each tool works out
  which setup took each set of photos. Once you have processed some photos, the Gear tab offers any
  camera or lens they show that your gear lacks: press **Add** to take it, then **Save**.
- **Site tab:** add where you observe from. The tools use it to place the Sun, the Moon, the planets
  and eclipses in your sky. If trees or houses block part of your sky, add a horizon profile there, typed
  in or imported from another program's horizon file. The planner then counts a target behind it as
  hidden.

Both are saved in your AstroProc folder (`_tools/astro_gear.json` and `_tools/astro_site.json`),
and every tool reads them. Each save first keeps the file as it was in `_tools/_backup`, named with
the date and time, so a bad edit can be undone by copying an earlier one back; the newest five stay.

## 4. Run a tool

The first time you use a tool, the **Run** tab asks three questions: where your photos are, how you want to finish the picture, and whether you
want to check the frames first [[11](#ref-astrogui-guide)]. Then it says what will happen, and **Start** starts the run. If you finish the picture yourself, in
AstroProc or in another program, it opens for you when the run is done [[12](#ref-astrogui-ending)]. **Guide me** at the top of the tab asks the questions
again at any time.

To set everything yourself, press **Show all options**:

1. Pick the tool on the left.
2. On the **Run** tab, the **Folder** is your photo library. To process one object or one night only,
   choose its folder instead (or drag it from your file manager onto AstroProc's window, or pick it under
   **Recent**, which keeps your favourite and recent folders), or press **Choose…** and tick what to process.
3. Leave **All stages** and **Pause at the review points** on, and press **Run now**.

The **Run** tab holds what to process and how this one run goes. How the tool does its work every time,
such as which way up the Moon is turned or how hard planetproc sharpens, is on the **Settings** tab, where
you can keep it in a profile.

A run goes through the tool's **stages** one after another (for deep-sky: inventory, calibrate, stack,
integrate, finish [[13](#ref-deepskyproc-cli-stages)]). The progress bar shows each one, with the tool's
latest line beside **Full log**, which opens the whole log (**Ctrl+L**).

At a **review point** the run pauses, so you can look at what the tool found before it carries on.
The message says what to check, such as which frames it rejected. Press **Continue** when you're
happy. A run can also pause at a **gear check**, when the photos don't match the setup it would use:
fix the setup in the **Gear** tab and run again, or press **Continue** to use it anyway.

For deep-sky and comet nights, **Check frames…** on a paused run (or **Frames…** on a run in the
**Results** tab) steps through the night's photos in the order you took them, with each one's grade and
why it was rejected. Use the arrow keys to blink through them, and press **Accept** or **Reject** to
overrule the tool, or **Tool's choice** to undo that. Each choice is saved in the run's `manifest.csv` at
once, so **Continue**, and any later run of that night, uses it.

To process again from a later stage, for example to finish with other settings, choose that stage in
**All stages, starting at**. The earlier stages' results are reused, and the new results go into a
new folder.

### The queue

**Add to queue** on the **Run** tab lines runs up in the **Queue** tab, where they go one at a time once
you press **Start queue**. Drag a queued run up or down to change the order. **Start at…** starts the
queue by itself at a time you choose, say once you've gone to bed. AstroProc has to be open then; if the
computer sleeps through it, the queue starts when it wakes. Once a run has started, AstroProc keeps the
computer awake until it ends, so an overnight queue doesn't stall; the screen can still turn off. If it
can't, the run's log says so at the start.

While a run is going, the **Run** tab folds its options away to give the log room. Press **Show options**,
or pick another tool, to set up the next run and add it to the queue. **Ctrl+Shift+F** (View ▸ Focus on
the run) hides the tool list as well, until the queue has finished.

**Pause** (or **Pause run** above the log) stops the running run where it is, so you can use the
computer for something else, and **Resume** carries on from the same point. The queue waits with it, and
the stage's time leaves the pause out. This is not a review point: there's nothing to check, and
**Cancel run** still stops it for good.

### Typing a run

At the bottom of the run pane is a command line. If you know a tool's commands, you can type a run there as you would
on a terminal, for example `cometproc run --target "C/2020 F3" --from stack`. **Enter** adds it to the
queue, and **Shift+Enter** starts it now. It is checked first: a tool, command or option the tool
doesn't have is refused with the reason, and nothing is queued. With no `--root`, it uses the folder
chosen on the **Run** tab, and it always uses the tool's settings from the **Settings** tab.

**Tab** completes tools, commands, options and their values, and **Up** and **Down** go through what you
typed before. It also takes `queue`, `continue` (a run paused for review), `cancel`, `tools` and
`help`, or `help` and a tool's name for that tool's options.

For deep-sky pictures, a look you like can be kept as a **finish preset**. Choose the **Finish presets**
command, type a name in **Save** and pick the finished run in **Run**. Then type that name in the
**Preset** field when you finish another target. Every choice of the stretch, the noise reduction and the
star colour is a ready-made preset too, such as `stretch-gentle` or `noise-strong`. **Export** and
**Import** pass a preset on as one small file.

## 5. Process one file

Planetary, solar and lunar processing can process a single video, or a burst of photos, from
anywhere: it doesn't need to be in your photo library.

1. Pick the tool. If the **Run** tab asks its three questions, press **Show all options**. Then choose **Other** and **Process one
   capture file**.
2. Under **Tool options**, press **Browse…** beside **Files** and choose the file. For a burst,
   choose all its photos at once. You can also type the paths, separated by `;`.
3. Press **Run now**.

The results go into a new folder next to the file, such as `planetproc_jupiter_0300_processed-<date and time>_v<version>`. Since the file may not be in your photo library, they don't go into `_processed` [[14](#ref-astrocore-disccli-base)].

## 6. Find and read the results

Results go into the `_processed` folder of your photo library, sorted by object and date. The
**Results** tab lists the newest runs of every tool, and **Open results folder** opens the folder. In the
Results tab, **Open folder** opens the folder shown and **Copy path** copies its full path, to paste into a
bug report or another program.

To share a finished picture, right-click it in the Results tab (or press the button in the picture viewer)
and choose **Export for posting…**. Pick the size and a folder, press **Export**, and **Copy caption** for a
caption written from the run: the target, the gear, the total exposure, the dates and the tool. Where you
took it, and the names of your files and folders, stay out of both the caption and the picture.
**Every run makes a new folder**, named with the date and time of the run and the tool's version, so
nothing is ever overwritten. The sample library's runs, for example, make:

```
_processed/
  NGC 9999 - Sample Nebula/
    2026-01-15_processed-20261210-1132_v1.0.7/   one night: sorting, calibration, a stack per setup
    combined_processed-20261210-1132_v1.0.7/     every night together, and the finished pictures
  Jupiter/2026-01-10/2026-01-10-0300_0__processed-20261210-1132_v1.2.5/
  Moon/2026-05-26/moon_0200_processed-20261210-1132_v0.2.7/
  Sun/2026-05-01/sun_1400_processed-20261210-1132_v0.2.7/
  Solar Eclipse/2026-08-12_processed-20261210-1132_v1.0.5/
  C2020 F3 NEOWISE/2020-07-18_processed-20261210-1133_v0.25.11/
```

An eclipse's results go under `Solar Eclipse` or `Lunar Eclipse`, whatever its own folder is called [[15](#ref-eclipseproc-sessions-base-2)].

The files of each result are in three folders [[16](#ref-astrocore-layout)]:

| Folder | What is in it |
|---|---|
| `finished` | The pictures and videos to keep and share |
| `linear` | The stacks before any stretch, to finish yourself in another program |
| `details` | For checking how it went: previews, charts, calibration, contact sheets, the lists you can edit and the reports |

The **Results** tab shows the same three, each on a tab of its own, with what each picture is under it; **Everything** shows
them together. A deep-sky target has the three folders in one for each focal length or telescope.

The pictures to look at first, in `finished`:

| Tool | Finished pictures |
|---|---|
| Deep-sky | `natural.jpg`, `enhanced.jpg`, `hdr.jpg`, and 16-bit TIFF copies, in `combined_…/<optics>/finished/` |
| Planets, Sun, Moon | `final.png` and `final.tif` (and `final.jpg` for the Sun and Moon) |
| Eclipse | `corona_natural_black-moon.jpg` and the other looks of the corona, `phases_sky.jpg`, and the videos |
| Comet | `composite.jpg` (sharp stars and a sharp comet), `comet.jpg`, `hdr.jpg` |

The deep-sky and comet pictures also carry how they were made, inside the file: the tool and its
version, the look, the finish options and the stacks they came from (by name, never your folders).
Photo editors such as Lightroom, darktable and digiKam show it with the picture's other details
(XMP), so a picture still says where it came from once it has left its run folder.

Each tool also picks the one picture that best shows what a run made, its cover. The **Results** tab
shows it first among a run's pictures, marked *(cover)*.

The `linear` folder holds the stack before any stretching, as a TIFF or FITS file (deep-sky processing writes an XISF
copy for PixInsight too when `stack.outputs` or `integrate.outputs` has `"xisf": true`). The `report.json` files in `details` have everything the
tool measured and chose. To finish a picture in another program, choose its run in the **Results** tab and press **Finish it
yourself…**: it lists the run's linear pictures, says what has been done to each and what is left, and shows the one you choose in its
folder. For a deep-sky target there are three: the untouched stack; one that is cropped, with the gradient removed and the colour
calibrated; and one with its noise reduced as well [[17](#ref-deepskyproc-linear)].

To try another look for a finished deep-sky or comet picture, open the **Finish** tab and double-click the run, or
choose it in the **Results** tab and press **Adjust**. Sliders change its brightness, its colours and its contrast, and a preview
at half size shows each change at once. **Undo** takes a change back, and **Show before** shows the picture as the run made
it. **Save picture** then makes it at full size, in a run folder of its own. **Presets…** keeps the look under a name for other pictures, and
**Use on other results…** finishes other runs again with your changes. The pictures you have stay as they are.

To see what you changed between two runs of one target, choose one of them in the **Results** tab and
press **Compare…**. Their pictures lie over each other with a line you drag to see one or the other, or
side by side, and below them each setting that differs, with both values, from what each run's
`report.json` recorded.

To see what each stage of a run did, choose the run and press **Stages…**. Each stage shows in the
order it ran, with the picture it left and a line on what it did, such as the frames sorted and graded,
the stack, and the finished picture. Pick a stage to see the picture before it and after it side by
side.

To see how a target has come out over the years, choose one of its runs and press **Over time…**. Each
night you photographed it shows side by side in date order, oldest on the left, with its newest run's
cover picture. Double-click a night to show that run.

### The reports

Each run also writes short reports in plain words, in its `details` folder and in the log. They only
report: they never change a picture [[18](#ref-astrocore-health-2)].

| Report | What it tells you |
|---|---|
| `session_health.md` | What happened during the night or the video, from each frame's own numbers: cloud, haze, trailing, focus drift, the target drifting out of the frame. For a night, also a chart of star size and temperature (`session_health_focus.png`) and how often to refocus, and whether stars that grew or dimmed did so because the target sank lower. For a solar eclipse: thin cloud in the partial phases and, once the HDR stage has compared the exposures, in totality |
| `capture_advice.md` | What to change next time: exposure length, dithering, the focal ratio for your pixel size, the length of a planet video, and, for deep-sky and comet nights, how high the target stood and when it would have been higher (this needs your site from the Site tab) |
| `moons_labelled.jpg` | Jupiter: which moon is which, and whose shadow is on the disc. It needs the capture's time; a warning says when the moons fit another hour, so that the clock or its time zone is wrong |
| `reliable_detail.jpg` | Planets: how fine a detail in the finished picture is reliable, in arcseconds and pixels, and where on the disc the noise wins. The Results tab shows the sentence too |
| The calibration check | Deep-sky and comet nights: whether each flat fits the frames it corrects, whether the flats are well exposed (with an exposure to use next time when they are too dark or too bright), and where the flat missed dust shadows (`calibration_check.jpg` in the stack's `details` folder, when it could measure them) |
| `optics_history.md` | Deep-sky and comet nights: star size and shape night by night, and a warning when they drift (focus, collimation) |
| `trails.jpg` | Deep-sky and comet frames: the satellite and plane trails found and left out of the stack (only when there are some) |

A **warning** in the log is not an error: the picture is still written.

## 7. If something goes wrong

Choose **Tools ▸ Check setup**. It checks the tools, ASTAP (the optional plate
solver), the free disk space, your gear and site files and the online services, and says how to fix
each problem. [Troubleshooting](TROUBLESHOOTING.md) explains the messages you are most likely to see,
and how to send a bug report.

## 8. Keyboard shortcuts

Most of the window has a key as well as a button. The button's tooltip shows its key, in brackets. *Any tab* means the
main window, whichever of its tabs is open. With a dialog or the Help window in front, close it first.

| Keys | What it does | Where |
|---|---|---|
| **F1** | Opens the user guide and every tool's README | Any tab |
| **Ctrl+,** | Opens AstroProc settings | Any tab |
| **Ctrl+Q** | Quits AstroProc | Any tab |
| **Ctrl+1** to **Ctrl+8** | Goes to the Run, Settings, Queue, Results, Finish, Planner, Gear or Site tab | Any tab |
| **Ctrl+Z** | Takes back the last change to a picture | In the Finish tab, with a picture open |
| **Ctrl+Shift+Z** or **Ctrl+Y** | Makes that change again | In the Finish tab, with a picture open |
| **Ctrl+Enter** | Runs the Run tab's run now | Any tab |
| **Ctrl+Shift+Enter** | Adds the Run tab's run to the queue | Any tab |
| **F8** | Continues a run paused for review | Any tab, while a run is paused |
| **Shift+F8** | Continues a paused run to the end, without stopping at later review points | Any tab, while a run is paused |
| **Ctrl+L** | Opens or folds the run's full log | Any tab, while a run is shown |
| **Ctrl+Shift+F** | Focus on the run: hides the tool list and gives the log most of the window; again to bring the list back | Any tab |
| **Ctrl+Shift+N** | Night mode: the whole window in red on black, for the telescope; again to turn it off | Every AstroProc window |
| **Alt+Up**, **Alt+Down** | Moves the selected gear setup up or down the list | The Gear tab |
| **Left**, **Right** | The previous or next picture | The file viewer's picture tab, and **Check frames…** |
| **A**, **R**, **T** | Accepts the frame, rejects it, or gives it back to the tool's choice | **Check frames…** |
| **Ctrl+W** | Closes the tab | The file viewer |
| **Enter**, **Shift+Enter** | Adds the typed run to the queue, or starts it now | The command line under the run pane |
| **Tab**, **Up**, **Down** | Completes the word (from an empty line, **Tab** goes on), or goes through what you typed before | The command line under the run pane |
| **Esc** | Closes the command line's answer | The command line under the run pane |
| **Left**, **Right**, **Esc** | The previous or next step of the tour, or closes it | The tour |

**Tab** and **Shift+Tab** go through the controls in the order on the page, and show an outline around the one that has the
keyboard focus. In a list or a table, the arrow keys go through its rows.

## References

1. <a id="ref-astrogui-try-sample"></a>Code: [`astrogui/ui/sample_dialog.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/ui/sample_dialog.py) and [`ui/main_window.py, try_sample`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/ui/main_window.py#L1569). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/tour_check.py), a real set and the synthetic sample from the tour's last step.
2. <a id="ref-astrogui-real-samples"></a>Code: [`astrogui/core/realsample.py, get`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/realsample.py#L105) and [`core/releaseupdate.py, fetch`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/releaseupdate.py#L118); the list of sets, [`sample_data/real_samples.json`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/sample_data/real_samples.json). Test: [`astrogui/tests/realsample_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/realsample_check.py), a download that works, and ones with no connection, a wrong checksum, a full disk and Cancel.
3. <a id="ref-sample_data-make_sample_data-2"></a>The sample library and what is in it: code, [`sample_data/make_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/sample_data/make_sample_data.py#L15-L27) (the deep-sky exposures: [line 235](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/sample_data/make_sample_data.py#L321)); test, [`sample_data/test_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/sample_data/test_sample_data.py#L40).
4. <a id="ref-astrogui-synthetic-sample"></a>Code: [`astrogui/core/runs.py, sample_of`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/runs.py#L92) and [`core/postexport.py, caption`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/postexport.py#L239). Tests: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/results_check.py#L71), a sample run and a run with the same folder names in another library, and [`postexport_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/postexport_check.py#L67), every tool's caption.
5. <a id="ref-astrogui-sample-solve"></a>Test: [`dev/tests/test_sample_run.py, test_the_sample_run_has_no_warnings`](https://github.com/mayersjd/AstroProc/blob/6d1613f62d1a83830f8227feec6a30d0455d589f/_tools/dev/tests/test_sample_run.py#L80), with a stand-in for ASTAP that knows the sample's stars.
6. <a id="ref-sample_data-sample_comet"></a>The comet's track from JPL Horizons and its stars from 2MASS: [`sample_data/sample_comet.py`](https://github.com/mayersjd/AstroProc/blob/bb66ad5b5db8f1732bacfcd91400e62348161f8f/_tools/sample_data/sample_comet.py#L8-L9); the sources are credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
7. <a id="ref-sample_data-sample_eclipse"></a>The sample eclipse: [`sample_data/sample_eclipse.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/sample_data/sample_eclipse.py#L1). The path of totality of 12 August 2026 passes over western Iceland, Reykjavík included: NASA Scientific Visualization Studio, [*Animations of the August 12, 2026, Total Solar Eclipse*](https://svs.gsfc.nasa.gov/5656).
8. <a id="ref-skrutskie2006"></a>M. F. Skrutskie, R. M. Cutri, R. Stiening et al. (2006), "The Two Micron All Sky Survey (2MASS)", *The Astronomical Journal* 131, 1163-1183, [doi:10.1086/498708](https://doi.org/10.1086/498708).
9. <a id="ref-sample_data-sample_stars"></a>The sample's real stars, with G and BP-RP estimated from 2MASS's J and Ks by the relations of Riello et al. (2021), [doi:10.1051/0004-6361/202039587](https://doi.org/10.1051/0004-6361/202039587): code, [`dev/sample_stars.py, visible`](https://github.com/mayersjd/AstroProc/blob/bb66ad5b5db8f1732bacfcd91400e62348161f8f/_tools/dev/sample_stars.py#L54); test, [`dev/tests/test_sample_stars.py`](https://github.com/mayersjd/AstroProc/blob/bb66ad5b5db8f1732bacfcd91400e62348161f8f/_tools/dev/tests/test_sample_stars.py#L27).
10. <a id="ref-astrogui-updatecheck"></a>Code: [`astrogui/core/updatecheck.py, notice`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/core/updatecheck.py#L84), [`shown`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/core/updatecheck.py#L107) and [`ui/main_window.py, _check_for_update`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/ui/main_window.py#L805). Test: [`astrogui/tests/updatecheck_check.py`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/tests/updatecheck_check.py#L80), with a stand-in server, never GitHub.
11. <a id="ref-astrogui-guide"></a>Code: [`astrogui/core/guide.py, sets`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/core/guide.py#L75) and [`astrogui/ui/guide_page.py, GuidePage`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/ui/guide_page.py#L27). Test: [`astrogui/tests/guide_check.py`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/tests/guide_check.py), for every tool and every answer.
12. <a id="ref-astrogui-ending"></a>Code: [`astrogui/ui/main_window.py, open_ending`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/ui/main_window.py#L1273). Test: [`astrogui/tests/ending_check.py`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/tests/ending_check.py).
13. <a id="ref-deepskyproc-cli-stages"></a>[`deepskyproc/cli.py`, `STAGES`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L47).
14. <a id="ref-astrocore-disccli-base"></a>Code, [`astrocore/lucky/disccli.py`, `cmd_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disccli.py#L416); test of the `file` command, [`planetproc/tests/test_sample_jupiter.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_sample_jupiter.py#L45).
15. <a id="ref-eclipseproc-sessions-base-2"></a>[`eclipseproc/sessions.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L388).
16. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
17. <a id="ref-deepskyproc-linear"></a>Code: [`astrocore/finish.py, _write_prepared`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/finish.py#L2087). Tests: [`deepskyproc/tests/test_linear.py, test_the_prepared_picture_has_the_gradient_removed_and_the_stack_s_own_noise`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L44) and [`deepskyproc/tests/test_linear.py, test_with_no_noise_reduction_the_two_differ_only_in_the_middles_of_overexposed_stars`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L56).
18. <a id="ref-astrocore-health-2"></a>The reports: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L1) (tests: [`test_health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_health.py#L56)), [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L1) ([`test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L24)), [`astrocore/history.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/history.py#L1) ([`test_history.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_history.py)), [`astrocore/trails.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/trails.py#L1) ([`test_trails.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_trails.py)), and the calibration check's pictures in [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L53-L55) ([`test_calcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_calcheck.py)).
