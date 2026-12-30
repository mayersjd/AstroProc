# The release audit

Before every **minor or major** release (1.4.0, 2.0.0), the whole repository is audited: code, tests,
docs, privacy, security, licences and credits, and the release itself. Tests and lint catch mechanical
mistakes on every push. The audit is for what they can't catch and what builds up over many pull requests. That means code
that drifts out of place, duplicated helpers, functions that keep growing, docs that no longer match the
program, and bugs that only show on another system.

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
3. **Work through the [areas](#what-is-checked)** in order. Tick each line in the tracking issue as it is
   done, with a short note of what was found ("clean", or the issue numbers).
4. **Sort every finding** ([below](#sorting-findings)) and file it as an issue labelled `audit`, plus the
   tool's label and `bug` or `enhancement`. One issue per finding, as for any bug.
5. **Fix the blockers and quick fixes** in pull requests, one per issue, following the usual rules
   (fragments, `compare_runs.py` for refactors). After they merge, repeat the checks they touched.
6. **Record the numbers** ([Measurements](#measurements)) in a comment on the tracking issue, so the next
   audit can compare: `python dev/audit_measure.py --compare v<previous> --coverage` writes most of it.
7. **Close the tracking issue**, then follow [Releases](../../CONTRIBUTING.md#releases) to tag. Issues
   left for later stay open with the `audit` label.

## Sorting findings

| Kind | What | When it's fixed |
|---|---|---|
| **Blocker** | Wrong results, a crash or a hang on ordinary input, lost or overwritten data, an input file changed, a privacy leak, a security problem, something shipped that its licence doesn't allow or without the licence text or credit it asks for, broken setup or downloads, a broken `--json` event or exit code | Before the tag |
| **Quick fix** | Small and safe: a wrong doc line, dead code, a missing test for existing behaviour, a stale roadmap line, a small bug with an obvious fix. As a rule of thumb, under an hour of work and under about 100 changed lines | Before the tag, in its own pull request |
| **Later** | Refactors (moving code into astrocore, splitting long functions), new tests that need new fixtures, design changes, anything that needs a decision | An issue for a later release |

When in doubt between quick fix and later, choose later: the audit should not hold a release back for
long. A refactor is never a quick fix, because it needs a full `compare_runs.py` proof.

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
  (`samples` doesn't cover every tool yet, #25: run the others' check scripts with `compare_runs.py check`.)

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
  `ruff check . --select B,C4,SIM,PERF,RUF,PL,ARG --statistics`.
- **Dead code:** `vulture` over each tool (`pip install vulture`), checked by hand, because entry points
  and Qt slots look unused to it.
- **Size and complexity:** functions over 100 lines and over 150 lines, modules over 1,000 lines, and
  cyclomatic complexity of grade D or worse, all from `python dev/audit_measure.py --compare v<previous>`.
  It counts complexity the way `radon cc -s -n D .` does, with nothing to install, and lists the functions
  that are new at grade D or grew by 5 or more since then: those are looked at.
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
- **The oldest Python:** the quick suite on 3.11.
- **Windows itself:** run the tests workflow by hand (Actions → *Tests* → Run workflow, suite *full*,
  system *both*) and read the Windows job, and run the release workflow by hand (area 8) so the Windows
  download is built and started.
- **A first run of the Windows download:** every *Release downloads* run (the dry run of area 8, and a tag's)
  is followed by *First run on Windows* on its Windows download. On a fresh runner, from a folder whose path has
  a space and a letter outside ASCII, with empty AstroProc settings and no Python or uv, the program itself presses
  **Set up all tools**, checks that all seven tools are ready, takes the tour, runs the sample from its last
  step and answers the questions of **Guide me**. It fails on a tool that isn't ready, a failed run, or a warning in the sample run that
  `_tools/dev/first_run_expected.txt` doesn't list. Read its result, and look through the screenshots of the
  tour and of each tab in its artifact `first-run-windows`. To check another download, run it by hand
  (Actions → *First run on Windows* → Run workflow) with a *Release downloads* run's number or a published
  release's tag.
- **What's left by hand,** before a minor or major release, on a Windows PC: the warnings Windows gives for a
  downloaded program (the runner is an administrator with those turned off), screen scaling on a real
  monitor, the mouse and keyboard, and how the first start feels to someone new: unzip, start, set up, and run
  the sample in the window.

### 5. Tests

- The **full** suite, not only the quick one: `python run_all_tests.py`, after setup and without `--python`, so that
  each suite runs in its tool's own `.venv`. CI has one environment with every tool's packages, which hides a missing one. Every step passes, and any
  `SKIP:` or INCOMPLETE line has a reason that still holds.
- **Coverage per tool** (`pip install pytest-cov` in each tool's Python, then
  `python dev/audit_measure.py --coverage`), compared with the last audit. Each feature added since the last release has a test on synthetic data with a
  known answer.
- Tests that pass by accident: assertions that check nothing, tests that depend on the network without
  skipping offline, tests that depend on the order they run in or on the clock.

### 6. Docs

Run the [documentation audit](DOCS-AUDIT.md): its automated part (`python dev/docs_audit.py` and
`python dev/settings_tables.py --check`), then its six steps by hand, from following the docs literally in
a fresh clone to the line-by-line term and claim check. Its findings are sorted and filed like any other.

**The citation audit** is part of it (DOCS-AUDIT.md, step 7), and is run in full before every release,
across every document in the repository:

- every claim of science or number in every document has a citation from the reference library and a reference;
- every citation is accurate: each outside reference is checked against the source, and each pinned
  link to AstroProc's code or tests still backs its claim on the audited commit (and is re-pinned to it);
- every claim about AstroProc that has code but no test has an open issue for the test;
- every method on a tool's methods page, `<tool>/HOW-IT-WORKS.md` gives its reason: the problem it solves, why this method,
  and the main alternatives, cited, with AstroProc's own results backed by a test or synthetic run.

Also check:

- `python docs/build_site.py` (strict) passes; every page is in the site's `nav`.
- **READMEs against the program:** each tool's options and commands in its README match `--help`
  (`compare_runs.py cli` prints them).
- **The user guide against the window:** every tab, button and setting it names still exists, and new
  ones are described. Screenshots are current.
- **The interface document** matches the code (see area 3).
- **CHANGELOGs** describe what a user will notice, and link their issues.
- **`ROADMAP.md`:** no done items left in it, every line with an open issue has its number, and *Where to
  start* is current.
- **CONTRIBUTING.md and AGENTS.md agree**, and the PR and issue templates match them.

### 7. The AstroProc window

- Each window changed since the last release follows the
  [UI style guide](UI-STYLE-GUIDE.md)'s checklist: colours, wording, icons and helpers.
- Screenshots of every tab at the minimum window size (offscreen Qt is enough): nothing cut off, nothing
  overlapping.
- Keyboard: every action reachable, tab order sensible, focus visible.

### 8. Security, dependencies and the release

- **Dependencies:** `pip-audit -r <tool>/requirements.lock` for each tool (the versions setup installs), and
  `python dev/locks.py --check`; any new dependency since the
  last release is in the right tool's `requirements.txt` and `pyproject.toml`. Its licence is area 10's.
- **Untrusted input:** files from the photo library and from online services are read defensively
  (truncated and corrupt files fail with a clear message, not a crash or a hang).
- **Workflows:** `.github/workflows/*.yml` give no more `permissions` than they need, and their actions
  are at current major versions.
- **Repository settings** (the maintainer): secret scanning and Dependabot alerts read and dealt with.
- **A dry run of the release:** run *Release downloads* by hand; the version check passes, all three
  downloads build and start, the first run of the Windows download passes (area 4), and the notes in the
  run's summary read well.
- **Setup from scratch:** a fresh clone, `./Linux/setup.sh --no-launch --no-shortcut` (or `Windows\setup.bat`, `macOS/setup.command`), and
  `doctor.py` reports nothing wrong.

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

## Measurements

The tracking issue gets one comment with these numbers, so the next audit compares against them.
`python dev/audit_measure.py --compare v<previous> --coverage` prints the first six as that comment, each
with its change since the last release in brackets; the rest are added by hand.

| Measure | How |
|---|---|
| Lines of Python per tool, code and tests | `dev/audit_measure.py` |
| Modules over 1,000 lines | `dev/audit_measure.py` |
| Functions over 100 / over 150 lines | `dev/audit_measure.py` |
| Functions at complexity grade D or worse | `dev/audit_measure.py` (counted as `radon cc -s -n D .` counts) |
| Coverage per tool | `dev/audit_measure.py --coverage` (needs pytest-cov in each tool's Python) |
| Wider ruff rules | `dev/audit_measure.py` (the `--statistics` totals) |
| vulture findings left on purpose | count |
| Full suite | steps, passed, time |
| Speed | `python dev/benchmark.py --a v<previous> --b v<this release>` on the same computer: each step's middle time, and any step flagged SLOWER (with the cores, free memory and workers it prints) |
| Docs: problems | `python dev/docs_audit.py`: the count of `PROBLEM` lines, by kind |
| Docs: version history, parentheses, long sentences per guide | the table `dev/docs_audit.py` prints (`--json` for the figures) |
| Docs: steps that failed when followed literally | the documentation audit's step 2 |
| Docs: citations | the documentation audit's step 7: claims checked, citations checked, claims without a citation, citations that were wrong, methods without a reason |
| Licences and credits | area 10: bundled files, libraries and online sources checked; how many lacked a credit, a licence text or a licence that allows them |

## The tracking issue

Paste this into the tracking issue and tick it off as you go:

```
Audited commit: <sha>   Compared with: v<previous>

- [ ] 1. What changed since the last release (log, release_notes, compare_runs samples and cli)
- [ ] 2. Privacy and repository hygiene
- [ ] 3. Structure and code quality (ruff wide, vulture, size, complexity, duplication, boundary, interface, minimums, errors)
- [ ] 4. Windows and other systems (worker processes, paths, encodings, time zones, the oldest Python, Windows CI, the first run of the Windows download)
- [ ] 5. Tests (full suite, coverage, new features tested)
- [ ] 6. Docs: DOCS-AUDIT.md (docs_audit.py, settings_tables.py --check, refs.py --check and --unused, followed literally, structure, clarity, term and claim check, writing, citation audit); site build, READMEs vs --help, user guide, changelogs, roadmap, CONTRIBUTING vs AGENTS
- [ ] 7. The AstroProc window (style guide, screenshots, keyboard)
- [ ] 8. Security, dependencies and the release (pip-audit, workflows, release dry run, fresh setup)
- [ ] 9. Open issues
- [ ] 10. Licences and credits (bundled files, code and numbers, terms at the source, libraries, what is inside each download, what a user sees, LICENSE, people)
- [ ] Measurements recorded in a comment
- [ ] All blockers and quick fixes merged; checks they touched run again

Blockers: 
Quick fixes: 
Later: 
```

## The short audit for a patch release

A patch release carries fixes only, so it gets areas **1** (what changed, and `compare_runs.py` against
the last release), **2** (privacy, for the files that changed), **5** (the full suite), the automated part
of **6** (`python dev/docs_audit.py`: no doc changed since the last release adds a problem; and every
claim a changed doc adds carries an accurate citation, and every method a changed methods page adds gives its reason), the dry run
from **8**, and **10** for the files, code and libraries that are new. It needs no tracking issue: note what was
run in the pull request or on the release.
