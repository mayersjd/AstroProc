# AstroProc

[![Tests](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml/badge.svg)](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml)
[![Docs](https://github.com/mayersjd/AstroProc/actions/workflows/docs.yml/badge.svg)](https://mayersjd.github.io/AstroProc/)

AstroProc does the long work on your astro photos, and leaves the picture to you. You point it at the folder that holds your photos
and videos. It sorts them, leaves out the poor frames, corrects for your camera and optics, and adds the rest together into one
cleaner picture.

Then you make it yours. For deep-sky photos and comets, AstroProc's **Finish** tab has sliders for brightness, colour and detail, and
shows each change as you make it [[1](#ref-astrogui-finish-tab)]. Or open the unstretched picture in the program you already use, such as
PixInsight or Siril. If you would rather not do that part, AstroProc finishes the picture by itself.

The results go into a `_processed` folder beside your photos. AstroProc never changes your original files, and
it never overwrites an earlier result [[2](#ref-repo-astro-pipeline-interface)]. You don't need to know Python or use a terminal: it is one
window, and it sets up everything it needs on its first start.

![Results from AstroProc's real sample photos: the Whirlpool Galaxy, Jupiter with its Great Red Spot, and the corona of a total solar eclipse](_tools/docs/images/real-results.jpg)

*What AstroProc makes by itself from its sample photos: two hours through red, green and blue filters, 400 frames of video, and an eclipse
[[3](#ref-sample_data-real_samples)]. Photos: the galaxy by the [Moana Project](https://erellaz.com/moana/open-datasets/m51-the-whirlpool-galaxy/), Jupiter and the eclipse by Joshua Mayersky. All [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), cropped.
You can try it yourself.*

<!-- github-only: start -->
The docs are also a website, with search: [mayersjd.github.io/AstroProc](https://mayersjd.github.io/AstroProc/).
<!-- github-only: end -->

## What it processes

| Your photos | The tool that does it |
|---|---|
| Nebulae, galaxies and star clusters: many long exposures of one object | [Deep-sky processing](_tools/deepskyproc/README.md) |
| Planets: videos, or bursts of short photos | [Planetary processing](_tools/planetproc/README.md) |
| The Moon: videos or photos, at any phase | [Lunar processing](_tools/lunarproc/README.md) |
| The Sun in white light, H-alpha or Ca-K, through a safe solar filter | [Solar processing](_tools/solarproc/README.md) |
| Solar and lunar eclipses | [Eclipse processing](_tools/eclipseproc/README.md) |
| Comets | [Comet processing](_tools/cometproc/README.md) |
| Planning a night: what is up, when, and how it fits your gear | [Target planning](_tools/astroplan/README.md) |

Each tool finds its own photos by the names of the folders they are in, such as `Jupiter`,
`M42 - Orion Nebula` or `Moon`. For the planets, the Sun and the Moon, the file's own name will do too.
[Library folders](_tools/docs/LIBRARY.md) lists the names.

## Is AstroProc for you?

If you already process in DeepSkyStacker, Siril or PixInsight, this is how AstroProc differs:

- **The routine steps run by themselves.** For deep-sky photos, one run sorts the frames into lights, darks,
  flats and bias, grades them and rejects the poor ones, calibrates, stacks each night, combines the
  nights and makes a first finished picture [[4](#ref-deepskyproc-cli-2)]. Comets, planets, the Sun, the Moon and eclipses have a
  tool each.
- **You can still steer it.** Every setting is listed with its default. A run can pause twice, and at
  the first pause you can correct a frame's class or a calibration choice in a CSV file; your edits
  survive later runs [[5](#ref-astrocore-inventory-load_overrides)].
- **You can finish elsewhere.** Each target is also kept linear, which means not stretched, as 32-bit TIFF and FITS, for Siril,
  PixInsight or GraXpert: the untouched stack (`combined.fits`), and one that is cropped, with the gradient removed and the colour
  calibrated (`linear_prepared.fits`) [[6](#ref-deepskyproc-linear)] [[7](#ref-deepskyproc-cli)]. XISF can be written too [[8](#ref-repo-xisf-output)].
- **It takes more than one frame's worth of sky.** Several pointings of a deep-sky target can be joined
  into one mosaic, when you switch it on [[9](#ref-deepskyproc-mosaic-night)]. A mono camera's filters are
  stacked one by one, then put together in natural colour or as narrowband pictures [[10](#ref-deepskyproc-channels)].
  Both have been tried on synthetic nights and on one public set of real frames.

## How the results are checked

- **Against known answers.** The tests make photos whose sky is known, process them, and compare: where the stars are, how bright, which
  frames should be left out [[11](#ref-repo-known-answers)]. They run on GitHub for every change [[12](#ref-repo-tests-workflow)], and a change that
  alters pictures has to say so in the [changelogs](_tools/CHANGELOG.md) [[13](#ref-repo-bump-labels)].
- **Against its sources.** The guides cite the paper, the data or the test behind each claim, and each tool's *How it works* page gives
  the reason for each method, such as [deep-sky processing's](_tools/deepskyproc/HOW-IT-WORKS.md).
- **What isn't checked yet is listed.** Each tool's guide ends with its limits. The largest gaps are real frames that the project doesn't
  have: a comet night from a colour camera, the Sun in H-alpha and Ca-K, and raw files from more makes of camera.
  You can [help with those](_tools/ROADMAP.md).

## How it is made

AI assistants write much of AstroProc's code and guides. The maintainer decides what is built, tests it and is responsible for it. All of
it is open: each change, its reason and its checks are on [GitHub](https://github.com/mayersjd/AstroProc/pulls?q=is%3Apr+is%3Amerged).

## Get AstroProc

Download the file for your system from the
[latest release](https://github.com/mayersjd/AstroProc/releases/latest) and unpack it where you want
your AstroProc folder:

| System | File | Start it with |
|---|---|---|
| Windows | `AstroProc-<version>-windows.zip` | `AstroProc.exe` |
| macOS (Apple silicon) [[14](#ref-github-release)] | `AstroProc-<version>-macos.zip` | `AstroProc.app`, after one step: see [Install](_tools/docs/INSTALL.md#macos) |
| Linux (Ubuntu 22.04, Debian 12, Fedora 36 or later) [[15](#ref-github-release-2)] | `AstroProc-<version>-linux.tar.gz` | `./AstroProc` |

The programs are not signed, so Windows and macOS warn you the first time.
[Install](_tools/docs/INSTALL.md) says what to click, what Linux needs first, and how to set up
from the source code instead. It also says how to
[uninstall AstroProc](_tools/docs/INSTALL.md#uninstalling-astroproc), with the uninstaller in your system's
folder, which never touches your photos or results.

## Your first run

1. **Set up the tools.** The download offers to set up all the tools when it first starts. Choose **Set up now**: it downloads
   what the tools need, including their own copy of Python. This takes several minutes and needs an internet
   connection, and runs while you go on. From the source, the setup script has already done this, so AstroProc
   doesn't ask.
2. **Choose your photo library:** the folder that holds your astro photos, on any drive. Your photos stay where
   they are; nothing is copied or moved. No photos sorted yet? Choose **Not now**; you can set it later in
   **File ▸ AstroProc settings…**.
3. **Take the tour.** A short tour shows you around the window. Its last step offers real sample
   photos, such as the Whirlpool Galaxy, a comet and a total solar eclipse, and runs the right tool on the ones you pick. It says how much it
   downloads first. (Its button can be pressed once a tool is set up.)
4. **Describe your gear** (your cameras, and your telescopes or lenses) in the **Gear** tab, and where
   you observe from in the **Site** tab. The tools use them to measure and check your pictures.
5. **Run a tool** from the **Run** tab. When it finishes, the **Results** tab shows what it made.

If something doesn't work, choose **Tools ▸ Check setup** in AstroProc. It checks each tool's
set-up, your gear and site, the free disk space and the online services, and says how to fix each
problem it finds.

## Where to go next

- The [user guide](_tools/docs/USER-GUIDE.md): the sample photos, your own library, and reading the
  results. [Library folders](_tools/docs/LIBRARY.md) says how to name your folders, and the
  [glossary](_tools/docs/GLOSSARY.md) explains the words the guides use. They and every tool's guide can also be read
  inside AstroProc: **Help ▸ User guide** (F1).
- The guide for each tool, linked in the table above.
- [The AstroProc window](_tools/astrogui/README.md): every tab and button.
- [Developing the AstroProc window](_tools/astrogui/DEVELOPING.md): how the window finds and runs the tools, the build, and its tests.
- Questions and pictures to share: [Discussions](https://github.com/mayersjd/AstroProc/discussions).
  Bugs and ideas: [Issues](https://github.com/mayersjd/AstroProc/issues).
- To help, read [`CONTRIBUTING.md`](CONTRIBUTING.md). The most useful help is real frames from cameras
  and telescopes the project doesn't have yet. It also covers code, tests and versions; the
  [roadmap](_tools/ROADMAP.md) and the issues labelled
  [good first issue](https://github.com/mayersjd/AstroProc/labels/good%20first%20issue) are good places
  to start.
- Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately, as
  [`SECURITY.md`](SECURITY.md) says.

## Licence

AstroProc is MIT licensed (see [`LICENSE`](LICENSE)). It uses other people's data and software, each
under its own terms: [`DATA-CREDITS.md`](DATA-CREDITS.md) lists them all.

## References

1. <a id="ref-astrogui-finish-tab"></a>Code: [`astrogui/ui/finish_panel.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/astrogui/astrogui/ui/finish_panel.py) and [`astrogui/ui/adjust_page.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/astrogui/astrogui/ui/adjust_page.py). Test: [`astrogui/tests/adjust_check.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/astrogui/tests/adjust_check.py).
2. <a id="ref-repo-astro-pipeline-interface"></a>The rule: [the pipeline interface, *Rules*](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astro-pipeline-interface.md#L266-L267). New run folders: code, [`astrocore/sessions.py`, `plan_run_folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L423-L426); test, [`astrocore/tests/test_run_folders.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_run_folders.py#L20). Input files left unchanged: [`astrocore/untouched.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/untouched.py), which every processing tool's end-to-end test runs, such as [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L808).
3. <a id="ref-sample_data-real_samples"></a>The sets: [`sample_data/real_samples.json`](https://github.com/mayersjd/AstroProc/blob/3ef1580db835cedd769f1cb9f881a80d8acc702f/_tools/sample_data/real_samples.json). The pictures: [`sample_data/make_guide_images.py, real`](https://github.com/mayersjd/AstroProc/blob/3ef1580db835cedd769f1cb9f881a80d8acc702f/_tools/sample_data/make_guide_images.py#L65).
4. <a id="ref-deepskyproc-cli-2"></a>Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L1-L31). Test: [`synthetic_check.py, the stages`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L910).
5. <a id="ref-astrocore-inventory-load_overrides"></a>Code: [`astrocore/inventory.py, load_overrides`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L202) and [`load_plan_overrides`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L449). Test: [`synthetic_check.py, a hand edit kept`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L760-L761).
6. <a id="ref-deepskyproc-linear"></a>Code: [`astrocore/finish.py, _write_prepared`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/finish.py#L2087). Tests: [`deepskyproc/tests/test_linear.py, test_the_prepared_picture_has_the_gradient_removed_and_the_stack_s_own_noise`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L44) and [`deepskyproc/tests/test_linear.py, test_with_no_noise_reduction_the_two_differ_only_in_the_middles_of_overexposed_stars`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L56).
7. <a id="ref-deepskyproc-cli"></a>Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/cli.py#L1-L31) and [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L46-L54). Test: [`deepskyproc/tests/synthetic_check.py, the combined folder`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L488).
8. <a id="ref-repo-xisf-output"></a>The linear stack and integration written as XISF too, when asked: [`astrocore/defaults.py`, `stack.outputs` and `integrate.outputs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L136).
9. <a id="ref-deepskyproc-mosaic-night"></a>Test: [`dev/tests/test_synthetic_night_deepsky.py, test_a_mosaic_s_panels_become_one_even_picture`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/dev/tests/test_synthetic_night_deepsky.py#L136).
10. <a id="ref-deepskyproc-channels"></a>Code: [`deepskyproc/channels.py, run`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/deepskyproc/channels.py#L37). Tests: [`deepskyproc/tests/test_channels.py, test_every_picture_that_the_filters_allow`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L20) and [`test_filters_lined_up_and_put_together`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L102).
11. <a id="ref-repo-known-answers"></a>Tests: [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/deepskyproc/tests/synthetic_check.py), and the other tools' files of that name. A made-up night with its answers: [`dev/synthetic_night.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/dev/synthetic_night.py).
12. <a id="ref-repo-tests-workflow"></a>The workflow: [`.github/workflows/tests.yml`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/.github/workflows/tests.yml#L87).
13. <a id="ref-repo-bump-labels"></a>Code: [`dev/bump.py`](https://github.com/mayersjd/AstroProc/blob/cbe6327533ad0a28661f5bf9e15b0e5bb3bf19b0/_tools/dev/bump.py#L77).
14. <a id="ref-github-release"></a>The macOS download is built on GitHub's `macos-latest` runner: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/.github/workflows/release.yml#L38). That runner is arm64 (Apple M1): GitHub, [*Supported runners and hardware resources*](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
15. <a id="ref-github-release-2"></a>The Linux download is built on Ubuntu 22.04 [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/.github/workflows/release.yml#L42), so it needs that system's glibc, 2.35, or newer: Ubuntu, [libc6 in jammy (22.04)](https://packages.ubuntu.com/jammy/libc6). Debian 12 has glibc 2.36 and Fedora 36 has 2.35: the GNU C Library, [*Release process*, distribution branch mapping](https://sourceware.org/glibc/wiki/Release).
