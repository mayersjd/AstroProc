# Contributing to AstroProc

Thank you for wanting to help. AstroProc is a personal project that is growing into a shared one,
so the notes below are short and practical. If something here is unclear, ask in
[Discussions](https://github.com/mayersjd/AstroProc/discussions).

Using an AI coding assistant? [`AGENTS.md`](AGENTS.md) sums up these rules for it (`CLAUDE.md` points there too).

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Your contributions are
released under the project's [MIT licence](LICENSE).

## The most useful thing: real data

Most of the tools are checked on synthetic data with known answers, because that is what the
maintainer had. Real frames from other cameras and telescopes are the best contribution there is,
and the [roadmap](_tools/ROADMAP.md) says where they are missing: a smart telescope's nights (Seestar,
DWARF and the like), comet frames, Moon and Sun captures, mono cameras with filters, CR3, NEF and
ARW raws. If you can share a few frames, or just run a tool on yours and tell us what broke, comment
on [the real-data issue](https://github.com/mayersjd/AstroProc/issues/31) or open one. Please:

- say what camera, telescope and software made the files;
- only share what you are happy to have public, and strip location data first (GPS tags in EXIF
  or FITS headers, a site in your settings, your home folder in a log);
- send a small excerpt, not a whole night. The [sample library](_tools/sample_data) in the repository is synthetic and made
  by a script on first use, not stored; real frames go in an issue or a discussion, not into the repository, unless we agree
  otherwise.

## Reporting a bug or asking for a feature

Use the issue forms. For a bug the most helpful things are the tool and its version
(`<tool> info`, or the title bar of AstroProc), your system, what you ran, and the run's
`report.json` or log (each run keeps them in its own folder). The easiest way to give all of that is
AstroProc's **Bug report** button (beside the run's log, and in the Queue tab): it zips them with the
versions and takes out paths, your user name and your observing site. Look through the zip, then
attach it. For a setup or connection problem, add the
report from AstroProc's **Check setup** button (**Copy report**). Search the open issues and the
[roadmap](_tools/ROADMAP.md) first: your idea may already be planned.

Security problems do not go in public issues: see [SECURITY.md](SECURITY.md).

## Changing code

Looking for something to work on? See the issues labelled
[good first issue](https://github.com/mayersjd/AstroProc/labels/good%20first%20issue) and
[help wanted](https://github.com/mayersjd/AstroProc/labels/help%20wanted).

Open an issue first for anything bigger than a typo, so we agree on the aim before you spend time.
Then, in a branch of your fork:

1. **One change per pull request**, with the issue number in it ("Closes #n").
2. **Share what more than one tool needs.** Code that two or more tools use belongs in
   [`astrocore`](_tools/astrocore/README.md); a tool keeps only what is its own.
3. **Follow the interface.** Every tool obeys [`astro-pipeline-interface.md`](_tools/astro-pipeline-interface.md)
   (commands, JSON events, exit codes, review points, output layout). That is how AstroProc drives
   them without containing their code.
4. **Never overwrite results.** Originals are only read. Every run writes a new folder stamped with
   its time and version.
5. **Say when results change.** A refactor must leave outputs identical (compare before and after,
   one worker, byte for byte, where you can). A change that alters results gets the
   [`**Results change:**` label](#labels) in the changelog, and says why.
6. **Test with synthetic data that has a known answer** where you can; real frames only when they
   are small and yours to share. New behaviour needs a test. For a deep-sky night from gear you don't
   own, `_tools/dev/synthetic_night.py` writes one with its answers ([how](_tools/docs/SYNTHETIC-NIGHT.md)).
7. **Add a changelog fragment** for each tool whose code you changed, and leave its version and `CHANGELOG.md`
   alone: the maintainer sets the numbers just before merging, so pull requests never clash over them. See
   [Changelog fragments](#changelog-fragments).
8. **Changing the AstroProc window?** Follow the [UI style guide](_tools/docs/UI-STYLE-GUIDE.md): its
   colours, layout helpers, icons and wording, and its checklist (screenshots before and after).
9. **Update the docs**: the tool's README, and [`ROADMAP.md`](_tools/ROADMAP.md) if you change a planned
   item. Take a finished item out of `ROADMAP.md` (the changelog says it is done), leaving anything still
   open there under *Later*. CI fails a pull request that closes an issue the roadmap still names; if the line
   names it only as background, add `Roadmap: keeps #n` to the description.
   They are also the [docs site](#the-docs-site): a new Markdown page needs its line in the site's nav.
   A claim of science or number gets a citation by key from the reference library, `[@fried1978]`; run
   `python _tools/dev/refs.py` to number it, and don't number citations by hand (see [Citations](#citations)).

### Changelog fragments

A fragment is a small file, `_tools/<tool>/changes/<issue>.<level>.md` (for example
`_tools/eclipseproc/changes/15.patch.md`), one per tool your pull request changes:

- `<issue>` is the issue number (any short name works when there is none);
- `<level>` is `patch`, `minor` or `major`, from [Version numbers](#version-numbers) below;
- the text is the `CHANGELOG.md` entry: what a user will notice, and whether results change and why, with the
  [labels](#labels) below. It usually starts `**Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)):`
  or names the feature.

```
_tools/eclipseproc/changes/15.patch.md:
**Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)): a later stage run with `--overwrite` no longer
crashes with `SameFileError`. Results are unchanged.
```

#### Labels

The version says whether something breaks. The labels say it in words, and say whether pictures change, which
no version step does: even a patch can change them. `dev/bump.py` refuses a fragment without them, and so
does CI.

| Write | When | Then say |
|---|---|---|
| `**Results change:**` | A run on the same photos gives other pictures or other numbers | Which ones, how much, and the stage to run again from |
| `Results are unchanged.` | It doesn't | |
| `**Breaking change:**` | The level is `major`, and only then | What stops working, and what to do about it |

- **Every fragment has one of the first two,** except the window's (astrogui makes no results). A new option that
  is off until someone turns it on leaves results unchanged.
- **In an astrocore fragment, name the tools** whose results change: people read about the tool they use.

```
_tools/astrocore/changes/1035.patch.md:
**Fix** ([#1035](https://github.com/mayersjd/AstroProc/issues/1035)): the darker middles of out-of-focus stars are no
longer filled in. **Results change:** finished deepskyproc and cometproc pictures with stars out of focus. Run
again from the finish stage.
```

Changes to tests, docs or `dev` scripts alone need no fragment. A change to astrocore gets an astrocore
fragment; a tool that needs the new astrocore gets its own fragment too, and its minimum raised in all four
places: its `astrocore.require(...)` call (in its `__init__.py`; eclipseproc has a second one, in `gearcheck.py`), its
`pyproject.toml`, the comment in its `requirements.txt`, and the `requires` text in its `info`.
When that astrocore has no number yet, because its change is a fragment in the same branch or stack, leave the
minimum as it is: `dev/core_minimums.py --raise` sets it in all four places once `dev/bump.py` has run (below).

Just before merging, the maintainer brings the branch up to date with `main` and runs, in `_tools`:

```
python dev/bump.py --check    # what it would do
python dev/bump.py            # each tool's version raised by its largest fragment level, the fragments
                              # moved into its CHANGELOG.md under the new version, and deleted
python dev/core_minimums.py --raise   # tools that use what this astrocore brings now ask for it
```

and commits the result to the pull request, whose squash title then starts with the versions it printed
(`eclipseproc 1.0.2, astrocore 1.1.3: ...`). CI's `lint` job runs `dev/bump.py --verify`: a tool whose code
changed needs a fragment (or, once bumped, a raised version with its CHANGELOG section).

### Version numbers

Versions are `MAJOR.MINOR.PATCH`. When a change fits more than one level, the highest applies.

| Level | When |
|---|---|
| **Major** | Something users or scripts rely on breaks: see [What counts as a break](#what-counts-as-a-break) |
| **Minor** | New features that stay backward compatible, or an intentional change in results |
| **Patch** | Bug fixes (even if they change pixels), refactors, documentation and packaging |

Every change in results is [labelled](#labels) in the changelog, whatever the level.

- **astrocore** follows the same levels, judged by what the tools rely on. A major astrocore
  release does not make every tool major: a tool goes major only if its own behaviour breaks, and
  otherwise takes the level that matches what changes for its users. Raise the oldest astrocore a
  tool accepts only when the tool needs the newer one.
- **The window is a tool here.** astrogui has its own version like the rest, raised by its own fragments.
- **Tools still at 0.x** raise the minor number for breaking changes, features and intentional
  changes in results, and the patch number for everything else. A tool goes to 1.0 once it has been
  tested on real user data. A breaking change still gets a `major` fragment, so that its label and the release
  notes say so.

#### What counts as a break

A change is breaking when something that worked with the version before stops working, or quietly does something
else, for a person or a script that uses:

- **commands:** a command, an option or an accepted value is removed or renamed, or means something else; an
  exit code changes;
- **settings files:** a file that loaded is refused, or a setting in it means something else;
- **the `--json` events and `info`:** an event or a key is removed, renamed or moved, or its values change type,
  unit or meaning;
- **the JSON and CSV files a run writes,** such as `session.json`, `report.json`, `gear.json` and `manifest.csv`:
  the same, for a key or a column;
- **the output layout:** a folder or a file is renamed, moved or no longer written;
- **the shared gear and site files:** one that worked is refused or read differently;
- **earlier runs:** the new version can't open them, or carry on from them, any more.

These are not breaks:

- **additions:** a new command, option, setting, event, key, column or file;
- **a retired setting,** when a file that has it still loads and a warning says it is no longer used;
- **a key or file that is there only when there is something to report,** when it is missing because there isn't;
- **other pictures or numbers** from the same photos, which are a change in results;
- **the window's own look, log lines, messages, and the tools' caches and work files,** which nothing should
  parse.

**Avoid a break where it costs little:** keep writing the old key beside the new one, or accept the old option
and warn, and take the old one out in a later major step.

**The suite has a version of its own,** in the file `_tools/VERSION`. AstroProc's title bar, the release tags
and the downloads show it. No pull request changes it but a [release's](#releases):

| Step | When |
|---|---|
| **Major** | The maintainer's choice, for a break across the suite: the photo library's layout, the gear and site files, the output layout or the interface |
| **Minor** | Any tool had a minor or major step since the last release, or is new |
| **Patch** | Every tool that changed had only patch steps |

A breaking change in one tool raises that tool's major number (the minor one at 0.x), not the suite's, and the
release notes name it.

Between releases the file says `1.5.0+dev`: release 1.5.0 plus later changes. `dev/bump.py` adds the `+dev`
when it first raises a tool's version after a release, and CI's `bump.py --verify` checks it.

### Releases

A tool's version goes up when the pull request that changes it merges (`dev/bump.py`); that marks a change, not a release. A
**release** is the whole suite at one commit: a `v<version>` tag, where the version is the suite's own, with
ready-made downloads for each system. Each release bundles everything merged since the one before.

**When to release.** Not for every merged pull request:

- **minor or major** (1.5.0, 2.0.0): when new features have built up and are worth announcing;
- **patch** (1.5.1): none are planned. Fixes go out with the next minor or major release, and a clone gets
  them with `git pull`. The steps for one stay here for a fault serious enough that people using the downloads
  can't wait (a crash, wrong results, a broken setup);
- **no release** for documentation, refactors and small fixes alone: they go out with the next one.

**Audit first.** Before every minor or major release, the whole repository is audited and the audit's
blockers and quick fixes are merged before the tag is pushed. The audit also runs the tools on real photos and the full
tests on Windows, and a required check that wasn't run holds the tag back unless the maintainer accepts it by name.
A patch release gets a short audit. What is
checked, and how findings are sorted and filed, is in [The release audit](_tools/docs/RELEASE-AUDIT.md).

**How** (the maintainer):

1. Merge what goes in. For a minor or major release, run the [release audit](_tools/docs/RELEASE-AUDIT.md)
   and merge its fixes; for a patch release, its short audit.
2. Set the suite's version in a pull request of its own: `python _tools/dev/bump.py --release` writes the
   lowest version the changes since the last release allow ([Version numbers](#version-numbers)), and
   `--release 2.0.0` writes the one you give, unless it is too low. A tool going from 0.x to 1.0 counts as a
   minor step. It also starts the release's section in [`_tools/CHANGELOG.md`](_tools/CHANGELOG.md): write there
   what the release brings, in a few short points for the people who use AstroProc. The release notes begin with it, and CI fails
   until it is written and names every tool with a breaking change. It starts with a line for those, and one
   for the tools whose changelog says that results change, so that people know when to run again.
   `python _tools/dev/release_notes.py --check` shows how far each tool moved, and
   `python _tools/dev/release_notes.py` shows the notes the release will get.
3. Merge it, and tag that commit before anything else merges: `git tag v1.5.0` and `git push origin v1.5.0`.
4. The *Release downloads* workflow (`.github/workflows/release.yml`) checks the version rule (a tag that
   breaks it makes no release), builds the program on Windows, macOS and Linux, packs each with the tagged
   source, checks that it starts, and makes a **draft** release. Its notes are how to install, the release's section of
   `_tools/CHANGELOG.md`, a table of every tool's version, and GitHub's list of the pull requests merged since the
   last release. Every tool's changelog since then is a file of the release, `AstroProc-<version>-changes.md`: a
   release's text has a size limit, and the workflow fails before making a draft that is over it.
5. Read the draft on the Releases page, edit the notes if needed, and **Publish** it.

To try it first, run the workflow by hand (Actions → *Release downloads* → Run workflow): it builds the
downloads as the run's artifacts, and shows the version check and the notes in the run's summary, without
making a release. A macOS build that ends as *cancelled* after 15 minutes found no free runner: press
**Re-run failed jobs**, on a dry run and on a release alike. If a tag was wrong, delete it (`git push --delete origin v1.5.0`, `git tag -d v1.5.0`),
fix it in a pull request and tag again. Running again on a tag whose draft still exists replaces the
draft's files but **keeps its old notes**.

**To put a release off** until more is merged, delete the draft on the Releases page (the tag stays), then
delete the tag as above. When ready, check the version again and tag `main`: a fresh draft is built, with
new notes. A version that was never published can be used again; once a release is published, leave its tag
where it is and release a new version.

A tool can also be tagged `<tool>-v<version>` (for example `planetproc-v1.1.0`) to mark its own version.
These tags are bookmarks only: they make no release.

### Stacked pull requests

Pull requests that build on each other are merged together, as a
[GitHub stack](https://docs.github.com/en/pull-requests/get-started/about-stacked-prs). The stack goes in all
at once or not at all, and its checks run side by side, so it takes one round of CI however many pull
requests it has. All its branches must be in this repository, so a pull request from a fork is merged by itself.

**Setting one up.** Start each branch from the one below it, and give each pull request the branch below as
its base; the lowest has `main`. Say in the description which one it is stacked on.

**Its checks.** The top branch runs every tool's tests, because it holds everything that the lower ones do. A push to a
branch with another pull request on it runs only the tests of the tools that its own changes touch
(`_tools/dev/affected.py`), and every tool's when they touch astrocore or a file that the tools share. So a fault that a
lower branch brings into another tool shows at the top.

**Merging one** (the maintainer):

1. Bring it up to date from the bottom: merge `main` into the lowest branch, then each branch into the one
   above it. Don't rebase a branch whose commits are pinned by [citations](#citations): a rebase replaces them.
2. Run `python dev/bump.py` once, on the top branch, then `python dev/core_minimums.py --raise`. The first gathers the changelog fragments
   of the whole stack.
3. Make the stack, from the bottom up. The website offers it on a pull request whose base is another one's
   branch. By API, with the pull requests' own numbers:

   ```
   echo '{"pull_requests": [101, 102, 103]}' | gh api repos/mayersjd/AstroProc/stacks -X POST --input -
   ```
4. Wait until `lint` and the tests pass on every pull request in it.
5. Merge from the top one, with **merge commits**. That merges every one below it too. To merge only the
   lower part of a stack, do the same from the highest one that is ready, after every tool's tests have passed on it: start
   them by hand (*Actions*, *Tests*, *Run workflow*), because its push ran only some. By API it is `merge-async`, which
   answers with a `uuid` to ask after; the ordinary `merge` call can't merge a stack:

   ```
   gh api repos/mayersjd/AstroProc/pulls/103/merge-async -X PUT -f merge_method=merge -f sha=<its newest commit>
   gh api repos/mayersjd/AstroProc/pulls/103/merge-async/<uuid>
   ```

### Running the checks

The tools, and the commands below, are in `_tools`:

```
cd _tools
python run_all_tests.py --quick      # a few minutes; --only astrocore,cometproc for some tools
python run_all_tests.py --quick --thorough   # also the slowest quick tests, which quicker ones back up
python run_all_tests.py              # everything, including the slow end-to-end runs
ruff check .                         # lint: unused names, undefined names, likely bugs (ruff.toml)
python dev/refs.py --check           # citations: every key in the library, every page numbered (after a doc change)
python dev/locks.py --check          # lock files: each tool's requirements.lock up to date (needs uv and internet)
python dev/core_minimums.py          # the oldest astrocore each tool accepts has all that the tool uses (needs the git history)
```

`pytest` from `_tools` also works in one Python with every tool's requirements
installed. The one-click setup (`Windows/setup.bat`, `macOS/setup.command`, `Linux/setup.sh`) builds each tool's own
environment. GitHub runs the lint and the quick suite on Python 3.13 on every push, and on pull requests from forks (a push
to your fork doesn't run them here), so you will see the result on your pull request. The tools support Python 3.11 and
newer. On 3.11 a push runs a short set: every file is compiled, and astrocore's and dev's tests run. The whole quick suite
runs on 3.11 and 3.14 on pushes to `main`, on Sundays and by hand, so a fault that only those versions have can show up
after the merge.

The runner runs the steps side by side: as many as the processor's threads and the free memory hold, the longest first,
below normal priority. pytest's tests run side by side within a step too, with `pytest-xdist`, which setup installs beside
pytest (`--install-pytest` adds both to an older `.venv`). So a test can't count on another one having run before it, and
neither a test nor a check script may write to a fixed path that another one uses (`tmp_path` and the temporary folder are
safe). `--jobs 1` runs one step at a time, which makes it easier to follow one that fails, and `--jobs N` shares out `N`
threads. A step that takes longer than about 20 seconds gets its time in `SECONDS`, so that it starts early.

A slow quick test can wait for `main` when a quicker one of the same code runs on every push: mark it
`@pytest.mark.thorough`, or list its step in `THOROUGH`, and name beside it the test that backs it up. GitHub runs those on
pushes to `main`, on Sundays and by hand (`--quick --thorough`), and the full suite has them too. A test that nothing backs
up stays, however slow it is.

A new test file (`test_*.py`, `*_check.py`) has to be listed in `SUITES` in `_tools/run_all_tests.py`
unless its tool runs pytest on the whole `tests` folder (the `test_*.py` files there are then
picked up). `run_all_tests.py` fails with a "runner" line when a test file is in no step, so a test
cannot sit unrun by mistake. A check that can't do part of its work here (no PySide6, no astroplan
environment) prints a line starting `SKIP:` with the reason and exits 0; the runner shows that step as
INCOMPLETE and doesn't end with ALL PASSED (`--allow-skips` makes it exit 0 anyway). The same holds for a
skipped pytest test. What only makes sense on another system says so with a reason that starts `platform:`, such as
`platform: the macOS and Linux scripts` in pytest or `SKIP: platform: ...` in a check script; the runner doesn't count
that one.

astrocore's and dev's tests run with a processing tool's `.venv`. A test that needs PySide6 or astropy, which no
processing tool has, asks for it with `borrowed.need(...)` (`_tools/dev/borrowed.py`). That loads it from the AstroProc
window's `.venv`, so setup doesn't have to install it twice.

The runner gives the tests no internet: every web request goes to an address where nothing answers, except one to
the same computer. A test that needs a website's answer brings a stand-in for it.

A step that doesn't end is stopped after a time limit, with everything that it started. The runner counts it as
failed, says what was running, and goes on with the next step. A step that needs longer on your computer gets more time
with `--limit MINUTES` (`0`: no limit). Each step's output is in a log of its own in `_tools/_test_logs` while it runs, and in
its suite's log afterwards.

Each step has a temporary folder of its own (`TMPDIR`, `TEMP` and `TMP`), so a test needn't clean up after itself. The
runner removes it when the step has passed. When one fails, the runner says where the folder is, keeps it for a week, and
removes it in a later run.

### Pictures of the window

`astrogui/tests/screenshots_check.py` draws every tab, the settings dialog and the first-run tour at the smallest window,
a usual size and 150 % scaling, in the normal and the night colours, and compares them with the pictures in
`astrogui/tests/screenshots/pictures`. When one looks different it fails, and leaves the picture before, the one after
and the difference in `_test_logs/screenshots`. In CI they are in the run's `test-logs` file, on its page.

- **You didn't mean to change it:** the difference shows where to look.
- **You did:** make the pictures again and commit them with your change, so that the pull request shows both.

  ```
  cd _tools/astrogui
  .venv/bin/python tests/screenshots_check.py --accept
  ```

  Only the pictures that look different are written. This works on Linux only, with the PySide6 version in
  `requirements.lock`, because each system and version draws letters its own way. On another system, take the
  `-after` pictures from CI's `test-logs` file instead, without `-after` in their names.
- **A newer PySide6 in `requirements.lock`** needs new pictures too, and the check says so.

The pictures, the fonts and the made-up planner's answers in `tests/screenshots` may take 5 MB together. The check fails
above that, since git keeps every version of a picture: add a page only where its look matters.

### Dependencies and lock files

A tool's packages are listed in two places that must agree: its `requirements.txt` and the `dependencies` of
its `pyproject.toml` (a test checks this). Each tool except astrocore also has a `requirements.lock`, which pins
every package it needs, and what those need, to one version for every system and every Python from 3.11 up.
Setup installs from the lock file, so every `.venv` is built with the same versions. CI's tests install from
`requirements.txt`, so a new release of a package that breaks a tool shows up there first.

`dev/locks.py` writes the lock files with uv (`python -m pip install uv`; it reads the package index, so it
needs the internet). In `_tools`:

```
python dev/locks.py                  # after changing a requirements.txt: brings its lock file up to date
python dev/locks.py --upgrade        # moves every pinned package to its newest allowed version
python dev/locks.py --only planetproc --upgrade
python dev/locks.py --check          # what CI runs: exits 1 when a lock file is missing or out of date
```

Bringing a lock file up to date keeps the versions it already has wherever `requirements.txt` still allows
them, so a pull request that adds one package changes only the lines for that package. Commit the lock files
with the `requirements.txt` change. Moving everything with `--upgrade` belongs in a pull request of its own,
with the quick tests run in a fresh setup (`setup_all.py --rebuild`). If it moves astropy, see *The
astropy hook* in [Developing the AstroProc window](_tools/astrogui/DEVELOPING.md#the-astropy-hook). If it moves
PySide6, run `python dev/licence_texts.py` too:
[The licences of what is packed](_tools/astrogui/DEVELOPING.md#the-licences-of-what-is-packed).

### The docs site

The Markdown files are also a website, [mayersjd.github.io/AstroProc](https://mayersjd.github.io/AstroProc/),
built by [Zensical](https://zensical.org) and published on GitHub Pages. The site keeps no text of its own:
`_tools/docs/build_site.py` copies the READMEs, the tools' HOW-IT-WORKS pages, the user guide, the changelogs, this file and the rest into
`_site_src/` (ignored by git), with their links pointed at the pages' new places, and Zensical builds `_site/`
from there with [`zensical.toml`](zensical.toml). So:

- **Write links as usual,** relative, the way they work on GitHub. A link to a file that isn't a page (a `.py`
  file, `LICENSE`, a folder) goes to GitHub on the site.
- **A new Markdown page** (a tool's README, a doc in `_tools/docs`) needs a line in the `nav` of
  `zensical.toml`; `dev/tests/test_docs_site.py` fails until it has one. A page that isn't one of the
  globs in `PAGES` in `build_site.py` needs a line there too.
- **Look at it before you push,** if you changed a page's layout:

  ```
  python -m pip install -r _tools/docs/requirements-docs.txt
  python _tools/docs/build_site.py serve      # http://localhost:8000, staged again as you edit
  python _tools/docs/build_site.py            # the strict build CI runs
  ```

The *Docs* workflow (`.github/workflows/docs.yml`) runs the strict build on every push that changes a
Markdown file or the site's own files, and on pull requests from forks: it fails on a link to a missing file
(with the file and line) or to a missing heading. A push to `main` publishes the site. Links to other
websites aren't checked.

### Writing docs

Every doc change follows the rules in the
[documentation audit](_tools/docs/DOCS-AUDIT.md#rules-for-any-doc-change), which checks them before each
release. In short:

- **The code is the source of truth.** Read it or run it before you describe it.
- **No version history in guides.** The CHANGELOGs hold it, through changelog fragments.
- **No capture history.** Describe behaviour, not anyone's nights, targets, gear or results. A measured
  result comes from synthetic data in the repository and says how to reproduce it.
- **Quote what a test checks,** not what one run gave.
- **Define each term** where it first appears, and use one name for one thing.
- **Give commands for every system,** with the window's way first for readers who don't use a terminal.
- **Say what success looks like,** and put prerequisites before the step that needs them.
- **Plain sentences:** one idea each, capitalised, with a parenthesis only for an aside the reader can skip.
- **Numbers that help a decision** stay in the guide; methods and measurements go on a methods page.
- **Every setting has help text** in its tool's `info`.
- **Cite each claim of science or number** by its key in the reference library, `[@fried1978]`, and let
  `python _tools/dev/refs.py` number it (*Citations*, below). Outside sources get a full, checked reference.
  A claim about AstroProc itself cites the test that checks it and the code that does it, as GitHub links
  pinned to a commit.
- **Give the reason for each method** on a tool's methods page, `<tool>/HOW-IT-WORKS.md`: the problem it solves, why this
  method, and the main alternatives with why they weren't used, all cited. A reason from AstroProc's own
  results cites a test or synthetic run in the repository, never someone's captures.

A tool README's settings and options tables are written from the code by
`python _tools/dev/settings_tables.py`, between markers such as `<!-- settings: start -->` and
`<!-- settings: end -->` (or `<!-- options run: start -->` for a command's options). Don't edit between the
markers by hand: run the script, and the dev tests fail when a table is out of date.

### Citations

Citations work like a bibliography in LaTeX or a reference library in Word. Every source is listed once,
with a key, in the reference library, `_tools/docs/references/`. A page cites by key, and
`python _tools/dev/refs.py` numbers the keys in the order the page first cites them and writes the page's
`## References` list from the library.

- **Outside sources** are in `literature.bib`, as ordinary BibTeX: an entry exported by ADS, a journal or
  Zotero can be pasted in. Check it against the source. Keys are the first author and the year,
  `fried1978`. To cite one chapter or table, add an entry with `crossref` and a `note`, such as
  `meeus1998-ch41`.
- **AstroProc's own code and tests** are in `astroproc.bib`. An entry's text links to the code as
  `pin:<path>#<anchor>`, and its `commit` pins it: the anchor is a function or class name, a line's text,
  or a line number (the top of `refs.py` lists them). To cite one function without writing an entry, use
  `[@code:astrocore/frames.py#process_file]` or `[@test:deepskyproc/tests/synthetic_check.py]`.
  Pin to a commit on `main`: a branch's commits disappear when it is squashed, and CI, which fetches
  only `main`'s history, fails on them.
- **Citing code that the pull request itself adds.** That code isn't on `main` yet, so pin its new
  entries to the branch's own code commit, the last one that changes the cited lines. CI on the branch
  can read it. When the pull request is squash-merged, its branch is deleted. From then on those pins
  fail `refs.py --check` in every other pull request, so move them to the squash commit on `main`
  straight away:
  - **Merged with a merge commit,** as a [stack](#stacked-pull-requests) is, the branch's commits stay in
    `main`'s history. The pins stay valid, and there is nothing to move.
  - **In a series of squash merges,** do it in the next one, while bringing it up to date with `main`:
    `python _tools/dev/refs.py --repin <squash commit> --key <key> <key> ...` (one `--key`, then every
    key to move), then `python _tools/dev/refs.py`. Say so in that pull request's description.
  - **After the last squash merge of a series** (or a single one), open a docs-only pull request that
    does the same, and merge it before anything else.
- **On the page,** write `[@key]`, or `[@key1; @key2]` for several sources at one place. Then run
  `python _tools/dev/refs.py`. The page then reads `[[3](#ref-key)]`, with the key kept in the link, so
  you can move, add or delete citations and run the script again. Don't edit the numbers or the
  References list by hand.
- **The library is kept in key order,** so that two pull requests that add entries rarely clash:
  `python _tools/dev/refs.py --sort` puts it in order.
- **CI checks it.** `python _tools/dev/refs.py --check --unused` fails when the library isn't in order, a key isn't in it, an
  anchor isn't found, a page still has a hand-numbered `[1]`, a page's numbers are out of date, or no page cites an entry of
  the library (without `--unused`, that isn't looked at). `--repin <commit>` moves pins to another commit after
  checking that every anchor is found there; whether each claim still holds is checked by a person.

`python _tools/dev/docs_audit.py` checks what a script can: flags and settings keys against the code, commands and options that a
README leaves out, settings without help, capture history, missing files and the citations (`dev/refs.py`). It also measures
version history, parentheses and long sentences. Run it on a doc change. CI runs it too, and fails on any problem.

### Changes that must not change any result

A clean-up, a function moved into astrocore, a long function split: these must leave every output
exactly as it was. `dev/compare_runs.py` proves it. It runs a tool at two versions of the code (a
temporary git worktree for each, the tools' own `.venv`s, one worker, the sample gear and site files)
and compares what each wrote: pictures pixel for pixel, JSON, CSV and text after taking out what
changes from run to run anyway (run times, run stamps, the run's own paths and, unless `--versions`,
version numbers), the `--json` events (all but `progress`) and the `--help` / `info` text.

```
cd _tools
python dev/compare_runs.py samples --a main          # main against your working tree, on the sample library
python dev/compare_runs.py cli --a main              # --help, run --help and info of every tool
python dev/compare_runs.py zips                      # the sample library in folders against the same one in zip files (#1511)
python dev/compare_runs.py check --a main cometproc/tests/synthetic_check.py
python dev/compare_runs.py run --a main --tool deepskyproc --library D:\Astrophotography -- --only "M 42"
```

`run` works on your own library in place: its `_processed` folder is set aside for the two runs and
put back afterwards. `check` runs a test script that takes `--keep DIR` and compares what it kept; it
runs the old version twice and leaves out (as UNSTABLE) anything that differs between those two runs.
Put the command and its last lines in the pull request. The rules for what counts as the same are
`normalise()` and `VOLATILE_KEYS` in the script: change them only on purpose, and say so.

### Changes that may differ in the last digits

A second way of doing the same arithmetic, such as stacking on a graphics card, can't give the same bytes. For
that, and only for that, ask `dev/compare_runs.py` whether the difference is small enough:

```
cd _tools
python dev/compare_runs.py samples --a main --tolerance          # a tenth of each picture's own noise
python dev/compare_runs.py samples --a main --tolerance 0.05     # stricter
```

`compare_runs.py graphics` runs deepskyproc on the sample library with the processor and then with the graphics card, and judges the
stacks this way. Without a card, install Mesa's software driver (`mesa-vulkan-drivers` on Ubuntu) and set
`ASTROPROC_GPU_SOFTWARE=1`. The card's tests use that driver too, as CI does, and are skipped where there is none.

A picture passes when its pixels differ by less than that share of its noise and the difference has no shape: no
shift, no edge or patch, no gradient, no change of brightness or colour. Decimals in reports may differ by 0.1 % or
by a rounding; whole numbers and words must be the same. The rules and their limits are in `dev/tolerance.py`. The
output says which comparison ran (`Comparison: exact` or `within a tolerance`) and lists what passed as `WITHIN`.

| The change | Use |
|---|---|
| A clean-up, a function moved, a long function split | `compare_runs.py`, exact |
| The same calculation done another way | `compare_runs.py --tolerance` |
| Results change on purpose, or might on real photos | `own_results.py`, beside the synthetic tests |

### Settings that need another setting

A setting's usual range and the settings it needs are in two tables beside its choices (`RANGES` and `NEEDS`, or
`limits()`), made with the helpers in `astrocore.limits`. When a change adds a setting that only counts in one mode, or
takes such a mode away, change the tables too. `dev/tests/test_setting_limits.py` checks that they name settings and
values that exist and that every number of a finish has a range. This one shows, on the sample library, that a setting
really does nothing without what it needs, and with `--control` which of them the sample can't tell about:

```
python dev/idle_settings.py --only planetproc --control
```

### A check on your own photos

Synthetic checks know the right answer, but real photos have faults that nobody thought to draw.
`dev/own_results.py` measures the pictures of your own runs (star size, sharpness, background, noise, colour) and
compares a later version's with them:

```
cd _tools
python dev/own_results.py save before --results D:\Astrophotography       # the newest runs there
python dev/own_results.py save after --library D:\Astrophotography --tool deepskyproc -- --only "M 42"
python dev/own_results.py compare before after
```

The photos and the numbers stay on your computer, in AstroProc's data folder. What `compare` prints numbers the
results and has no paths, targets, places or times in it, so it can go in a pull request; `--names` says which is
which, for you only. It needs numpy and OpenCV, and finds them in a tool's `.venv` after the one-click setup.

### Changes in speed

A change meant to make a tool faster, or one that might make it slower (a new dependency, a different way
of reading files), is timed with `dev/benchmark.py`. It runs a tool at two versions on your computer, taking
turns, on data it makes once and keeps (a deep-sky night at a real sensor's size; a planet library with a
long capture and a folder of raw calibration photos for the scan), with no network. It prints each step's
middle time and spread at both versions and flags a step that got slower by more than the spread:

```
cd _tools
python dev/benchmark.py --a main                     # main against your working tree, 3 runs of each
python dev/benchmark.py --a main --only planet --repeat 5
python dev/benchmark.py --a main --size quick        # small data, for a first look
```

Put its table in the pull request, with the cores, free memory and workers it prints first. It isn't run in
CI: GitHub's computers differ in speed by more than most changes gain.

The docs' links to other websites are checked once a week by the *Links* workflow, which runs
`dev/check_links.py` and lists in its summary the addresses that are gone, have moved for good, or couldn't be
checked (`python dev/check_links.py` does the same on your computer). It reports and never fails a build. When
you add an outside address, check that it opens; when the list names one of yours, fix it.

An import that is there on purpose (it sets up a path, installs a test stand-in, or re-exports a
name) keeps a `# noqa: F401` with a short reason.

### What stays out of the repository

Photos and raw files, `_processed` results, test logs, virtual environments, executables, and your
own `astro_site.json` (where you observe from) and `astro_gear.json` (your gear). The `.gitignore` covers these; please do not force
them in.

The real sample photos (#1540) are the exception, and they aren't in the repository either: they are files of a GitHub
release, which AstroProc downloads when someone asks for them. `_tools/dev/real_samples.py make` cuts a set from the originals. It
writes each photo anew with only the metadata that the tools read, reads every file back, and stops at anything
personal: a position, a name, a serial number, a path. Only an eclipse's set may name the place, because eclipseproc
needs it, and only when the photographer has agreed. Photos by somebody else need a licence that allows changes and sharing, and the set names them, their page and what was
changed. The maintainer looks at each set and publishes it as a **pre-release** (or the
update notice would take it for the newest AstroProc), then lists it in `_tools/sample_data/real_samples.json`. A set that changes gets a new
name. Pictures made from the sets may be in the docs, with the photographer's credit. The script's recipe names files on someone's computer,
so it stays out.

No personal paths, coordinates or place names in code, comments, tests or docs: the
examples use the Royal Observatory, Greenwich, and a neutral `D:\Astrophotography`.

## Testing on other systems

The maintainer tests on Windows, and the Tests workflow runs on Linux (and on Windows weekly). On macOS
only the setup and the program build are checked (the *Build AstroProc* workflow): if you use macOS or
another Linux distribution, running the quick suite and the tools on your own photos, and reporting
what breaks, is a real contribution.

## Crediting contributors

GitHub lists someone as a contributor only if one of their commits, or a `Co-authored-by:` line, ends up on
`main` with an email address linked to their account. A squash merge makes one new commit under the
maintainer's name, so it drops everyone else's authorship unless the message carries trailers.

- **Squash merges:** the squash message gets one `Co-authored-by: Name <email>` line per person whose
  commits the pull request carries, on its own lines after a blank line. Always use the person's GitHub
  noreply address, `<id>+<login>@users.noreply.github.com` (the id is in `gh api users/<login>`), never
  a private address from their commit. GitHub links it to their account. Prose such as "thanks to ..." is
  kind, but GitHub ignores it.
- **Replacing a pull request** (for example to put it on a branch of this repository): cherry-pick the
  contributor's commits so they stay the author, and add the trailer anyway, since the merge is a squash.
- **Where it fits,** a rebase merge keeps each commit and its author on `main` as they are.
- **AI assistants** are credited the same way (AGENTS.md, *Commits and pull requests*).

The GitHub noreply address in a `Co-authored-by:` line is the one kind of email address that may appear in
the repository.

## Credits for data

If you add data, a picture, code or a method from someone else:

- **Check its licence at the source,** and link it in the pull request. AstroProc is MIT licensed, so anyone may
  use, change and sell it: what is shipped with it can't forbid commercial use or changes.
- **Credit it in [`DATA-CREDITS.md`](DATA-CREDITS.md):** who made it, a link, the licence, and what you changed.
- **Keep its licence text beside the file** if the licence asks for that, as `OPENNGC-LICENSE.txt` does.
- **A new Python library** goes in that page's *Python libraries*.

The [release audit](_tools/docs/RELEASE-AUDIT.md#10-licences-and-credits) checks all of it before each release.
