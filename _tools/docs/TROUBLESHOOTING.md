# Troubleshooting

## Start with Check setup

Choose **Tools ▸ Check setup** in AstroProc's window. Without the window, run `_tools\doctor.bat` on
Windows, or `./_tools/doctor.sh` on macOS and Linux, in your AstroProc folder.

It checks each tool's Python environment, ASTAP (the optional plate solver), the free disk space,
your gear and site files, and whether the online services answer from your computer. Each problem
comes with a **fix:** line [[1](#ref-repo-doctor-2)]. **Copy report** copies the whole result, to paste into a bug report.

## Messages you may see

**"no targets with raw files found under …"** (deep-sky processing) [[2](#ref-deepskyproc-cli-3)]

No folder in your library has a name that starts with a catalogue name, such as `M42` or `NGC 7000`.
Rename the object's folder, or see *Other folder names* in [Library folders](LIBRARY.md#deep-sky-objects).

**"no planetary captures found under … (folders or files named after a planet: …)"**, or the same for the Sun or the Moon [[3](#ref-planetproc-cli-_nothing_found)]

Neither a folder on the way to your videos nor a file's own name says the planet, the Sun or the Moon. Put the videos in a folder named after the target, or process one video
with **Process one capture file** (see the [user guide](USER-GUIDE.md#5-process-one-file)).

**"Gear check: …"**, and the run pauses [[4](#ref-astrocore-disccli-gear_message)]

The photos don't match the gear setup the tool would use: another camera, another focal length, or
an image scale that the photos themselves contradict. Fix or add the setup in the **Gear** tab and run
again. If the setup is right after all, press **Continue** to use it anyway.

**"the disk is full, writing …"** or **"… can't be written: its folder is read-only …"** [[5](#ref-astrocore-events-disk_trouble)]

The run stopped because it couldn't write a result. Your photos and earlier results stay as they are. Make room on that disk, or
make the folder writable, and press **Run again**. On Windows, a table that is open in a spreadsheet can't be written either:
close it first. To keep the results on another disk, run the tool from a command line with `--out` and a folder there.

**"ASTAP not found: no plate solve …"** [[6](#ref-astrocore-platesolve-msg)]

ASTAP, the plate solver, is not installed. It's optional: the tools still work. Without it,
deep-sky and comet processing can't work out exactly where the picture points, so they take the
colour balance from the stars' own colours instead of a star catalogue [[7](#ref-astrocore-finish)]. To install it, see
[ASTAP's page](https://www.hnsky.org/astap.htm), with a star database. Which one depends on your gear's field: **Check
setup** (Tools menu) names it once ASTAP is there.

**"not solved (…); the star database may be why …"** [[8](#ref-astrocore-stardb)]

ASTAP looks for the stars of your picture in a star database, and each one is for fields of some sizes. The message
names the one ASTAP used and the one your field needs. **Check setup** says how large it is, where to get it and which
folder it goes into. Without a fitting one the picture stays unsolved, as if ASTAP weren't there.

| The height of your field | Star database | Download |
|---|---|---|
| under 0.6 degrees | D80 | 1.2 GB |
| 0.6 to 6 degrees | D50, or the smaller D20 or D05; D80 does too | 900 MB, 400 MB, 100 MB |
| 6 to 20 degrees | G05 | 100 MB |
| over 20 degrees | W08 | 1 MB |

The fields are from ASTAP's page and the sizes from its download page [[9](#ref-astap-databases)]. With several installed ASTAP
chooses by the field, unless the setting `platesolve.database` names one.

**"bad config: Unknown setting '…' in config"** [[10](#ref-astrocore-settings)]

A settings file, or a `--set` option, names a setting the tool doesn't have. Check its spelling against
the tool's **Settings** tab.

**"setting … is no longer used"**, or **"settings no longer used: the gear comes only from AstroProc's Gear tab"** [[11](#ref-planetproc-config-retired)]

A settings file from an older version has a setting that is gone. The run goes on without it. Remove
it from the file, or save the settings again from the **Settings** tab.

**"… the computer ran out of memory. To need less: …"** (eclipse processing) [[12](#ref-eclipseproc-workers-pool)]

Several large frames are worked on at once. Close other programs and run again; the finished stages are
kept, so start from the one that failed. If it happens again, run with `--workers 1`. In the HDR stage you
can also set `hdr.resolution` to `half` in the tool's **Settings** tab: it needs less than half the memory, and
the picture has half the width and height.

**"AstroProc needs PySide6"** [[13](#ref-astrogui-app-pyside_missing)]

AstroProc's window library is missing. From the source, run the one-click setup again. With the
download, download it again: on Linux, check that your system is new enough (see
[Install](INSTALL.md#before-you-start)).

**"Windows protected your PC"**, or macOS says AstroProc "can't be opened"

The program isn't signed. [Install](INSTALL.md#windows) says what to do.

## A button or setting is greyed out

It doesn't apply to what is selected. Hold the mouse over it, and it says why. While a run is going,
**Run now** is greyed out: use **Add to queue**.

## The computer is slow while a run is going

The processing tools use most of the processor and the free memory, and leave some of both for other
programs [[14](#ref-astrocore-resources-use)]. To leave more, set **Workers** on the Run tab, or `--workers` on the command
line, to a smaller number. The run then takes longer, and the pictures are the same [[15](#ref-astrocore-stack-split_frames), [16](#ref-eclipseproc-workers_check), [17](#ref-planetproc-side_by_side)].
For planets, the Sun and the Moon, **Workers** is how many captures are worked on at a time; set `stack.measure_workers`
on the **Settings** tab to a small number too.

## Without the internet

The tools work offline. A few steps use online services, and fall back when they can't reach them:

- Planet sizes come from JPL Horizons; offline, planetary processing uses its built-in ephemeris [[18](#ref-planetproc-config-4)].
- Comet and asteroid orbits need JPL's Small-Body Database. A comet's positions are downloaded once and kept [[19](#ref-astrocore-horizons-2)].
- Deep-sky and comet processing need a plate solve and Gaia star colours (from VizieR, ESA's archive or GAVO's, whichever answers) for colour
from a star catalogue. Without them, they use the stars' own balance [[7](#ref-astrocore-finish)].
  A field's Gaia stars are downloaded once and kept: a later run of the same target needs no download,
  also when its plate solve moves a little [[20](#ref-astrocore-gaia-cache)]. The first time, a wide field (a 200 mm
  lens) can take a minute or two.
- Target planning's sky pictures come from SkyView or hips2fits. For a trip to a place without internet,
  [`astroplan prepare`](../astroplan/README.md#prepare-for-a-trip) fetches them ahead, with the positions and eclipses.
- A chart's nebula lists come from VizieR and its asteroids and comets from JPL, once each, and are kept. Without them the
  chart has the NGC, IC and Messier objects and the named stars only, and the log says so. JPL's search can take a minute.
- Stacking on a graphics card needs a package that setup adds. If it's missing, a deep-sky run with `stack.graphics_card` on `auto`
  downloads it once. Without a connection, the processor makes the stacks, and a warning says so [[21](#ref-astrocore-gpucheck-provide)].

## How a run ended

The **Queue** tab and the log say how each run ended. The same codes come back from the command line [[22](#ref-astrocore-clitools)]:

| Code | Meaning |
|---|---|
| 0 | Finished |
| 1 | Nothing to process was found |
| 2 | A wrong option or setting, named in the message |
| 3 | Paused for review, or at a gear check: press **Continue** |
| 4 | A stage failed: the log says which and why |

## Reporting a bug

Press **Bug report** beside the run's log. (For an earlier run, select it in the **Queue** tab first.)
It saves a zip in AstroProc's data folder with the run's log, settings, reports and the versions [[23](#ref-astrogui-bundle)].
It leaves out your photos, your gear and site files, and it takes your user name, your folder paths
and your site out of the text. Nothing is sent. Look through the zip first: the names of folders and
files inside your library are kept. Then open an [issue](https://github.com/mayersjd/AstroProc/issues)
and attach it. [`CONTRIBUTING.md`](../../CONTRIBUTING.md) says what else helps.

## References

1. <a id="ref-repo-doctor-2"></a>Code: [`_tools/doctor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/doctor.py#L2) and [`astrogui/core/doctor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/doctor.py#L1). Test: [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/doctor_check.py#L1).
2. <a id="ref-deepskyproc-cli-3"></a>[`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L727).
3. <a id="ref-planetproc-cli-_nothing_found"></a>Code: [`planetproc/cli.py`, `_nothing_found`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/cli.py#L333-L336) and, for the Sun and the Moon, [`astrocore/lucky/disccli.py`, `nothing_found`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disccli.py#L144-L146). Test: [`planetproc/tests/test_list_empty.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_list_empty.py#L18).
4. <a id="ref-astrocore-disccli-gear_message"></a>For planets, the Sun and the Moon: [`astrocore/lucky/disccli.py`, `gear_message`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disccli.py#L76-L79); each frame tool writes its own. Test: [`deepskyproc/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/gear_check.py#L229).
5. <a id="ref-astrocore-events-disk_trouble"></a>Code: [`astrocore/events.py, disk_trouble`](https://github.com/mayersjd/AstroProc/blob/1563db2f7012a48030e098559f14e0716dfeeebf/_tools/astrocore/astrocore/events.py#L264). Test: [`astrocore/tests/test_events.py, test_a_full_disk_says_what_to_do`](https://github.com/mayersjd/AstroProc/blob/1563db2f7012a48030e098559f14e0716dfeeebf/_tools/astrocore/tests/test_events.py#L71).
6. <a id="ref-astrocore-platesolve-msg"></a>[`astrocore/platesolve.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/platesolve.py#L218-L219).
7. <a id="ref-astrocore-finish"></a>[`astrocore/finish.py`, the fallback to the stars' own white balance](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1810).
8. <a id="ref-astrocore-stardb"></a>Code: [`astrocore/stardb.py, why_not`](https://github.com/mayersjd/AstroProc/blob/5d47e5a2d07390e4cdb49780b24d560e7701127d/_tools/astrocore/astrocore/stardb.py#L89) and [`astrocore/data/star_databases.json`](https://github.com/mayersjd/AstroProc/blob/5d47e5a2d07390e4cdb49780b24d560e7701127d/_tools/astrocore/astrocore/data/star_databases.json). Tests: [`astrocore/tests/test_stardb.py`](https://github.com/mayersjd/AstroProc/blob/5d47e5a2d07390e4cdb49780b24d560e7701127d/_tools/astrocore/tests/test_stardb.py).
9. <a id="ref-astap-databases"></a>H. Kleijn, "ASTAP's star databases", fields and automatic choice; download sizes at sourceforge.net/projects/astap-program, [hnsky.org/astap.htm](https://www.hnsky.org/astap.htm).
10. <a id="ref-astrocore-settings"></a>[`astrocore/settings.py`, `merge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/settings.py#L18). Test: [`astroplan/tests/test_plan.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L530).
11. <a id="ref-planetproc-config-retired"></a>Code: [`planetproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L186-L188) and [`deepskyproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/config.py#L25-L27). Tests: [`planetproc/tests/test_post.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L484) and [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L165).
12. <a id="ref-eclipseproc-workers-pool"></a>Code: [`eclipseproc/workers.py, pool`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/workers.py#L63). Test: [`eclipseproc/tests/stack_memory_check.py, check_out_of_memory`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/stack_memory_check.py#L146).
13. <a id="ref-astrogui-app-pyside_missing"></a>Code: [`astrogui/ui/app.py`, `pyside_missing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/app.py#L21-L35). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py#L266).
14. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L40), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L69) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L71). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_spawned_workers.py#L105).
15. <a id="ref-astrocore-stack-split_frames"></a>Code: [`astrocore/stack.py, split_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L218). Test: [`astrocore/tests/test_stack_bands.py, test_the_stack_is_the_same_for_any_number_of_workers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stack_bands.py#L158).
16. <a id="ref-eclipseproc-workers_check"></a>Code: [`eclipseproc/render.py, earthshine_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L771), the only step that shares one stack's frames among workers. Test: [`eclipseproc/tests/workers_check.py, check_earthshine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/workers_check.py#L129).
17. <a id="ref-planetproc-side_by_side"></a>Tests: [`planetproc/tests/test_sample_jupiter.py, test_captures_side_by_side_give_the_same_results`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_sample_jupiter.py#L175) and [`astrocore/tests/test_lucky.py, test_measuring_in_worker_processes_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L501).
18. <a id="ref-planetproc-config-4"></a>[`planetproc/config.py`, `use_horizons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L36).
19. <a id="ref-astrocore-horizons-2"></a>[`astrocore/horizons.py`, its cache](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/horizons.py#L15-L16).
20. <a id="ref-astrocore-gaia-cache"></a>Code: [`astrocore/gaia.py, _cached`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gaia.py#L227). Test: [`astrocore/tests/test_gaia_mirrors.py, test_a_moved_solve_downloads_nothing`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_gaia_mirrors.py#L133).
21. <a id="ref-astrocore-gpucheck-provide"></a>Code: [`astrocore/gpucheck.py, provide`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/astrocore/astrocore/gpucheck.py#L86) and [`_tools/setup_all.py, setup_tool`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/setup_all.py#L109). Tests: [`astrocore/tests/test_gpucheck.py, test_a_real_environment_gets_the_package`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/astrocore/tests/test_gpucheck.py#L151) and [`dev/tests/test_packaging.py, test_setup_adds_the_graphics_card_package`](https://github.com/mayersjd/AstroProc/blob/14842200e723822cd17c8bfe8107eb2a11172868/_tools/dev/tests/test_packaging.py#L77).
22. <a id="ref-astrocore-clitools"></a>Code: [`astrocore/clitools.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/clitools.py#L13); the rule: [the pipeline interface, *Exit codes*](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astro-pipeline-interface.md#L259).
23. <a id="ref-astrogui-bundle"></a>Code: [`astrogui/core/bundle.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/bundle.py#L4-L6). Test: [`astrogui/tests/bundle_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/bundle_check.py#L1).
