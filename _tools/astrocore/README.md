# astrocore: the code the tools share

astrocore holds the code that more than one AstroProc tool needs, so that each piece exists once and an
improvement reaches every tool that uses it. It has no command of its own: each tool finds it beside
itself in `_tools` and imports it. This page is for anyone changing the tools.

astrocore's methods are explained, with their sources and the tests that check them, on the
*how it works* pages of the tools that use them; the table below says which.
[How planetary processing works](../planetproc/HOW-IT-WORKS.md) and
[How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md) cover most of the stacking and finishing.

## How a tool finds it

- **No setup of its own.** Each tool's `.venv` has the packages of the parts of astrocore it uses, such as numpy,
  SciPy, OpenCV, rawpy and Pillow; the tool's `requirements.txt` lists them [[1](#ref-astrocore-requirements)].
- **Where it is looked for:** next to the tool's folder in `_tools`, then in the folder that the
  `ASTROCORE_PATH` environment variable names, then an installed copy [[2](#ref-deepskyproc-__init__)].
- **The version check:** each tool calls `astrocore.require(tool, minimum)`. It compares the major, minor
  and patch numbers, so a minimum of `1.1.1` rejects `1.1.0`, and `1.1` means `1.1.0` [[3](#ref-astrocore-__init__-require)]. When a
  tool starts to need a newer astrocore, raise its minimum in the four places
  [CONTRIBUTING](../../CONTRIBUTING.md) lists.

## What's in it

The *Used by* column names the tools that use a module, directly or through another astrocore module.

**Frames and files**

| Module | What it does | Used by |
|---|---|---|
| `frames` | Camera raw files and their metadata, the 2×2 superpixel, and each frame's sky, noise and stars | the frame tools |
| `readers` | FITS, XISF, JPEG, TIFF, PNG and video files, registered with `readers.install()` | the frame tools |
| `cvfiles` | Pictures read and written with OpenCV on any path, Windows paths with any letter included; a failed write raises | every tool that writes TIFF, JPEG or PNG |
| `xisf` | PixInsight's XISF format: read a frame's pixels and FITS keywords, write a linear image | `readers`, the stacks |
| `exifcache` | A cache of the files' metadata | deepskyproc, cometproc |
| `sessions` | The shared `_processed` layout, nights, and run folders stamped with time and version | every tool |
| `folders` | Walks the photo library without going through AstroProc's `Results` link into earlier results | every tool that looks for photos |
| `workers` | Process pools that set up every worker alike, on Windows too | every tool that uses workers |
| `resources` | Free memory, worker counts, and stacking in bands of rows for large sensors | the stacking tools |
| `median` | The median of the pixels around each pixel, fast | the deep-sky and comet stages |

**Gear and site**

| Module | What it does | Used by |
|---|---|---|
| `gear` | The shared gear file, with each setup's focal length, focal ratio, image scale and field. It also says which setup took a capture (`match`, `pick_by_scale`), and holds the built-in list of gear (`data/gear_db.json`). | every tool, and the window's Gear tab |
| `curves` | How much of each colour a filter passes and a camera records, and where each curve comes from (`data/light_curves.json`) [[4](#ref-astrocore-curves)] | the window |
| `gearframes` | The gear check for tools that work on single frames | deepskyproc, cometproc, eclipseproc |
| `gearrecord` | The gear check's record, in the one layout every tool writes | every processing tool, and the window |
| `site` | The shared site file, which site a run uses, and each site's horizon profile | every tool, and the window's Site tab |

**Calibration, stacking and finishing (deep sky and comets)**

| Module | What it does | Used by |
|---|---|---|
| `inventory` | Sorting frames into lights, darks, flats and bias, light groups, the calibration plan, contact sheets | deepskyproc, cometproc |
| `calibrate`, `calib_library` | Master bias, darks and flats, dark scaling, and the calibration library | deepskyproc, cometproc |
| `synthflat` | A flat made from the lights' own sky, for a light group without flats | deepskyproc, cometproc |
| `calcheck` | Checking flats and dust against the lights | every tool that uses flats |
| `flatdust` | A library flat's dust that the lights don't have, filled in | deepskyproc, cometproc |
| `stars` | Finding and matching stars, transforms, aperture photometry | deepskyproc, cometproc |
| `stack` | The two-pass stack with outlier rejection, fixed-pattern removal and masked trails | deepskyproc, cometproc |
| `localnorm`, `drizzle` | Each frame's sky matched to the reference frame's before stacking; Bayer drizzle for undersampled frames | deepskyproc |
| `flatness` | How evenly sharp the stars are across the field: tilt and field curvature | deepskyproc |
| `focus` | Star size against time and temperature through a night | deepskyproc, cometproc |
| `lensmap` | Lens distortion between two framings, measured from their stars | deepskyproc |
| `trails` | Finding satellite, plane and meteor trails | deepskyproc, cometproc |
| `finish`, `starcolour`, `render`, `skycolour` | Gradient removal, colour, noise reduction, stretches, star colours and size, the faint sky's colour, writing files | deepskyproc, cometproc |
| `dither` | Rounding a picture to 8 bits without steps, for the JPEGs | all but astroplan |
| `starlight` | The bright stars' light as smooth round profiles, for noise reduction | deepskyproc, cometproc |
| `deconv`, `starlayers` | Sharpening a stack with its own stars' shape, and starless and stars-only layers | deepskyproc |
| `platesolve`, `gaia`, `photocolour` | Plate solving with ASTAP, Gaia stars, and colour from them | deepskyproc, cometproc |
| `skycat`, `chart` | The NGC, IC and Messier catalogue, and charts of solved pictures | deepskyproc, astroplan |
| `fieldobjects` | What else a chart labels: named stars, the nebula lists of Sharpless, Barnard, Lynds and Abell, asteroids and comets | deepskyproc, cometproc |

**Lucky imaging, the Sun and the Moon**

| Module | What it does | Used by |
|---|---|---|
| `lucky` | Registration, the lucky-imaging stacker, sharpening and restoration, flats for video, the frame sources, captures processed side by side, the Sun and Moon pipeline, orientation, colour from filters | planetproc, solarproc, lunarproc |
| `disks` | The Sun's and the Moon's discs, at any phase, and the Sun's limb darkening | eclipseproc, solarproc, lunarproc |
| `phaseshift` | The shift between two pictures by phase correlation, without OpenCV's half-pixel error | eclipseproc, planetproc |
| `mosaic` | Panels registered, solved, matched and blended into a mosaic | solarproc, lunarproc |
| `scales` | Stacks at different image scales combined | planetproc |
| `planets` | The planets' sizes, poles and approximate positions, offline | planetproc, astroplan |
| `jupitermoons` | Jupiter's four large moons and their shadows at a moment, offline | planetproc |

**Ephemerides and sky images**

| Module | What it does | Used by |
|---|---|---|
| `sunmoon` | The Sun and the Moon offline, eclipses and their contacts, the discs' angles, ΔT | eclipseproc, solarproc, lunarproc, astroplan |
| `lunarlimb` | The Moon's real limb, mountains and valleys, seen from a site: Baily's beads, and second and third contact with them [[5](#ref-astrocore-lunarlimb)] | eclipseproc, astroplan |
| `moonfeatures` | The Moon's named features: where they are, the Sun's height over them, and how the Moon's tilt shows them [[6](#ref-astrocore-moonfeatures)] | lunarproc, astroplan |
| `horizons` | JPL Horizons: tables for any body, cached | cometproc, planetproc, astroplan |
| `skyimage` | Colour sky images around a position, from SkyView and hips2fits | astroplan |

**Reports and the shared interface**

| Module | What it does | Used by |
|---|---|---|
| `health` | The session health report: what happened during a night or a capture | every processing tool |
| `advisor` | The capture advice: what to change next time | every processing tool, astroplan |
| `targetheight` | How high a night's target stood, and the best that night and that site could give | deepskyproc, cometproc |
| `history` | The optics history across nights, and a change flagged | deepskyproc, cometproc, the window |
| `cover`, `stagegallery` | A run's cover picture, and one picture for each stage | every tool, and the window |
| `runsettings`, `runcompare` | The settings that differ between two runs, and the outputs that differ | the window; `sample_data/run_samples.py --compare` |
| `presets`, `xmp` | Named finish presets, and the processing history kept inside the finished pictures | deepskyproc; deepskyproc, cometproc |
| `events`, `clitools`, `choose` | `--json` events, the shared commands (`info`, `init-config`), and `list` with `--only` | every tool |
| `defaults`, `settings`, `values` | The shared settings, config files, and reading numbers safely | every tool |
| `standin` | Stand-in programs for tests, on every system | the tests |
| `untouched` | A check that a run left its input files unchanged | the tests |

`gear.py`, `curves.py`, `site.py`, `history.py` and `runsettings.py` use the standard library only, so the AstroProc window can load them on their
own, outside the package.

## Adding a file format

Formats plug in by file extension:

```python
from astrocore import frames, sessions
frames.register_reader([".xyz"], mosaic=read_xyz_mosaic, exif=read_xyz_metadata)
sessions.register_file_source(extra_frames)   # fn(folder, found, limit, exclude) -> list of paths
```

`readers.install()` does this for FITS, XISF, JPEG, TIFF, PNG and video [[7](#ref-astrocore-readers-install)]. Worker processes
start fresh on every system and have none of these registrations. So a set-up of your own that registers
readers should call `frames.note_installer(<that function>)`, as `readers.install()` does, and
`workers.pool()` then runs it again in every worker [[8](#ref-astrocore-workers-pool)]. Start worker processes with
`workers.pool()`, never a plain `ProcessPoolExecutor`.

Read and write pictures with `cvfiles.imread` and `cvfiles.imwrite`, never `cv2.imread` and `cv2.imwrite`:
on Windows those two can't open a path with a letter outside the system's code page, and `cv2.imwrite`
then fails without an error.

A tool sets its name with `astrocore.set_program("<tool>")`; the name is used for events and the
`PROGRAM` key of FITS files.

## Tests

From the `_tools` folder:

| System | Command |
|---|---|
| Windows | `deepskyproc\.venv\Scripts\python.exe -m pytest -q astrocore\tests` |
| macOS and Linux | `deepskyproc/.venv/bin/python -m pytest -q astrocore/tests` |

astrocore has no `.venv` of its own, so its tests borrow a tool's [[9](#ref-repo-run_all_tests-borrow)];
`python run_all_tests.py --only astrocore` does the same. Every tool's own tests run on astrocore too.

The [damaged-file tests](tests/test_readers_damaged.py) build small files and cut them short or
change their headers. They check that FITS and SER readers name the file in the error and reject
missing data before reading the declared image or frames.

## Licence

MIT: see the suite's [`LICENSE`](../../LICENSE). The object catalogue `data/openngc.csv.gz` is OpenNGC by
Mattia Verga, under CC BY-SA 4.0 (`data/OPENNGC-LICENSE.txt`); see
[`DATA-CREDITS.md`](../../DATA-CREDITS.md).

## References

1. <a id="ref-astrocore-requirements"></a>Code: [`astrocore/requirements.txt`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/requirements.txt) and [`astrocore/pyproject.toml`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/pyproject.toml).
2. <a id="ref-deepskyproc-__init__"></a>Code: [`deepskyproc/__init__.py, where astrocore is looked for`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/__init__.py#L13). Test: [`astrocore/tests/test_bootstrap.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_bootstrap.py).
3. <a id="ref-astrocore-__init__-require"></a>Code: [`astrocore/__init__.py, require`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/__init__.py#L38). Test: [`astrocore/tests/test_bootstrap.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_bootstrap.py).
4. <a id="ref-astrocore-curves"></a>Code: [`astrocore/curves.py, filter_curve`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L121) and [`camera_response`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L161); the readings, [`dev/read_filter_charts.py`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/dev/read_filter_charts.py). Tests: [`astrocore/tests/test_curves.py, test_a_chart_passes_the_nebula_lines_and_blocks_the_lamps`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L20) (over 85 percent at the nebula lines, under 12 percent at the lamps') and [`test_a_worked_out_band_passes_as_much_as_the_makers_chart`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L48) (within 15 percent).
5. <a id="ref-astrocore-lunarlimb"></a>Code: [`astrocore/lunarlimb.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lunarlimb.py). Test: [`astrocore/tests/test_lunarlimb.py, test_contacts_at_the_edge_of_the_path`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lunarlimb.py#L23) and [`test_a_mountain_shows_where_it_stands`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lunarlimb.py#L60).
6. <a id="ref-astrocore-moonfeatures"></a>Code: [`astrocore/moonfeatures.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/astrocore/moonfeatures.py). Tests: [`astrocore/tests/test_moonfeatures.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/tests/test_moonfeatures.py).
7. <a id="ref-astrocore-readers-install"></a>Code: [`astrocore/readers.py, install`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/readers.py#L547). Test: [`astrocore/tests/test_readers.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_readers.py).
8. <a id="ref-astrocore-workers-pool"></a>Code: [`astrocore/workers.py, pool`](https://github.com/mayersjd/AstroProc/blob/365d3e25baba381b78bb7164e99660c85382e2ce/_tools/astrocore/astrocore/workers.py#L30). Test: [`astrocore/tests/test_spawned_workers.py`](https://github.com/mayersjd/AstroProc/blob/365d3e25baba381b78bb7164e99660c85382e2ce/_tools/astrocore/tests/test_spawned_workers.py).
9. <a id="ref-repo-run_all_tests-borrow"></a>Code: [`run_all_tests.py, BORROW`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/run_all_tests.py#L166).
