# Developing the AstroProc window

This page is for anyone changing the AstroProc window (the `astrogui` folder): how it finds and runs the
tools, how the program is built, and its tests. How to use the window is in
[the AstroProc window](README.md). The rules every change follows are in
[CONTRIBUTING](../../CONTRIBUTING.md).

## Why the window doesn't contain the tools

AstroProc runs each tool as a separate process, from the tool's own folder and its own `.venv`, and learns
what the tool can do by asking it [[1](#ref-astrogui-discovery-discover)]. This solves three problems:

- **Updates without a rebuild.** A new stage, setting or option shows up as soon as the tool has it,
  because the window reads it from the tool's `info` and `--help` each time it starts. The program is built
  again only when the window's own code changes.
- **Each tool's own packages.** Tools need different packages and versions. A tool in its own process with
  its own Python can't break another, or the window.
- **One way to run a tool.** The window runs exactly the command a user could type, with the same
  `--json` events and exit codes [[2](#ref-repo-astro-pipeline-interface-2)]. What works in the window works in a script, and the
  window shows the command line it will run.

The alternative, importing every tool into the window, would make one program with every package in it,
rebuilt after every tool change, with one tool's crash taking the window down.

## How AstroProc finds and runs tools

- **What counts as a tool:** a folder in `_tools` holding a package `<name>/__main__.py`; `astrogui` itself
  is skipped [[3](#ref-astrogui-discovery-find_tool_folders)].
- **Which Python runs it**, first match wins [[4](#ref-astrogui-discovery-resolve_launcher)]:
  1. the Python set in AstroProc settings;
  2. the tool's `.venv` (`.venv\Scripts\python.exe` on Windows, `.venv/bin/python` elsewhere);
  3. on Windows, the `py` launcher (`py -3.13`, else 3.12, 3.11, else `py -3`); elsewhere `python3`, else `python`;
  4. a frozen `<name>.exe` in the tool's `dist` folder, which works but doesn't pick up script changes.
- **How it runs:** `python -m <tool> <command> --root … --json`, with the tool's folder as the working
  folder. AstroProc reads the JSON events (`run_start`, `stage_start`, `progress`, `message`, `stage_done`,
  `review_needed`, `run_done`, `error` and others) and the exit code: 0 ok, 1 nothing to process, 2 bad
  arguments or config, 3 paused for review, 4 stage failed [[2](#ref-repo-astro-pipeline-interface-2)].
- **The shared files:** every run is told where the gear and site files are, in the `ASTRO_GEAR` and
  `ASTRO_SITE` environment variables, so every tool reads the same files [[5](#ref-astrogui-discovery-set_gear_file)].
- **Caching:** what each tool reports is cached in AstroProc's data folder (`cache` in
  `%APPDATA%\AstroProc` on Windows) until any `.py` file in `_tools` changes, and is read again when AstroProc starts [[6](#ref-astrogui-discovery-fingerprint)]. Asking every tool takes a few seconds, and the answer changes only when
  the code does.
- **Cancel run** stops the tool and its worker processes: `taskkill /T` on Windows, the process group
  elsewhere [[7](#ref-astrogui-runner-cancel)].

For a tool to work fully in AstroProc, it follows the [tool interface](../astro-pipeline-interface.md). In
particular:

- `info` describes the tool;
- options use `argparse`, so `--help` lists them, with "(repeatable)" in the help of repeatable ones
  [[8](#ref-astrogui-helpparse)];
- `review_needed`'s message names the stage to resume from (`--from X`).

## Building the program

The one-click setup (`Windows\setup.bat`, `macOS/setup.command` or `./Linux/setup.sh`, in the AstroProc folder) does
this for the window [[9](#ref-repo-setup_all-main)]:

1. It makes astrogui's `.venv` and installs PySide6 and PyInstaller into it.
2. It builds AstroProc with PyInstaller (`build_exe.py`): `AstroProc.exe` on Windows (one file),
   `AstroProc.app` on macOS (an application bundle) or `AstroProc` on Linux (one file), at the top of the
   AstroProc folder. PyInstaller builds only for the system it runs on, so each system builds its own.
3. It makes a desktop shortcut (Windows) or menu entry (Linux), and starts AstroProc.

**Only when something changed.** `build_exe.py` records what the last build was made from: the window's code,
`astrogui.spec`, the astropy hook (below), `requirements.txt` and `requirements.lock`, and the Python, PySide6 and
PyInstaller versions, in `build/astroproc-build.json` [[10](#ref-astrogui-build_exe-stamp)]. If none of these changed (a tool or a guide doesn't count), it says
"up to date" and builds nothing. The suite's version doesn't count either: the program reads it from
`_tools/VERSION` when it starts, and has a copy inside for a tools folder without that file. Windows can't replace a running program, so close AstroProc before setup
rebuilds it.

**Options** (`_tools/setup_all.py`):

- `--rebuild-exe` builds again even if nothing changed;
- `--no-exe` doesn't build the program, and leaves a launcher script (`AstroProc.bat`, `AstroProc.command`
  or `AstroProc.sh`) that starts the window with the `.venv`;
- `--keep-exe` keeps the program already there, as a downloaded release does;
- `--only astrogui` sets up and builds just the window. `build_exe.bat` does `--only astrogui --rebuild-exe`.

The same launcher script is left when a build fails (no internet, or `binutils` missing on Linux), so
AstroProc always starts [[11](#ref-astrogui-launcher_check)].

**Self-test:** `AstroProc --selftest [report.txt]` starts the window without showing it, and says whether
everything worked, including finding the `_tools` folder beside it and opening a compressed FITS file
[[12](#ref-astrogui-selftest)]. The build workflow on GitHub runs it on each system's new program.
`AstroProc --selftest-restart report.txt` does what a change of the UI scale does: the window starts AstroProc again
and closes. The new copy waits for the old one to end, then runs the self-test, so it fails when it was using the old
copy's unpacked files [[12](#ref-astrogui-selftest)]. The report is there some seconds after the command returns. The
build and release workflows run this on each system's program too.

**Starting AstroProc from AstroProc:** use `start_detached` in `ui/app.py`, never `QProcess.startDetached` or a plain
`Popen`. The built program finds its unpacked files through environment variables that PyInstaller sets. A copy that
inherits them runs from the first one's files, which are deleted when the first one ends
[[13](#ref-astrogui-start-detached)].

**First-run check:** `AstroProc --first-run-check OUT_DIR` does what a new user does first, in the window:
**Set up all tools**, the tour with a screenshot of each step, and **Try the sample** from its last step, with the first set of real
photos and then with the synthetic sample. It fails
when a tool isn't ready after the set-up, when a run fails, or on a warning in a sample run that
`_tools/dev/first_run_expected.txt` doesn't list (one regular expression a line). The screenshots, the runs' logs
and `report.txt` go in OUT_DIR [[14](#ref-astrogui-firstrun)]. The *First run on Windows* workflow runs it on the Windows
download on a fresh runner; the release audit says when (`docs/RELEASE-AUDIT.md`, area 4).

### The astropy hook

A PyInstaller *hook* is a small script that says what of a package goes into the program.
`hooks/hook-astropy.py` is ours, and it takes the place of the one that comes with PyInstaller
[[15](#ref-astrogui-hook-astropy)].

- **Why we have it.** The window uses astropy only to open FITS files. The hook that comes with PyInstaller
  imports every astropy package and bundles them all. Setup then showed warnings about packages the window
  never uses, and the program carried astropy's own tests.
- **What it does.** The same as the other hook, without the tests and the packages in its `LEAVE_OUT` list. A
  package on that list still goes in when another part of astropy imports it.
- **The alternatives:** hiding PyInstaller's warnings would hide real build faults too, and installing
  matplotlib would stop only one of the warnings and make the program bigger.

**When to look at it:**

| What happened | What to do |
|---|---|
| CI's *setup builds the program* step fails on the hook, or `dev/locks.py --upgrade` moved astropy or numpy | Run the check below. |
| Setup, or the check, shows a new warning that names an astropy package | If the window doesn't use the package, add it to `LEAVE_OUT` with the reason beside it. If it does, fix the cause. |
| The self-test's `FITS` line is missing or fails, or an error says `No module named 'astropy...'` | Something needed was left out: shorten `LEAVE_OUT`. |
| The window starts to use another part of astropy | Take that part off `LEAVE_OUT` if it's there, and add its use to the self-test. |
| A new PyInstaller or `pyinstaller-hooks-contrib` changed its own astropy hook | Compare the two, and copy what is new. Theirs is `_pyinstaller_hooks_contrib/stdhooks/hook-astropy.py` in astrogui's `.venv`. |
| The window no longer uses astropy | Delete the hook, its line in `astrogui.spec` and in `HASHED_FILES` in `build_exe.py`, and its part of `tests/exe_check.py`. |

**The check,** in `_tools/astrogui`, with the window's own Python because it needs PyInstaller:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe tests\exe_check.py` |
| macOS and Linux | `.venv/bin/python tests/exe_check.py` |

It fails when the hook gives a warning or collects something it should leave out. CI runs it on every push,
with the newest astropy that `requirements.txt` allows, so a new astropy that needs a change here shows up there
first. Without PyInstaller, this part prints `SKIP`. Then build the program with setup's `--only astrogui --rebuild-exe` and run
its self-test. The *Build AstroProc* workflow on GitHub does both on each system.

### The licences of what is packed

The program has other projects' libraries inside: Qt, Python, and on Linux many of the system's own. Their licences
ask that their text, and for Qt a notice, comes with every copy that is passed on. So each build makes
`THIRD-PARTY-LICENSES.txt`, puts it beside the program and in its Help tab, and the About box leads to it [[16](#ref-astrogui-licences)].

- **How it is made.** `licences.py` gets the list of packed files from PyInstaller, traces each file to the
  project it came from, and reads that project's licence text from where it is installed. So the list always fits the
  program. A list written by hand would be wrong as soon as a library changed.
- **The texts in `licences/`** are the ones no installed package has: what Qt itself uses, ICU's, and what is built
  into Python. `_tools/dev/licence_texts.py` takes them from the projects' source code [[17](#ref-dev-licence_texts)].
- **What is left out:** GNU readline, which is under the GPL and which a window has no use for, and `opengl32sw.dll`, Qt's
  stand-in for a graphics driver on Windows, which only programs that draw with OpenGL need. Also an OpenSSL from the build computer's own folders on Windows, which
  PyInstaller packs for Qt's networking: the window downloads with Python, which has its own.
- **When a text is missing:** a build on your own computer goes on. The *Release downloads* workflow stops, and names the files.

| What happened | What to do |
|---|---|
| `dev/locks.py --upgrade` moved PySide6, or `tests/licences_check.py` says that `qt.txt` is for another Qt | Run `python dev/licence_texts.py` in `_tools`, look through the changes, and commit them. |
| The workflow names a file without a licence text | Find the project it belongs to. Add its text to `licences/` and a case for it in `licences.py`, or leave the file out if the window doesn't need it. |
| A new library is under the GPL, or has terms you don't know | Don't ship it. Ask in an issue first. |

## Changing the window

The [UI style guide](../docs/UI-STYLE-GUIDE.md), also in the help (F1), has the window's colours, text,
layout helpers, icons and empty states, and a checklist for a change. Its pictures are in
[`astrogui/ui/art`](astrogui/ui/art/README.md).

The first-run tour links each step to a heading of [the AstroProc window](README.md). When you rename a
heading there, change the tour's link in `astrogui/core/tour.py`; `tests/tour_check.py` fails on a link to
a heading that doesn't exist [[18](#ref-astrogui-tour-window)].

## Tests

One command runs every tool's tests, each with its own Python, from the `_tools` folder:

| System | Command |
|---|---|
| Windows | `run_all_tests.bat`, or `python run_all_tests.py --quick` |
| macOS and Linux | `./run_all_tests.sh`, or `python3 run_all_tests.py --quick` |

`--quick` skips the slow end-to-end runs. Setup installs pytest into every tool's `.venv` except astrogui's
(`Windows\setup.bat --no-tests` skips it); without pytest, the steps that need it are listed as "not run" and the
run fails. `run_all_tests.py --install-pytest` adds it to an older `.venv` [[19](#ref-repo-run_all_tests)].

**Qt without a screen:** the checks with real Qt run offscreen (`QT_QPA_PLATFORM=offscreen`). On Windows,
offscreen Qt has to be told where the fonts are (`tests/realfonts.py`, which `run_all_tests.py` uses for
every Qt check); without them it draws each character as a wide square, and layout checks fail
[[20](#ref-astrogui-realfonts)].

The main checks of the window, in `astrogui/tests` (each file says at its top what it covers; `run_all_tests.py`
lists and runs them all):

| Check | What it covers |
|---|---|
| `core_check.py [REAL_TOOLS_DIR]` | Discovery, `--help` parsing, command lines, runs with review, continue and failure, profiles, the queue. It uses a fake tool, plus the real tools' sources if given. |
| `ui_smoke.py` | The window logic, with a stand-in for PySide6 (`tests/qtstub`). |
| `window_check.py [TOOLS_DIR]` | The whole window with real Qt: every UI module imports, every tool shows on every tab, a run pauses for review and continues, Results opens. Run it before `build_exe.bat`: a wrong PySide6 import fails here, not in the program. |
| `planner_check.py [TOOLS_DIR]` | The Planner tab with real Qt and the real astroplan: what's up, the time slider, gear, planning a target, name suggestions, eclipses, *Save to library*, and the restart after a settings change. Needs PySide6 and astroplan's `.venv`; skips without them. |
| `gearinfo_check.py` | The Results tab's gear details, from records the tools' own gear tests wrote (`tests/gear_records`), plus odd and broken files. |
| `gear_check.py [TOOLS_DIR]` | The Gear tab with real Qt and the real astrocore: adding from the list and custom, setups, renaming, saving, matching, refusing a broken file. |
| `rename_check.py` | Renaming a camera or optic keeps the setups pointing at it. |
| `polish_check.py` | Every tab fits at the smallest window, rows of buttons wrap, the idle run panel is one line, the UI scale (kept, clamped, applied before Qt starts, offered in settings), and the restart after a change of it. |
| `tour_check.py [TOOLS_DIR]` | The first-run tour: when it is due, and every docs link's page and heading. Every step at the smallest window and with twice the text size, the keys, **Take the tour**, and **Try the sample** on a copy of the sample library. The sample run is skipped when deepskyproc can't run. |
| `log_check.py` | Showing a running job again keeps the log's lines; each warning is a bullet on a line of its own. |
| `grey_check.py` | What doesn't apply is greyed, with a reason on hover, on every tab; a tool that can't run leaves nothing of the last one; run actions are off while a run goes. |
| `wheel_check.py` | The wheel over an unfocused drop-down, number box or slider scrolls the page and leaves the value; a focused one takes it. |
| `columns_check.py` | Column widths: dragged, saved, restored, reset, and a damaged saved width ignored. |
| `history_check.py [TOOLS_DIR]` | The **Optics history** with the real astrocore: setups, a flagged change, too few nights, blank values, no CSV, and the dialog. The Qt part skips without PySide6. |
| `results_check.py` | The latest-runs list and its order, the run summary, the `Results` link (made, moved, a real folder left alone), and the Results tab. The Qt part skips without PySide6. |
| `doctor_check.py` | **Check setup** (`doctor.py`) on made-up tool folders, disks, files and service answers, with no internet; its command line and its window. |
| `bundle_check.py` | The **Bug report** zip: what goes in, that paths, user, computer and site details are gone from every file while ordinary numbers stay, long logs, missing files, and the two buttons. |
| `site_check.py [TOOLS_DIR]` | The Site tab with the real astrocore: typing a site in and saving it, bad values refused, revert, the question on closing, a tool run reading the saved site, a broken file. |
| `launcher_check.py` | The launcher script and menu entry left when the program can't be built. Standard library only. |
| `exe_check.py` | Setup building the program: what counts as a change, placing the result, a failed or missing build, where a built AstroProc looks for `_tools`, shortcuts, `--no-exe` and `--rebuild-exe`, what the astropy hook collects when PyInstaller is installed, and `--selftest` and `--selftest-restart` when PySide6 is installed. |
| `firstrun_check.py` | The first-run check with a fake tool: the set-up, the tour's screenshots, the sample from its last step, the kept logs, and failing on a warning not on the list or a tool that isn't ready. |
| `realsample_check.py` | Try the sample's real photos: the list, the download when it works and when it doesn't (no connection, a wrong checksum, a full disk, Cancel), the marks and the credit on the results, and the dialog. |
| `help_check.py` | The help's list of documents, where each is read from (the tools folder first, else the copy inside the program), and where a link goes. |
| `screenshots_check.py` | How the window looks: every tab, the settings dialog and the tour at three sizes, normal and night, against the pictures in `tests/screenshots`. `--accept` makes them again ([Pictures of the window](../../CONTRIBUTING.md#pictures-of-the-window)). |
| `audit_check.py`, `fit_check.py`, `framing_resize_check.py`, `look_check.py`, `release_check.py` | Smaller checks of the queue and review, the layout, the Planner's framing view, the look, and a downloaded release on a computer with no Python. |

## References

1. <a id="ref-astrogui-discovery-discover"></a>Code: [`astrogui/core/discovery.py, discover`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L516) and [`astrogui/core/discovery.py, probe`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L422). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
2. <a id="ref-repo-astro-pipeline-interface-2"></a>The tool interface: [`astro-pipeline-interface.md`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astro-pipeline-interface.md).
3. <a id="ref-astrogui-discovery-find_tool_folders"></a>Code: [`astrogui/core/discovery.py, find_tool_folders`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L294). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
4. <a id="ref-astrogui-discovery-resolve_launcher"></a>Code: [`astrogui/core/discovery.py, resolve_launcher`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L148) and [`astrogui/core/discovery.py, system_python`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L71). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
5. <a id="ref-astrogui-discovery-set_gear_file"></a>Code: [`astrogui/core/discovery.py, set_gear_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L365) and [`astrogui/core/discovery.py, set_site_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L375). Test: [`astrogui/tests/site_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/site_check.py).
6. <a id="ref-astrogui-discovery-fingerprint"></a>Code: [`astrogui/core/discovery.py, fingerprint`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L325) and [`astrogui/core/discovery.py, discover`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py#L516). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
7. <a id="ref-astrogui-runner-cancel"></a>Code: [`astrogui/core/runner.py, cancel`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/runner.py#L140).
8. <a id="ref-astrogui-helpparse"></a>Code: [`astrogui/core/helpparse.py, repeatable`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/helpparse.py#L170). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
9. <a id="ref-repo-setup_all-main"></a>Code: [`setup_all.py, main`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L467) and [`astrogui/build_exe.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/build_exe.py). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py).
10. <a id="ref-astrogui-build_exe-stamp"></a>Code: [`astrogui/build_exe.py, STAMP`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/build_exe.py#L42). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py).
11. <a id="ref-astrogui-launcher_check"></a>Test: [`astrogui/tests/launcher_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/launcher_check.py).
12. <a id="ref-astrogui-selftest"></a>Code: [`astrogui/selftest.py`](https://github.com/mayersjd/AstroProc/blob/6200d6f7ceaff6870733d9a3783f447007ba5072/_tools/astrogui/astrogui/selftest.py). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/6200d6f7ceaff6870733d9a3783f447007ba5072/_tools/astrogui/tests/exe_check.py).
13. <a id="ref-astrogui-start-detached"></a>Code: [`astrogui/ui/app.py, start_detached`](https://github.com/mayersjd/AstroProc/blob/6200d6f7ceaff6870733d9a3783f447007ba5072/_tools/astrogui/astrogui/ui/app.py#L106) and [`astrogui/core/releaseupdate.py, fresh_env`](https://github.com/mayersjd/AstroProc/blob/6200d6f7ceaff6870733d9a3783f447007ba5072/_tools/astrogui/astrogui/core/releaseupdate.py#L248). Test: [`astrogui/tests/polish_check.py`](https://github.com/mayersjd/AstroProc/blob/6200d6f7ceaff6870733d9a3783f447007ba5072/_tools/astrogui/tests/polish_check.py).
14. <a id="ref-astrogui-firstrun"></a>Code: [`astrogui/firstrun.py`](https://github.com/mayersjd/AstroProc/blob/ab43385aeb0ad926a00b6182c371af83a9342275/_tools/astrogui/astrogui/firstrun.py) and [the First run on Windows workflow](https://github.com/mayersjd/AstroProc/blob/ab43385aeb0ad926a00b6182c371af83a9342275/.github/workflows/first-run.yml). Test: [`astrogui/tests/firstrun_check.py`](https://github.com/mayersjd/AstroProc/blob/ab43385aeb0ad926a00b6182c371af83a9342275/_tools/astrogui/tests/firstrun_check.py).
15. <a id="ref-astrogui-hook-astropy"></a>Code: [`astrogui/hooks/hook-astropy.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/hooks/hook-astropy.py) and [`astrogui/astrogui.spec`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui.spec#L31). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py#L64-L89).
16. <a id="ref-astrogui-licences"></a>Code: [`astrogui/licences.py`](https://github.com/mayersjd/AstroProc/blob/825e40ac7260c0d3963013be14d0eb01625ee1fb/_tools/astrogui/licences.py#L197) and [`astrogui/build_exe.py`](https://github.com/mayersjd/AstroProc/blob/825e40ac7260c0d3963013be14d0eb01625ee1fb/_tools/astrogui/build_exe.py#L207). Test: [`astrogui/tests/licences_check.py`](https://github.com/mayersjd/AstroProc/blob/825e40ac7260c0d3963013be14d0eb01625ee1fb/_tools/astrogui/tests/licences_check.py).
17. <a id="ref-dev-licence_texts"></a>Code: [`dev/licence_texts.py`](https://github.com/mayersjd/AstroProc/blob/cfc36cfd1bc01bbb2901761ac555923becbc6686/_tools/dev/licence_texts.py). Test: [`dev/tests/test_licence_texts.py`](https://github.com/mayersjd/AstroProc/blob/cfc36cfd1bc01bbb2901761ac555923becbc6686/_tools/dev/tests/test_licence_texts.py).
18. <a id="ref-astrogui-tour-window"></a>Code: [`astrogui/core/tour.py, WINDOW`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/tour.py#L40). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/tour_check.py).
19. <a id="ref-repo-run_all_tests"></a>Code: [`run_all_tests.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/run_all_tests.py).
20. <a id="ref-astrogui-realfonts"></a>Code: [`astrogui/tests/realfonts.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/realfonts.py).
