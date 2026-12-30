# Installing AstroProc

There are two ways to get AstroProc:

- **The download**: a ready-made program for Windows, macOS (Apple silicon) or Linux. Most people want this.
- **The source**: the code from GitHub, set up by a one-click script. Use it on an Intel Mac, to follow
  the newest changes, or to change the code.

Both end with the same AstroProc folder, and both need an internet connection the first time. You
don't need Python: AstroProc downloads its own.

## Before you start

- **An internet connection** for the first start. Setup downloads [uv](https://docs.astral.sh/uv), a
  small program that installs Python, then Python 3.13 [[1](#ref-repo-setup_all)] and the libraries each tool needs.
- **A few minutes** for that first setup.
- **On Linux**, the system libraries AstroProc's window needs. On Debian and Ubuntu:

  ```
  sudo apt install libegl1 libxcb-cursor0 libxkbcommon-x11-0
  ```

  To build the program from the source, you also need `binutils` (`sudo apt install binutils`).
  The download needs glibc 2.35 or newer, the system library that every Linux program uses [[2](#ref-github-release-3)]. Ubuntu
  22.04, Debian 12, Fedora 36 and later have it [[3](#ref-glibc-mapping)]; `ldd --version` shows yours.
- **On macOS**, one step uses Terminal. You'll find it in **Applications → Utilities → Terminal**.

## The download

1. From the [latest release](https://github.com/mayersjd/AstroProc/releases/latest), download the file
   for your system:

   | System | File |
   |---|---|
   | Windows | `AstroProc-<version>-windows.zip` |
   | macOS (Apple silicon) | `AstroProc-<version>-macos.zip` |
   | Linux | `AstroProc-<version>-linux.tar.gz` |

2. Unpack it where you want your AstroProc folder. The file holds one folder, `AstroProc-<version>-<system>`,
   with `AstroProc.exe` (or `AstroProc.app`, or `AstroProc`) and `_tools` in it.
3. Start it: double-click `AstroProc.exe` on Windows (see [Windows](#windows) for the warnings on the first
   start), or `AstroProc.app` on macOS (do the [macOS step](#macos) first). On Linux, run `./AstroProc` in the
   folder.
4. AstroProc offers to set up all the tools. Choose **Set up now**. It gives each tool its own Python environment: a
   private copy of Python and the libraries that tool needs, in a `.venv` folder inside the tool's
   folder. Its log shows the progress. It also makes a desktop shortcut on Windows, or an application menu
   entry on Linux.

**When it has worked**, the list on the left shows every tool without a warning icon, and the status
line under it says that all the tools are ready.

### Windows

**Unpacking:** right-click the file and choose **Extract All...**. Windows suggests a folder named after the
file, so you get a folder inside a folder of the same name, `AstroProc-<version>-windows\AstroProc-<version>-windows`.
That works: `AstroProc.exe` is in the inner one. To have only one, delete the last
`\AstroProc-<version>-windows` from the path that **Extract All** suggests before you click **Extract**.

**The first start:** the program isn't signed, so Windows warns about it. Which warning you get depends on
your settings, and you may get both, one after the other:

- "Windows protected your PC": click **More info**, then **Run anyway**.
- "Open File - Security Warning", which says "The publisher could not be verified": click **Run**.

### macOS

macOS marks a downloaded app, and refuses to open an unsigned one ("can't be opened"). It may also
run it from a hidden copy that can't find the tools beside it. Remove the mark once, before the first
start:

1. Open Terminal.
2. Type `xattr -dr com.apple.quarantine ` (with a space at the end), then drag the unpacked AstroProc
   folder into the Terminal window, so that its path is typed for you. The line then reads, for
   example, `xattr -dr com.apple.quarantine ~/Downloads/AstroProc-<version>-macos`.
3. Press Return, then double-click `AstroProc.app`.

The download is built for Apple silicon (M1 and later) [[4](#ref-github-release-4)]. On an Intel Mac, use [the source](#the-source).

### Updating the download

From 1.7.0 on, AstroProc updates itself: **Help ▸ Update AstroProc…** downloads the new release, checks it, puts it in
place and starts it [[5](#ref-astrogui-releaseupdate)]. Your gear, sites, settings, photos and results stay where they are, and the
version from before is kept, so that you can go back from the same window.

By hand, or from an older version: download the new release and unpack it beside the old folder. Copy these from the old
`_tools` folder to the new one, if you have them: `astro_gear.json` (your gear), `astro_site.json` (your
sites), `astro_presets.json` (your finish presets), and any `<tool>/<tool>_settings.json` you made.
Your photos, your results and AstroProc's own settings are kept elsewhere, so they stay as they are. Close AstroProc first: it reads the tools again when it starts.

## The source

1. Get the code, in the folder where you want AstroProc:

   ```
   git clone https://github.com/mayersjd/AstroProc.git
   ```

   Without Git, use **Code → Download ZIP** on the GitHub page and unpack it. On Windows, **Extract
   all** makes a folder `AstroProc-main` with another `AstroProc-main` inside it: the inner one is the
   AstroProc folder, the one that holds the `Windows` folder.

2. Run the one-click setup in that folder:

   | System | What to do |
   |---|---|
   | Windows | Open the `Windows` folder and double-click `setup.bat`. Windows hides file extensions unless you turn them on, so it shows as **setup**: pick the one whose type is *Windows Batch File* |
   | macOS | Open the `macOS` folder and double-click `setup.command` |
   | Linux | Run `./Linux/setup.sh` in a terminal |

   Each system's setup is in a folder of its own, and works from the AstroProc folder above it, wherever you
   start it from.

   It installs uv if you don't have it, downloads Python 3.13, gives every tool its own Python
   environment (a `.venv` folder), builds the AstroProc program, and starts AstroProc. uv's installer comes from `astral.sh`;
   if you'd rather install uv yourself first, the setup uses the one you have. It prints one line for
   each tool as it goes (`[3/8] deepskyproc`, then `ready`), and one before it builds the program
   [[6](#ref-repo-setup-console)]. Add `--verbose` to see every command in full.

**When it has worked**, the setup ends by starting AstroProc, and the top of the AstroProc folder has
the program: `AstroProc.exe` on Windows, `AstroProc.app` on macOS, or `AstroProc` on Linux. There is
also a shortcut: **AstroProc** on the Windows desktop, or an entry in the Linux application menu. Use
them to start AstroProc from then on. If the desktop already had an **AstroProc** shortcut that
started another copy of AstroProc, setup replaces it and says which copy it started
[[7](#ref-repo-setup-shortcut)].

The first build of the program takes a few minutes, and downloads [PyInstaller](https://pyinstaller.org).
Each system builds its own program, because PyInstaller can only build for the system it runs on [[8](#ref-pyinstaller)]. If the build
can't be done (no internet, or `binutils` missing on Linux), setup says why and leaves a small
launcher script instead (`AstroProc.bat`, `AstroProc.command` or `AstroProc.sh`), so AstroProc still
starts [[9](#ref-repo-setup_all-2)].

### Updating the source

From 1.7.0 on, **Help ▸ Update AstroProc…** does this for a git clone that is on `main` and has nothing edited
[[10](#ref-astrogui-updating)]. When it can't, it says why.

By hand: close AstroProc (it reads the tools again when it starts), get the new code, then run the setup again:

```
git pull
```

Then run the one-click setup again: `setup.bat` in the `Windows` folder, `setup.command` in the `macOS` folder,
or `./Linux/setup.sh`. Tools that are already set up
only get the libraries that the new code needs, and one whose Python is older than 3.11 is set up again with a newer one
[[11](#ref-repo-setup_all-old_python)]. The program is built again only if the AstroProc window itself changed [[12](#ref-repo-setup_all-3)]. Run the setup
again too if you move the AstroProc folder, so that the shortcut points to the new place.

Before AstroProc 1.6.0 the setup scripts sat at the top of the AstroProc folder. The first time you update past
that, run the setup from its new folder once: it builds the program again, and the new program finds the setup
for **Set up all tools** and **Set up environment…**.

If `git pull` stops with *Your local changes to the following files would be overwritten*, and names a
`<tool>_settings.json` you edited, move your copy aside, pull, then put it back. Git ignores that name,
so the copy stays yours. For example, for astroplan:

| System | Commands |
|---|---|
| Windows | `move _tools\astroplan\astroplan_settings.json astroplan_settings.mine.json`, then `git pull`, then `move astroplan_settings.mine.json _tools\astroplan\astroplan_settings.json` |
| macOS and Linux | `mv _tools/astroplan/astroplan_settings.json astroplan_settings.mine.json`, then `git pull`, then `mv astroplan_settings.mine.json _tools/astroplan/astroplan_settings.json` |

### Setup options

The three setup scripts all run `_tools/setup_all.py`, and pass it these options [[13](#ref-repo-setup_all-4)]:

| Option | What it does |
|---|---|
| `--only cometproc,astrogui` | Sets up only these tools (folder names, separated by commas) |
| `--rebuild` | Deletes each chosen tool's `.venv` and makes it again |
| `--python 3.12` | Uses this Python version instead of 3.13 |
| `--no-launch` | Doesn't start AstroProc at the end |
| `--no-shortcut` | Doesn't make the desktop shortcut or menu entry |
| `--no-exe` | Doesn't build the program; leaves the launcher script instead |
| `--rebuild-exe` | Builds the program again, even if the window hasn't changed |
| `--keep-exe` | Keeps the program that is already there, such as a download's |
| `--no-tests` | Doesn't install pytest, which only the tests need |
| `--after PID` | Waits until the program with this process number has ended. AstroProc's own update uses it |
| `--verbose` | Shows every command in full, and all of PyInstaller's messages |

For example, to move every tool to Python 3.12:

| System | Command |
|---|---|
| Windows | `Windows\setup.bat --rebuild --python 3.12` |
| macOS | `./macOS/setup.command --rebuild --python 3.12` |
| Linux | `./Linux/setup.sh --rebuild --python 3.12` |

### Setting up one tool by hand

AstroProc can set up one tool: pick it on the left, then press **Set up environment…** on the **Run**
tab. To do it yourself, you need Python 3.11 or newer [[14](#ref-astrogui-pyproject)]. In the tool's folder (for example
`_tools/planetproc`):

| System | Commands |
|---|---|
| Windows | `py -3.13 -m venv .venv`, then `.venv\Scripts\python.exe -m pip install -r requirements.lock` |
| macOS and Linux | `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r requirements.lock` |

`requirements.lock` holds the versions setup installs, so your `.venv` matches everyone else's. A tool of
your own without one installs from `requirements.txt` instead.

## What is in the AstroProc folder

```
AstroProc/                 the folder you unpacked or cloned (any name works)
  _tools/                  the tools, one folder each, and their guides
    astro_gear.json        your gear, saved from the Gear tab (made when you first save)
    astro_site.json        your sites, saved from the Site tab (made when you first save)
    astro_presets.json     your finish presets, for deep-sky pictures (made when you first save one)
    <tool>/<tool>_settings.json   your own settings for one tool, if you copy one from <tool>_settings.example.json
    doctor.bat, doctor.sh  the setup check (the same as Check setup in AstroProc)
    setup_uv.sh            the part of the setup that macOS and Linux share
    uninstall_all.py       the uninstaller, which the uninstall scripts start
  AstroProc.exe            the program (AstroProc.app on macOS, AstroProc on Linux)
  Results                  a link to your photo library's _processed folder
  Windows/setup.bat        the one-click setup for Windows (a download carries only its own system's folder)
  Windows/uninstall.bat    the uninstaller for Windows
  macOS/setup.command      the one-click setup for macOS, and uninstall.command beside it
  Linux/setup.sh           the one-click setup for Linux, and uninstall.sh beside it
```

Your photos don't go in this folder. You choose your photo library in AstroProc (**File ▸
AstroProc settings…**), and it can be on any drive. The results go into a `_processed` folder inside your photo
library. The `Results` link opens it from here: AstroProc makes the link after your first run, and
moves it when you choose another library. It never replaces a real folder that you named `Results` [[15](#ref-astrogui-resultslink)]. The tools don't look for
photos through it [[16](#ref-astrocore-folders)].

With the source, `git pull` changes only the code: your photos, results, the program, your gear and site
files, and any `<tool>_settings.json` are ignored by Git.

## Uninstalling AstroProc

**Close AstroProc first,** then run the uninstaller for your system:

| System | What to do |
|---|---|
| Windows | Open the `Windows` folder and double-click `uninstall.bat` |
| macOS | Open the `macOS` folder and double-click `uninstall.command` |
| Linux | Run `./Linux/uninstall.sh` in a terminal |

It lists what it will remove, with sizes, and asks once; type `yes` to go on. It removes only what is
AstroProc's, by name: the tools and their Python environments, the program, the setup folders' own scripts, the
`Results` link (as a link, first, never followed), the source's files, AstroProc's settings and logs, and the
shortcut or menu entry when it starts this copy. The AstroProc folder itself goes only when nothing else is left
in it.

It never touches your photos, your results (`_processed`), the photo library chosen in AstroProc, or anything
of yours in the AstroProc folder. Your gear, site and preset files, and the tools' own settings files, stay in
`_tools` unless you add `--my-files`. `--dry-run` only lists what would go. AstroProc's settings stay when they
belong to another copy of AstroProc, and a clone's changes that aren't committed are named before anything goes.
uv and the Python it downloaded stay too, since other programs may use them; the list says how to remove them.

### Uninstalling by hand

Without the uninstaller, or if it can't run, delete AstroProc's files yourself. Your photo library isn't
touched, and neither are your results, which are in the library's `_processed` folder.

1. **Close AstroProc.**
2. **Keep what you may want again.** Copy these out of the `_tools` folder, if you have them:
   `astro_gear.json`, `astro_site.json`, `astro_presets.json`, and any `<tool>/<tool>_settings.json` you made.
3. **Remove the `Results` link.** It leads to your results, so remove it on its own, before the folder. Open a
   terminal in the AstroProc folder. (On Windows, open the folder in File Explorer, click the address bar, type
   `cmd` and press Enter.) Skip this step if there is no `Results`.

   | System | Command |
   |---|---|
   | Windows | `rmdir Results` |
   | macOS and Linux | `rm Results` |

   Type the command as it is, with nothing added. It removes a link and refuses a folder with files in it.
4. **Delete the AstroProc folder.** First look for photos or other files of your own in it, and move them out.
   If your photo library is the AstroProc folder itself, or a folder inside it, delete only what is listed in
   [What is in the AstroProc folder](#what-is-in-the-astroproc-folder).
5. **Delete AstroProc's own settings and logs:**

   | System | Folder |
   |---|---|
   | Windows | `%APPDATA%\AstroProc` (paste it into File Explorer's address bar) |
   | macOS and Linux | `~/.config/AstroProc` |

   If there is an `AstroGUI` folder beside it, it is from an early version, and can go too
   [[17](#ref-repo-uninstall-places)].
6. **Delete the shortcut:** **AstroProc** on the Windows desktop. On Linux, the menu entry and its icons:

   ```
   rm ~/.local/share/applications/astroproc.desktop
   rm ~/.local/share/icons/hicolor/*/apps/astroproc.*
   ```

**If you also want to remove uv,** the program that setup used to install Python: other programs may use it, so
keep it if you aren't sure. [uv's own page](https://docs.astral.sh/uv/getting-started/installation/#uninstallation)
has the steps for each system. They also remove the Python versions it downloaded and its cache.

**If you also want to delete your results,** delete the `_processed` folder in your photo library. That can't be
undone from AstroProc. Your photos are outside that folder.

ASTAP, GraXpert and other programs that you installed yourself have their own uninstallers.

## If something goes wrong

Choose **Tools ▸ Check setup** in AstroProc. Without the window, run `_tools\doctor.bat` on Windows or
`./_tools/doctor.sh` on macOS and Linux. It checks each tool's environment, ASTAP (the optional
plate solver), the free disk space, your gear and site files and the online services, and says how
to fix each problem it finds.

[Troubleshooting](TROUBLESHOOTING.md) explains the most common messages. The [user guide](USER-GUIDE.md)
shows a first run on the sample library and on your own photos.

## References

1. <a id="ref-repo-setup_all"></a>Setup's default Python: [`_tools/setup_all.py`, `--python`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L413).
2. <a id="ref-github-release-3"></a>The Linux download is built on Ubuntu 22.04: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/.github/workflows/release.yml#L42). Ubuntu 22.04's glibc is 2.35: Ubuntu, [libc6 in jammy (22.04)](https://packages.ubuntu.com/jammy/libc6).
3. <a id="ref-glibc-mapping"></a>Debian 12 has glibc 2.36 and Fedora 36 has 2.35: the GNU C Library, [*Release process*, distribution branch mapping](https://sourceware.org/glibc/wiki/Release).
4. <a id="ref-github-release-4"></a>The macOS download is built on GitHub's `macos-latest` runner: [`.github/workflows/release.yml`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/.github/workflows/release.yml#L38), which is arm64 (Apple M1): GitHub, [*Supported runners and hardware resources*](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
5. <a id="ref-astrogui-releaseupdate"></a>Code: [`astrogui/core/releaseupdate.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/astrogui/astrogui/core/releaseupdate.py). Tests: [`astrogui/tests/releaseupdate_check.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/astrogui/tests/releaseupdate_check.py), which cuts an update short after each of its steps, and [`dev/try_update.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/dev/try_update.py), with the real programs on each system.
6. <a id="ref-repo-setup-console"></a>Setup's console: uv copies files, code [`_tools/setup_all.py`, `quiet_uv`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L92); commands echoed only with `--verbose`, [`run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L86); PyInstaller's warnings only, [`astrogui/build_exe.py`, `build`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/build_exe.py#L175). Test, [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py#L384-L397).
7. <a id="ref-repo-setup-shortcut"></a>The desktop shortcut that started another copy: code, [`_tools/setup_all.py`, `shortcut_note`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L322); test, [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py#L119).
8. <a id="ref-pyinstaller"></a>PyInstaller is not a cross-compiler: to make a Windows program it must run on Windows, and so on. PyInstaller, [project page](https://pypi.org/project/pyinstaller/).
9. <a id="ref-repo-setup_all-2"></a>The launcher script: code, [`_tools/setup_all.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L27); test, [`astrogui/tests/launcher_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/launcher_check.py#L2).
10. <a id="ref-astrogui-updating"></a>Code: [`astrogui/core/updating.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/astrogui/core/updating.py) and [`ui/update_dialog.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/astrogui/ui/update_dialog.py). Tests: [`astrogui/tests/updating_check.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/tests/updating_check.py) and [`updatedialog_check.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/tests/updatedialog_check.py).
11. <a id="ref-repo-setup_all-old_python"></a>Code: [`_tools/setup_all.py`, `setup_tool`](https://github.com/mayersjd/AstroProc/blob/75061b43244131c7aec9aaf7404a1809bdda4885/_tools/setup_all.py#L109). Test: [`dev/tests/test_packaging.py`, `test_setup_makes_an_environment_with_too_old_a_python_again`](https://github.com/mayersjd/AstroProc/blob/75061b43244131c7aec9aaf7404a1809bdda4885/_tools/dev/tests/test_packaging.py#L58).
12. <a id="ref-repo-setup_all-3"></a>Ready tools are skipped: [`_tools/setup_all.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L30). The program is rebuilt when the window's source hash changes: code, [`astrogui/build_exe.py`, `source_hash`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/build_exe.py#L102); test, [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/exe_check.py#L133).
13. <a id="ref-repo-setup_all-4"></a>[`_tools/setup_all.py`, the options](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/setup_all.py#L399-L413).
14. <a id="ref-astrogui-pyproject"></a>[`astrogui/pyproject.toml`, `requires-python`](https://github.com/mayersjd/AstroProc/blob/75061b43244131c7aec9aaf7404a1809bdda4885/_tools/astrogui/pyproject.toml#L12); each tool's `pyproject.toml` says the same. Test: [`dev/tests/test_packaging.py`, `test_the_oldest_python_is_the_same_everywhere`](https://github.com/mayersjd/AstroProc/blob/75061b43244131c7aec9aaf7404a1809bdda4885/_tools/dev/tests/test_packaging.py#L39).
15. <a id="ref-astrogui-resultslink"></a>Code, [`astrogui/core/resultslink.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/resultslink.py#L8); test, [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/results_check.py#L159-L160).
16. <a id="ref-astrocore-folders"></a>Code: [`astrocore/folders.py`, `is_results_link`](https://github.com/mayersjd/AstroProc/blob/93274937e10114d7875edb1fd00d05a5fd61000f/_tools/astrocore/astrocore/folders.py#L30). Tests: [`astrocore/tests/test_folders.py`](https://github.com/mayersjd/AstroProc/blob/93274937e10114d7875edb1fd00d05a5fd61000f/_tools/astrocore/tests/test_folders.py#L60).
17. <a id="ref-repo-uninstall-places"></a>Where AstroProc keeps things outside its folder: its settings, [`astrogui/core/paths.py`, `_data_base` and `_old_data_base`](https://github.com/mayersjd/AstroProc/blob/56fcfcca657ceae497817c1aafc33df69bc027f5/_tools/astrogui/astrogui/core/paths.py#L24); the shortcut and the menu entry, [`_tools/setup_all.py`, `make_windows_shortcut`](https://github.com/mayersjd/AstroProc/blob/56fcfcca657ceae497817c1aafc33df69bc027f5/_tools/setup_all.py#L294) and [`make_linux_menu_entry`](https://github.com/mayersjd/AstroProc/blob/56fcfcca657ceae497817c1aafc33df69bc027f5/_tools/setup_all.py#L280).
