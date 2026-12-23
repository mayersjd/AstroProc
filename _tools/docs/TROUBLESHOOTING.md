# Troubleshooting

## Start with Check setup

Press **Check setup** at the top of AstroProc's window. Without the window, run `_tools\doctor.bat` on
Windows, or `./_tools/doctor.sh` on macOS and Linux, in your AstroProc folder.

It checks each tool's Python environment, ASTAP (the optional plate solver), the free disk space,
your gear and site files, and whether the online services answer from your computer. Each problem
comes with a **fix:** line [[1](#ref-repo-doctor-2)]. **Copy report** copies the whole result, to paste into a bug report.

## Messages you may see

**"no targets with raw files found under …"** (deep-sky processing) [[2](#ref-deepskyproc-cli-3)]

No folder in your library has a name that starts with a catalogue name, such as `M42` or `NGC 7000`.
Rename the object's folder, or see *Other folder names* in [Library folders](LIBRARY.md#deep-sky-objects).

**"no planetary captures found under … (folders named after a planet: …)"**, or the same for the Sun or the Moon [[3](#ref-planetproc-cli-_nothing_found)]

No folder on the way to your videos is named after the planet, the Sun or the Moon. A name only in
the file name doesn't count. Put the videos in a folder named after the target, or process one video
with **Process one capture file** (see the [user guide](USER-GUIDE.md#5-process-one-file)).

**"Gear check: …"**, and the run pauses [[4](#ref-astrocore-disccli-gear_message)]

The photos don't match the gear setup the tool would use: another camera, another focal length, or
an image scale that the photos themselves contradict. Fix or add the setup in the **Gear** tab and run
again. If the setup is right after all, press **Continue** to use it anyway.

**"ASTAP not found: no plate solve …"** [[5](#ref-astrocore-platesolve-msg)]

ASTAP, the plate solver, is not installed. It's optional: the tools still work. Without it,
deep-sky and comet processing can't work out exactly where the picture points, so they take the
colour balance from the stars' own colours instead of a star catalogue [[6](#ref-astrocore-finish)]. To install it, see
[ASTAP's page](https://www.hnsky.org/astap.htm), with a star database such as D50.

**"bad config: Unknown setting '…' in config"** [[7](#ref-astrocore-settings)]

A settings file, or a `--set` option, names a setting the tool doesn't have. Check its spelling against
the tool's **Settings** tab.

**"setting … is no longer used"**, or **"settings no longer used: the gear comes only from AstroProc's Gear tab"** [[8](#ref-planetproc-config-retired)]

A settings file from an older version has a setting that is gone. The run goes on without it. Remove
it from the file, or save the settings again from the **Settings** tab.

**"… the computer ran out of memory. To need less: …"** (eclipse processing) [[9](#ref-eclipseproc-workers-pool)]

Several large frames are worked on at once. Close other programs and run again; the finished stages are
kept, so start from the one that failed. If it happens again, run with `--workers 1`. In the HDR stage you
can also set `hdr.resolution` to `half` in the tool's **Settings** tab: it needs less than half the memory, and
the picture has half the width and height.

**"AstroProc needs PySide6"** [[10](#ref-astrogui-app-pyside_missing)]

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
programs [[11](#ref-astrocore-resources-use)]. To leave more, set **Workers** on the Run tab, or `--workers` on the command
line, to a smaller number. The run then takes longer, and the pictures are the same [[12](#ref-astrocore-stack-split_frames), [13](#ref-eclipseproc-workers_check), [14](#ref-planetproc-side_by_side)].
For planets, the Sun and the Moon, **Workers** is how many captures are worked on at a time; set `stack.measure_workers`
on the **Settings** tab to a small number too.

## Without the internet

The tools work offline. A few steps use online services, and fall back when they can't reach them:

- Planet sizes come from JPL Horizons; offline, planetary processing uses its built-in ephemeris [[15](#ref-planetproc-config-4)].
- Comet and asteroid orbits need JPL's Small-Body Database. A comet's positions are downloaded once and kept [[16](#ref-astrocore-horizons-2)].
- Deep-sky and comet processing need a plate solve and Gaia star colours (from VizieR) for colour
from a star catalogue. Without them, they use the stars' own balance [[6](#ref-astrocore-finish)].
  A field's Gaia stars are downloaded once and kept: a later run of the same target needs no download,
  also when its plate solve moves a little [[17](#ref-astrocore-gaia-cache)]. The first time, a wide field (a 200 mm
  lens) can take a minute or two.
- Target planning's sky pictures come from SkyView or hips2fits.

## How a run ended

The **Queue** tab and the log say how each run ended. The same codes come back from the command line [[18](#ref-astrocore-clitools)]:

| Code | Meaning |
|---|---|
| 0 | Finished |
| 1 | Nothing to process was found |
| 2 | A wrong option or setting, named in the message |
| 3 | Paused for review, or at a gear check: press **Continue** |
| 4 | A stage failed: the log says which and why |

## Reporting a bug

Press **Bug report** beside the run's log. (For an earlier run, select it in the **Queue** tab first.)
It saves a zip in AstroProc's data folder with the run's log, settings, reports and the versions [[19](#ref-astrogui-bundle)].
It leaves out your photos, your gear and site files, and it takes your user name, your folder paths
and your site out of the text. Nothing is sent. Look through the zip first: the names of folders and
files inside your library are kept. Then open an [issue](https://github.com/mayersjd/AstroProc/issues)
and attach it. [`CONTRIBUTING.md`](../../CONTRIBUTING.md) says what else helps.

## References

1. <a id="ref-repo-doctor-2"></a>Code: [`_tools/doctor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/doctor.py#L2) and [`astrogui/core/doctor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/doctor.py#L1). Test: [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/doctor_check.py#L1).
2. <a id="ref-deepskyproc-cli-3"></a>[`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/deepskyproc/cli.py#L605).
3. <a id="ref-planetproc-cli-_nothing_found"></a>Code: [`planetproc/cli.py`, `_nothing_found`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/cli.py#L305-L308) and, for the Sun and the Moon, [`astrocore/lucky/disccli.py`, `nothing_found`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/disccli.py#L129-L131). Test: [`planetproc/tests/test_list_empty.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_list_empty.py#L18).
4. <a id="ref-astrocore-disccli-gear_message"></a>For planets, the Sun and the Moon: [`astrocore/lucky/disccli.py`, `gear_message`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/disccli.py#L69-L72); each frame tool writes its own. Test: [`deepskyproc/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/gear_check.py#L228).
5. <a id="ref-astrocore-platesolve-msg"></a>[`astrocore/platesolve.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/platesolve.py#L215-L216).
6. <a id="ref-astrocore-finish"></a>[`astrocore/finish.py`, the fallback to the stars' own white balance](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/finish.py#L1282).
7. <a id="ref-astrocore-settings"></a>[`astrocore/settings.py`, `merge`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/settings.py#L18). Test: [`astroplan/tests/test_plan.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astroplan/tests/test_plan.py#L497).
8. <a id="ref-planetproc-config-retired"></a>Code: [`planetproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L170-L172) and [`deepskyproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/deepskyproc/config.py#L25-L27). Tests: [`planetproc/tests/test_post.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_post.py#L306) and [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/unit_check.py#L156).
9. <a id="ref-eclipseproc-workers-pool"></a>Code: [`eclipseproc/workers.py, pool`](https://github.com/mayersjd/AstroProc/blob/e5b5fc488c8a91b7720e9fa498290da3cdcc5d93/_tools/eclipseproc/eclipseproc/workers.py#L28). Test: [`eclipseproc/tests/stack_memory_check.py, check_out_of_memory`](https://github.com/mayersjd/AstroProc/blob/e5b5fc488c8a91b7720e9fa498290da3cdcc5d93/_tools/eclipseproc/tests/stack_memory_check.py#L141).
10. <a id="ref-astrogui-app-pyside_missing"></a>Code: [`astrogui/ui/app.py`, `pyside_missing`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/ui/app.py#L21-L35). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/core_check.py#L266).
11. <a id="ref-astrocore-resources-use"></a>Code: [`astrocore/resources.py, cores_to_use`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/astrocore/resources.py#L37), [`memory_to_use`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/astrocore/resources.py#L66) and [`astrocore/workers.py, step_back`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/astrocore/workers.py#L69). Tests: [`astrocore/tests/test_resources.py, test_some_of_the_processor_is_left`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/tests/test_resources.py#L58), [`test_some_of_the_memory_is_left`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/tests/test_resources.py#L64) and [`astrocore/tests/test_spawned_workers.py, test_workers_step_back_and_share_the_processor`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/tests/test_spawned_workers.py#L105).
12. <a id="ref-astrocore-stack-split_frames"></a>Code: [`astrocore/stack.py, split_frames`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/astrocore/stack.py#L207). Test: [`astrocore/tests/test_stack_bands.py, test_the_stack_is_the_same_for_any_number_of_workers`](https://github.com/mayersjd/AstroProc/blob/b0f97ed00292853ba296f37068d1e8241299563a/_tools/astrocore/tests/test_stack_bands.py#L158).
13. <a id="ref-eclipseproc-workers_check"></a>Code: [`eclipseproc/render.py, earthshine_layer`](https://github.com/mayersjd/AstroProc/blob/3bd799c7417f1f687799f63f54cf33c4d66a7283/_tools/eclipseproc/eclipseproc/render.py#L652), the only step that shares one stack's frames among workers. Test: [`eclipseproc/tests/workers_check.py, check_earthshine`](https://github.com/mayersjd/AstroProc/blob/3bd799c7417f1f687799f63f54cf33c4d66a7283/_tools/eclipseproc/tests/workers_check.py#L129).
14. <a id="ref-planetproc-side_by_side"></a>Tests: [`planetproc/tests/test_sample_jupiter.py, test_captures_side_by_side_give_the_same_results`](https://github.com/mayersjd/AstroProc/blob/6ef79569120a64133c3199a78f5017dd32ce76a5/_tools/planetproc/tests/test_sample_jupiter.py#L172) and [`astrocore/tests/test_lucky.py, test_measuring_in_worker_processes_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/6ef79569120a64133c3199a78f5017dd32ce76a5/_tools/astrocore/tests/test_lucky.py#L374).
15. <a id="ref-planetproc-config-4"></a>[`planetproc/config.py`, `use_horizons`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L35).
16. <a id="ref-astrocore-horizons-2"></a>[`astrocore/horizons.py`, its cache](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/horizons.py#L15-L16).
17. <a id="ref-astrocore-gaia-cache"></a>Code: [`astrocore/gaia.py, _cached`](https://github.com/mayersjd/AstroProc/blob/cdfd429af79e301089731a7b91764b29506e17a1/_tools/astrocore/astrocore/gaia.py#L227). Test: [`astrocore/tests/test_gaia_mirrors.py, test_a_moved_solve_downloads_nothing`](https://github.com/mayersjd/AstroProc/blob/cdfd429af79e301089731a7b91764b29506e17a1/_tools/astrocore/tests/test_gaia_mirrors.py#L133).
18. <a id="ref-astrocore-clitools"></a>Code: [`astrocore/clitools.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/clitools.py#L14); the rule: [the pipeline interface, *Exit codes*](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astro-pipeline-interface.md#L212).
19. <a id="ref-astrogui-bundle"></a>Code: [`astrogui/core/bundle.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/bundle.py#L4-L6). Test: [`astrogui/tests/bundle_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/bundle_check.py#L1).
