# Astro pipeline interface (shared by all processing tools)

The contract every tool in AstroProc follows, so that one window, AstroProc, can drive any of them:
deepskyproc, cometproc, planetproc, eclipseproc, solarproc, lunarproc and the planner astroplan. Each
tool is a Python package that runs as `python -m <tool>`. The tools sit side by side in the
repository's `_tools` folder, with **astrocore**, the code they share. astrocore is a package with no
`__main__`, so it is not a tool. The photo library is wherever you point the tools; by default it is
the folder that holds `_tools`.

People's scripts rely on it too. Adding a command, an event, a key or a file is always fine. Removing, renaming
or moving one, or changing what it means, is a breaking change, for the JSON and CSV files of a run as much as
for the events: see [What counts as a break](../CONTRIBUTING.md#what-counts-as-a-break).

## Output layout (shared library)

Every tool writes into one output folder in the photo library, sorted by
object and date:

```
<library>\_processed\                (every run folder is <name>_processed-<YYYYMMDD-HHMM>_v<version>, see below)
  <Object>\<YYYY-MM-DD>_processed-<stamp>_v<version>\...
        e.g. Jupiter\2025-01-10\<capture>_processed-20250111-2130_v1.0.0\   (planetproc, one capture)
             Solar Eclipse\2024-04-08_processed-20260412-2130_v1.0.0\         (eclipseproc)
             Lunar Eclipse\2025-03-14_processed-...\                          (eclipseproc, lunar)
             M42 - Great Orion Nebula\2025-01-05_processed-...\               (deepskyproc, one night)
             C2020 F3 NEOWISE\2020-07-15_processed-...\                       (cometproc, one night)
             Sun\2026-05-01\<capture>_processed-...\                         (solarproc, one capture)
             Moon\2026-05-26\<capture>_processed-...\                        (lunarproc, one capture)
  <Object>\combined_processed-<stamp>_v<version>\<optics>\   all nights of a target together (deepskyproc)
                                                             (a mono camera: <optics> is 550mm+Ha for one filter, 550mm+LRGB, +RGB, +HOO, +SHO for several)
  <Object>\combined_processed-<stamp>_v<version>\<optics>\panels\panelN\   each panel's own integration, for a mosaic (deepskyproc, integrate.mosaic)
  _plans\<target>\plan-<date>_<stamp>_v<version>\   observing plans (astroplan; first night, made when)
  _plans\_sky\sky-<night>[_HHMM]_<stamp>_v<version>\   what's up lists (astroplan sky)
  _plans\_eclipses\                eclipses ahead and eclipse shooting plans (astroplan)
  _plans\_highlights\              the highlights ahead (astroplan)
  _calibration\                  shared calibration caches (planetproc);
                                 optics_history.csv (a row per deep-sky or comet session, astrocore.history)
                                 _calibration\deepskyproc\ (library masters, what each flat leaves along the edges, EXIF cache, Gaia cache; astrocore keeps this name, used by both tools)
                                 _calibration\cometproc\ (EXIF cache, JPL Horizons and Gaia answers)
                                 _calibration\astroplan\ (Horizons answers; orbits\ = JPL comet and asteroid lists)
  _unpacked\<tool>-<YYYYMMDD-HHMMSS>-<process>\   photos unpacked from zip files, during a run (see *Photos in zip files*)
  catalog.csv/json, index.html   planetproc's catalogue and gallery
```

- Dates come from the data (EXIF, SER timestamps), falling back to folder names.
- Each tool owns its object folders. Several sessions on one date get
  `<date> - <source folder name>` (eclipseproc) or one subfolder per capture
  (planetproc). deepskyproc's sessions are nights (from EXIF, frames before
  noon belong to the evening before), plus one `combined` unit per target.
- Session-specific calibration stays inside the session folder.

### Three folders in every result

A **result folder** is a run's folder, or a folder inside it for each part that has pictures of its own: `<optics>\` in a deep-sky
combined run, `stacks\<group>\` in a night's run (and `stacks\` itself, for the night's lists), `panels\<panel>\`, `all_optics\`, `keep\<share>pct\`
(planetproc). Its files are in three folders (`astrocore.layout`, #1757) [[1](#ref-astrocore-layout)]:

```
<result folder>\
  finished\      the pictures and videos to keep and share      natural.jpg, final.png, corona_natural_black-moon.tif, contacts\, phases\
  linear\        the stacks before any stretch                  combined.fits, stack_linear.tif, linear_prepared.fits
  details\       everything else                                manifest.csv, report.json, calibration\, contact_sheets\, stages\, cover.json
    <stage>\     a stage's own records, where two stages use the same names (finish\report.json, hdr\report.json)
  session.json   what the run is (a run's folder only), beside AstroProc's note.txt and starred.txt
```

- A tool writes every file through `layout.to(folder, name)` and reads it through `layout.at(folder, name)`, where `name` is `<stage>/<file>`
  for a stage's own file (`finish/natural.jpg`) and the file's name otherwise. The name decides the folder. A name that someone chose
  says its folder itself (`kind`).
- **Runs made before AstroProc 2.0** have no such folders: their files are at the top of the result folder, a stage's in a folder of its name
  (`hdr\`, and `finished\` for the finish). They are never moved. `layout.at` finds a file in either place, so a later stage, `refinish`, `adjust` and AstroProc
  work on them as before; a run that carries on in such a folder (`--overwrite`) writes over its files where they are, and its new ones into the three folders.
- Where this page names a run's file without a folder (`manifest.csv`, `report.json`), it is in `details\`.

planetproc's `_processed\` catalogue, astroplan's plans and the `_calibration\` caches aren't results, and have no such folders. astroplan's own records
(`cover.json`, `stages.json`, `stage_times.json`) are in `details\` too, because `astrocore.events.Reporter` writes them.

### Every run in its own folder (archival run folders)

Every run writes to its own folder next to the session's base name (the date,
the capture, `combined`), stamped with the processing date and time and the
tool version, the first run too. Earlier results are never overwritten, and
each folder says when and with which version it was made:

```
Solar Eclipse\
  2024-04-08_processed-20261023-1415_v0.8.0\   a run: <base>_processed-<YYYYMMDD-HHMM>_v<version>
  2024-04-08_processed-20261112-2130_v0.15.2\  a later run
  2024-04-08_processed-20261112-2130-2_v0.15.2\ same-minute collision
  2024-04-08\                                  plain name: results from before every run was stamped
```

- A plain base folder (`2024-04-08\`) holds results from before every run was
  stamped. It counts as the oldest run, and is never written again, except with
  `--overwrite` when it is the newest.
- `--out DIR` names the folder: the first run writes to `DIR` itself, later
  runs make stamped folders next to it.
- The newest folder (by stamp) is the session's current one. A run that only
  adds missing stages (e.g. resuming after `--review`) continues in it, unless it
  already has results of a later stage: those were made from something else.
- A re-run starting at a later stage (`--from X`) reuses earlier stages from
  the newest folder: small records (manifest, summary) are copied; large data
  (calibration masters) is referenced by path in `session.json` under
  `reused` (e.g. `"reused": {"inventory": "<folder>", "calibration": "<folder>\\details\\calibration"}`).
- `--overwrite` writes into the newest folder instead.
- Each run folder's `session.json` names the tool, its version and, in newer runs, astrocore's
  (`"astrocore"`), so AstroProc's library overview can tell results made before a change in astrocore. A run of deepskyproc or cometproc that
  finished pictures also keeps `settings` there: the finish's own in full and the others that differ from their defaults, without the
  observing site.
- Each run folder keeps `details/stage_times.json`: how long each stage took, in order
  (`stage`, `started`, `seconds`; `total_seconds`), written after each stage by
  `astrocore.events.Reporter`. A run that carries on in the folder keeps the
  times already there. AstroProc's Results tab shows them.
- A run that stops on an unexpected error saves `details/crash.txt` in its run folder:
  the tool, time, session, stage and error, then the stack trace. The same trace
  is in the `error` event, and AstroProc offers to copy it and puts it in a bug
  report.
- Each tool names its run's cover picture, the one picture that shows what the
  run made, as `cover` in the `stage_done` outputs of the stage that made it.
  `astrocore.events.Reporter` keeps it in the session's `details` folder as `cover.json`
  (`{"tool", "stage", "picture", "written"}`; `picture` is relative to the
  session's folder, with `/` between its parts), so it can be found after the run; a
  later stage's cover replaces it (`astrocore.cover` reads and writes it). The
  covers: deepskyproc the finished natural look, else a stack's preview;
  cometproc the finished composite, else a stack's preview; eclipseproc the HDR
  corona, the ring of fire or the eclipsed Moon, else the composite; planetproc,
  solarproc and lunarproc the finished picture (`final.jpg`); astroplan
  `best_night.png`.
- `astrocore.events.Reporter` also keeps a stage gallery in the session's folder:
  after each stage, a small copy (at most 480 pixels a side) of the picture that
  shows what the stage did, in `details/stages/NN_<stage>.jpg`, and `stages.json`
  (`{"tool", "stages": [{"stage", "text", "picture", "source", "written"}]}`,
  in the order the stages ran; `text` is the `stage_start` text, `picture` is
  relative to the run's folder or null when the stage made none, `source` is the
  picture it was made from). A stage's picture is the `stage_picture` it names in
  its `stage_done` outputs, else its `cover`, else the first picture among its
  `images` (a `preview` first), else its light-frame contact sheet
  (`contact_sheets`). A stage that runs again replaces its entry. Each stage's
  picture is the "after" of that stage and the "before" of the next stage that
  has one (`astrocore.stagegallery` reads and writes it).
- AstroProc keeps the user's note on a run in `note.txt` in its run folder
  (plain text, written only by AstroProc's Results tab). Tools leave it alone.
- AstroProc marks a run the user starred as a keeper with `starred.txt` in its
  run folder (written and removed only by AstroProc's Results tab). Tools leave
  it alone.
- A gallery or catalogue should treat the `<base>_processed-*` folders (and an
  older plain `<base>`) as versions of one session.

### Photos in zip files

A zip file in the library counts as a folder with the same files in it (`astrocore.zips`, #1511). A search with
`astrocore.folders.walk` goes into it.

- **Paths.** A photo in a zip has the zip's path, then its own path in it: `M 42\night 1.zip\lights\L_001.fit`. Every record
  and event uses this path. Where a folder's name becomes an id or a results folder, a zip's name loses its `.zip`.
- **Reading.** A reader opens a header with `zips.open(path)`, which doesn't unpack anything, and takes `zips.local(path)`
  for the pixels: an ordinary file, unpacked the first time. Both do nothing to an ordinary path, so a reader calls them for
  every file. For a photo's size, time and neighbours: `zips.stat`, `zips.is_file`, `zips.listdir`, `zips.beside`.
- **A tool's part.** `zips.use(results, tool, root)` before it looks for photos, `zips.say(rep)` after, which reports what was left
  out; `clitools.room_for` before each target, `zips.clear()` after it; `clitools.paused` keeps the copies.
- **The copies** are in `_processed\_unpacked\<tool>-<YYYYMMDD-HHMMSS>-<process>\`. Their names are 24 hexadecimal digits and the photo's
  ending. Beside them, `lock` is locked by the run as long as it lives, and `owner.json` holds `tool`, `root`, `state`
  (`running` or `paused`) and `since`.
- **Clearing up.** A folder whose lock is free and whose `state` isn't `paused` is left over from a run that was stopped: the next
  run of any tool deletes its copies, and so does AstroProc after **Cancel**. Copies of a paused run are used by the run
  that goes on, and deleted after 14 days. Nothing else in the folder is ever deleted.

## Commands

| command | required | purpose |
|---|---|---|
| `info` | yes | Print one JSON object describing the tool (below). No side effects. |
| `init-config FILE` | yes | Write every setting with its default to a JSON file. |
| `run --root DIR` | yes | Run the whole pipeline on everything the tool recognises under DIR. |
| `<stage> --root DIR` | recommended | Run one stage. |
| `list --root DIR` | recommended | What a run would process, as a tree you can pick from with `--only` (see *Choosing what to process*). |
| other commands | optional | Work outside the pipeline, such as cometproc's `lightcurve` (*The tools*, below, has every tool's). List those a GUI should offer in `info.extra_commands`. |

Common options on `run` and stage commands:

- `--root DIR`: the photo library (the tool finds its own material) or one
  specific folder. Read only.
- `--out DIR`: override the output folder (single session/capture only). The
  first run writes to `DIR` as named; later runs get stamped folders next to it.
  Default: the shared layout above.
- `--config FILE`: JSON settings. Precedence: defaults < config < CLI options.
- `--json`: machine-readable events on stdout (below); human text goes to stderr.
- `--workers N`: parallel processes; for planetproc, solarproc and lunarproc, captures processed at the same time
- `--overwrite`: write into the newest existing run folder instead of a new one.
- `--gear-setup NAME` / `--gear-confirmed`: the gear (see *Shared gear file*), for tools that use it.
- `--only ID` (repeatable): process exactly the items the `list` command names
  (see *Choosing what to process*).
- `run` only: `--review` to pause at the tool's review point(s); `--from STAGE` to
  resume. A tool with several review points (deepskyproc: after `inventory`
  and after `stack`) pauses at the first one after the starting stage; the
  `review_needed` message gives the exact resume command.
- `run --no-finish` (optional): every stage but the finish, for someone who finishes the picture themselves. The run ends with the
  linear pictures that `linear_files` in `info` lists, `run_start` names only the stages that run, the resume commands keep the
  switch, and a later `run --from finish` finishes the run in the same folder. deepskyproc and cometproc have it.
- Tool-specific filters and options are allowed (planetproc `--planet`;
  eclipseproc `--session`, `hdr --resolution`; deepskyproc `--target`, `--night`;
  cometproc `--target`, `--night`, `--site LAT,LON`, `--designation`; solarproc and lunarproc
  `--orientation`, `--colour`).

Other commands take `--config` and `--json` too, and emit the same events
(`run_start`, `stage_start`, `stage_done`, `run_done`, `error`).

Config files are nested `{"section": {"key": value}}`. Unknown keys are
errors, and keys starting with `_` are ignored (comments).

## `info` output

```json
{
  "tool": "eclipseproc", "version": "0.8.0", "title": "Solar eclipse processing",
  "category": "eclipse",                      // planetary | solar | lunar | eclipse | comet | deep-space | planning | ...
  "description": "...",
  "input": {"kind": "folder", "contains": "camera raw files (CR2, CR3, NEF ...)"},
  "default_out": "<library>/_processed/Solar Eclipse/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version>",
  "rerun_out": "every run gets its own folder (the first one too); ...",
  "stages": ["inventory", "calibrate", "hdr"],
  "review_points": ["inventory"],             // optional: stages after which --review pauses
  "commands": ["info", "init-config", "run", "..."],
  "extra_commands": [                          // optional: commands outside the pipeline
    {"name": "post", "title": "Sharpen a stack", "description": "...",
     "root": "none",                           // required | optional | none
     "outputs": "next to the image"}],
  "events": ["run_start", "stage_start", "progress", "..."],
  "requires": ["astrocore >= 1.1.8 (next to the tool in _tools)"],   // the astrocore it needs
  "gear": {"options": ["--gear-setup", "--gear-confirmed"],        // optional: the tool checks the gear
           "checks": ["inventory"], "file": "astro_gear.json in _tools, or ASTRO_GEAR"},
  "interactive": {"command": "serve", "protocol": "astroplan/1",   // optional: a live view (the Planner, Finish)
                  "title": "Planner"},
  "choose": {"command": "list", "option": "--only",                 // optional: AstroProc's Choose... button
             "title": "Choose eclipses", "help": "Tick the eclipses to process."},
  "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                 "3": "paused for review", "4": "stage failed"},
  "setting_flags": {"--no-folder-hints": "inventory.folder_hints"},  // optional: options that only set one setting for a run
  "presets": {"option": "--preset", "command": "preset",           // optional: named finish looks (deepskyproc)
              "file": "astro_presets.json in _tools, or ASTRO_PRESETS"},
  "linear_files": [{"kind": "untouched",                          // optional: pictures left for finishing by hand
                    "of": "The stack", "files": ["linear/stack_linear.tif"], "done": "...", "left": "..."}],
  "settings": [{"key": "section.name", "default": 3.0, "type": "float",
                "help": "one line on what it does",           // optional
                "choices": ["auto", "all", "off"],            // optional: the allowed values
                "min": 0, "max": 5, "step": 0.1, "unit": "px", // optional: the usual range, for a slider
                "depends_on": [{"key": "section.mode", "values": ["ghs"]}]}, "..."]  // optional: what it needs
}
```

A GUI can list tools by `category`, build a settings form from `settings`
(a list to pick from where `choices` is given, `help` beside each setting, and *Ranges and needs* below), and
show stage progress from `stages`. It can leave the options in `setting_flags` out of its option form, because
each has a setting that does the same: AstroProc shows them on its Settings tab only.

**`linear_files`** lists the pictures that a run leaves unstretched, for finishing by hand. `kind` is `untouched` for the stack itself and
`prepared` when some of the finish's steps have been done to it; `of` says what it shows, and `done` and `left` which steps have
been done and which haven't. `files` are paths inside the run's folder, one for each file format, the best first, with `*` for a
name that differs from run to run. `stage`, where given, is the key in `session.json`'s `reused` that names the earlier run
holding the file, for a run that did only its later stages. AstroProc's **Finish it yourself…** and the READMEs' tables are made from it.

### Ranges and needs of the settings

- **`min`, `max`, `step` and `unit`** give the values that usually make sense, for a slider or a hint. They are a guide:
  a tool takes a value outside them unless it says otherwise, and a setting's own words (`"auto"`, null) are always
  fine. A number without them has no usual range worth giving.
- **`names`** is for a setting that takes one of its `choices` or a number in its range: the number that each choice stands for,
  as in `{"off": 0, "light": 0.5, "strong": 1}`.
- **`depends_on`** lists what a setting needs from other settings to do anything. Every condition in it must hold:
  - `{"key": K, "values": [...]}`: setting K has one of these values. When K is a list, it holds one of them, and `[]`
    among the values stands for an empty list.
  - `{"key": K, "not": [...]}`: K has none of them.
  - `{"any": [condition, ...]}`: at least one of these holds.
- A condition about a setting that isn't in `settings`, or of a kind the reader doesn't know, counts as fulfilled.
- `depends_on` tells what the settings alone decide. An option on the command line or a preset can change one of them for
  a run, and a setting can do nothing for other reasons, such as a program that isn't installed.
- Both are optional, so a tool without them works as before. `astrocore.limits` has the helpers to write and to read
  them, and `dev/idle_settings.py` checks a tool's on the sample library.

## Choosing what to process (`list` and `--only`)

A tool can say what a run would process, so a GUI can let you tick some of it:

- `<tool> list --root DIR [--config FILE] [--json]` finds what `run --root DIR`
  would process and writes nothing. With `--json` it emits `run_start`, any
  `progress`, one `items` event and `run_done`; without it, an indented list.
- The `items` event: `{"event": "items", "root": ..., "items": [...]}`, a tree in
  display order. Each item:

  ```json
  {"id": "M42 - Great Orion Nebula/2025-01-03", "parent": "M42 - Great Orion Nebula",
   "label": "2025-01-03", "kind": "night", "detail": "84 frames",
   "done": "2025-01-03_processed-20250104-2130_v1.0.0", "unticked": false}
  ```

  `parent` is null at the top. `done` names the newest run folder with
  results (null if none). `unticked` (optional) means a plain run leaves the
  item out, e.g. planetproc's `process = no`.
- `--only ID` (repeatable; `;` separates several in one value) on `run` and the
  stage commands processes exactly the items named. A parent's id stands for
  everything under it. An id that names nothing is an error (exit 2). Ids are
  `/`-separated names, so they work in a settings profile and on the command line:
  - deepskyproc, cometproc: `<target folder>` or `<target folder>/<YYYY-MM-DD>`.
    With only some nights of a deep-sky target named, its combined picture is
    made from those nights alone (`session.json` lists them, with
    `"nights_chosen": true`). A combined run only continues in a folder made
    from the same nights, and a finish-only run finishes the newest
    integration made from them.
  - eclipseproc: `Solar Eclipse/2024-04-08` (the results folder's name under
    `_processed`) or `Solar Eclipse` / `Lunar Eclipse` for all of a kind.
  - planetproc: a planet (`Jupiter`), a date folder (`Jupiter/2025-01-10`) or a
    capture id. A capture named exactly is processed even if `catalog.csv`
    says `process = no`.
  - solarproc, lunarproc: a folder (`Sun/2026-05-01`), a capture, a mosaic, which brings its panels, or, for
    lunarproc, a colour set, which brings its channels. A capture named exactly is processed as in planetproc.
- `info.choose` (`command`, `option`, `title`, `help`) tells a GUI to offer it.
  AstroProc's **Choose…** button runs the list command on the Run tab's folder
  with the profile's settings, shows the tree with tick boxes, and fills
  `--only` with the fewest ids that select what's ticked. Ticking everything
  clears `--only`.

## Events (`--json`)

One JSON object per line on stdout. Every event has `event`, `tool` and `time`
(ISO 8601), plus `stage` inside a stage and the tool's unit of work (e.g.
`session`) inside one.

| event | fields |
|---|---|
| `run_start` | `stages`, `root`, `out`, and optionally the list of units found (e.g. `sessions`, with their base folders) |
| `stage_start` | `stage`, `total` (int or null) |
| `progress` | `done`, `total`, `message` |
| `message` | `level` (`info` or `warning`), `message`; a warning may add `items`, a list of strings: its separate points (settings, frames, servers ...), each shown on a line of its own (`Reporter.warning(text, items=[...])`). Put the list in `items`, not joined into `message` |
| `stage_done` | `summary` (object), `outputs` (paths; may include `images`, a list of finished image files, and `cover`, the run's main picture), `seconds` (how long the stage took) |
| `review_needed` | `message`, `outputs`; the run then ends with `run_done` status `paused` |
| `run_done` | `status` (`ok`, `paused`, `nothing` or `error`), `outputs` |
| `items` | `root`, `items`: the `list` command's tree (see *Choosing what to process*) |
| `presets` | `items`: the presets that `preset --json` listed, saved, imported or deleted (deepskyproc) |
| `error` | `message`, `stage`; an unexpected error (a crash) adds `traceback`, its stack trace, and `crash_file`, where it was saved (`Reporter.crash(e)`, or `Reporter.crashed(message, trace)` for a trace caught in a worker). A full disk, and a file or folder that can't be written or read, are no crash: the message says what to do, and there is no trace (`events.disk_trouble`) |

Tools may add their own events, e.g. planetproc's `capture_done`, or
eclipseproc's and deepskyproc's `session_start` (`source`, `out`, `date`) and
`session_done` (`status`, `out`). deepskyproc's `session` is
`"<object> <YYYY-MM-DD>"` for a night and `"<object> combined"` (date
`combined`) for the integrate and finish stages. planetproc's combined results (a night's
captures stacked together) are sessions of their own in its process stage, after the captures,
named `<planet>/<night folder>/combined_<HHMM>-<HHMM>` (`..._scales` for those across image scales, `..._derotated` for a night's stacks derotated to one time). `session_start.out` is the folder actually written (the
run's stamped folder). A GUI should ignore event types it doesn't know.

## Exit codes

0 ok · 1 nothing to process · 2 bad arguments/config · 3 paused for review ·
4 stage failed

## Conventions

- Never modify input files. Write only under the shared `_processed` folder (or `--out`).
  Each tool's end-to-end test checks this with `astrocore.untouched`: it records every input
  file before the runs and fails if one changed or a new file appeared outside `_processed`.
- Never overwrite earlier results unless `--overwrite` is given (see above).
- Keep a human-editable record of decisions (e.g. a manifest CSV) that later
  runs respect.
- Write a summary JSON per stage, and a small info JSON per session or capture
  (source path, date, tool version, stages run, what was reused). Paths in
  events are absolute. Report JSON is strict (no NaN; null instead).
- Long work reports `progress` at least every few seconds.
- Finished images: 16-bit TIFF + JPEG, plus 32-bit float TIFF for linear data,
  so a GUI can preview the JPEGs.
- **What changed between runs** (`astrocore.runcompare`, #230): `pairs(processed, before)` pairs each
  new run folder with the last run of the same data from before (or each series' last two runs), and
  `compare(old, new)` lists the pictures whose pixels moved (mean difference over 0.2 % of full scale),
  the JSON and CSV values that moved (over 0.1 %, by key path or cell; times, folders and versions left
  out), and the files new or gone. `sample_data/run_samples.py --compare` uses it after an update and
  writes `_processed/sample_changes.md` and `.json`; anything a tool writes there should keep stable
  names and values for unchanged code, so that only real changes show.
- **Processing history in the pictures** (`astrocore.xmp`, #238): a tool wraps its finish step in
  `xmp.processing(xmp.history(tool, version, step, options, inputs, object))`, and every JPEG and
  16-bit TIFF that `astrocore.render.write_jpeg` / `write_tiff16` write inside it carries that history as
  XMP (`history=` on a call gives one picture its own, as each look does with `xmp.with_look(look)`).
  The packet has `xmp:CreatorTool`, `xmp:CreateDate`, one `xmpMM:History` event (action `produced`,
  the tool and astrocore versions as `softwareAgent`, the step, look and inputs as `parameters`) and the
  `astroproc:` namespace (`https://github.com/mayersjd/AstroProc/ns/xmp/1.0/`): `Tool`, `Version`,
  `AstrocoreVersion`, `Step`, `Look`, `Object`, `Options` (JSON) and `Inputs` (a bag of names).
  Inputs go in by file name only and options whose value is a path are left out, because pictures get
  shared. `xmp.read(path)` gives the history back as a dict. deepskyproc and cometproc write it.
- **Session health report** (`astrocore.health`): every processing tool writes
  `session_health.json` and `session_health.md` beside a night's `manifest.csv` (deepskyproc,
  cometproc, eclipseproc) or in each capture's folder (planetproc, solarproc, lunarproc, also as
  `report.json`'s `session_health`). It lists their paths in the stage's `outputs`
  (`session_health`, `session_health_json`). The JSON: `format` (1), `tool`, `stage`, `kind`
  (`night`, `capture` or `eclipse`), `title`, `session` (times, frame counts; an eclipse whose camera clock is known
  has `camera_clock_ahead_s`, and its times are corrected by it), `groups` (per light
  group: frames, rejected, the clear-sky levels), `summary` (one sentence), `basis` and `findings`,
  each `{"kind", "level": "info", "group", "message", "start", "end", "t_start", "t_end", "frames",
  numbers}` in time order. Kinds: `cloud`, `haze`, `fewer_stars`, `sky`, `trailing`, `soft`,
  `cooling`, `focus_drift`, `gap`, `drift`, `no_dither`, `dithered`, `jump`, `lost`, `seeing`,
  `seeing_trend`, `uneven`. Only reports; a GUI shows `message` and may phrase it. A night's report also has
  `focus` (#233, `astrocore.focus`): per light group with at least 8 measured accepted lights over
  half an hour, `{"group", "frames", "left_out", "span_s", "sharp_px", "median_px", "px_per_hour",
  "r_time", "fit_time", "temperature", "temp_start", "temp_end", "temp_min", "temp_max",
  "c_per_hour", "px_per_c", "r_temp", "fit_temp", "refocus_every_min", "refocus_every_c",
  "step", "steady", "advice", "points"}` (absent numbers left out; `points` are `[t_s, fwhm_px, temp_c,
  used]`; `step` is one jump in star size, `{"t", "from_px", "to_px", "jump_px"}`, taken out before the
  fits), and `focus_chart`: `session_health_focus.png` beside the report, listed in `outputs` as
  `session_health_focus_chart`. The temperature is manifest.csv's `temperature_c`: a Canon raw's
  camera temperature (maker notes), EXIF's AmbientTemperature, or a FITS header's `AMB-TEMP`,
  `AMBTEMP`, `AOCAMBT`, `FOCTEMP`, `FOCUSTEM` or `CCD-TEMP` (the first present, -50 to 80 °C).
- **Capture advice** (`astrocore.advisor`): every processing tool writes
  `capture_advice.json` and `capture_advice.md` beside a night's `manifest.csv` (deepskyproc after
  stacking, cometproc after locate, eclipseproc after the inventory) or in each capture's folder
  (planetproc, solarproc, lunarproc, also as `report.json`'s `capture_advice`: `{"summary",
  "advice"}`). It lists their paths in the stage's `outputs` (`capture_advice`,
  `capture_advice_json`). The JSON: `format` (1), `tool`, `kind` (`night`, `capture` or `eclipse`),
  `title`, `groups` (nights: per light group `exposure_s`, `iso`, `sky_frac`, `frame_noise`,
  `read_noise`, `read_noise_from`, `fwhm_px`, `scale_arcsec_px`), `summary`, `basis` and `advice`,
  each `{"kind", "level", "topic", "group", "message", numbers}`; `level` is `change` (worth
  changing next time), `ok` (fine as it was) or `info`. Kinds: `sub_length`,
  `read_noise_unknown`, `dither`, `sampling`, `comet_motion`, `f_ratio`, `seeing`, `clipped`,
  `dim`, `long_exposure`, `frames`, `frame_rate`, `rotation`, `partial_exposure`,
  `totality_bracket`. `sampling` has `soft`: true when the stars are too large for the seeing or the pixels
  to explain (`factor` is then null). Advice only; a GUI shows `message` and may phrase it.
- **Optics history** (`astrocore.history`): deepskyproc (after stacking) and
  cometproc (after locate) add one row per session and light group to the library's
  `_processed\_calibration\optics_history.csv`. A re-run of a night replaces that night's row (key:
  `tool`, `target`, `night`, `group`), other rows and unknown columns are kept. Columns: `night`,
  `start`, `end`, `tool`, `version`, `target`, `group`, `setup` (the gear setup's name, empty when
  none matched: then `camera` and `focal_mm` name it), `iso`, `exposure_s`, `frames` (accepted
  lights), the accepted lights' medians `fwhm_px`, `fwhm_arcsec` (with `scale_arcsec_px`: measured,
  else the setup's), `elongation`, `stars`, `sky`, and from the shared site file `altitude_deg`
  (the target's median), `moon_illumination` (0-1), `moon_altitude_deg`, `moon_separation_deg`,
  `site` (blank without a site), then `run` (the run folder under `_processed`) and `updated`. The
  run folder gets `optics_history.json` and `.md` (outputs `optics_history`,
  `optics_history_json`, `optics_history_csv`): `format` (1), `tool`, `title`, `csv`, `rows` (this
  night's) and `findings` for its setups, each `{"kind", "level" ("warning" / "info"), "setup",
  "message", numbers}`; kinds `star_size`, `elongation`, `stars`, `steady`. A setup is judged once it
  has 4 nights (a night's light groups count as one: `nights`): its newest 2 against the earlier ones.
  Only reports.
- **Trail report** (`astrocore.trails`): deepskyproc's stacks (`report.json` →
  `trails`) and cometproc's locate (`locate.json` → `trails`, also in `stacks.json`) list the
  satellite and plane trails per frame: `{"mode", "frames", "frames_with_trails", "trails",
  "frames_discarded", "masked_fraction", "fixed_features_ignored", "by_frame": [{"frame", "trails":
  [{"x0", "y0", "x1", "y1", "length_px", "angle_deg", "fwhm_px", "reach_px", "level", "snr"}]}],
  "contact_sheet"}` (full-resolution sensor pixels), and draw them in `trails.jpg`.

## Shared site file

Where you observe from, in one file every tool reads: `_tools\astro_site.json`, or the file named by
`ASTRO_SITE`, which AstroProc sets for every run. AstroProc's **Site** tab edits it; tools only read it,
through `astrocore.site`. The file is not in the repository (it is in `.gitignore`);
`astro_site.example.json` shows the format:

```json
{"version": 2, "locked": null, "sites": [
  {"name": "Royal Observatory, Greenwich", "latitude": 51.4779, "longitude": -0.0015,
   "elevation_m": 45.0, "timezone": "Europe/London"}]}
```

Latitude and longitude are in degrees, south and west negative; `timezone` is an IANA name, a fixed
offset such as `UTC-5`, or `local`. `locked` names the site every tool must use, or is null.

- **Which site a run uses:** the locked site, else the first in the list. eclipseproc picks the saved
  site nearest the frames' GPS, within 25 km (`site.choose`, `site.MATCH_KM`). `--site-name NAME` picks
  a saved site for one run (`site.by_name`).
- **A tool's own site wins.** A tool uses the shared site only when its settings give none (both
  latitude and longitude unset): a site in its settings profile, or given for one run (`--site`,
  `--set`), is used instead. The shared time zone fills the tool's only when the tool has none of its
  own (`local` or unset).
- **API:** `site.get()` (None with no file or no position); `site.fill(section, lat=..., lon=..., h=...,
  tz=...)` for a tool's settings section, whatever its keys are called; `site.load_all()`,
  `save_all()` and `validate_all()` for the whole file. A broken file raises an error naming it rather
  than being ignored.
- **Used by** cometproc and astroplan (`site.*`), eclipseproc (`general.site_lat`, `site_lon`,
  `site_height_m`, `timezone`), and solarproc and lunarproc (`general.site_lat`, `site_lon`, `site_h`).
- **Tests never read the file on the computer they run on:** `run_all_tests.py` and each tool's
  `conftest.py` point `ASTRO_SITE` at a file that does not exist.

## Shared gear file

Your gear lives in one file every tool reads: `_tools\astro_gear.json` (or the file named by
`ASTRO_GEAR`; AstroProc sets it for every run). AstroProc's **Gear** tab edits it; tools only read
it, through `astrocore.gear`. **It is the only source of gear: a tool has no
settings of its own for pixel size, sensor size, focal length or mirroring**, and ignores such
keys in older settings files (with a warning).

- File: `cameras`, `optics` (telescopes and lenses), `accessories` (focal-length `factor`,
  `mirrors`), `mounts` (`tracking`), `setups` (`camera`, `optic`, `accessories`, `mount`, optional
  `focal_mm` for a zoom kept at one length, `locked`, `mirrored`), and `folders` (folder → setup).
  Parts are referred to by `name`.
- A filter's light: `centre_nm` and `bandwidth_nm`, or `bands_nm` for several narrow bands (each `[centre, width]` or
  `[centre, width, peak]`), or `curve`, the name of a transmission curve in astrocore's `data/light_curves.json`.
  `astrocore.curves` turns them, and a camera's name, into the share of red, green and blue that is recorded.
- API: `gear.load()`, `gear.setups(g)` / `gear.resolve(g, name)` (focal length with accessories,
  f-ratio, pixel and sensor size, scale, field, tracking), and `gear.match(g, exif_camera,
  exif_focal_mm, folder)`: a folder override, else a lens setup whose focal length agrees with
  EXIF (5 %, or inside a zoom's range), else a telescope setup whose focal length, with or without
  its accessories, agrees with a FITS header's `FOCALLEN` (5 %; two fitting only without their accessories are left to the image scale), else the camera's locked setup for frames
  with no focal length (`locked`: one telescope setup per camera, forced; an older file's `default` is read as `locked` and rewritten on save), else its only telescope setup, else the candidates
  the image scale chooses among.
- **Choosing.** A processing tool takes `--gear-setup NAME` (`auto` = `gear.match` per night or
  capture). AstroProc's Run tab offers *Auto* and your setups.
- **Gear check.** The tool compares the setup with the data and pauses (exit 3, `review_needed`)
  when they disagree, unless `--gear-confirmed` is given:
  - EXIF and FITS headers: a different camera model; a lens focal length that isn't the setup's; a
    focal length that fits neither a telescope setup's effective focal length nor its telescope's
    own, or none on a lens setup; frames no setup matches (auto); frames
    matching different setups;
  - measured: the image scale (plate solve, or the target's known size or motion) more than 10 %
    from the setup's; the message gives the effective focal length it implies (e.g. eclipseproc's
    Moon radius during totality, cometproc's plate solve or comet motion);
  - measured mirroring (eclipseproc): the pictures clearly mirrored, from the data's own
    geometry, on a setup not ticked `mirrored`. A setup ticked `mirrored` that measures unmirrored
    only warns, and a measurement that can't tell follows the setup.
  The `review_needed` message ends with the resume command including `--gear-confirmed` (and the
  `--gear-setup` used); AstroProc's Continue passes it on. A record of the check goes in the
  session folder (cometproc, deepskyproc and eclipseproc: `gear.json`, and `"gear"` in the night's or
  session's `session.json`; planetproc, solarproc and lunarproc: `"gear"` in each capture's
  `session.json` and `report.json`). Every tool writes it in one layout (`astrocore/gearrecord.py`,
  #335): `{"format": 2, "tool", "choice", "confirmed", "paused_after", "mismatches", "groups": {name:
  entry}}`, with one entry per light group (deepskyproc) or one, `"all frames"`, for a check that covers
  all of a run's or capture's frames. An entry holds the setup (`setup`, `how`, `camera`, `pixel_um`,
  `focal_mm`, `mirrored`, `accessories`, `expected_scale_arcsec_px`, `mismatches`) and what the tool
  measured beside it. A record may also have `"file"` (the gear file read) and `"note"` at its top. So a planet
  capture's setup is `report["gear"]["groups"]["all frames"]["setup"]`.
  Runs made before AstroProc 2.0.0 also have the one entry's keys at the top (`"format": 1`), or their family's older
  shape (no `"format"`); AstroProc reads them all.
- A processing tool with no gear file, or no setups, runs from EXIF and the built-in camera list,
  and says so; it doesn't pause. astroplan, which compares setups, stops and says so.
- **The graphics card** (deepskyproc, #1266). The setting `stack.graphics_card` is `off` or `auto`. With `auto`, each stack's `report.json` has
  `engine`: `{"asked": "auto", "used": "graphics card" | "processor", "card", "driver", "why"}`, with `why` when the processor made it.
  `graphics [--install] [--json]` looks for a card: exit code 0 when one can be used, 1 when none can, 4 when the
  install or the card failed or its answer is wrong.
- The built-in list of popular gear is `astrocore/data/gear_db.json` (each entry with its source). Its `setups` are ready-made ones, for smart telescopes (`gear.add_ready_made`).

Which tools check what:

| Tool | Checked against the gear |
|---|---|
| deepskyproc | After inventory, the EXIF; after stack, each stack's plate-solved image scale. A setup per light group, and each frame's focal length (`stacks/details/focal_lengths.csv`). |
| cometproc | After inventory, the EXIF; after locate, the plate solve or the comet's motion. |
| eclipseproc | After inventory, the EXIF and the Moon's or the Sun's radius against the ephemeris; for a lunar eclipse, the Moon's radius after hdr; the mirroring after composite; each frame's focal length (`focal_lengths.csv`). |
| planetproc | After scan, the camera model and a burst's lens; in process, the planet's disc against the setup's image scale and its size that night. |
| solarproc, lunarproc | After scan, the headers; in process, the disc's size against the ephemeris. |
| astroplan | Compares your setups for each target; `--gear` picks some. |

## How the GUI wrapper (AstroProc) uses this

AstroProc (`_tools\astrogui\`, built by setup into `AstroProc.exe`, `AstroProc.app` or `AstroProc` at
the top of the AstroProc folder; see [the AstroProc window](astrogui/README.md)) contains no tool code. It learns everything from the
tools at run time, so a tool change never needs a GUI rebuild. A tool works fully
in it when:

- **Layout.** It is a folder `_tools\<name>\` with a package `<name>\__main__.py`.
  It runs with the Python set for it in AstroProc's settings, else its own `.venv`, else the
  computer's Python (the `py` launcher on Windows, newest first from 3.13; `python3` elsewhere), with
  its folder as the working directory.
- **`info`.** It works without the heavy imports (import numpy etc. lazily).
  `stages` equal the stage command names, and `review_points` lists the pause points.
- **Options use argparse.** The GUI builds its option form from `run --help`,
  `<stage> --help` and `<extra command> --help`:
  - mark repeatable options "(repeatable)" in their help;
  - use the metavars `DIR`/`FILE` for paths;
  - give `--from` its `choices=`.
- **Other commands.** `info.extra_commands` (title, description, whether `--root`
  is needed) puts them under *Other* in the Run tab. Without it, AstroProc offers
  every command that isn't a stage, `run`, `info` or `init-config`, by name.
- **Settings.** `help` and `choices` in `info.settings` show as the *About*
  column and as drop-down lists in the Settings tab. A setting whose `depends_on` isn't fulfilled is greyed with the
  reason and keeps its value, and a number outside `min` to `max` is marked.
- **Resume command.** The `review_needed` message ends with the exact resume
  command (`... --from X` [`--review`] [`--no-finish`]). The command starts with the Python
  that is running the tool, then `-m <tool>` (`astrocore.clitools.command`),
  because a tool's `.venv` has no command named after the tool. The path is
  relative to the current folder when it is inside it, and quoted when it has a
  space. The GUI's Continue button reads `--from X` from it; without it, it
  takes the stage after the paused one.
- **Cover.** The Results tab shows a run's `cover.json` picture first, marked as the
  run's cover.
- **Stages.** The Results tab's **Stages…** shows a run's `stages.json`: each
  stage's picture and line in order, and the chosen stage's before and after.
- **Outputs.** `stage_done.outputs.images` lists the finished pictures, and
  `session_start.out` is the folder written (used by the GUI's "Show results").
- **Live view.** `info.interactive` (`command`, `protocol`, `title`) names a long-running command
  that reads one JSON request per line on stdin and answers one JSON object per line on stdout
  (first `{"event": "ready", "protocol": ...}`; `astrocore.live` has the part that every such command shares). It is started with `--root <library>` and
  `--config <the profile's settings>`. AstroProc's Planner tab speaks `astroplan/1`, and its Finish tab `adjust/1` (*The tools*, below). Requests are
  `{"id", "op", ...}`, and answers are `{"id", "ok", "result", "messages"}` or `{"id", "ok": false, "error"}`.
- **Choose….** `info.choose` adds the Run tab's *Choose…* button (see
  *Choosing what to process*). The list command's own options don't have to be
  parsed: AstroProc passes `--root`, `--config` and `--json` to it.
- **Settings file.** A file in the tool folder named `<name>*settings*.json`
  (e.g. `cometproc_settings.json`) is offered as a settings profile, except one ending in
  `.example.json`. A tool may ship `<name>_settings.example.json` to show the format; the copy under the
  real name is the user's own, and git ignores it.

The GUI passes settings as a `--config` file holding only the non-default keys,
and always adds `--json`.

A known quirk: a `session_start` sets the finished stages' chips back to pending, since a new
session goes through the stages again. A stage that ran once before the sessions, such as
planetproc's scan, then shows as pending once the captures start.

## The tools

What each tool reports in `info`, checked against the tools themselves (`python -m <tool> info`):

| Tool | Category | Stages | Review points | Other commands | Unit of work (`session`) |
|---|---|---|---|---|---|
| deepskyproc | `deep-space` | inventory, calibrate, stack, integrate, finish | inventory, stack | `list`, `preset`, `adjust`, `refinish`, `graphics` | `"<object> <YYYY-MM-DD>"`, and `"<object> combined"` for integrate and finish |
| cometproc | `comet` | inventory, calibrate, locate, stack, finish | inventory, locate | `list`, `lightcurve`, `adjust`, `refinish` | `"<comet folder> <YYYY-MM-DD>"` |
| planetproc | `planetary` | scan, process | scan | `list`, `file`, `post`, `fit`, `nights` | a capture id, such as `"Jupiter/2025-01-10/<capture>"`; a night's combined results after them |
| eclipseproc | `eclipse` | inventory, calibrate, hdr, composite, timelapse | inventory | `list` | one eclipse session |
| solarproc | `solar` | scan, process | scan | `list`, `file`, `fit` | a capture id, then each mosaic (`"Sun/<date>/mosaic_HHMM-HHMM"`) |
| lunarproc | `lunar` | scan, process | scan | `list`, `file`, `fit`, `earthshine` | a capture id, then each mosaic and colour set (`"Moon/<date>/colour_HHMM-HHMM"`) |
| astroplan | `planning` | plan | none | `sky`, `frame`, `eclipses`, `path`, `highlights`, `moon`, `shoot`, `weather`, `prepare`, `untracked`, `update`, `serve` | a target's name |

- **`list` and `--only`:** every processing tool offers them, with `info.choose`; the ids are described
  under *Choosing what to process*.
- **Changing a finished look:** deepskyproc's and cometproc's `adjust` (`info.interactive`, protocol `adjust/1`) draws the looks of
  one finished picture again with other finish settings. It writes nothing to the library (`save_preset` writes `astro_presets.json`), and reads only the `adjust.npz` that
  the finish keeps in `details/finish` (`finish.adjustable`), and `adjust_lines.npz` behind a dual-band filter. The looks and the groups can differ from picture to
  picture.
  - `open` takes `folder`, a run's folder of finished pictures. It answers `looks` (`name`, `title`, and `made` for the
    run's own, which come first), `size` (the full picture's width and height), `scale` (how much smaller it draws, 0.5 at most),
    `object`, `settings` (the finish settings that the run used), and `groups`: `name`, `title`, `text`, `looks` (the only looks it changes; none: all), `recipe`, and its `edits`. An edit has a
    finish setting's `key`, a `label`, a `help` line, its `value` in this run, the setting's `type`, `min`, `max`, `step`, `unit`,
    `choices` and `depends_on`, as in `info.settings`, and `words` (what each choice is called). One with `slow` takes more than a moment to
    draw: a view waits until the user asks for it. One with `unseen` changes a new finish and not the drawing.
  - `draw` takes `look`, `set` (the changed settings, `{"finish.saturation": 1.5}`), `width` (how wide the view is), `format`
    (`png`, or `bmp`, which is larger and quicker to write and read) and `draft` (true while a slider moves: the picture may
    then be a little off where that is quicker). It answers `image`, a file in a temporary folder, its `width`, `height` and `scale`, and the `seconds` it took. It is half the full size, or
    a half, a quarter and so on of that when the view is smaller. The files of the last 6 answers are kept.
  - `presets` answers `presets`, the tool's finish presets: `name`, `builtin`, `set` (what each sets among the picture's edits) and `unseen` (its
    settings that aren't edits). `save_preset` takes `name`, `set` and `replace`, and keeps what in that look differs from the tool's defaults:
    `saved`, or `exists` when the name is taken and `replace` isn't true. `open`'s `presets` says whether the tool has them.
- **Finishing an earlier run again:** deepskyproc's and cometproc's `refinish --run FOLDER --set finish.KEY=VALUE` makes that run's pictures
  again with its own settings and the changes, in a new run folder beside it. FOLDER is a run's folder, or for deepskyproc also one of its
  folders of finished pictures for that one alone. It needs `settings` in the run's `session.json`, and exits with 2 without them.
- **Live view:** astroplan's `serve` (`info.interactive`, protocol `astroplan/1`). Its `hello` lists the `filters` to
  preview (`name`, and `mine` for the gear file's), and its `frame` takes one as `filter`, as the command takes
  `--filter NAME`. `frame.json` then has `filter`: what it passes at the lines (`lines`, `lamps`), the shares the
  camera's colours keep (`nebula_rgb`, `starlight_rgb`), those of all three together (`nebula`, `sky`), the `text`,
  and the `picture` (null when the filter's curve isn't known).
- **Extra events:** planetproc, solarproc and lunarproc send `capture_done`. Its statuses include `ok`,
  `failed`, `no_target`, `gear_check` (held by the gear check) and, for solarproc and lunarproc,
  `handoff` (a capture taken during an eclipse, left to eclipseproc).
- **Settings profiles:** a tool's `<name>_settings.json` in its folder, where the user made one (from
  `<name>_settings.example.json`, where the tool ships it).
- **Each tool's guide** says what it does; its *how it works* page says why.
- **Tests:** `run_all_tests.py` runs every tool's tests, each with its own Python; eclipseproc's
  `tests/interface_check.py` checks this interface end to end.
- **An open idea:** one gallery (`index.html`) covering every tool's results.

## References

1. <a id="ref-astrocore-layout"></a>Code: [`astrocore/layout.py, group`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L45) and [`at`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/astrocore/layout.py#L75). Test: [`astrocore/tests/test_layout.py`](https://github.com/mayersjd/AstroProc/blob/5f598158aa01f1cd5a990a55eb6fdaa455ff144f/_tools/astrocore/tests/test_layout.py).
