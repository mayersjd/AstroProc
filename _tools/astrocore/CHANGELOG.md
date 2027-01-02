# Changelog

## 3.0.0

- **Fix** ([#1658](https://github.com/mayersjd/AstroProc/issues/1658)): a photo in a zip file is no longer called damaged when its unpacked size is a
little over a whole number of MB and its end is even, such as a black edge. All photos of a camera have the same size, so it could be every one of them.
Results are unchanged.
- **Fix** ([#1661](https://github.com/mayersjd/AstroProc/issues/1661)): when the graphics card's package is missing, the message gives the whole command that adds
it. Results are unchanged.
- **Fix** ([#1662](https://github.com/mayersjd/AstroProc/issues/1662)): `refinish.usable()` leaves out the settings of the stages before the finish, with a
warning. Results are unchanged.
- **Fix** ([#1663](https://github.com/mayersjd/AstroProc/issues/1663)): when too few frames line up to make a stack, the message says how many of how many did,
how many a stack needs and which setting that is, and the log gives the commonest reason. Results are unchanged.
- **Docs** ([#1664](https://github.com/mayersjd/AstroProc/issues/1664)): the help of `finish.palette` says that it also mixes a dual-band filter's HOO picture.
Results are unchanged.
- `stack.stack_group` in smaller parts ([#1666](https://github.com/mayersjd/AstroProc/issues/1666)). Results are unchanged.
- **Fix** ([#1679](https://github.com/mayersjd/AstroProc/issues/1679)), for cometproc: a folder that only holds comets, such as `Comet photos` with `C2022 E3` in it, is no
longer taken for one comet (`sessions.is_target_folder`).

**Results change:** for comets in such a folder only. Each gets its own nights, settings and results. Run again from **inventory**.
- **Fix** ([#1682](https://github.com/mayersjd/AstroProc/issues/1682)): the exposure advice writes 0.8 s as "0.8 s", not "1/1 s". The stack's flatness no longer calls a field "even ... within
262 %" when one part of it holds a galaxy: it gives the size of the stars, and names that part. Results are unchanged.
- **Fix** ([#1692](https://github.com/mayersjd/AstroProc/issues/1692)): the brightest star no longer keeps a ring of raw colour, such as magenta in a narrowband palette, when it clipped in the
camera; nor do stars close to the picture's edge. They were left out when each star gets one even colour.

**Results change:** finished pictures, in such stars only. Run again from **finish**.
- **Fix** ([#1693](https://github.com/mayersjd/AstroProc/issues/1693)): for a picture through one filter, the log no longer gives its white stars a temperature. Results are unchanged.
- **Fix** ([#1701](https://github.com/mayersjd/AstroProc/issues/1701)): a full disk, a read-only folder, or a table that is open in another program ends a run with one line that says what to
do, instead of a stack trace. Results are unchanged.
- **Fix** ([#1705](https://github.com/mayersjd/AstroProc/issues/1705)): a target folder, camera, telescope or filter with an accent or another special letter in its name, such as
`M45 - Pléiades`, no longer stops the stack. In the FITS headers the name is written in plain letters (`Pleiades`), since they can hold no others.
Results are unchanged, but for the runs that stopped.
- **Fix** ([#1712](https://github.com/mayersjd/AstroProc/issues/1712)): the **Finish** tab's preview is drawn faster, with the same numbers: several cores work on it, and what a slider doesn't change
isn't worked out again. Giving the stars their colours takes less time in a finish too. Results are unchanged.
- **Fix** ([#1719](https://github.com/mayersjd/AstroProc/issues/1719)): `stack.graphics_card` on `auto` is enough to stack on the graphics card. Setup adds
the package that this needs to deepskyproc, and a run adds it when it's missing or another version than AstroProc's. When that
fails, or there is no card to use, one warning says why and what to do; before, an ordinary line in the log was all there was.
**Results change:** only with `auto`, where the package was missing: the card makes the stack now, and its last digits differ. Run again from **stack**.
- **Fix** ([#1722](https://github.com/mayersjd/AstroProc/issues/1722)): solarproc and lunarproc no longer find a limb on a close-up that shows only the surface. In H-alpha and
Ca-K, everything outside that circle was blacked out, and the gear check could pause the run over a wrong focal length. A limb counts only when nearly all of it has surface inside and sky outside;
when the gear setup gives the image scale, its size must fit too.

**Results change:** close-ups of the Sun and the Moon that were given a limb they don't have. Run again from **process**.
- **Fix** ([#1723](https://github.com/mayersjd/AstroProc/issues/1723)): lunarproc's north from the Moon's lit side also works when only part of the disc is in the frame: new `orient.north_from_lit_part`.

**Results change:** the orientation of lunarproc's close-ups that show part of the disc. Run again from **process**.
- **Fix** ([#1724](https://github.com/mayersjd/AstroProc/issues/1724)): solarproc and lunarproc no longer oversharpen a close-up of an uneven lunar limb, such as near the poles, whose blur was read across a much
too small circle. A close-up without a limb to measure has its blur measured from its own detail now, between 1 and 4 px, instead of always taken as 1.5 px. That is still used when
the detail is too faint; the report says which.

**Results change:** the sharpening of close-ups of the Sun and the Moon. Run again from **process**.
- **Fix** ([#1725](https://github.com/mayersjd/AstroProc/issues/1725)): solarproc's and lunarproc's mosaics keep each panel's contrast. Where two panels didn't share all their detail, because of noise, seeing or changes on the Sun between
them, one came out flat, with as little as a fifth of its contrast. New `mosaic.pair_gain` takes the gain from the panels' levels when their detail doesn't match well.

**Results change:** mosaics of close-ups with little contrast, or taken in changing seeing. deepskyproc's mosaics are the same. Run again from **process**.
- **Fix** ([#1726](https://github.com/mayersjd/AstroProc/issues/1726)): a mosaic can be filled outside its panels for the finish (`mosaic.fill_outside`), and the check of its disc no longer takes the panels' outline for an edge.
solarproc and lunarproc use it.

**Results change:** solarproc's and lunarproc's mosaics whose panels leave part of the picture empty. Run again from **process**.
- **Fix** ([#1727](https://github.com/mayersjd/AstroProc/issues/1727)): solarproc, lunarproc and planetproc date a FITS cube by the `DATE-OBS` in its header also
when it has no `DATE-END`. It was filed under the day its file was written, and captures of different days could be joined into one mosaic.

**Results change:** FITS cubes without `DATE-END`: their day's folder, mosaics, and what depends on the time, such as the Moon's phase and the eclipse check.
Run again from **scan**.
- **Fix** ([#1728](https://github.com/mayersjd/AstroProc/issues/1728)): photos and FITS files that don't say when they were taken, in their header, EXIF data or name,
are filed under *undated* by solarproc, lunarproc and planetproc, or under their folder's date, as videos are. They were given the date of the file, which is when it was copied, and lunarproc
worked out the Moon's phase for that day without a word. The scan warns when such close-ups can't be joined into a mosaic: a time in the file names is enough.

**Results change:** such captures only: their folder, no Moon phase, libration or turn to the north from a wrong date, and no mosaics. Run again from **scan**.
- **Fix** ([#1729](https://github.com/mayersjd/AstroProc/issues/1729)): solarproc, lunarproc and planetproc read a 16-bit FITS capture whose header leaves out the
`BZERO` of its unsigned values. Its frames came out black, and the run said that it found no disc. The report names the missing keyword.

**Results change:** such captures only, which gave no result before. Run again from **scan**.
- **Fix** ([#1731](https://github.com/mayersjd/AstroProc/issues/1731)): Gaia's stars and the charts' nebula lists come again while VizieR's main servers are down.
VizieR's mirrors in Cape Town and, for the lists, Beijing are asked too, and so are two Gaia archives that aren't VizieR's: ESA's and
GAVO's in Heidelberg. All give the same stars. When none has an answer, the message blames the firewall only if no server could be
reached at all.
**Results change:** only for a picture whose stars weren't downloaded before and couldn't be: it gets its photometric colour, distortion
and nebula names. Run again from **finish** (cometproc: **science** too).
- **Fix** ([#1732](https://github.com/mayersjd/AstroProc/issues/1732)): while VizieR doesn't answer, only a run's first chart waits for its nebula lists, not every
picture's. The log says that it is looking them up before the wait, and a server that failed is asked after the others.
Results are unchanged.
- **Fix** ([#1733](https://github.com/mayersjd/AstroProc/issues/1733)): the faint outer parts of a nebula that fills the whole picture come out brighter. The stretch took the
picture's median for the sky, which is nebula in such a picture, and drew half of it as dark as sky. It now takes the sky halfway between
the median and the darkest parts.
**Results change:** the finished pictures of targets that cover the whole frame (`finish.background_filled`). Run again from **finish**.
- **Fix** ([#1734](https://github.com/mayersjd/AstroProc/issues/1734)): ready-made masters inside a target's folder are used for its lights whatever date they were
made on, in a folder or a zip. They serve the nights of the photos nearest to them: in the target's folder itself every night, in
one night's folder that night. They no longer make a night of their own, and a master flat that gives its filter but no focal length keeps its filter.
**Results change:** pictures of targets with masters in their own folder that weren't used: they get their darks and flats. Run again from **inventory**.
- **Fix** ([#1743](https://github.com/mayersjd/AstroProc/issues/1743)): darks, flats and bias frames in a target's folder are used for its lights also when they were shot on another date. A date with
nothing but such frames, by their folders' names or their own headers, is no longer taken for a night. They serve the nights of the
photos nearest to them, after a night's own frames and before the calibration library's. Each time they were shot is a set of its own, and its
master is built once for all nights.
**Results change:** pictures of targets whose own darks, flats or bias frames weren't used because of their date. Run again from **inventory**.
- **Breaking change:** the tools write a run's files into `finished`, `linear` and `details` ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)). `finish.finish_one` and `dualband`, `starlayers`,
`diagnose` and `keep` take the result's folder, no longer its `finished` folder, and every module that reads or writes a run's file finds its place with `layout`. A
script that gives them a folder must give the result's. Comparing runs (`runcompare`) matches a run from before with a new one. Results are unchanged.
- New `layout`: where each file of a run goes, one of the folders `finished`, `linear` and `details`, and where it is in a run from before AstroProc 2.0
([#1757](https://github.com/mayersjd/AstroProc/issues/1757)). Results are unchanged.
- Two functions are in smaller parts, which makes them easier to follow ([#1774](https://github.com/mayersjd/AstroProc/issues/1774)). Results are unchanged.
- **Fix** ([#1775](https://github.com/mayersjd/AstroProc/issues/1775)): the help of solarproc's and lunarproc's `fit --noise` says where the noise image is now: in the run's `details` folder. Results are unchanged.
- **Fix** ([#1778](https://github.com/mayersjd/AstroProc/issues/1778)): a star server's error is on one line in the log, also when its text has line breaks. Results are unchanged.
- **Fix** ([#1780](https://github.com/mayersjd/AstroProc/issues/1780)): a right flat no longer gets the note `CHECK flat` when the target fills the frame, where no flat can explain the background. The note comes only when the lights are clearly flatter without the flat. Results are unchanged.
- **Fix** ([#1781](https://github.com/mayersjd/AstroProc/issues/1781)): solarproc and lunarproc say what was done in four log lines. A close-up with a short piece of limb no longer says that there is no limb in the frame. The warnings about a mosaic name the captures whose panels were left out or whose seam still shows. The EXIF library's "File format not recognized." is gone from the log: it said so of every video. Results are unchanged.

## 2.0.0

- A finish keeps `adjust.npz` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): new module `keep` writes and reads a half-size copy of the linear picture from just before the stretch, with its stars, and `looks` draws a look from it, or from the full picture for the finish. New setting `finish.adjustable` (on). `finish.stretch`, its three methods and `finish.hdr_compress` take the full picture's levels and size for a smaller copy. Results are unchanged.
- New `gpustack`, `gpu` and `gpucheck` ([#1266](https://github.com/mayersjd/AstroProc/issues/1266)): a light group's stack made on the
computer's graphics card through WebGPU, with the processor's as the fallback, and the tools' `graphics` command, which adds what that
needs, checks the card and times it. New setting `stack.graphics_card` (`off` or `auto`). For deepskyproc. Results are unchanged.
- **Breaking change:** astrocore needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Set up the tools that use it again with a newer Python. Results are unchanged.
- **Breaking change:** the gear check's record (`astrocore.gearrecord`) is format 2: the setup and its numbers are only
under `"groups"`, without the copies that a record with one entry also had at its top, and `file` and `note` are only at
the top ([#1295](https://github.com/mayersjd/AstroProc/issues/1295)). A script that reads `gear.json`, or `gear` in
`session.json` and `report.json`, takes the values from `gear["groups"]`. `gearrecord.read` turns every older record into this
one. Results are unchanged.
- `finish.star_reduction` also takes a number from 0 to 1 ([#1314](https://github.com/mayersjd/AstroProc/issues/1314)): 0.5 is `light` and 1 is `strong`. `info` gives such a setting `names`, the number that each choice stands for. A look drawn from the half-size copy shrinks its stars as the full picture does. Results are unchanged.
- A second way to bring bright cores down in the `hdr` and `enhanced` pictures ([#1315](https://github.com/mayersjd/AstroProc/issues/1315)): with the new setting `finish.hdr_method` on `midtones`, places with bright surroundings are darkened after the stretch, which shows more of the fine detail inside a core. `log`, the default, is as before. `finish.stretch` takes a `tone` function that changes the brightness before the colours go onto it. Results are unchanged.
- `finish.apart` ([#1316](https://github.com/mayersjd/AstroProc/issues/1316)): the nebula and the stars are stretched apart. `starlayers.without_stars` takes the stars out of the linear picture, with StarNet when it is found, and `looks.draw` lays them back with a stretch, a brightness and a colour of their own. An edit of the `adjust` protocol can be `slow`: a view draws it only when it is told to. `starlayers.fill` is cometproc's way of filling star holes, now shared. Results are unchanged.
- New module `palettes` and settings `finish.palette`, `finish.palette_ha`, `finish.palette_oiii` and `finish.palette_sii` ([#1317](https://github.com/mayersjd/AstroProc/issues/1317)): a narrowband picture's lines in other colours and strengths, or mixed by how bright they are in each place. A finish keeps the picture of the lines, for a dual-band filter in `adjust_lines.npz`, and `Adjustable` takes a `fits` that says which looks and groups a picture has. Results are unchanged.
- **Fix** ([#1377](https://github.com/mayersjd/AstroProc/issues/1377)): noise reduction no longer fills ordinary pixels of bright nebulae, galaxy cores, comets and star flanks as dark specks, which left smoothed dots there and made those parts worse than no noise reduction. A speck must now stand out from how much the picture round it varies. **Results change:** the bright parts of deep-sky and comet pictures are closer to the stack; the faint sky stays as it was. Run again from **finish**.
- **Fix** ([#1510](https://github.com/mayersjd/AstroProc/issues/1510)): a target folder can be named with a catalogue's full name, such as `Barnard 33 - Horsehead`, `Messier 31`, `Sharpless 101`, `Melotte 22` or `Collinder 399`, beside the short forms that worked before. The plate solve, the target's height and the planner know Barnard's and Melotte's full names too. A library with such folders gets more targets. Results are unchanged for the folders that were found before.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip in the photo library counts as a folder with the same photos in it. `zips.py` finds and reads them, unpacks one target at a time under `_processed/_unpacked` and clears up afterwards. Deflate64, with which Windows packs some zips, is read with the new library inflate64. Results are unchanged for photos in ordinary folders.
- `finish.linear_prepared` writes the picture as it is before noise reduction, linear, and `linearfiles` holds what the tools say of their linear pictures ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)). Results are unchanged.
- **Fix** ([#1578](https://github.com/mayersjd/AstroProc/issues/1578)): a higher `finish.stretch_level`, the **Faint parts** slider of the Finish tab, no longer shows the faint parts darker again between about 0.2 and 0.35. **Results change:** deep-sky pictures with `finish.stretch_level` (or `finish.apart_stretch`) set above 0.2, whose faint parts are now brighter. The default and the three choices of `finish.stretch` are at 0.2 or below and stay as they were. Run again from **finish**.
- **Fix** ([#1583](https://github.com/mayersjd/AstroProc/issues/1583)), for planetproc, solarproc and lunarproc: a photo library below a folder that happens to have a target's name, such as `C:\Users\Sun\Pictures`, is the library again. Its results went into a `_processed` far above it, where AstroProc's Results tab didn't find them. Results are unchanged; for such a library they are now inside it.
- `stardb` writes the folder that a star database goes into as the system it is asked about does, not as the one it runs on ([#1589](https://github.com/mayersjd/AstroProc/issues/1589)). Only a test asked about another system; Check setup already named the right folder. Results are unchanged.
- `sessions.resolve_sessions` takes `general_of`, the general settings of one target where they differ from the run's ([#1591](https://github.com/mayersjd/AstroProc/issues/1591)). Results are unchanged.
- **Fix** ([#1594](https://github.com/mayersjd/AstroProc/issues/1594)), for deepskyproc and cometproc: hot pixels that a night's dark doesn't have are found in its lights, and replaced like the others. New ones appear after a dark was made; on a night without dithering they stay at one place among the stars and showed as small coloured specks. `calibrate.hot_from_lights`, which is on, now does this with a dark too.

**Results change:** stacks of nights with a dark that lacks some of the camera's hot pixels. Run again from **calibrate**.
- **Fix** ([#1595](https://github.com/mayersjd/AstroProc/issues/1595)), for deepskyproc: when the nebula or galaxy that the target folder is named after covers the whole picture, its faint light is no longer taken for sky. That left a dark hollow with grey patches round it. By the object's catalogued size and your gear's image scale, the finish now notices, takes away only a plane under the darkest parts, and says so in the log and in `report.json`. `finish.background_filled` on `false` brings the usual sky model back. GraXpert's background isn't changed.

**Results change:** pictures of such targets. Their faint light reaches further, and the bright middle comes out a little darker (*Adjust*, or `finish.stretch` on `"strong"`, brightens it). Run again from **finish**.
- **Fix** ([#1617](https://github.com/mayersjd/AstroProc/issues/1617)), for deepskyproc and cometproc: on a night with no darks, the centres of stars are no longer taken for hot pixels and replaced by their surroundings. That happened to nearly every star when the photos weren't dithered, and to the wider ones when they were. One case is left: stars under 2 pixels wide, not dithered, behind an H-alpha filter on a colour camera, look like hot pixels.

**Results change:** stacks of nights with no darks. Run again from **calibrate**.
- **Fix** ([#1626](https://github.com/mayersjd/AstroProc/issues/1626)), for deepskyproc, cometproc and eclipseproc: smooth parts of a finished JPEG no longer show contour lines, thin steps one brightness level apart. They came from rounding to 8 bits, above all where a picture has little grain, as in the outer corona of the streamers look. Half a level of noise is added before the rounding now (new module `dither`). It is the same in every run and in all colours, and too weak to be seen. JPEGs of smooth pictures are a little larger. The 16-bit TIFFs never had the steps.

**Results change:** the JPEGs of deepskyproc, cometproc and eclipseproc, by a level or two of 255. TIFFs, FITS files and measurements don't. To see it, run again from the last stage that makes pictures (**finish**, or `hdr` and `composite` in eclipseproc).
- New modules `live`, the part that every live command shares, and `adjust`, the live command that draws a finished picture's looks again with other settings (protocol `adjust/1`, [#1265](https://github.com/mayersjd/AstroProc/issues/1265)). `clitools.add_adjust_parser` adds it to a tool. Results are unchanged.
- The `adjust` protocol's edits can be `unseen`: they change a new finish and not the drawing ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)). `adjust.NOISE` is noise reduction as such edits. Results are unchanged.
- New module `refinish` ([#1265](https://github.com/mayersjd/AstroProc/issues/1265)): what the tools' new `refinish` command shares. `session.json` keeps the settings that a run's pictures were finished with (`sessions.write_session_info(settings=...)`), without the observing site. The `adjust` protocol has two more requests, `presets` and `save_preset`. A finish preset can hold the newer look settings too, and a number for `finish.star_reduction`. `finish.run_finish` can finish one optics alone. Results are unchanged.
- Shared code for `run --no-finish` ([#1543](https://github.com/mayersjd/AstroProc/issues/1543)), and a run of an earlier stage alone no longer continues in a folder that holds only a later stage's results, which were made from another stack. Results are unchanged.

## 1.69.1

- **Fix** ([#1493](https://github.com/mayersjd/AstroProc/issues/1493)): the sharp edges of a bright nebula were taken for the camera's row banding (`stack.deband_frames`), and each frame lost a little of the nebula along its rows, which the stack kept as faint horizontal streaks. Now only what jumps from row to row counts as banding. **Results change:** deepskyproc's and cometproc's stacks of bright nebulae and comets, most of all a mono camera's through an H-alpha filter: the streaks are gone, by up to a few times one frame's row noise. Frames with real banding still lose it. Run again from the stack stage.

## 1.69.0

- Mosaics ([#1309](https://github.com/mayersjd/AstroProc/issues/1309)): new module `pointings` reads where a frame points from its header (`RA` and `DEC`, or `OBJCTRA` and `OBJCTDEC`) and tells which frames are one panel of a mosaic, or goes by a folder named `Panel 1`. `manifest.csv` has it in three new columns: `ra_deg`, `dec_deg` and `field_deg` (the field's short side). With the new setting `integrate.mosaic` on, each panel is a light group of its own. Without it, a hint says when a group's frames point at several places. Results are unchanged.

## 1.68.0

- New `monofilter`: which filter a mono camera's frame was taken through, from the header's `FILTER` or else the folder's name ([#1307](https://github.com/mayersjd/AstroProc/issues/1307)). Such frames are grouped by filter (`Frame.filter`, and "550mm+Ha" as the optics' label), and take only flats through the same filter, ready-made masters included. `finish` makes narrowband palettes (HOO, SHO), and a single filter's picture in grey. **Results change:** for frames of a mono camera whose header names a filter or a camera known to be mono: every pixel is used as it is, where a colour pattern was assumed before and the colours interpolated. Run again from the first stage. Colour cameras' results are unchanged.

## 1.67.0

- Amp glow is kept apart when a dark is scaled ([#1312](https://github.com/mayersjd/AstroProc/issues/1312)): new module `ampglow` finds the smooth glow in a corner or along an edge of a dark, and takes how it grows from darks of two or more exposures. The rest of the dark is still scaled by the dark current. With darks of one exposure only, a warning says that a scaled dark has amp glow. **Results change:** for a camera with amp glow, when darks of two or more exposures are at hand and the dark is scaled or fitted to the lights. Run again from the calibrate stage to get them. Without amp glow, and with darks of one exposure only, nothing changes.

## 1.66.0

- H-alpha and OIII from a colour camera behind a dual-band filter ([#1306](https://github.com/mayersjd/AstroProc/issues/1306)): new module `dualband` takes the two lines apart in the finish, by how much of each the camera's red, green and blue record, and makes an HOO picture of them whose stars keep the colours of the normal picture. New settings `finish.dualband` and `finish.dualband_oiii`. `render.write_fits` also writes a single channel. Results are unchanged.

## 1.65.0

- The lens's distortion in a plate solve ([#1308](https://github.com/mayersjd/AstroProc/issues/1308)): new module `skyfit` pairs a solved picture's stars with Gaia's and fits what the lens adds to the flat solution, by the method that lines up frames. It is used only when stars left out of the fit land clearly closer with it; otherwise the flat solution stays. `platesolve.WCS` carries it (`sip`), and FITS and XISF files get it as SIP keywords, which Siril, PixInsight and astropy read. New setting `platesolve.distortion` (`auto` or `off`). **Results change:** in the finish, the labels and the grid of `chart.jpg` sit on their objects out to the corners, photometric colour can match a few more stars there, and the sky coordinates in the files follow the lens. Run a tool's finish stage again to get them. Pictures without a plate solve are unchanged.

## 1.64.1

- **Fix** ([#1468](https://github.com/mayersjd/AstroProc/issues/1468)): 52 deep-sky objects that the planner's lists show, among them the Large Magellanic Cloud, the Circinus Galaxy and Leo I, couldn't be planned or framed, because their catalogue names (from the ESO, UGC, PGC and other lists) weren't found. **Results change:** these names are found, also as a target's folder name, and the name of one galaxy of a pair, such as IC0080 NED02, gives that galaxy instead of its neighbour. Plan or frame the target again; every other name gives what it gave before.
- **Fix** ([#1469](https://github.com/mayersjd/AstroProc/issues/1469)): JPL Horizons refused every request for a numbered comet, such as 12P or 24P ("Missing operator"), because it was asked in a form it doesn't take. **Results change:** a numbered comet now gets its positions from Horizons; other comets are unchanged.

## 1.64.0

- Working without a network ([#1300](https://github.com/mayersjd/AstroProc/issues/1300)): when JPL Horizons can't be reached, `horizons.query` can take the rows it needs from a kept answer for a longer time at the same place (`near_deg`), and says when that was asked for. Kept answers and sky images are now written whole or not at all, so a stopped download leaves no broken file. Results are unchanged.
- New module `stardb` ([#1303](https://github.com/mayersjd/AstroProc/issues/1303)): ASTAP's star databases, with the fields each is for, which are installed and which one ASTAP takes. When a plate solve fails and the database in use doesn't suit the picture's field, or there is none, the message says so and names the one that does. Results are unchanged.

## 1.63.0

- New module `moonfeatures` ([#1302](https://github.com/mayersjd/AstroProc/issues/1302)): the Moon's named features, moved here from lunarproc with their list (`data/lunar_features.csv`), with the Sun's height over each, finding one by a part of its name or by a common name ("Straight Wall"), and the Moon's tilt as seen from a site. Results are unchanged.

## 1.62.2

- A long function of the filter's colour adjustment (`filtercolour.adjustment`) is split ([#1448](https://github.com/mayersjd/AstroProc/issues/1448)). Results are unchanged.
- **Fix** ([#1452](https://github.com/mayersjd/AstroProc/issues/1452)): lunarproc and solarproc write into the library's `_processed` folder also when `--root` is a relative path, such as `../photos` or `Moon`. Before, the results went into a new folder outside the library, or into one inside the target's folder. Runs from the AstroProc window were never affected. Results are unchanged.

## 1.62.1

- **Fix** ([#1425](https://github.com/mayersjd/AstroProc/issues/1425)): the plate solver is told where the sample library's
nebula is, by its folder's name, as for a real object. Results are unchanged.

## 1.62.0

- **Colours behind a light-pollution filter** (#1290): `finish.filter_colour` (`auto` or `off`). When the gear setup names
  a filter with a known light curve and the picture's stars agree that it was in use, photometric colour adjusts the
  camera's colour matrix for it, so star colours come closer to those without the filter (new module `filtercolour`, with
  typical star spectra from Hubble's NGSL library).
- **Photometric colour finds and uses its balance before the camera's colour matrix,** not after it, with a filter or
  without. `star_gains` in `report.json` are therefore other numbers than before, and `colour.photometric` has the matrix used
  and what was decided about the filter. **Results change:** finished pictures of raw frames with photometric colour: run
  again from the finish stage. Stacks don't change, nor do pictures with the star balance.

## 1.61.0

- **Settings' ranges and what they need** (#1288): the new `astrocore.limits` describes a setting's usual range and the
  settings without which it does nothing, and `settings.describe_settings` puts both into a tool's `info`. The shared
  settings of the deep-sky, comet, Sun and Moon tools have them. Results are unchanged.

## 1.60.0

- **Jupiter's moons and their shadows** (#1293): `jupitermoons` gives where each of the four large moons and its shadow stands at a moment, and whether the moon is in front of the planet, behind it or in its shadow. It works offline and is checked against JPL Horizons. Results are unchanged.

## 1.59.0

- **Charts label more than NGC, IC and Messier objects** (#1291): `fieldobjects` adds the IAU's named stars, the nebula lists of Sharpless, Barnard, Lynds and Abell, and the asteroids and comets in the field at the middle of the captures. The settings gain `finish.chart_labels` and `finish.chart_moving_mag`. Labels on a chart now keep clear of each other. **Results change:** `chart.jpg` and the finish report's `chart.objects`; the finished pictures are unchanged. Run the finish stage again.

## 1.58.0

- **The capture advice and the session health report know how high the target stood** (#1287): `targetheight` works out the target's height for each frame from the site, the camera's clock and the target's place. `advisor` says when a target was shot low and when, that night or in another month, it stands higher. `health` keeps stars that grew or dimmed because the target sank apart from cloud, cooling and a drifting focus, and the refocus interval leaves that part out. Results are unchanged.
- **The optics history reads a site's time zone written as a fixed offset** (#1352), such as `UTC-5`; it took the computer's zone instead. **Results change:** the target's height and the Moon's numbers in new rows of `optics_history.csv` for such a site. Every new row's height also moves by up to 0.4°, because the catalogue's positions are now brought to the date. Run the stack stage again (locate for a comet) to replace a night's row.
- **The optics history reads a FITS file's time as UTC** (#1353) unless the file gives a local time; it took it for the site's local time. **Results change:** the target's height and the Moon's numbers in new rows of `optics_history.csv` for FITS nights. Run the stack stage again (locate for a comet) to replace a night's row.
- **The optics history keeps the targets' heights out of the log** (#1355), which goes into bug reports; they stay in the night's `optics_history.md`. Results are unchanged.

## 1.57.0

- The settings gain `integrate.brightness_by_colour` (default on), used by deepskyproc. `stars.matched_flux` gives the
fluxes of the same stars in two pictures. Results are unchanged.

## 1.56.0

- The built-in gear list is more than twice as long, and each entry names the page that shows its numbers:
125 filters (23 before), in 1.25", 2", 36 mm and Canon EOS clip-in sizes; 268 telescopes and lenses (101 before), with
Askar, Takahashi, Vixen, Meade, Sharpstar and SVBONY and 21 Dobsonians; 106 accessories (37 before), mostly reducers,
flatteners, coma correctors and Barlows; 62 mounts (25 before); and 12 smart telescopes, from Seestar, DWARFLAB, Vaonis
and Celestron, as ready-made setups (`gear.add_ready_made`). Astronomik's CLS, CLS-CCD, UHC and UHC-E have light
curves, read off the maker's charts. A Seestar or Vespera "Pro" is no longer taken for the model without the "Pro", which
has another sensor. Results are unchanged.
- New module `curves`: how much light of each colour a filter passes and a camera records. It holds the transmission
curves of ten Optolong filters, L-Pro, L-eNhance, UHC and CLS among them, read off their maker's charts, works out
narrowband filters from their centre and width, and has the measured colour response of 29 cameras, with a typical
one for the others. Each curve says where it comes from, and a filter without one is never guessed. The gear file's
filters may have `curve` and `bands_nm`; the built-in dual-band filters now do. Results are unchanged.

## 1.55.2

- Two helpers of the picture diagnosis that nothing called are taken out ([#1439](https://github.com/mayersjd/AstroProc/issues/1439)). Results are unchanged.

## 1.55.1

- The session health report of an eclipse and the adding of keywords to an XISF file are split into smaller functions ([#1433](https://github.com/mayersjd/AstroProc/issues/1433)). Results are unchanged.

## 1.55.0

- **Fix** ([#1200](https://github.com/mayersjd/AstroProc/issues/1200)): a stack's second pass, the longest step of a deep-sky or comet stack, tests each frame for outliers 8 rows at a time in arrays it makes once, instead of 256 rows in new arrays at every step, so its arrays stay in a core's own cache. The Winsorized passes do the same. On a 4-core computer, one 8-megapixel frame's test takes 0.74 s instead of 1.23 s, and 0.74 instead of 1.36 with four workers at once. The arithmetic is the same, in the same order. Results are unchanged.
- **Fix** ([#1201](https://github.com/mayersjd/AstroProc/issues/1201)): on macOS and Linux, a deep-sky or comet stack's workers hand their sums back through shared memory instead of the pool's pipe: about 0.6 s a part instead of 1.4 s for 9-megapixel frames, in each pass. Where shared memory can't be had, and on Windows, they go through the pipe as before. One pool of workers now serves both passes of every group in a run (`stack.one_pool()`), so the workers load NumPy, SciPy and OpenCV once, not again for each group. The sums are added in the same order. Results are unchanged.
- **Fix** ([#1203](https://github.com/mayersjd/AstroProc/issues/1203)): planning the calibration at the end of the inventory reads the flats, dark flats, biases and darks it will judge ahead, a frame each in a pool of the inventory's workers, instead of one group after another on one core. A dry pass of the planning names the frames, each is read once, and the planning then finds them read; one the dry pass missed is read when it is needed. `calibration_plan.csv`, with its flat scores and notes, is the same. Results are unchanged.
- A run folder's `session.json` also records the astrocore version that made it (`"astrocore"`), so AstroProc's library overview can tell results made before a change in astrocore's results (#1248). Results are unchanged.
- `astrocore.diagnose`: why a finished picture looks the way it does. Rules over the picture and the linear image it was stretched from find a clipped black point, a gradient or banding left, a colour cast in the sky, and bloated or soft stars, each with how strongly, and the `finish` setting to change, to what (none for soft stars, which no finish setting mends). The sky is judged on the frame's border, in its darkest parts, so a nebula filling the frame is neither a gradient nor a cast. The report has the session health report's shape, in `diagnosis.json` and `diagnosis.md` beside the picture; the finish writes them for each optics (#1249). Results are unchanged.
- **Fix** ([#1263](https://github.com/mayersjd/AstroProc/issues/1263)): a frame's row banding is measured once in a run's stacking, not each time the frame is loaded (when it is measured, for the fixed pattern, and in both passes and every band): the offsets are kept for its later loads, by a digest of exactly the calibrated frame and its mask, in a folder of the calibration folder that is removed when the stacking ends or stops. A frame with no masked pixels also skips the median that fills them. Results are unchanged.
- **Fix** ([#1275](https://github.com/mayersjd/AstroProc/issues/1275)): the message for a certificate a tool's Python can't check says to run "the one-click setup", not `setup.bat`, which moved into a folder for each system. Results are unchanged.
- **Fix** ([#1327](https://github.com/mayersjd/AstroProc/issues/1327)): a flat master over a night's own bias or flat dark got a new name in every run, since its key took that master's path, which lies in the run's folder. It now takes that master's own key, which says what it is made of. So what earlier runs measured of a flat's edges (`integrate.flat_edges`) is found again, a shared flat isn't built again in each run, and `dev/compare_runs.py samples` no longer reports `flat_edges.json` as different. Every flat master gets one new name, and is built once more, at the first run after the update. Results are unchanged.

## 1.54.0

- **Fix** ([#1380](https://github.com/mayersjd/AstroProc/issues/1380)): frames with a dot in their name (N.I.N.A. writes the exposure as
`60.00s`) are plate-solved. ASTAP cut the name of its result at the dot, and the result wasn't found. The working
picture is also deleted when a solve fails, about 8 MB a frame at 16 megapixels. **Results change:** cometproc's sky
checks, clock check and alignment through the sky now run on such frames. Run again from the locate stage.
- **Fix** ([#1387](https://github.com/mayersjd/AstroProc/issues/1387)): a calibration folder whose name says no kind can hold darks, flats and
bias frames together: each FITS or XISF frame counts by its own `IMAGETYP`. Before, a mixed folder was judged by its
first frames' pixels, so its darks could all be taken for flats. **Results change:** nights whose calibration frames are
in such a folder get their darks and flats. Run again from the inventory stage.
- **Fix** ([#1388](https://github.com/mayersjd/AstroProc/issues/1388)): `--night` with a date that no target has now says which nights there
are, the nearest first. A night is named by the date of its evening, so photos taken after midnight belong to the day
before. Results are unchanged.
- **New** ([#1391](https://github.com/mayersjd/AstroProc/issues/1391)): ready-made calibration masters, as PixInsight writes them, are used by
deepskyproc and cometproc. A FITS or XISF file whose type is "Master Dark", "Master Flat" or "Master Bias", or a dark,
flat or bias whose header counts more than one combined frame, is a set of its own and is used as it is. A gain, focal
length or camera that its header doesn't give isn't held against it, and the plan says so. When no dark or flat fits, the
plan names the masters there are and why each doesn't fit. FITS files of floats from 0 to 1 are put on the scale of a
16-bit camera file. **Results change:** nights with such masters are calibrated with them, and lights that are floats
from 0 to 1 are now measured on the 16-bit scale. Run again from the inventory stage.

## 1.53.0

- The settings gain `integrate.inset_scale` (default `"base"`), and the note on `integrate.across_optics` names `"inset"`, both used by deepskyproc (#1227).

Results are unchanged.

## 1.51.1

## 1.52.1


- The note on `integrate.across_optics` names its new choice, `"one_scale"`, used by deepskyproc (part of #1227).

Results are unchanged.

## 1.52.0

- `health.eclipse_report` takes `clock_ahead_s`, how far the camera's clock was ahead of local time ([#1197](https://github.com/mayersjd/AstroProc/issues/1197)): the report's times are corrected by it, `session` in `session_health.json` has it as `camera_clock_ahead_s`, and `session_health.md` says whose clock the times are on.

Results are unchanged without it, apart from that sentence in an eclipse's `session_health.md`.


## 1.51.0

- Every finished JPEG, PNG and 16-bit TIFF picture carries an sRGB colour profile (a grey picture one with sRGB's tone curve), so other programs show its colours as meant: `render.write_jpeg` and `write_tiff16`, and `lucky.sources.imwrite` for an 8- or 16-bit picture whose name doesn't say it is linear. It is added after the picture is written, its image data unchanged; linear files carry none. The profiles (`data/sRGB.icc`, `data/sGray.icc`) are made by `dev/make_srgb_icc.py`, the same bytes every time (#1229).

Results are unchanged: the pixels are the same.

## 1.50.1

- The settings gain `integrate.across_optics` (default `"off"`), used by deepskyproc (part of #1227).

Results are unchanged.

## 1.50.0

- `chart.add_sky` writes a plate solution's sky coordinates into a FITS or XISF file after it was written, keeping its pixels byte for byte and replacing an older solution (`render.add_keywords`, `xisf.add_keywords`), and `chart.sky_record` keeps it in a report (#1226).

Results are unchanged.

## 1.49.1

- **Fix** ([#1199](https://github.com/mayersjd/AstroProc/issues/1199)): deconvolution (`finish.deconvolution`, off by default) no longer changes the colours. A lens makes red and blue stars larger than green ones; sharpening brought that out, so small stars turned green, and the white balance, measured on those stars, tinted the whole picture. Now the balance is measured before sharpening, and the sharpened brightness takes its colour from a copy whose stars are the same size in every colour. `report.json` gives the star sizes as `deconvolution.fwhm_by_colour`.
**Results change:** finished deepskyproc pictures made with `finish.deconvolution` on; with it off, nothing changes. Run again from the finish stage.

## 1.49.0

- **Feature** ([#1198](https://github.com/mayersjd/AstroProc/issues/1198)): each deep-sky stack gets a small file `sky_cells.npz` beside it: some of its frames' skies in cells of 64 pixels, and how every frame was placed. deepskyproc uses it to tell a flat's error from faint nebula (`integrate.flat_edges`).
Results are unchanged.

## 1.48.7

- **Searches of the photo library leave AstroProc's `Results` link alone** ([#1189](https://github.com/mayersjd/AstroProc/issues/1189)). On Windows, with AstroProc inside the
photo library, they went through it and read the results of earlier runs as photos, more after every run. New module
`folders`: `walk()` for `os.walk`, and `is_results_link()`. planetproc, solarproc and lunarproc have it through their
scan. Results are unchanged.

## 1.48.6

- **The scan no longer decodes every raw calibration photo** ([#1188](https://github.com/mayersjd/AstroProc/issues/1188)):
planetproc, solarproc and lunarproc decode one of each camera and frame size, and read only the headers of the others.
With many raw darks and flats in the library, the scan takes seconds again, not minutes. A raw photo whose data can't be
read is now passed over when its master is made, not in the scan. Results are unchanged.

## 1.48.5

- **Results change:** a SER video with no frame times, no settings file and no time in its name now starts at the date in its own header, where it had no time at all (#1161). planetproc then knows the planet's position and size and can derotate it, and solarproc and lunarproc can turn the picture north up. Run such captures again from the scan.
- **On Linux, worker processes start fresh, as they do on Windows and macOS** ([#1169](https://github.com/mayersjd/AstroProc/issues/1169)). Before, with Python 3.13 or older, they were copies of the running process, which can hang while a camera raw is read. The raw reader's warning about it is gone from the log. A step takes a moment longer to start.
  **Results change:** on Linux with Python 3.13 or older only, the last digits of stacks, because every worker now gets the same number of OpenCV threads (0.0000001 of the range in a test). There is no need to run again; to do so, start from the calibrate stage.

## 1.48.4

- Pooling a night's captures is split into smaller functions (#1158). Results are unchanged.
- The chart font, the distance between two places in the sky and the search for an eclipse's contacts each exist once (#1159). Results are unchanged.
- Unused code is gone (#1160). Results are unchanged.
- **A damaged SER video is left out with a clear reason** (#1173). A header with impossible sizes, or a file that ends before its first whole frame, is now listed as unreadable with what is wrong in it, for planets, the Sun and the Moon. Before, the reason was a message from Python itself (`mmap length is greater than file size`), or the video was processed with 0 frames and ended as "no disc found". Results are unchanged.

## 1.48.3

- When no capture is found, the warning says how many files could not be read, and why the first one couldn't (#1150). Results are unchanged.

## 1.48.2

- A pooled stack's alignment reference now comes from the frames of its cleaner captures (at least half the best one's noise weight), so a scaled-up capture's noise isn't in what every frame is aligned to; a capture whose frames would add under a twentieth of the pool's weight is left out, with a line that says so (`pool_left_out` in the stack's report) (#1054).

**Results change:** pooled stacks with a much noisier capture among them; others are unchanged.

## 1.48.1

- With several captures processed at a time, each capture's `stage_times.json` now gives when its own process began it as `started`, not when its result came back: `Reporter.stage_done` takes `started` beside `seconds` for work timed elsewhere, and solarproc's and lunarproc's captures pass it (#1051).

Results are unchanged.

## 1.48.0

- Solar eclipse contact times are now within about 2 s of NASA's published ones for eclipses from 1980 to 2060: during an eclipse `sunmoon.circumstances` moves the Moon to where JPL Horizons puts it, from the table that came with the Moon's limb (`data/eclipse_moon.csv`). Before, they could be up to about half a minute late; `circumstances(..., corrected=False)` gives the old place (#1017).

**Results change:** contact times and every eclipse position worked out from them (astroplan's plans, eclipseproc's camera clock and the Moon's place in its pictures) move by up to about 30 s of the Moon's motion, toward the published values. Eclipses outside 1980 to 2060 are unchanged.

## 1.47.3

- A capture's session health no longer reports dozens of "the mount was nudged or re-centred" lines when something other than the target was found in some frames: those frames are left out of the target's track as the stacker leaves them out, a jump counts only when the target stays at its new place, and more than three jumps make one line that counts them ("wind, or a loose mount?") (#1009).

Results are unchanged: only the health report changes, not the pictures.

## 1.47.2

- Stacking a whole Sun or Moon, or a close-up of either, with `stack.drizzle` above 1 no longer fails with "operands could not be broadcast together": the crop's mask is brought to the drizzled stack's size before the noise floor uses it (#988).

Results are unchanged at the automatic setting (drizzle 1).

## 1.47.1

- A JPEG's, TIFF's or PNG's own GPS position (and a FITS file's reader) is passed on when a tool asks for where the camera was: the readers for these formats dropped it (#34).

**Results change:** a JPEG, TIFF or PNG capture with GPS in its EXIF can now give the observing site, as a raw's does.

## 1.47.0

- **Two more stretches for the finished pictures** (#206): `finish.stretch_method` takes `ghs` (the generalised hyperbolic stretch: its contrast greatest at the sky, its shape set by `finish.ghs_b`, with `finish.ghs_lp` and `finish.ghs_hp` keeping the shadows or the star cores straight) and `arcsinh` (the asinh curve alone, keeping every pixel's colour ratios), next to the default `natural`. `finish.stretch` still sets how bright the sky comes out. The finish report gives each look's parameters (D, b, SP, LP and HP, or beta). Results are unchanged unless `finish.stretch_method` is set.

## 1.46.0

- **Two more ways to reject outliers when stacking** (#204): `stack.rejection` takes `winsorized` (Winsorized sigma clipping: three more passes over the frames find a centre and spread that satellite trails and hot pixels can't pull, memory as before) and `esd` (the generalized extreme studentized deviate test on each pixel's values, which finds several outliers in one pixel; every frame's values are held for a band of rows at a time, so the frames are read once per band), and `auto` (ESD up to 20 frames, Winsorized above). The default stays `sigma`, today's leave-one-out sigma clipping, and its stacks are unchanged. Bayer drizzle keeps `sigma` and says so. The group's `report.json` names the method under `rejection`. Results are unchanged unless `stack.rejection` is set.

## 1.45.0

- **Fix** ([#1068](https://github.com/mayersjd/AstroProc/issues/1068)): the signal-to-noise of the Sun's or Moon's disc is right when a calibrated frame's dark corners are exactly 0. They have no noise, so with more than half of the border like that the noise read 0 and the signal-to-noise came out near 1e15. The unusable pixels are now left out. **Results change:** eclipseproc's phase composite and partial phases, and lunarproc's eclipse frames, where most of the border is unusable: the discs' `lit_snr`, and the choices made from it. Run eclipseproc again from the composite stage.
- **New** ([#1075](https://github.com/mayersjd/AstroProc/issues/1075)): an eclipse's session health report can take the corona's brightness in each exposure run of totality (`health.eclipse_report(corona=...)`), and names thin cloud there. Without it, the report says that it looked at the partial phases only. Results are unchanged.
- **New** ([#1076](https://github.com/mayersjd/AstroProc/issues/1076)): `phaseshift.phase_correlate`, the shift between two pictures without OpenCV's half-pixel error. `cv2.phaseCorrelate` is 0.5 px off along each axis whose padded length is odd, even for a picture against itself. **Results change:** planetproc's `teach` step, where a result compared with its stack could be placed 0.5 px off. Run the step again.

## 1.44.1

- **Fix** ([#1055](https://github.com/mayersjd/AstroProc/issues/1055)): the lucky stacker measures each frame's shifts
on the scales where the frame shows the target, not on those that hold only noise. Noise no longer lines up from frame
to frame, so more of it averages out, less of the sensor's fixed pattern is left when the planet drifts, and the stack's
noise image holds all of the noise that is left. **Results change:** planetproc's, solarproc's and lunarproc's stacks
and the pictures made from them: soft, noisy captures come out less grainy; sharp, clean ones hardly change. Run again
from the process stage.
- **Fix** ([#1056](https://github.com/mayersjd/AstroProc/issues/1056)): the capture advice judges planetproc's focal
ratio by the seeing itself. It took a wider number, so it said too often that the seeing set the detail, and named too
small a focal ratio. **Results change:** planetproc's capture advice. Run again from the process stage.

## 1.44.0

- **Faster calibration and stacking** ([#1079](https://github.com/mayersjd/AstroProc/issues/1079)): finding a light
group's bad pixels took several seconds for each group, and every worker process that calibrates lights began with the
same slow filter. It is now tens of times as fast (`median.median_filter`), and dust in a flat that several groups share
is looked for once. Turning a colour camera's frame into a colour picture, which stacking does for every frame twice,
takes less than half the time. Results are unchanged.
- **The sensor pattern is measured on several cores** ([#1080](https://github.com/mayersjd/AstroProc/issues/1080)): lining
up the frames, adding them up and taking their median now use as many threads as the processor and the free memory
allow, below normal priority, and the median is several times as fast. Before, all but reading the frames ran on one
core in every light group. The pattern is now the same on every computer: OpenCV's warp rounded by the number of
processor threads. **Results change:** deepskyproc and cometproc stacks whose sensor pattern is measured can differ in
their last digits from the version before. There is no need to run them again.
- **The longest capture first** ([#1081](https://github.com/mayersjd/AstroProc/issues/1081)): planetproc, solarproc and
lunarproc start the captures with the most to read first when they work on several at a time, so a long one isn't left to
run alone at the end. How many fit in the free memory is worked out from the largest ones together, so one large capture
no longer holds back many small ones. Results are unchanged.
- **Compressed videos are read on several threads** ([#1082](https://github.com/mayersjd/AstroProc/issues/1082)): up to 8, in
planetproc, solarproc and lunarproc, where OpenCV takes one by itself. Captures processed at the same time share the
processor's threads, and the memory plan counts what the decoder needs. `open_source(..., turned_views=True)` hands
over an upright video's frames without turning each whole frame, for a tool that needs only a small part of them.
Results are unchanged.

## 1.43.2

- **Fix** ([#1060](https://github.com/mayersjd/AstroProc/issues/1060)): no more flat coloured discs (blue, orange or
purple) round bright stars in the finished pictures. Colour noise reduction left them; it now works without the colour
of the bright stars, which is put back afterwards. Finishing takes a few seconds longer in fields with many bright
stars. **Results change:** every finished deepskyproc and cometproc picture with bright stars. Run again from the finish
stage.
- **Fix** ([#1061](https://github.com/mayersjd/AstroProc/issues/1061)): bright and out-of-focus stars have smooth, round
edges in the finished pictures. The noise in a star's faint edge was kept, which since 1.42.0 gave it small bright
teeth, like a cogwheel. Noise reduction now takes a star's light from the star's own profile: the median brightness
of thin rings round its middle. **Results change:** every finished deepskyproc and cometproc picture with bright stars.
Run again from the finish stage.
- **Fix** ([#1062](https://github.com/mayersjd/AstroProc/issues/1062)): round knots of a bright nebula keep their own
colour. They were taken for stars and given a star's colour, which showed as pale or grey-green spots on red nebula.
A source on bright nebula now counts as a star only when its light is as concentrated as that of the picture's other
stars. Star reduction (`finish.star_reduction`) leaves the knots alone too. **Results change:** finished deepskyproc and
cometproc pictures with bright nebula, and their `star_colours.csv`. Run again from the finish stage.

## 1.43.1

- **Fix** ([#1052](https://github.com/mayersjd/AstroProc/issues/1052)): red and blue are lined up on green by comparing
the edges of the planet's disc at the same places all round, instead of the centres of a circle fitted to each. On a
flattened planet the circles could be several pixels off, which left a coloured rim. **Results change:** the colours of
planetproc's pictures: clearly where a rim was visible, otherwise by a few tenths of a pixel, and with them the
combined and derotated results. Run again from the process stage.

## 1.43.0

- **One layout for the gear check's record** ([#335](https://github.com/mayersjd/AstroProc/issues/335)): `astrocore.gearrecord`, format 1, for every tool. The
run's choice, confirmation, pause and mismatches are at the top, with a group for each setup worked out (deepskyproc's
light groups, or "all frames"). `gear.json`, and the "gear" in `session.json` and `report.json`, are written in it. The
keys they had before are still written where they were, so scripts that read them go on working, and records of
earlier runs are read the same. Results are unchanged.
- The lucky-imaging stacker's accumulation is split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- Stacking a group, measuring the sensor's fixed pattern and the Bayer drizzle's sums are split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.

## 1.42.0

- **No more dark bands beside bright stars** (deepskyproc). The correction of each frame's row banding counted a
star's faint outskirts as its rows' offset and darkened the sky along them. No single frame shows it, but in a
stack of undithered frames it adds up to soft dark bands. The outskirts are now left out, and as much banding
is removed as before.
**Results change:** deepskyproc stacks of DSLR frames whose rows are corrected. Run again from the stack stage.
- **The finish leaves far fewer dark specks where there is a faint glow or many stars** (deepskyproc, cometproc).
Noise reduction allowed for too little of the blotchy noise that decoding the colours and aligning the frames
leave. It now works out from the picture itself how blotchy its noise is. Where a star clearly stands out it
takes less, so stars from 6 times the pixel noise keep more of their light than before. Threads and stars about
as faint as the noise lose some.
**Results change:** every finished deepskyproc and cometproc picture. Run again from the finish stage.
- **Fainter stars keep their real colour in the finished pictures** (deepskyproc, cometproc). Their colour was
measured after noise reduction, which takes the colour out of anything faint, so most of them came out near
white. It is measured on the picture before noise reduction now. A star too faint to tell stays near white, so
noise doesn't turn into made-up colours.
**Results change:** the star colours in finished deepskyproc and cometproc pictures and `star_colours.csv`. Run again
from the finish stage.
- **Far fewer dark dots right beside bright stars in the finished pictures** (deepskyproc, cometproc). Noise beside
a bright star passed for part of it in noise reduction, and was kept. The sky there is now cleaned without the
star's light, which is put back afterwards. Faint stars also keep a little more of their light. Noise reduction
takes about a fifth longer.
**Results change:** every finished deepskyproc and cometproc picture with bright stars. Run again from the finish stage.
- **Out-of-focus stars keep their shape in the finished pictures** (deepskyproc, cometproc): their darker middles
were taken for dark specks and filled in.
**Results change:** finished deepskyproc and cometproc pictures with stars out of focus. Run again from the finish stage.
- **Faintly exposed flats no longer tint the picture** (deepskyproc, cometproc, eclipseproc). Each colour of a flat
is scaled to the same level, but noise got into the measure, so the faintest colour came out too low, mostly red,
and the lights too red. Nights with different flats also came out in different colours. Flats are made again once
after this update.
**Results change:** the colours of everything stacked with flats in deepskyproc, cometproc and eclipseproc, hardly with
well exposed flats, by a third in red with very faint ones. Run again from the calibrate stage.
- **Photometric colour no longer depends on which stars are in the field** (deepskyproc, cometproc). The red and blue
balance was the middle of what all stars asked for, so a field of red stars got another balance than one of blue
stars. It is now read off for a white star. Pictures through a light-pollution filter change most.
**Results change:** the colours of deepskyproc and cometproc pictures balanced with Gaia. Run again from the finish stage.
- **Clipped stars no longer get a dark hole in their middle** in fields with few bright stars (deepskyproc, cometproc).
Pixels that are clipped in every frame are now filled at least as bright as the star around them.
**Results change:** deepskyproc and cometproc stacks with stars clipped in every frame, where bright stars are few. Run
again from the stack stage.
- **The finished sky is as clean at the edges as in the middle** (deepskyproc, cometproc). Stacks are noisier toward
the edges, from vignetting and fewer overlapping frames. Noise reduction and the clean sky used one noise level for
the whole picture: specks stayed at the edges, and faint stars in the middle lost too much light. They follow the
noise over the picture now.
**Results change:** finished deepskyproc and cometproc pictures whose noise is uneven. Run again from the finish stage.
- **A photo without a capture date no longer crashes the run** (deepskyproc, cometproc).
Results are unchanged.

## 1.41.0

- **The Moon's real limb** ([#1016](https://github.com/mayersjd/AstroProc/issues/1016)): new `lunarlimb`. For a time and a
site it gives the Moon's edge with its mountains and valleys, from NASA's LOLA elevation map, so Baily's beads and the
second and third contacts can be worked out; the Moon's place in every solar eclipse from 1980 to 2060 comes from JPL Horizons. Everything is
bundled (3 MB), no network is needed. No tool's results change yet.

## 1.40.0

- New `scales.line_up` ([#978](https://github.com/mayersjd/AstroProc/issues/978)): lines a planet's stack up on another by its own detail, at any turn of the camera and a few per cent of scale, and says when it can't.
- **Fix** ([#981](https://github.com/mayersjd/AstroProc/issues/981)): the image a disc is measured on leaves out frames that don't look like the rest of the capture (`lucky.stack.typical_frames`, the test the stacker already made), so false detections with a high grade can't spoil it.
- **Fix** ([#982](https://github.com/mayersjd/AstroProc/issues/982)): captures of different exposure or gain can be pooled (`lucky.stack.Pool`). Each capture's frames are scaled to one brightness, so a shorter exposure is no longer rejected as cloud, and weighted by their noise. Results of pooled captures change slightly; a capture stacked on its own doesn't.
- **Fix** ([#983](https://github.com/mayersjd/AstroProc/issues/983)): a photo without an EXIF time takes the time in its file name before the file's date, which is often only when it was copied. Bursts taken minutes apart and copied together were joined into one. `read_exif` marks a time taken from the file's date with `timestamp_from`.
- **Fix** ([#990](https://github.com/mayersjd/AstroProc/issues/990)): `scales.disc` measures a planet's outline above the sky, not above zero, so a bright sky no longer makes the disc as large as the frame.

## 1.39.0

- **Lucky-imaging captures can be processed side by side** ([#948](https://github.com/mayersjd/AstroProc/issues/948)): new
  `lucky.sidebyside`, used by planetproc, solarproc and lunarproc. As many captures at a time as the processor and the free
  memory allow, at most 8, and the threads left over measure each one's frames. When the system stops a capture's process,
  the captures without a result are processed again one at a time.
- `stack.measure_workers` on `auto` follows the processor and the free memory. Before, it was at most 8.
- A master dark or flat is put in the cache whole or not at all, so captures that make the same one at the same time can't
  read half of it.
- **Fix** ([#977](https://github.com/mayersjd/AstroProc/issues/977)): stacking a large disc in the lucky-imaging tools no longer
  needs a full-size map for every alignment point. A whole Sun 1,900 px across, with 1,100 points, took 21 GB for them, so
  the stack ran out of memory; the whole run now takes 2 GB. An 832 px planet takes 1.1 GB instead of 2.3 GB, and its
  frames are added up faster. The pictures change by rounding only.

## 1.38.0

- **`resources.plan` takes a tool's own memory figure** ([#948](https://github.com/mayersjd/AstroProc/issues/948)):
  `worker_bytes`, a worker's whole memory, for a step that isn't in `resources.BYTES_PER_PX`. eclipseproc uses it.

## 1.37.0

- **Fix** ([#942](https://github.com/mayersjd/AstroProc/issues/942)): a field whose Gaia stars were downloaded once isn't
downloaded again because its plate solve moved a little. A little more than the field is downloaded, each cache file says
which circle it covers, and any circle inside it is read from there. Cache files from earlier versions still work.
- **Fix** ([#943](https://github.com/mayersjd/AstroProc/issues/943)): a wide field near a celestial pole gets all of its Gaia
stars. The cones it is asked for in left gaps there: 1.5 % of a 3.5° field at declination 85°, 26 % at 89°.
- **Faster** ([#946](https://github.com/mayersjd/AstroProc/issues/946)): the Gaia stars of a wide field are asked for four cones
at a time, and from the server that answered last, not first from one that is down. In one try a 3.6° field took 113 s
instead of 383 s. The catalogue now holds only the field's own circle, so `catalog_stars` in a finish's `report.json` is
smaller for a wide field; the pictures are the same.
- **The computer's processor and memory are used by default, and some of both is left for other programs** ([#948](https://github.com/mayersjd/AstroProc/issues/948)). The
inventory, calibration masters, measuring and stacking start as many workers as the processor has threads, less one in
eight, and as fit in the free memory with an eighth of the computer's memory left. Before, a stack had 3 at most, masters
4 and measuring 16. Workers run below normal priority, so other programs come first. `--workers` and the `workers`
settings still override it. New in `resources`: `cores_to_use`, `memory_to_use`, `total_ram`.

- **A stack is the same for any number of workers.** Its frames are split into up to 16 parts by how many frames there
  are (`stack.split_frames`), not by the workers. A stack's last digits can differ from an earlier version's, and now
  and then a value right at the clipping limit is kept or left out.
- At most as many results as workers wait in memory, and both passes of a stack share their workers.
- On Windows, a limit of 60 workers: more than 61 in one pool is an error there.

## 1.36.0

- **The finish leaves no black and white dots in the sky** (deepskyproc, cometproc). Every finished
  picture changes, the linear files too. Two steps made the dots together:
  - **Noise reduction** kept each pixel by its own strength, so the noise's own extremes stayed. The three
    finest detail scales now go by the strength of each pixel's neighbourhood: noise is alone, a star isn't.
  - **The clean sky** took the bright ones for stars and left the sky around them as it was. A small bright
    spot now counts as a star only when it also stands out in the picture before noise reduction.

  The step that gives each star one colour now also judges stars by the noise from before noise reduction, so
  it colours fewer leftovers of the noise and misses fewer stars.

  On synthetic noise, the pixels that stand out fall from 1.7 % to under 0.1 %, and stars from 6 times the
  pixel noise keep more of their light. Fainter ones, about as strong as the noise itself, fade into the
  sky more than before.
- Session health no longer reads a refocus interval, or a jump in focus, into a few frames whose star
  sizes only scatter. The fewer the frames, the clearer a change must be to count. A group of ten
  scattered frames used to get a made-up interval about one time in five.
- **The finish gives every star one clean colour, in rich fields too** (deepskyproc, cometproc). Small stars
  could keep green, cyan or purple edges, for three reasons:
  - only the 3,000 brightest were coloured. The limit is now 20,000, and the finish says when there are more;
  - stars that touch were taken for one. They are now told apart;
  - the glow of a bright star hid the faint ones around it.

  Star reduction works from the same list, so it reaches these stars as well.

## 1.35.0

- The reference frame of a stack is now the sharpest of the frames that are framed like the rest of the
  group, no longer simply the sharpest. A sharp frame from before the target was re-centred used to leave
  part of the stack with only a few frames in it. This changes the framing of such stacks.
- Frames whose scale differs by up to 5 % from the reference's are stacked (3 % before). Refocusing some
  lenses changes the image scale by more than 3 %, and all the frames from before were left out.
- A warning when a tenth or more of a group's frames are left out of the stack, with the commonest reason
  and the frames' names. The choice of reference is in the stack's `report.json` (`reference_choice`).
- The dark that is scaled to the lights' exposure is chosen by the noise it would add. A few very short
  darks from the same night no longer win over a well-averaged set from the library, and a dark that would
  add more noise than a light's own read noise isn't used. This changes the calibration of such nights.
- The fitted dark current can reach the scale that the exposures give when that is more than 3 times; it was
  cut off at 3.
- The stack's log says when the lights show less than a fifth of the dark current expected from the dark, and
  `report.json` has the expected and the fitted scale (`dark_current`).
- Frames are graded on all their stars. In a field with more than 400 stars every clear frame used to report
  400, so a frame that had lost half its light to cloud, haze or dew still passed as clear. More such frames
  are now rejected, and the session health report sees the cloud from its start.
- `stack.weights` on `quality`, and the choice of a stack's reference frame, use the full count too (they
  stopped at 150 stars).
- The session health report no longer turns one jump in star size (a bump, a re-framing, a touched focuser)
  into "refocus about every 20 minutes". It names the jump and when it happened, and gives an interval only
  for the drift that is left without it. The jump is in `session_health.json` (`step`) and in the chart.
- Frames taken through cloud or haze don't count toward the focus trend.
- Capture advice: stars that are both oversampled and more than 10 arcseconds across are called soft, and
  the advice is to check the focus, and the tracking or the tilt when the stars show it. It used to suggest
  2x2 binning or a focal reducer, also for a camera lens. For stars of an ordinary size it is as before, and
  says that the focal reducer is for a telescope.
- The calibration check no longer looks for dust where the flat is under a quarter of its brightest, such as
  the corners behind a strong focal reducer, and says how much of the field that is. Noise there used to be
  reported as dust shadows, once even "120.9 % deep"; a shadow deeper than all the light is now dropped.
- **A flat from another session no longer prints its old dust into the lights** (`calibrate.flat_dust`, on).
  Dust moves when the camera is taken off, and dividing by a flat that still has a shadow leaves a bright
  spot there. Each dust shadow of such a flat is now looked for in the lights; one that they clearly don't
  have is filled in, in a copy of the flat for that group. The vignetting and the dust that is still there
  are corrected as before. Flats from the lights' own session are never changed. This changes the results of
  nights that used a flat from the library whose dust had moved.
- The log, `calibration.json` (`flat_dust`) and each stack's `report.json` say how many shadows were filled in.
- **`stack.weights` has a new choice, `auto`, now the default for deep-sky stacks.** Every limit in the grading
  is relative to the group's own median, so a night on which most frames are soft or trailed lost none of
  them. `auto` compares the usual frame with the best quarter. When its stars cover 1.7 times the sky or more,
  frames are weighted by sharpness and roundness as well as noise (`quality`), which gives smaller, rounder
  stars and a noisier background. An even night keeps the noise weights and the same result, to the
  last bit. Set `stack.weights` to `noise` for the old behaviour.
- The log and `report.json` (`weighting`) say what `auto` chose and why, and the session health report has a
  new finding, `uneven`.
- Light groups with too few frames to stack (`stack.min_frames`), such as test exposures, no longer give
  warnings about their darks and flats. One line in the log names them all. `calibration_plan.csv` still has
  every group with its notes, and a target that has only such groups warns as before, since they are stacked.

## 1.34.0

- **Lens distortion in star alignment** ([#906](https://github.com/mayersjd/AstroProc/issues/906)): new `lensmap`. Two frames whose framing differs by a few hundred pixels or a few degrees are drawn differently by the lens, so a shift, rotation and scale left stars several pixels apart toward the edges. When a frame's stars show such a bend, and a fit that didn't use them puts them clearly closer, the frame is now warped with it, in the plain stack, Bayer drizzle and the fixed-pattern step. `stack.distortion` = `off` goes back to the plain alignment. Each stack's `report.json` has `distortion` (how many frames needed it, and the largest shift in pixels). Results change only for frames that need it.

## 1.33.1

- Capture advice: a level that would round to "0 %" keeps one significant figure ("0.1 %", "0.02 %"), so frames far below full scale no longer read as having no signal. The eclipse advice for very dim partial phases said "about 0 % of full scale".

## 1.33.0

- The built-in gear list has 18 more camera lenses, for Canon RF, Sony FE, Nikon Z, Fujifilm X and Micro Four
Thirds, and from Samyang, Sigma and Laowa: fast wide primes for the Milky Way, the 85 and 135 mm short
telephotos, and two long zooms. Each names the maker's or a retailer's page for its numbers (#86).

## 1.32.0

- Each save of the gear file and the site file first keeps the file as it was in a `_backup` folder beside it, named with the date and time; the newest five stay, and a save that changes nothing adds no copy (#29). The folder is in .gitignore.

## 1.31.4

- **The finish's clean sky holds less memory** (#328): `finish.clean_background` lets each map go once it is used and returns its picture without a last copy. It falls from about 88 bytes a pixel to about 52, with the results byte for byte the same. On a 6-megapixel integration, deepskyproc's whole finish peaks at about 148 bytes a pixel, about 12 colour frames. Its looks set that peak now, since each finished look is kept for the comparison, the star layers and the diagnostics.

## 1.31.3

- `disks.fit_discs` finds the Moon on a small Sun (#318, a short lens): the outline points it needs grow with the disc (`disks.moon_points`), 30 left over and 40 on the Moon's edge from a radius of about 30 px as before, down to 10 and 12, so a Moon that bites into a Sun 20 to 60 px across is found; no Moon is made up on a full small disc (tested on discs 16 to 40 px across). Results change only for discs under about 30 px in radius.

## 1.31.2

- `lucky.disctool.DiscTool.after_process` (#323): a tool's step after a run's captures (lunarproc's earthshine, solarproc's time-lapse), called by the shared `stage_process` with the run's summary and outputs, also when some captures were held back by the gear check. Results are unchanged.

## 1.31.1

- Internal (#333): deepskyproc's and cometproc's stacks share one per-frame loop, `stack.accumulate`, with options for cometproc's needs (`transform`, `patterns`, `exclusions`, `noise_floor`, the animation sums); the frame's exclusions (`stack.exclusion`) moved here from cometproc. Both stacks' sums are the same to the bit (checked on made-up frames, whole and in bands, and cometproc's synthetic run compared file by file). Results are unchanged.

## 1.31.0

- **Local normalization per frame** (#331), new module `localnorm` and setting `stack.local_normalization`: "off" (the default, as before), "plane", "quadratic" or "smooth". While each frame is measured its sky is kept per colour in cells of 64 x 64 pixels (medians, so the stars drop out); after registration the reference's cells are read where the frame's land, the difference from the frame (scaled by its brightness factor) is fitted by the chosen surface (the nebula cancels in it), and that surface takes the place of the single offset per colour when the frame is stacked, plain or drizzled. A gradient that moves during the night (the Moon rising, twilight) then averages out instead of leaving a trace. Each frame's row in `report.json` gains `ln_spread` (how much its gradient differed from the reference's, as a share of the sky), the report a `local_normalization` summary, and the log a line. Results change only with the setting on.

## 1.30.0

- **A synthetic flat when there are no flats** (#330), new module `synthflat` and setting `calibrate.synthetic_flat` (off by default). For a light group with no flat, up to 15 lights are calibrated without one, each colour's sky taken as block medians (the stars left out) and the frames' median taken; the sky is fitted in logarithms by a plane (the gradient, left for the finish) plus a bowl around a centre near the middle (the vignetting), and the bowl becomes the group's flat, `calibration/flat_synthetic_<group>.npy` with its preview. It is approximate: it corrects the fall-off toward the corners, not dust. It isn't used when the corners fall off by under 2 % or over 70 %, or when the fit misses the sky by more than about 3 % (a nebula filling the field); the note says why. `calibration.json` → `synthetic_flat` and the group's notes, the log line ("flat synthetic (approximate)"), each stack's `report.json` → `flat` ("flat", "synthetic" or "none", new) and `stacks.csv`'s notes say when it was used. Results change only with the setting on.

## 1.29.0

- **Field flatness** (#329), new module `flatness`: how evenly sharp the stars are across a stack. The field is split into 5 x 5 zones, the stars found in each (up to 1500 in all), and each zone's median star size and elongation kept. A fit of star size over the field names **tilt** (stars growing toward one side, with the side: "stars toward the top-left are 28 % larger than toward the bottom-right") and **field curvature** (growing toward every corner alike, as when the back focus of a flattener or reducer is off) once either reaches 15 %; it states the pattern only, not which screw to turn. `stack_group` writes `flatness.png` (the zones as a heat map with an arrow toward the larger stars), `flatness_corners.jpg` (the corners, the edges' middles and the centre at full size in a 3 x 3 tile, as PixInsight's AberrationInspector shows) and `report.json` → `flatness`, and logs one line per stack. A stack covering under 60 % of the field, or with fewer than 30 measurable stars, gets a note instead. Only reports: the stacks are unchanged.

## 1.28.2

- Three older CHANGELOG entries that described particular captures (two telescope stacks and one set of eclipse frames) are reworded to say only what changed; no code or result changes (#141).

## 1.28.1

- **Fix** ([#50](https://github.com/mayersjd/AstroProc/issues/50)): on Windows, a stand-in program (`astrocore.standin`, used by the tests in place of ASTAP and StarNet) now starts when Python or the folder has characters outside ASCII in its path, also hidden (`CREATE_NO_WINDOW`, as plate solving starts ASTAP). Its `.cmd` file holds only ASCII: it finds its script beside itself and names such a Python by its short path, or through an environment variable. Results are unchanged.

## 1.28.0

- `astrocore.lucky.teach`: references made from hand-processed pictures for the Sun and Moon tools (each tool's `fit` command, from `discargs.add_fit_parser`): the settings of the tool's own finish that reproduce a hand-made picture best, averaged per kind of light, and `with_reference` to start a capture's finish from them (#321, #324).

## 1.27.183

- The finish's noise reduction, sky model and stretch let go of each working frame as soon as they are done with it and work in place where that changes no number, so on a large sensor they hold about a third as much memory (noise reduction 200 → 74 bytes a pixel, sky model 108 → 29, stretch 105 → 57); the pictures are the same, to the bit (part of #328).

## 1.27.182

- Finding hot pixels without a dark keeps its lights in a temporary file when they would take more than a quarter of the free memory, so large sensors hold about four frames in memory instead of nineteen; the hot pixels found are the same (part of #328).

## 1.27.181

- Split the other-time-zone and eclipse-folder checks out of finding a capture's eclipse; it finds the same eclipses (#104).

## 1.27.180

- Split building a SER file's header out of writing one; it writes the same files (#104).

## 1.27.179

- Split reading a SER file's header and its colour pattern out of opening it; it opens the same captures (#104).

## 1.27.178

- Split the FITS axis and colour check out of the capture reader's header pass; it reads the same files (#104).

## 1.27.177

- Split the eclipse contact search and the search for greatest eclipse out of the local-circumstances calculation; it gives the same contacts and magnitudes (#104).

## 1.27.176

- Split the star matcher's pick of the strongest pairs out of its triangle voting; it matches the same stars (#104).

## 1.27.175

- Split reading a FITS file's header out of reading its picture; it reads the same pictures (#104).

## 1.27.174

- Split the plate solver's "ASTAP isn't installed" message out of solving a picture; it solves and reports the same (#104).

## 1.27.173

- Split the colour calibration's gain fit into smaller steps; it finds the same gains (#104).

## 1.27.172

- Split the mosaic's reading of one panel out of its panel list; it reads the same panels (#104).

## 1.27.171

- Split reading a capture program's settings file into smaller steps; it reads the same settings (#104).

## 1.27.170

- Split the light path's "does the picture disagree with the filter" test out of the choice; it chooses and warns the same (#104).

## 1.27.169

- Split the disc tools' gear check of a lens's focal length out of it; it finds the same mismatches (#104).

## 1.27.168

- Split the disc tools' resume command's options out of it; it writes the same command (#104).

## 1.27.167

- Split the colour channel shift for planets into smaller steps; it measures the same shifts (#104).

## 1.27.166

- Split how the optics history folds a night's light groups into one entry; the nights are the same (#104).

## 1.27.165

- Split reading a Gaia answer from VizieR into smaller steps; it reads the same stars (#104).

## 1.27.164

- Split choosing a camera's colour matrix and daylight balance out of reading them; the colours are the same (#104).

## 1.27.163

- Split running GraXpert's program out of the finish step; it runs and falls back the same (#104).

## 1.27.162

- Split calibrating a frame into its dark and flat steps; frames come out the same (#104).

## 1.27.161

- Split the calibration library's median exposure out of reading a folder's sets; it finds the same sets (#104).

## 1.27.160

- Split running StarNet's program out of the star layer step; it runs and falls back the same (#104).

## 1.27.159

- Split the StarNet finder's list of usual folders out of it; it finds the same program (#104).

## 1.27.158

- Split the sky image download into smaller steps; it fetches the same image with the same notes (#104).

## 1.27.157

- Split the sample-run comparison's "did this value move" test into smaller steps; it decides the same (#104).

## 1.27.156

- Split the sample-run comparison's JSON differ into smaller steps; it lists the same changes (#104).

## 1.27.155

- Split the worker planner's memory message out of it; it plans the same workers and says the same (#104).

## 1.27.154

- Split the colour calibration's star matching into smaller steps; it matches the same stars (#104).

## 1.27.153

- Split how a FITS capture's header details are read; it reads the same details (#104).

## 1.27.152

- Split the planet halo removal into smaller steps; it removes the same glow (#104).

## 1.27.151

- Split the lucky-imaging tools' JSON cleaner into smaller steps; it writes the same JSON (#104).

## 1.27.150

- Split the disc tools' one-folder scan's keep of the saved catalogue; it keeps the same captures (#104).

## 1.27.149

- Split the disc tools' process status out of the stage summary; it reports the same (#104).

## 1.27.148

- Split the disc tools' --only and --out check into smaller steps; it reports the same problems (#104).

## 1.27.147

- Split the lucky-imaging dark finder's matching into smaller steps; it finds the same dark or bias (#104).

## 1.27.146

- Split the inventory's pick among the checked flats; it picks the same flat (#104).

## 1.27.145

- Split the optics history's per-group medians into one helper; they come out the same (#104).

## 1.27.144

- Split the optics history's drift check a little further; it finds the same (#104).

## 1.27.143

- Split how the health report picks and lays out a night's lights; it reads the same (#104).

## 1.27.142

- Split the focus and temperature table's rows out of the health report section; it reads the same (#104).

## 1.27.141

- Split the star colour report out of the finish's star colour step; it reports the same (#104).

## 1.27.140

- Split how the finish settings' named choices are checked into one helper; they resolve the same (#104).

## 1.27.139

- Split the disc finder's circle search into smaller steps; it finds the same circles (#104).

## 1.27.138

- Split the deconvolution star-size measurement into smaller steps; it measures the same (#104).

## 1.27.137

- Internal: the sky chart draws each catalogue object, and picks its colour, in its own helpers, with no change in the chart (part of #104).

## 1.27.136

- Internal: the calibration step's per-group masters and bad-pixel map are worked out in their own helper, with no change in the result (part of #104).

## 1.27.135

- Internal: the capture advice's limit on sub length from a comet's own motion is its own helper, with no change in the advice (part of #104).

## 1.27.134

- Internal: the finish's crop, colour fringe and banding steps each have their own helper, with no change in the result or the log (part of #104).

## 1.27.133

- Internal: the local debanding measures each channel in its own helper, with no change in the result (part of #104).

## 1.27.132

- Internal: debanding's row and column measurements are their own helpers, with no change in the result (part of #104).

## 1.27.131

- Internal: the session health log's group name after each line is its own helper, with no change in the log (part of #104).

## 1.27.130

- Internal: the Sun and Moon processing stage's notes on left-out captures and its list of captures held by the gear check each have their own helper, with no change in the run (part of #104).

## 1.27.129

- Internal: reading a FITS file's capture time and temperature each have their own helper, with no change in what is read (part of #104).

## 1.27.128

- Internal: the Sun and Moon sharpening measures the limb's blur, and picks the region to weigh when there is no limb, in their own helpers, with no change in the result (part of #104).

## 1.27.127

- Internal: the --only selector's lookup of named mosaics and colour sets is its own helper, with no change in what is selected (part of #104).

## 1.27.126

- Internal: the mosaic grouping's panel test and its break between mosaics each have their own helper, with no change in the mosaics found (part of #104).

## 1.27.125

- Internal: the grouping of still files into bursts is its own helper, with no change in the captures found (part of #104).

## 1.27.124

- Internal: the optics history's log lines for a night are written by their own helper, with no change in the log or the files (part of #104).

## 1.27.123

- Internal: the image scale check's recording of the measured scale and its message each have their own helper, with no change in what is recorded or said (part of #104).

## 1.27.122

- Internal: the satellite trail check's choice of the longest run and its trimming each have their own helper, with no change in the trails found (part of #104).

## 1.27.121

- Internal: the plate solve's ASTAP command line and its .wcs file fallback each have their own helper, with no change in the solve (part of #104).

## 1.27.120

- Internal: the colour set processing for Moon and Sun captures loads its channels and finds its disc mask in their own helpers, with no change in the result (part of #104).

## 1.27.119

- Internal: the inventory's check for a dark-looking frame between two lights is its own helper, with no change in which frames are relabelled (part of #104).

## 1.27.118

- Internal: the inventory summary's calibration plan and calibration check lines each have their own helper, with no change in what it prints (part of #104).

## 1.27.117

- Internal: the inventory's exposure clustering for light groups has its own helpers, with no change in the groups (part of #104).

## 1.27.116

- Internal: the health report's check of which runs overlap a drop in star count is its own helper, with no change in the findings (part of #104).

## 1.27.115

- Internal: the night health report's per-group summary and its focus and temperature trends each have their own helper, with no change in the report (part of #104).

## 1.27.114

- Internal: the check of frames against a lens setup's focal length is its own helper, with no change in the messages (part of #104).

## 1.27.113

- Internal: the built-in background removal's cell sampling and its dark starting cells each have their own helper, with no change in the sky model (part of #104).

## 1.27.112

- Internal: the star colour balance's explanation (why the camera and optics balance was used) is its own helper, with no change in the choice or the note (part of #104).

## 1.27.111

- Internal: the Sun and Moon limb fit's edge finding and its final answer each have their own helper, with no change in the fits (part of #104).

## 1.27.110

- Internal: the capture advice report's advice list and numbers table rows each have their own helper, with no change in the report (part of #104).

## 1.27.109

- Internal: the read noise floor's choice of master (bias, else dark) and the flat's level each have their own helper, with no change in the numbers (part of #104).

## 1.27.108

- Internal: the calibration check's spot finder measures each found area in its own helper, with no change in the spots it reports (part of #104).

## 1.27.107

- Internal: the calibration library's role check (bias, dark, flat, dark flat) is its own helper, with no change in which sets are offered or their order (part of #104).

## 1.27.106

- Internal: the preset command's actions (save, delete, export and the rest) each have their own helper, with no change in what the command does (part of #104).

## 1.27.105

- Internal: the gear file's per-setup check is split into a part lookup and the rest, with no change in what it reports (part of #104).

## 1.27.104

- Split the finish preset check into smaller steps; it finds the same problems (#104).

## 1.27.103

- Split the target folder search into smaller steps; it finds the same folders (#104).

## 1.27.102

- Split the site file's horizon reading into smaller steps; it reads the same (#104).

## 1.27.101

- Split the check of which catalogue objects lie in a picture into smaller steps; it finds the same (#104).

## 1.27.100

- Split the disc tools' pipeline command (solarproc, lunarproc) into smaller steps; runs go the same way (#104).

## 1.27.99

- Split the raw AVI reader's chunk walk into smaller steps; it reads AVI files the same (#104).

## 1.27.98

- Split the stacking run (light groups, stacks.csv, the summary) into smaller steps; it stacks and reports the same (#104).

## 1.27.97

- Split the trail detector into smaller steps; it finds the same trails (#104).

## 1.27.96

- Split the sample-run comparison's report into smaller steps; it reads the same (#104).

## 1.27.95

- Split the star recolouring into smaller steps (painting one star, writing the star table); it recolours the same (#104).

## 1.27.94

- Split the star measurement for star colour into smaller steps; it measures the same (#104).

## 1.27.93

- Split the gear record for a night's frames (gearframes.prepare) into smaller steps; it records the same (#104).

## 1.27.92

- Split the gear file's type check into smaller steps; it accepts the same values (#104).

## 1.27.91

- Split the inventory's flat check into smaller steps; it ranks flats the same (#104).

## 1.27.90

- Split the finishing run into reading an optics' stack maps, its colour balance key, finishing one optics and the summary; targets are finished exactly as before (#104).

## 1.27.89

- Split adding offered gear into adding its cameras and optics and adding its setups; offers are added exactly as before (#104).

## 1.27.88

- Split the session health report's registration step into collecting the registered frames and reading one frame's shift, rotation and transparency; the report reads exactly as before (#104).

## 1.27.87

- Split the contact sheet writer into a class's pages, one page, one tile and a tile's third line; the sheets and tiles.json are written exactly as before (#104).

## 1.27.86

- Split the mosaic pose solver into finding the unknowns, solving rotations, solving shifts and measuring each pair's misfit; poses come out exactly as before (#104).

## 1.27.85

- Split the video frame averaging into grouping the frames into runs and writing each run; videos give exactly the same frames as before (#104).

## 1.27.84

- Split the run stage gallery's record step into finding the stage's entry, copying its picture, placing the entry and writing stages.json; the gallery is written exactly as before (#104).

## 1.27.83

- Split the XISF reader's pixel-byte step into reading the stored bytes and undoing their compression; it reads files exactly as before (#104).

## 1.27.82

- Sun and Moon tools: the `file` command is split, with building the capture record from the files and describing it in their own functions (#104); the same captures are read and processed, with the same messages.

## 1.27.81

- Sun and Moon tools: the scan stage is split, with the frame kind count, the warnings and the catalog's columns (now shared with save_catalog) in their own functions (#104); the same catalog, messages and summary result.

## 1.27.80

- Sun and Moon tools: the calibrate step is split into finding the master dark and finding the flat (#104); the same calibration frames, warnings and reports are used.

## 1.27.79

- Gear check: the Sun's or Moon's disc size check is split into why it can't be checked, why it can't be trusted and the comparison with the gear (#104); the same findings and messages are given.

## 1.27.78

- Calibration check: a flat set's exposure finding is split, with what is wrong and its message in their own functions (#104); the same findings and suggested exposures are given.

## 1.27.77

- Site file: the check of a list of sites is split, with what only several sites can get wrong in its own function (#104); the same problems are reported, in the same order.

## 1.27.76

- XMP history: reading a packet and cleaning its options for JSON are split into small steps (#104); the same records are read and written.

## 1.27.75

- Horizons observer table: `parse` split, with the columns found through a table (#104); the rows read the same.

## 1.27.74

- `lucky.align.outline_centre` finds a disc's centre from its edge, and `rgb_shift` uses it in place of the brightness centroid when the correlation disagrees; lunarproc's colour alignment gets this too.

## 1.27.73

- A capture's gear record (`gearcheck.setup_record`) now says whether the setup has an ADC (`adc`), for planetproc's dispersion check (#316).

## 1.27.72

- Split the GPS tag reader (`frames.gps_from_tags`) into its coordinate, position and height steps (complexity 25 to 11); what it reads is unchanged (#104).

## 1.27.71

- The previews peak at about 54 bytes per pixel on top of the stack instead of 80 (112 on frames under 2400 px wide), and finding hot pixels from the lights without a dark holds its 15 frames once instead of about three times over. The outputs are unchanged, byte for byte (part of #328).

## 1.27.70

- Inventory, calibration masters and the stack's measuring step now choose how many frames to work on at once from measured memory per sensor pixel and the frames' real size, as the stacks already did, instead of a rough rule that assumed an 8-megapixel camera. On a large sensor with little free memory they start fewer workers instead of swapping; with plenty of memory nothing changes. A worker count you set is kept, with a warning when it won't fit. Results don't change.

## 1.27.69

- Processing one Sun, Moon or planet capture is split into smaller helpers. Results are unchanged.

## 1.27.68

- Assembling a disc mosaic from its panels is split into smaller helpers. Results are unchanged.

## 1.27.67

- Opening a capture (a video, a burst of files or one file) is split into smaller helpers. Results are unchanged.

## 1.27.66

- Finding bad pixels when there is no dark is split into smaller helpers. Results are unchanged.

## 1.27.65

- Applying hand edits to the calibration plan is split into smaller helpers. Results are unchanged.

## 1.27.64

- Tidying a gear file as it is read is split into smaller helpers. Results are unchanged.

## 1.27.63

- The timeline of a planet, Sun or Moon capture is split into smaller helpers. Results are unchanged.

## 1.27.62

- The sensor drift and dithering check is split into smaller helpers. Results are unchanged.

## 1.27.61

- Opening a set of FITS frames for the planetary, lunar and solar tools (`lucky.sources.FitsSource`) is split into smaller helpers. Results are unchanged.

## 1.27.60

- Fetching the Gaia catalogue (`gaia.fetch_catalog`) is split into smaller helpers. Results are unchanged.

## 1.27.59

- The advice for one light group of a night (`advisor.night_group_advice`) is split into smaller helpers. Results are unchanged.

## 1.27.58

- The sub length advice (`advisor.sub_length`) is split into smaller helpers. Results are unchanged.

## 1.27.57

- The deep-sky inventory run (`inventory.run_inventory`) is split into smaller helpers. Results are unchanged.

## 1.27.56

- Reading a raw file's EXIF tags with exifread (`frames._read_exif_exifread`) is split into smaller helpers. Results are unchanged.

## 1.27.55

- Averaging a video into FITS frames (`readers.extract_video`) is split into smaller helpers. Results are unchanged.

## 1.27.54

- Fitting the Sun's and the Moon's limbs (`disks.fit_discs`) is split into smaller helpers. Results are unchanged.

## 1.27.53

- Matching a capture to its gear setup (`gear.match`) is split into smaller helpers. Results are unchanged.

## 1.27.52

- Star detection (`stars.detect`) is split into smaller helpers. Results are unchanged.

## 1.27.51

- Solving the mosaic panels' poses from their overlaps (`mosaic.solve_poses`) is split into smaller helpers. Results are unchanged.

## 1.27.50

- The dust check of a master flat (`calcheck.flat_check`) is split into smaller helpers. Results are unchanged.

## 1.27.49

- Leaving out streaks that sit at the same place in several frames (`trails.drop_fixed`) is split into smaller helpers. Results are unchanged.

## 1.27.48

- Finding the colour sets among lucky-imaging captures (`lucky.lrgb.colour_sets`) is split into smaller helpers. Results are unchanged.

## 1.27.47

- Picking the flat and flat-dark for a lucky-imaging capture (`lucky.flats.match`) is split into smaller helpers. Results are unchanged.

## 1.27.46

- The capture advice for an eclipse session (`advisor.eclipse_advice`) is split into smaller helpers. Results are unchanged.

## 1.27.45

- The small TIFF tag reader used for Canon CR3 files (`frames.tiff_tags`) is split into smaller helpers. Results are unchanged.

## 1.27.44

- Grading the frames of one light group (`inventory.grade_group`) is split into smaller helpers. Results are unchanged.

## 1.27.43

- Finding the limb of a bright disc (`disks.limb_circle`) is split into smaller helpers. Results are unchanged.

## 1.27.42

- Finding which mosaic panels overlap (`mosaic.find_pairs`) is split into smaller helpers. Results are unchanged.

## 1.27.41

- Writing session_health.md (`health.markdown`) is split into smaller helpers. The report is unchanged.

## 1.27.40

- Matching star patterns between frames (`stars.match`) is split into smaller helpers. Results are unchanged.

## 1.27.39

- Checking a gear file field by field (`gear.file_problems`) is split into smaller helpers. The problems it finds are unchanged.

## 1.27.38

- The check for dust the flat did not correct (`calcheck.residual_check`) is split into smaller helpers. Results are unchanged.

## 1.27.37

- Finishing an image (`finish.finish_one`) is split into smaller helpers. Results are unchanged.

## 1.27.36

- The finish's banding check no longer compares a colour channel with diagonals it couldn't measure ([#459](https://github.com/mayersjd/AstroProc/issues/459)). On a small colour-camera stack the red and blue diagonals had too few usable pixels, so the ratio was taken against zero and reported as billions ("lines differ 11377065149.4x"). Such a channel is now left out; when no channel can be measured, nothing is removed and the report says `null`. On the sample library the reported ratio is now 2.02, and the picture is unchanged.
- Pictures are read and written on any path ([#463](https://github.com/mayersjd/AstroProc/issues/463)): on Windows, a photo library (or a user folder) whose path has a character outside the code page, such as `Ästrofotos Über Ω`, lost every TIFF and JPEG, and the run still ended Done. A new `astrocore.cvfiles` reads and writes them in memory, and a picture that can't be written now stops the stage with an error.

## 1.27.35

- **New** ([#47](https://github.com/mayersjd/AstroProc/issues/47)): `sessions.reuse_note(out, source)`, the log line for earlier stages reused in a run folder. It says "continuing in <folder>; reusing its earlier stages" when `--overwrite` writes into the folder the earlier stages came from, and "new run folder; reusing earlier stages from <folder>" otherwise. Used by deepskyproc and eclipseproc. Results are unchanged.

## 1.27.34

- Split the focus trend analysis into smaller helpers (no change in behaviour).

## 1.27.33

- The night's capture advice (`advisor.night_report`) is split into smaller helpers. The advice is unchanged.

## 1.27.32

- The stack stage's calibration check (`calcheck.stack_check`) is split into smaller helpers. Findings and warnings are unchanged.

## 1.27.31

- The gear setup lookup (`gear.resolve`) is split into smaller helpers. Results are unchanged.

## 1.27.30

- The finish step's colour stage is split into smaller helpers. Results are unchanged.

## 1.27.29

- The lucky-imaging gear check (`check_capture`) is split into smaller helpers. Results are unchanged.

## 1.27.28

- Split the mosaic brightness match into smaller helpers; the match is unchanged (#104).

## 1.27.27

- Split the XISF header reader into smaller helpers; reading is unchanged (#104).

## 1.27.26

- Split the session focus chart into smaller helpers; the chart is unchanged (#104).

## 1.27.25

- The video capture record (`lucky.captures.video_record`) is split into smaller helpers (complexity 33 to 11). Its records are unchanged.

## 1.27.24

- The whole-disc extraction (`lucky.stack.extract_disc`) is split into smaller helpers (complexity 33 to 11). Its results are unchanged.

## 1.27.23

- The calibration plan check's `plan_check` is split into smaller helpers (complexity 33 to 10). Its findings are unchanged.

## 1.27.22

- Split the mosaic's assemble into smaller helpers. Mosaics and their reports are unchanged (#104).

## 1.27.21

- Split the gear filter check into smaller helpers. The problems it reports are unchanged (#104).

## 1.27.20

- Split the disc tools' catalogue builder (lucky.disctool.build_catalog) into smaller helpers; the catalogue is unchanged (#104)

## 1.27.19

- Split the night drift check (history.drift) into smaller helpers; its findings are unchanged (#104)

## 1.27.18

- Split the session finding (resolve_sessions) into smaller helpers; the sessions found are unchanged (#104)

## 1.27.17

- Split the site file check into smaller helpers, with the same problems reported (#104)

## 1.27.16

- Split the night history rows into smaller helpers, with the same rows (#104)

## 1.27.15

- Split the gear offers (cameras and lenses seen in your files) into smaller helpers, with the same offers (#104)

## 1.27.14

- Split the calibration plan for a light group into smaller helpers, with the same plans (#104)

## 1.27.13

- Split the calibration library scan into smaller helpers, with the same sets (#104)

## 1.27.12

- Split the solar and lunar list command into smaller helpers, with the same output (#104)

## 1.27.11

- Split the lucky-imaging pipeline command into smaller helpers; what it does and says is unchanged (#104)

## 1.27.10

- Split the capture folder scan into smaller helpers; the catalogue is unchanged (#104)

## 1.27.9

- **Fix** ([#87](https://github.com/mayersjd/AstroProc/issues/87)): damaged FITS and SER files now fail
with a clear, catchable error naming the file instead of leaking low-level reshape, key or struct errors.

## 1.27.8

- The capture advice is built by smaller functions; no change in output (#104)

## 1.27.7

- **Gear list** ([#135](https://github.com/mayersjd/AstroProc/issues/135)): adds five Dobsonian and truss Newtonian telescopes (Sky-Watcher FlexTube 400P and Stargate 500P, Orion SkyQuest XT8, Apertura AD8, Explore Scientific 10" Truss Tube). Results are unchanged.

## 1.27.6

- The gear file's check split into smaller functions, with the same messages (#104)

## 1.27.5

- The deep-sky calibration step split into smaller functions, with the same results (#104)

## 1.27.4

- The Sun and Moon tools' work on one capture split into smaller functions, with the same results (#104)

## 1.27.3

- The deep-sky session health check's night timeline split into smaller functions, with the same findings (#104)

## 1.27.2

- The deep-sky stack's per-group step split into smaller functions, with the same results (#104)

## 1.27.1

- The solar and lunar process stage split into smaller functions, with the same results (#104)

## 1.27.0

- One capture's frames are measured for alignment by several worker processes (`stack.measure_workers`, 'auto': the cores less one, at most 8), so a single video stacks about twice as fast on four cores, with the same result to the bit; `workers.pool` takes a start method (#133)

## 1.26.0

- Each stage of a run now leaves a small picture and a line on what it did, in the run folder's stages.json and stages/ folder, for AstroProc's stage gallery (#239)

## 1.25.0

- Starless and stars-only layers of the finished picture (`finish.star_layers`), made with StarNet when it is found and by a classic method otherwise; the two screen back to the picture (#207)

## 1.24.0

- Bayer drizzle for deep-sky stacks (astrocore.drizzle, stack.drizzle: off, 1.5 or 2): each raw sample keeps its colour and lands where it falls on a finer grid, with per-colour weights and clipping, gaps filled from neighbours, and a dither report; the stack report gains stack_scale_arcsec_px (#200)

## 1.23.0

- finish.deconvolution (off by default: light, normal or strong): Richardson-Lucy on the linear stack with the star shape measured from the stack's own stars, a shape per part of the field when it varies, and guards against rings, sky noise and clipped cores (#201)

## 1.22.0

- What changed after an update: `sample_data/run_samples.py --compare` runs the sample library and lists the pictures, report values and files that moved against the last run before it, in `_processed/sample_changes.md` (new `astrocore.runcompare`) (#230)

## 1.21.0

- Finished JPEG and TIFF pictures carry their processing history as XMP: the tool and its version, the step and look, the options and the files they were made from, by name only (new `astrocore.xmp`; `render.write_jpeg` and `write_tiff16` take `history=`) (#238)

## 1.20.0

- **Gear seen in your files, offered to add** (#234): `gear_offers(gear, sightings, dismissed)`: for each camera and focal length the runs recorded that matches none of your setups, what is missing (the camera, from the built-in list when it is there, else named as the file names it with its pixel size still to type; a lens, or for an astronomy camera a telescope, of that focal length when none of your optics gives it; a setup pairing them), most frames first, with a plain sentence; a retired camera, or a camera of yours seen with no focal length, gets none. `apply_offer(gear, offer)` adds them, reusing what an earlier offer added. Nothing is added by `gear_offers` (#234)

## 1.19.0

- **Focus and temperature trend** (#233), new module `focus`: per light group, star size fitted against time and against the temperature the files record (`analyse`: px per hour, px per °C, the sharp size as the 25th percentile, frames above 1.5x the median left out), and how often to refocus to keep the stars within 10 % of their sharpest (`refocus_every_min`, `refocus_every_c`), else "one focus was enough". `chart` draws `session_health_focus.png` (star size, fitted line, temperature on a second axis; one panel per group). `health.night_report` adds `focus`, `health.write` the chart (output `session_health_focus_chart`), `session_health.md` a "Focus and temperature" section and the log a line per group. `Frame.temperature_c`, a new manifest.csv column: a Canon raw's camera temperature from its maker notes (exifread with `details=True`, no thumbnail), EXIF's AmbientTemperature (`frames.temperature_from_tags`), or a FITS or XISF header's AMB-TEMP, AMBTEMP, AOCAMBT, FOCTEMP, FOCUSTEM or CCD-TEMP (-50 to 80 °C) (#233)

## 1.18.0

- A run's cover picture: a stage names it as `cover` in its `stage_done` outputs, and the reporter keeps it in the session's folder as `cover.json` (`astrocore.cover`: pick, write, read); the Sun and Moon tools' finished picture is named as their cover (#212)

## 1.17.0

- `astrocore.runsettings`: the options a run recorded in its `report.json` files (a finish's look options, the settings a run changed from its defaults) and the ones that differ between two runs, with both values (#199)

## 1.16.0

- Named finish presets (`astrocore.presets`): the look options of a finished run kept under a name in `astro_presets.json` (or `ASTRO_PRESETS`), with built-in presets for every `stretch`, `noise_reduction` and `star_colour` choice, export and import as one small file, and the shared `--preset` option and `preset` command for the tools. Results are unchanged (#198)

## 1.15.0

- Stacking: `stack.weights` can be `"quality"`, which weighs each frame by its sharpness (FWHM), roundness and star count as well as its noise, so soft, trailed or clouded frames count for less; `report.json` gives the weights and the formula under `weighting`. The default stays `"noise"`, so results don't change unless you choose it (#203)

## 1.14.0

- XISF, PixInsight's format: `readers.install()` registers `.xisf` frames (mono or colour; 8, 16 or 32-bit integers or 32 or 64-bit floats; planar or interleaved; uncompressed or zlib) through the same reader registry as FITS, with their FITS keywords and XISF properties as the header. The new `astrocore.xisf` writes linear images, and `stack.outputs.xisf` and `integrate.outputs.xisf` (off by default) add `stack.xisf` and `combined.xisf` for PixInsight (#197)

## 1.13.0

- Horizon profiles: a site in the shared site file may carry `"horizon"`, a list of `[azimuth, altitude]` points in degrees, saved sorted by azimuth (a point at 360 is the one at 0). `site.horizon_altitude()` gives the horizon's altitude at any azimuth, joining the points all the way round (flat at 0 with no profile); `site.read_horizon()` reads the plain-text lists N.I.N.A., Stellarium, Cartes du Ciel and APT write, naming the first line that isn't a pair; `site.horizon_text()` writes one. A site without a profile is saved as before, and the file check (`file_problems()`) knows the new field (#196).

## 1.12.0

- `gear.file_problems()` and `site.file_problems()` (with `read_problems()` for the file on disk) check a hand-edited gear or site file field by field: a wrong type, an entry with no name, an impossible value or a key the tools don't use, each named with its place in the file, such as `cameras, entry 2 (ASI 533)`; a mistyped site position is named by its type, never shown. `site.load_all()` names the place when it refuses a file (#228).

## 1.11.0

- The inventory measures each flat set's level against a target (inventory.flat_target_level, 45 % of the camera's range) and warns about under- or over-exposed flats with a suggested exposure, in the calibration check (#231)

## 1.10.0

- Calibration maps the bad pixels: cold pixels and dead rows and columns as well as hot ones, from the dark and the flat; each camera's map is kept and used on a night with no darks, and calibration.json says which map each light group used (#205)

## 1.9.0

- `stack.best_frames` for the disc tools (solarproc, lunarproc) and `astrocore.lucky.stack.write_best_ser` for planetproc: the best frames of a capture, cropped and centred on the disc as Stage A followed it, calibrated but not debayered, written as `best_frames.ser` in time order with each frame's time, for other stackers. The setting takes a share (`0.25`, `"25%"`) or a number of frames (`500`); 0 is off. `sources.write_ser` takes the observer name (the tool) instead of always writing planetproc (#210).

## 1.8.0

- Retired gear: `"retired": true` on a setup, camera, telescope or lens, accessory, filter or mount keeps it in the gear file for old results but leaves it out of `setups()` (pass `retired=True` for all of them) and of automatic matching. A setup is retired when it, its camera or its optic is. A folder assigned to a retired setup still uses it, `resolve()` still finds it by name (`--gear-setup`), and `Setup.retired` and the setup record say so (#215).

## 1.7.0

- The contact sheets come with `contact_sheets/tiles.json`: where each frame's thumbnail is on its sheet and which file it is, so a viewer can show that frame's row of `manifest.csv` (#225).

## 1.6.0

- The scan's warning for files that can't be read now names each one and why ("Light_003.fits (cut short: 128,160 of 254,880 bytes)", "an empty file"), up to five, instead of only counting them; they are still left out as class `error`. New `inventory.file_damage` (an empty file, or a FITS file shorter than its header says) and `inventory.unreadable_warning` (#237).

## 1.5.0

- Crash capture: `Reporter.crash(e)` reports an unexpected error with its stack trace in the `error` event (`traceback`), saves it as `crash.txt` in the session's run folder (`crash_file`) and prints it in the readable output; `Reporter.crashed(message, trace)` does the same for a trace caught in a worker process. `clitools.failed` uses it, so deepskyproc's and eclipseproc's unexpected errors are saved too (#241).

## 1.4.0

- Stage times: `Reporter` times each stage and adds `seconds` to its `stage_done` event, and a session whose output is a run folder keeps the times in `stage_times.json` there (`stage`, `started`, `seconds`; `total_seconds`), rewritten after each stage; a run that carries on in the folder keeps the times already there. `stage_done(..., seconds=)` takes a time measured in a worker. The readable output says how long a stage of a second or more took (#236).

## 1.3.1

- `astrocore.untouched`: snapshot a library's files and list what a run changed, removed or added outside `_processed`; every tool's end-to-end test now checks that its runs leave the input files alone (#161).

## 1.3.0

- `astrocore.planets.central_meridian` and `central_meridians`: a planet's central meridian longitude (Jupiter's Systems I and II, Saturn's System III, Mars) at a moment, from its pole and rotation, checked against Meeus's worked examples (#209).

## 1.2.0

- Captures whose target is named only in the file name are found: in a folder whose path names no target, the scan looks at the files whose own name names one (`Imaging/2026-01-10/Jupiter_0300.ser`), each as that target's (`lucky.captures.name_target`). A folder name still wins over a file name, so libraries that worked before give the same catalogue. The empty-library message for the Sun and Moon tools now says "folders or files named ...".

## 1.1.15

- The settings sections solarproc and lunarproc share as they are (burst, calibration, stack and mosaic) and their allowed values now live in `lucky.discconfig` (`SHARED`, `SHARED_CHOICES`), with the comments the settings forms show, and `discconfig.describe_settings` reads the help from there and from the tool. Nothing in any result or setting changes.

## 1.1.14

- A SER capture that ends before its header's frame count (a crash or a full disk while recording) is now reported: sources.cut_short() gives "capture cut short: 14 of 80 frames", and the Sun and Moon tools warn with it.

## 1.1.13

- Frame records share astrocore's add_note and time, from a new FrameBase that eclipseproc's Frame builds on too; frame fields and manifest columns are unchanged.

## 1.1.12

- **Fix** ([#56](https://github.com/mayersjd/AstroProc/issues/56)): the inventory's flat check takes the lights' dark (or, without one, their bias) out of their background before it compares them with each flat, as it already did for the flats. FITS lights from capture programs that don't write `PEDESTAL` (NINA, SharpCap, ASIAIR) carry the camera offset in their data, which diluted their vignetting: the check then warned "CHECK flat: the lights' background fits no flat at all as well as ..." although the flat was right. The flat scores in `calibration_plan.csv` and `summary.json` change, and so can the warning and which flat is chosen when there are several candidates. Calibration itself already subtracted the dark, so pictures don't change.

## 1.1.11

- `stack.outputs` and `integrate.outputs` in the shared defaults no longer have a `jpeg` switch, which nothing read: the preview JPEGs are always written.

## 1.1.10

- `list` on a library with nothing to process now says so, and what it looks for, as `scan` does: "no Sun captures found under ... (folders named Sun, Solar, ...)". It also emits a warning event with `--json`. Before, solarproc and lunarproc printed only `Running: list` and exited 1.

## 1.1.9

- Capture advice names a planet the way a sentence does: "but Jupiter turns", not "but the Jupiter turns". The Sun and the Moon keep "the".

## 1.1.8

- A paused run's resume command now starts with the Python that runs the tool, for example `.venv\Scripts\python.exe -m planetproc run ...`, so it can be pasted as printed. Before, it started with a bare `planetproc`, which the one-click setup doesn't install. This covers planetproc, solarproc and lunarproc. The new `clitools.command()` gives the other tools the same start.

## 1.1.7

- **Fix** ([#97](https://github.com/mayersjd/AstroProc/issues/97)): a capture program's settings file (SharpCap,
FireCapture and the like) is read the same on every system: as UTF-8, with a byte-order mark dropped, or else as
Windows-1252. Before, Windows read it as Windows-1252 and other systems as UTF-8, and a byte-order mark hid
the camera name on the first line. Results change only where such a file has a byte-order mark or non-ASCII text.

## 1.1.6

- **Fix** ([#96](https://github.com/mayersjd/AstroProc/issues/96)): a raw AVI that can't be read as raw frames (a
compressed AVI, an unsupported bit depth) no longer leaves its file open while it is read again as a video,
which on Windows blocks moving or deleting it. Results are unchanged.

## 1.1.5

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): FITS, JPEG/TIFF/PNG and video frames are read
in worker processes on Windows too. A spawned worker (always on Windows) started without the readers that
`readers.install()` registers, so inventory marked every FITS frame as unreadable ("File format not
recognized"), and a deep-sky night of FITS frames, such as the sample library, found no lights.
`readers.install()` is now noted with the new `frames.note_installer()`, and `workers.pool()` runs the noted
set-ups in every worker; the inventory, calibration and stacking pools now use `workers.pool()`. Results on
Linux and macOS (where workers are forked) are unchanged.

## 1.1.4

- **Fix** ([#46](https://github.com/mayersjd/AstroProc/issues/46)): `require()` now checks the patch number as well as the major and minor numbers, so a tool requiring astrocore 1.1.1 rejects 1.1.0. Two-part versions such as 1.1 still mean 1.1.0. Image-processing results are unchanged.

## 1.1.3

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)): reusing earlier stages into the folder they came from (`sessions.reuse_earlier_stages`, as eclipseproc's and deepskyproc's later stages with `--overwrite` do) no longer raises `SameFileError` when copying `manifest.csv` onto itself. A file that is already the destination is left as it is. Nothing changes when the folders differ.

## 1.1.2

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55)): FITS frames from an astronomy camera on a telescope now match your telescope setup. The `FOCALLEN` that NINA, ASIAIR, SharpCap and APT write is the telescope's focal length, but `gear.match` took any focal length for a lens's and looked only at lens setups, so nothing matched and the gear check paused (*"no gear setup matches them"*, or with `--gear-setup`, *"a lens focal length of 550 mm in EXIF, but … is a telescope setup"*). Now a focal length that fits no lens setup matches a telescope setup whose focal length fits it within 5 %: its effective one (with the reducer or Barlow) first, else the telescope's own; two or more fitting only by the telescope's own are left to the image scale (`BY_SCALE`), unless one is locked. A focal length that fits nothing still matches nothing, even with a locked setup (it may be a lens's). New `gear.scope_fits`, `gear.scope_focal_mismatch` and `gear.BY_FOCAL` (`how` = "telescope focal length"). The gear checks (`gearframes.disagreements`, `lucky.gearcheck`) no longer flag a focal length that fits the telescope setup, and say *"a focal length of 600 mm in their headers, but '…' is a telescope setup of 800 mm, 1250 mm without its accessories"* when it doesn't. Results change for FITS frames that carry a focal length: deepskyproc, cometproc, and planetproc, solarproc and lunarproc on FITS captures now take the telescope setup's pixel size and focal length instead of pausing or falling back to the header's. EXIF from DSLRs and lenses is matched as before.

## 1.1.1

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): the Sun and Moon tools' eclipse handoff (`lucky.disctool.eclipse_of`) no longer goes by the saved site alone. The frames' EXIF GPS is the place when they recorded one (`gps_of`), and an eclipse seen there within 17 h also counts (a camera clock in another zone); a capture in a folder named for an eclipse of the tool's body (`named_for_eclipse`) counts within 17 h of one anywhere. New `sunmoon.eclipse_near` (an eclipse within some hours of a time, anywhere on Earth) and `disctool.eclipse_name`/`eclipse_window` (no more "solar solar eclipse"; a window over two days shows its dates). Results change only for captures taken during an eclipse.

## 1.1.0

- **Stacks at different image scales combined** (`scales`): a disc's centre, size and angle (`disc`), resampling by the ratio of measured image scales (`scale_matrix`, `warp`), a small rotation and shift to line stacks up (`register`), brightness matching (`match_gain`), and combining detail size by detail size (`radial_power`, `frequency_weights`, `combine`): each spatial frequency of the result is a mean of the stacks' weighted by their own signal over noise there, with nothing finer than a stack's own pixels and a planet's rotation counted as a blur. planetproc's combining across Barlows uses it; deepskyproc's combining across focal lengths is meant to. Nothing else changes.

## 1.0.1

- **Fix**: tzdata is a requirement, so named time zones (`site.to_utc`, the optics history's local times) work on Windows, which has no time-zone database of its own.

## 1.0.0

- **1.0**: The first public release. Every tool now asks for astrocore 1.0 or newer. No change in any result.

## 0.55.1

- **Long functions split**: `lucky.stack.stack` (383 lines), `finish.finish_one` (338) and `stack.stack_group` (273) call their steps, now functions of their own. Nothing in any result changes.

## 0.55.0

- **Shared ephemerides**: a new `planets` module holds the planets' sizes, poles, Horizons ids, JPL's approximate elements and the built-in positions (`builtin`, `geocentric`, `sub_earth_latitude`, `saturn_ring_tilt`), from planetproc (astroplan's elements table is the same one). `site.fixed_zone` reads 'UTC' and 'UTC+/-H[:MM]' zones and `site.to_utc` turns a camera clock into UTC (from cometproc; astroplan uses the first). `frames.gps_from_tags(rounded=False)` gives the position as recorded (cometproc's). Nothing in any result changes.

## 0.54.0

- **eclipseproc's near copies on astrocore's**: `calibrate.combine` takes a tool's own frame reader (`read`) and can return the first frame's whole layout info (`full_meta`); `inventory.write_manifest` takes the tool's own frame record (`frame_class`); `sessions.reuse_earlier_stages` takes a tool's own record files (`files`), inventory check (`has_inventory`) and later stages' results (`resolvers`). Nothing in any result changes.

## 0.53.0

- **cometproc's inventory and fixed pattern on astrocore's**: the inventory's steps are functions of their own, which deepskyproc's `run_inventory` and cometproc's both use: `pair_jpegs`, `measure_all` (the workers' results in the files' order), `class_hint`, `hand_classes`, `plan_calibration` (with `min_frames` and `hand_flat_alternatives`, which cometproc leaves off), `plan_warnings`, `write_records`, `counts_and_span`, `time_span`, `plan_summary`. `stack.measure_pattern` takes a tool's own frame loading (`load`), alignment (`matrix`) and float16 handling (`overflow_nan`). Nothing in any result changes.

## 0.52.0

- **planetproc on the shared lucky-imaging pieces**: `lucky.disctool.DiscTool` serves planetproc too (its `finish`, `site_of` and `targets_of` are optional, as planetproc processes captures its own way) and gains three hooks: `scale_from` (what the image scale is measured from, in the no-setups note), `frame_times` (each frame's time for the health report of a capture without them) and `advice_target` (what the capture advice names). `plan_captures` keeps a capture's own fixed output folder unstamped (`fixed_out`). `disccli.resume_command` takes a tool's own options (`lists` before `--only`, `values` after `--match`). solarproc's and lunarproc's results and events are unchanged.

## 0.51.0

- **One event reporter**: `lucky.events.Reporter` is a subclass of `events.Reporter`, keeping only what is that family's own (`session_start`/`session_done` name the session in their own fields, progress with an unknown total and no console line, stripped messages, its console lines, strict JSON through `dumps`); `emit`, `say`, `warning`, `stage_done`, `review_needed`, `run_done` and `error` are one copy. `events.Reporter` takes `quiet` too (a keyword, last). Every event and console line unchanged, for both families. A progress event with no total no longer fails in `events.Reporter`.

## 0.50.0

- **Shared command-line pieces**, new module `clitools` (standard library only): the options every frame tool has (`add_output_args`: --out, --config, --workers, --json, --overwrite; `add_set_arg`, `add_gear_args`, `add_site_name_arg`, `add_list_parser`), and the steps every `main` takes (`info_or_init`, `settings_or_error`, `root_or_error`, `warn_ignored`, `paused`, `failed`). deepskyproc, cometproc and eclipseproc build their parsers from them (the `--help` text is unchanged), and planetproc and astroplan use the parts they share. Nothing in any result changes.

## 0.49.0

- **One gear check for a night's or session's frames**: `gearframes.prepare` (the setup chosen, matched or still to be chosen by the image scale, or none; the record written to `gear.json`) and `gearframes.summary` (the one-line report), which cometproc's and eclipseproc's `gearcheck` had as near copies; `with_camera` gives eclipseproc's record (the camera named, `measured`, `mirrored` unknown until known). `lucky.gearcheck.summary` is `gearframes.summary` with the filters and the flip. Records and messages unchanged.

## 0.48.0

- **The Sun and Moon tools' settings shared**, new module `lucky.discconfig` (standard library only): `check` (the allowed values, the finishing numbers that must be 0 or more or within 0-1, a tool's own checks, the site's latitude and longitude together), `load_config` (defaults < file < overrides, the shared site file filling an empty site), `non_defaults`, `site_of` and `targets_of`. solarproc's and lunarproc's `config.py` keep their DEFAULTS, CHOICES and own checks and call these. Nothing in any result changes.

## 0.47.1

- **The same result every run with several workers**. `stack.two_pass` adds each band's chunk sums in chunk order (new `stack.in_order`), not in the order the workers finish: floating-point sums depend on the order, so two runs with 2+ workers could differ in the last bits (up to about 0.002 in a synthetic float stack). The sensor-pattern frames are summed in their fixed order, and the inventory's frames and the stack's measurements are kept in the frames' order. With one worker nothing changes (the sample library byte for byte). Several workers can still differ from one worker, as the frames are split into chunks by the worker count.

## 0.47.0

- **Optics and sky history across nights** (roadmap, *The whole suite*), new module `history`. One CSV for the library, `<library>\_processed\_calibration\optics_history.csv` (`path`, `processed_dir`), one row per session and light group: `night`, `start`, `end`, `tool`, `version`, `target`, `group`, `setup` (else `camera` and `focal_mm` name it: `setup_of`), `iso`, `exposure_s`, `frames`, the accepted lights' medians `fwhm_px`, `fwhm_arcsec` and `scale_arcsec_px` (the stack's or locate's measured scale, else gear.json's measured, else expected), `elongation`, `stars`, `sky`, and from the shared site file (`site.get`) the target's median `altitude_deg` (a comet's solved field centre from `locate.json`, else `skycat.find` on the target name), `moon_illumination`, `moon_altitude_deg`, `moon_separation_deg` (`sky_at`, with `sunmoon`; local frame times read in the site's zone, else the computer's), `site`, `run`, `updated`. `night_rows` (groups with at least 3 accepted lights), `read`, `write` (atomic; unknown columns kept), `upsert` (a re-run of a night replaces its row: key `tool`, `target`, `night`, `group`). `nights`: one entry per night (its light groups' star size, elongation, altitude and Moon weighted by frames; star count, sky and exposure from its largest group). `drift`: a setup's newest 2 nights against its earlier ones (at least 2): star size up 25 % (a warning: focus, collimation, spacing, or poor seeing) or down 20 % (info), elongation at least 1.3 and 0.15 above (a warning: tilt, collimation, tracking), half the stars at the same exposure (info: dew, haze, a brighter sky), else steady; a target 15° lower than before and a bright Moon are noted. Star size in arcseconds when every session has them, else pixels. `summary` per setup for AstroProc's chart. `night`: rows added, `optics_history.json` and `.md` in the run folder, the warnings and the rest in the log; never fails a run. The module's top level is standard library only (AstroProc loads it from the file).
- Tests: `test_history.py`. Nothing in any result changes.

## 0.46.0

- **The capture advisor: what to change next time, from your own frames**, new module `advisor`, for every processing tool and astroplan. Rule-based from the numbers the tools already measure; advice only, nothing in any result changes. `night_report` (deepskyproc after stacking, cometproc after locate), per light group: the **sub length** against the read noise, from each calibrated frame's noise (the stack's `noise_norm / k`, locate's `noise`) and the group's master bias (else dark) in `calibration.json` (`pixel_noise`, with the master's own noise, over the flat's typical level): the sky's noise variance against the read noise's, the share of noise read noise adds, and the sub length that lifts the sky to 10x the read noise's variance (`SWAMP`; under 3x is read-noise limited; over 30x sky-limited, shorter subs cost nothing), rounded to a usual length, capped so the sky stays under 15 % of full scale and at 8x at once, with what the same hours would gain (under 15 %: worth knowing, not a change); a note when the stars are already elongated (tracking); **dithering** from the registration (as `health`'s drift): not dithered, too little, or enough, with an amount (at least 10 px and 3 star widths, at most 30); **sampling** from the measured star size against the image scale (under 1.5 px, over 4 px), with the reducer or Barlow factor; **cometproc**: the longest sub before the comet's motion smears its coma (half a star width), which also caps the sub length. `capture_advice` (planetproc, solarproc, lunarproc): the **f-ratio** against the pixel size (`lucky_sampling`: 3-5x the pixel size in um; a 3.75 um camera f/11-f/19), the stack's blur against it (the seeing set the detail: a lower f-ratio would hold it), a whole disc a Barlow would no longer fit (a mosaic or close-ups instead), clipping, a dim disc (8-bit captures and camera raws: a 16-bit file's full scale isn't known), long single frames (over 20 ms), few frames, the frame rate, and the capture's length against the planet's rotation limit. `eclipse_advice` (eclipseproc): the partial phases' exposure (clipped or dim) and the totality bracket's span (under 8 stops, the longest under 1 s, the shortest clipped). `sampling` and `lucky_sampling` are shared with astroplan. `write` (capture_advice.json and .md), `log`, `night`, `capture`, `eclipse` (never fail a run).
- `lucky.disctool`: each capture's folder gains `capture_advice.md` / `.json` and `report.json` `capture_advice` (solarproc, lunarproc).
- Tests: `test_advisor.py`.

## 0.45.0

- **Satellite and plane trails: found, reported, masked before stacking**, new module `trails`. `detect`: straight streaks in a frame's half-resolution luminance: the smooth sky taken away, a light smoothing, stars (compact blobs above 5x the noise) taken out, a probabilistic Hough search for lines of at least `MIN_LENGTH` (0.08) of the frame's shorter side, collinear pieces joined; each line refitted from where its light lies across it, then checked along its whole run across the frame against the sky beside it: brighter on 75 % of its run and 8x what noise gives (a row of stars is not), and at least 10x longer than wide (a nebula's core or a bright star is not). Ends, angle, width, reach of its light and brightness; lines through `protect` circles left alone. `drop_fixed`: a streak at the same place in 2 more frames (1 below 5 frames), on the sky through each frame's transform or on the sensor, is a feature (a diffraction spike, a nebula's edge, a bad column). `mask` (each trail as wide as its light reaches plus 2 px, ends carried as far), `summary`, `message`, `thumb`, `contact_sheet` (`trails.jpg`, each trail drawn in red on its frame).
- `stack`: `measure` searches each frame (`trail_opts`); `stack_group` drops the fixed streaks and, with the new setting `stack.trails` = `mask` (default; `report`, `off`), leaves each frame's trail pixels out of that frame in both passes (`trail_rows`, shared with cometproc), so a stack below `stack.min_clip_frames` (no clipping) or several trails over the same sky can't leak into the result. Masked pixels don't count as saturated. `report.json` gains `trails` (per frame, counts, `masked_fraction`, the ones ignored as fixed), each frame's `trails`, `maps.npz` a `trails` map (the share of values masked) when there were some, `trails.jpg`, and the log one line ("1 of 11 frames carried satellite or plane trails; 0.25 % of pixel values masked before stacking; no frame discarded"); with `report` and too few frames to clip, a warning. New settings `stack.trail_sigma` (2.5) and `stack.trail_min_length` (0.08). `trail_options`, `trail_mode`, `_find_trails` for cometproc.
- A stack with no trails is unchanged to the bit (deepskyproc's synthetic nights compared with 0.44: every stack, map and finished picture without a trail identical).
- Tests: `test_trails.py`.

## 0.44.0

- **The session health report: the night (or capture) as a timeline**, new module `health`, for every processing tool. Rule-based from the numbers each frame already has; it only reports. `night_report`: a night's lights per light group from `manifest.csv` (the 'darks' that caught light left out): cloud or haze (the star count 40 % down with the sky 1.5x up, or the stars dimmed 30 %), fewer stars with the sky unchanged, trailing (elongation above the grading limit), soft stars (1.5x), the sky brightening (dawn, Moon, twilight), the optics cooling (star size falling 20 % or more over at least 10 minutes, then settling), focus drift (20 % up steadily over an hour or more) and gaps (5 minutes, and 5x the usual cadence); after registration (deepskyproc's `stacks\<group>\report.json` frames, cometproc's `locate.json`) also drift in one direction without dithering, frames that hardly moved, dithering, jumps and meridian flips, and the stars dimming. Events need 3 frames in a row after a running median, so one bad frame stays the inventory's reject. `capture_report` (a lucky-imaging FrameSet): cloud passing, frames where the target was lost, the seeing worsening for a while or changing steadily, drift across the frame and jumps, in m:ss. `eclipse_report`: cloud from the Sun's brightness per second of exposure in the filtered partial phases, and gaps of 20 minutes or more (no drift: the manifest's bright-region centre moves with the crescent). Findings in `calcheck`'s format plus `start`, `end`, `t_start`, `t_end`, `frames`; `write` puts them in `session_health.json` and `session_health.md`; `log`; `night` never fails a run.
- `lucky.disctool`: each capture's `report.json` gains `session_health` and its folder `session_health.md` / `.json` (solarproc, lunarproc).
- Tests: `test_health.py`. Nothing in any result changes.

## 0.43.0

- **The calibration check: dust and flats against the lights**, new module `calcheck`, for every tool that uses flats. One findings format (`kind`, `level` warning or info, `group`, `message`, `items`, the numbers behind it). `plan_check`: the chosen flat's age against the lights (a library flat over 30 days away is a warning), a flat that fits the lights' vignetting no better than none, and a flat that fits clearly better (5 % or more) than the one picked. `residual_check` / `stack_check`: dust shadows the flat doesn't cover and bright spots where the flat carries dust the lights no longer have, from the stack's fixed sensor pattern (1.2 % deep and 5x the local noise at least, a radius of at least 1/300 of the frame), named by where they are ("top-left"), with the flat, its age and a better-fitting flat, and `calibration_check.jpg`; bright extended objects in the stack, grown by the frames' drift, are left out (`bright_mask`: a registration error on a nebula's core looked like a shadow in the synthetic night). `flat_check`: a master flat's own dust spots (against a smooth model of its vignetting, a polynomial in logarithms) and its age, a warning when it is from another session and carries dust. `lucky.flats.check` for the video flats.
- `inventory`: `summary.json` gains `calibration_check` (`inventory.calibration_check`, shared with cometproc's inventory); a flat-age warning joins the warnings; the readable summary lists the information findings.
- `stack`: each stack's `report.json` and `stacks\summary.json` gain `calibration_check`; the check runs after stacking (the pattern read back from `pattern.npy`), so the stack's bright objects can be left out. `stack_group(..., night_out=)`.
- `lucky.disctool`: a capture's `report.json` `flat` gains `check`; a dusty flat from another session is a warning (solarproc, lunarproc).
- Tests: `test_calcheck.py`. Nothing in any result changes: the check only reports.

## 0.42.0

- **`skyimage` asks NASA's SkyView first; CDS's hips2fits is the backup.** hips2fits answered every request with a 404 "page unavailable" (from more than one network, November 2026), so each framing preview waited on two failing servers before SkyView. `get()` now tries the services in `order()`: SkyView, then hips2fits; hips2fits first only for a survey only it has, asked for by name (Pan-STARRS colour). `fallback=False` asks only the first. Either service's cached image is used. Tests: `test_skyimage.py`.
- **`horizons.DISC_QUANTITIES` adds 14 (sub-observer point) and 17 (north pole angle)**, for astroplan's drawn planets: the pole's position angle and, for Saturn, the rings' opening.

## 0.41.0

- **Warnings can carry their items**. `events.Reporter.warning(text, items=None)` and `lucky.events.Reporter.warning(...)`: the `message` event gains an optional `items` list of strings, and the readable output prints each item on its own `  - item` line under the warning. AstroProc shows them as sub-bullets. Without `items`, nothing changes. Tests: `test_events.py`.

## 0.40.0

- **`skyimage` falls back to NASA's SkyView when hips2fits gives no image**. CDS's hips2fits answered 404 (and its mirror timed out) from more than one network in November 2026, so the framing preview had no picture. Now `get()` asks SkyView (no key) for the same field: gnomonic, north up, east left, `Size` the image's side. Colour is merged here from single-band requests fetched at once: DSS2 red and blue plates with green made from both (as CDS's DSS2 colour) for fields up to 8°, Mellinger R, G and B for wider ones (DSS2 is too slow there: about 36 s a band at 8°). Each channel is balanced on its own sky. A reply that isn't the requested size (SkyView's "no data" picture) is refused. Cached beside the hips2fits images under its own key and found again offline; `SkyImage.service` names who cut it out, and the credit leaves out CDS. `get(..., fallback=False)` keeps the old behaviour. Tests: `test_skyimage.py`.

## 0.39.2

- **Sky images download on a Windows Python that can't verify CDS's certificate**. `skyimage` failed with `CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate` and the framing chart had no image. On a certificate error only, the same request is retried with the operating system's verifier (`truststore`, which fetches a missing intermediate certificate as a browser does) and then with `certifi`'s bundle; verification is never switched off. If none works, `skyimage.CertificateProblem` says what to do (run setup again, or set `SSL_CERT_FILE`). The "not downloaded" note gives each server's reason without urllib's wrapper text. Tests: `test_skyimage.py`.

## 0.39.1

- **When the image scale can't choose among a camera's setups, the run no longer stops**. With two or more telescope setups and none locked, the measured scale chooses. Before, two setups that fit about equally, or a scale that couldn't be measured (no plate solve, a disc too small or too little of the limb in frame), held the run. Now:
  - two that fit about equally: `gear.pick_by_scale` takes the nearest (the first listed when the scales are equal); `ScalePick.ok` is true, `ScalePick.tied` says it was a tie, and the log line ("taken on a tie") and `scale_pick` (`tied`) say so;
  - no measurement: `gearframes.pending_message` and `lucky.gearcheck.pending` take the first of the camera's setups in the Gear tab's order (`how` = `gear.BY_FIRST_LISTED`, `scale_pick.first_listed`, a note saying why) and return `None`, no longer a pause message (new `gear.first_listed`);
  - unchanged: none within 35 % still holds the run, and a locked setup, a folder, a lens match or a setup named for the run is never overruled by the scale (a mismatch with it still pauses).
  Applies to deepskyproc, cometproc and eclipseproc (`gearframes`) and planetproc, solarproc and lunarproc (`lucky.gearcheck`). Tests: `test_gear_by_scale.py`.

## 0.39.0

- `site.fill(..., name=)` and `site.by_name`: a saved site picked for one run (the tools' `--site-name`) wins over the lock and over a site already in the settings; an unknown name raises `ValueError` listing the saved ones. `discargs` (solarproc, lunarproc) gains `--site-name`.

## 0.38.0

- `astrocore.site` holds several named sites: `load_all`, `save_all`, `choose` (the locked site, else the saved site nearest a position within `MATCH_KM`, else the first), `default_site`, `distance_km`. The file is version 2 (`sites` and `locked`); a one-site version 1 file still loads. `load`, `get`, `fill` and `save` work as before on one site: the locked one, else the first.

## 0.37.0

- `settings.apply_sets`: the tools' `--set SECTION.KEY=VALUE` parsing, which all seven repeated.
- New `lucky.discargs`: the Sun and Moon tools' argument parser, settings from the arguments and `main`, which solarproc and lunarproc repeated (standard library only). Each tool keeps its `info` and its finishing options; help texts unchanged.

## 0.36.0

- `astrocore.require(tool, minimum)`: the one astrocore version check every tool makes, with one message saying what to do. New `tests/test_bootstrap.py` keeps every tool's `_find_astrocore` identical.

## 0.35.2

- `lucky.events` is solarproc's and lunarproc's event module too: `clean` writes dates and times as ISO 8601 (as their copies did) and `Reporter.info` takes any text. planetproc's events and records unchanged.

## 0.35.1

- Unused code removed: `choose.unknown_ids`, `finish.block_median`, `finish._reference_raw`, `lucky.gearcheck.resolve_setup`, `starcolour.eye_star_colours` (nothing called them). Results unchanged.

## 0.35.0

- **The camera's "default" setup is now "locked".** Leave a camera's setups unlocked and the tools match every capture themselves (folder, lens focal length, the camera's only telescope setup, else the image scale); lock one to force it for that camera. Same behaviour as before, new name. The gear file's setup key is `locked` (was `default`): `gear.load` and `gear.save` turn an
  old `"default": true` into `"locked": true`, so existing files keep working and are rewritten on
  the next save. `Setup.default` is now `Setup.locked`; `match()` reports `how` = `gear.LOCKED`
  (`"camera locked"`, was `"camera default"`; records written earlier keep the old text); a camera
  with two locked setups is a validation error as two defaults were. `lucky.gearcheck.default_hint`
  is now `locked_hint` and tells the user to unlock the setup. Tests: `test_gear.py`.

## 0.34.0

- **A ticked default is never overruled by the image scale** (item 4, now for the
  lucky-imaging tools too). `lucky.gearcheck` no longer replaces a camera's default setup with
  another of its setups that fits the measured disc better (the pick among a default's
  "alternatives", from planetproc 0.9.2). This is how the frame tools already worked. The
  setup stands, a disc that doesn't fit it is a mismatch, and the message (`default_hint`) says to
  choose a setup for the run or untick the default so the scale chooses. Applies to planetproc,
  solarproc and lunarproc. Removed: `BY_SCALE_FROM`, `_pick_by_scale`, the `alternatives` and
  `matched_first` record keys. Test: `test_gear_by_scale.py`.

## 0.33.0

- **The image scale chooses among a camera's telescope setups**. A camera with two or more
  telescope setups and none ticked as its default (a Mak with and without a reducer) used to match
  nothing, and every tool paused. `gear.match` now returns a `Match` with no setup yet, `how`
  `gear.BY_SCALE` ("camera, setup chosen by the image scale") and the camera's telescope setups as
  `candidates` (`Match.by_scale`). A folder assignment, a lens focal length and a ticked default
  still win; the scale only decides when they don't.
- **`gear.pick_by_scale(candidates, measured)`**: the nearest setup on a log scale, used when it is
  within `PICK_TOLERANCE` (35 %) **and** nearer than the next by `PICK_MARGIN` (10 %); otherwise
  nothing is chosen and `ScalePick.why` says why (two fit about equally, none fits, no scales).
  `pick_record` (what `gear.json` keeps as `"scale_pick"`: chosen, the measured scale, the runner-up,
  every candidate's scale), `chosen_text` and `unsettled_text` (the log line and the pause
  message, each saying how to settle it for good: a folder or a default in the Gear tab).
- **`gearframes`** (deepskyproc, cometproc, eclipseproc): `match_frames` returns a fourth value, the
  candidates (`[]` when a setup matched). `pending_fields`, `is_pending`, `scale_hint` (the
  candidates' middle scale, for a plate solve), `settle` and `pending_message`. `scale_check`
  settles a pending entry first; a chosen setup within 35 % of its nominal scale isn't a mismatch
  (as planetproc's). Records of runs with a setup are unchanged.
- **`lucky.gearcheck`** (planetproc, solarproc, lunarproc): `check_capture` keeps a candidate
  capture (`"candidates"`, no mismatch at the header check); `disc_check` lets the disc choose
  (`settle_by_scale`), or returns the pause message when it can't or the disc couldn't be measured
  (`pending`). The pick among a default's alternatives (planetproc 0.8) is unchanged, now on
  `pick_by_scale`. `status`/`summary` say a setup is still to be chosen.
- Test: `test_gear_by_scale.py` (one camera, Mak and Mak + reducer: each scale chooses its setup,
  binned too; a scale between them or far from both pauses; a default, a folder or a setup named
  for the run is not overruled).

## 0.32.0

- **`astrocore.skyimage`: colour sky images for framing**. A square, north-up, east-left
  gnomonic image around a position from CDS's hips2fits service (no key; its two servers tried in
  turn): Pan-STARRS DR1 colour for small fields north of −30°, DSS2 colour for most, Mellinger's
  panorama for wide fields (`choose`). Fields are rounded up a ladder of 2^(1/4) steps so near-equal
  fields share one download; images are cached with their request and credit; offline only the
  cache is used. A page instead of an image is refused. `tangent` / `untangent` convert between
  RA/Dec and the tangent plane. Test: `test_skyimage.py` (a stand-in server).

## 0.31.0

- **`astrocore.gearframes`: one gear check for the frame tools**. deepskyproc's, cometproc's
  and eclipseproc's `gearcheck.py` did the same steps; they are here once (load the gear file, the
  setup named for the run, matching the frames, what disagrees with their EXIF, a zoom set to the
  frames' median, the setup record, the no-setup fallback, the image-scale check, the drift of the
  focal length, `gear.json`). Each tool keeps how it measures its scale. The lucky-imaging tools'
  per-capture check stays `lucky.gearcheck`. Test: `test_gearframes.py`.

## 0.30.0

- **`lucky.captures` for planetproc too**: `video_record` also gives `fps` and `colour_space`,
  and a phone or camera video's camera from a still of the same name beside it; `exif_meta` is public
  (the old `_exif_meta` name stays). planetproc's scan and calibration now use `captures` and `calib`.

## 0.29.0

- **`lucky.events`: the lucky-imaging tools' event reporting**, planetproc's `events.py` made
  general (a `Reporter` per tool, `quiet` for worker processes, strict JSON, atomic `write_json`).
  `lucky.runs` uses it, and `plan_run_folder` accepts "new" as the old name of "skip_done".

## 0.28.0

- **One camera table: `astrocore.cameras` is gone**. Its pixel-pitch and sensor-size table
  duplicated the gear database (`data/gear_db.json`), which is now the only camera list; no tool read
  the old table's sizes any more. `workers_for` (the rough worker count for steps not yet measured)
  moved to `astrocore.resources`; `available_memory_gb` and `image_scale` went, as nothing used them
  (`resources.available_ram` and the gear file's image scale do the same). `deepskyproc.cameras` is no
  longer an alias.

## 0.27.0

- **`astrocore.site`: the shared site file**. One observing site for every tool,
  `astro_site.json` in the tools folder (or `ASTRO_SITE`), next to the gear file; not in the
  repository (`.gitignore`), with `astro_site.example.json` beside it. `load`, `save` (atomic),
  `validate` (latitude and longitude together and in range, a height on Earth), `get` (None with no
  file or no position; a broken file raises, naming it), `fill` (a tool's settings section, whatever
  its keys are called, filled only when it has no site of its own; its own time zone kept) and
  `describe`. Standard library only, so AstroProc loads it from the file, as it does `gear.py`.

## 0.26.3

- **`lucky.captures.scan` skips every folder whose name starts with `_`** (`_processed`, `_tools`,
  `_reference`, `_plans`...), whatever `skip_dirs` says. Since 0.24 a folder of still images is
  grouped into a burst capture, so the Hubble OPAL maps in `<library>/_reference/opal/` were read as
  captures. Applies to solarproc, lunarproc and cometproc's scans too. Test: `test_scan_underscore_dirs.py`.

## 0.26.2

Fix: a placeholder focal length with no lens. Nothing else changes.

- **A placeholder focal length with no lens is not a lens**: a camera with a telescope on a
  T-ring still writes a FocalLength (a Canon EOS DSLR writes 50), with an empty `LensModel` and an
  all-zero `LensSpecification`. `read_exif` read it as a 50 mm lens, so eclipse frames through a
  telescope (a Moon about 1000 px across, where 50 mm gives 56 px) matched no gear setup and the gear check
  paused. `focal_mm` is now left out when the file has a LensModel or LensSpecification tag and
  both are empty (`frames.lens_reported`), in both readers (exifread and astrocore's own); a file
  with neither tag (older bodies, phones) keeps its FocalLength, as nothing says it has no lens.
  A named lens or a non-zero specification is unchanged. Every tool reads focal length through
  here, so eclipseproc, deepskyproc and cometproc get it at once.

## 0.26.1

Fix: float16 overflow in the sensor-pattern step. Nothing else changes.

- **`stack.measure_pattern`:** the step keeps each frame and its residual as float16 to save
  memory, but calibrated values go past float16's largest value (65504) in the brightest pixels (a
  star divided by a vignetted flat, as with a Trapezium-bright frame at ISO 3200). A plain cast
  turned them into `inf`, then NaN, which fed into the sky and the median (the "overflow encountered
  in cast", "invalid value encountered in subtract" and "All-NaN slice" warnings, 27 per run). Now
  `stack.to_f16` finds the values that don't fit (beyond ±`F16_LIMIT`, 60000, or not finite); in
  `pattern_frame` those pixels are left out of the frame's usable-pixel mask (a star, not the
  sensor), and in the residuals they are NaN, which `fixed_pattern` already skips. `pattern.npy` is
  clipped to the same range before it is saved. `fixed_pattern` no longer warns about pixels that are
  unusable in every frame (they stay 0).
- Tests: `tests/test_pattern_float16.py` (values above 65504 in `to_f16`, `pattern_frame` with and
  without the flat's mask, and a whole `measure_pattern` run on frames with stars far beyond float16:
  the warm pixel is found, no warnings, no holes or spikes around the stars).

## 0.26.0

The Moon (with lunarproc 0.1): solarproc's pipeline made general so both Sun and Moon tools run
on one copy, and what lunarproc needs that others can use (colour, LRGB, the Moon's orientation).
Nothing existing changes its results: solarproc's synthetic check gives the same 42 outputs byte for
byte (every picture, stack, report and session file), and the whole astrocore suite passes.

- **`lucky.disctool`:** solarproc 0.1's `pipeline.py` made general: a tool describes itself with a
  `DiscTool` (its name and version, the body, its results folder, its settings helpers and its finish)
  and runs the scan (catalogue, eclipses, mosaics and, when the tool asks for them, colour sets) and
  process stages (calibrate, extract, the gear check from the disc, stack, mirroring; mosaics and
  colour sets after their members) here. Pieces of a finish both tools use: `write_linear`,
  `light_path`, `rotation` (with the body's axis, the drift's own-motion offset and a fallback for
  north), `north`. A mosaic now takes its gear from the first panel whose disc was measured (one with
  no lit limb can't pick the setup); with the Sun's panels that is the first one, as before.
- **`lucky.disccli`:** solarproc 0.1's commands made general (`list`, `scan`/`process`/`run` with
  the review and gear pauses, `file`, `--only` selecting mosaics and colour sets with their members).
  Each tool keeps its own parser, `info` and settings.
- **`lucky.lrgb`:** colour from a mono camera. `channel_of` (a filter's name as R, G, B, L or IR),
  `colour_sets` and `set_id` (R, G and B captures, with L or IR, one after another with the same camera
  and size), `register` (turned and shifted onto the luminance or green as mosaics' panels are, then
  `local_flow`: what is left taken out by a smoothed optical flow; synthetic: 0.3-0.6 px left to
  under 0.1 px), `balance` and `combine` (RGB balanced on the target; with L, its detail and RGB's
  colour from RGB smoothed 1.5 px).
- **`lucky.colour`:** a colour stack's colour: `align_channels` (red and blue onto green),
  `white_balance`, `chroma_ratios`, `smooth_chroma`, `saturate`, `colour_noise`, and `mineral` (all of
  them in turn: the "mineral Moon").
- **`lucky.sharpen.sharpen_disc`:** solarproc's sharpening made general (the edge to measure on,
  a part left out, `where`: only the edge inside a region, for the Moon's lit limb);
  `estimate_psf_sigma(where=)`. **`lucky.orient.rotate_crop`:** solarproc's turn and crop.
- **`lucky.orient`:** `drift_offset_deg` (how far a body's own motion turns its drift from due
  west: about a degree for the Moon) and `north_from_bright_limb` (north from where the Moon's lit
  side lies against the bright limb's position angle; within 3 deg on synthetic Moons).
- **`lucky.lightpath`:** `guess(body="moon")` names deep red "red" and violet "blue" (a red or
  IR-pass, or a blue filter); `choose` notes a white-light setup against a red or blue picture.
- **`lucky.captures`:** a video's filter from its settings file (`Filter=`, FireCapture's and
  SharpCap's) or a colour filter in its name (`filter_from_name`: `Moon_221015_R`, `jup_IR685`);
  `sources.settings_summary` reads `filter`.
- **`disks.lit_share`:** the lit share of a whole disc (a low threshold, so the dim ground near the
  terminator counts: within 0.01 of the ephemeris on synthetic Moons, where fit_limb's lit_fraction
  reads 0.6 for 0.76).
- **`lucky.synthetic.moon`:** a synthetic Moon at any phase: maria and highlands, craters whose
  shading grows towards the terminator (Lommel-Seeliger), optionally coloured; `capture` takes a BGR
  truth (colour, or a Bayer mosaic of it).
- `tests/test_lucky_moon.py` (28 tests).

## 0.25.0

What solarproc needs, and lunarproc after it: the "still for the tools" parts of the Sun and
Moon groundwork. All new code; nothing existing changes its results (planetproc's synthetic check
and tests, and the whole astrocore suite, pass as before).

- **`lucky.captures`:** finding and grouping the lucky-imaging tools' captures under folders a
  target names (`scan`): videos (a SER preferred over an AVI or MP4 of the same name, SharpCap's and
  FireCapture's settings read), bursts of JPEG/TIFF/PNG, camera raw or FITS files (same size,
  exposure, filter and frame type, within `burst_gap_s`; singles optional), FITS cubes; calibration
  by a folder name on the path, SharpCap's FrameType or IMAGETYP (`cal_type` dark, bias, flat,
  darkflat), for `calib.find_dark` and `flats.match`; each capture probed for a whole disc or a
  close-up (`frame_kind`). `mosaic_groups` and `mosaic_id`: close-ups one after another with the
  same camera, size and filter. The catalogue files (`save_catalog`, `load_catalog`: catalog.json,
  and catalog.csv whose `process = no` later scans keep).
- **`lucky.calib`:** `find_dark` (camera, size, depth, gain, nearest exposure, else a bias; raw data
  only: SER, raw AVI, camera raw, FITS), `build_master` (a calibration capture's sigma-clipped mean,
  cached as .npy), `hot_pixel_map` and `median_of_frames` (planetproc's, made general), `build_flat`
  (flats.match's choice, less its flat-dark or bias, cached): the video flats of 0.21, now read.
- **`lucky.stack.extract_disc`:** Stage A for a whole disc of the Sun or the Moon at any phase: its
  radius and its centre's offset from the lit part's centroid measured on frames spread through the
  capture (`disks.fit_limb`), then the disc followed frame by frame, a square crop kept with its
  Bayer phase, frames graded on the texture inside the limb; `mask_fn` blanks part of each crop (the
  Moon in an eclipse). **`FrameSet.disc_radius`:** such a disc is centred on its limb and its
  alignment points kept inside it (a planet's threshold mask finds nothing on a disc that fills the
  crop); `None` (planetproc's planets) changes nothing.
- **`lucky.gearcheck`:** planetproc's header check made general (`check_capture`: the setup, a wheel
  filter picked by the capture's FILTER, what disagrees), and `disc_check`: the Sun's or the Moon's
  measured radius against the ephemeris and the setup's image scale (10 %; the implied focal length;
  among the camera's setups the one the scale fits).
- **`lucky.orient`:** `drift_direction` (the disc's drift, fitted in time), `north_from_drift`,
  `north_from_camera`, `body_rotation` (the Sun's P or the Moon's axis), `rotate` (canvas grown).
- **`lucky.lightpath`:** `guess` (deep red is H-alpha, violet Ca-K, near neutral white light; mono
  can't tell) and `choose` (the setup's filter first; a disagreement reported).
- **`lucky.runs`:** capture run folders and session.json (planetproc's `runs.py` made general).
- **`lucky.synthetic`:** synthetic Sun captures (limb darkening, granulation, spots, faculae; seeing,
  warp, jitter, drift, noise; mono, colour or Bayer) for tests and checks.
- **`sunmoon.eclipse_at`:** the solar eclipse a time falls in (with a site: first to last contact
  there; without: within 3.5 h of greatest eclipse anywhere), or the lunar one (P1 to P4).
- **`disks.moon_mask`** and **`circle_mask`:** where the Moon covers the Sun; **`limb_darkening(mask=)`**
  leaves pixels out of the fit.
- `tests/test_lucky_sun.py` (13 tests).

## 0.24.0

More inputs for the lucky-imaging tools, groundwork for solarproc and lunarproc. The frame
sources move out of planetproc into `astrocore.lucky.sources`, and camera raw files and FITS join them.

- **Moved from planetproc 0.9.12, unchanged:** `SerSource`, `RawAviSource`, `VideoSource` (phone, DSLR
  and mirrorless movies), `ImageSequenceSource` (JPEG/TIFF/PNG), `open_source`, and the helpers
  `filename_time`, `mp4_creation_time`, `read_sharpcap_settings`, `settings_summary`, `parse_iso_utc`,
  `write_ser`, `imwrite`. Same interface as before (`n_frames`, `width`, `height`, `bayer`, `channels`,
  `max_value`, `timestamps()`, `iter_frames()`, `close()`). One change: `parse_iso_utc` now pads or
  cuts a time's fraction of a second to six digits first, as Python 3.10 reads only three or six.
- **`RawSource`:** camera raw files (CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF), one or a burst, read
  through `frames.read_mosaic` (so a reader registered there works too). Frames are the Bayer mosaic
  as 16-bit integers with each colour's black level taken off, so 0 is black and `max_value` is the
  white level less the black; X-Trans comes out binned to an RGGB mosaic, as everywhere in astrocore.
  Times are the EXIF times (the camera's clock, read in this computer's zone) or else the filename's.
  Frames of another size are skipped.
- **`FitsSource`:** FITS from astro cameras, one file, a folder's files or a multi-frame cube. Mono
  frames stay mono (the `FILTER` header is kept: solar and narrowband cameras are mostly mono); a Bayer
  pattern comes from `BAYERPAT` with `XBAYROFF`/`YBAYROFF`, and `ROWORDER` BOTTOM-UP is read as flipped;
  three planes are colour (returned as BGR like every colour source). Integer data keep their values
  (BZERO 32768 gives 0..65535), 8-bit stays 8-bit, floating-point data are rounded and clipped to
  0..65535. Times are `DATE-OBS` (UTC); a cube's frames are spread from `DATE-OBS` to `DATE-END`, and
  have none without it. Cubes are read frame by frame, never whole.
- **`open_source`** chooses by extension: a list of files of one kind is a sequence (images, raw files
  or FITS files), a list of one video is that video, a list of mixed kinds is refused with a message.
  `.fit` and `.fits` files used to be sent to OpenCV, which cannot read them; they now open here.
- **`describe(src)`:** what a source knows about its capture (kind, size, Bayer pattern, start time and,
  for raw and FITS, camera, exposure, gain or ISO, filter, frame type, focal length), for the gear
  match and the report. `local_time_to_unix` turns an EXIF time into UNIX seconds.
- `STILL_EXTS`, `FITS_EXTS`, `RAW_EXTS` name the three families; `IMAGE_EXTS` keeps its planetproc 0.9
  meaning (stills and `.fit`/`.fits`).
- `tests/test_lucky_sources.py` (13 tests); the whole astrocore suite passes (185).

## 0.23.0

Filters, a filter wheel and an ADC in the shared gear file, for solarproc and lunarproc. The
file side only: AstroGUI's Gear tab does not edit them yet, and no tool uses them yet. The file
version stays 1: files without `filters` load as before, and an older astrocore reading a newer file
keeps the part it does not know.

- **`filters`**, a part of the gear file beside cameras, optics, accessories and mounts. A filter has
  a `kind` (`white-light`, `continuum`, `h-alpha`, `ca-k`, `nd`, `polarizer`, `ir-pass`, `uv-pass`,
  `uv-ir-cut`, `colour`, `narrowband`, `light-pollution`, `other`), an optional `medium` (film,
  glass, herschel wedge, etalon, interference), a `band` (L, R, G, B), a centre and bandwidth in nm
  or a `range_nm` (`[shortest, null]` = everything above), an optical density `od` or a
  `transmission`, `position` (front of the aperture or rear), `fits` names to match a FILTER header,
  and `mirrors` (a Herschel wedge used as a diagonal).
- **Setups** list the filters always in the light path (`filters`) and the ones on a filter wheel
  (`wheel`, one chosen per capture). `Setup` works out `light` (`h-alpha`, `ca-k`, `white-light`,
  `narrowband`, `ir-pass`, `uv-pass`, `colour` or None), `solar_filter`, `continuum`, `band`,
  `transmission` (od or transmission of every filter that gives one, multiplied), `bandpass_nm` (the
  overlap of the filters' bands) and `adc`. `with_wheel_filter(text)` returns a copy of the setup with
  the wheel filter that a frame's FILTER header names (name, `fits` name or colour band, case and
  punctuation ignored; one match only). `describe()` and `to_dict()` (so each night's `gear.json`)
  carry the filters, `light`, `solar_filter`, `adc` and `transmission`.
- **Accessory kinds** `adc`, `filter_wheel` and `extension` join reducer, barlow, teleconverter,
  flattener, corrector and diagonal.
- **Helpers**: `check_filter`, `filter_od`, `filter_transmission`, `filter_centre_nm` (the line a
  `h-alpha` or `ca-k` filter names when it gives no centre), `filter_band_nm`, `filter_matches`.
- **Validation** of filters (kind, medium, band, centre, bandwidth, od, transmission, range, and od
  and transmission that disagree), of the filters named in a setup, and of a filter both fixed and
  on the wheel.
- **The built-in list** has a `filters` section: Baader AstroSolar film OD 5.0 and 3.8, Baader Solar
  Continuum (1.25" and 2"), a Lunt Herschel wedge, DayStar Quark (Chromosphere), Antlia Ca-K 3 nm,
  Baader UV/IR-cut and CMOS R, G, B, Baader IR-pass 685 nm, Baader Moon & Skyglow, Optolong L-Pro,
  a Baader ND 0.9 and polariser, and a ZWO ADC among the accessories, each with the page its numbers
  came from.
- `tests/test_gear_filters.py` (10 tests); the whole astrocore suite passes (172).

## 0.22.0

Mosaics, for solarproc and lunarproc (and deep-sky mosaics later): `astrocore.mosaic`, a module
of its own (deep-sky panels aren't lucky imaging). Nothing else changes.

- **`find_pairs`**: every pair of panels registered with no hints needed.
  - A coarse search (the longest side at 512 px): the panels' detail band-passed, bright features
    squeezed (asinh beyond 6 spreads, so one bright star or the limb doesn't outweigh the rest), and
    a zero-padded correlation with no window, because the overlap is at the panels' edges, where a
    window would take it away. The best 8 peaks are checked by their normalised correlation on the
    overlap.
  - Refined at full resolution, shift and rotation, by Gauss-Newton on the overlap.
  - A pair counts above `MIN_OVERLAP` (3 % of the smaller panel) and `MIN_NCC` (0.3).
  - Optional rough positions (`hints`, `hint_tol`): each pair is searched only near where they put
    it. Needed for repetitive texture: on a synthetic grating every pair lands periods off without
    them, and within 0.35 px with hints 8 px off.
- **`solve_poses`**: every panel's angle, then its place, from all pairs at once (weighted least
  squares, the first panel of the largest joined group fixed). Each pair's misfit is kept; a pair
  that disagrees (above 1.5 px and three times the median) is dropped while the group stays joined.
  A panel joined to no other is left out, with the reason.
- **`match_brightness`**: a gain and an offset per panel and colour (`gain_offset`), plus a gradient
  (`gradient`), or nothing (`none`), fitted on every overlap at once, one panel kept as it is.
  Three robust passes; samples above `saturation` left out; a light pull towards "unchanged"
  settles what the overlaps can't.
- **`blend`**: `multiband` (default: each pixel's own panel at the fine scales, a Laplacian pyramid
  blending the coarse ones widely, panels filled past their edges by push-pull so no black is
  pulled in) or `feather` (weights rising with the distance to each panel's edge). Both use each
  panel's weight map.
- **`seam_report`**: each overlap's brightness step (share of the mosaic's range) before and after
  matching, flagged above `SEAM_WARN` (1 %).
- **`check_disc`** and **`expected_radius_px`**: `disks.fit_limb` on the result against the radius
  `sunmoon` and the image scale give, and how much of the disc is covered.
- **`assemble`** runs them all and returns a `Mosaic`: the image (0 where not covered), the
  covered mask, how many panels cover each pixel, each panel's pose, and a plain-JSON report.
- Synthetic results (`tests/test_mosaic.py`), panels with their own small rotation (up to 0.6
  deg), sub-pixel shifts, gain, offset, gradient and noise:
  - a cratered Moon in 3x3 panels of 200 px: each panel within 0.25 px of the truth (0.08 px with
    1000-px panels), seams from up to 18 % of the range to 0.05 %, the disc's radius within 0.07 %,
    the result against the truth 0.004 rms (noise 0.003) against 0.031 without matching;
  - a close-up of surface texture with no limb, a sparse star field, shifts only, colour panels
    with weight maps, masks, a panel that overlaps nothing, a disagreeing pair, hints;
  - 9 panels of 1000x1000 px in about 8 s.
- **Left for the tools**: deciding which captures are the panels of one mosaic (a folder, a
  capture name, the planner's grid), and the image scale from the gear for the disc check.

## 0.21.0

Flats for video, for solarproc and lunarproc (and planetproc when it wants them). With no flat,
nothing changes: a FrameSet without one is prepared exactly as before (planetproc's synthetic
check passes).

- **`lucky.flats`**:
  - `combine_frames`: a calibration video's sigma-clipped mean (two passes).
  - `master_flat`: the flat less its flat-dark (else a bias, else the black level), each Bayer
    colour scaled to 1 at its 95th percentile, **the two greens sharing one scale** (astrocore's
    `calibrate.flat_normaliser`), a colour video's frames per colour. The field beyond a filter's
    or a reducer's image circle (below 5 % of the scale) is left as it is. It reports the offset
    used, the unusable share, the vignette's depth, and the greens' ratio as the flat saw it.
  - `match`: the flat for a capture from the tools' catalog records (camera, frame size, bit
    depth), its session first (within 12 hours, else the same date), another session only within
    `max_days` (0 by default) and with a note; the flat-dark at the flat's gain and exposure (a dark
    flat, then a dark), else a bias, else the black level, with a note.
  - `attach`: gives a FrameSet (or a Pool's members) its flat, and the pedestal to take off first
    when the frames have no dark.
- **`FrameSet.flat` and `pedestal`**: `stack.prepare` divides each frame by its crop of the flat
  after the dark; kept by `save_frameset` and `load_frameset`. Debayered as the frames without a
  flat are (a flat of ones changes nothing), 8-bit frames in 16 bits so the division's fractions
  aren't lost.
- **Why one scale for both greens**: a synthetic sensor whose second green reads 2 % brighter,
  with a ringed, off-centre vignette and dust: after its flat, G2/G1 = 1.000 (one scale) against
  1.020 (one each). One each helps only when the flat's green difference isn't the lights' (it
  comes from the light's colour, not the sensor's gain). eclipseproc keeps its own for now.
- Tests (`tests/test_lucky_flats.py`): vignetting, dust and rings taken out of a uniform light
  (10 % spread to 0.3 % in each colour), the greens' difference corrected and not with a scale
  each, debayered frames, the flat-dark's part, the field beyond a filter, a close-up stacked with
  and without its flat (error 0.006 against 0.029), saving and loading, and the matching rules.

## 0.20.0

Discs beyond eclipses, for solarproc and lunarproc: one disc's limb, the Sun or the Moon at
any phase, whole, an arc, or larger than the frame, and the Sun's limb darkening. The eclipse fits
are unchanged (`fit_discs` and `limb_circle`'s defaults give the same answers as before), so
eclipseproc's results don't move.

- **`disks.fit_limb`**: one disc with no eclipsing Moon.
  - The sky and the disc's levels come from the frame's darkest and brightest parts. The eclipse
    fit takes the sky from the frame's border, which a disc larger than the frame fills ("no lit
    disc found").
  - The radius may be up to three times the frame, and the centre off it.
  - The circle is found with the whole lit region inside it, then made precise by `limb_circle`
    with new options: only the directions whose limb is lit (not the terminator's dim side, nor
    `LIMB_GUARD` directions beside them: the cusps) and in the frame, at least
    `LIMB_WEDGES_ON_ARC` of them over the arc, and the disc's level taken just inside the limb.
  - Returns the centre, radius, the limb's span, whether the whole disc is in the frame, and the
    lit fraction.
  - On synthetic frames:
    - Suns (whole, an arc with the centre off the frame, larger than the frame) within 0.3 %.
    - Moons (full to a crescent, Lommel-Seeliger lit, brightest at the limb) within 0.5 %.
    - The eclipse fit, on the same crescent, reads 1.5 % large and calls the terminator an
      eclipsing Moon.
- **`limb_circle(in_frame=, lit_share=, guard=, at_edge=)`**: the options above, off by default.
- **`disks.limb_darkening`**: the quadratic law I(mu) = I0 (1 - a (1 - mu) - b (1 - mu)^2) fitted
  to the disc's ring medians (sunspots don't move it), from a whole disc or an arc: a and b within
  0.02 on synthetic Suns. **`disks.flatten_limb`** divides it out (the sky left as it is): flat
  within 0.6 %.
- Tests: new `tests/test_disks.py`.

## 0.19.0

Alignment on surface detail, for solarproc and lunarproc: close-ups of the Sun or Moon with no
whole disc in them. Nothing changes for a disc: planetproc's stacks byte for byte as before (mono,
Bayer, the split alignment, drizzle).

- **`lucky.align`**: `highpass(img, sigma)`, and `Registrar(highpass=)` / `register(highpass=)`,
  which correlate the images with their scales above sigma removed. On a close-up under a ringed,
  off-centre vignette they lock onto the texture to a tenth of a pixel. (The partial whitening alone
  already keeps a plain correlation off the vignette, 0.07 against 0.05 px; where the high-pass
  matters is in choosing the alignment points.)
- **Surface mode in `lucky.stack`** (`FrameSet.surface`, kept by `save_frameset`; a `Pool` won't mix
  close-ups and discs): the frames registered on their high-passed texture
  (`SURFACE_HIGHPASS_PX`), the reference not centred on a disc, the brightness check alone in the
  sanity checks (a close-up has no disc size, and its texture moves), alignment points on by default
  over the frame (a border aside, `SURFACE_BORDER`), sized by the crop (`SURFACE_AP_DIV`), wherever
  the high-passed texture has at least `SURFACE_AP_CONTRAST` of the median patch's (a close-up has
  no sky to measure noise on). The report says `surface` and `uncovered_border_px`, how far in
  from the edge the seeing kept some frames' content out.
- **`lucky.stack.extract_surface`**: Stage A for a close-up, with nothing to find: every frame's
  central square (or a given size) with its Bayer phase, graded by `surface_quality` (the high-passed
  texture's gradient energy over the level squared).
- **`lucky.imgutil.frame_kind`**: "disc" when the whole target is in the frame (its border is sky
  nearly all the way round), else "surface" (all surface, an arc of the limb, a terminator).
- Tests: synthetic close-ups (band-limited texture with dark spots, a ringed vignette fixed to the
  sensor, whole-frame jitter, a seeing warp that changes frame to frame, varying blur and noise):
  the stack 0.4-0.6x its best frame's error, the alignment points 0.75-0.90x whole-frame alignment's
  over six seeds; Bayer close-ups through the debayered and split paths.
- Known limit: crops are square (the frame's central square), as the stacker's are.

## 0.18.0

The rest of planetproc's lucky-imaging core: its sharpening and restoration (planetproc 0.9.12 uses
them), results unchanged (both of its finishes compared byte for byte on synthetic and real stacks).

- **`lucky.sharpen`** (from planetproc's `post`): the blur measured across the limb
  (`estimate_psf_sigma`), the target's region and the signed distance to its limb, the radial
  filter, the sharpening transfer and its signal-to-noise weights, and the limb hold.
- **`lucky.restore`** (from planetproc's `faithful`): the diffraction limit, signal-to-noise per
  scale, the blur from the stack's own spectrum, the scattered-light halo, the disc's spectrum, the
  supported cut-off and the target response, the Wiener transfer and its local weights, dispersion
  smear and the resolution report.
- **`lucky.align.rgb_shift`**: the offset of one colour channel against another (dispersion),
  checked against the channels' centroids.

## 0.17.0

Groundwork for solarproc and lunarproc: planetproc's stacker moved here (planetproc 0.9.11 uses it),
its results unchanged (every output of eleven stacking paths compared byte for byte).

- **`lucky`, the lucky-imaging core.** `lucky.align`: sub-pixel registration (`Registrar`,
  `translate`, `register`). `lucky.imgutil`: debayering, luminance, robust noise, gradient energy,
  the target mask (`disc_mask`) and hot-pixel repair. `lucky.stack`: `FrameSet` and `Pool`
  (several captures as one, saved and loaded with `save_frameset`/`load_frameset`), `prepare`
  (dark and hot pixels), the sensor's fixed pattern (`fixed_pattern`, `fpn_frame`), the keep share
  (`keep_share`, `grade_spread`), and `stack`: frame grading and preselection, the reference,
  alignment points with their warp field, the split alignment, Bayer drizzle, the half-stack noise
  image and its noise floor. `stack(fs, settings, window=None, ...)` takes the stack settings and
  an optional time window (planetproc's rotation limit); finding and cropping the target frame by
  frame stays with each tool.

## 0.16.0

Groundwork for solarproc and lunarproc: eclipseproc's general parts moved here (eclipseproc 0.16.9
uses them), outputs unchanged.

- **`disks`** (from eclipseproc, unchanged): the Sun's and the Moon's discs in a frame (the lit
  region, both limbs by RANSAC and least squares, crescents and partial phases) and `limb_circle`,
  the limb to a fraction of a percent.
- **`workers.pool`**: a process pool whose workers first run a tool's set-up functions (its
  test-reader hook, say), so a stage behaves alike whether workers fork (Linux) or start fresh
  (Windows).
- **Run folders for any tool's stages**: `sessions.has_outputs(folder, stage, markers)` takes a
  tool's own stage markers (one file, or one of several), and `resolve_output` is the public name
  for finding a stage's results in a run folder or the earlier run it reused.
- **The camera's GPS position**: `frames.read_exif(path, gps=True)` adds `"gps"` (`lat`, `lon`,
  `h`) when the file records it (`gps_from_tags`, from eclipseproc). Off by default, so other
  tools' metadata is unchanged.

## 0.15.0

- **`sunmoon`: the Sun and the Moon, shared.** eclipseproc's offline ephemeris (`ephem.py`: the
  Sun and Moon seen from a site, solar and lunar eclipses with their contacts, Earth's shadow)
  moved here unchanged; eclipseproc now uses this copy. Checked: with ΔT held at eclipseproc's
  69.2 s, 3,660 calls of every function eclipseproc uses (random times 1990-2040 and sites,
  real eclipses) give exactly the same answers as the old file.
- **ΔT for any date** (`delta_t(year)`) instead of a fixed 69.2 s: measured values from 1900 to
  2026, Espenak & Meeus's expressions before, their 2015-3000 expression after (joined to the last
  measured value, the gap fading out over a century). For the 2024 eclipse it is 69.16 s, which
  moves its contact times by 0.05 s. `DELTA_T_FIXED` sets a value for checks.
- **The Sun's disc** (`sun_disc`): the axis's position angle P, B0, the Carrington longitude L0
  and rotation number (`carrington_start`, `carrington_rotation`), the apparent radius (from a
  site when given). Meeus ch. 29.
- **The Moon's disc** (`moon_disc`): phase angle, illuminated fraction, waxing or waning, the
  bright limb's position angle (ch. 48); libration in longitude and latitude, optical and
  physical, the axis's position angle and the Sun's selenographic colongitude and latitude
  (ch. 53); the apparent radius. Geocentric: from a site the libration differs by up to about a
  degree.
- **Checked against Meeus's worked examples** (25.b, 29.a, 47.a, 48.a, 53.a; all to their printed
  digits but the Sun's RA/Dec, within 0.5"), the Moon's four phases in January 2024, the Sun's P
  and B0 through a year, and the start of Carrington rotations against L0 (two independent
  formulas, within 0.01 deg). `tests/test_sunmoon.py`.
- **JPL Horizons as a cross-check** (`disc(body, t, ...)`): asks Horizons (geocentric; quantities
  10, 13, 14, 15, 17, 24) and, when it answers, gives its values with the built-in ones and the
  differences beside them; cached like the other Horizons answers; the built-in values when it
  doesn't. `horizons.parse` reads the sub-observer and sub-solar points and the pole's position
  angle (`obs_sub_lon/lat`, `sun_sub_lon/lat`, `np_ang`). Tested with a stand-in answer only:
  neither the cloud workspace nor the PC's bridge reaches JPL, so the first real answer is the
  check of the column names and of the longitudes being east-positive, as assumed.

## 0.14.2

- **Neutral names.** astrocore no longer names deepskyproc where it means any tool. The leftover
  `DEEPSKYPROC_TEST_READERS` fallback is gone (no test used it; `ASTROCORE_TEST_READERS` is the
  hook). GraXpert's temporary folders are `astrocore_gx_…`, and the docs call the shared
  calibration folder `<SHARED_CALIBRATION_DIR>`. `SHARED_CALIBRATION_DIR` itself stays
  `deepskyproc` on purpose, so calibration masters and colour balances written before are still
  found. History notes (what deepskyproc did before a version) are kept. Results unchanged.

## 0.14.1

- **Stand-in programs for tests on every system** (`astrocore.standin.make_program`): a Python
  script a tool starts as if it were a real program. On Linux and macOS the script itself (a #!
  line, executable); on Windows a `.py` beside a `.cmd` that runs it with the test's Python. The
  stand-in ASTAPs now use it, so the plate-solve tests run on Windows too: `test_platesolve`'s
  solve test (skipped there before) and cometproc's end-to-end test (plate solving was off there).
  No change to what the tools do.

## 0.14.0

- **Stacking in bands of rows, shared** (from cometproc 0.18), so a large sensor's stack fits in
  memory. `stack.band_rows`, `stack.warp_rows` and `stack.mask_rows` (exactly the rows of the whole
  warp: OpenCV's Lanczos warp gives the same pixels for a band; masks and linear/cubic warps are
  warped whole and sliced), `stack.add_sums` (a worker's sums added in place) and `stack.two_pass`
  (both passes, band by band, for any tool's own `accumulate`). `resources.band_memory`,
  `plan_bands`, `band_workers` and `stack_plan` choose the bands and workers from a tool's
  measured memory model; whole frames, with `plan()`'s workers, whenever one worker fits.
- **deepskyproc's stack uses them** (`accumulate` takes `rows`; `stack_group` runs `two_pass`).
  New setting `stack.bands` ("auto"). Measured with made-up 12-megapixel frames: a worker needs
  about 62 + 82/bands bytes per pixel, the main process the larger of about 108 and
  28 + 120/bands (`stack.STACK_MEMORY`). Results identical: deepskyproc's synthetic nights at 1 and
  3 bands, with one worker, give byte-identical stacks and finished pictures.
- **Stacking workers from the measured memory:** `stack_group` chose its workers with
  `cameras.workers_for(1.2, 3)`, which assumes an 8-megapixel camera; it now uses
  `resources.plan` (about 145 bytes per pixel), as cometproc does. With an 18-megapixel camera on
  a PC with little free memory that means fewer workers, so no swapping.
- **Less memory in any case:** a frame's arrays are released before the next is read; workers'
  sums are added in place; the maps and report numbers are taken before the pictures are written,
  and released. deepskyproc's main process at the whole frame went from about 178 to 148 bytes per
  pixel.
- New `tests/test_stack_bands.py`.

## 0.13.0

- `stack.deband_rows(img, mask)` and the new setting `stack.deband_frames` (on): each calibrated
  frame's row banding (a DSLR's read-out; every row has its own offset, which also drifts along
  the row) is removed before the frame is measured, used for the fixed-pattern estimate and
  stacked. Per colour plane, the frame minus its smooth sky (stars left out) is averaged over each
  eighth of every row, blended along the row; only the row-to-row part is removed (slow changes
  down the frame are sky or flat). A frame is changed only when its rows differ clearly more than
  their noise allows (1.5x). Undithered frames that drifted along the rows otherwise stack their
  banding into streaks the finish can only partly remove. About 1 s per 24 MP frame per pass.
  Report: `frame_banding` (frames measured / debanded, median ratio) and `banding` per frame.

## 0.12.0

- `finish.deband(..., local=True)`: banding whose level changes along the line (a DSLR's rows
  drifting from one side to the other; undithered frames that drifted along the rows keep it in
  the stack) is measured in windows of ~1/16 of the line and removed while it stands out from the
  same measurement along the diagonals. Report: `banding.rows_local`. On a stack of short
  undithered frames that drifted several hundred pixels along the rows, the rows' leftover level fell from 4.5x to 2.9x the
  noise (a whole-row offset alone: 4.5x, from 6.8x).
- `stars.detect(..., noise_in_valid=False)`: with `noise_in_valid=True` the noise is measured
  inside `valid` only. With less than half the image usable, the zeros outside made the noise
  look like nothing and no star was found.
- New default setting `integrate.colour_vignetting` (deepskyproc).

## 0.11.0 — a cleaner, darker finish

- `finish.clean_background`: a clean sky for the pictures (not the linear files). Where there is
  only sky -- no nebula, galaxy or star, judged on an ~8 px starless average against the sky's
  noise -- brightness and colour become their local average over `sky_smoothing_px` (12), averaged
  over sky only, keeping `sky_grain` (0.25) of the texture; dark specks there are filled; small
  stars' colour is averaged over ~2 px (no red/blue fringes). `background_smoothing` (1; 0 = off).
  Report: `sky_cleanup`.
- `finish.darken_sky` and new stretch presets: the stretch lifts the faint parts as before
  (`stretch_level`, normal 0.15), then a monotonic curve takes the sky down to `sky_level`
  (normal 0.07, about 18 of 255; gentle 0.05, strong 0.09) while signal just above it keeps its
  brightness difference. New setting `stretch_level`.
- Stars: `star_colour` default `"true"` (each star its black-body colour, pale); `"measured"` at
  amount 1 now repaints each star in its own average colour too. Recoloured stars get
  `star_saturation` (1) instead of the picture's saturation boost, and their cores still fade
  to white in the highlights (half as fast). Default `looks` drop `eye` (natural is now the same).
- `background_builtin(..., colour_detail=True)` (`finish.background_colour_detail`, on): a colour
  tint the polynomial can't follow along an edge or in a corner is taken from the sky cells'
  leftover colour (cells near the edge that are a little bright count too), averaged over ~1.5
  cells, and removed as colour only. Report: `background.colour_detail`.
- Colour balance: stars inside a bright nebula no longer count (dark-sky stars are used when there
  are 10); `choose_balance(..., dark_stars=)` judges "few" by them. `ColourBook` trusts a balance
  only with 40 dark-sky stars (`dark_stars` in new rows; rows from before need 150 stars), and
  `camera_reference` offers the balance the same camera gave with its other optics when this
  optics has none -- a balance from stars mostly inside a nebula had halved red and cut
  blue (a teal core, and cyan stars across the field).
  `star_balance_ex` also returns the dark-sky count.

## 0.10.0

- New `choose` module for the list command and `--only` (AstroGUI's Choose... button):
  `parse_only` ("Target" or "Target/YYYY-MM-DD", `;`-separated lists), `session_items` (the
  `items` of target/night sessions, with the newest run folder per night), `emit_items`.
- `sessions.resolve_sessions(only=...)`: exactly the targets and nights named. A target with
  some nights named gets a combined unit of those nights alone (`Combined.chosen`; its
  `session.json` says `"nights_chosen": true`). An id that names nothing is a ValueError.
- `sessions.newest_integrated(base, nights=)`: the newest integration made from those nights.

## 0.9.0

- `sessions.plan_run_folder`: every run gets its own folder stamped with the processing date and
  time and the version, `<base>_processed-YYYYMMDD-HHMM_v<version>`, the first run too (it used
  to go in the plain `<base>` folder). A plain folder from before still counts as the oldest run,
  and a run that only adds missing stages still continues in the newest folder. New arguments:
  `stamp_first=False` for a folder named with `--out` (its first run writes there as named), and
  `outputs=` for a tool's own stage markers (cometproc uses it instead of its own copy).
- `sessions.stamped_folder(base, version)`: a new stamped folder name next to `base`.
- `Session.fixed_out` / `Combined.fixed_out`: set when `--out` named the folder.

## 0.8.1

- Windows fixes, found by the first full test run on Windows:
  - `platesolve`: ASTAP's output is read as UTF-8 with undecodable bytes replaced. Windows
    can send text in its own code page, and reading it as strict UTF-8 crashed the reader, so a
    plate solve could fail for no good reason.
  - `render.load_npz(path)`: reads every array of an `.npz` file and closes it at once (`.files`
    works as with numpy's NpzFile). numpy's `np.load()` keeps an `.npz` open until it is
    garbage-collected, and Windows can't move or delete an open file. `finish` uses it for the
    integration's `maps.npz`.

## 0.8.0

- `stack.run_stack(..., gear=)` / `stack_group(..., gear_info=)`: the pixel size and focal length
  of each light group's gear setup (deepskyproc's gear check) for the report's image scale and
  FWHM in arcseconds and the FITS `FOCALLEN`/`XPIXSZ`/`TELESCOP` keys; the report adds
  `gear_setup` and `gear_source`, the result `image_scale_arcsec_px`. Without gear: the EXIF focal
  length and the built-in camera list (`gear.database_camera`).
- `finish`: the plate-solve hint is only the reference stack's image scale; the
  `camera.pixel_um` / `platesolve.focal_mm` settings are gone. `plate_solve` in `finish.json`
  adds `hint_off`, and a scale more than 10 % off the hint is warned about (`gear_warning`) with
  the focal length it implies.
- `defaults`: no `camera` section and no `platesolve.focal_mm`; new `platesolve.check_stacks`.
- `sessions.write_session_info(..., gear=)` keeps the gear check in `session.json`; a new run
  folder copies `gear.json` with the inventory's files.

## 0.7.0

- `gear`: one gear file for every tool, `astro_gear.json` in the tools folder (or `ASTRO_GEAR`),
  edited in AstroGUI's Gear tab. Your cameras, telescopes and lenses, accessories (reducers,
  Barlows, flatteners, diagonals: a focal-length factor, and whether they mirror the image) and
  mounts; named setups built from them; folders whose captures always use one setup.
  `resolve()` works out a setup's focal length, f-ratio, image scale and field; `match(gear,
  exif_camera, exif_focal_mm, folder)` finds the setup that took a capture: a folder override,
  else a lens setup whose focal length agrees with EXIF (5 %, or inside a zoom's range), else, for
  frames with no EXIF focal length (a telescope on a T-ring), the camera's default setup.
- `data/gear_db.json`: built-in list of popular gear — 149 cameras (DSLR, mirrorless, ZWO, QHY,
  Player One), 66 telescopes and lenses, 19 accessories, 19 mounts. Every entry names the spec page
  its numbers came from; 85 cameras carried over from the 0.6 camera table are marked
  `"verified": false` until they are checked.
- `cameras` is unchanged; tools that don't use the gear file behave as before.

## 0.6.0

- `horizons`: the JPL Horizons client (observer tables, state vectors, interpolation, sky motion,
  comet designations from folder names), moved from cometproc so astroplan and cometproc share one
  copy. `query()` takes any Horizons COMMAND (`comet_command`, `small_body_command` build them) and a
  `quantities` list (`DISC_QUANTITIES` adds illuminated fraction, angular diameter and phase angle
  for planets, the Moon and asteroids); `parse()` also reads `ang_diam` and `illum`. Requests and
  cache files are the same as cometproc 0.8's, so its cached answers are still found.

## 0.5.0

- `skycolour`: large colour blotches in the faint sky. `AgreementMap` collects each stack's
  large-scale colour (stars made white with `star_white`) while integrating and says how much of
  it the stacks agree on; `apply(x, valid, mode, agreement)` fades the rest (modes compare, smooth,
  neutral, keep), changing only the large-scale colour, not brightness or fine detail. The finish
  runs it after noise reduction (`finish.sky_colour`, default "compare"; `finish_one(...,
  sky_agreement=)` and `run_finish` read it from the integration's `maps.npz`).
- New default settings: `finish.sky_colour`, `integrate.colour_match` ("quadratic").
- `gaia.fetch_catalog` asks wide fields in 1.25-degree cones (`TILE_DEG`), merges them (each star
  once) and caches the whole answer; read timeout 120 s.

## 0.4.0

- `finish.resolve_options`: easy choices for the finish — `stretch` (gentle/normal/strong) and
  `noise_reduction` (off/light/normal/strong) fill `sky_level`, `shadows_mad`, `denoise` and
  `colour_denoise` unless those are given; `star_colour` (measured/true/white, "eye" = true),
  `star_colour_amount`, `star_reduction` (off/light/strong). The finish report lists them under `options`.
- `starcolour.recolour_stars(mode, amount)`: stars in their measured, true (black-body) or white
  colour at any strength, from one star measurement (`eye_star_colours` is mode "true").
  `star_mask` and `reduce_stars` (morphological star reduction inside each star's disc).
- `sessions`: `general.skip_folders` (folders never searched for targets: your own processing and
  exports); `resolve_sessions(..., warn=)` keeps one target per folder name (the top-most) and warns.
- `gaia.fetch_catalog` tries VizieR's mirrors in turn, and gives up quickly for the rest of a run once
  none answered.
- New default settings: `general.skip_folders`, `finish.noise_reduction`, `finish.stretch`,
  `finish.star_colour_amount`, `finish.star_reduction`; `finish.denoise`, `colour_denoise`, `sky_level`
  and `shadows_mad` default to None (= from the preset).

## 0.3.0

- `photocolour`: colour calibration from Gaia star colours (`gaia.teff_from_bprp`, black body
  colours in linear sRGB, robust red/blue gains, `colour_calibration.jpg`). Used by finish when
  `finish.colour` is "auto" or "photometric".
- `gaia`: the Gaia DR3 (VizieR) download and cache, moved from cometproc.
- `skycat`: NGC/IC/Messier objects from a bundled copy of OpenNGC (CC BY-SA 4.0, see
  `data/OPENNGC-LICENSE.txt`): `find(name)` for a folder's object, `in_field(wcs, shape)`.
- `chart`: annotated charts of plate-solved pictures; `wcs_header` for FITS.
- `platesolve.solve_picture`: solve a stack or finished picture (hinted, then blind).
- `finish.star_photometry` (the star balance's measurements, now reusable).
- Frame types declared by the file (FITS `IMAGETYP`) go through the reader registry
  (`register_reader(..., frame_type=)`, `frames.declared_frame_type`) and are used by the
  inventory and the calibration library scan.
- Video: a group of frames now spans from the first frame's start to the last frame's end
  (it used to leave out the last frame's length, so groups were one frame too long).
- New default settings: `platesolve`, `video`, `finish.colour` "auto", `finish.chart`.

## 0.2.0
- **Reader registry** instead of replacing functions: `frames.register_reader(exts, mosaic, exif)`
  and `sessions.register_file_source(fn)`. `readers.install()` registers FITS, JPEG/TIFF/PNG and
  video; `frames.FRAME_EXTS` is every extension read as a frame (raw + registered).
  `frames.read_raw_mosaic` / `read_raw_exif` are the camera-raw readers.
- **One camera table**: cometproc's more precise pixel sizes merged in (4000D 4.29 µm, 2000D 3.72,
  6D 6.54 …), plus sensor sizes for every camera (`cameras.sensor_mm`) and common ZWO cameras.
  Lookups ignore case and a trailing "Pro".
- **One memory reader**: `cameras.available_memory_gb` uses `resources.available_ram`, which also
  reads macOS's free memory.
- No more hard-coded "deepskyproc" inside: tools call `astrocore.set_program(name)` for the
  default reporter and FITS `PROGRAM` key; the test hook is `ASTROCORE_TEST_READERS` (the old
  name still works). The shared calibration folder keeps its name
  (`_processed\_calibration\deepskyproc`, `astrocore.SHARED_CALIBRATION_DIR`) so existing masters are found.
- Unused imports and variables removed.

## 0.1.0
- First version: the building blocks of deepskyproc 0.6 (frames, stars, calibrate,
  calib_library, inventory, stack, finish, starcolour, render, sessions, events, exifcache,
  cameras, default settings) and of cometproc 0.7 (readers for FITS/JPEG/video, ASTAP plate
  solving, memory planning), moved unchanged. New: `settings` (config merging and setting
  descriptions with help and choices, for AstroGUI).
