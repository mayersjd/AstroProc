# Changelog

AstroProc (the window, `_tools/astrogui`). Newest first.

## 3.1.0

- **Fix** ([#1659](https://github.com/mayersjd/AstroProc/issues/1659)): the **Finish** tab no longer counts a deep-sky night's own run among those "finished
without the copy that the sliders need", and **Adjust** on such a run says that its pictures are in the target's combined run.
Running the tool again, as both advised, changed nothing.
- **Fix** ([#1660](https://github.com/mayersjd/AstroProc/issues/1660)): the tour, the empty Results and Progress tabs, and the line after you drop a folder name the
button that the Run tab shows: **Start** while it asks its questions, **Run now** once it shows all its options.
- **Fix** ([#1700](https://github.com/mayersjd/AstroProc/issues/1700)): **Tab** gets to every control of a page, in the order on the page: also to the sliders of the **Finish** tab, the values in
**Settings**, a command's options in **Run** and the planner's lists. It goes on from an empty command line. A screen reader can name every
text box, list and slider.
- **Fix** ([#1712](https://github.com/mayersjd/AstroProc/issues/1712)): in the **Finish** tab the picture follows a slider while you drag it. Before, it changed only once the slider rested.
Where the computer can't keep up, the picture is drawn smaller while the slider moves, and in full once it rests. The window also has less to do
for each step of a slider.
- **New** ([#1713](https://github.com/mayersjd/AstroProc/issues/1713)): the sliders of the **Finish** tab are larger. A click moves the handle to that place, and a
drag goes on from there. The handle follows the mouse smoothly, also where a setting has few steps, and a small mark shows the run's own value. The
column that holds them starts a little wider.
- **Change** ([#1714](https://github.com/mayersjd/AstroProc/issues/1714)): the **Finish** tab and its **Adjust this picture** button have a paintbrush as their icon.
- **Fix** ([#1731](https://github.com/mayersjd/AstroProc/issues/1731)): the setup check asks every server that the tools now take Gaia's stars from, with a row of its
own for VizieR's nebula lists. A mirror that answers without having Gaia's table no longer counts as one that works.
- **Fix** ([#1753](https://github.com/mayersjd/AstroProc/issues/1753)): **Compare…** in the **Results** tab opens the comparison again. It opened an error window instead.
- The buttons for a run in the **Results** tab are in one row above its pictures, so the pictures get the room that the buttons took ([#1754](https://github.com/mayersjd/AstroProc/issues/1754)).
In a window too narrow for all of them, the last ones are in a **More** menu. Your note takes room only when there is one.
- The **Results** tab shows that the files under a run's pictures can be opened ([#1755](https://github.com/mayersjd/AstroProc/issues/1755)):
a heading says how, each kind of file has its icon, and there are **Open**, **Show in folder** and a right-click menu. Enter opens the chosen file or picture.
- **Finish it yourself…** in the **Results** tab shows each linear picture as a card of its own, with what has been done to it, what is left and its files set apart
([#1756](https://github.com/mayersjd/AstroProc/issues/1756)). It says how many there are to choose from, and marks the chosen one.
- The **Results** tab shows a run's files in groups, each on a tab of its own ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): **Finished**, the
pictures to keep and share; **Linear**, the stacks to finish yourself; **Details**, for checking how it went; and **Everything**. Under each picture is what it is,
with its file name and the focal length or run it is from. Runs you already have are sorted the same way, and their folders stay as they are.
- **Fix** ([#1775](https://github.com/mayersjd/AstroProc/issues/1775)): a failed run's message says that `crash.txt` is in the `details` folder of the run's folder.

## 3.0.0

- The **Finish** tab ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): change the look of a finished deep-sky or comet picture with sliders for its brightness, colour and contrast, and see it at once on a preview at half size. **Undo** and **Redo** go through your changes, and **Show before** shows the picture as the run made it. **Adjust** in the Results tab opens a run there. The pictures you have stay as they are. It needs a run finished with AstroProc 2.0 or later.
- **Breaking change:** the tools and the window need Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. The download brings its own Python, and setup uses 3.13, so this only touches a tool that was set up with Python 3.10: setup makes its environment again by itself. If you chose a Python 3.10 for a tool in the settings, choose a newer one or clear it. **Check setup** names a tool that is still on 3.10, and setup refuses `--python 3.10`.
- The Results tab reads the gear record in its new format as well as every earlier run's
([#1295](https://github.com/mayersjd/AstroProc/issues/1295)).
- **Adjust** has the tool's recipes among its sliders, first one for faint detail and one for smaller stars, and the Settings tab lets you type a number where a setting takes one of its choices or a number ([#1314](https://github.com/mayersjd/AstroProc/issues/1314)).
- A recipe in the Finish tab stretches the nebula and the stars apart ([#1316](https://github.com/mayersjd/AstroProc/issues/1316)). A setting that takes a while to draw waits for its **Apply** button, and a drawing that takes long says that it is under way.
- For narrowband pictures, the Finish tab has a recipe for their colours: which line is red, green and blue, and how strong each is ([#1317](https://github.com/mayersjd/AstroProc/issues/1317)). A dual-band filter's HOO picture can be chosen there too.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): the library overview and the **Choose…** list show the photos in a zip as they show a folder's. The check for free space before a run counts what will be unpacked, **Disk use** names those copies, and **Cancel** takes them away.
- **Finish it yourself…** in the Results tab ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)) lists a run's linear pictures, the ones to open in Siril, PixInsight, GIMP and the like. It says what has been done to each and what is left to do, and shows the chosen one in its folder.
- **Try the sample** has real photos ([#1540](https://github.com/mayersjd/AstroProc/issues/1540)): the Whirlpool Galaxy and a comet by the Moana Project, from a mono camera on a 10-inch telescope; and a total solar eclipse from a DSLR and Jupiter from a planetary camera, on a small one. It says how much each one downloads and whose photos they are, and asks before it starts. The download comes from AstroProc's releases on GitHub, is checked, and is kept for next time. Without a connection it offers the synthetic sample, by that name. Results of the real photos are marked **Sample photos** with their credit, also in the caption for posting. **Help ▸ Try the sample…** opens it without the tour.
- The tour's first step says what AstroProc does for you and what stays yours ([#1541](https://github.com/mayersjd/AstroProc/issues/1541)).
- **Guide me** in the Run tab ([#1543](https://github.com/mayersjd/AstroProc/issues/1543)): a few questions in place of the form, at the first run of each tool and whenever you press the button. It asks where your photos are and says what the tool finds there, how you want to finish the picture (in AstroProc, in another program, or done for you) and whether to check the frames first, then says in words what will happen. A run that you finish yourself opens its picture in the Finish tab, or its linear file, when it's done. When another run is going or waiting, it says **Ready to finish** instead. **Show all options** leaves the questions with your answers in the form, and a line above the form says what you chose, with **Change…**. The tour has a step on it.
- **Fix** ([#1545](https://github.com/mayersjd/AstroProc/issues/1545)): restarting after a change of the **UI scale** gave a
window without its icons and, on Windows, the warning *Failed to remove temporary directory*. The new window used the
closed one's temporary files, which were deleted under it. It has its own now.
- **Fix** ([#1546](https://github.com/mayersjd/AstroProc/issues/1546)): on Linux, the programs that the AstroProc download starts (the tools, git, your picture viewer, file manager and browser) use your system's libraries. They were given AstroProc's own copies, which can be older than what they need.
- Night mode can be read ([#1550](https://github.com/mayersjd/AstroProc/issues/1550)): its colours were darkened twice, which left the text almost as dark as the background. Text is now close to full red and backgrounds close to black, and entry fields, empty check boxes and radio buttons, and **Run now** stand out. If it is too bright for you, turn the screen's own brightness down.
- **Ctrl+Shift+N** turns night mode on and off in every AstroProc window ([#1551](https://github.com/mayersjd/AstroProc/issues/1551)); with a dialog or the Help window in front it did nothing. The user guide says which keys work only in the main window.
- The run's progress bar keeps its status colour when night mode is turned on and off again ([#1576](https://github.com/mayersjd/AstroProc/issues/1576)); it changed to the selection's colour until the next change of status.
- The first-run check (`AstroProc --first-run-check`) fails when **Guide me** can't say what is in the sample's folder ([#1585](https://github.com/mayersjd/AstroProc/issues/1585)).
- **Fix** ([#1598](https://github.com/mayersjd/AstroProc/issues/1598)): on Windows, a downloaded version that Windows can't load is now said to be one that doesn't start. The update used to wait behind a Windows box, *Unsupported 16-Bit Application*, until someone clicked it.
- **Fix** ([#1612](https://github.com/mayersjd/AstroProc/issues/1612)): turning night mode on no longer moves anything. The rows with check boxes and radio buttons used to get lower, so the rest of a form jumped up.
- **Fix** ([#1621](https://github.com/mayersjd/AstroProc/issues/1621)): the command line and **Extra arguments** now understand quotes after an option's equals sign, as in `--root="D:\My Photos"`. The path used to be cut at the space, or kept its quotes, so its folder wasn't found.
- **Fix** ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)): **Export for posting…** no longer brings contour lines into the smooth parts of a picture. It is shrunk in 16 bits and rounded to 8 at the end, with half a level of noise that hides the steps.
- The Finish tab has sliders for noise reduction ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). The preview is too small to show noise, so they show in the picture that you save.
- The Finish tab keeps what you make ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). **Save picture** makes the picture at full size, in a new run folder. **Presets…** keeps a look under a name and puts one on the open picture. **Use on other results…** finishes other runs again with your changes.

## 2.6.0

- The Planner's **Eclipses** view has a **Where to go** tab ([#1297](https://github.com/mayersjd/AstroProc/issues/1297)): the path of the selected eclipse on a map, and several places side by side. **Plan this place** makes the shooting plan for one of them, without saving it as a site.
- **Print…** in the Planner's **Target** and **Eclipses** views ([#1299](https://github.com/mayersjd/AstroProc/issues/1299)) makes a PDF to take outdoors: a target's best night, or an eclipse's shooting plan for your site or for a place selected in **Where to go**. It asks for the paper (A4 or US Letter), and whether the page gives the site's coordinates, and remembers both.
- **Prepare for a trip…** in the Planner ([#1300](https://github.com/mayersjd/AstroProc/issues/1300)): pick the nights, places and targets, press **Check** to see what is ready without internet and what is missing, and **Prepare** to fetch the rest as a run. With *Work offline* ticked, *What's up* marks the targets whose positions or sky images aren't on your computer.
- **Weather** in the Planner's **What's up** view ([#1301](https://github.com/mayersjd/AstroProc/issues/1301)): the night's cloud, humidity, dew and wind hour by hour at your site, and in words. **Compare sites** sets your other saved sites beside it. It is off until you tick **Get the weather forecast**, because it sends your site's position, rounded to 0.1 degree, to [Open-Meteo](https://open-meteo.com/), which is free for non-commercial use only.
- **Check setup** says which ASTAP star database the field of each of your gear setups needs ([#1303](https://github.com/mayersjd/AstroProc/issues/1303)), and which one ASTAP takes when there are several. For a missing one it gives the size, the page to get it from and the folder it goes into on your system.

## 2.5.0

- The Planner has a **Moon** view ([#1302](https://github.com/mayersjd/AstroProc/issues/1302)): type a crater, valley or range for the coming times it is well lit from your site, or leave the box empty for what is on the Moon's day-night line on the night chosen. A picture of the Moon marks them, and **Save to library** keeps the result.

## 2.4.1

- **Fix** ([#1425](https://github.com/mayersjd/AstroProc/issues/1425)): **Try the sample** plate-solves the sample nebula when
ASTAP is installed, so its result has the chart and, with the internet, star colours from Gaia. It was left out because
the sample's stars were invented. They have been real ones since 1.5.0.

## 2.4.0

- **Update AstroProc…** (#1280), in the **Help** menu and beside the notice of a new version. It says what an update of this
  copy would do and asks first. A git clone on `main` is pulled and set up. A release's download gets the new release from
  GitHub, checked, tried and swapped in with AstroProc closed. Only the release's own files change (`_tools/release.json`
  lists them), and an update that is cut short is put back. The version before is kept, and **Go back to …** restores it. A
  copy that can't update itself says why. Downloads from before 1.7.0 are updated by hand once more. Setup has `--after PID`.

## 2.3.0

- **The Settings tab greys a setting that does nothing** because of another one, and says which (#1288). It keeps its value
  and comes back when the other setting allows it. A number outside its usual range is marked, with the range beside it;
  the run still uses it.

## 2.2.0

- **Click an object in a finished picture to see what it is** (#1291): in the file viewer, a click on a deep-sky or comet picture with a plate solve rings the object and shows its name, type, size, magnitude and place in the sky. It works on `chart.jpg` and on the finished pictures, for named stars, nebulae, galaxies, asteroids and comets. Pictures from earlier deep-sky runs work too, with fewer details.
- The Results tab's summary of a planet's result says how fine a detail in it can be trusted (#1292).

## 2.1.1

- **Fix** ([#1348](https://github.com/mayersjd/AstroProc/issues/1348)): a bug report keeps its version numbers. One that
starts like your site's latitude or longitude, such as 1.50.0 for 1.5, lost that part.

## 2.1.0

- Results made from the sample library say that they are synthetic: the Results tab marks its runs and tiles
**Synthetic sample**, and **Export for posting…** writes it in the caption and in the picture's title. The sample's
folder is now called `synthetic-sample`, with a `README.txt` that says its photos are made up. Your own results
aren't marked, whatever their folders are called.
- The Gear tab's Setups list adds a smart telescope whole: its camera, telescope, mount and built-in filters come along as
one setup. The built-in lists find any words of a name, in any order ("clip astronomik" suggests the Astronomik CLS Canon
EOS clip), and are more than twice as long.
- The Gear tab shows a filter's light curve, with the lines of nebulae and street lamps on it and where the curve comes
from.
- The Planner tab's Framing view has a **Filter** list. *With a filter* then shows the target's colours without and with it
(approximate), over the filter's light curve.

## 2.0.1

- Disk use's measuring, the library overview and the list of the program's licences are split into smaller functions ([#1433](https://github.com/mayersjd/AstroProc/issues/1433)). Nothing you see changes.

## 2.0.0

- **File ▸ Library overview…** lists the folders of the photo library that the tools would process, each **never processed**, **processed**, **made by an older version** or **started, not finished**. A result counts as older only when a changelog entry after its version, in the tool's changelog or in astrocore's, says **Results change:**, and the **Why** column names the releases; what can't be judged that way is said, not guessed. Each tool's own list gives the folders, and runs are matched to them by what they recorded, so a renamed folder is still found. **Process what is new…** shows the folders and asks before it adds one run of each tool to the Queue; folders made by an older version go in only when ticked. It reads the library and changes nothing (#1248). Results are unchanged.
- The Results tab shows **Why the picture looks like this** for a deep-sky or comet run: what the finish's picture check found in each finished picture, with the `finish` setting to change and to what. **Finish again with these…** shows the settings and asks before it adds a run from the finish stage to the Queue, with the Run tab's settings and the check's changes on top; a setting two pictures want set differently is left out and named (#1249). Results are unchanged.
- The Planner tab has a **Highlights** view: the coming weeks' close pairs of the Moon and the planets, oppositions, greatest elongations, meteor shower peaks, eclipses and bright comets from `astroplan highlights`, each saying whether and when it is seen from your site, with **Plan this** to plan its target from that night (#1251). Results are unchanged.
- **Tools ▸ Disk use…** shows the space `_processed` takes, by target and run, largest first, by tool, and in its `_` folders, with the free space on the disk. Starred runs and each night's newest run are marked, and **Show in folder** opens a target's or run's folder; AstroProc removes nothing. Links and junctions are never followed, so nothing counts twice, and short figures (a folder not read, Cancel) are said (#1252). Results are unchanged.
- **View ▸ Night mode** (Ctrl+Shift+N) turns the whole window dim red on black, for the telescope: text, icons, charts, pictures, dialogs, menus and tooltips are all drawn in red only, each colour at the brightness of its grey. It is off at each start, Ctrl+Shift+N again gives back exactly the same window, and the Results tab says when it is on, since pictures can't be judged in it. The title bar and the system's file pickers keep their colours (#1253).
- **Fix** ([#1256](https://github.com/mayersjd/AstroProc/issues/1256)): the tour's **Try the sample** can be pressed once the tools are set up, also when the set-up ends while the tour is open; its tooltip no longer repeats itself (#1256). Results are unchanged.
- **Fix** ([#1257](https://github.com/mayersjd/AstroProc/issues/1257)): the tour's arrow keys and Page Up/Down step through it when one of its buttons has the keyboard focus, and Tab and Shift+Tab stay within its card instead of reaching the controls behind it (#1257). Results are unchanged.
- **Fix** ([#1259](https://github.com/mayersjd/AstroProc/issues/1259)): When a deep-sky run with a combined result ends, every stage that ran shows as done; inventory, calibrate and stack no longer go back to grey (#1259). Results are unchanged.
- **Fix** ([#1260](https://github.com/mayersjd/AstroProc/issues/1260)): On Windows, the window opens where it was closed instead of a title bar lower at every start (#1260). Results are unchanged.
- **Fix** ([#1261](https://github.com/mayersjd/AstroProc/issues/1261)): After a photo library is chosen, the menu bar names it as fully as there is room for, without the window being resized first (#1261). Results are unchanged.
- **Fix** ([#1262](https://github.com/mayersjd/AstroProc/issues/1262)): **Tools > Check setup** no longer warns a downloaded release that AstroProc can't be rebuilt: the download brings the program ready-made, and the line says to update it by downloading the next release. A clone is still warned (#1262). Results are unchanged.
- An uninstaller beside setup in each system's folder: `Windows\uninstall.bat`, `macOS/uninstall.command` and `Linux/uninstall.sh`, which start `_tools/uninstall_all.py`. It lists what it will remove, with sizes, and asks once (`--dry-run` only lists it). It removes only what is AstroProc's, by name: the tools and their environments, the program, the setup scripts, the `Results` link (as a link, first, never followed), the source's files, AstroProc's settings and logs unless another copy uses them, and the shortcut or menu entry when it starts this copy. Your photos, results (`_processed`), the photo library and anything else of yours stay, and so do your gear, site and preset files unless you add `--my-files` (#1264). Results are unchanged.
- **Fix** ([#1271](https://github.com/mayersjd/AstroProc/issues/1271)): a calmer first start. The question that offers to set up the tools has **Set up now** and **Not now**, as its text says, and while the set-up runs the Run tab says that the tools are being set up, in amber, instead of a red box asking for a click on a greyed button.
- **Fix** ([#1272](https://github.com/mayersjd/AstroProc/issues/1272)): with no observing site set, the Planner says on the page why What's up, Target and Eclipses are greyed, with **Open the Site tab**, instead of only in a tooltip, and no longer says *Ready*.
- **Fix** ([#1273](https://github.com/mayersjd/AstroProc/issues/1273)): in Help, **Back** after a citation number, or another link to a place on the same page, returns to the sentence that was being read.
- `AstroProc --first-run-check OUT_DIR` does what a new user does first: **Set up all tools**, the tour with a screenshot of each step, and **Try the sample**, keeping the screenshots, the logs and a report. It fails on a tool that isn't ready, a failed run, or a sample warning that `dev/first_run_expected.txt` doesn't list. The new *First run on Windows* workflow runs it on the Windows download on a fresh runner after every *Release downloads* run, and by hand (#1274).
- The one-click setup moved into a folder for each system: `Windows\setup.bat`, `macOS/setup.command` and `Linux/setup.sh`, the last two running `_tools/setup_uv.sh`, the part they share. Each script works from the AstroProc folder above it, wherever it is started from, and each download carries only its own system's folder. **Set up all tools** and **Set up environment…** find the setup in its new place, and **Add photos** never offers the new folders as targets (#1275). **Breaking change:** the scripts at the top of the AstroProc folder are gone, and a program built before this looks for them there. Run the setup once from its new folder, which builds the program again, and change any script or shortcut of your own that ran `setup.bat`, `setup.command` or `./setup.sh`. Results are unchanged.
- **Fix** ([#1277](https://github.com/mayersjd/AstroProc/issues/1277)): the update notice's **How to update** link opens the install guide's *Updating the download* part in a download, and *Updating the source* in a clone. It opened a page that doesn't exist (#1277). Results are unchanged.
- **Fix** ([#1294](https://github.com/mayersjd/AstroProc/issues/1294)): **Tools > Check setup** says, in one line for all the tools that run on Python 3.10, that 3.10 works with every 1.x release but AstroProc 2.0.0 needs Python 3.11 or newer, and gives the command that sets them up again with Python 3.13. `setup_all.py --python 3.10` says the same and carries on.
- **Fix** ([#1421](https://github.com/mayersjd/AstroProc/issues/1421)): the AstroProc program comes with the licences of the software inside it (Qt, Python and the other libraries): `THIRD-PARTY-LICENSES.txt` beside the program, **Licences of the software inside** in the Help tab, and **Software licences** in the About box, which now says that the window is made with Qt. The program no longer has GNU readline (Linux and macOS) or Qt's OpenGL stand-in (Windows) inside, which it never used, nor a second OpenSSL (Windows). Results are unchanged.
- **Fix** ([#1274](https://github.com/mayersjd/AstroProc/issues/1274)): `Windows\setup.bat`, and **Set up all tools** in AstroProc started from a PowerShell 7 window, stopped with "Could not install uv": Windows PowerShell, which runs uv's installer and makes the shortcut, couldn't load its own modules with PowerShell 7's module path. The setup now clears that path for itself. The new first run of the Windows download found it.

## 1.49.0

- The rules for the coming update notice, not shown in the window yet: which release is newer (a `+dev` version counts as the release it builds on), at most one check a day, a skipped version hidden until the next, and GitHub's answer read with no notice on any failure (part of #1231).

Results are unchanged.
- A line at the bottom of the window when a newer AstroProc is out, with **What's new**, **How to update** and **Skip this version**. AstroProc asks GitHub for its newest published release once a day, a few seconds after it starts, and shows nothing and doesn't wait when there's no internet or any other problem. It is on from the start; the first-run tour says so (people who took the tour see that one step after updating), and **New versions** in AstroProc settings turns it off. Only the request itself is sent: nothing about the computer, the library or the photos (#1231).

## 1.48.0

- **Export for posting…** in a finished picture's menu (Results tab) and the picture viewer: a JPEG sized for sharing (1080, 2048 or 4096 px on its longest side, or a number; never enlarged, sharpened lightly after shrinking) with an sRGB profile, saved in a folder you choose (never inside `_processed`), and a caption written from the run's reports to edit and copy: target, camera and optics, total exposure and frames, dates, tool and version. The site, its coordinates and every file and folder name are left out; the picture carries only the tool, its version and the target as XMP, with no EXIF or GPS (#1230).

Results are unchanged.

## 1.47.0

- A desktop notice when a run finishes, pauses for review or fails while AstroProc isn't in front: one at the end of a queue that runs by itself, always one for a pause or a failure; it names the tool and the target, never a folder's path, and clicking it brings AstroProc forward. A setting in AstroProc settings turns it off. The Queue shows how long each running and queued run should take, from earlier whole runs of the same tool allowing for the input's size, and when the queue should end (#1228).

Results are unchanged.

## 1.46.7

- **Fix** ([#1208](https://github.com/mayersjd/AstroProc/issues/1208)): on Windows, with AstroProc inside the photo
library, the window no longer counts the results of earlier runs as input photos. It went into them through AstroProc's
own `Results` link, so **Same run again?** never asked there, and the free-space estimate grew with every run.
- **Fix** ([#1209](https://github.com/mayersjd/AstroProc/issues/1209)): with AstroProc's own folder as the photo library,
**Add photos…** no longer offers its `Results` link as a target.

## 1.46.6

- The window shows a tool's text about folders as the tool writes it, now that the tools write it for every system ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)).

## 1.46.5

- The stylesheet no longer has rules for a toolbar and a subtitle, which the window doesn't have ([#1178](https://github.com/mayersjd/AstroProc/issues/1178)). Nothing looks different.

## 1.46.4

- Solar processing's name no longer says white light only (#1156).
- Unused code is gone (#1160).
- The photo library's name in the menu bar is no longer cut off at its end (#1171).

## 1.46.3

- **Fix** ([#1110](https://github.com/mayersjd/AstroProc/issues/1110)): two runs made in the same second can no longer
get the same id. It happened once in 65,536 such pairs; the queue then took one run for the other, and both wrote their
log to one folder. Runs already in the queue keep their ids.

## 1.46.2

- The Results tab's gear details and the Gear tab's cameras seen in your runs read the gear check's one layout that
every tool now writes, and runs made before read the same ([#335](https://github.com/mayersjd/AstroProc/issues/335)).
- **Fix** ([#941](https://github.com/mayersjd/AstroProc/issues/941)): quitting while a run is going no longer starts the next queued run. When the stopped run's end
reached the window after it had closed, the queue took it as a finished run and started the next one, so the runs meant to
wait for the next start were run, or cut short, as AstroProc quit. Quitting now stops the queue for good: the waiting runs stay
queued and are offered at the next start.

## 1.46.1

- Setup no longer shows warnings about `matplotlib` and `astropy.samp` while it builds the AstroProc program (#945). They were harmless: PyInstaller was importing parts of astropy that the window doesn't use. Those parts and astropy's own tests are now left out, which makes the program about 5 MB smaller. `AstroProc --selftest` also opens a compressed FITS file.

## 1.46.0

- **The suite has a version of its own** (#898), no longer the window's. The title bar shows it: `AstroProc 1.5.0` for a release, `AstroProc 1.5.0+dev` for a copy with later changes. **About AstroProc** also lists the versions of the window (astrogui) and the shared code (astrocore) beside the tools'. The bug-report zip and a crash's copied error give the suite's version and the window's; Check setup's report and exported settings give the suite's. In the zip's `versions.json`, `astroproc` is now the suite's version and `astrogui` the window's. The number in the title bar is therefore lower than in window versions up to now; nothing was taken back.

## 1.45.0

- **Recent** on the Run tab lists your favourite folders and the last ten folders you ran or queued, and marks
the folder in the box as a favourite; in the Planner's Target view, **Recent** plans one of the last ten
targets you planned again. The lists are kept between starts (#30).

## 1.44.0

- The Planner tab's What's up list has a **Field** filter: any target, the ones that fit your best setup's
field, the ones that fit or need a mosaic of up to 4 panels, the ones that need a mosaic, or the ones too
small for it. The list changes at once without planning again, and the choice is remembered (#28).

## 1.43.0

- A folder dragged from the file manager and dropped onto the window becomes the Run tab's folder, ready to run
or queue. A file, more than one folder or a web link is refused, with a line in the status bar saying why
(#27).

## 1.42.0

- The computer stays awake while a run is going, so an overnight queue no longer stalls when the computer
goes to sleep. The screen can still turn off. Where AstroProc can't hold the computer awake, the run's log
says so at the start (#26).

## 1.41.0

- **Copy path** and **Show in folder** on single results and logs, and **Copy picture** (#221): every tab of the file viewer has Copy path, a picture tab also Copy picture; in the Results tab, right-click a picture to copy it, copy its path or show it in its folder; in the Queue tab, right-click a run to open its log, copy the log's path or show it in its folder.

## 1.40.0

- **Copy path** beside **Open folder** in the Results tab puts the folder shown's full path on the clipboard and says so in the status line (#85).

## 1.39.0

- **Try the sample** makes the sample's frames in AstroProc's own folder the first time, as the run's first step, with the tool's own Python (#336): the sample library is no longer kept in the repository or the download. A run can now have commands that go before the tool's own (`before`), and stops if one fails.

## 1.38.0

- The tool's own settings are on the Settings tab, not the Run tab (#843): an option that only sets one of the tool's settings for a run, such as lunarproc's `--colour` or planetproc's `--drizzle`, is left off the Run tab's tool options. The **Settings** box there names each one, and a value given one of them on the Run tab in an earlier version is named as no longer passed until you press **Forget**. Runs already in the queue, and the command line, are as before.

## 1.37.0

- A simpler run panel (#842): during a run the pane shows the stage chips, the progress bar and one row with **Full log**, the number of warnings so far and the tool's latest line. The full log is folded away until you press **Full log** (or **Ctrl+L**), and AstroProc remembers whether you left it open. Opened on any tab, the log gets its room there; the focus view opens it too.

## 1.36.1

- The Results tab's summary names the light groups a run calibrated with a synthetic flat (`calibrate.synthetic_flat`, #330), marked approximate.

## 1.36.0

- Compare two runs of one target (#213): **Compare…** in the Results tab (it was Compare settings…) now shows a picture of each run over the other, with a line you drag or a slider to see one or the other, or **Side by side**, above the settings that differ. Each run starts on its cover, and the other on its picture of the same name. In the gallery, a tile's **Compare with another run…** opens it for the tile's newest run.

## 1.35.0

- A results gallery (#80): **Gallery** in the Results tab shows one 200 px tile per session (a target on a night, or a capture) with its cover picture, target, date and tool, filtered by tool, target and date. A tile opens its newest run in **Folders**, and its menu lists the earlier runs. The cover is the picture you chose with **Use as cover**, else the tool's, else the tool's usual main picture. The tab opens on the view you used last.

## 1.34.1

- **Fix** ([#850](https://github.com/mayersjd/AstroProc/issues/850)): on Windows, the CPU and memory in the status bar no longer counts the console host, the Python launcher (`py.exe`) a `.venv`'s `python.exe` launcher, or any other launcher that starts the real Python with its own arguments (its own console host aside), as worker processes, so a run with 2 workers says 2, not 4. Their use is still added in.

## 1.34.0

- Star a run you want to keep (#220): **Star run** beside its note in the Results tab keeps a star in `starred.txt` in the run's folder, Latest runs marks it, and **Starred only** lists every starred run, however old.

## 1.33.1

- **Set up environment…** installs a tool's `requirements.lock` when it has one, the same versions as the one-click setup, so every `.venv` is built alike (#240). The program is built again when astrogui's lock file changes.

## 1.33.0

- More room for the log during a run (#136). The Run tab's options fold away while a run goes, with **Show options** to bring them back; picking another tool shows its options too, so another run can still be set up and added to the queue. **View ▸ Focus on the run** (Ctrl+Shift+F) hides the tool list and gives the log most of the window; the tabs and the Queue stay, and it ends by itself when the queue has finished.

## 1.32.0

- A menu bar (File, Tools, Help) in place of the toolbar. The help opens in a window of its own (Help ▸
User guide, F1) instead of a tab. Reload tools (F5) and the toolbar's Open results folder are gone:
AstroProc reads the tools when it starts, and the Results tab has its own Open folder. The Planner tab is
greyed unless the planner is the tool picked. Ctrl+1 to Ctrl+7 go to the tabs, and Ctrl+Q quits. Closes #137.

## 1.31.0

- A file viewer: a result's files open inside AstroProc, one window with a tab for each. Pictures keep the
zoom, pan and arrow keys; 16-bit and 32-bit TIFF and FITS pictures are stretched for display, with a FITS
file's header beside it; GIFs and MP4s play; JSON shows as a tree, Markdown and HTML as pages, text and logs
with Find; SER, NPY and NPZ files get a summary. A CSV can be edited and saved, changing only the edited
cells (a .bak keeps the file as it was); one a run is still writing opens read-only. numpy and astropy are
now among AstroProc's requirements. Closes #81.

## 1.30.67

- Split the docs link and the buttons out of showing a step of the tour; the tour shows the same steps (#104).

## 1.30.66

- Split making a setting's list of choices and its text box out of making its editor; the Settings tab shows the same editors (#104).

## 1.30.65

- Split showing a value in a setting's editor out of resetting one setting to its default; it resets the same (#104).

## 1.30.64

- Split why a tool's settings can't be edited and finding its editing state out of choosing a tool on the Settings tab; it shows the same (#104).

## 1.30.63

- Split walking a run folder out of the Results tab's scan; it finds the same pictures and files (#104).

## 1.30.62

- Split checking a queued run's tool and gathering what earlier runs say about timing out of starting the run; runs start the same (#104).

## 1.30.61

- Split listing the documents out of rebuilding the Help tab's list; it lists the same documents (#104).

## 1.30.60

- Split the count of differing settings and the note on where they come from out of comparing two runs; the dialog shows the same (#104).

## 1.30.59

- Split finding the screen a window mostly covers and keeping it on that screen out of fitting windows to the screen; windows open in the same place (#104).

## 1.30.58

- Split the handling of one key out of learning site names and coordinates for a shared bundle; it learns the same (#104).

## 1.30.57

- Split reading a cover file and checking the picture it names out of finding a run's cover; it finds the same covers (#104).

## 1.30.56

- Split the pictures, other files and time taken lines out of the Results tab's run summary; it writes the same summary (#104).

## 1.30.55

- Split the chosen and couldn't-choose wording out of the image-scale setup note; it writes the same notes (#104).

## 1.30.54

- Split the console's general help and a command's help out of its help lookup; it shows the same help (#104).

## 1.30.53

- Split the wording of the "pick up where AstroProc stopped" question out of the queue; it asks the same (#104).

## 1.30.52

- Split the planner's nights table rows out of the plan view; it shows the same nights (#104).

## 1.30.51

- Split the optics history dialog's reload into smaller steps; it shows the same setups and note (#104).

## 1.30.50

- Split the Gear tab's clean-up after removing a part; it leaves the same setups and folders (#104).

## 1.30.49

- Split how the Gear tab fills a setup's camera, optic, accessory and mount choices; it offers the same choices (#104).

## 1.30.48

- Split the choose dialog's filter into smaller steps; it shows the same items (#104).

## 1.30.47

- Split how the frame browser reads one light from manifest.csv; it reads the same frames (#104).

## 1.30.46

- Split how AstroProc finds the way to start a tool into smaller steps; it finds the same one (#104).

## 1.30.45

- Split how the console puts a command's plain values on its positional option; it reads commands the same (#104).

## 1.30.44

- Internal: importing settings reads the file, and asks about another tool's settings, in their own methods, with no change in what it does (part of #104).

## 1.30.43

- Internal: the Planner's check for a changed planning tool, and its note when there is none, each have their own helper, with no change in what it does (part of #104).

## 1.30.42

- Internal: what the main window shows of a finished run's results is its own method, with no change in what it does (part of #104).

## 1.30.41

- Internal: the optics history window's findings, baseline and sessions table each have their own helper, with no change in what it shows (part of #104).

## 1.30.40

- Internal: the Add photos dialog makes its copy plan, and the reason it can't, in its own method, with no change in what it shows (part of #104).

## 1.30.39

- Internal: the Choose dialog builds each row of its list in its own method, with no change in the list (part of #104).

## 1.30.38

- Internal: the console sets job options through a table and two small helpers, with no change in what a command line does (part of #104).

## 1.30.37

- Internal: the packaged program's self-test checks its icons and writes its report in their own helpers, with no change in its output (part of #104).

## 1.30.36

- Internal: the frame browser's class changes are made in their own helper, with no change in what is written (part of #104).

## 1.30.35

- Internal: tool discovery reads its cache, and decides whether a tool's cached answer fits, in their own helpers, with no change in the tools found (part of #104).

## 1.30.34

- Internal: the gear readout's measured scale lines are built by their own helpers, with no change in the lines (part of #104).

## 1.30.33

- Internal: the disk space count's test for folders to skip is its own helper, with no change in the counts (part of #104).

## 1.30.32

- Split the support bundle's scrubbing of JSON into smaller steps; it scrubs the same (#104).

## 1.30.31

- Split the frames dialog's list filling into smaller steps; it lists the same (#104).

## 1.30.30

- Split the Gear tab's field greying into smaller steps; it greys the same fields (#104).

## 1.30.29

- Split the Gear tab's form-field maker into smaller steps; it makes the same fields (#104).

## 1.30.28

- Split the Run tab's job building into smaller steps; it builds the same jobs (#104).

## 1.30.27

- Split the Run tab's short tool description into smaller steps; it shortens the same (#104).

## 1.30.26

- Split the planner's Save to library step into smaller steps; it saves the same runs (#104).

## 1.30.25

- Split the planner's framing preview into smaller steps; it shows the same (#104).

## 1.30.24

- Split a job's description (its name in the queue and its tooltip) into smaller steps; it reads the same (#104).

## 1.30.23

- Split the Results tab's run summary and stage list into smaller steps; they read runs the same (#104).

## 1.30.22

- Split the job runner's main step into smaller steps; jobs run the same (#104).

## 1.30.21

- Split the history chart's drawing into smaller steps; it draws the same (#104).

## 1.30.20

- Split the queue panel's list refresh and its button states into small steps; the queue tab looks and behaves exactly as before (#104).

## 1.30.19

- Split the frame browser's frame description into smaller helpers (no change in behaviour).

## 1.30.18

- Window layout: the wrapping row layout's placement is split into packing items into lines, sharing a line's spare width and laying out one line (#104); nothing visible changes.

## 1.30.17

- Settings import: the check of a value against its setting is split into a choice check and a kind check (#104); the same values are accepted, with the same messages.

## 1.30.16

- Gear tab: the values worked out under a part's fields (pixel and sensor size, focal ratio, a setup's scale, a filter's band) each come from their own function (#104); nothing visible changes.

## 1.30.15

- Run tab: the checks before a run (its folder, required options, settings that can't be used, overwrite) are split into one method each (#104); nothing visible changes.

## 1.30.14

- Settings tab: the filter's work on each section and its "no setting matches" message are split out (#104); nothing visible changes.

## 1.30.13

- Bug report: finding a run's report.json files is split into small steps (#104); the zip holds the same reports.

## 1.30.12

- Gear tab: a field's value is read through a table by kind in place of a chain of ifs (#104); nothing visible changes.

## 1.30.11

- Run tab: the option field builder `_field` split into a tick box, a choice list and a text box (#104); nothing visible changes.

## 1.30.10

- Run tab: `set_tool` split into the empty tab, the title, the error box, the input hint and the command lists (#104); nothing visible changes.

## 1.30.9

- Choosing targets: the list run's reader split into reading stderr, parsing a line and passing events on (#104); nothing visible changes.

## 1.30.8

- Gear tab: `refresh_offers` split into reading the runs, finding the offers and drawing one row (#104); nothing visible changes.

## 1.30.7

- Results tab: `show_folder` split into the cover, the thumbnails and the counts (#104); nothing visible changes.

## 1.30.6

- Split how the main window lists the tools it found (`ui/main_window._fill_tools`) into steps for the tool list, the line under it and the questions asked once at start (complexity 27 to 10); the window shows the same as before (#104).

## 1.30.5

- Split how the Planner tab fills itself in when the planner starts (`ui/planner_panel._show_hello`) into steps for the gear, the framing and the sky list (complexity 24 to 10); the tab fills in the same as before (#104).

## 1.30.4

- Split what the Run tab updates when the command changes (`ui/run_panel._command_changed`) into steps for the review box, the option rows, the Choose button and the command's description (complexity 23 to 7); the tab shows the same as before (#104).

## 1.30.3

- Split the Site tab's status refresh (`ui/site_panel._status`) into the line that describes the site and the step that enables its buttons (complexity 23 to 10); the tab shows the same text and buttons as before (#104).

## 1.30.2

- Split how a queued job becomes command-line arguments (`core/jobs.build_args`) into a table of the flags a job may pass and one step that adds each (complexity 23 to 10); every job runs with the same arguments as before (#104).

## 1.30.1

- Split the help-text reader (`core/helpparse.parse_help`) into the steps that start, close and type each argument (complexity 27 to 8); the Run tab reads every tool's options as before (#104).

## 1.30.0

- **Add photos…** in the Run tab copies photos from a camera card or another folder into the photo library, into the folders the tools look for ([#479](https://github.com/mayersjd/AstroProc/issues/479)). You choose the files, say what they are (lights, darks, flats, bias or dark flats) and name the target; nights come from the files' times, noon to noon. Files are copied, never moved or changed; a file already there is skipped, and a different one with the same name gets a new name, so nothing is overwritten.

## 1.29.4

- A tool's shipped example settings file (`<tool>_settings.example.json`) isn't offered as a settings profile; your own copy, `<tool>_settings.json`, is ([#486](https://github.com/mayersjd/AstroProc/issues/486)). The five tools that shipped `<tool>_settings.json` now ship it as an example, and git ignores the real name, so a pull never meets your edits. On a fresh install, astroplan's settings no longer show its five example targets as changed from the default.

## 1.29.3

- **Try the sample** ends without warnings ([#476](https://github.com/mayersjd/AstroProc/issues/476)): the sample library's flats are now as bright as the flat check asks, and the sample run doesn't plate-solve, since its stars are invented and could never be matched (with ASTAP installed, every sample run warned "not solved"). Its log says plainly that plate solving is off.

## 1.29.2

- Window fixes from the first-time-user audit:
  - Cancel pressed just as a run starts now stops it; before, the tool could run to the end ([#487](https://github.com/mayersjd/AstroProc/issues/487)). A cancelled run's last line and status tooltip say it was stopped with Cancel, not the exit code the kill gave, which on Windows read as "nothing to process" ([#486](https://github.com/mayersjd/AstroProc/issues/486)).
  - **Check setup:** the two Gaia rows (deep-sky and comet) no longer ask the same mirrors at the same moment, so they stop disagreeing from one check to the next. When any mirror answered, the advice is to try again later, not to blame a firewall ([#462](https://github.com/mayersjd/AstroProc/issues/462)).
  - The library question has a **How to arrange it…** button, and AstroProc settings a *Library folders* link, both opening that page in Help ([#479](https://github.com/mayersjd/AstroProc/issues/479)). The Site tab links the guide's section on your site ([#482](https://github.com/mayersjd/AstroProc/issues/482)). Help now goes to a heading a link names, instead of the top of the page.

## 1.29.1

- Building the AstroProc program during setup shows only PyInstaller's warnings and errors, not hundreds of INFO lines ([#475](https://github.com/mayersjd/AstroProc/issues/475)); `build_exe.py --verbose` shows them all.

## 1.29.0

- Fixes from the first-time-user audit of the window ([#460](https://github.com/mayersjd/AstroProc/issues/460), [#461](https://github.com/mayersjd/AstroProc/issues/461), [#464](https://github.com/mayersjd/AstroProc/issues/464), [#465](https://github.com/mayersjd/AstroProc/issues/465), [#472](https://github.com/mayersjd/AstroProc/issues/472), [#473](https://github.com/mayersjd/AstroProc/issues/473), [#474](https://github.com/mayersjd/AstroProc/issues/474), [#477](https://github.com/mayersjd/AstroProc/issues/477), [#478](https://github.com/mayersjd/AstroProc/issues/478), [#479](https://github.com/mayersjd/AstroProc/issues/479), [#481](https://github.com/mayersjd/AstroProc/issues/481), [#482](https://github.com/mayersjd/AstroProc/issues/482), [#484](https://github.com/mayersjd/AstroProc/issues/484), [#486](https://github.com/mayersjd/AstroProc/issues/486)):
  - Run now and Add to queue sit in a bar below the Run tab's form, always in view.
  - The toolbar always names the photo library (shortened in the middle when it must be); the tool buttons drop their words when the window is narrow. Hover it for the whole library and tools paths.
  - Changing the photo library clears the Results tab: no pictures of the old library's run stay on show.
  - A run restored at start is named by its tool, with its stage chips.
  - Citation links in Help go to their reference; developer documents are listed last, under "For developers".
  - The library picker starts in your Pictures folder, and its question says what to do when no photos are sorted yet.
  - Cancel also ends a run that paused for review. The review banner first says that Continue is all that's needed.
  - On tabs other than Run and Queue, the run pane shows only its top (title, progress, any pause or failure banner), so the Results tab keeps its room.
  - Moving with Tab shows an outline around the control that has the keyboard focus. Tooltips are readable in the dark theme.
  - When no photos were found, the run pane links to the Library folders page.
  - AstroProc settings fold the tools folder and Python per tool away under Advanced. Dialogs open over the window.
  - The Site tab says how to find your coordinates. The Settings filter says how many settings it shows. The Planner's checkbox reads "Work offline". "Pick up where you left off" has Run again and Not now buttons. The tour's words are plainer, and its cards for tabs sit at the bottom of the window.

## 1.28.13

- The text shown for a frame on a contact sheet is built by smaller helpers. The text is unchanged.

## 1.28.12

- The per-frame focal length line in the gear details is built by smaller helpers. The line is unchanged.

## 1.28.11

- The tool probe (`discovery.probe`) is split into smaller helpers. What the app finds out about each tool is unchanged.

## 1.28.10

- The gear editor's field setter is split into smaller helpers. The editor behaves the same.

## 1.28.9

- Split the gear editor's field change into smaller helpers; editing is unchanged (#104).

## 1.28.8

- Split the planner's sky list update into smaller helpers; the list is unchanged (#104).

## 1.28.7

- Split the console line completion into smaller helpers; completion is unchanged (#104).

## 1.28.6

- The settings form value parser (`core.profiles.parse_value`) is split into smaller helpers (complexity 30 to 11). What each typed value becomes is unchanged.

## 1.28.5

- Split the gear summary into smaller helpers. The lines it shows are unchanged (#104).

## 1.28.4

- Split the progress panel's update_job into smaller helpers. What the panel shows is unchanged (#104).

## 1.28.3

- The command line's option reading is split into smaller steps, with no change in behaviour (#104)

## 1.28.2

- Split the bug-report bundle maker into smaller helpers; the bundle is unchanged (#104)

## 1.28.1

- Each job event has its own handler in the event tracker; no change in behaviour (#104)

## 1.28.0

- **Stages…** in the Results tab shows a run stage by stage: each stage's picture and what it did, in order, with the chosen stage's before and after side by side (#239)

## 1.27.0

- Pause and resume a running run, drag queued runs into a new order, and start the queue by itself at a set time (#235)

## 1.26.0

- **Over time…** in Results: one target's results from every night, side by side in date order, each with its newest run's cover picture (#232)

## 1.25.0

- A frame browser: **Check frames…** on a run paused for review, or **Frames…** on a run in Results, steps through a night's light frames in the order they were taken with their grades and why each was rejected, and accepts or rejects one by hand. The choice is saved in the run's manifest.csv at once, so Continue and later runs of the night use it (#202)

## 1.24.0

- A command line under the log: type a tool command, Enter adds it to the queue and Shift+Enter runs it now. It is checked against the tool's own commands and options first, with history, Tab completion and `queue`, `continue`, `cancel`, `tools` and `help` (#214)

## 1.23.0

- **Gear seen in your runs, offered in the Gear tab** (#234): a camera or focal length that the newest runs recorded (`gear.json`, a capture's `session.json` or `report.json`: new `core/gearseen.py`) and that none of your setups matches is offered above the tabs, with **Add** (the camera, lens or telescope and a setup, unsaved, the new setup shown, or the camera when its pixel size is still to type) and **Not now** (hidden until AstroProc starts again). Nothing changes until Add and nothing is written until Save. Needs astrocore 1.20.0 for the offers; with an older one the tab works as before (#234)

## 1.22.0

- Results: the picture a tool named as a run's cover (its `cover.json`) shows first among the run's pictures, marked "(cover)" (#212)

## 1.21.0

- Results: **Compare settings…** beside a run's note lists the settings that differ between that run and another run of the same target, with both values, from what each run's report recorded (needs astrocore 1.17.0 in the tools folder) (#199)

## 1.20.0

- The Planner tab uses your site's horizon profile: a Behind horizon column in a target's nights shows the hours it hides, and What's up says when a profile is in use (#211)

## 1.19.0

- The Site tab has a Horizon box for each site: what blocks the sky there, one azimuth and altitude a line, typed in or read with Import… from another program's horizon file (N.I.N.A.'s `.hrz`, Stellarium, Cartes du Ciel, APT). A line under it sums up the profile, and a line that isn't a pair is named before saving (#196).

## 1.18.0

- Hand-edited files are checked field by field when they open, each problem named with its place: the Gear and Site tabs list a wrong type or a key the tools don't use under the form, a profile value of the wrong type is named and its default used until it is fixed, and Check setup reports the same for the gear and site files, a key the tools don't use as a warning (#228).

## 1.17.0

- While a run goes, the status bar shows the CPU and memory the tool and its worker processes use, updated every 3 seconds; pointing at it names the number of workers and the computer's cores and memory. AstroProc now installs psutil for this. An AstroProc environment set up before this version shows nothing there until it is set up again (#227).

## 1.16.0

- A Retired tick for each setup, camera, telescope or lens, accessory, filter and mount in the Gear tab. Retired gear stays in the gear file for old results but is marked "(retired)" in the lists and left out of the pick lists: the setup form's camera, optic, accessory, filter and mount choices (unless the setup shown uses it), the folder list's setups and the Run tab's gear setups. A folder already tied to a retired setup keeps it (#215).

## 1.15.0

- On a contact sheet in the picture viewer, pointing at a frame shows its class, why it was rejected (one reason a line), whether its class was set by hand, and its notes, read from the run's `manifest.csv` (#225).

## 1.14.0

- A duplicate-run guard: when an earlier run finished with the same inputs, settings and versions and its results are still there, **Run now** and **Add to queue** ask "Same run again?" and name that run's folder; **No** queues nothing and shows the earlier results. Each run's fingerprint is kept with it in the queue's history (#224).

## 1.13.0

- A note of your own on a run: **Add note…** in the Results tab keeps it in `note.txt` in the run's folder, and it shows under the run's summary and in the Latest runs tooltip (#219). It's a file of its own rather than part of `report.json`, which the tools write again when a run continues.

## 1.12.0

- In the Settings tab, a **Reset** beside each changed setting sets it back to its default (unsaved, like **All defaults**); it also clears a value that won't parse. The filter and the bold changed values were there already (#218).

## 1.11.0

- **Export…** in the Settings tab saves a tool's settings as a file (the ones changed from the defaults, marked with the tool), for **Import…** on another computer. Import… now checks a file first: values that don't fit their settings are named and nothing is imported, and a file exported from another tool is asked about (#226).

## 1.10.0

- After quitting during a run, the next start offers to run the stopped run again from the start, first in the queue, and to carry on with the queue if it was running. Nothing starts until you say yes, and it's asked once. A run left running when AstroProc stopped without quitting is offered too, on its own (#217).

## 1.9.0

- A stage that runs far longer than usual (more than 3 times the median of its earlier runs, and at least 2 minutes) is flagged with a warning in the log and a note beside the progress bar; **Stop a run when a stage runs far longer than usual**, under Runs in AstroProc settings and off by default, stops it there. Each run keeps its stages' times (`stage_seconds`) for the next comparison (#229).

## 1.8.0

- **F8** continues a paused run and **Shift+F8** continues it to the end, from any tab; the Continue buttons name them in their tooltips (#216).

## 1.7.0

- A free-space check before a run: AstroProc measures the input and estimates the output from the tool's earlier runs (or a rough rule per tool), and when the disk the output goes to is short, the run starts with a warning naming the space needed and free. Each run records `input_bytes` and `output_bytes` for the next estimate (#222).

## 1.6.0

- A run that stops on an unexpected error says so on its banner, keeps the stack trace, and offers **Copy error**: the error and trace, with paths, your name and your site taken out, for a GitHub issue. **Bug report** includes the run's `crash.txt` (#241).

## 1.5.0

- The Results tab says how long a run took, stage by stage, from its `stage_times.json` (#236).

## 1.4.9

- The Run tab shows a field with **Browse…** for the files a command takes, such as **Other** → **Process one capture file** (planetproc, solarproc and lunarproc) and planetproc's **Sharpen a stack** and **Learn a look**. For a burst, Browse… picks several files at once. Before, the file had to be typed into Extra arguments, which still works.

## 1.4.8

- Removed `GENERIC_METAVARS` from `core/helpparse.py`: nothing used it. No change to the window.

## 1.4.7

- The Planner tab fits the smallest window (720 x 460) again, so it no longer scrolls sideways and the *Update comet/asteroid lists* button isn't cut off. The Framing view's controls ask only for the width they need: its drop-downs no longer insist on their longest entry, and the button that turns the camera to the angle with the fewest panels is now *Use the best angle* (its tooltip says what it does). A form's field moves under its label when the row is too narrow for both. `tests/fit_check.py` checks the Planner's width at the smallest window.

## 1.4.6

- The window's guide is split in two. [The AstroProc window](README.md) is about using it, one section for each part of the window. [Developing the AstroProc window](DEVELOPING.md) says how tools are found and run, how the program is built, and what the tests check. The Help tab lists the new page, and each tool's "how it works" page beside its README. The tour's links open the section about the part of the window they show.

## 1.4.5

- The Help tab lists three new pages after the install guide: **Library folders** (how each tool finds your photos), **Troubleshooting** and the **Glossary**.

## 1.4.4

- The Help tab lists a new page, **Installing AstroProc**, after the README. The documents for contributors (the roadmap, the tool interface spec and the UI style guide) now come after the ones a user needs.

## 1.4.3

- The Run tab's **Workers** box now explains workers for the selected tool, using that tool's own `--workers` help. For planetproc, for example, a worker is one capture processed in parallel. Before, every tool showed deep-sky's stacking note. Tools that take no workers (solarproc, lunarproc) still grey it out and say why.

## 1.4.2

- When AstroProc can't load PySide6, its message now fits the system: it names setup.bat on Windows, setup.command on macOS and ./setup.sh on Linux. A downloaded program is told to download AstroProc again, and on Linux that it needs glibc 2.35 or newer. Before, every system was told to run `py -3.13 -m pip ...`, which exists only on Windows.

## 1.4.1

- Continue and the review text understand the new resume commands, which start with `python -m <tool>`, so a paused run's message still shows without its command line.

## 1.4.0

- **A first-run tour** ([#76](https://github.com/mayersjd/AstroProc/issues/76)). The first time AstroProc starts,
after the photo library and the set-up offer, a short tour dims the window and lights one part at a time: the tool
list, each tab and the run panel, each with a few plain sentences and a link to its page on the docs site.
**Next**, **Back** and **Skip tour** (or the arrow keys and Esc) move through it. Its last step offers **Try the
sample**: the bundled synthetic library is copied into AstroProc's own folder and Deep-sky processing runs on it
with the sample's gear and site files, so your photo library, gear and site are not touched; the Results tab opens
on what it made. **Take the tour**, in the Help tab and in the menu beside the toolbar's **Help**, shows it again
at any time, and an update that adds steps shows just those once. A run can now carry its own environment
variables (kept when it is run again or continued), which is how the sample run reads the sample's files.

## 1.3.0

- **Set up all tools**, for a downloaded release. The program carries its own Python, but the tools don't, and a
  new computer may have no Python at all. When the program starts and some tools have no environment yet, it
  offers to set them all up at once (once per start; **Not now** leaves it). The run goes through the queue and
  its log, using the one-click setup beside the tools folder (`setup.bat`, `setup.sh`), which installs uv and lets
  it download Python 3.13 when they are missing. It keeps the program as it is (no build) and adds the desktop
  shortcut to it.
- **Set up environment…** for one tool uses the same one-click setup when it is there, so it works without a
  Python on the computer and gives the tool the same Python 3.13 environment the one-click setup does. Without it
  (a copy with no `setup.bat`/`setup.sh`), it works as before with the computer's Python and pip.
- A set-up run that doesn't finish is shown as failed (it showed "found nothing to process").
- macOS: when the system runs a downloaded `AstroProc.app` from a protected copy (App Translocation, which hides
  the `_tools` folder beside it), the tool list says so and how to fix it.
- Setup: `setup_all.py --keep-exe` keeps the program that is already there: no build, and no `.venv` for
  astrogui, which only building and running from source need.
- **Sample data for every tool.** eclipseproc, cometproc and astroplan now have samples like the others: a
  synthetic total eclipse (54 raw files, a camera clock 83 s fast), the real comet NEOWISE on its real sky
  (JPL Horizons and Gaia, kept in a small file so the library builds offline), and a sample astroplan profile.
  `_tools/sample_data` builds them, `run_samples.py` runs all seven tools on them, and the user guide shows the
  results. The library is now about 22 MB. Making them found a bug in eclipseproc, fixed in its 1.0.1.

## 1.2.0

- UI polish: pictures in the app icon's style, and the window's rough edges.
  - **Icons.** Each tool has its own round badge in the tool list (32 px, beside both lines), the Run tab's
    title and the Help list, in place of the emoji (which looked different on every system, and 🪐 was missing
    from older fonts); a tool that can't run gets an amber "!" badge. The toolbar, the main tabs, the Gear tabs,
    the Planner's tabs and the queue's statuses have small icons; the ▲ ▼ ◀ ▶ buttons and the ★ ✔ ⚠ marks are
    drawn icons now. Pictures are in `astrogui/ui/art` (see its README), loaded by `ui/look.py`; a missing one
    falls back to the old character.
  - **The window has the app icon** (title bar, taskbar, Alt-Tab) also when AstroProc runs from its `.venv`, and
    on Linux the window is tied to the menu entry (`astroproc.desktop`, `StartupWMClass=AstroProc`).
  - **Empty views say what to do**: an empty queue, the Results tab before the first run (no more tree showing
    only "/"), an empty Gear list; the tool list says "Finding tools…" while it waits.
  - **About AstroProc** (the Help button's menu): the icon, the version, each tool's version, the licence, links
    to the user guide and the data credits.
  - The selection and the main button take the icon's indigo; links its periwinkle.
  - The Run tab shows two lines of a tool's description with More…, so the form starts higher.
  - The Gear tab's "Telescopes and lenses" tab is "Optics" (the full name in its tooltip), so the tabs fit.
  - A long setting value (a list of targets) shows from its start, all of it in its tooltip.
- **Fix**: Check setup opened about 200 px wide (a dialog with a parent starts at 100 x 30, which the fit to the
  screen kept); it opens at 900 x 640.
- **Fix**: AstroProc settings squeezed its "Python per tool" rows (text cut off) once there were seven tools; the
  dialog is as tall as its contents.
- **Fix**: the Planner's picture panes lost their hint ("… appears here") and stayed blank when there was no
  picture.
- A UI style guide for anyone changing the window: `_tools/docs/UI-STYLE-GUIDE.md` (also in the Help tab):
  colours, text, layout helpers, icons, empty states and a checklist.
- Second pass of the polish (the GUI audit of 4 December), brought in line with the style guide:
  - **Running.** Each log line shows once (the live output no longer repeats what the log file already had).
    A paused or stopped run shown from its log has its stage chips right. The review message says what to
    check without the tool's command line or another tool's file names. A failed run has a red message that
    says what failed and what to do, with **Run again**. The bar takes the run's status colour. In a short
    window the run panel scrolls and the tabs keep their room.
  - **Words, not command-line names.** Option labels are in sentence case ("Output folder"), with placeholders
    taken from the help. Settings show readable names with units ("Maximum gap (s)"), Yes/No defaults and the
    key in the tooltip; a filter that matches nothing says so. Runs in the queue are named by the tool's title,
    and a continued run is one row with its paused part folded under it. The settings file in a tool's folder
    is "Tool folder settings". Gear choices are words ("Filter wheel", "DSLR") and counts agree with their
    number.
  - **Results**: the summary says whether it covers one run, a target or everything so far; Latest runs are two
    short lines; picture captions are file names. **Planner**: the status line drops the tool's prefix and is
    coloured for warnings; the eclipse list says once that it is offline. **Gear**: the Folders tab has an
    empty state.
  - **Keyboard**: Ctrl+Enter runs, Ctrl+Shift+Enter queues, Ctrl+1 to Ctrl+8 change tabs, F5 reloads the tools,
    Ctrl+, opens AstroProc settings. Icon-only buttons have names a screen reader can say. Enter in Choose…'s
    filter goes to the list instead of closing the dialog. Help's headings are no longer greyed.
  - Open results folder with no library (or no results yet) says why. Message boxes have titles and curly
    quotes; Browse… buttons show their word. Check setup groups pytest's warnings into one line.
  - The style guide gains progress, logs, charts, names, numbers, tool text, message boxes and keyboard
    sections; colours in the code all come from it (checked by `tests/look_check.py`).
- Third pass (the GUI audit's re-check): every earlier fix verified, and what it found fixed.
  - **Fix: Run again** (the failed run's banner, the Queue) dropped the run's gear setup, site and gear
    confirmation, so a failed run was run again with Auto gear and the usual site. It now repeats every choice
    (`Job.again()`).
  - **Fix: Clear finished** also removed runs paused for review, which then couldn't be continued. They stay.
  - **Fix: Import…** in the Settings tab replaced a saved profile of the same name without asking. It asks, as
    Save as… does.
  - **Fix**: with no photo library chosen, the Planner kept its orbit lists in the planning tool's own folder;
    they go in AstroProc's data folder until there is a library.
  - Pause messages lose their command line however the tool words it ("continue with: …" in every gear check
    and in cometproc's reviews), and keep what comes after it (deepskyproc's calibration check). A gear check
    says what **Continue** does.
  - A run that found nothing to process says where it looked, what the tool looks for and what to do. A
    cancelled run's stage chip says "Cancelled here" (it stayed blue). The exit code is in a tooltip.
  - The first start without a library: the Run tab says so with **Choose library…**; Results says so instead of
    showing the disk's root folder, and greys what needs a library.
  - Tool descriptions end at a sentence or a clause break, not mid-phrase ("…then per…"); the blank band under
    the Folder row is gone. Option placeholders say what the option is for (not "ID"); "ISO", "Filter ND",
    "F-ratio", "Results folder".
  - Settings: a value that won't parse is said in words in the tab ("Stack: Sigma: expected a number"), messages
    name settings that way, the selected setting's whole description shows under the list (a long About was
    cut), a list reads "natural, eye".
  - Gear: Save is greyed while there are problems to fix, Revert and Folders' Remove say why they are greyed,
    "×" in sizes. Planner: a long warning no longer pushes the buttons onto a new line, "85 %", "2 × 1",
    "Site: Auto (your usual site)" as in the Run tab, an empty Eclipses list says what to do, Plan the selected
    target is greyed until one is selected. Planner and set-up runs are named by the tool's title.
  - AstroProc settings: no Windows-only examples on other systems, tools by title, and a folder that doesn't
    exist is said before OK takes it. Check setup no longer counts missing pytest (only the tests use it) as a
    warning. Optics history, the picture viewer and many buttons got tooltips, greyed reasons and the right
    units; form labels end with a colon everywhere; message boxes say what you were doing.
- `AstroProc --selftest` also checks that the pictures were bundled and draw. New checks `tests/look_check.py`
  (also: no colour written as a hex outside `common.py`) and `tests/audit_check.py`.
  Run setup again after the update so the program is rebuilt.

## 1.1.1

- The icon reads better at small sizes: the aperture blades are pale periwinkle round a near-black
  opening (they were mid-blues close to the opening's own colour, so at 16-32 px the lens blurred into one blue
  disc), the inner violet ring is gone, and the blade gaps and the opening are larger. Same on Windows, macOS
  and Linux. Run setup again after the update so the program is rebuilt with it. `icons/`.

## 1.1.0

- AstroProc has an icon: a telescope aperture with an "AP" badge, in navy, violet and gold. It is built
  into `AstroProc.exe` (Windows) and `AstroProc.app` (macOS, on a rounded-square tile); on Linux setup installs
  it into your icon theme (`~/.local/share/icons/hicolor`) and the application-menu entry uses it; the Windows
  desktop shortcut uses it too when it points at the launcher script. At 16 and 20 px the badge is left off
  (it can't be read). A changed icon counts as a change to AstroProc, so run setup again after the update and
  the program is rebuilt with it. `icons/` (new, with its README), `astrogui.spec`, `build_exe.py`,
  `setup_all.py`; `tests/exe_check.py`, `tests/launcher_check.py`.

## 1.0.1

- **Fix**: tzdata is a requirement, so the optics history follows a named site zone on Windows.

## 1.0.0

- **1.0**: The first public release.. Nothing on screen changes.

## 0.29.5

- The Help tab no longer lists the completed roadmap (`ROADMAP-DONE.md` stays with the project's archive, not the public repository); the build no longer bundles it.

## 0.29.4

- The version history moved here from the README's *Changes* section.

## 0.29.3

- The Run panel's and the main window's set-up split into `_build_*` methods; nothing on screen
  changes.

## 0.29.2

- The mouse wheel really does leave a drop-down or number box alone when the pointer is only over it (bug;
  the 0.15.3 fix did not work with a real mouse, because Qt focused the field on the wheel turn before the check).
  Click into a field, or Tab to it, to change it with the wheel. `ui/common.py`; `tests/wheel_check.py`. Run setup
  again after the update so the program is rebuilt.

## 0.29.1

- The Framing view's picture fits the window (bug). With many setups, the readouts and warnings under the
  controls made the whole view taller than the window, so a large picture ran off the bottom of the screen. The
  controls now scroll on their own, and the Planner tab takes the window's height whenever its contents can be
  that small. `ui/planner_panel.py`; `tests/framing_resize_check.py`. Run setup again after the update so the
  program is rebuilt.

## 0.29.0

- **Optics history** in the Results tab (roadmap *Optics and sky history across nights*): a chart per
  gear setup of its nights' star size, elongation, star count, sky level, target altitude and Moon, from the
  library's `_processed\_calibration\optics_history.csv` (deepskyproc 0.23 and cometproc 0.25 write it), with
  astrocore's drift findings above it. AstroProc reads the CSV through the tools folder's own
  `astrocore/astrocore/history.py` (`core/historylib.py`, as the gear and site files), so it needs astrocore
  0.47. `ui/history_dialog.py`; `tests/history_check.py`. Run setup again after the update so the program is
  rebuilt with the button.

## 0.28.0

- What doesn't apply to the selection is **greyed with a reason on hover** instead of hidden or left
  looking usable: the Run tab's options a command doesn't take, the whole form of a tool that can't
  run, **Run now** and **Set up environment…** while a run goes, the Settings tab and its buttons, **Lock to this
  camera** and the filter wheel list in the Gear tab, and the Planner views and buttons that need a site or a
  target. `ui/common.set_applies`; `tests/grey_check.py`.

## 0.27.0

- A **Bug report** button beside the run's log and in the Queue tab zips the run's
  log, job, settings, `report.json` files and the versions, with paths, user and computer names and the
  observing site taken out. `core/bundle.py`, `core/scrub.py`; `tests/bundle_check.py`. Run setup
  again after the update so the program is rebuilt with the button.

## 0.26.1

- The roadmap is two documents: `ROADMAP.md` for what is still open and
  `ROADMAP-DONE.md` for what is done, both in the Help tab.

## 0.26.0

- **Check setup**: a toolbar button and `_tools/doctor.py` (`doctor.bat`, `doctor.sh`)
  check each tool's environment, ASTAP, disk space, the gear and site files and the online services, and
  name the fix for each problem. `core/doctor.py`, `ui/doctor_dialog.py`; `tests/doctor_check.py`. Run
  setup again after the update so the program is rebuilt with the button. PySide6 6.12.0 is no longer
  installed on Python before 3.12: it loses references to `True` and `None` there, and Python crashes.

## 0.25.0

- One `_processed` folder. AstroProc no longer assumes the folder holding `_tools` is the photo library: the first start asks for the library, and nothing runs or is saved from the Planner until one is chosen (the AstroProc folder can still be chosen). The Run tab's remembered folders follow a change of library, and a remembered AstroProc folder becomes the chosen library, so a later run can't write a second `_processed` there. Existing results are not moved. `ui/main_window.py`, `ui/run_panel.py`, `ui/dialogs.py`; `tests/library_check.py`.

## 0.24.1

- Long words no longer set a label's minimum width. On Windows the
  window's contents still asked for 1156 to 1312 px against its 720 px minimum: Windows' text is about twice as
  wide as the Linux test machine's, so a word-wrapped label's longest word (a tools path, a path in the review
  banner) was 450 to 530 px. New `WrapLabel` (`ui/common.py`): a word-wrapped label that allows a line break
  inside any unbroken run of more than 24 characters (`allow_breaks`), so it asks for a dozen characters at
  most; `muted()`, `empty_state()`, the tools note and the review banner use it, and `breakable()` shares the
  rule. `tests/fit_check.py` now runs its whole sequence a second time with the text twice the size (it fails
  without this change). Nothing else about the window changes.

## 0.24.0

- A polish pass over the whole window. Rows of buttons wrap onto a second line instead of
  making the tab wider than the window (every tab now fits at the smallest window size, no sideways scrolling);
  long paths wrap or are shortened with "…"; long drop-downs and tick boxes no longer widen a tab. The run panel
  under the tabs is one line and a hint until a run is shown, then takes 40 % of the height. Each tool is listed
  once with one name, a tool that can't run says what to do, and empty views say why. One base text size on
  every system, and **UI scale** in AstroProc settings (80 to 200 %), applied when AstroProc starts again (it
  offers to restart). `ui/common.py` (`FlowLayout`, `WrapCheckBox`, `apply_ui_scale`), every panel;
  `tests/polish_check.py`.

## 0.23.0

- Setup builds the AstroProc program and rebuilds it after an update. `setup.bat`, `setup.command` and `setup.sh` now build AstroProc with PyInstaller into `AstroProc.exe` (Windows), `AstroProc.app` (macOS) or `AstroProc` (Linux) at the top of the AstroProc folder, instead of leaving an `AstroProc.bat` / `.command` / `.sh` launcher; the desktop shortcut and the Linux menu entry point at it; and running setup again after an update builds it again only if AstroProc itself changed (`build_exe.py` keeps a record of what it was built from). `--rebuild-exe` forces a build, `--no-exe` skips it; if the build fails setup leaves the launcher script, as before. A built AstroProc finds `_tools` beside itself and inside a macOS `.app`; `AstroProc --selftest` checks that a new build starts. `build_exe.py` (new), `astrogui.spec` (a macOS bundle), `selftest.py`, `core/paths.py` (`frozen_tool_dirs`), `setup_all.py`; `build_exe.bat` now just runs setup for this tool; `tests/exe_check.py`, `tests/launcher_check.py`; a manual `Build AstroProc` workflow builds and checks the program on Windows, macOS and Linux.

## 0.21.0

- A warning's items are sub-bullets under it (astrocore 0.41). A tool can now give a warning its separate points (the old settings it ignores, say) as a list instead of one comma-joined sentence; the log shows each on a line of its own, one level in, and the warning still counts once. Also fixed: a run's log shown again (clicking it in the Queue tab, or after the run) left out every line made from the tools' events (stages, warnings, the pause), because the log file keeps those events only as raw lines; they are now built again from them. `core/jobs.py`, `ui/progress_panel.py`; `tests/log_check.py`.

## 0.20.0

- Warnings in the log are easy to read. Each warning is a bullet in the warning colour on a line of its own, with a hanging indent and a little space around it, instead of a plain amber line that blended into its neighbours; the `WARNING:` prefix is dropped from the window (the log file keeps it). The log wraps at the window's edge, so a long warning or path no longer runs off to the right. The log is now a read-only rich-text box (Qt's plain-text box ignores indents and spacing); the colours, fonts and the 20,000-line limit are as before. `ui/progress_panel.py`; `tests/log_check.py` and the test Qt stand-in.

## 0.19.1

- Setup installs pytest (item 2 of the pre-release list). The first full `run_all_tests.bat` on Windows skipped the pytest steps of astrocore, cometproc, astroplan, `sample_data` and the unit tests of solarproc and lunarproc ("not run": no `.venv` had pytest) and crashed two planetproc tests on `import pytest`. `setup_all.py` now installs `pytest` into every tool's `.venv` except astrogui's; `--no-tests` skips it. Three checks that only failed on Windows are fixed: `core_check` (no longer assumes numpy and OpenCV are in the running Python) and `launcher_check` (the executable bit and the `.desktop` quoting are checked on Linux and macOS only). `fit_check` now lists the widest widgets when the contents are wider than the window's minimum; its Windows-only failures are still open. `setup_all.py`; tests.

## 0.19.0

- The Framing picture follows the window (item 17 of the pre-release list). The sky-image pictures in the Planner tab (`ImageView`) take whatever room the layout gives them, in any window size, and keep their aspect ratio; a drawn picture no longer holds the window open at its size. In the Framing view the controls and the pictures sit in a splitter: drag the handle between them to give the picture more or less room (the controls keep 240 to 520 px). `ui/planner_panel.py`; `tests/framing_resize_check.py`.

## 0.18.0

- Adjustable columns (item 15 of the pre-release list). Every column of the Settings tree, Queue, Planner tables, Gear folder assignments and the choose-items dialog can be dragged to any width by its header edge (double-click the edge to fit the column to its contents); the last column takes the room that is left; the widths are remembered between runs (`columns` in `settings.json`). `ui/common.py` `adjustable_columns`; `tests/columns_check.py`.

## 0.17.0

- Outputs are easier to find (item 12 of the pre-release list). The Results tab gains a **Latest runs** list across all tools and a **This run produced** summary (`core/runs.py`); a **Show results** link in the status bar when a run ends; a **`Results` link** at the top of the AstroProc folder to `<library>\_processed` (`core/resultslink.py`), kept up to date when the Photo library setting changes. `tests/results_check.py`.

## 0.16.0

- The repository is one AstroProc folder: the tools are in its `_tools` subfolder, the one-click setup, README and community files at the top (item 11 of the pre-release list). The launcher setup leaves and the desktop/menu shortcut are at the top of the AstroProc folder and start `_tools/astrogui`; the Help tab reads the README, CONTRIBUTING and DATA-CREDITS from the folder above `_tools` (and `AstroProc.exe` bundles them in the same shape); the setup hint names the AstroProc folder. `tests/help_check.py` and `tests/launcher_check.py` check the new places.

## 0.15.4

- The log no longer goes blank when a running job is shown again (clicking it in the Queue tab); its lines are read back from the run's log file and new lines carry on (item 5 of the pre-release list). New check: `tests/log_check.py`.

## 0.15.3

- The mouse wheel scrolls the page when the pointer is over a drop-down, number box or slider, instead of changing it; a field you have clicked into still takes the wheel. New check: `tests/wheel_check.py`.

## 0.13.0

- The **Site** tab holds several named sites (list, *Add site*, *Remove site*, ▲/▼ to reorder, *Lock to this site*; astrocore 0.38). New checks in `tests/site_check.py`.

## 0.15.2

- The Planner tab's Framing view shows a moving bar and the seconds so far under **Frame** while a framing is made, and greys the button until it is back. The first look at a field downloads its sky image, which can take up to a minute when CDS is down.

## 0.15.1

- The Planner tab's Framing note names the service that cut out the sky image (CDS's hips2fits, or NASA's SkyView when CDS gives none; astroplan 0.9.0).

## 0.15.0

- The Gear tab edits **filters**: a Filters tab (built-in list, custom), a setup's *Filters in the light path* and *Filter wheel* lists (a filter is in one or the other), solar filters also in Å, and the ADC, filter wheel and extension as accessory types. Renaming or removing a filter keeps the setups right. New checks in `tests/gear_check.py`.

## 0.14.0

- A **Site** dropdown in the Run tab and the Planner tab picks one of your saved sites for that run (`--site-name`; astrocore 0.39). Auto keeps the lock / GPS-match / first-site rules; a picked site wins over the lock for that run only.

## 0.12.1

- Unused code removed: `jobs.open_command`, `live.library_path`, `common.hline`. Nothing a user sees changes.

## 0.12.0

- The Gear tab's *Camera's default* is now **Lock to this camera** (a setup shows "(locked)" in the
  list). Leave setups unlocked and the tools match each capture themselves; lock one to force it. Gear
  files with the old `default` key open as before and are rewritten with `locked` on Save.

## 0.11.1

- A setup **chosen by the image scale** shows as such in the Results tab's gear
  details, with the measured scale and the runner-up, or, when the scale couldn't choose, the
  setups it chose between and their scales; both say how to settle it for good (a folder or a
  camera default in the Gear tab). The Gear tab's *Camera's default* explains what happens without one.

## 0.11.0

- A **Help** tab (F1 or the toolbar's *Help*): the user guide, the READMEs,
  the interface spec, the roadmap and each tool's README and changelog, read inside the window
  (`ui/help_panel.py`, `core/helpdocs.py`). Pictures and tables are drawn, links between documents
  open in the reader, Back/Forward, Find in the page. The Run tab's **README** button now opens the
  tool's README there, not in the system's default program. `AstroProc.exe` carries the suite's guides
  (`astrogui.spec`), and a copy in the tools folder wins. `tests/help_check.py` (the lists and
  links) and `window_check.py` (real Qt: pictures, tables, links, Back, Find, the README button).
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.10.0

- A **Framing** view in the Planner tab (with astroplan 0.7.0): a target over a
  colour sky image with every gear setup's field, the camera angle on a slider, mosaic panels and
  overlap, the sky survey, the chosen setup as its camera sees it, the readouts and the panels'
  centres; *Frame this target* in the Target view opens it, and *Save to library* queues
  `astroplan frame`. `tests/planner_check.py` drives it. Rebuild `AstroProc.exe` (`build_exe.bat`)
  to get it.

## 0.9.0

- The **Site** tab (`ui/site_panel.py`, `core/sitelib.py`) edits the shared site file
  (`astro_site.json`, astrocore 0.27's `astrocore.site`), and every tool run is told where it is
  (`ASTRO_SITE`). The Planner's "set your site" note points to it. New check: `tests/site_check.py`.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.8.1

- The window no longer resizes itself or opens across two monitors (the 0.7.1 fix for the window's size
  did not hold). Cause: the progress panel under the tabs was not in a scroll area, and any long text in
  it (a run's message or error, the session paths, the review banner, one chip per stage) set the whole
  window's minimum width, so a finished run could make the window 1500 px wide; that size was saved and
  restored at the next start. Now the minimum size is fixed and the layout cannot raise it, long text
  in the progress panel is shortened with "…" (the full text is in the tooltip), the stage chips scroll
  sideways, a long path in the review banner wraps, and the window is fitted to the screen again once it
  is shown. `tests/fit_check.py` and `tests/window_check.py` check that the window keeps its size through
  a failed run with long text, a review pause, a finish and every tab. Rebuild `AstroProc.exe`
  (`build_exe.bat`) to get it.

## 0.8.0

- Arrows in the Gear tab to reorder the setups. The order is kept in the gear file and
  is the order of the pick lists in the Run tab and the Planner. Rebuild `AstroProc.exe` (`build_exe.bat`)
  to get it.

## 0.7.1

- Fixes for the window being too large and tabs that didn't scroll. The window is cut down to the screen's usable area when it
  opens, and a saved size or position from a bigger or unplugged monitor is no longer trusted (the
  window comes back onto a screen). Each tab sits in a scroll area, so a tab that needs more room
  scrolls instead of clipping its text or forcing the window past the screen. New check:
  `tests/fit_check.py`. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.7.0

- **AstroGUI is now AstroProc**, the name of the repository and the suite. The window,
  `AstroProc.exe` and these docs use the new name. The `astrogui\` folder and Python package keep
  their names. The first start copies `%APPDATA%\AstroGUI` (settings, profiles, queue, run logs) to
  `%APPDATA%\AstroProc` and leaves the old folder alone. Rebuild with `build_exe.bat`; the old
  `AstroGUI.exe` in `_tools\` can then be deleted by hand.
- With lunarproc 0.1: lunarproc shows with the Moon icon (category `lunar`, ready since solarproc's). Nothing else was
  needed: it is found, run, chosen from (its colour sets are items of kind `colour` in the Choose
  dialog) and browsed like the other tools, and its gear record shows in the Results tab
  (`tests/gearinfo_check.py` has its records).
- With solarproc 0.1: solarproc shows with a Sun icon (category `solar`; `lunar` has the Moon's ready for
  lunarproc). Nothing else was needed: solarproc is found, run, chosen from and browsed like the other
  tools, its gear record (`gear` in each capture's `session.json`, as planetproc's) shows in the
  Results tab (`tests/gearinfo_check.py` has its records), and its eclipse hand-off is a warning
  message like any other. Rebuild `AstroProc.exe` (`build_exe.bat`) for the icon.

## 0.6.0

- The Results tab shows the gear a run used, above the thumbnails (`core/gearinfo.py`).
  It reads each tool's own record: `gear.json` from cometproc, deepskyproc and eclipseproc, and
  `gear` in planetproc's `session.json`. It shows the setup, the measured image scale and implied
  focal length, the per-frame focal lengths' range (`frame_focal`), the mismatches, and whether
  the run was confirmed. New `tests/gearinfo_check.py`
  uses records written by the tools' own gear tests, and `window_check.py` checks the box.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.5.0

- **Choose…** next to the Run tab's folder, for tools whose `info` has `choose`
  (deepskyproc 0.13, cometproc 0.13, eclipseproc 0.16.2, planetproc 0.6). It runs the tool's
  `list` command on the folder (with the profile's settings), shows what it finds as a tree with
  tick boxes (filter, *Tick all*, *Tick none*, *Tick not done*; the newest results of each item),
  and fills the tool's `--only` with the fewest ids for what's ticked. Ticking everything clears
  it. Also: the real-Qt window check waits for the review banner instead of checking at once.

## 0.4.3

- The Run tab's *Overwrite the newest results* tooltip: every run of a tool now gets its
  own stamped folder, the first one too (astrocore 0.9, deepskyproc 0.12, cometproc 0.12,
  eclipseproc 0.15.2, planetproc 0.4). Only the text changed.

## 0.4.2

- The window counts the tools as loaded only once the tool list is filled and a tool is
  shown (and always clears that flag, even after an error). This fixes an occasional failure of
  the stand-in-Qt test `ui_smoke.py` on GitHub; with real Qt nothing changes, so there's no need
  to rebuild `AstroProc.exe` for it.

## 0.4.1

- Fix: `AstroProc.exe` failed at start with "cannot import name 'QFileSystemModel' from
  'PySide6.QtGui'". PySide6 provides it from `QtWidgets` (Qt 6's C++ moved it to QtGui, but
  PySide6 doesn't). It had been wrong since 0.1, and the stand-in-Qt tests couldn't catch it. New
  `tests/window_check.py` builds the whole window with real Qt and is part of `run_all_tests`.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get the fix.

## 0.4.0

- The **Gear** tab (`ui/gear_panel.py`, `core/gearlib.py`) edits the shared gear file with
  astrocore's own `gear` module, loaded from the tools folder (needs astrocore 0.7). Tool runs get
  `ASTRO_GEAR`. The Run tab's **Gear setup** drop-down passes `--gear-setup`; continuing after a
  gear-check pause passes `--gear-confirmed` (`Job.gear_setup`, `gear_confirmed`). The Planner
  shows "no gear setups yet" from astroplan. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.3.0

- The **Planner** tab (`ui/planner_panel.py`, `core/live.py`) for tools with an interactive view
  (`info["interactive"]`: command, protocol, title). Discovery also reads that command's `--help`. A
  "planning" category icon. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.2.3

- An option whose metavar is `NAME` (astroplan's `--target NAME`) is a plain text field,
  not a folder picker. Rebuild `AstroProc.exe` to get it; until then the field still takes a typed
  name, it just has a `…` button you can ignore.

## 0.2.2

- "Open folder" and "Show in folder" work on macOS (Finder) too; the tests no longer open
  Explorer windows. `run_all_tests` in `_tools` runs AstroProc's checks with the tools' tests.

## 0.2

- *Other* commands in the Run tab (`info.extra_commands`); setting descriptions and
  drop-down choices in the Settings tab. Rebuild `AstroProc.exe` (`build_exe.bat`) to get them.

## 0.1

- The first version: the Run, Settings, Queue and Results tabs, review checkpoints with
  **Continue**, settings profiles, and tools found and described at run time (`info`, `--help`).
