# Library folders

Your **photo library** is one folder that holds your astro photos and videos, on any drive. The tools
only read it, and write their results into a `_processed` folder inside it. They find their own
photos by the names of the folders the photos are in. This page gives each tool's rules.
**Add photos…** in AstroProc's Run tab copies photos into these folders for you.

Some rules hold for every tool:

- **Folders whose names start with `_`** are never searched. That keeps `_processed` and other
  results out, and you can use it to hide a folder [[1](#ref-astrocore-captures-_skip_dir)].
- **Dates** come from the photos' own times, or from a date in a folder name, written `2026-01-15`
  (or with `_` or `.` between the numbers) [[2](#ref-astrocore-captures-_date)]. Each tool's section says which comes first.
- **A zip file counts as a folder** of the same name, with the photos in it. You don't have to unpack it:
  [Photos in zip files](#photos-in-zip-files) says how that works.
- **You can point a tool at one folder inside the library**, such as one object or one night. The
  results then still go into the library's `_processed` folder, once it exists [[3](#ref-astrocore-sessions-library_root)].

## Photos in zip files

Open data sets and archived nights often come as zip files. Put such a file where its folder would go, with a name
that a tool would accept for the folder: `M 42 - Orion Nebula.zip` is the same as a folder `M 42 - Orion Nebula`, and
`Jupiter/2026-01-10.zip` the same as `Jupiter/2026-01-10`. Darks, flats and bias frames can be in zips too. The
results are the same as from ordinary folders [[4](#ref-astrocore-zips-same)].

- **The zip is only read.** To process a target, the tool unpacks its photos into `_processed/_unpacked`, and takes
  them away when the target is done or the run ends. During a run that is paused for your review, they stay.
  If a run was stopped, the next one clears up after it [[5](#ref-astrocore-zips)].
- **It needs room** for one target's photos at a time, beside what the tool writes. Before a run, AstroProc says when the
  disk may be too small, and a target that doesn't fit is left out with an error [[5](#ref-astrocore-zips), [6](#ref-astrogui-unpacked)].
- **Deflate and Deflate64** can be read, and files that are stored without packing. Windows packs some
  zips with Deflate64 [[7](#ref-windows-deflate64)]. A file with a password, a zip inside a zip, and a file whose checksum is wrong are left out, and the
  log names them [[5](#ref-astrocore-zips)].
- **A zip that you unpacked and kept** isn't counted twice. Photos that lie beside the zip, or in a folder with its name,
  under the same names and with the same sizes, are used from there [[5](#ref-astrocore-zips)].
- **The records of a run** name the zip and the photo in it, so you can always see where a result came from.

To process often from the same photos, unpack them once: a run then doesn't have to do it again each time.

## Deep-sky objects

Deep-sky processing takes a folder whose name **starts with a catalogue name and number**:

```
M42 - Orion Nebula/
NGC 7000/
IC 434 Horsehead/
Sh2-155/
```

The catalogues it knows are M (or Messier), NGC, IC, Sh2 (or Sharpless), C (or Caldwell), B (or Barnard), LDN, LBN, vdB, Mel (or
Melotte), Cr (or Collinder), Abell, Arp, UGC and PGC [[8](#ref-astrocore-target-names)]. The object's folder can be anywhere in the library. Everything under it belongs to
that object, in any subfolders you like [[9](#ref-astrocore-sessions-find_targets)].

- **Nights** are found from each photo's time, so you don't need a folder per night. A night runs
  from noon to noon on the camera's clock. A photo without a time takes the date in its folder's name [[10](#ref-astrocore-frames-night_of-2)].
- **Darks, flats and bias frames** can go inside the object's folder. The tool sorts each frame from
  the frame itself, and folder names such as `Darks`, `Flats`, `Bias` or `Dark Flats` help it. Frames
  you reuse across nights can go in a **calibration library**: a folder named `Cameras` at the top of
  the photo library, with the same subfolder names [[11](#ref-astrocore-defaults-2)]. In a subfolder whose name says no
  kind, each FITS or XISF frame counts by its own `IMAGETYP`, so darks and flats can be together there
  [[12](#ref-astrocore-calib_library-_folder_kinds)].
- **Which nights they are for:** darks, flats and bias frames shot in the same night as the photos are that night's own. Those of a
  date without photos, and ready-made masters, are for the nights of the photos lying nearest to them: in the object's folder itself, such
  as `M42 - Orion Nebula/Flats`, for every night, and in one night's folder for that night. The night's own come first, then these,
  then the calibration library's [[13](#ref-astrocore-sessions-nights_near)]. A date counts as one without photos when folder names or the
  frames' own `IMAGETYP` say so of every frame. Camera raws don't, so give those a folder named `Darks`, `Flats` or `Bias`.
- **Ready-made masters**, such as PixInsight's, can go in the same places, as FITS or XISF files. A file counts
  as one when its `IMAGETYP` is "Master Dark", "Master Flat" or "Master Bias", or when its header counts more than one
  combined frame. It is matched by its size in pixels, camera, gain, exposure for darks, and focal length for flats.
  What its header leaves out isn't compared, and the calibration plan says so. When no dark or flat fits, the plan
  names each master and why it doesn't fit [[14](#ref-astrocore-ready-made)]. A mono camera's masters are also matched by the
  filter that their header names.
- **A mono camera's frames** are sorted by filter: by the `FILTER` in the header, or else by the name of the folder they are in, such as `Ha`,
  `OIII` or `Luminance` [[15](#ref-astrocore-monofilter)]. Flats need their filter as well: name it in the header or put each filter's flats in a folder of their
  own (`Flats/Ha`).
- **A mosaic's panels** go in the same object's folder, all of them. An astronomy camera's frames say themselves where they point. For camera raws, put
  each panel's in a folder named `Panel 1`, `Panel 2` and so on [[16](#ref-astrocore-pointings)]. Mosaics are made when
  [`integrate.mosaic`](../deepskyproc/README.md#mosaics) is on.
- **Some names are never deep-sky objects**, even when they match: comets (`C2020 F3`), and names with
  "eclipse", "moon", "lunar", "sun", "planet", "Jupiter", "Saturn", "Mars" or "Venus" [[17](#ref-astrocore-defaults-3)].
- **Folders never searched for objects**: names with "manual", "process", "edit", "export", "final" or
  "backup", and folders named `temp` or `tmp` [[18](#ref-astrocore-defaults-4)]. Those usually hold your own processing.

**Other folder names:** to use a folder whose name is not a catalogue name, such as `Night Sky`,
add it to the setting `general.target_include` in the Settings tab. To treat every folder at the
top of the library as an object, set `general.target_mode` to `any` [[19](#ref-astrocore-defaults-5)].

**When a target is missing:** a folder with photos whose name isn't recognised is left out, and the log names it in one line
[[20](#ref-astrocore-passed-over)]. Folders for calibration frames, and the names in the two lists above, aren't mentioned.

## Planets, the Sun and the Moon

Planetary, solar and lunar processing take any folder **with the target's name in its path** [[21](#ref-planetproc-config)]:

| Tool | Names it looks for |
|---|---|
| Planetary processing | Mercury, Venus, Mars, Jupiter, Saturn, Uranus, Neptune |
| Solar processing | Sun, Solar, Sonne, Soleil |
| Lunar processing | Moon, Lunar, Luna, Mond, Lune |

The name must be a word of the folder name: `Jupiter`, `Jupiter 2026` and `2026 Jupiter run` all
count, but `Jupiterish` doesn't [[22](#ref-astrocore-captures-word_in)]. It can be any folder on the way to the files, so all of these work:

```
Jupiter/2026-01-10/capture.ser
Planets/Jupiter/capture.ser
2026-01-10 Jupiter/capture.ser
```

When no folder on the way names the target, the **file** name may: `Imaging/2026-01-10/Jupiter_0300.ser`
is found as a Jupiter capture, by the same words and the same rule [[23](#ref-astrocore-captures)]. A folder name wins over a file
name, so `Jupiter/2026-01-10/Saturn_0300.ser` is a Jupiter capture. The tool's **Process one capture file**
(the `file` command) also reads the file name [[24](#ref-planetproc-cli)].

- **The date** is the one in a folder name on the path, else the capture's own time (in UTC) [[25](#ref-astrocore-captures-capture_date)].
- **A capture** is one video, or a burst of still photos taken one after another (each within 8 s of
  the one before). Planetary processing needs at least 8 photos in a burst [[26](#ref-planetproc-config-2)].
- **Darks, flats and bias frames** go in a folder named `Darks`, `Flats`, `Bias` or `Dark Flats` near
  the captures, or in the `Cameras` calibration library at the top. A video can also say what it is
  in its own header [[27](#ref-astrocore-captures-cal_names)].
- **Other programs' folders** are skipped: names starting with `pipp_`, `AS_P`, `RS_` or `WJ_`, and
  `logs` and `Temp` [[28](#ref-planetproc-config-3)].
- **The results** go into `_processed`, in the same folders as the capture:
  `_processed/Jupiter/2026-01-10/<capture>_processed-<date and time>_v<version>/` [[29](#ref-astrocore-captures-2)].

## Eclipses

Eclipse processing finds an eclipse in two ways:

- **By name**: a folder whose name contains "eclipse", but not "lunar", and that holds photos (raw, FITS, TIFF, JPEG or
  PNG) is a solar eclipse. A folder for several,
  such as `Eclipses` with `Solar eclipse 2017` and `Solar eclipse 2024` in it, isn't taken for one, as long as its own
  name has no year [[30](#ref-eclipseproc-sessions-holds)].
- **By date**: a folder whose photos were taken during a solar eclipse, and show the Sun, is one too,
  whatever its name. So is a folder of photos taken during a lunar eclipse [[31](#ref-eclipseproc-sessions)].

The photos can be in the folder itself, or in subfolders named like calibration folders (`Lights`,
`Darks`, `Flats`, `Bias`). The results go into `_processed/Solar Eclipse/<date>…` or
`_processed/Lunar Eclipse/<date>…`, whatever the folder is called [[32](#ref-eclipseproc-sessions-base)].

## Comets

Comet processing takes a folder whose name **starts with the comet's designation**, or contains the
word "comet" [[33](#ref-cometproc-config)]:

```
C2020 F3 NEOWISE/
C-2023 A3 Tsuchinshan-ATLAS/
12P Pons-Brooks/
Comet Hale-Bopp/
```

Names with "eclipse", "moon", "lunar", "Jupiter", "Saturn", "Mars" or "Venus" are never comets [[33](#ref-cometproc-config)]. A folder
that only holds comets, such as `Comet photos` with `C2022 E3` in it, is not a comet itself [[34](#ref-astrocore-sessions-is_target_folder)].
Darks, flats and bias frames follow the deep-sky rules above.

## Target planning

Target planning doesn't read your photos. It saves its plans in `_processed/_plans` [[35](#ref-astroplan-cli)].

## References

Each claim on this page is about AstroProc's own behaviour; the links are to the code that does it and,
where there is one, the test that checks it.

1. <a id="ref-astrocore-captures-_skip_dir"></a>Code: [`astrocore/lucky/captures.py`, `_skip_dir`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L57-L60) and [`astrocore/sessions.py`, `_skip_dir`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L107-L109). Test: [`planetproc/tests/test_scan_underscore_dirs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_scan_underscore_dirs.py#L22).
2. <a id="ref-astrocore-captures-_date"></a>[`astrocore/lucky/captures.py`, `_DATE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L115) and [`astrocore/sessions.py`, `date_from_name`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L230).
3. <a id="ref-astrocore-sessions-library_root"></a>[`astrocore/sessions.py`, `library_root`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L220-L227) and [`astrocore/lucky/captures.py`, `library_root`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L130-L133).
4. <a id="ref-astrocore-zips-same"></a>Test: [`dev/compare_runs.py zips`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/dev/compare_runs.py#L777) runs every processing tool on the sample library in folders and in zip files, and compares the results. Also [`astrocore/tests/test_zips.py`, `test_the_same_night_from_a_zip_as_from_a_folder`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrocore/tests/test_zips.py#L363).
5. <a id="ref-astrocore-zips"></a>Code: [`astrocore/zips.py`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrocore/astrocore/zips.py). Test: [`astrocore/tests/test_zips.py`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrocore/tests/test_zips.py).
6. <a id="ref-astrogui-unpacked"></a>Code: [`astrogui/core/unpacked.py`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrogui/astrogui/core/unpacked.py) and [`astrogui/core/diskspace.py`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrogui/astrogui/core/diskspace.py). Test: [`astrogui/tests/unpacked_check.py`](https://github.com/mayersjd/AstroProc/blob/f1e81f9b23bf96f31817709189ec3bfb47b6024a/_tools/astrogui/tests/unpacked_check.py).
7. <a id="ref-windows-deflate64"></a>"How does Windows decide whether to use Deflate or Deflate64 for zipping files?" (2022), Microsoft Q&A, answers from users of Windows 10, [learn.microsoft.com/en-us/answers/questions/969084/how-does-windows-decide-whether-to-use-deflate-or](https://learn.microsoft.com/en-us/answers/questions/969084/how-does-windows-decide-whether-to-use-deflate-or).
8. <a id="ref-astrocore-target-names"></a>Code: [`astrocore/sessions.py, is_target_name`](https://github.com/mayersjd/AstroProc/blob/ff6244d78873bf9ced98c226e0a4f7d5a5b31a39/_tools/astrocore/astrocore/sessions.py#L94) with `target_match` in [`astrocore/defaults.py`](https://github.com/mayersjd/AstroProc/blob/ff6244d78873bf9ced98c226e0a4f7d5a5b31a39/_tools/astrocore/astrocore/defaults.py). Test: [`astrocore/tests/test_folders.py, test_a_catalogue_s_short_and_full_names_are_targets`](https://github.com/mayersjd/AstroProc/blob/ff6244d78873bf9ced98c226e0a4f7d5a5b31a39/_tools/astrocore/tests/test_folders.py#L109).
9. <a id="ref-astrocore-sessions-find_targets"></a>[`astrocore/sessions.py`, `find_targets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L177-L207); the same test as [4].
10. <a id="ref-astrocore-frames-night_of-2"></a>[`astrocore/frames.py`, `night_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py#L89-L95), [`astrocore/defaults.py`, `night_split_hour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L34) and [`astrocore/sessions.py`, `split_nights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L247-L254).
11. <a id="ref-astrocore-defaults-2"></a>Sorting each frame: [`astrocore/defaults.py`, the inventory's thresholds](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L42-L45); folder names: [`astrocore/calib_library.py`, `kind_from_text`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calib_library.py#L32-L43); the calibration library: [`astrocore/defaults.py`, `calibration_dirs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L30).
12. <a id="ref-astrocore-calib_library-_folder_kinds"></a>Code: [`astrocore/calib_library.py, _folder_kinds`](https://github.com/mayersjd/AstroProc/blob/c77f2268bd2231d04c92736623f3407bf42a2bdb/_tools/astrocore/astrocore/calib_library.py#L165). Test: [`astrocore/tests/test_readers.py, test_darks_and_flats_in_one_folder`](https://github.com/mayersjd/AstroProc/blob/c77f2268bd2231d04c92736623f3407bf42a2bdb/_tools/astrocore/tests/test_readers.py#L81).
13. <a id="ref-astrocore-sessions-nights_near"></a>Code: [`astrocore/sessions.py, _share_calibration`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/astrocore/sessions.py#L361) and [`_nights_near`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/astrocore/sessions.py#L341), and [`astrocore/calib_library.py, nearness`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/astrocore/calib_library.py#L401). Tests: [`astrocore/tests/test_calibration_dates.py, test_every_night_gets_the_later_darks_and_flats`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/tests/test_calibration_dates.py#L63), [`test_a_nights_own_come_first_and_stay_its_own`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/tests/test_calibration_dates.py#L85) and [`test_frames_in_one_nights_folder_are_that_nights`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/tests/test_calibration_dates.py#L98), and [`astrocore/tests/test_ready_made_masters.py, test_masters_in_a_targets_folder_serve_all_its_nights`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/tests/test_ready_made_masters.py#L195).
14. <a id="ref-astrocore-ready-made"></a>Code: [`astrocore/readers.py, master_info`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/astrocore/readers.py#L205) and [`astrocore/calib_library.py, why_not`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/astrocore/calib_library.py#L363). Tests: [`astrocore/tests/test_ready_made_masters.py`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/tests/test_ready_made_masters.py).
15. <a id="ref-astrocore-monofilter"></a>Code: [`astrocore/monofilter.py, of_frame`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/monofilter.py#L72). Tests: [`astrocore/tests/test_monofilter.py, test_the_ways_a_filter_is_written`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L26), [`test_the_header_names_the_filter_or_else_the_folder`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L41) and [`test_a_mono_frame_keeps_every_pixel`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L97).
16. <a id="ref-astrocore-pointings"></a>Code: [`astrocore/pointings.py`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/astrocore/astrocore/pointings.py#L76). Test: [`deepskyproc/tests/test_panels.py, test_frames_are_sorted_into_panels_by_where_they_point`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L161) and [`test_raw_files_are_sorted_into_panels_by_their_folders_names`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L169).
17. <a id="ref-astrocore-defaults-3"></a>[`astrocore/defaults.py`, `target_exclude`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L25-L26).
18. <a id="ref-astrocore-defaults-4"></a>[`astrocore/defaults.py`, `skip_folders`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L27-L29).
19. <a id="ref-astrocore-defaults-5"></a>[`astrocore/defaults.py`, `target_mode` and `target_include`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L23-L24); tested with `any` in [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L111).
20. <a id="ref-astrocore-passed-over"></a>Code: [`astrocore/sessions.py, passed_over`](https://github.com/mayersjd/AstroProc/blob/ff6244d78873bf9ced98c226e0a4f7d5a5b31a39/_tools/astrocore/astrocore/sessions.py#L224). Test: [`astrocore/tests/test_folders.py, test_folders_with_photos_that_are_passed_over_are_named`](https://github.com/mayersjd/AstroProc/blob/ff6244d78873bf9ced98c226e0a4f7d5a5b31a39/_tools/astrocore/tests/test_folders.py#L118).
21. <a id="ref-planetproc-config"></a>The names: [`planetproc/config.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L26), [`solarproc/config.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/config.py#L23) and [`lunarproc/config.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/config.py#L23). The search: [`astrocore/lucky/captures.py`, `detect_target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L73-L79).
22. <a id="ref-astrocore-captures-word_in"></a>[`astrocore/lucky/captures.py`, `word_in`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L69-L70).
23. <a id="ref-astrocore-captures"></a>Code: [`astrocore/lucky/captures.py`, `name_target` and the scan](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L407-L414). Tests: [`astrocore/tests/test_scan_target_in_file_name.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scan_target_in_file_name.py#L26-L44) and [`planetproc/tests/test_list_empty.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_list_empty.py#L32).
24. <a id="ref-planetproc-cli"></a>[`planetproc/cli.py`, the `file` command's `--planet`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/cli.py#L203).
25. <a id="ref-astrocore-captures-capture_date"></a>[`astrocore/lucky/captures.py`, `capture_date`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L118-L127).
26. <a id="ref-planetproc-config-2"></a>[`planetproc/config.py`, `burst`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L40-L41).
27. <a id="ref-astrocore-captures-cal_names"></a>[`astrocore/lucky/captures.py`, `CAL_NAMES`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L44-L47), `cal_type_of` and [`frame_type_kind`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L96).
28. <a id="ref-planetproc-config-3"></a>[`planetproc/config.py`, `skip_dirs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L28); solarproc and lunarproc have the same list.
29. <a id="ref-astrocore-captures-2"></a>[`astrocore/lucky/captures.py`, the capture's output folder](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/captures.py#L483).
30. <a id="ref-eclipseproc-sessions-holds"></a>Code: [`eclipseproc/sessions.py, _holds_eclipses`](https://github.com/mayersjd/AstroProc/blob/88875c1ab9afb85bb6ed4a274db8ab9b2b7d4618/_tools/eclipseproc/eclipseproc/sessions.py#L91). Test: [`eclipseproc/tests/solar_date_check.py, check_a_folder_of_eclipses`](https://github.com/mayersjd/AstroProc/blob/88875c1ab9afb85bb6ed4a274db8ab9b2b7d4618/_tools/eclipseproc/tests/solar_date_check.py#L47).
31. <a id="ref-eclipseproc-sessions"></a>[`eclipseproc/sessions.py`, how sessions are found](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L9-L17).
32. <a id="ref-eclipseproc-sessions-base"></a>[`eclipseproc/sessions.py`, the results folder](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L388).
33. <a id="ref-cometproc-config"></a>[`cometproc/config.py`, `target_match` and `target_exclude`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/config.py#L39-L41).
34. <a id="ref-astrocore-sessions-is_target_folder"></a>Code: [`astrocore/sessions.py, is_target_folder`](https://github.com/mayersjd/AstroProc/blob/317e797d7aa62c80d971544e26ff85b54eac39d9/_tools/astrocore/astrocore/sessions.py#L185). Test: [`cometproc/tests/test_folder_nights.py, test_a_folder_that_only_holds_comets_is_not_one`](https://github.com/mayersjd/AstroProc/blob/317e797d7aa62c80d971544e26ff85b54eac39d9/_tools/cometproc/tests/test_folder_nights.py#L61).
35. <a id="ref-astroplan-cli"></a>[`astroplan/cli.py`, `--root`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/cli.py#L27).
