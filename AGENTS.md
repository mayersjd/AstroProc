# AGENTS.md: notes for AI coding assistants

This file is for any AI assistant (or person) working in this repository. It sums up the rules a change
has to follow and the traps that are easy to fall into. The full rules are in
[`CONTRIBUTING.md`](CONTRIBUTING.md). Where the two differ, CONTRIBUTING wins, and this file should be fixed.

## What this is

AstroProc is a suite of hands-off processing tools for astrophotography, plus one window (AstroProc)
that drives them. Each tool finds its own frames in a photo library, grades, calibrates, stacks and
finishes them, and writes the results into a `_processed` folder inside that library. MIT licence;
Python 3.11 and newer; Windows, macOS and Linux.

Everything is under `_tools/`, one folder per tool, each a Python package with its own `.venv`,
`requirements.txt`, `pyproject.toml`, `README.md`, `CHANGELOG.md` and `tests/`:

| Folder | What it is |
|---|---|
| `astrocore` | Code the tools share (calibration, stacking, gear and site files, events, plate solving, ephemerides). No command of its own. |
| `astrogui` | The AstroProc window (PySide6). It runs the tools as separate processes and knows them only through the interface. |
| `deepskyproc`, `cometproc`, `planetproc`, `eclipseproc`, `solarproc`, `lunarproc` | The processing tools |
| `astroplan` | The planner (what to shoot, when, with which gear) |
| `dev` | Maintainer scripts: `refs.py` (numbers each page's citations from the reference library), `compare_runs.py` (byte-for-byte comparisons, or within a tolerance, whose rules are in `tolerance.py`), `own_results.py` (numbers from your own photos' results, before and after a change; they stay on your computer), `idle_settings.py` (settings that need another one do nothing without it, on the sample library), `benchmark.py` (each step's time at two versions, or on the processor and the graphics card, on this computer), `pass2_rows.py` (how many rows the outlier test takes at a time), `check_links.py` (the docs' links to other websites: gone, moved or unchecked; weekly in CI), `release_notes.py`, `release_files.py` (the list of a download's own files, for its update), `try_update.py` (a release's file tried as an update, with the real programs), `roadmap_guard.py` (CI: no closed issue left on the roadmap), `bump.py` (versions from changelog fragments, and the suite's at a release), `synthetic_night.py` (deep-sky test nights for any gear, with known answers), `docs_audit.py` (the docs checks, which CI runs), `documented_commands.py` (every command that the docs give, run as written), `lost_passages.py` (lines that a merge took out of a doc), `small_faults.py` (small faults in a module that its tests don't notice), `affected.py` (CI: which suites a branch lower in a stack runs), `core_minimums.py` (CI: each tool's oldest accepted astrocore has what the tool uses), `audit_measure.py` (the release audit's measurements), `settings_tables.py` (each README's settings and options tables, from the code), `locks.py` (each tool's lock file), `licence_texts.py` (licence texts for the program's list of what is inside it), `make_moon_limb.py` (the Moon data), `make_land_map.py` (astroplan's map and cities), `make_star_names.py` (the named stars), `make_srgb_icc.py` (the pictures' colour profile), `read_filter_charts.py` and `camera_curves.py` (the light curves astrocore ships) and `star_spectra.py` (its typical star spectra), `sample_stars.py` (the real stars in the sample nebula and comet), `real_samples.py` (makes a set of real sample photos from originals, and checks that nothing personal is in it), `borrowed.py` (packages that a few tests take from the window's `.venv`) |
| `docs` | `INSTALL.md`, `USER-GUIDE.md`, `LIBRARY.md`, `TROUBLESHOOTING.md`, `GLOSSARY.md`, `UI-STYLE-GUIDE.md`, `SYNTHETIC-NIGHT.md`, `RELEASE-AUDIT.md` and `DOCS-AUDIT.md`; `build_site.py`, which builds the docs site |
| `sample_data` | A small synthetic photo library and the scripts that rebuild it, and the list of the published sets of real sample photos (`real_samples.json`) |

Other key files:
- `_tools/VERSION`: the suite's version, which AstroProc's title bar and the release tags show. `_tools/CHANGELOG.md` says what each release brings; only a release's pull request writes in it.
- `_tools/astro-pipeline-interface.md`: the contract every tool follows (commands, `info`, `--json` events, exit codes, review points, output layout, the shared gear and site files).
- `_tools/ROADMAP.md`: what is planned and why. GitHub issues hold the state. Every pull request keeps it true (*Keeping the roadmap current*, below).
- `Windows/setup.bat`, `macOS/setup.command` and `Linux/setup.sh`: the one-click setup, which builds every tool's `.venv`.
  The macOS and Linux ones run `_tools/setup_uv.sh`, the part they share. Each download carries only its own folder.
- `zensical.toml` (top level): the docs site, built from the repository's Markdown files by `_tools/docs/build_site.py` (CONTRIBUTING, *The docs site*).

## Rules for any change

1. **Read the interface before changing a tool's commands, events or outputs.** AstroProc and scripts depend on them. Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.
2. **Input files are never modified.** A run writes only under `_processed` (or `--out`). Earlier results are never overwritten: every run writes a new folder stamped with its time and version.
3. **Code that more than one tool needs goes in `astrocore`.** A tool keeps only what is its own. When a tool starts to need a newer astrocore, raise its minimum in four places: its `astrocore.require(...)` call (in its `__init__.py`; eclipseproc has a second one, in `gearcheck.py`), the comment in its `requirements.txt`, its `pyproject.toml`, and the `requires` text in its `info` (`tool_info()`). An astrocore change of the same branch or stack has no number yet: then leave the minimum, and after `dev/bump.py` set it with `python _tools/dev/core_minimums.py --raise`. That script, which CI runs, finds a missing module, function or argument; a setting's new choice or a changed result you have to think of yourself.
4. **Add a changelog fragment for every tool whose code you change; don't edit its version or `CHANGELOG.md`.**
   - The fragment is `_tools/<tool>/changes/<issue>.<level>.md`, with `<level>` `patch`, `minor` or `major` (CONTRIBUTING, *Version numbers*), and the changelog entry as its text: what a user will notice.
   - `major` is for a break in what people and scripts rely on: commands, settings files, `--json` events, the JSON and CSV files a run writes, the output layout, the gear and site files, or opening earlier runs. Additions, and settings retired with a warning, aren't breaks (CONTRIBUTING, *What counts as a break*).
   - The text has `**Results change:**` (which pictures or numbers, and the stage to run again from) or `Results are unchanged.`, except in astrogui's. A `major` one has `**Breaking change:**` (what stops working, and what to do), at 0.x too (CONTRIBUTING, *Labels*).
   - The maintainer runs `_tools/dev/bump.py` just before merging, which sets the versions and writes the CHANGELOGs; CI (`bump.py --verify`) fails a code change without a fragment.
   - The suite's own version is in `_tools/VERSION`, apart from every tool's (astrogui's included). Only a release's pull request sets it (`dev/bump.py --release`); `bump.py` adds the `+dev` after one. Don't edit it.
   - Update the tool's README too, and `_tools/ROADMAP.md` in the same pull request if a planned item is done or changed (*Keeping the roadmap current*, below).
   - The Markdown files are also the docs site: keep links relative, as on GitHub, and give a new page a line in the `nav` of `zensical.toml` (`dev/tests/test_docs_site.py` checks).
   - Citations of code the pull request adds are pinned to the branch's code commit. After each squash merge, re-pin them to `main` (`dev/refs.py --repin <commit> --key <keys>`). In a series, do it in the next pull request; after the last one, in a docs-only pull request (CONTRIBUTING, *Citations*). A stack merged with merge commits keeps its pins: nothing to move.
   - Docs follow CONTRIBUTING, *Writing docs*: no version history or capture history in guides, test claims as the test checks them, terms defined, commands for every system, plain sentences, and a citation for each claim of science or number, by key from the reference library in `_tools/docs/references/` (`[@fried1978]`; AstroProc's own claims cite the test and the code, pinned to a commit). `python _tools/dev/refs.py` numbers them and writes each page's `## References`; never number citations or edit that list by hand (CONTRIBUTING, *Citations*). A tool's methods page, `<tool>/HOW-IT-WORKS.md`, also gives each method's reason: the problem it solves, why this method, and the main alternatives, cited; a reason from AstroProc's results cites a test or synthetic run, never anyone's captures. `python _tools/dev/docs_audit.py` checks what a script can; don't add problems to its output.
5. **Say when results change.** A refactor must leave every output identical, and `_tools/dev/compare_runs.py` proves it (see below). A change that alters results is labelled `**Results change:**` in its changelog fragment, with the reason, whatever its level.
6. **New behaviour needs a test, on synthetic data with a known answer.**
   - For a deep-sky night from gear nobody on the project owns, `_tools/dev/synthetic_night.py` writes one with its answers (`_tools/docs/SYNTHETIC-NIGHT.md`).
   - Register a new test file in `SUITES` in `_tools/run_all_tests.py`, unless its tool runs pytest on its whole `tests/` folder. The runner fails when a test file is in no step.
   - A check that can't run part of itself here prints a line starting `SKIP:` with the reason.
   - What is meant for another system gives a reason starting `platform:` (pytest's skip, or `SKIP: platform: ...`), so it doesn't count.
   - A test of astrocore or dev that needs PySide6 or astropy gets it with `borrowed.need(...)` (`_tools/dev/borrowed.py`).
7. **Changes to the AstroProc window follow `_tools/docs/UI-STYLE-GUIDE.md`:** its colours (from `ui/common.py` only), helpers, icons, wording and checklist.
8. **One change per pull request,** linked to its issue ("Closes #n"). Bugs found along the way get an issue of their own, and are fixed in the same pull request only when it's about them.
9. **Credit outside data, pictures, code, libraries or methods in `DATA-CREDITS.md`,** after checking their licence at the source. What is shipped can't forbid commercial use or changes (CONTRIBUTING, *Credits for data*).

## Keeping the roadmap current

`_tools/ROADMAP.md` goes stale when a pull request finishes an item and leaves its line behind. So the pull
request that changes what is planned also changes the roadmap, never a later one.

- **Before you open a pull request,** look for its lines: `git grep -n "#123" -- _tools/ROADMAP.md` with the
  number of each issue it closes or works on, then read the tool's section, *Where to start* and the
  *Ideas pool* for the same subject. Many ideas have no issue number, and some are listed twice.
- **Item finished:** take its line out, also from *Where to start*. The changelog says that it is done, so never
  write "done" on the roadmap. Something small left over goes under the section's *Later*.
- **Item partly finished:** rewrite the line to say what works now and what is left. Check that against the code,
  not against the old line.
- **Idea agreed:** open its issue, put the number on the line and take the status word (*idea*, *ask*) off. An
  agreed item with no line gets one.
- **Idea turned down:** move it to *Not planned* with the reason.
- **Bugs don't go on the roadmap.** They are issues only.
- **In a stack,** each pull request takes out the lines of what it finishes itself.
- **The choices are the maintainer's.** Don't mark an idea as agreed, turn one down or reorder *Where to start*
  unless the maintainer decided it. Suggest it in the pull request instead.
- **In the pull request's description,** name the roadmap lines you changed, or say that none needed it.
- **CI checks the part a script can** (the *Roadmap* workflow, `_tools/dev/roadmap_guard.py`): a pull request
  that says it closes an issue (`Closes #n`) fails while the roadmap still names that issue. A line that names
  it only as background stays with `Roadmap: keeps #n` in the description. Ideas without a number are yours to
  find.
- **If you find a stale line about something else,** say so in the pull request. Fix it there only when that pull
  request is about docs.

## Privacy: nothing personal in the repository

This is a public repository, and astrophotography data carries locations.

- **No real observing sites, coordinates or place names** of any contributor, in code, tests, comments, docs, sample files or commit messages.
  - Examples and tests use public places: the Royal Observatory, Greenwich; New York City; Dallas; well-known observatories.
- **No personal paths or user names.**
  - Example paths use a neutral `D:\Astrophotography` (or `/data/astro`).
  - The test example of a home folder is an invented user (`C:\Users\Jane Doe`).
- **Never commit `_tools/astro_gear.json`, `_tools/astro_site.json`, photos, raw files, `_processed` results, logs or `.venv` folders.** The `.gitignore` covers them; don't force them in. Tests use `sample_data/sample_gear.json` and `sample_data/sample_site.json`.
  - One exception, outside the repository: the real sample photos (#1540) are release files, made and checked by `dev/real_samples.py` and published by the maintainer only (CONTRIBUTING, *What stays out of the repository*). Its recipes stay out too.
- **No capture history,** for example "this was found on my M 42 night". Describe behaviour, not anyone's sessions.
- **Strip metadata from sample or test files:** GPS in EXIF or FITS headers, observer and telescope fields, and PNG text chunks. Generated sample files must carry only invented or public values.
- **No email addresses, tokens or keys,** apart from the GitHub noreply address in a `Co-authored-by:` line. Security reports go through GitHub's private reporting (`SECURITY.md`).

## Setting up and running the checks

```
./Linux/setup.sh --no-launch --no-shortcut   # or Windows\setup.bat / macOS/setup.command: builds every tool's .venv
cd _tools
python run_all_tests.py --quick           # a few minutes; --only astrocore,planetproc for some tools
python run_all_tests.py                   # everything, including the slow end-to-end runs
ruff check .                              # lint (rules in ruff.toml)
```

- **Each tool runs from its own `.venv`.** `pytest` from `_tools/` also works in one Python that has every tool's requirements installed (that is how CI runs).
- **CI on every push, and on pull requests from forks:** `lint`, the quick suite on Python 3.13, and a short set on 3.11 (every file compiled, astrocore's and dev's tests). A branch with another pull request stacked on it runs only the suites that its changes touch (`dev/affected.py`); the top of the stack runs all. A pull request merges only when these pass. The whole quick suite runs on 3.11 and 3.14 on pushes to `main`, on Sundays and by hand; Windows runs on Sundays and by hand. Tests marked `thorough` (slow, and backed up by a quicker one) run on `main`, on Sundays and by hand only. The runner runs its steps side by side, and pytest's tests within a step too, so a test or check script can't depend on another one or on a fixed path they share (`--jobs 1`: one step at a time).
- **The docs site:** `python _tools/docs/build_site.py` (after `pip install -r _tools/docs/requirements-docs.txt`) runs the strict build that the *Docs* workflow runs when Markdown changes; it fails on a link to a missing file or heading.
- **The AstroProc window's checks** use real Qt. Without a display, set `QT_QPA_PLATFORM=offscreen`.
- **The tools run with no network,** but some steps use online services and degrade gracefully:
  - JPL Horizons for comet and asteroid positions;
  - VizieR, or ESA's or GAVO's archive, for Gaia's stars (photometric colour);
  - SkyView and hips2fits for the planner's sky images.

  A test never asks them: `run_all_tests.py` sends every web request to a dead address. Bring a stand-in for the answer.

## Proving that a refactor changes nothing

```
cd _tools
python dev/compare_runs.py samples --a main          # main against your working tree, on the sample library
python dev/compare_runs.py cli --a main              # every tool's --help and info
python dev/compare_runs.py zips                      # the sample library in folders against the same one in zip files
python dev/compare_runs.py check --a main <tool>/tests/<check>.py   # a check script that takes --keep DIR
```

- **How it works:** it runs both versions with one worker in temporary git worktrees and compares pictures pixel for pixel, plus JSON, CSV, text and events, after taking out run times, run stamps, paths and versions.
- **Put the command and its summary lines in the pull request.**
- **Don't switch branches in the working tree while it runs.**
- **`--tolerance` is not for refactors.** It asks whether a difference is small enough, for the same calculation done
  another way (a graphics card), and says so in its output. A refactor must pass without it.
- **Results that change on purpose:** the synthetic tests come first. `python dev/own_results.py` compares numbers
  measured on someone's own photos before and after; only what its `compare` prints without `--names` may go in a
  pull request.
- **A change for speed, or one that may cost it (a new dependency, another way of reading files):** time it with
  `python dev/benchmark.py --a main` (add `--only deep-sky` or `--only planet`) and put its table in the pull
  request. It flags a step slower by more than the runs' own spread. It reports; it isn't a CI check.
- **A deep-sky or comet stack is the same for any number of workers:** its frames are split by how many there are
  (`astrocore.stack.split_frames`), never by the workers. Keep it so: the default number of workers depends on the
  computer and its free memory.

## Traps

- **Python 3.11 compatibility:** an f-string can't contain quotes of the same kind as its own, or a backslash
  between its braces, before Python 3.12. CI's 3.11 job catches both, and so does `ruff check`.
- **Rebuilding the sample library:** `sample_data/make_sample_data.py` rebuilds it with fixed seeds.
  - It isn't committed (#336): `run_samples.py`, `compare_runs.py samples` and the window's sample run make
    what they use on first use. Raise `RECIPE` in it whenever a generator changes what it draws.
  - Don't byte-compare a rebuilt library in a test.
  - The sample DSLR frames are lossless-JPEG DNGs written by `dng.py`.
- **A missing requirement can pass CI.** CI installs every tool's requirements into one environment, so a requirement missing from one tool's `requirements.txt` only fails in that tool's own `.venv`. Add new imports to the right tool's requirements, then run `python dev/locks.py` in `_tools` and commit the tool's `requirements.lock` with them (CI checks it; see CONTRIBUTING.md, *Dependencies and lock files*).
- **New top-level files are ignored by default.** The top of a clone is also where users keep their photo folders, so `.gitignore` ignores everything there except what it lists. A new top-level file needs its own `!/name` line in `.gitignore`.
- **Search the photo library with `astrocore.folders.walk()`,** not `os.walk`: on Windows `os.walk` goes through AstroProc's `Results` link into earlier results (#1189). `dev/tests/test_sources.py` checks.
- **Open a photo through `astrocore.zips`:** its path may lead into a zip file, which counts as a folder (#1511). `zips.open()` for a header, `zips.local()` for the pixels, and `zips.stat()`, `zips.is_file()` and `zips.listdir()` instead of `Path`'s; an ordinary path is left alone. After a change to how photos are read, run `dev/compare_runs.py zips`.
- **Start worker processes with `astrocore.workers.pool()`,** never a plain `ProcessPoolExecutor`. It starts fresh workers on every system, as Windows always does, and runs the main process's reader set-up in each. A plain pool leaves that set-up out, and on Linux before Python 3.14 it forks the running process, which can hang. `dev/tests/test_sources.py` checks. So on Linux too, a worker sees nothing that the main process changed after import.
- **Keep the `--json` event schema stable.** Every tool can emit events with `--json`, and AstroProc parses them. Extra keys are fine; renamed or removed keys break the window.
- **Memory:** the end-to-end checks of eclipseproc are memory-hungry. The runner starts only as many as fit in the free memory; by hand, run them one at a time on small machines.

## Release audits

Before every minor or major release, the repository is audited from end to end, and the release is tagged
only after the audit's blockers and quick fixes have merged (`_tools/docs/RELEASE-AUDIT.md`). If you are asked
to run one:

- **Follow that page's areas in order.** In the `Release audit: v<version>` tracking issue, give each line its state
  (Passed, Finding, Part, Not run, Doesn't apply) and its evidence: the command and commit, or the run. Never tick a check
  that didn't run. Say so instead: the maintainer decides whether the release goes ahead without it.
- **Start with what the last audits missed,** and end by putting the lessons into the audit's own pages.
- **Areas 6 and 11 go to a separate reviewer:** a session of its own that took no part in the changes and isn't told what
  their authors said.
- **Area 4 needs the full tests on Windows,** on the code that will be tagged. The page gives the command that starts them.
- **Area 6 is the documentation audit** (`_tools/docs/DOCS-AUDIT.md`): `dev/docs_audit.py`, then following the docs literally in a fresh clone, a new reader's tasks, the line-by-line term and claim check, the citation audit and the program's own messages. What changed is read in full, the rest in turns. Write its issues in neutral terms: no reader quotes, names or libraries.
- **Area 10 is licences and credits:** everything someone else made, in the repository and inside each download, against its own licence page. Don't state a licence from memory.
- **Area 11 is the results on real photos:** open data sets with their licence read and named, or the maintainer's own. No frame,
  picture, crop, target, place or path from them goes into the repository, an issue or a pull request.
- **File one issue per finding,** labelled `audit` plus the tool and `bug` or `enhancement`, and sorted as a
  blocker, a quick fix or later. Fix blockers and quick fixes in pull requests of their own; leave the rest
  as issues.
- **During the audit, merge nothing else** into `main` but the audit's own fixes and already-approved
  outside pull requests.
- **Record the measurements** in the tracking issue, so the next audit can compare.

## Commits and pull requests

- **Commit messages:** clear and in the imperative. For a tool change, start with the tool (e.g. `planetproc: ...`); the squash commit at merge carries the versions `dev/bump.py` set (e.g. `planetproc 1.2.1: ...`). No links to private chats or sessions.
- **Pull request descriptions:** what changed, why, how it was checked (the commands and their results), and whether any output changes.
- **Pull requests that build on each other are a GitHub stack** and are merged in one go, not one at a time: bring the branches up to date from the bottom with merges, run `dev/bump.py` once on the top branch, then `dev/core_minimums.py --raise`, wait for every one's checks, then merge from the top with merge commits (CONTRIBUTING, *Stacked pull requests*). Don't push to a stack someone else is still working on.
- **Credit contributors in the squash message:** a squash merge keeps only the maintainer as author, so add one `Co-authored-by: Name <email>` line for each person whose commits it carries, always with their GitHub noreply address, `<id>+<login>@users.noreply.github.com`, never a private one. "Thanks to ..." in prose does not count. When you replace a contributor's pull request, cherry-pick their commits to keep them as author, and still add the trailer. See CONTRIBUTING, *Crediting contributors*.
- **AI attribution:** if an AI assistant wrote or co-wrote a change, it's fine to say so with a `Co-Authored-By:` line. The human who opens the pull request is responsible for it.
