# The release audit

Before every **minor or major** release (1.4.0, 2.0.0), the whole repository is audited: results, code, tests,
docs, privacy, security, licences and credits, and the release itself. Tests and lint catch mechanical
mistakes on every push. The audit is for what they can't catch and what builds up over many pull requests. That means code
that drifts out of place, duplicated helpers, functions that keep growing, docs that no longer match the
program, bugs that only show on another system, and pictures that are wrong although every test passes.

**Patch** releases (1.4.1) aren't planned ([Releases](../../CONTRIBUTING.md#releases)). If a serious fault
needs one, it gets only the short audit at the end of this page.

The audit runs on `main` after everything going into the release has merged, and **before the tag is
pushed**. The release is tagged only when the audit's blockers and quick fixes have merged.

## How it runs

1. **Open the tracking issue.** Title it `Release audit: v<version>`, label it `audit`, and paste the
   [checklist](#the-tracking-issue) into it. Note the commit being audited and the last published
   release it is compared with (`v<previous>`).
2. **Freeze `main` for features.** Until the tag, merge only the audit's own fixes, and outside pull
   requests that are already approved. A new feature waits for the next release.
3. **Look at what the last audits missed.** List the issues labelled `bug` that were filed since the last audit.
   For each one that is older than that audit, say which area should have found it, and which check would
   have. Make that check in this audit, in every tool that could have the same fault.
4. **Work through the [areas](#what-is-checked)** in order. Give each line in the tracking issue its
   [state and evidence](#what-counts-as-done) as it is done.
5. **Give areas 6 and 11 to a separate reviewer:** a person, or an assistant in a session of its own, who took
   no part in the changes being released. The reviewer gets the program, the docs and these two pages, and not the
   pull requests or what their authors said about them. Someone who knows what a page means to say, or what a picture
   should show, reads past the faults in it.
6. **Sort every finding** ([below](#sorting-findings)) and file it as an issue labelled `audit`, plus the
   tool's label and `bug` or `enhancement`. One issue per finding, as for any bug.
7. **Fix the blockers and quick fixes** in pull requests, one per issue, following the usual rules
   (fragments, `compare_runs.py` for refactors). After they merge, repeat the checks they touched.
8. **Record the numbers** ([Measurements](#measurements)) in a comment on the tracking issue, so the next
   audit can compare: `python dev/audit_measure.py --compare v<previous>` writes most of it.
9. **Put the lessons into this page.** A check that was missing, a trap, or a faster way goes into these
   instructions in a pull request of its own, named in the tracking issue. A lesson that stays in a comment
   isn't there for the next audit.
10. **Close the tracking issue** when every required check has run, or was accepted by the maintainer without it, then
    follow [Releases](../../CONTRIBUTING.md#releases) to tag. Issues left for later stay open with the `audit` label.

### What counts as done

A tick alone doesn't say what was checked. Each line of the checklist gets one of these states, with its evidence:

| State | When | Evidence |
|---|---|---|
| **Passed** | The whole check ran and found nothing | The command and the commit, or the number of the workflow's run |
| **Finding** | It ran and found something | The issue numbers, and the command or run |
| **Part** | Some of it ran | What ran, what didn't, and why |
| **Not run** | It didn't run | Why, and who can run it |
| **Doesn't apply** | Nothing it covers is in this release | One line that says so |

- **Every check is required** unless this page calls it optional. The release isn't tagged while a required
  check is *Part* or *Not run*, unless the maintainer accepts that check by name in the tracking issue.
- **"Cancelled" isn't passed.** A job that hit its time limit or found no runner has to run again.
- **A check counts for the code it ran on.** After a fix, the checks it touched run again. When something else was merged during the
  audit, every area runs again on what it changed, and these run again on the whole: the full suite, the comparison with the last
  release (area 1), and the pictures (area 11). The Windows tests and the
  dry run of the release count only for the commit that will be tagged, or for one that differs from it in nothing but
  docs and version numbers.

### How deep to read

- **What changed since the last release is read in full:** every changed function, and every changed section of a page,
  with what it is used by.
- **What didn't change is read in turns.** No module that computes a result, and no page of the docs, goes more than three
  releases without being read in full. Start with those that have waited longest, then the largest. The window's modules and
  the `dev` scripts are read when they change.
- **Record what was read** in a comment on the tracking issue: *Read in full*, with the modules and pages. The next audit
  takes its turns from the last three of these comments. When there is none yet, start with the code that computes results.
- The checks that a script makes cover everything at every release.

## Sorting findings

| Kind | What | When it's fixed |
|---|---|---|
| **Blocker** | Wrong results, a picture made worse, a crash or a hang on ordinary input, lost or overwritten data, an input file changed, a privacy leak, a security problem, something shipped that its licence doesn't allow or without the licence text or credit it asks for, broken setup or downloads, a broken `--json` event or exit code | Before the tag |
| **Quick fix** | Small and safe: a wrong doc line, dead code, a missing test for existing behaviour, a stale roadmap line, a small bug with an obvious fix that changes no result. As a rule of thumb, under an hour of work and under about 100 changed lines | Before the tag, in its own pull request |
| **Later** | Refactors (moving code into astrocore, splitting long functions), new tests that need new fixtures, design changes, anything that needs a decision | An issue for a later release |

When in doubt between quick fix and later, choose later: the audit should not hold a release back for
long. A refactor is never a quick fix, because it needs a full `compare_runs.py` proof. A fix that changes results needs
the maintainer's yes, and so does anything else that is merged before the tag though this table says later.

## What is checked

The commands run from `_tools` unless they say otherwise. `v<previous>` is the last **published** release.

### 1. What changed since the last release

- `git log --oneline v<previous>..main` and the merged pull requests: every one is linked to an issue,
  and every tool whose code changed has a version raise and a CHANGELOG section.
- `python dev/release_notes.py --check`: the lowest version the release may have, and the tools with breaking
  changes, which its notes must name. `python dev/release_notes.py
  --changes changes.md`: the notes and the file of every change read well.
- `python dev/compare_runs.py zips`: the same results from photos in zip files as from folders.
- `python dev/compare_runs.py samples --a v<previous>` and `python dev/compare_runs.py cli --a v<previous>`:
  every result or command that changed is explained in a CHANGELOG, with the
  [label](../../CONTRIBUTING.md#labels) it needs. A change nobody wrote down is a finding, and so is a
  [break](../../CONTRIBUTING.md#what-counts-as-a-break) released as a minor or patch step. Look for keys gone from
  the JSON files and columns gone from the CSV files.

### 2. Privacy and repository hygiene

The rules are in [AGENTS.md](../../AGENTS.md#privacy-nothing-personal-in-the-repository).

- Search the whole tree for real places, coordinates, personal paths, user names, email addresses, tokens
  and capture history. Expected matches (public observatories, `D:\Astrophotography`, `Jane Doe`,
  noreply addresses) are listed as such in the tracking issue.
- Metadata in every binary added since the last release: EXIF and GPS in images, FITS headers, SER
  observer fields, PNG text chunks.
- No gear or site files, logs, `_processed` results, photos or `.venv` folders are tracked; `.gitignore`
  still covers them. Only scripts are executable (`dev/tests/test_sources.py` checks).
- The largest files in the tree, and anything new over 1 MB.

### 3. Structure and code quality

- `ruff check .` is clean. Then run wider rule sets once, to read rather than enforce:
  `ruff check . --select B,C4,SIM,PERF,RUF,PL,ARG --statistics`. Read each new hit of
  `ruff check . --select DTZ,S110,S112` outside the tests: a time without its zone, and an error swallowed
  without a word.
- **Dead code:** `vulture` over each tool (`pip install vulture`), checked by hand, because entry points
  and Qt slots look unused to it.
- **Size and complexity:** functions over 100 lines and over 150 lines, modules over 1,000 lines, and
  cyclomatic complexity of grade D or worse, all from `python dev/audit_measure.py --compare v<previous>`.
  It counts complexity the way `radon cc -s -n D .` does, with nothing to install, and lists the functions
  that are new at grade D or grew by 5 or more since then: those are looked at. A function that sits just under the
  limit is looked at too: a split has to make the code clearer, not only the number smaller.
- **Duplication:** helpers repeated across tools, which belong in astrocore (rule 3 in AGENTS.md).
  Search for functions with the same name or body in more than one tool. The known, intended copies are
  `_find_astrocore` in each tool and `history._f`.
- **The astrocore boundary:** no tool imports another tool; astrogui knows the tools only through the
  interface; astrocore imports nothing from a tool.
- **Interface conformance** ([astro-pipeline-interface.md](../astro-pipeline-interface.md)): each tool's
  `info`, commands, `--json` events, exit codes and output layout match the document.
- **Minimum astrocore versions** agree across `require()`, `pyproject.toml`, `requirements.txt` and the
  `info` text for every tool. `python dev/core_minimums.py` checks that each is new enough for the
  modules, functions and arguments the tool uses. Compare by hand what it can't see: a setting's new choice, or a
  result the tool relies on.
- **Error handling:** bare `except:` and `except Exception: pass` that hide failures, files opened without
  `with`, subprocesses without a timeout, and `shell=True`.

### 4. Windows and other systems

Most development and CI happens on Linux; most users are on Windows. Check what Linux can't show:

- **Worker processes:** every pool comes from `astrocore.workers.pool()`, never a plain
  `ProcessPoolExecutor` or `multiprocessing.Pool`. The pool starts fresh workers on every system, as Windows
  always does, so a run of the sample library with several workers checks that on Linux too.
- **Paths:** no hard-coded `/`, no case-sensitive comparisons of paths, non-ASCII and space-containing
  paths, long paths, drive letters, and files still open when they are moved or deleted (Windows locks them).
- **Text:** every `open()` of text names its encoding; line endings are handled; console output
  survives a non-UTF-8 console.
- **Time zones:** the quick suite with `TZ=Asia/Shanghai` and with `TZ=America/Los_Angeles`.
- **Times and places:** a fault with time often shows only far from where the program was written. For every feature
  that uses a time or a site and is new or changed, try:
  - a site in a half-hour zone, one written as a fixed offset (`UTC-5`), and one each far east and far west of UT;
  - a site in the southern hemisphere;
  - a night on which the clocks change, and an event close to midnight UT;
  - photos with a UTC time only, with local time only, and with both;
  - a computer set to another zone than the site.

  Use public places ([AGENTS.md](../../AGENTS.md#privacy-nothing-personal-in-the-repository)).
- **The oldest Python:** the quick suite on 3.11, from a run by hand (`suite=quick`, `system=linux`): on a branch, a push runs only a
  short set on it.
- **Windows itself:** the *Tests* workflow with the suite *full* and the system *both*, on the commit that will be tagged
  or its branch, and the release workflow (area 8), so that the Windows download is built and started. Start the tests
  from the Actions tab (*Tests* → Run workflow), or with GitHub's command line:

  ```
  gh api repos/mayersjd/AstroProc/actions/workflows/tests.yml/dispatches -X POST -f ref=<branch> -f 'inputs[suite]=full' -f 'inputs[system]=both'
  ```

  The full suite takes over two hours on Windows, so start it early. Read the Windows job's own log. Pushes and
  pull requests run no tests on Windows, and the Sunday run is only the quick suite, on whatever `main` is then.
- **A first run of the Windows download:** every *Release downloads* run (the dry run of area 8, and a tag's)
  is followed by *First run on Windows* on its Windows download. On a fresh runner, from a folder whose path has
  a space and a letter outside ASCII, with empty AstroProc settings and no Python or uv, the program itself presses
  **Set up all tools**, checks that all seven tools are ready, takes the tour, runs the first set of real sample photos
  (downloaded) and the synthetic sample from its last
  step, and answers the questions of **Guide me**. It fails on a tool that isn't ready, a failed run, or a warning in a sample run that
  `_tools/dev/first_run_expected.txt` doesn't list. Read its result, and look through the screenshots of the
  tour and of each tab in its artifact `first-run-windows`. To check another download, run it by hand
  (Actions → *First run on Windows* → Run workflow) with a *Release downloads* run's number or a published
  release's tag.
- **What's left by hand,** before a minor or major release, on a Windows PC: the warnings Windows gives for a
  downloaded program (the runner is an administrator with those turned off), screen scaling on a real
  monitor, the mouse and keyboard, and how the first start feels to someone new: unzip, start, set up, and run
  the sample in the window.

### 5. Tests

The full suites write several GB of temporary files. Check the free disk space first: a full disk fails a step that has nothing wrong with it.

- The **full** suite, not only the quick one: `python run_all_tests.py`, after setup and without `--python`, so that
  each suite runs in its tool's own `.venv`. CI has one environment with every tool's packages, which hides a missing one. Every step passes, and any
  `SKIP:` or INCOMPLETE line has a reason that still holds.
- **Each feature added since the last release** has a test on synthetic data with a known answer.
- **Do the tests notice a fault?** In each module that computes a result and changed, make small faults in a scratch copy,
  one at a time: turn a comparison round, swap a plus and a minus, change a constant by half. `python dev/small_faults.py
  astrocore/astrocore/deconv.py` makes ten in that module, in a temporary copy, runs the module's tests after each, and lists
  those that no test noticed. `--since v<previous>` picks only from the lines that changed. A listed fault that would change a result is a missing test. Try at least ten in each
  module, and check those that its own tests miss against the tool's slow end-to-end checks. Never do this in the working tree.
- **Features that join two stages** have one test that runs both. A test that makes up the file which the stage before
  should have written passes even when that stage never writes it.
- **Settings that are off by default:** `python -m <tool> info` lists each setting's default. Each one that is off, or that
  has a choice the sample run never uses, is switched on once in a run from start to end. The run finishes, does what the README says,
  and its picture is looked at. `python dev/idle_settings.py` checks the reverse: a greyed setting does nothing.
- **Live services:** the tests answer for the online services themselves, and such a stand-in accepts requests that the real
  service refuses. Send one real request of each kind that the program sends, and compare it with the test's: positions of a
  planet, an asteroid, a comet named by year and a numbered comet; Gaia stars; a sky image; the weather; the update check. Then turn
  the network off and see that each one fails with a message that says what to do.
- **Coverage per tool** is optional (`pip install pytest-cov` in each tool's Python, then
  `python dev/audit_measure.py --coverage`). It says which lines ran, not whether a test would notice that they are wrong.
- Tests that pass by accident: assertions that check nothing, tests that depend on the network without
  skipping offline, tests that depend on the order they run in or on the clock.

### 6. Docs

Run the [documentation audit](DOCS-AUDIT.md): its automated part (`python dev/docs_audit.py` and
`python dev/settings_tables.py --check`), then its steps by hand, from following the docs literally in
a fresh clone to the line-by-line term and claim check and the window's own messages. A [separate reviewer](#how-it-runs) does them. Its findings are sorted and filed like any other.

**The citation audit** is part of it (DOCS-AUDIT.md, step 7). Its scripts cover every document at every release; the
reading follows [How deep to read](#how-deep-to-read). In what is read:

- every claim of science or number in every document has a citation from the reference library and a reference;
- every citation is accurate: each outside reference is checked against the source, and each pinned
  link to AstroProc's code or tests still backs its claim on the audited commit (and is re-pinned to it);
- every claim about AstroProc that has code but no test has an open issue for the test;
- every method on a tool's methods page, `<tool>/HOW-IT-WORKS.md` gives its reason: the problem it solves, why this method,
  and the main alternatives, cited, with AstroProc's own results backed by a test or synthetic run.

Also check:

- `python docs/build_site.py` (strict) passes; every page is in the site's `nav`.
- **The front page against the release:** for each issue in the release's milestone, the top-level `README.md` doesn't still
  call what it adds missing or planned.
- **READMEs against the program, both ways:** each option and command in a tool's README is in its `--help`, and each
  one in `--help` is in the README. `dev/docs_audit.py` checks both, and CI runs it on every pull request.
- **Passages lost in a merge:** a merge can drop a paragraph without a conflict. `python dev/lost_passages.py --since <the last
  release's tag>` lists the lines that a merge took out of a doc and that the docs no longer have. Read each: a line reworded
  on purpose is listed too. A source that no page cites any more is another sign, and fails CI (`dev/refs.py --check --unused`).
- **The user guide against the window:** every tab, button and setting it names still exists, and new
  ones are described. Screenshots are current.
- **The interface document** matches the code (see area 3).
- **The quick starts as a new user sees them:** follow each one in a window with empty settings (`ASTROGUI_HOME` set to an
  empty folder). Some tabs look different until a tool has run once.
- **CHANGELOGs** describe what a user will notice, and link their issues.
- **`ROADMAP.md`:** no done items left in it, every line with an open issue has its number, and *Where to
  start* is current.
- **CONTRIBUTING.md and AGENTS.md agree**, and the PR and issue templates match them.

### 7. The AstroProc window

- Each window changed since the last release follows the
  [UI style guide](UI-STYLE-GUIDE.md)'s checklist: colours, wording, icons and helpers.
- Screenshots of every tab at the minimum window size (offscreen Qt is enough): nothing cut off, nothing
  overlapping.
- Keyboard: every action reachable, tab order sensible, focus visible. `astrogui/tests/keyboard_check.py` presses Tab through
  every tab; look by hand at what it doesn't open, such as dialogs and pages that a run fills.

### 8. Security, dependencies and the release

- **Dependencies:** `pip-audit -r <tool>/requirements.lock` for each tool (the versions setup installs), and
  `python dev/locks.py --check`; any new dependency since the
  last release is in the right tool's `requirements.txt` and `pyproject.toml`. Its licence is area 10's.
- **Untrusted input:** files from the photo library and from online services are read defensively
  (truncated and corrupt files fail with a clear message, not a crash or a hang).
- **Workflows:** `.github/workflows/*.yml` give no more `permissions` than they need, and their actions
  are at current major versions.
- **Repository settings** (the maintainer): secret scanning and Dependabot alerts read and dealt with.
- **A dry run of the release:** run *Release downloads* by hand, from the Actions tab or with
  `gh api repos/mayersjd/AstroProc/actions/workflows/release.yml/dispatches -X POST -f ref=<branch>`; the version check passes, all three
  downloads build and start, the first run of the Windows download passes (area 4), and the notes in the
  run's summary read well.
- **Setup from scratch:** a fresh clone, `./Linux/setup.sh --no-launch --no-shortcut` (or `Windows\setup.bat`, `macOS/setup.command`), and
  `doctor.py` reports nothing wrong.
- **Speed:** `python dev/benchmark.py --a v<previous> --repeat 3`, on a computer with nothing else running. A step
  that it flags SLOWER is a finding, unless a CHANGELOG says why it takes longer. It leaves eclipseproc out: compare the
  times in `stage_times.json` of its sample run at both versions. Compare the most memory a run takes in the same way.

### 9. Open issues

- Every open issue is still valid and still labelled correctly; issues fixed along the way are closed.
- Findings from earlier audits still labelled `audit` and still open: is any of them now a blocker?

### 10. Licences and credits

Everything in the repository or a download that someone else made is there with a licence that allows it, with
its terms met, and with its credit in [DATA-CREDITS.md](../../DATA-CREDITS.md). The whole list is checked before
every release, not only what is new, because terms change and files move. This is a careful reading, not legal
advice: if a source's terms can't be found or aren't clear, leave it out or ask its owner.

- **The rule for what is shipped:** AstroProc is under the MIT licence, so anyone may use, change and sell it.
  Data, pictures or code that forbid commercial use or changes aren't shipped, in the sample data and the tests
  either. Something that is only downloaded while a tool runs may have such a limit if DATA-CREDITS says so.
  Only the maintainer can accept an exception, for one release and with an open issue to end it: DATA-CREDITS says what
  the file's licence forbids, and the tracking issue lists it.
- **Files:** list the ones that aren't code or docs with
  `git ls-files .. | grep -vE '\.(py|md|toml|yml|lock|bat|sh|command)$'`. Each is the project's own work or has a
  row in *Bundled in this repository*, and each row's file still exists. Look inside a file that mixes sources.
- **Code and numbers:** read what was added since the last release for work taken from elsewhere: a function
  ported from another program, an answer from a forum, a table of coefficients. Its source is named beside it
  and credited, and its licence text is kept where the licence asks for it.
- **The real sample photos:** download each set in `_tools/sample_data/real_samples.json` from its release and run
  `python dev/real_samples.py check` on it (`--site` for an eclipse). Its README and DATA-CREDITS name the same photographer and licence, and for photos by somebody else their page, whose licence is read again.
- **Terms at the source:** open each source's own licence page, not a copy or a memory of it. It still says what
  DATA-CREDITS says, and what it asks for is done: the author, the link, the licence's name, what was
  changed, and the exact sentence where one is asked for (Gaia's, for example).
- **Python libraries:** for each tool, `pip-licenses --python=<tool>/.venv/bin/python --from=expression`
  (`pip install pip-licenses`; on Windows `<tool>\.venv\Scripts\python.exe`). Run it again with
  `--from=classifier` for those it calls UNKNOWN, and read the licence file of any still unknown. Read any licence
  that is new or copyleft (GPL, LGPL, MPL). These lists cover a package's own code only: a package can carry
  another program with other terms, as `imageio-ffmpeg` carries FFmpeg. Every library that a tool's
  `requirements.txt` names is in *Python libraries*.
- **The downloads:** the program carries Python, Qt and other libraries inside it, so shipping it means meeting their
  terms too, which the source alone doesn't. For each system's download from the dry run (area 8),
  `pyi-archive_viewer -l -r <program>` lists what is inside (`pip install pyinstaller`; on macOS, look in
  `AstroProc.app`). Each library, the system's own included, has its licence text in the download, where a user can
  find it. For Qt and PySide6, check the [LGPL](https://www.gnu.org/licenses/lgpl-3.0.html), section 4: a
  notice that they are used, the texts of the LGPL and the GPL, and a way to run the program with a changed Qt.
- **What a user sees:** a picture made from someone else's map or survey names its source where the licence asks
  for it (astroplan's framing preview, for example), and the About box and the Help tab lead to the credits.
- **The suite's own licence:** `LICENSE` is in every download, and each `pyproject.toml` names it.
- **People:** everyone whose commits went in since the last release is credited on `main`
  ([Crediting contributors](../../CONTRIBUTING.md#crediting-contributors)).

### 11. Are the results right?

The synthetic tests check what somebody thought of. Real photos have saturated stars, clouds, dust, odd file names and
clocks that are wrong. This area runs the program on them and looks at what comes out. A
[separate reviewer](#how-it-runs) does it.

**The photos.** Use open data sets, and your own library if you have one.

- Before an open set is used, read its licence at the source. Name its author, a link and the licence in the tracking issue,
  and credit it as the licence asks.
- **No frame, picture or crop goes into the repository, an issue or a pull request.** Headers can hold the
  observer's position. From your own photos, only what `python dev/own_results.py compare` prints without `--names` may be
  shared. A fault found on a photo is described in words, with its numbers, and gets a synthetic test.
- Work on a copy, in a folder of its own, so that the results don't mix with a library in use. Put several sets in one library,
  in folders named as people name them (`Comet photos`), too.
- Try to cover what the last audit's sets didn't: another camera, a mono camera with filters, a smart telescope, a guided
  and an unguided night, a short and a long lens. List the sets used, so that the next audit can choose others.

**What to do**, for each processing tool:

- **Run it from start to end** with its default settings. No good frame is rejected, no warning is wrong, and what the report says
  about the night is true.
- **Look at every finished picture at full size,** beside the last release's from the same photos. Look at the corners and edges,
  round bright stars, at the limb of a disc, in the faintest and the brightest parts, and at the colours. Look for rings, strips,
  blocks, specks, halos and streaks. A script's numbers don't replace this.
- **Follow something that stands still** through the photos behind a merged or stacked picture: the tip of a prominence through
  an eclipse's exposures, a faint star through a night. The run's report holds each photo's place, and its own warnings are
  easy to read past.
- **Compare the numbers** with the last release's: `python dev/own_results.py save` at both versions, then `compare`. What got
  worse is a finding, unless a CHANGELOG says so.
- **Made-up subjects** need something much darker and much brighter than the rest: a sunspot on a surface without the limb, a star beside
  faint nebulosity. A stretch goes wrong there first.
- **Is a detail real?** Split the frames into two halves that share none, and process each. What is in only one of them is
  noise. What is in both can still come from the camera, the flat or the program, so compare it with another night or a
  published picture of the same object before calling it real.
- **Compare with a source that AstroProc doesn't use itself.** JPL Horizons isn't one: the tools take positions from it.
  Use the Minor Planet Center for a comet or asteroid, an almanac for a planet's place, size and tilt, a published table
  for eclipse times, and published measurements for brightness. For the planner, do this for one object of each kind and
  one eclipse, at two public places far apart.

A tool with no real photos to run on is *Part*, with the reason: say which photos would be needed, and run its synthetic
checks and look at their pictures instead.

### 12. Interruptions, limits and older files

- **Stopping:** cancel a run in each of its stages, and kill one as a power cut would. The program says what happened, *Continue*
  carries on from the last finished stage, and its result is the same as an uninterrupted run's. No half-written file is
  taken for a whole one.
- **A full disk and a read-only folder:** the run stops with a message that names the folder and says what to do. Earlier results
  are untouched. On Linux a small RAM disk shows both, with a few MB more than the photos need: `mount -t tmpfs -o size=30m
  tmpfs <folder>`, and `mount -o remount,ro <folder>` once the photos are on it.
- **Odd input:** an empty library, one frame, frames of two sizes, a folder and file names with spaces, dots and letters outside
  ASCII (in the target's own folder too, since its name goes into the results), and damaged files among good ones. Each ends in a result or a clear message.
- **The input files are unchanged,** also after a run that was stopped, failed or continued. The end-to-end tests check whole
  runs (`astrocore/untouched.py`); compare the checksums by hand for the others.
- **Older files:** the results, settings, gear and site files of version 1.0.0 and of the last release open in this one, and a run
  that the last release began can be continued or says why not. The release workflow tries the update itself
  (`dev/try_update.py`): read its result.

## Measurements

The tracking issue gets one comment with these numbers, so the next audit compares against them.
`python dev/audit_measure.py --compare v<previous>` prints the first five as that comment, each
with its change since the last release in brackets; the rest are added by hand. A line whose check wasn't run says so.

| Measure | How |
|---|---|
| Lines of Python per tool, code and tests | `dev/audit_measure.py` |
| Modules over 1,000 lines | `dev/audit_measure.py` |
| Functions over 100 / over 150 lines | `dev/audit_measure.py` |
| Functions at complexity grade D or worse | `dev/audit_measure.py` (counted as `radon cc -s -n D .` counts) |
| Wider ruff rules | `dev/audit_measure.py` (the `--statistics` totals) |
| Times without a zone, and errors swallowed | the counts of `DTZ`, and of `S110` with `S112`, outside the tests (area 3) |
| vulture findings left on purpose | count |
| Full suite | steps, passed, time, for each system |
| Faults the tests missed | area 5: modules, faults tried, faults missed, and how many of those would change a result |
| Coverage per tool (optional) | `dev/audit_measure.py --coverage` (needs pytest-cov in each tool's Python) |
| Speed | area 8: each step's middle time at both versions, and any step flagged SLOWER (with the cores, free memory and workers it prints) |
| Results | area 11: photo sets, runs, finished pictures looked at, numbers compared with another source, findings |
| Missed by earlier audits | bugs filed since the last audit that are older than it, by the area that should have found them |
| Docs: problems | `python dev/docs_audit.py`: the count of `PROBLEM` lines, by kind |
| Docs: version history, parentheses, long sentences per guide | the table `dev/docs_audit.py` prints (`--json` for the figures) |
| Docs: steps that failed when followed literally | the documentation audit's step 2 |
| Docs: citations | the documentation audit's step 7: claims checked, citations checked, claims without a citation, citations that were wrong, methods without a reason |
| Licences and credits | area 10: bundled files, libraries and online sources checked; how many lacked a credit, a licence text or a licence that allows them |

## The tracking issue

Paste this into the tracking issue and tick it off as you go:

```
Audited commit: <sha>   Compared with: v<previous>   Reviewer of areas 6 and 11: <a separate session or person>

Each line: Passed, Finding, Part, Not run or Doesn't apply, with the command and commit, the run, or the issues.

- [ ] Bugs that the last audits missed: listed, and their checks made in this one
- [ ] 1. What changed since the last release
  - [ ] log, pull requests, versions, release_notes
  - [ ] compare_runs samples and cli
- [ ] 2. Privacy and repository hygiene
- [ ] 3. Structure and code quality
  - [ ] ruff, the wider rules, DTZ and S110/S112
  - [ ] vulture
  - [ ] size, complexity, duplication, boundary
  - [ ] interface, minimums, errors
- [ ] 4. Windows and other systems
  - [ ] worker processes, paths, text
  - [ ] time zones, times and places
  - [ ] the oldest Python
  - [ ] full suite on Windows and Linux (run number and commit)
  - [ ] first run of the Windows download (run number)
  - [ ] by hand on a Windows PC
- [ ] 5. Tests
  - [ ] full suite in each tool's own .venv
  - [ ] new features tested; features that join two stages tested through both
  - [ ] small faults noticed by the tests
  - [ ] settings that are off by default run once
  - [ ] live services
- [ ] 6. Docs (DOCS-AUDIT.md)
  - [ ] scripts: docs_audit, settings_tables --check, refs --check and --unused, site build
  - [ ] followed literally, with whole and with relative paths; the new reader's tasks
  - [ ] structure, clarity, writing
  - [ ] terms, claims and citations: what changed, and this release's turn
  - [ ] the window's own messages
  - [ ] READMEs vs --help both ways, passages lost in merges, user guide, changelogs, roadmap, CONTRIBUTING vs AGENTS
- [ ] 7. The AstroProc window
  - [ ] style guide and screenshots
  - [ ] keyboard
- [ ] 8. Security, dependencies and the release
  - [ ] pip-audit, lock files, untrusted input, workflows, repository settings
  - [ ] release dry run (run number and commit), fresh setup
  - [ ] speed and memory
- [ ] 9. Open issues
- [ ] 10. Licences and credits (bundled files, code and numbers, terms at the source, libraries, what is inside each download, what a user sees, LICENSE, people)
- [ ] 11. Are the results right? (photo sets with their licences, every finished picture looked at, numbers against the last release and another source)
- [ ] 12. Interruptions, limits and older files
- [ ] Measurements recorded in a comment (link)
- [ ] Read in full: modules and pages recorded in a comment (link)
- [ ] All blockers and quick fixes merged; checks they touched run again
- [ ] Lessons put into RELEASE-AUDIT.md or DOCS-AUDIT.md (pull request)

Not run, accepted by the maintainer: 
Blockers: 
Quick fixes: 
Later: 
```

## The short audit for a patch release

A patch release carries fixes only, so it gets areas **1** (what changed, and `compare_runs.py` against
the last release), **2** (privacy, for the files that changed), the full suite of **4** and **5** (Linux and Windows), the automated part
of **6** (`python dev/docs_audit.py`: no doc changed since the last release adds a problem; and every
claim a changed doc adds carries an accurate citation, and every method a changed methods page adds gives its reason), the dry run
from **8**, **10** for the files, code and libraries that are new, and **11** for the tools whose results changed. It needs no tracking issue: note what was
run in the pull request or on the release.
