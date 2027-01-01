# The AstroProc window

AstroProc is the window that runs every processing tool in the suite: deep sky, planets, comets,
eclipses, the Sun, the Moon, and the planner. In it you pick a tool and a folder, watch the run, check
what it found at the review points, browse the results, and keep your gear, your site and your
settings in one place. This guide goes through the window part by part.

To install AstroProc, see [Install](../docs/INSTALL.md); to get going, the
[user guide](../docs/USER-GUIDE.md). How AstroProc finds and runs the tools, how it is built, and its
tests are in [Developing the AstroProc window](DEVELOPING.md).

## The tool list

The tools AstroProc found are listed on the left, each with its version. Pick one and the tabs follow
it. A tool in red needs attention, and the Run tab says why and what to do. Usually it is one of two
things [[1](#ref-astrogui-discovery)]:

- **Its Python is missing packages:** click **Set up environment…**. AstroProc makes the tool's `.venv`
  and installs its requirements with the one-click setup beside the tools folder, or with the
  computer's own Python if there is none.
- **It doesn't follow the shared interface yet:** it has no `info` command. See the
  [tool interface spec](../astro-pipeline-interface.md).

**A downloaded release** comes with the window but no tool set up. When AstroProc starts and some tools
have no `.venv`, it offers **Set up all tools**: one run in the queue that sets every tool up. It asks
once each time AstroProc starts, with **Set up now** and **Not now**; answer **Not now** to set tools up one by one later [[2](#ref-astrogui-main_window-offer_setup_all)].
While the set-up runs, the Run tab says that the tools are being set up, instead of asking for a click.

**The menu bar** has **File** (Add photos…, Library overview…, AstroProc settings…, Quit), **View** (Focus on the run, Night mode),
**Tools** (Check setup, Disk use…) and **Help** (User guide, Take the tour, Update AstroProc…, About AstroProc). At its right end it names the photo library, shortened in the
middle when the window is narrow; hold the mouse over it for the whole library and tools paths.

**After an update by hand**, start AstroProc again: it reads the tools when it starts. **Update AstroProc…** in the
**Help** menu does the whole of it (see *New versions*). Updating a download or the source by hand is in [Installing AstroProc](../docs/INSTALL.md#updating-the-download).

**Greyed out:** a control, setting or tab that makes no sense for what is selected is greyed, not
hidden. Hold the mouse over it for the reason [[3](#ref-astrogui-grey_check)].

## The Run tab

**Choose library…** opens the photo library chooser, starting in your Pictures folder, when no library has been set.
Its **How to arrange it…** button, and the link in AstroProc settings, open *Library folders* in the help.

- **Folder:** the whole photo library, since each tool finds its own material, or one folder inside
  it. **Choose…**, for tools that offer it, lists what the tool finds there with tick boxes and each
  item's newest results; OK fills the tool's `--only` option with what you ticked [[4](#ref-astrogui-choose)].
  **Whole library** sets the folder back to the photo library so the tool can find everything it recognizes.
  **Recent** lists your favourite folders and the last ten folders you ran or queued, and marks the folder
  in the box as a favourite (or takes it off); **Choose…** then lists what is in the one you pick. The
  lists are kept between starts.
  **Add photos…** copies photos from a camera card or another folder into the library; see below.
  A folder dragged from the file manager and dropped anywhere on the window becomes the folder, ready for
  **Run now** or **Add to queue**; a file, more than one folder or a web link is refused, with a line in
  the status bar saying why.
- **What to run:**
  - all stages, optionally starting at a later one (`--from`);
  - pausing at the review points (`--review`, on by default);
  - one stage only;
  - **Other:** commands outside the stages, such as planetproc's `post`. Their options come from their
    `--help`.
- **Workers** and **Overwrite the newest results:** off by default, so every run makes its own folder
  and keeps the earlier ones.
- **Gear setup**, for tools that take `--gear-setup`: one of your setups from the Gear tab, or *Auto*,
  which matches each night by its camera, lens and folder.
- **Tool options:** built from the tool's `--help`, such as `--target`, `--site` or `--session`.
  Several values for one option are separated by `;`. A command that takes files, such as
  **Process one capture file**, has a field for them with **Browse…**. An option that only changes one of
  the tool's settings for a run, such as lunarproc's `--colour` or planetproc's `--drizzle`, isn't here:
  it's on the Settings tab, where profiles keep it, and the **Settings** box under the options names each
  one. A value you gave one of them here in an earlier version is named there too, as no longer passed,
  until you press **Forget** [[5](#ref-astrogui-run_panel)].
- **Extra arguments:** anything else, as on the command line, such as `--set finish.sky_level=0.12`.
- **The command line** that will run is shown at the bottom of the form.

**Run now** starts the run; **Add to queue** queues it. They sit in a bar below the form, so they stay in
view however far the form scrolls. While a run is going, **Run now** is greyed:
add the next run to the queue instead. AstroProc remembers the last choices for each tool [[5](#ref-astrogui-run_panel)].

**During a run** the form folds away; the title, **Add to queue** and **Run now**
stay. **Show options** brings the form back to change it and queue another run, and picking another tool
in the list shows its options too. The form comes back by itself when the run ends. **View ▸ Focus on the
run** (**Ctrl+Shift+F**) also hides the tool list, opens the full log and gives it most of the window. The tabs stay, so
the **Queue** tab and **Add to queue** are a click away; press **Ctrl+Shift+F** again for the tool list. The
focus view ends by itself when the queue has finished, but not at a pause for review.

When an earlier run finished with the same inputs, settings and versions, and its results are still
there, **Run now** and **Add to queue** ask first and name that run's folder. **No** queues nothing and
shows the earlier results in the Results tab. The inputs count as the same when the folder has the same
files, sizes and newest file time; workers, review points, the profile's name and the title don't count.
**Overwrite the newest results** is never asked about.

### Guide me

The first time you use a tool, the Run tab asks a few questions in place of the form. **Guide me** at the top brings them back at any time, and
then asks first what you photographed, to pick the tool [[6](#ref-astrogui-guide)].

1. **Where are your photos?** The photo library, or one folder in it. The page says what the tool finds there, such as "M42: 3 nights, 214
   frames", and **Choose…** ticks some of it. When it finds nothing, it says what the tool looks for.
2. **How do you want to finish the picture?** Nothing is chosen for you the first time.
   - **I'll finish it in AstroProc:** the picture opens in the [Finish tab](#the-finish-tab) when the run is done. For deep-sky and comet
     pictures.
   - **I'll finish it in another program:** the run's linear file is shown, for Siril, PixInsight, GIMP or the like. Deep-sky and comet runs
     then leave out their own finish (`--no-finish`); the other tools make their finished picture too.
   - **Do it for me:** a finished picture, as every run without questions makes. You can still change it later.
3. **Do you want to check the frames first?** **Yes** pauses the run at its review points (`--review`). **No** lets the tool decide.

Below them, **What will happen** says it in words, with your gear and site as found, and how long it should take when earlier runs tell. A gear
or site that isn't set doesn't stop you. **Start** and **Add to queue** are the form's own.

The answers fill in the form. **Show all options** shows it, and the questions don't come back by themselves for that tool. A line above
the form then says what you chose, with **Change…**. A tool's first questions start from what you answered for the last tool, where the tool
offers it. A tool that has run before isn't asked about by itself, and the planner has no questions.

**When a run that you finish yourself is done,** its picture opens. It never opens over another run, a queue that goes on, or a picture that is
open in the Finish tab: then the run says **Ready to finish** in the Queue tab, and a button in the panel below the tabs opens it
[[7](#ref-astrogui-ending)]. A run of several targets shows the list of their pictures.

### Add photos

**Add photos…** in the Run tab copies photos into the photo library, into the folders the tools look
for. You choose the files and say what they are (lights, darks, flats, bias or dark flats) and the
target's name. It copies them into `<target>/<night>/`, and darks, flats and bias into `Darks`, `Flats`,
`Bias` or `Dark Flats` under that. The night comes from each file's time, from noon to noon as the tools
count nights [[8](#ref-astrocore-frames-night_of-2)], or you give one night for all of them.

- Your files are copied, never moved or changed.
- A file already there with the same content is skipped; a different file with the same name gets a
  new name, such as `IMG_0001 (2).CR2`. Nothing is overwritten.
- It checks the free space first. **Stop** leaves no half-copied file, and **Copy** again picks up
  where it stopped.

The Run tab's folder is then the target's, ready to run.

### Library overview

**File ▸ Library overview…** lists the folders of the photo library that the tools would process, each
with its state:

- **never processed:** no run of the tool has made results from it;
- **processed:** its newest results come from this version;
- **made by an older version:** a changelog entry after the version that made its results says
  **Results change:**, in the tool's changelog or in astrocore's. A newer version alone doesn't count, since
  most releases change nothing in the results. The **Why** column names the releases;
- **started, not finished:** a run started there has no results yet: it failed, was stopped, or waits for
  review.

Each tool's own list of what it would process gives the folders, and each run is matched to its folder by
what it recorded (its photo folder, target and night), so a folder that was renamed is still found. Results
from before every changelog section said whether results change, and runs from before a run recorded its
astrocore version, can't be judged that way: the **Why** column says so. It reads the library and
`_processed` and changes nothing.

**Process what is new…** shows the folders, and asks before it adds one run of each tool to the Queue,
for its never-processed folders. Folders made by an older version go in only when you tick them. The runs
start when you start the queue.

## Review points

When a run pauses, for example deep-sky processing after sorting its frames, a yellow banner shows. It
says first that **Continue** is all that's needed if the results look right. Then comes the tool's message
on what you can change [[9](#ref-astrogui-queue-continue_job)]:

- **Open review folder**, or **Look at it in Results:** the contact sheets, `manifest.csv` and the other
  files to check. Double-click a CSV in Results to open it in AstroProc's file viewer, where you can edit
  and save it; **Open externally** there takes it to your spreadsheet program.
- **Continue** runs from the next stage, and pauses again at the next review point.
- **Continue to the end** doesn't pause again.
- **Cancel** ends the run where it stopped, after asking. What it wrote so far stays.

**Cancel** also works at any moment of a running run, including while the tool is still starting
[[10](#ref-repo-cancel-at-start)]. The run's last line then says it was stopped with Cancel.

A gear check that disagrees pauses the same way, with what disagrees, such as "the effective focal
length is about 800 mm". **Continue** carries on with the setup.

## The Settings tab

Every setting the tool reports, with its default [[11](#ref-astrogui-settings_panel)]:

- The **About** column says what each setting does, and settings with a fixed set of values are drop-down
  lists. Changed values are **bold**, with a **Reset** beside each that sets it back to its default (unsaved,
  like **All defaults**). **All defaults** sets every setting back to the tool's default at once; nothing
  is saved until you **Save**, and **Revert** brings back what was saved. **Only changed** and the filter
  box, which also searches the descriptions, help you find a setting; beside it, how many settings are
  shown out of all of them.
- A setting that does nothing because of another one is greyed, and says which on hover and in the line under the
  table: `finish.ghs_b`, for example, counts only when `finish.stretch_method` is `ghs`. It keeps its value and
  comes back as soon as the other setting allows it [[12](#ref-astrogui-settinglimits)].
- A number outside its usual range is marked, with the range beside it. That is a hint: the run uses the value as it is.
- How the tool does its work, every run, is here; what to process and how this one run goes is on the Run
  tab. A setting the tool's command line also takes as an option, such as lunarproc's `finish.colour`
  (`--colour`), is set here only.
- A run uses the form as it is, unsaved edits included. Only what differs from the defaults goes to the
  tool, as a `--config` file.
- **Profiles:** *Defaults*; the tool's own settings file, `<tool>_settings.json` in its folder, if you made
  one (some tools ship `<tool>_settings.example.json` to copy); and your own profiles, kept in
  AstroProc's data folder (`%APPDATA%\AstroProc\profiles\<tool>\` on Windows). **Save as…** makes a
  profile, and **Import…** turns any config file, such as one from `init-config`, into one.
  **Show file** reveals the profile in your file manager; **Delete** removes it after confirmation.
- **Export…** saves the settings shown as a file (the ones changed from the defaults, marked with the tool), to
  keep or to take to another computer, where **Import…** makes a profile from it. An imported file is checked
  first: a value that doesn't fit its setting (text where a number goes, say) is named and nothing is
  imported, and a file exported from another tool is asked about.
- If a tool drops a setting, the profile still opens: that setting is listed and left out of runs.
- A profile edited by hand that has a value of the wrong type (text where a number goes, say) still opens: the
  value is named under the settings and its field is red, and runs use the default until you fix it or press
  **Reset**.

## The Queue tab

- Runs go one at a time, in order; **Start queue** runs them all.
- A run that pauses for review stays *Paused* until you **Continue** it, and the queue moves on to the
  next run.
- **Run selected next**, the arrows to reorder, **Run again** and **Log**. Click a run to see its log;
  right-click it to open its log, copy the log's path or show it in its folder.
- **Clear finished** takes finished runs off the list but keeps runs paused for review.
- Each running and queued run shows how long it should take, as "about 40 min", and the line under the
  buttons says when the queue should end. The estimate comes from earlier runs of the same tool that ran
  whole and finished (not cancelled, failed, paused for review or started at a later stage), allowing for
  the size of the input; time spent paused doesn't count. A tool with no such run yet shows no estimate,
  and then the queue's end isn't given either [[13](#ref-astrogui-runnotice-estimate)].
- When a run finishes, pauses for review or fails while AstroProc isn't the window in front, a desktop
  notice says so, with the tool and the target's name (never a folder's path, since it can show on a locked
  screen). A queue that runs by itself gives one notice at its end; a pause or a failure always gives one.
  Clicking the notice brings AstroProc forward. **Show a desktop notice when a run finishes, pauses for
  review or fails** in AstroProc settings turns it off. Where the desktop has no notification area (some
  Linux desktops), AstroProc only asks the system to flag its window, as before [[14](#ref-astrogui-runnotice-notice)].
- While a run is going, AstroProc keeps the computer from sleeping (the screen can still turn off), and
  lets it sleep again when the run ends. Where it can't, the run's log says so at the start.

Closing AstroProc stops a running job; queued runs are kept for next time [[15](#ref-astrogui-queue-queuecontroller)]. At the next start, AstroProc
offers to run the stopped run again from the start, first in the queue, and to carry on with the queue if it
was running. Nothing starts until you say yes, and it asks once; **Not now** leaves the runs in the Queue tab,
where **Run again** runs the stopped one.

## The Results tab

**Open folder** at the top of the Results tab opens the folder shown in your file manager, and **Copy path**
puts that folder's full path on the clipboard, to paste into a bug report or another program. If no library
was chosen or no results exist yet, the tab says why there is nothing to show.

All results are in one place, `<photo library>/_processed`, by object and date; each run is a folder
stamped with its date, time and version [[16](#ref-astrogui-runs-find_runs)].

**Gallery** and **Folders** at the top switch between two views of the same runs, and the tab opens on the
one you used last.

- **Gallery** shows one tile per session: a target on one night, or one capture. A tile is about 200 px,
  with the session's cover picture and its target, date and tool under it. Runs of the same session again
  show once, by the newest; right-click a tile for its earlier runs. **Show** filters the tiles by tool, by a
  part of the target's name, and by year, month or day (`2026`, `2026-11`, `2026-11-12`). Double-click a
  tile, or press Enter, to see its newest run in Folders.
- **The cover** is the picture you chose, else the one the tool named as the run's cover, else the tool's
  usual main picture (the finished JPEG for deep sky and comets, the corona for an eclipse, the final
  picture for the planets, the Sun and the Moon, `best_night.png` for the planner), else the largest JPEG
  in `finished`. In Folders, right-click a picture to copy it (**Copy picture**, to paste into a message
  or another program), copy its path, show it in its folder, **Export for posting…** (below), or pick **Use as cover** to show it on its
  session's tile; **Reset to automatic cover** undoes it. Your choice is kept in AstroProc's settings, relative to
  the photo library, so it survives moving the library, and nothing is written into `_processed`.
- **Export for posting…**, in a finished picture's right-click menu and the picture viewer, saves a JPEG sized
  for sharing (1080, 2048 or 4096 pixels on its longest side, or a number you type; never enlarged, and
  sharpened lightly after shrinking) with an sRGB colour profile, in a folder you choose (never inside
  `_processed`; remembered for next time). Beside it is a caption written from the run's reports, to edit
  and **Copy caption**: the target, the camera and optics, the total exposure and frames, the dates, the
  tool and its version, each only when the reports say it. The site, its coordinates and every file and
  folder name are left out of the caption; the picture carries only the tool, its version and the target,
  with no EXIF or GPS [[17](#ref-astrogui-postexport)].
- **Folders** is the folder tree, Latest runs, and a run's summary, note, pictures and files, as below.

- **Latest runs** lists the newest runs of every tool, newest first. When a run ends, **Show results**
  in the status bar opens its folder.
- **This run produced** says when the run was made and with which version, how many pictures it made,
  its other files, its size, how long it took, stage by stage, how many gear warnings it gave, and
  which light groups had only a synthetic flat (approximate, `calibrate.synthetic_flat`).
- **Your note**: **Add note…** keeps a note of your own on a run, such as what you changed or how it came
  out, in `note.txt` in the run's folder. It shows under the summary and in the Latest runs list's
  tooltip; **Edit note…** changes it, and an empty note removes it.
- **Star run** stars a run you want to keep, such as the best of several tries. The star is
  kept in `starred.txt` in the run's folder, so it goes wherever the folder goes, and Latest runs marks the
  run. **Starred only** above Latest runs lists every starred run, however old; press **Starred** to take a
  star off.
- **Adjust** opens the run's finished pictures in the [Finish tab](#the-finish-tab), with sliders for what
  makes their look. It is greyed, and says why, for pictures that can't be changed there.
- **Finish it yourself…** lists the run's linear pictures, which are the ones to open in Siril, PixInsight, GIMP and the
  like, one card for each: whether it is untouched, what has been done to it, what is left to do, and its files. **Show in folder** shows the chosen one in your
  file manager, and **Copy path** copies where it is. A run that only finished an earlier stack again lists that stack too [[18](#ref-astrogui-linear)].
- **Compare…** opens the run shown beside another run of the same target, in one window.
  On top are a picture of each, over each other with a line between them: drag the line, or the slider
  under it, to see more of one or the other. **Side by side** puts them next to each other instead. Each
  run starts on its cover, and the other run on its picture of the same name, so the same look is
  compared; the lists above pick another picture of either run. Below are the settings that differ, with
  both values: a deep-sky finish's look options (the stretch, the noise reduction, the star colour, the
  pictures made) and the settings a lucky-imaging run changed from its defaults, as each run's
  `report.json` recorded them. A run that recorded none, such as a single night's deep-sky stack, says
  so. In the gallery, a tile's **Compare with another run…** does the same for its newest run.
- **Why the picture looks like this** shows, for a deep-sky or comet run, what the finish's picture check
  found in each finished picture (`diagnosis.json`): a clipped black point, a gradient or banding left, a
  colour cast in the sky, bloated or soft stars, with the `finish` setting to change and to what. A check
  that found nothing shows no box. **Finish again with these…** adds a run from the finish stage to the
  Queue, with the Run tab's settings for the tool and the settings the check names on top; it shows them,
  and asks first. A setting that two pictures of the run want set differently is left out, and named. The
  run makes a new run folder, from the same integration, and leaves the pictures you have as they are.
  **Open report** opens `diagnosis.md`. How the check decides is in
  [deepskyproc's How it works](../deepskyproc/HOW-IT-WORKS.md#why-the-picture-looks-like-this).
- **Stages…** shows the run stage by stage, from the record the tool kept of
  them: the picture after each stage in the order they ran, with a line on what the stage did, and the
  chosen stage's before and after side by side. A stage that made no picture says so. Double-click a stage
  to open its picture.
- **Finished, Linear, Details and Everything:** a run's files in three groups, as its folders have them: the
  pictures to keep and share; the stacks before any stretch, to finish yourself; and what is there for checking how it went, such as
  previews, plots, calibration and reports. Each tab says how many it has, and the one you choose stays for the next run. An older run,
  which has no such folders, is sorted by its files' names and stays as it is on the disk [[19](#ref-astrogui-outputs)].
- **Thumbnails** show every picture of the group in the folder and below it, with what it is, its file name, and which focal length or run
  it is from when there are several. The run's cover, the
  picture the tool chose to show what it made, comes first,
  marked *(cover)*. Double-click one to
  view it in the file viewer: the mouse wheel zooms, and the arrow keys step through the pictures. On a
  contact sheet, pointing at a frame shows its class and why it was rejected, from the run's
  `manifest.csv`, so a class you changed there shows as it now is. On a finished deep-sky or comet picture with a plate
  solve, a click on an object rings it and says what it is: its name, type, size and magnitude, and its place in the
  sky [[20](#ref-astrogui-chartobjects)].
- **Other files**, under the thumbnails, lists the group's files that aren't pictures, with an icon for each kind and what it is. Double-click one,
  or choose it and press Enter or **Open**, and it opens in the file viewer. **Show in folder** shows it in your file manager.
  A right-click has both, and **Copy path**.
- **The file viewer** opens pictures and other files in one window, with a tab for each file [[21](#ref-astrogui-file_viewer)]. A 16-bit or 32-bit TIFF and a FITS picture
  are stretched to show their faint parts, and a FITS file's header and parts show beside it (a
  compressed or multi-part file too). GIFs and MP4 videos play. JSON shows as a tree, with its raw text a
  click away. Markdown and HTML are shown as pages, and text and logs have Find (a log opens at its end).
  SER videos and NPY and NPZ arrays get a short summary. A CSV is a table that sorts by a click on a
  column heading, and **Save** writes only the cells you changed: the file keeps its columns, order,
  encoding and line endings, and a copy of it as it was goes to `<name>.csv.bak`
  [[22](#ref-astrogui-fileview-save_csv)]. A CSV in a run that is still writing opens read-only and says so, and
  one changed on disk since you opened it asks before it is saved over. A file over 200 MB asks before it
  loads. Every tab has **Open externally**, **Show in folder** and **Copy path**, a picture also **Copy
  picture** (the picture as it is shown), and **Ctrl+W** closes it.
- **Gear** shows the gear a run used, as its tool recorded it: the setup and how it was matched, the
  image scale it gives and the one measured, each frame's focal length, and anything that disagreed
  [[23](#ref-astrogui-gearinfo-summary)]. **Open record** opens the record; **Focal lengths** opens the per-frame list.
- **Optics history** charts each gear setup's deep-sky and comet nights: star size, roundness, star
  count, sky level, the target's altitude and the Moon. Once a setup has 4 nights, its newest 2 are
  compared with the earlier ones, and a change is flagged above the chart [[24](#ref-astrocore-history-recent)].
- **A `Results` link** at the top of the AstroProc folder opens the same `_processed` folder from your
  file manager, wherever the photo library is [[25](#ref-astrogui-resultslink-ensure)].

## The Finish tab

Here you change the look of a finished deep-sky or comet picture with sliders, and see each change at once. What you save is a
new picture; the ones you have stay as they are.

- **The list** holds the runs whose pictures can be changed, newest first. Double-click one, or choose it and press **Adjust
  this picture**. **Adjust** in the Results tab opens the run shown there, and **Back to results** then returns to it.
- **Which runs:** the sliders draw from a copy that the finish keeps in the run's `details` folder (`adjust.npz`), and AstroProc 2.0
  is the first to keep it. The tab says how many finished runs were left out for want of it: run the tool's finish stage again
  for those. A deep-sky night's own run has no finished pictures, so it isn't listed: they are in the target's combined run. The
  other tools' pictures can't be changed here yet.
- **The sliders:** for deep-sky pictures the brightness, the colour and the local contrast, for a comet also its stars and
  its bright coma. Noise reduction is there too, but shows only in the picture that you save: at half size, most of the noise is averaged
  away. One that does nothing for the look shown, or with the others as they are, is greyed and says why. Click on a slider to move its
  handle there, or drag it; the arrow keys go by one step. The small mark shows the run's own value.
- **Recipes** stand under them: ways of working from processing guides, each with the few sliders that it needs. For
  deep-sky pictures there are *Faint detail*, *Bright cores*, *Nebula and stars apart* and *Smaller stars*, and *Narrowband colours*
  for a mono camera's narrowband pictures and a dual-band filter's. That filter's own picture of the two lines is in the list of looks.
  A setting that takes a while to draw, such as taking the stars out with StarNet, waits until you press its **Apply**.
- **Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z or Ctrl+Y) go through your changes one by one. Moving a slider is one step, and so is
  **Reset all**, which puts every slider back to the run's value. The round arrow beside a slider does that for one.
- **Show before** shows the picture as the run made it, until you press it again or change something.
- **The preview** is drawn by the tool at half the picture's size, so its finest detail and its noise can differ a little
  from the full picture's. While a slider moves, it can be smaller and softer for a moment, so that it keeps up; it is drawn in full
  once the slider rests. The wheel zooms, and a drag moves the picture. The list at the top picks the look, also one that
  the run didn't make.
- **Save picture** makes the picture on show at full size with your changes, in a run folder of its own. The tool finishes it again from
  the stack that this run was finished from, so it takes about as long as the finish stage; the **Queue** tab shows how far it is,
  and **Show in results** opens it. With a look that the run didn't make on show, it makes that look too.
- **Presets…** (deep-sky pictures) lists the tool's looks that have a name. **Use this preset** moves the sliders to one, as a single
  step for **Undo**, and **Save as a preset** keeps the look on show under a name. A run takes a preset too, with the tool's *Preset* option on the
  Run tab.
- **Use on other results…** gives your changes to other runs of the same tool: tick them, and **Add to the queue** adds a run for
  each that finishes it again. Each keeps the rest of its own settings.

## The Planner tab

A live view of the planner, astroplan [[26](#ref-astrogui-live-liveclient)]:

- The first time you open the tab, AstroProc starts the planner with your photo library and its settings
  profile, and keeps it running. It starts it again when you change the settings, or when you click
  **Restart**.
- What's up, Target and Eclipses need your observing site. Until one is set they are greyed, and a line at the
  top of the tab says so, with **Open the Site tab**. Framing works without a site.
- Pick the night, the gear setups to compare, and *Work offline* if you have no internet: a mark in *Kind* then shows the
  targets that need it. **Prepare for a trip…** fetches ahead what a place without internet will need: pick the nights,
  places and targets, press **Check** to see what is ready, and **Prepare** to fetch the rest. Then use the views:
  - **What's up:** the whole night, or one moment with the time slider. A ranked table, a sky map,
    altitudes through the night, events such as meteor showers and eclipses, and the selected target's
    details. Double-click a target to plan it. **Field** keeps only the targets that fit your best setup's
    field (a tenth of its short side up to all of it), that need a mosaic (or fit, or need up to 4 panels), or
    that are too small for it; the list changes at once, and AstroProc remembers the choice.
    **Plan the selected target** does the same as double-clicking: it opens the Target view with its best nights.
    The **Weather** page, beside the sky map, has the night's forecast hour by hour and in words, once you tick
    **Get the weather forecast**. Until then nothing is sent. It comes from Open-Meteo, a service that is free for
    non-commercial use only, which gets your site's position, rounded to 0.1 degree. **Compare sites** asks for your
    other saved sites too.
  - **Target:** a target's nights, plan, best-night chart and field with your setups. **Recent**, beside
    **Plan**, plans one of the last ten targets you planned again. When your site
    has a horizon profile (the Site tab), a *Behind horizon* column shows the hours it hides.
    **Frame this target** opens it in the Framing view with the gear setups' fields over the sky image.
    **Print…** makes a PDF of its best night to take outdoors, and opens it in your PDF viewer.
  - **Eclipses:** the eclipses ahead, with a chart of each one you can see. **Where to go** shows the selected eclipse's
    path on a map. Type a place there (`Luxor=25.69,32.64`, or a saved site's name) and press **Add** to compare it with
    others: how long totality lasts, when, how high the Sun is, and how far the centre line and the limit are. **Plan this
    place** makes the shooting plan for the selected one with your first ticked gear setup. The place isn't saved as a
    site. **Print…** makes the shooting plan as a PDF, for your site or for the place selected in **Where to go**. It asks
    for the paper, A4 or US Letter, and leaves the coordinates off unless you tick them.
  - **Highlights:** the coming weeks (**Look ahead**, 45 days at first) from the night chosen: close pairs of
    the Moon and the planets, oppositions, Mercury's and Venus's greatest elongations, meteor shower peaks,
    eclipses and comets forecast to be bright, each saying whether and when you can see it from your site in
    the dark; a tick marks the ones you can. **Plan this**, or a double-click, plans a planet, the Moon's
    partner or a comet from that night in the Target view, opens What's up on a meteor shower's night, or the
    Eclipses view for an eclipse.
  - **Moon:** type a crater, valley, range or sea of the Moon for the coming times it is well lit from your site,
    or leave the box empty for what is on the Moon's day-night line on the night chosen. A picture of the Moon,
    north up, marks them.
  - **Framing:** a target over a colour sky image with every setup's field; turn the camera, and set the
    panels and overlap of a mosaic. The first look at a field downloads its image; after that it is
    kept. **Use the best angle** turns the camera to the angle that covers the target with the fewest panels.
    Pick a **Filter** (yours come first, then the built-in list) and *With a filter* shows what it does to the
    target's colours, over the filter's light curve.
- **Update comet/asteroid lists** downloads the current orbit lists from JPL without waiting for the daily refresh.
- **Save to library** queues the planner's ordinary command, so the result is kept in
  `_processed/_plans` like any other run.

How the planner works is in [the planner's guide](../astroplan/README.md).

## Night mode

**View ▸ Night mode** (Ctrl+Shift+N) turns the whole window red on black, for using AstroProc at the telescope,
the Planner most of all. Everything AstroProc draws is red only: text, icons, charts, sky charts and pictures,
dialogs, menus and tooltips. A lighter colour becomes a brighter red, and backgrounds stay close to black so that
text can be read. Statuses are told apart by their icon and word, as always. Ctrl+Shift+N again turns it off and
gives back the window as it was. The keys work in every AstroProc window, with a dialog open too. It is off each
time AstroProc starts.

- **Still too bright?** Turn the screen's own brightness down. AstroProc keeps its text close to full red, because red on
  black is hard to read when it is darker.
- **Judge finished pictures with it off:** in night mode they are red too, and the Results tab says so.
- **Not covered:** the window's title bar and the system's own file pickers belong to your system, not to
  AstroProc, so they keep their colours. Menus show no icons while it is on.

## Disk use

Runs are never overwritten, so `_processed` only grows. **Tools ▸ Disk use…** shows where the space went: each
target with its runs, largest first, the `_` folders (the plans, and the calibration library with the downloads),
how much each tool's runs take, and the free space on the disk. Starred runs and each night's newest run are
marked. **Show in folder** opens the selected target's or run's folder, so you can clear up yourself in your file
manager: AstroProc never removes a run.

Links are never followed, so nothing is counted twice: a symbolic link, a Windows junction and AstroProc's own
`Results` link are left out, and a folder or hard-linked file reached twice counts once. Measuring runs in the
background, with **Cancel**. When a folder couldn't be read, or the measuring was cancelled, the figures are said
to be short.

## The Gear tab

Your gear, in one file every tool reads [[27](#ref-astrogui-gearlib)]:

- **Cameras, Optics, Accessories, Filters and Mounts:** pick a model from the built-in list and press
  **Add**, or **Add custom** and type the numbers in. The list holds 205 cameras, 268 telescopes and lenses, 106 accessories, 125 filters and 62 mounts, each with the page its numbers came from [[28](#ref-astrocore-gear_db)].
  Type any words of a name to search it, in any order: *clip astronomik* finds *Astronomik CLS Canon EOS clip*.
  Editing a built-in entry's numbers makes them yours.
  **Duplicate** copies the selected entry so you can change its details without editing the original.
- **Filters** take a pass band and an optical density or transmission; a line under the form says what
  the filter passes and how much light. Below it is the filter's **light curve**: how much it passes at each
  wavelength, beside the lines of nebulae (green) and of mercury and sodium lamps (yellow, dashed), and where the
  curve comes from [[29](#ref-astrocore-curves)]. A curve is read off the maker's chart or worked out from the filter's narrow
  bands. A filter whose curve isn't known has no plot, and works as before.
- **Setups:** a camera, a telescope or lens, accessories and a mount, with the focal length, focal ratio,
  image scale and field they give.
  - **A smart telescope** (a Seestar, DWARF, Vespera or Origin) comes whole: choose it in the Setups tab's list
    and press **Add**. Its camera, telescope, mount and built-in filters come along, as one setup
    [[30](#ref-astrocore-ready_made)].
  - Leave setups unlocked and the tools match each capture themselves.
  - **Lock to this camera** on one telescope setup per camera forces it for that camera's frames that
    have no lens focal length, such as a camera on a telescope.
  - **Move up** and **Move down** (Alt+Up, Alt+Down) set the order of the pick lists, which also decides
    between two lens setups that fit a frame equally well.
  - **Mirrored** marks a setup with a star diagonal.
- **Retired** on a setup, camera, optic, accessory, filter or mount keeps it in the file for old results but
  takes it off the pick lists, and the tools no longer match captures to it. A setup on a retired camera
  or optic counts as retired too. A folder tied to a retired setup still uses it, and so does a run that
  names it with `--gear-setup`.
- **Folders:** every capture under a folder uses one setup, when the automatic match would be wrong.
  **Add folder…** picks a folder to tie to a setup. **Open folder** beside Save opens the folder
  containing the gear file.
- **Seen in your runs, not in your gear:** a camera or focal length that the photo library's newest runs
  recorded, which none of your setups matches, is offered above the tabs, such as *Canon EOS 4000D with a
  300 mm lens (240 frames in 2 runs)*. **Add** puts in what is missing: the camera (from the built-in list
  when it is there, else named as the files name it, for you to type its pixel size), a lens or telescope of
  that focal length, and a setup pairing them. Nothing changes until you press Add, and nothing is written
  until Save. **Not now** hides an offer until AstroProc starts again.
- **Save** checks the file and lists anything to fix. Renaming a camera or optic keeps the setups pointing
  at it. Each save first keeps the file as it was in `_backup` beside it (the newest five copies).
- A gear file edited by hand is checked when it opens, field by field: a wrong type (text where a number
  goes) or an entry with no name is named with its place, such as *cameras, entry 2 (ASI 533)*, and a key
  the tools don't use, often a typing mistake, is listed too (it is kept as it is).

## The Site tab

Where you observe from, in one file every tool reads; it isn't part of the repository [[31](#ref-astrogui-sitelib)]:

- Keep as many sites as you observe from, with *Add site*, *Remove site* and the arrows to reorder. Each
  has a name, latitude and longitude (degrees; south and west negative), height and time zone (a name
  such as `Europe/London`, an offset such as `UTC-5`, or `local`).
- Eclipse processing picks the site nearest the frames' GPS, within 25 km; every other tool uses the
  first in the list, so put your main site first [[32](#ref-astrocore-site-match_km)].
- **Lock to this site** makes every tool use that one.
- To find your latitude and longitude, right-click your spot in an online map and copy the numbers, or
  read them from your phone's GPS; three decimal places are plenty.
- **Horizon** (optional) is what blocks the sky at a site, such as trees or houses: one azimuth and
  altitude a line, in degrees, with the azimuth measured from north through east. The tools join the
  points with straight lines all the way round, and with no profile the horizon is flat. **Import…**
  reads the horizon files other programs write, one azimuth and altitude a line: N.I.N.A.'s `.hrz`, and
  the lists Stellarium, Cartes du Ciel and APT use. A line under the box says how many points there are
  and where the horizon is highest. The planner counts a target behind the horizon as hidden.
- A site in a tool's settings profile, or given for one run, still wins.
- **Save** checks the values first and lists anything to fix, and keeps the file as it was in `_backup`
  beside it (the newest five copies).
- **Open folder** opens the folder containing the site file.
- A site file edited by hand is checked when it opens: a wrong type stops it opening, with the site and the
  field named (a mistyped position is never shown), and a key the tools don't use is listed and left out
  when you save.

## The help and the tour

**Help ▸ User guide (F1)** opens a window of its own with the guides and every tool's README and changelog, readable without the
internet. Links between pages open in the reader, with **Back** and **Forward**; **Find** searches the
open page; a citation number goes to its entry under References. The documents for people working on
AstroProc itself come last, under **For developers**. The Run tab's **README** button opens the selected tool's guide there [[33](#ref-astrogui-helpdocs)].
**Find next** (or Enter in the search box) jumps to the next match on the page.

**The first-run tour** shows you around the window, one part at a time, the first time AstroProc starts.
Its last step offers **Try the sample**. **Take the
tour** in the Help menu shows it again [[34](#ref-astrogui-tour)].

**Try the sample…** in the Help menu offers sets of real photos and a synthetic sample. For each it says what is in it, how long it takes,
how much it downloads and who took the photos, and nothing is downloaded before you press **Download and run**
[[35](#ref-astrogui-try-sample)]. A set comes from AstroProc's releases on GitHub. Its size and checksum have to be right, and there has to be
room for it and its results. **Cancel** stops the download and leaves nothing behind. When the photos can't be had, the dialog says why and
chooses the synthetic sample, whose frames are made on this computer [[36](#ref-astrogui-real-samples)]. The run uses the sample's own gear and site, in
AstroProc's own folder, so yours aren't touched. Results of real photos are marked **Sample photos** with the photographer and the licence, and the
others **Synthetic sample** [[37](#ref-astrogui-synthetic-sample)].

## The progress and the log

At the bottom: the stage chips and the progress bar, and under them one row with **Full log**, how many
warnings the run has given so far, and the tool's latest line. The full log stays folded away, so the pane is
only as tall as what it shows and the tab above keeps its room. **Full log** (**Ctrl+L**) opens it, with
every line and warning, and gives the pane room on whatever tab is showing; AstroProc remembers whether you
left it open. With the log open, the tabs other than Run and Queue show only the pane's top (the run's title,
chips, progress, any pause or failure banner and the **Full log** row), so the tab keeps its room; press
**Full log** there to read the log, or drag the divider. When a run finds no photos, the pane links to the
*Library folders* page, which says how to arrange them. Every run's log is kept
in AstroProc's data folder (`%APPDATA%\AstroProc\runs\<id>\` on Windows), with the exact settings and
command used [[38](#ref-astrogui-jobs-job)].
**Open log file** opens the full log for the displayed run in your text editor.

Before a run starts, AstroProc measures its input folder and estimates what the run will write: from the
tool's earlier runs (the median of the newest five, as output per input byte), or a rough rule per tool
before there are any. Results of earlier runs aren't counted as input, nor is AstroProc's `Results` link to
them [[39](#ref-astrogui-resultslink-leads_to_results)]. If the disk the output goes to has less free space than that, the run starts with a
warning naming both. It still runs; free some space if it stops on a full disk.

A stage that has run for more than 3 times its usual time (the median of its earlier runs), and at least
2 minutes, is flagged: a warning in the log, and a note beside the progress bar. The run carries on unless
**Stop a run when a stage runs far longer than usual** is ticked in AstroProc settings (off at first), so a
stuck run doesn't hold up the queue.

While a run goes, the status bar shows the CPU and memory it uses, updated every 3 seconds: the tool and
its worker processes together, CPU as a share of the whole computer. Pointing at it says how many workers
there are, and how many cores and how much memory the computer has.

**Bug report**, beside the log and in the Queue tab, zips one run for a GitHub issue: its log, its
settings, the reports it wrote, and the versions [[40](#ref-astrogui-bundle-make_bundle)].

- **Taken out:** your folders, user and computer names, and your site, with everything worked out from
  it, such as the Sun's position.
- **Kept:** folder and file names inside the library, dates and times, and gear.
- **Not included:** photos, results, and the gear and site files.

**Nothing is sent**: you attach the zip yourself. No check catches everything, so look through it first.

## Check setup

**Check setup**, in the Tools menu, checks what a run quietly depends on and names the fix for each problem
[[41](#ref-repo-doctor)]:

- **Tools:** each tool's `.venv`, its Python version, that every requirement loads, and that the tool
  starts.
- **Plate solving:** ASTAP, and which star database the field of each of your gear setups needs, with the one ASTAP
  takes for it. For a missing one it gives the size, the page to get it from and the folder it goes into. These are
  optional, so their absence is only a warning.
- **Disk and library:** that results can be written, and the free space: a warning under 20 GB, a problem
  under 2 GB.
- **Gear and site:** both files read and valid, with at least one setup and one site. A problem is named with
  its place in the file, and a key the tools don't use is a warning.
- **Online services:** Gaia's stars (from VizieR, ESA's archive or GAVO's), VizieR's nebula lists, NASA SkyView, CDS hips2fits, JPL Horizons and the Small-Body Database, and
  Helioviewer, each asked with the Python of the tool that uses it. Untick **Check online services** to
  skip them. A service with mirrors passes when one of them answers. When a mirror answered but with an
  error, the row is a warning saying to try again later, not firewall advice; two rows that ask the same
  mirrors ask them one after the other [[42](#ref-repo-doctor-mirrors)].

**Copy report** puts the results on the clipboard; it holds folder paths, never your site. Nothing is
changed or installed. The same check runs without the window, from the `_tools` folder:

| System | Command |
|---|---|
| Windows | `doctor.bat` |
| macOS and Linux | `./doctor.sh` |

## AstroProc settings

In the File menu: the photo library and the **UI scale**. The UI scale, from 80 % to 200 %, makes everything
bigger or smaller together. It applies when AstroProc starts again, and AstroProc offers to restart
[[43](#ref-astrogui-common-ui_scales)]. Under **Runs**, a run can be stopped when a
stage runs far longer than usual (see *The progress and the log*), and a desktop notice can mark a run's end.
Under **New versions**, the once-a-day check for a new AstroProc can be turned off (see *New versions*).
**Advanced** holds the tools folder and a different Python for one tool, which few need; it starts open
when either is set. **Open AstroProc's data folder** opens the folder containing profiles, run logs, the queue and window settings.

## New versions

Once a day, a few seconds after it starts, AstroProc asks GitHub for its newest published release (drafts and
pre-releases don't count). When that is newer than the version in the title bar, a quiet line at the bottom of
the window says so, with **What's new** (the release's page) and **Update…**.
**Skip this version** hides it until the next one. A copy with later changes (1.5.0+dev) is compared as the
release it builds on, so it isn't told to go back. With no internet, a proxy or any other problem, nothing is
shown and the window doesn't wait; the next try is the next day.

It is on from the start, and the first-run tour says so. It is the only request to the internet that the window makes
without a click: GitHub sees the address it comes from, and nothing about this computer, the library or the photos is
sent. **AstroProc settings…** in the File menu, under **New versions**, turns it off [[44](#ref-astrogui-updatecheck)].

**Update AstroProc…**, beside that line and in the **Help** menu, looks for a new version, says what an update of this copy
would do, and does nothing before you press **Update**. It waits until no run is going or queued. What it does depends on
the copy [[45](#ref-astrogui-updating)]:

| Copy | What **Update** does |
|---|---|
| A git clone on `main` with nothing edited | `git pull --ff-only`, then setup, as a job in the queue. When the window changed too, its program is built again and AstroProc starts again: on Windows and macOS a terminal window does that with AstroProc closed |
| A release's download, 1.7.0 or newer | Downloads the new one for this system from this repository's releases, checks its size and SHA-256 against what GitHub says, unpacks it beside this copy and tries whether it starts. Then AstroProc closes, the files change places, and it starts again |
| Any other copy | Says why it can't, and what to do |

For a download, only the files that came with the release are replaced or taken away: a list in the download
(`_tools/release.json`) names them. Your gear, sites, presets, settings, photos, results and the tools' environments
stay where they are, and so does any file that isn't on the list. A file of the release that you changed is kept in
`_tools/_update/old` and named afterwards. When something goes wrong, or the computer goes off in the middle, the version
from before is put back [[46](#ref-astrogui-releaseupdate)].

The version from before is kept in `_tools/_update/old`. **Go back to 1.7.0…** in the same window swaps the two again. The
next update replaces it. To free the space, delete the `_update` folder while AstroProc is closed.

The title bar shows the version of the whole suite. A release is a plain number, such as 1.5.0. A copy with
later changes, from `git pull`, says 1.5.0+dev.
**About AstroProc**, in the **Help** menu, shows it too, with the version of each part (the window, the
shared code and each tool), the licence, and links to the guides.

## Keyboard

**Ctrl+Enter** runs the Run tab's run now, and **Ctrl+Shift+Enter** adds it to the queue, from any tab.
**F8** continues a paused run, and **Shift+F8** continues it to the end, from any tab, such as Results while
you look over what it made. **Ctrl+1** to **Ctrl+8** go to the tabs, **Ctrl+,**
opens AstroProc settings, **Ctrl+L** opens or folds the full log during a run, **Ctrl+Shift+F** the focus view during a run, **Ctrl+Shift+N** turns night mode on and off, **F1** opens the help, and **Ctrl+Q** quits. In the file viewer, **Ctrl+W** closes the tab. Moving with **Tab** shows an outline around the control
that has the keyboard focus; a click doesn't. The full list is in the
[UI style guide](../docs/UI-STYLE-GUIDE.md#keyboard-and-accessibility).

## Limits

- **One run at a time,** since processing is memory-heavy. The Planner's live process is separate and
  light.
- **Closing AstroProc stops a running job.** Queued runs are kept.
- If something goes wrong on your system, the error is shown and saved in `crash.log` in AstroProc's data
  folder.
- If a tool stops on an unexpected error, the failed run's banner says so, **Copy error** copies the error
  and its stack trace (with paths and your name taken out) for a GitHub issue, and the tool saves the trace
  as `crash.txt` in the `details` folder of the run's folder. **Bug report** includes it.

## References

1. <a id="ref-astrogui-discovery"></a>Code: [`astrogui/core/discovery.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/discovery.py). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
2. <a id="ref-astrogui-main_window-offer_setup_all"></a>Code: [`astrogui/ui/main_window.py, offer_setup_all`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/main_window.py#L549). Test: [`astrogui/tests/release_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/release_check.py).
3. <a id="ref-astrogui-grey_check"></a>Test: [`astrogui/tests/grey_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/grey_check.py).
4. <a id="ref-astrogui-choose"></a>Code: [`astrogui/core/choose.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/choose.py). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
5. <a id="ref-astrogui-run_panel"></a>Code: [`astrogui/ui/run_panel.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/run_panel.py) and [`astrogui/core/jobs.py, build_args`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/jobs.py#L206). Tests: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py) and [`astrogui/tests/grey_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/grey_check.py).
6. <a id="ref-astrogui-guide"></a>Code: [`astrogui/core/guide.py, sets`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/core/guide.py#L75) and [`astrogui/ui/guide_page.py, GuidePage`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/ui/guide_page.py#L27). Test: [`astrogui/tests/guide_check.py`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/tests/guide_check.py), for every tool and every answer.
7. <a id="ref-astrogui-ending"></a>Code: [`astrogui/ui/main_window.py, open_ending`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/astrogui/ui/main_window.py#L1273). Test: [`astrogui/tests/ending_check.py`](https://github.com/mayersjd/AstroProc/blob/dcb9fa6754249e9ac4775fe72a54329b6e5b285b/_tools/astrogui/tests/ending_check.py).
8. <a id="ref-astrocore-frames-night_of-2"></a>[`astrocore/frames.py`, `night_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py#L89-L95), [`astrocore/defaults.py`, `night_split_hour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L34) and [`astrocore/sessions.py`, `split_nights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sessions.py#L247-L254).
9. <a id="ref-astrogui-queue-continue_job"></a>Code: [`astrogui/ui/queue.py, continue_job`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/queue.py#L216) and [`astrogui/ui/progress_panel.py, the banner`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/progress_panel.py#L156). Test: [`astrogui/tests/audit_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/audit_check.py).
10. <a id="ref-repo-cancel-at-start"></a>A Cancel while the tool is starting: code, [`astrogui/core/runner.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/runner.py#L300); test, [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py#L343).
11. <a id="ref-astrogui-settings_panel"></a>Code: [`astrogui/ui/settings_panel.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/settings_panel.py) and [`astrogui/core/profiles.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/profiles.py). Tests: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py) and [`astrogui/tests/columns_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/columns_check.py).
12. <a id="ref-astrogui-settinglimits"></a>Code: [`astrogui/core/settinglimits.py`](https://github.com/mayersjd/AstroProc/blob/53aba035e74cb88841850e948b176431f82496bd/_tools/astrogui/astrogui/core/settinglimits.py) and [`astrocore/limits.py`](https://github.com/mayersjd/AstroProc/blob/53aba035e74cb88841850e948b176431f82496bd/_tools/astrocore/astrocore/limits.py). Tests: [`astrogui/tests/settinglimits_check.py`](https://github.com/mayersjd/AstroProc/blob/53aba035e74cb88841850e948b176431f82496bd/_tools/astrogui/tests/settinglimits_check.py) and [`dev/idle_settings.py`](https://github.com/mayersjd/AstroProc/blob/53aba035e74cb88841850e948b176431f82496bd/_tools/dev/idle_settings.py).
13. <a id="ref-astrogui-runnotice-estimate"></a>Code: [`astrogui/core/runnotice.py, estimate`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/astrogui/core/runnotice.py#L76) and [`ui/queue_panel.py, QueuePanel._estimate`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/astrogui/ui/queue_panel.py#L209). Test: [`astrogui/tests/runnotice_check.py`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/tests/runnotice_check.py#L56).
14. <a id="ref-astrogui-runnotice-notice"></a>Code: [`astrogui/core/runnotice.py, notice`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/astrogui/core/runnotice.py#L41) and [`ui/main_window.py, MainWindow._notify`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/astrogui/ui/main_window.py#L982). Test: [`astrogui/tests/runnotice_check.py`](https://github.com/mayersjd/AstroProc/blob/b9e5d2766f03bbfc9c8565ae215eae64eab4eb3f/_tools/astrogui/tests/runnotice_check.py#L37).
15. <a id="ref-astrogui-queue-queuecontroller"></a>Code: [`astrogui/ui/queue.py, QueueController`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/queue.py#L43). Test: [`astrogui/tests/audit_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/audit_check.py).
16. <a id="ref-astrogui-runs-find_runs"></a>Code: [`astrogui/core/runs.py, find_runs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/runs.py#L91) and [`astrogui/core/runs.py, summarize`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/runs.py#L215). Test: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/results_check.py).
17. <a id="ref-astrogui-postexport"></a>Code: [`astrogui/core/postexport.py, facts`](https://github.com/mayersjd/AstroProc/blob/4a949435c677f45d4057f813ffe4bd0d9229494e/_tools/astrogui/astrogui/core/postexport.py#L203), [`only_ours`](https://github.com/mayersjd/AstroProc/blob/4a949435c677f45d4057f813ffe4bd0d9229494e/_tools/astrogui/astrogui/core/postexport.py#L316) and [`ui/export_dialog.py, export_picture`](https://github.com/mayersjd/AstroProc/blob/4a949435c677f45d4057f813ffe4bd0d9229494e/_tools/astrogui/astrogui/ui/export_dialog.py#L59). Test: [`astrogui/tests/postexport_check.py`](https://github.com/mayersjd/AstroProc/blob/4a949435c677f45d4057f813ffe4bd0d9229494e/_tools/astrogui/tests/postexport_check.py#L1), on the records of a sample result of every tool.
18. <a id="ref-astrogui-linear"></a>Code: [`astrogui/core/linear.py, pictures`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrogui/astrogui/core/linear.py#L73). Test: [`astrogui/tests/linear_check.py`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrogui/tests/linear_check.py).
19. <a id="ref-astrogui-outputs"></a>Code: [`astrogui/core/outputs.py, grouped`](https://github.com/mayersjd/AstroProc/blob/6f80bfd81dbbd8c378d1793bd559ce05041349bd/_tools/astrogui/astrogui/core/outputs.py#L87) and [`astrocore/layout.py`](https://github.com/mayersjd/AstroProc/blob/6f80bfd81dbbd8c378d1793bd559ce05041349bd/_tools/astrocore/astrocore/layout.py#L45). Test: [`astrogui/tests/outputs_check.py`](https://github.com/mayersjd/AstroProc/blob/6f80bfd81dbbd8c378d1793bd559ce05041349bd/_tools/astrogui/tests/outputs_check.py).
20. <a id="ref-astrogui-chartobjects"></a>Code: [`astrogui/core/chartobjects.py`](https://github.com/mayersjd/AstroProc/blob/5e369fef776d8267ea9656b368ab713e3a108acc/_tools/astrogui/astrogui/core/chartobjects.py). Test: [`astrogui/tests/chartobjects_check.py`](https://github.com/mayersjd/AstroProc/blob/5e369fef776d8267ea9656b368ab713e3a108acc/_tools/astrogui/tests/chartobjects_check.py).
21. <a id="ref-astrogui-file_viewer"></a>Code: [`astrogui/ui/file_viewer.py, FileViewer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/file_viewer.py#L483), [`make_tab`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/file_viewer.py#L471) and [`astrogui/core/fileview.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/fileview.py). Test: [`astrogui/tests/fileview_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/fileview_check.py).
22. <a id="ref-astrogui-fileview-save_csv"></a>Code: [`astrogui/core/fileview.py, save_csv`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/fileview.py#L138) and [`csv_bytes`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/fileview.py#L127); [`astrogui/ui/main_window.py, _being_written`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/main_window.py#L1098). Test: [`astrogui/tests/fileview_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/fileview_check.py).
23. <a id="ref-astrogui-gearinfo-summary"></a>Code: [`astrogui/core/gearinfo.py, summary`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/gearinfo.py#L334). Test: [`astrogui/tests/gearinfo_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/gearinfo_check.py).
24. <a id="ref-astrocore-history-recent"></a>Code: [`astrocore/history.py, RECENT and MIN_EARLIER`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/history.py#L56) and [`astrogui/core/historylib.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/historylib.py). Test: [`astrogui/tests/history_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/history_check.py).
25. <a id="ref-astrogui-resultslink-ensure"></a>Code: [`astrogui/core/resultslink.py, ensure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/resultslink.py#L55). Test: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/results_check.py).
26. <a id="ref-astrogui-live-liveclient"></a>Code: [`astrogui/core/live.py, LiveClient`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/live.py#L27). Test: [`astrogui/tests/planner_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/planner_check.py).
27. <a id="ref-astrogui-gearlib"></a>Code: [`astrogui/core/gearlib.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/gearlib.py) and [`astrogui/ui/gear_panel.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/gear_panel.py). Tests: [`astrogui/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/gear_check.py) and [`astrogui/tests/rename_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/rename_check.py).
28. <a id="ref-astrocore-gear_db"></a>Data: [`astrocore/data/gear_db.json`](https://github.com/mayersjd/AstroProc/blob/b432a365fc855b7bc351453f3b90560373721ca3/_tools/astrocore/astrocore/data/gear_db.json), counted on this page's pinned commit.
29. <a id="ref-astrocore-curves"></a>Code: [`astrocore/curves.py, filter_curve`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L121) and [`camera_response`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L161); the readings, [`dev/read_filter_charts.py`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/dev/read_filter_charts.py). Tests: [`astrocore/tests/test_curves.py, test_a_chart_passes_the_nebula_lines_and_blocks_the_lamps`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L20) (over 85 percent at the nebula lines, under 12 percent at the lamps') and [`test_a_worked_out_band_passes_as_much_as_the_makers_chart`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L48) (within 15 percent).
30. <a id="ref-astrocore-ready_made"></a>Code: [`astrocore/gear.py, add_ready_made`](https://github.com/mayersjd/AstroProc/blob/2a44b17897b0d3cb5006406cadcd2fe42ee9f77e/_tools/astrocore/astrocore/gear.py#L1246). Test: [`astrocore/tests/test_gear.py, test_every_ready_made_setup_is_whole_and_matches_its_own_frames`](https://github.com/mayersjd/AstroProc/blob/2a44b17897b0d3cb5006406cadcd2fe42ee9f77e/_tools/astrocore/tests/test_gear.py#L204).
31. <a id="ref-astrogui-sitelib"></a>Code: [`astrogui/core/sitelib.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/sitelib.py) and [`astrocore/site.py, validate_all`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/site.py#L233). Test: [`astrogui/tests/site_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/site_check.py).
32. <a id="ref-astrocore-site-match_km"></a>Code: [`astrocore/site.py, MATCH_KM`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/site.py#L52) and [`eclipseproc/site.py, _match_km`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/site.py#L62).
33. <a id="ref-astrogui-helpdocs"></a>Code: [`astrogui/core/helpdocs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/helpdocs.py). Test: [`astrogui/tests/help_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/help_check.py).
34. <a id="ref-astrogui-tour"></a>Code: [`astrogui/core/tour.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/tour.py). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/tour_check.py).
35. <a id="ref-astrogui-try-sample"></a>Code: [`astrogui/ui/sample_dialog.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/ui/sample_dialog.py) and [`ui/main_window.py, try_sample`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/ui/main_window.py#L1569). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/tour_check.py), a real set and the synthetic sample from the tour's last step.
36. <a id="ref-astrogui-real-samples"></a>Code: [`astrogui/core/realsample.py, get`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/realsample.py#L105) and [`core/releaseupdate.py, fetch`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/releaseupdate.py#L118); the list of sets, [`sample_data/real_samples.json`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/sample_data/real_samples.json). Test: [`astrogui/tests/realsample_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/realsample_check.py), a download that works, and ones with no connection, a wrong checksum, a full disk and Cancel.
37. <a id="ref-astrogui-synthetic-sample"></a>Code: [`astrogui/core/runs.py, sample_of`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/runs.py#L92) and [`core/postexport.py, caption`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/astrogui/core/postexport.py#L239). Tests: [`astrogui/tests/results_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/results_check.py#L71), a sample run and a run with the same folder names in another library, and [`postexport_check.py`](https://github.com/mayersjd/AstroProc/blob/9453597c6d196da09e7c0ab13dcb3ed29e6f819d/_tools/astrogui/tests/postexport_check.py#L67), every tool's caption.
38. <a id="ref-astrogui-jobs-job"></a>Code: [`astrogui/core/jobs.py, Job`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/jobs.py#L43). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/core_check.py).
39. <a id="ref-astrogui-resultslink-leads_to_results"></a>Code: [`astrogui/core/resultslink.py, leads_to_results`](https://github.com/mayersjd/AstroProc/blob/95972372f6650ce590a79662d8967f43e894cc94/_tools/astrogui/astrogui/core/resultslink.py#L43). Test: [`astrogui/tests/diskspace_check.py`](https://github.com/mayersjd/AstroProc/blob/95972372f6650ce590a79662d8967f43e894cc94/_tools/astrogui/tests/diskspace_check.py#L121).
40. <a id="ref-astrogui-bundle-make_bundle"></a>Code: [`astrogui/core/bundle.py, make_bundle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/bundle.py#L367) and [`astrogui/core/scrub.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/scrub.py). Test: [`astrogui/tests/bundle_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/bundle_check.py).
41. <a id="ref-repo-doctor"></a>Code: [`doctor.py, DISK_FAIL_GB and DISK_WARN_GB`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/doctor.py#L51) and [`astrogui/core/doctor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/core/doctor.py). Test: [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/doctor_check.py).
42. <a id="ref-repo-doctor-mirrors"></a>Services with the same addresses asked one after the other, and a host that answered ruling out firewall advice: code, [`_tools/doctor.py`, `check_online`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/doctor.py#L682) and [`service_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/doctor.py#L654); test, [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/doctor_check.py#L219).
43. <a id="ref-astrogui-common-ui_scales"></a>Code: [`astrogui/ui/common.py, UI_SCALES`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/astrogui/ui/common.py#L317). Test: [`astrogui/tests/polish_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrogui/tests/polish_check.py).
44. <a id="ref-astrogui-updatecheck"></a>Code: [`astrogui/core/updatecheck.py, notice`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/core/updatecheck.py#L84), [`shown`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/core/updatecheck.py#L107) and [`ui/main_window.py, _check_for_update`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/astrogui/ui/main_window.py#L805). Test: [`astrogui/tests/updatecheck_check.py`](https://github.com/mayersjd/AstroProc/blob/82409e4dfc2d61f809c595e19ce1cb74258c0baa/_tools/astrogui/tests/updatecheck_check.py#L80), with a stand-in server, never GitHub.
45. <a id="ref-astrogui-updating"></a>Code: [`astrogui/core/updating.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/astrogui/core/updating.py) and [`ui/update_dialog.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/astrogui/ui/update_dialog.py). Tests: [`astrogui/tests/updating_check.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/tests/updating_check.py) and [`updatedialog_check.py`](https://github.com/mayersjd/AstroProc/blob/2c37cd95d91455608099600aee1843a3d4814931/_tools/astrogui/tests/updatedialog_check.py).
46. <a id="ref-astrogui-releaseupdate"></a>Code: [`astrogui/core/releaseupdate.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/astrogui/astrogui/core/releaseupdate.py). Tests: [`astrogui/tests/releaseupdate_check.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/astrogui/tests/releaseupdate_check.py), which cuts an update short after each of its steps, and [`dev/try_update.py`](https://github.com/mayersjd/AstroProc/blob/6930b84c00ebbdf1e1f4e560c5345a3d5d8846b4/_tools/dev/try_update.py), with the real programs on each system.
