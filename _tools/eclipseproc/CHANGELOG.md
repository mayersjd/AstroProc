# Changelog

The versions before 0.15.0 are not listed here.

## 3.0.0

- The command line's `main` in smaller parts ([#1666](https://github.com/mayersjd/AstroProc/issues/1666)). Results are unchanged.
- **Fix** ([#1680](https://github.com/mayersjd/AstroProc/issues/1680)): a folder with camera photos and FITS files that name their time zone no longer stops the run in the
inventory with "can't compare offset-naive and offset-aware datetimes". Results are unchanged, but for the runs that stopped.
- **Fix** ([#1686](https://github.com/mayersjd/AstroProc/issues/1686)): on an eclipse whose corona shows no clear detail next to the Moon's edge, the exposures
are lined up on the Sun. The Moon's direction was taken from a few frames that said something else than the ephemeris, and most
frames were then placed wrongly: by up to 27 px between the first and the last exposures of the published sample eclipse. It now
comes from the partial phases, which show the camera's angle on the sky. Without them, the log warns as before.

**Results change:** the HDR pictures of such eclipses, with a site and at least 4 partial phases. Run again from **hdr**.
- **Fix** ([#1701](https://github.com/mayersjd/AstroProc/issues/1701)): a full disk, a read-only folder, or a table that is open in another program ends a run with one line that says what to
do, instead of a stack trace. So does Ctrl+C on a command line. Results are unchanged.
- **Fix** ([#1750](https://github.com/mayersjd/AstroProc/issues/1750)): an eclipse whose detail next to the Moon's edge points a few degrees wrong no longer has its
exposures drift off the Sun through totality. The Moon's direction now comes from the partial phases, which show the camera's angle
on the sky, when there are any. When the detail next to the edge says something else, the corona itself decides: the direction
under which it stays where it is from run to run is used. That also catches a camera turned between the partial phases and
totality. The log says which one was used and how far apart the two are, and `details/hdr/report.json` has both (`moon_direction_check`).

**Results change:** the HDR pictures of total eclipses with a site, at least 4 partial phases and detail next to the Moon's edge,
mostly by little. Run again from **hdr**.
- **Breaking change:** a run's files are in three folders ([#1757](https://github.com/mayersjd/AstroProc/issues/1757)): `finished`, with the corona, the phases and the videos; `linear`, with
the merged corona and the earthshine before the stretch; and `details`, with previews, calibration, reports and everything else for checking how it went.
A script of yours that opens a run's files needs the new places: `hdr/corona_natural_black-moon.jpg` is now `finished/corona_natural_black-moon.jpg`, `composite/phases_sky.jpg` is `finished/phases_sky.jpg` and `hdr/report.json` is `details/hdr/report.json`. The interface page
(*Three folders in every result*) has the rule. Runs you already have stay as they are, and a later stage still works on them. Results are unchanged.
- Two functions are in smaller parts, which makes them easier to follow ([#1774](https://github.com/mayersjd/AstroProc/issues/1774)). Results are unchanged.
- **Fix** ([#1775](https://github.com/mayersjd/AstroProc/issues/1775)): the message of a run that pauses for its review says that the contact sheets and manifest.csv are in the `details` folder. Results are unchanged.

## 2.0.0

- **Breaking change:** eclipseproc needs Python 3.11 or newer ([#1267](https://github.com/mayersjd/AstroProc/issues/1267)); Python 3.10 no longer gets fixes. Setup uses Python 3.13, so this only touches a copy that was set up with 3.10: run setup again, and it makes the environment again by itself (or `--only eclipseproc --rebuild`). Results are unchanged.
- **Breaking change:** `gear.json`, and `gear` in a session's `session.json`, now hold the gear setup and its numbers once, under `"groups"`. The copies of the one
entry's keys beside it (`setup`, `how`, `camera`, `focal_mm`, `measured_scale_arcsec_px` and the rest), kept since the
record got one layout, are gone, and the record's `format` is 2 ([#1295](https://github.com/mayersjd/AstroProc/issues/1295)).
In a script, read `gear["groups"]["all frames"]["setup"]` where you read `gear["setup"]`. `choice`, `confirmed`, `paused_after`,
`mismatches`, `file` and `note` stay at the top. Earlier runs open as before. Results are unchanged.
- Photos in zip files ([#1511](https://github.com/mayersjd/AstroProc/issues/1511)): a zip with an eclipse or a part of one in it counts as a folder of that name. What a run needs is unpacked under `_processed/_unpacked` for one target at a time, and taken away again. Run setup again: there is a new library to install. Results are unchanged for photos in ordinary folders.
- `info` lists the linear pictures that a run leaves for finishing by hand (`linear_files`), what has been done to each and what is left, and the README has them in a table ([#1539](https://github.com/mayersjd/AstroProc/issues/1539)). Results are unchanged.
- **Fix** ([#1583](https://github.com/mayersjd/AstroProc/issues/1583)): a folder named `Eclipses` that holds one folder for each eclipse is a library, and each of them is processed by itself. It was taken for one eclipse with all the photos, and its results went beside it. A folder counts as such when its own name has no year, no photo lies in it directly, and an eclipse folder in it has a year or a date in its name.

**Results change:** for such a folder only. Run again from **inventory**.
- **Fix** ([#1624](https://github.com/mayersjd/AstroProc/issues/1624)): no more dark band parallel to the Moon's limb in the streamers look, nor its fainter copy in the gentle enhanced look. It came with a Sun off the frame's middle, or a frame that the corona fills. The corona's fall with distance was a median over the directions that still have data, and it moved as the frame's edge took directions away. It is followed from distance to distance now, each step from the directions that have data at both. Its smoothing no longer shifts it on a steep fall either, which also takes away a faint bright line along the limb in the enhanced look.

**Results change:** the streamers and the gentle enhanced look; the natural look and the diamond-ring pictures by very little. Run again from the `hdr` stage.
- **Fix** ([#1625](https://github.com/mayersjd/AstroProc/issues/1625)): the streamers look is no longer too bold and mottled away from the Moon. The faintest streamers were raised up to 60 times to the strength of those at the limb, so they came out as black gouges, bright stubs and patches, with the noise raised beside them. They still show, but fainter than those near the Moon (38 times at most), the filter that keeps the noise out no longer opens and closes from place to place, and the strongest detail levels off instead of being cut. `hdr.streamers_strength` works as before: 0.7 is gentler, 1.5 bolder.

**Results change:** the streamers look. Run again from the `hdr` stage.

## 1.26.3

- A mono camera's frames keep the sensor's full detail ([#1307](https://github.com/mayersjd/AstroProc/issues/1307)). **Results change:** pictures at full resolution from a mono camera's FITS or XISF frames, which were smoothed as if a colour camera had taken them. Run again from the first stage. Everything from colour cameras is unchanged.

## 1.26.2

- **Fix** ([#1446](https://github.com/mayersjd/AstroProc/issues/1446)): this changelog's entry for 1.26.0 now names the astrocore version that eclipseproc needs. The program always asked for the right one. Results are unchanged.
- The search for the Moon's direction (`align.limb_direction`) is split in two ([#1448](https://github.com/mayersjd/AstroProc/issues/1448)). Results are unchanged.

## 1.26.1

- **Fix** ([#1202](https://github.com/mayersjd/AstroProc/issues/1202)): the timelapse stage writes its three videos at the same time, as many as the processor and the memory allow, and the HDR stage tries the directions of the Moon's motion in its pool of workers. Both were done one after another. The `workers` settings still cap them, and the log has one line of progress for all the videos together. Results are unchanged.

## 1.26.0

- **`info` says which values of a setting are usual and which settings it needs** (#1288): `min`, `max`, `step`, `unit` and
  `depends_on`. The README's settings tables show them, and AstroProc's Settings tab greys what does nothing. Needs
  astrocore 1.61. Results are unchanged.

## 1.25.1

- **Fix** ([#1202](https://github.com/mayersjd/AstroProc/issues/1202)): the contact (diamond ring) frames are read and made into small pictures a frame each in a pool of workers, as many as the memory plan allows (the workers setting still caps them), in the HDR stage's contact pictures, the timelapse and the real-time video. They were read one after another. Each frame's picture is made on its own, so the pictures are the same. Results are unchanged.

## 1.25.0

- **Fix** ([#1212](https://github.com/mayersjd/AstroProc/issues/1212)): photographs taken at a steady pace no longer give only four crescents on each side of totality in the stepping and smooth timelapses, each with a faint ghost of the Moon's edge. They are one long burst, and it was cut into 4 short stacks however long it lasted. A short stack now covers at most 30 s, the new setting `timelapse.max_step_s`; a burst whose stacks would last longer is cut into as many as it takes. A session like that gives a longer stepping video, and the stage takes longer. **Results change:** the partial phases of the two timelapses, only when a burst's stacks lasted longer than 30 s. Run again from the `timelapse` stage.
- **Fix** ([#1218](https://github.com/mayersjd/AstroProc/issues/1218)): the times on the pictures are right in time zones that are half or a quarter of an hour off, such as central Australia, India and Newfoundland. The camera's zone was taken as a whole hour, so they were 30 minutes off there (15 in Nepal). The observing site's own time zone (`general.timezone`) now decides the times in a solar eclipse too, not only in a lunar one, so they are local with a camera left on winter time or on the time at home. In the composite's report, `assumed_zone_hours` is still the camera's zone and can be 9.5, for example; the new `label_zone_hours` is the zone of the times. **Results change:** the times on the phase pictures, contact pictures and videos and in `session_health.md`, in such a zone or with such a camera, and the camera's zone and clock error in the composite's report in a half-hour or quarter-hour zone. Alignment and stacking don't change. Run again from the `inventory` stage.

## 1.24.0

- **Fix** ([#1192](https://github.com/mayersjd/AstroProc/issues/1192)): the streamers look no longer has fine rings hugging the Moon. The corona's fall with distance was taken out in steps of 4 to 7 pixels; now it is smooth. The steps had also passed for noise, so the noise is counted more strictly instead, and the faint streamers far from the Moon stand out of the grain a little better. **Results change:** the streamers look; the natural and gentle enhanced looks by less than can be seen. Run again from the `hdr` stage.
- **Fix** ([#1193](https://github.com/mayersjd/AstroProc/issues/1193)): the short stacks of the stepping and smooth timelapses use every photograph taken during their step. They used 6, spread over it, so in a burst of 60 more than half were left out and a faint Sun was speckled. With 15 photographs in a step, the noise falls by about a third, and the Moon's edge stays as sharp. The new setting `timelapse.max_frames_per_step` (25) limits a very long step; `timelapse.frames_per_step` still says how finely a burst is cut. The timelapse stage reads more photographs and takes longer. **Results change:** the partial phases of the two timelapses, when a burst has more than 24 photographs. Run again from the `timelapse` stage.
- **Fix** ([#1194](https://github.com/mayersjd/AstroProc/issues/1194)): the corona no longer turns pink or purple in the stepping and smooth timelapses near second and third contact. With a small bead, the red chromosphere on the limb was measured as if it were the bead's glare, and that light was spread over the whole corona. Glare now counts only at the distances from the bead where the photograph shows it all round, and beyond them it weakens at least with the square of the distance and turns neutral. **Results change:** the contact frames of the two timelapses, and `hdr/diamond_ring_*`. Run again from the `hdr` stage.
- **Fix** ([#1195](https://github.com/mayersjd/AstroProc/issues/1195)): no more coloured specks on the Moon, nor a noisy fringe on its edge, in the stepping and smooth timelapses just after second contact. A photograph of 1/4000 s is raised so much to match the others that its noise was as bright as a diamond ring's glare. Light on the Moon now shows only where it stands well above the noise, and where the HDR corona had a gap at the Moon's edge, its filled-in version is used instead of the noisy photograph. **Results change:** the contact frames of the two timelapses, and the Moon's edge in `hdr/diamond_ring_*`. Run again from the `hdr` stage.
- **Fix** ([#1196](https://github.com/mayersjd/AstroProc/issues/1196)): no more strip of coloured specks along the limb in the finished diamond ring pictures. At a contact the Moon leaves open a few pixels of corona that only the first or last exposures saw, and when those are the shortest, they hold mostly noise. That strip is now drawn from the corona just outside, and the prominences in it stay as they were photographed. **Results change:** `hdr/diamond_ring_*`. Run again from the `hdr` stage.
- **Fix** ([#1197](https://github.com/mayersjd/AstroProc/issues/1197)): the session health report gives its times in local time, corrected for the camera's clock, like the contact pictures and the videos, and its first lines say how far the clock was off. They were the camera's, so with a clock 10 minutes fast the report dated cloud in totality to after totality was over. Without an observing site the clock isn't known; the times are then the camera's, and the report says so. **Results change:** the times in `session_health.md` and `.json`. Run again from the `inventory` stage. Pictures are unchanged.
- Asks for astrocore 1.52.0 or newer.

## 1.23.5

- **The search for photos leaves AstroProc's `Results` link alone** ([#1189](https://github.com/mayersjd/AstroProc/issues/1189)), on Windows with AstroProc inside the photo
library. Results are unchanged.

## 1.23.4

- **Folders in messages are written the same way on every system** ([#1183](https://github.com/mayersjd/AstroProc/issues/1183)): the help, the pauses and the tool's description no longer show Windows' separator (`Cameras\`) on Linux and macOS. Results are unchanged.

## 1.23.3

- The longest steps of the alignment, the HDR stack, the phase stacks and the videos are split into smaller functions (#1158). Results are unchanged.
- The smooth step that masks and blends use exists once (#1159). Results are unchanged.

## 1.23.2

- **Fix** ([#1142](https://github.com/mayersjd/AstroProc/issues/1142)): with a short lens the HDR and timelapse stages find the Moon again. They looked for one of 1000 px, found it in no frame, skipped runs and every totality frame of the video, and wrote no earthshine picture. `summary.json`'s `plate_scale` has `moon_radius_px` again when the scale was measured on the Sun. **Results change:** solar eclipses whose Moon is under 80 px in radius: the HDR pictures and the timelapses. Run again from `inventory`.
- Asks for astrocore 1.47.1 or newer: it uses parts that older versions don't have, and stopped with an import error or refused a setting with one of those (#1148). Results are unchanged.

## 1.23.1

- The HDR stage no longer stops when one of its frames has no usable pixel next to the Moon (saturated all round it, say): that frame gives no view of the limb and the others find the Moon's direction (#966).

Results are unchanged.

## 1.23.0

- An annular eclipse through a short lens, with the Sun only tens of pixels across, is processed right: the ring's frames are measured at full resolution and fitted whole (a limb-darkened Sun less a dark Moon, blurred), where the ring of fire is a pixel or two wide and the limb points were pulled by the blur; the image scale comes from the Sun's radius in partial phases, fitted the same way; the Moon's radius comes from the bodies' sizes at the site; the frames whose ring is thinner than a pixel at the contacts don't set the Moon's motion; and the composite fits its small phases whole too. With the Sun 60 px across, the test finds the contact times within 3 s, the beads, the clock and the camera's angle (#318).

**Results change:** for a Sun under 80 px in radius (full resolution): the image scale, the ring's geometry and contact times, the composite's phases, clock and camera angle. Larger Suns are unchanged, except that the Moon's motion across the ring leaves out the few frames whose ring is under a pixel thick at the contacts.

## 1.22.0

- A set of only JPEG, TIFF or PNG pictures, and FITS or XISF frames from an astronomy camera (colour or mono), are processed like camera raws: a folder named as an eclipse with nothing but pictures is a session, and every stage reads them through astrocore's readers. Pictures without EXIF are all taken as one exposure, with a warning, and the inventory says when a set was processed from pictures. Tried on synthetic frames only so far (#34).

Results are unchanged for sets of camera raws.

## 1.21.0

- **Fix** ([#1013](https://github.com/mayersjd/AstroProc/issues/1013)): the stepping and smooth timelapses show a contact photograph (diamond ring, Baily's beads) only within 2 seconds of its own time. Before, the first and last ones stood for up to 20 seconds of the eclipse. `timelapse.totality_pad_s` now applies to annular eclipses only. **Results change:** the two timelapses round second and third contact. Run again from the timelapse stage.
- **Fix** ([#1014](https://github.com/mayersjd/AstroProc/issues/1014)): in the stepping and smooth timelapses, the diamond ring and the beads have soft edges, their glare fades on the Moon, and the white specks, the pale band round the Moon and the dark patches in the corona beside a large ring are gone. A frame whose brightness was matched on its glare takes it from the frames next to it. **Results change:** the contact frames of the two timelapses, and the Moon's edge in their totality. Run again from the timelapse stage.
- **Fix** ([#1015](https://github.com/mayersjd/AstroProc/issues/1015)): the bright band along the Moon's edge in the stepping and smooth timelapses' partial phases is gone. The clean Sun that fills the edge is matched to the photograph beside it. **Results change:** the partial phases of the two timelapses, along the Moon's edge. Run again from the timelapse stage.
- **Fix** ([#1066](https://github.com/mayersjd/AstroProc/issues/1066)): a composite phase whose Moon can't be measured well now has its Moon placed from the ephemeris, instead of showing the dark side's noise as bright grain. Without a site, that noise is taken out of the dark side. `report.json` says where each phase's Moon came from (`moon_from`: "fit" or "ephemeris"). **Results change:** the phase composite, for faint phases and those with a doubtful Moon. Run again from the composite stage.
- **Fix** ([#1067](https://github.com/mayersjd/AstroProc/issues/1067)): a composite phase whose time falls between two bursts of photographs is moved into the nearest burst, instead of being stacked from its 3 nearest frames. Faint phases use as much of the burst as brings the noise to 1 % of the Sun's brightness, up to `composite.faint_max_frames` (60) frames within `composite.faint_window_s` (90 s); both settings are new, and replace the fixed 2.5 times `max_frames`. The Moon's motion during the stack is taken out of its edge, and the Moon is placed by fitting the whole disc. **Results change:** the phase composite: less noise in faint phases, and some phases' times. Run again from the composite stage.
- **Fix** ([#1069](https://github.com/mayersjd/AstroProc/issues/1069)): in the contact pictures (`hdr/contacts`), the frames with a blown-out diamond ring are cut out round their Moon like the others. The glare hid the limb, and some tiles were far off it; those now take their place from the frames next to them, as the timelapse does. **Results change:** the contact pictures' tiles. Run again from the HDR stage.
- **Fix** ([#1070](https://github.com/mayersjd/AstroProc/issues/1070)): the blown-out diamond ring is white in every contact picture (`hdr/contacts`). When it filled much of the picture, the stretch ended far above its brightness and drew it grey. **Results change:** the contact pictures with a large blown-out ring. Run again from the HDR stage.
- **Fix** ([#1071](https://github.com/mayersjd/AstroProc/issues/1071)): the times on the contact pictures (`hdr/contacts`) are corrected for the camera's clock when the observing site is set, so they agree with the composite and the videos to within a few seconds. **Results change:** the times written on the contact pictures. Run again from the HDR stage.
- **Fix** ([#1072](https://github.com/mayersjd/AstroProc/issues/1072)): long, partly saturated exposures that can't be placed by the Moon keep the turn of the mount, and only their shift is fitted. Fitted freely, neighbouring frames could be turned by up to 0.2° against each other, several pixels in the outer corona. **Results change:** the HDR corona slightly, in its outer part. Run again from the HDR stage.
- **Fix** ([#1073](https://github.com/mayersjd/AstroProc/issues/1073)): the coloured specks along the Moon's edge in the real-time video, near second and third contact, are gone. The ring that the moving Moon uncovers is drawn from the corona just outside it, evened out, instead of from the last and noisiest photographed pixels. The other two videos' HDR corona gets the same clean edge as the HDR pictures. **Results change:** the timelapse videos next to the Moon. Run again from the timelapse stage.
- **Fix** ([#1074](https://github.com/mayersjd/AstroProc/issues/1074)): the real-time video says "Baily's beads and diamond ring" only while it is drawn without the solar filter. Through the filter, where a thin crescent shows, it gives the part of the Sun covered. **Results change:** the text in the real-time video near the contacts. Run again from the timelapse stage.
- **Fix** ([#1075](https://github.com/mayersjd/AstroProc/issues/1075)): `session_health.md` names thin cloud or haze during totality. The report looked at the partial phases alone, and could say that nothing pointed to cloud when the corona had been dimmed. The HDR stage now writes it again with what it found when it compared the exposures. Results are unchanged: no picture differs, only the report.
- **Fix** ([#1076](https://github.com/mayersjd/AstroProc/issues/1076)): stacked frames are no longer placed up to 2 pixels off the first one, an error in OpenCV's phase correlation at some picture sizes. **Results change:** the phase composite and the timelapses' partial phases (2 px), the ring of fire (0.5 px) and lunar frames placed by matching (1 px), at the sizes it affected. Run again from the composite stage; for the ring and lunar eclipses, from the HDR stage.
- **Fix** ([#1078](https://github.com/mayersjd/AstroProc/issues/1078)): partial-phase frames are lined up on the Sun. Before, they followed the Moon, whose edge is sharper than the Sun's limb, so the Sun was smeared by the distance the Moon moved during the stack and could be placed several pixels off. Each frame is now matched to a drawn crescent with the Moon where it was at that moment. The composite stacks each phase twice, and takes the clock and the camera's angle from the second stacks, so its stage takes about twice as long; `report.json` says which phases it was done for (`aligned_on_sun`). **Results change:** the phase composite and the timelapses' partial phases have a sharper Sun. Run again from the composite stage.
- **New** ([#1102](https://github.com/mayersjd/AstroProc/issues/1102)): in the stepping and smooth timelapses the HDR corona fades out where its data ends in each direction, as in the real-time video. Before, all of it was trimmed to the largest circle that the data fills, a tight ring when the camera's frame cut the corona on one side. `timelapse.corona_fade` with two numbers still gives a circle. **Results change:** totality in the two timelapses. Run again from the timelapse stage.
- **New** ([#1103](https://github.com/mayersjd/AstroProc/issues/1103)): finished diamond-ring pictures, `hdr/diamond_ring_C2` and `diamond_ring_C3`. Each lays a photographed ring, with its beads and its glare, on the HDR corona, with the Moon where it stood at that moment. They join photographs taken at different moments, which `diamond_ring.md` beside them says. A contact with no photograph of a ring gets no picture. `hdr.diamond_ring` turns them off. **Results change:** the HDR stage writes these pictures too; the others are unchanged. Run again from the HDR stage.
- **New** ([#1104](https://github.com/mayersjd/AstroProc/issues/1104)): a third corona look, `corona_streamers_*`. It brings out detail only where it stands above the noise, which it measures in the picture itself, and shows streamers equally well near the Moon and far out. Arcs that the optics leave round the middle of the frame are taken out. `hdr.streamers_strength` sets how strong it is, and `hdr.looks` which looks are made. The enhanced look is now called the gentle enhanced look; its pictures, file names and setting are as before. **Results change:** the HDR stage writes the new pictures too; the others are unchanged. Run again from the HDR stage.

## 1.20.0

- **`gear.json`, and the "gear" in `session.json`, have one layout shared by every tool** ([#335](https://github.com/mayersjd/AstroProc/issues/335)):
the run's choice and confirmation at the top, and each setup under "groups". The keys they had before are still
written where they were, and earlier runs are read the same. Results are unchanged.
- **Fix** ([#1026](https://github.com/mayersjd/AstroProc/issues/1026)): the timelapse no longer leaves out the diamond-ring photographs of an eclipse taken through a
short lens. Their Moon fits were refused for being half a pixel large, which on a Moon 30 px across is over the 2 % allowed; up to 1.5 px
is now accepted. **Results change:** the timelapse videos when the Moon is under 150 px across in the reduced picture its fit uses
(about 1,000 px wide). Run again from the timelapse stage. Larger Moons are unchanged.
- The calibrate stage, the timelapse's video writing and partial-phase stacks, and the HDR stage's frame preparation, run stacking, exposure factors and merge are split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- The HDR rendering's earthshine and looks, the lunar eclipse's frame measuring, moments and picks, and the phase composite's phases, centre image and report are split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- The site from GPS, the gear check's focal lengths, the command line's start, the ring of fire and Baily's beads, the inventory's eclipse type and summary, the lunar focal lengths and the alignment's Moon track are split into smaller functions ([#104](https://github.com/mayersjd/AstroProc/issues/104)). Results are unchanged.
- **The HDR corona through a short lens** ([#318](https://github.com/mayersjd/AstroProc/issues/318)). With the Moon about 60 px across, the HDR stage now accepts its
Moon fits: a fit's limb points may scatter by up to 0.6 px (before, by 2 % of the radius, a third of a pixel at this size, so on the
synthetic eclipse 23 of 45 frames were left without a fit; now 5 are), and a fit's radius may differ from the set's by
0.3 px (before, 1 %). The corona comes out within 3 % of the truth from the Moon's edge outward.
**Results change:** the HDR pictures, and what is made from them, when the Moon is less than 60 px across in the reduced
picture its fit uses (about 240 px across on an 18-megapixel camera). Run again from the HDR stage. Larger Moons are unchanged.
- **The timelapse through a short lens** ([#318](https://github.com/mayersjd/AstroProc/issues/318)). With the Sun 60 px across, the timelapse drew a second, darker Moon
edge inside the crescent: its Moon path followed the partial stacks' Moon fits, which on a small, blurred disc are off by a
fraction of a pixel that the video enlarges five times. When the video enlarges the photographs more than twice, the
Moon is now placed by the ephemeris alone (with the composite's clock and camera angle), and the run says so. The video also draws a small
Sun at most 2.5 times its size, as the composites do. `report.json` gives the Sun's radius in the video (`sun_radius_px`).
**Results change:** the videos of an eclipse whose Sun is enlarged more than twice in them. Run again from the
timelapse stage. Others are unchanged.

## 1.19.1

- Faintly exposed flats no longer tint the pictures red (a fix in astrocore's flats).
**Results change:** the colours of pictures calibrated with faint flats. Run again from the calibrate stage.

## 1.19.0

- **Fix** ([#1012](https://github.com/mayersjd/AstroProc/issues/1012)): the timelapse no longer leaves out diamond-ring
photographs whose glare hides the Moon's edge, or very short exposures that show only part of it. They take their place from the frames next
to them, and any frame still left out is named in the log. The totality part of the videos changes around second and third contact.
- **A video of the whole eclipse, with totality in real time** ([#1016](https://github.com/mayersjd/AstroProc/issues/1016)):
`timelapse/eclipse_realtime.mp4`, one file to share. It runs from first to last contact: the partial phases 60 times faster
(`timelapse.realtime_partial_speed`), and from a minute before second contact to a minute after third
(`timelapse.realtime_pad_s`) at the true speed. Baily's beads and the diamond ring come from the Moon's real mountains and valleys, with the glare your own contact
photographs show. Every frame is drawn from the photographs, and a line on the picture marks each one that is interpolated. The other two
videos are as before. To leave it out, set `timelapse.versions` to `["stepping", "smooth"]`.

## 1.18.0

- **The computer's processor and memory are used by default, and some of both is left for other programs** ([#948](https://github.com/mayersjd/AstroProc/issues/948)).
  Every step starts as many workers as the processor has threads, less one in eight, and as fit in the free memory with
  an eighth of the computer's memory left. Before, the HDR runs were stacked 2 at a time at most and most other steps used
  4 workers. The inventory now looks at the free memory too. Each step's need per pixel is measured
  (`workers.BYTES_PER_PX`). The `workers` settings and `--workers` still override it.
- **The earthshine stack is the same for any number of workers.** Its frames are split into parts by how many frames there
  are. Its last digits can differ from an earlier version's.
- Workers get two OpenCV threads each on every computer (not on Linux before Python 3.14), so pictures there can differ
  from an earlier version's by rounding.
- **Fix** ([#967](https://github.com/mayersjd/AstroProc/issues/967)): `--workers` (the **Workers** box) reaches every stage. The
  composite, the timelapse and the steps of the HDR stage that find the Moon went on with up to 4 workers, so running
  with fewer after an out-of-memory error didn't help there. `hdr.workers` now holds for the whole HDR stage.

## 1.17.0

- HDR: fainter thin arcs next to the black Moon. An exposure run now fades into the merge more gently from the edges of its data, so a long exposure no longer takes over within the first pixels past its own Moon, where it can still read a few percent off (#557). The corona near those edges changes by up to a few percent; it is otherwise the same.
- HDR: no more coloured and black marks on the black Moon's edge. At right angles to the Moon's motion, the first few pixels past the disk can hold only noise from the shortest exposures. The natural and enhanced pictures now take the corona from just outside there; the linear file is unchanged. The log says how much of the limb was filled (#958).
- **The earthshine pictures are made only when the Moon's surface shows** ([#959](https://github.com/mayersjd/AstroProc/issues/959)). Reflections inside the optics and scattered light also leave structure on the Moon's disc, and the pictures showed them as if they were the Moon, with a high "detail contrast/noise" in the log. The stack is now compared with a map of the Moon at every angle. When it doesn't match, the `_earthshine` pictures are left out, the log says why, and the stack is still saved as `earthshine_stack_float32.tif`. `report.json` has the match under `earthshine`. Set `hdr.earthshine_check` to `false` to make the pictures anyway. The other pictures don't change.
- HDR: contact pictures (`hdr/contacts/`) from very short exposures no longer show the camera's noise as red, blue and green speckle over the Moon and sky. Parts with less light than noise are drawn dark, grey and smooth; the limb, beads, prominences and inner corona keep their detail and colour. Longer exposures only get a cleaner sky (#960).

## 1.16.0

- The brightness matching between exposure runs now reaches up to where each run starts next to the Moon, so the faint arcs that run-to-run differences of a few percent left just outside the limb are weaker (#557).
- HDR: each frame's Moon centre is refined from where its dark edge is, at the frame's own resolution, before the frames are placed and stacked. The coarse Moon fit runs on a much coarser grid, where the bright chromosphere can pull it a few pixels off-centre, most in the shortest exposures; the corona next to the Moon was then corrected too little on one side and too much on the other. A run's frames move by the run's median refinement. New setting `hdr.moon_refine` (on by default); the report gives the moves (`moon_refined`). Results change next to the Moon, and where frames are placed by the Moon.
- HDR: the blur of the Moon's edge is fitted for each exposure run, instead of once for all of them. The runs' edges differ, so one blur corrected the corona next to the Moon too little in some runs and too much in others, which left a dark ring on one side of the Moon and a bright one on the other. The log gives each run's blur, and `frames.json` keeps them (`moon_edge_blur`, `runs`). The shortest exposures are measured too. Results change next to the Moon.
- HDR: the speckle measure behind the merge's noise weight no longer flags runs along their Moon's edge and other mask edges, where a frame's smoothed brightness is a one-sided mean. It could lower the weight of most runs over much of their area next to the limb. Pixels left out one by one, the speckle it is meant for, are still measured. The log now gives the 99th percentile of the excess over blocks with at least half the run's frames, instead of a maximum that could run to thousands at sparsely covered edges. Results change slightly next to the Moon.
- HDR: the log line for the Moon-edge blur gives the wings' share of the light to one decimal place, and leaves the wings out when they carry under half a percent: it said "0% in wings reaching about 20 px".
- HDR: the log and `hdr/report.json` (`moon_edge_check`) say how well each exposure run agrees with the others next to its Moon, after the correction for the Moon's blurred edge: percent high or low, by distance past the edge. An uneven correction there shows as a dark or bright ring around the black Moon. No picture changes.
- HDR: a new picture, `hdr/brightness_matching.jpg`, shows the smooth brightness correction each exposure run got in the merge, one tile per run on one scale: blue where the run was made brighter, red where dimmer. Haze shows as a gradient across the field. No other output changes.
- HDR: stacking the exposure runs takes about half the memory, 2.3 to 2.5 GB instead of 4.6 GB per worker for an 18-megapixel camera at full resolution, with the same results bit for bit. The number of workers now follows the free memory (1 or 2, unless `hdr.workers` is set), and the log warns when even one may not fit. When memory runs out in any stage, the error says so and what to do, instead of "a process in the process pool was terminated abruptly".
- HDR: the direction of the Moon's motion over the Sun is found from the prominences and other detail next to the limb, which must agree between the exposure runs. It used to be fitted from the few frames that align well on the corona, and could be tens of degrees off, so the runs placed by the Moon drifted off the Sun: doubled prominences, soft detail near the limb and faint arcs. New setting `hdr.moon_direction` (auto or fit). It needs the Moon's speed, so the observing site; otherwise, or where no detail shows, the old fit is used, with a warning when its speed disagrees with the ephemeris. Results change.

## 1.15.1

- `info` lists the options that only set one of the tool's settings for a run (`setting_flags`), so AstroProc edits them on its Settings tab, not the Run tab (#843). The options themselves are unchanged.

## 1.15.0

- **Eclipses photographed from a fixed tripod** (#317). The Sun drifts across the frame and the sky turns in the picture with the parallactic angle. The composite now fits the camera's angle two ways: a tracking mount (a steady angle with a slow drift) and a fixed tripod (the camera level, so the angle follows the Sun's or the Moon's parallactic angle). It uses the tripod when that fit's residual is at most 0.7 times the tracked fit's and the sky turned at least 3 degrees. The report's `camera_angle.mount` says which, and the composites and the time-lapse turn each picture with it. In the totality HDR, each link between two exposure runs starts ECC both from no shift and from phase correlation's shift. A link that turns by more than the sky can (0.3 degrees) is refitted as a shift alone, and a link that doesn't carry one run's Moon to the other's, within the Moon's own motion plus 3 px, is started again from the Moon's two places, or else left to the Moon's track. On a tracking mount the links come out as before. New checks: an annular eclipse on a tripod, aimed every 90 s with the Sun drifting up to 300 px between aims and the sky turning 30 degrees (clock within 0.1 s, camera angle within 0.03 degrees, the time-lapse's Sun within 0.3 px); and the totality HDR with the sky drifting 3.5 px a second (radiance within 0.1 % at every distance, each frame placed within 3.4 px at 1.5 lunar radii, median 0.6 px).

## 1.14.0

- **A lunar eclipse's smooth timelapse draws Earth's shadow between the photographs** (#320). Each moment's photograph is held for `timelapse.lunar_photo_hold` (0.15) of the gap on either side. In between, the shadow is drawn where the ephemeris puts it at that instant, from a model fitted to the photographs (`shadowmodel.py`): the sunlit Moon pixel by pixel, how much light is left at each distance from the shadow's axis in each colour, and each moment's overall brightness. Those frames are marked as rendered, and `timeline.json` and the report say how many. Before, each photo was held and dissolved into the next, so the shadow jumped. `timelapse.lunar_model` turns it off, and it is skipped without the camera's clock and angle. On the synthetic eclipse, fitted without a moment 58 % in the umbra, the model draws that moment within 3.3 % of the photograph (median), with its shadowed part 0.503 of the disc against 0.524.

## 1.13.0

- **The Earth's-shadow composite** (#319): a lunar eclipse's composite stage also writes `phases_shadow` (.tif, .jpg), every moment where the Moon was against the centre of Earth's shadow, north up and on one brightness scale, so the shadowed parts together draw the umbra's outline. `composite.lunar_shadow` draws the ephemeris umbra as a thin circle ("outline", the default), leaves it out ("plain") or doesn't make the picture ("off"). It needs the camera's clock and its angle on the sky, which the composite already finds; without them it is skipped with a warning. On the synthetic eclipse, the Moons brighten most steeply within 2.5 % of the umbra's radius, and none of the Moon just inside it is sunlit.

## 1.12.0

- **Short lenses and small discs** (#318, with astrocore 1.31.3). The phase composite on a Sun 60 px across now finds its Moon in the phases where it bites in, keeps the clock from the totality frames, and solves the camera's angle (within 1.5 deg on the synthetic eclipse; before, no phase showed its Moon and the angle wasn't found). The disc fits blur a small disc less (at most a tenth of its radius: `composite.smoothings`; its measured size was 7 % short, now 5 %). The composites draw a small disc at most 2.5 times its size (at least 120 px across) instead of `composite.disk_radius_px`, which only blurred it, and say so. Two changes that apply to every disc: the clock's refinement from the Moon's positions is made only when it is at least twice its own standard error (a small disc's Moon fits are tens of seconds of the Moon's motion apart, so a few seconds' shift is noise), and the camera's drift only when it is at least twice its standard error (else the angle is steady). Results change a little for large discs too: on the synthetic eclipse at its usual size, a 1.1 s refinement was within the scatter and is no longer made, so the clock is 0.2 s off the truth instead of 1.3 s and the phase pictures' names move by a second. The clock is refined only from at least 5 phases with a Moon fit (`composite.MIN_CLOCK_PHASES`); a short lens's 4 moved a right clock by 47 s on one platform. `composite_check.py --small` and `small_disc_check.py` are new checks.

## 1.11.0

- The blur of the Moon's edge is now measured where the runs' Moons overlap, and each frame's corona next to its Moon is corrected for it, so no dark ring hugs the black Moon where only one run has data there. `hdr.moon_edge_correction` (on by default) turns it off (#558).

## 1.10.2

- In the HDR merge, a run's weight is lowered where its stack speckles beyond its photon and read noise: near the top of its range, frames that disagree are kept pixel by pixel in different mixes. The report names such runs, and `hdr.save_run_maps` saves each run's measured excess (#556).

## 1.10.1

- HDR runs placed by time before the first or after the last aligned frame now follow the mount's drift past them, instead of keeping the nearest aligned frame's place (#468).

## 1.10.0

- HDR: the thin arcs just outside the Moon's edge in the corona are gone. Seeing and the optics blur the Moon's dark edge into the corona, so the corona just past each frame's Moon reads low, and a run with a longer exposure outweighed the shorter runs there. Each frame's weight now rises from 0 to full over a rim past its Moon's edge, so the merge takes that corona from runs whose Moon was elsewhere, and keeps it where no other run sees it. New setting `hdr.moon_rim` (default 0.012 of the Moon's radius; 0 turns it off). Results change next to the Moon.

## 1.9.3

- HDR: a run whose response was measured to compress near clipping now hands over to the next shorter run 0.1 below its knee, instead of at the knee. The knee is a median over the whole field, and the brightest part of the picture can compress earlier, so the merge gave weight to data already several percent low and drew a thin dark line along the handover, which the enhanced look shows. Results change wherever a run has a measured knee.

## 1.9.2

- HDR: the report's `moon_radius_rejected` now lists every Moon fit rejected for its radius, also when its refit from the neighbouring frames succeeds; it came out empty then.

## 1.9.1

- The time-lapse frames, the bead strips and the pictures read back for the composite and time-lapse work on any path ([#463](https://github.com/mayersjd/AstroProc/issues/463)), and a time-lapse video that can't be opened for writing stops with an error instead of writing nothing. Needs astrocore 1.27.36.

## 1.9.0

- HDR: new settings `hdr.edge_shape` and `hdr.edge_circle_radius`. With `hdr.edge_shape circle`, the corona fades out at one radius around the Sun, as far as the data reaches in its shortest direction (or `hdr.edge_circle_radius` lunar radii, if smaller), so no direction shows more corona than another. The default, `data`, fades where the data ends in each direction, as before.

## 1.8.0

- HDR natural look: new setting `hdr.natural_white_cap` (3.5). The white point is still the brightest pixels, but at most 3.5 times the inner corona's brightest (1.05 to 1.3 lunar radii). The brightest pixels are the chromosphere and prominences, from the shortest exposures, whose exposure factors are the least certain, so they could make the whole picture several percent brighter or darker. A set with a bright chromosphere or prominences now renders a little brighter and steadier; a corona without them is unchanged. 0 restores the old white point.

## 1.7.3

- HDR: in a run placed by time (too overexposed to fit the Moon), a frame's alignment to its run is used only when it agrees with the mount's drift: a rotation under 0.2° and a place within twice `hdr.moon_tol_px` of the drift's. Otherwise the frame is placed by the drift. Such alignments between saturated frames sometimes passed their correlation threshold with a rotation of degrees and a shift of tens of pixels, smearing the outer corona. The report lists them (`alignment.within_run_rejected`), with a warning.

## 1.7.2

- HDR: a Moon limb fit whose radius is more than 1 % off the other frames' is no longer trusted. It is refitted with the set's radius, starting from its neighbours' positions. A frame of a run that its Moon fit still places far off the run's steady drift is placed from that drift instead (method `moon+run`). Contact-run frames, where only a short arc of chromosphere shows, were sometimes placed tens of pixels off, blurring the prominences. The report lists the rejected fits (`moon_radius_rejected`), the frames placed from their run's drift (`alignment.moon_run_outliers`), and each run's worst offset (`alignment.moon_run_max_offset_px`), with a warning when that is large.

## 1.7.1

- **Fix** ([#47](https://github.com/mayersjd/AstroProc/issues/47)): a later stage run with `--overwrite` continues in the newest run folder, but the log said "new run folder; reusing earlier stages from" that same folder. It now says "continuing in <folder>; reusing its earlier stages". A run in a new folder logs as before. Text only: results are unchanged. Needs astrocore 1.27.35.

## 1.7.0

- The HDR exposure factors are now solved together from every pair of runs up to three exposure steps apart (least squares in log brightness), not chained from neighbour to neighbour, so one poorly measured pair no longer shifts every run beyond it; the report adds `pair_ratio_more`, `pair_residual` and `warnings`, and the run warns about a pair far off the joint solution or two ordinary shutter speeds that differ by more than 20 %

## 1.6.0

- The HDR alignment places the frames it can't align on the corona (often the runs near second and third contact) with the Moon's track at the ephemeris speed when the site is known (new `hdr.moon_speed`: `auto`, `fit` or lunar radii per second), instead of a speed fitted only to the frames aligned in mid-totality; the report gains the fitted and ephemeris speeds, the time span of the trusted frames and each Moon-placed run's spread

## 1.5.0

- New `hdr.moon_disk` for the black-Moon HDR pictures: `moon` (as before), `sun` (the black disk goes down to the solar limb wherever the stack has data there, from the frames near the contacts) or `prominences` (the same, only under prominences), so a prominence's base hidden by the Moon at mid-totality can be shown. The report's geometry gains `r_sun`

## 1.4.0

- The natural HDR corona now brings out streamers and loops a little (new `hdr.natural_local_contrast`, 1.5, over structures up to `hdr.natural_local_contrast_scale`, 0.15 lunar radii), with the same brightness at each distance from the Sun and no halo at the black Moon; 0 gives the plain tone curve as before

## 1.3.0

- The enhanced HDR corona is less grainy: where the noise per pixel is above the new `hdr.enhanced_denoise` (0.001 in log brightness), the image is smoothed just enough before the radial normalisation and detail steps, and small dark specks (pixels far below their 5 x 5 neighbourhood) are filled in before both looks. The enhanced pictures change in the faint outer corona; 0 turns the smoothing off

## 1.2.0

- The HDR corona no longer ends in a hard, ragged edge where the data stops (the telescope's image circle or the frame's border): around the Sun it fades out gradually, over `hdr.fade_edge` (now 0.25 lunar radii, was 0.04) inside a smooth line that follows how far the data reaches in each direction, so the noisy rim of the image circle is left out. Both looks and the timelapse's HDR frames change near the edge of the data

## 1.1.13

- The enhanced HDR corona no longer draws a bright ring along the black Moon: the radial normalisation is measured from the Moon's edge outward, and the detail filters see the corona's falloff continue into the disk instead of averaging only its dimmer side. The enhanced pictures change within about 5% of a lunar radius of the limb; elsewhere they are unchanged

## 1.1.12

- The HDR report's `dynamic_range` now runs from the brightest corona to the faintest corona clearly above the noise; noise around zero no longer sets the bottom (it could read tens of stops). Pictures are unchanged

## 1.1.11

- Split the lunar composite's render and layout step into smaller helpers. Pictures, warnings and log lines are unchanged (#104).

## 1.1.10

- Split the composite layouts (composite._layouts) into smaller helpers; the pictures are unchanged (#104)

## 1.1.9

- Split the pass that sorts frames by when they were taken into smaller helpers, with the same classes (#104)

## 1.1.8

- Split the composite's eclipse timeline step into smaller helpers, with the same results (#104)

## 1.1.7

- Split the command line into smaller helpers; what it runs and reports is unchanged (#104)

## 1.1.6

- Split the time-lapse runner into smaller helpers; output is unchanged (#104)

## 1.1.5

- Split the timelapse totality step into smaller helpers; output is unchanged (#104)

## 1.1.4

- The timelapse's timelines are built by smaller functions; no change in output (#104)

## 1.1.3

- The corona frames' alignment split into smaller functions, with the same results (#104)

## 1.1.2

- The lunar timelapse step split into smaller functions, with the same videos (#104)

## 1.1.1

- The inventory step split into smaller functions, with the same results (#104)

## 1.1.0

- Names each run's cover picture in `cover.json`: the HDR corona, the ring of fire or the eclipsed Moon, else the composite; needs astrocore 1.18.0 (#212)

## 1.0.8

- The warning for frames that can't be read names each file and why (an empty file, a copy cut short), from astrocore's `unreadable_warning` (#237).

## 1.0.7

- The frame record builds on astrocore's for add_note and time, keeping its own fields, so manifest.csv is unchanged.

## 1.0.6

- The package's description no longer names an old astrocore version (0.39); it points to the check in gearcheck.py, and requirements.txt names the same 1.1.8 as pyproject.toml and `info`. A test in `dev/tests/test_packaging.py` keeps them in step.

## 1.0.5

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs eclipseproc, for example `.venv\Scripts\python.exe -m eclipseproc run ...`, so it can be pasted as printed. Before, it started with a bare `eclipseproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 1.0.4

- **Fix** ([#98](https://github.com/mayersjd/AstroProc/issues/98)): `info` now lists the `session_start` and
`session_done` events a run sends, as the pipeline interface asks. Results are unchanged.

## 1.0.3

- **Fix** ([#17](https://github.com/mayersjd/AstroProc/issues/17)): bright corona signal survives Moon retries. A failed fit keeps its work luminance as float32, so calibrated values above float16's 65,504 limit stay finite when it is retried from a neighbouring frame. Retries also no longer round to half precision, so an alignment can change where that rounding affected the fit. Successful fits no longer keep work images they don't need.

## 1.0.2

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15), with astrocore 1.1.3): a later stage run with `--overwrite` into the newest run folder (`run --from calibrate --overwrite`, `timelapse --overwrite`) no longer crashes with `SameFileError` while reusing the earlier stages. Needs astrocore 1.1.3. Results are unchanged.

## 1.0.1

- **Phase composite: no smeared phases from sparse shooting.** When no frame was within `composite.stack_window_s` of a phase's time (a short burst, or one frame, every few minutes), the phase stacked the three nearest frames even when they were minutes apart; the Moon had moved between them, so its crescent smeared, its edge wasn't found ("Moon edge fit disagrees with the ephemeris"), and the camera clock and angle came out wrong (on the new sample eclipse, a burst of two every 10 minutes: the clock 49 s off and the angle fit 74 deg off; now 4 s and 0.3 deg). Such a phase now stacks only frames within twice the window of the nearest one (its burst, or that frame alone), and a burst that two phase times share makes one phase, not two. Results change only where a phase stacked frames more than a minute apart: `composite_check` and `annular_check` (frames every few seconds) are byte for byte as before; in `timelapse_check` (40 s bursts every 5 minutes) one phase stacked two frames of one burst with a frame 4.3 minutes later, and now leaves that frame out, so the camera clock found moves by 1.2 s and the timelapse's times with it. New `phase_groups_check`.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0; its own number readers (`_f` in `calibrate`, `hdr` and `composite`, `gearcheck._num`) are astrocore's `values`. No change in any result.

## 0.19.10

- **Long stage functions split**: `run_timelapse`, `run_composite`, `run_hdr`, `run_lunar_composite`, `run_ring` and `run_lunar` each call their numbered steps, now functions of their own. Nothing in any result changes.
- **Tests:** the HDR, phase-composite, timelapse, annular and lunar checks take `--keep DIR` (for `dev/compare_runs.py check`).

## 0.19.9

- **Near copies through astrocore**: the sigma-clipped masters (`calibrate.combine`), `manifest.csv` (`inventory.write_manifest`), reusing earlier stages (`sessions.reuse_earlier_stages`) and the half-resolution RGB (`imaging.superpixel_rgb`) are astrocore's. Kept as eclipseproc's own: `demosaic_bilinear` (scipy's borders, which differ from OpenCV's in the last bits), the contact sheets and `session.json` (their own layout and key order). Every result is unchanged. Needs astrocore 0.54.

## 0.19.8

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (the gear check again at a later stage, and the end of the run, are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.19.7

- **The gear check through astrocore**: `gearcheck.prepare` and `summary` are astrocore's `gearframes.prepare` and `summary` (shared with cometproc). `gear.json` and the messages are unchanged. Needs astrocore 0.49.

## 0.19.6

- **The same result every run with several workers**: the inventory's frames and the calibration masters (and their warnings) are listed in their own order, not the order the workers finish. One worker: unchanged.

## 0.19.5

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, as in every tool). After the inventory, `capture_advice.md` and `.json` beside `manifest.csv`: the partial phases' exposure (frames that clipped the Sun, or the Sun's brightest part low on the histogram, with the stops to add) and the totality bracket (its span in stops against the corona's 12 or so, the longest frame, the shortest one clipping the prominences). Nothing in any result changes. Needs astrocore 0.46.

## 0.19.4

- **Session health report** (astrocore 0.44's `health`): after the inventory, `session_health.md` and `.json` beside the manifest: cloud passing (the Sun dimming for its exposure in the filtered partial phases) and gaps of 20 minutes or more, in the log and the stage's outputs. Results unchanged. Needs astrocore 0.44.

## 0.19.3

- **Calibration check of the flats** (astrocore 0.43's `calcheck`): the calibrate stage checks each master flat a light group uses, its dust spots (named by where they are) and its date against the lights' (`calibration\plan.json`'s `calibration_check`, and the log); a flat from another day that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.19.2

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.19.1

- Fix: a site where the frames' eclipse couldn't have been seen (frames total or annular, the site partial or no eclipse there; usually home, with the trip to the eclipse not set) no longer drives the composite. Its clock fit, contacts, Moon positions and sky orientation put a corona frame in as a partial phase (rings), spaced the phases on the wrong times and left some Moons unfound. The site is now set aside with a warning (`report.json`'s `site_ignored`) and the composite and timelapse go on as with no site: camera times, the camera's view, no sky layout.

## 0.19.0

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site and the frames GPS matching; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.18.0

- Several saved sites (needs astrocore 0.38). When the settings' site is one of the saved sites, the frames' GPS picks the nearest saved site within 25 km (by name, with its own height and time zone); a locked site is always used, and a warning says so when the GPS is elsewhere. No saved site near: the first is used, with a warning to add the place in the Site tab. A site in the run's own settings is unchanged. `session.json`'s `site` says `"from": "saved site: NAME"`.

## 0.17.7

- Fix: a totality shot from a place the settings' site isn't (home site, trip to the eclipse) was reclassified as partial and the totality stage skipped. Now 5 or more corona (or ring-of-fire) frames outweigh the site's ephemeris: the frames win, with a warning that the site is probably wrong. A few stray frames still lose to the site.

## 0.17.6

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.17.5

- Settings are merged and written by astrocore.settings, not a copy of it. Settings, init-config files and the settings list are unchanged.

## 0.17.4

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.17.3

- Four helpers are astrocore's own instead of copies: `sessions.date_from_name`, `inventory.load_overrides`, `imaging.block_mean` and the demosaic's channel masks. Results unchanged; `info` still starts without numpy.

## 0.17.2

- Unused code removed: `frames.cfa_channel_masks`, `render.nconv_blur`, `timelapse._affine_inv`, and an always-1.0 expression in `align.py`. Results unchanged.

## 0.17.1

- The camera's "default" setup is now **locked** (astrocore 0.35): wording, `gear.json` (`how`: "camera locked") and tests.

## 0.17.0

- **The eclipse's measured image scale chooses the setup when no default is ticked**. A
  session from a camera with two or more telescope setups and none its default no longer pauses
  after the inventory with "no gear setup matches them". The Moon's (or the Sun's) radius gives the
  scale, and the nearest setup is used when it is clearly the nearest (within 35 %), recorded in
  `gear.json` (`how` "camera, then the image scale", `scale_pick` with the measured scale and the
  runner-up): after the inventory for a solar eclipse, after stage 3 (hdr) for a lunar one (by the
  group of frames with the most Moons). Two setups that fit about equally, none that fits, or no
  measurement pause there and list the setups with their scales. Sessions that match a default, a
  folder or a lens setup give the same results as before. Needs astrocore 0.33.

## 0.16.12

- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: one frame now reads "1 frame is", not "1 frame are"; a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. `gear.json` is
  written with astrocore's strict JSON writer. Needs astrocore 0.31.

## 0.16.11
- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. The shipped `eclipseproc_settings.json` says so, and leaves
  `general.timezone` unset so the shared site's time zone is used. Needs astrocore 0.27.

## 0.16.10
- **One flat scale for both greens**: a flat's colours are normalised by astrocore's
  `calibrate.flat_normaliser`, the two greens sharing one scale, as deepskyproc, cometproc and
  astrocore's video flats do. Before, each green had its own, which erased a sensor's difference
  between its greens from the flat and left it in the lights (synthetic, a second green 2 %
  brighter: 1.020 then, 1.000 now; `calibration_check` checks it).
- On the 2024 eclipse the change is small: the ISO 100 flats' greens differ by 0.09 %, so the
  calibrated greens move by +0.08 % (first) and -0.06 % (second); the other colours are unchanged.
  The Sun frames' own green difference (the second 1.2-1.6 % below the first, not in the flats:
  most likely the orange Sun's crosstalk, not the sensor's gain) is untouched by either scaling.
- Run the calibrate stage again to use it: a later stage that reuses an earlier run's calibration
  keeps that run's masters.

## 0.16.9
- **On astrocore's basics** (astrocore 0.16), outputs unchanged:
  - disc and limb finding (`disks.py`) moved to astrocore, for solarproc and lunarproc too;
  - `--json` events are astrocore's reporter (strict JSON: a NaN is written as null);
  - archival run folders (stamping, choosing the folder, finding earlier stages' results) are
    astrocore's, with eclipseproc's own stages;
  - the image writers (16-bit TIFF, JPEG, float TIFF) are astrocore's;
  - frames are read with astrocore's readers: the EXIF (with the GPS position), the raw mosaic and
    the half-resolution image built from it. Checked on four of the 2024 eclipse's raw frames
    (1/4000 s, 1 s, a filler frame, a dark): EXIF, images, saturation masks and each frame's
    measurements identical. Canon CR3 and Fuji X-Trans raws now read too, as astrocore reads them
    (not yet tried on an eclipse);
  - worker pools are astrocore's (`workers.pool`), with eclipseproc's test hook.
- **Stays in eclipseproc for now:** finding eclipse sessions, each frame's analysis, and
  calibration. Calibration differs from astrocore's in one way that changes results: eclipseproc
  scales a flat's two green channels separately, astrocore together. Which to keep is a decision
  for the shared video flats (roadmap).

## 0.16.8
- **The ephemeris is astrocore's** (`astrocore.sunmoon`, astrocore 0.15): `ephem.py` moved there
  unchanged and is gone from eclipseproc. With ΔT held at 69.2 s every function gives exactly the
  same answers as before.
- **ΔT for the eclipse's date** instead of a fixed 69.2 s (right for 2024 only): measured values
  from 1900 to now, published expressions outside. For 2024-04-08 it is 69.16 s, so the contact
  times move by 0.05 s; for an eclipse decades away from 2024 they would have been off by seconds
  to minutes before.
- **Tests:** the annular check measures the Moon's direction in the timelapse only where the Moon's
  centre is at least 0.3 of the Sun's radius from the Sun's. Near greatest eclipse a thin crescent
  pins the Moon's centre to a few pixels across its path: with the new ΔT one such frame of the
  partial-only eclipse measured 4.5 deg off (limit 2.5) although it rendered the same as before
  (largest difference 35 levels on 32 pixels). Now 0.9 deg at most.

## 0.16.7
- **Focal length per frame** (`focal_lengths.csv` in the session folder: frame, class, time, body,
  radius, the limb's arc and scatter, apparent radius, image scale, focal length). A solar
  eclipse's from the Sun's radius in each partial, contact or annular frame (measured while the
  inventory reads the frame, about 0.45 s each); a lunar eclipse's from the Moon's radius in each
  frame (stage 3), after the composite, which finds the camera clock: the Moon's apparent size is
  worked out from the site at each frame's time (it grows by up to 1.7 % as the Moon climbs). A
  summary (`frame_focal`) in `gear.json` and `session.json`; a change of more than 1 % over the
  session (5th to 95th percentile) is a warning, not a pause (`gearcheck.FOCAL_DRIFT_TOLERANCE`).
- **The limb, precisely** (`disks.limb_circle`). `fit_discs` finds the disc by thresholding the
  whole frame at one level, so on a soft, limb-darkened limb its radius moves with the exposure
  and the haze: on 20 of the 2024 eclipse's frames it scattered by ±3 % (1/400 s frames larger
  than 1/640 s ones). Now the limb is where the brightness is half-way between the disc just inside
  and the sky just outside, in each 5° wedge (rays averaged), and a circle through those points
  gives the radius. A frame counts when that was found over 180° of the limb or more (a deep
  crescent's cusps pull it out) with its points within 0.4 % of the circle (haze), and for the Moon
  nothing saturated (a bracket's long exposure blooms the limb): the 2024 frames that count agree to
  0.35 %, against 6.9 % before. The inventory's image scale (when it comes from the Sun) is the
  median of these too.
- The lunar report keeps each frame's measured Moon radius (`frame_radii`).
- Tests: new `tests/frame_focal_check.py`; both synthetic eclipses can change focal length partway
  (`focal_step`).

## 0.16.6
- Frames from another day in an eclipse's folder. The inventory took the eclipse to last from the
  folder's first light frame to its last, so with Sun frames from a week later in the folder, the
  darks shot after the eclipse (at the partial frames' exposure) counted as taken during it and
  became "faint" partial frames, and the week-later frames themselves were partial phases. Now
  the light frames are split into outings (more than 12 hours apart, `inventory.OUTING_GAP_H`);
  the eclipse's outing is the one at an eclipse (from the camera date, any time zone), else the
  one with corona or ring-of-fire frames, else the biggest; light frames from the others become
  `other` (left out of every stage, with a note and a warning; give one a class by hand to use
  it). Calibration frames from other days are kept. Solar and lunar.
- Frames in a `darks`, `flats` or `bias` folder are never turned into eclipse frames by when they
  were taken. Before, only those whose pixels disagreed with the folder (and so carried the
  "class from folder name" note) were protected; a dark in a darks folder could still become a
  faint partial.
- Tests: new `tests/mixed_dates_check.py` (fails on 0.16.5: 8 darks became partial frames).

## 0.16.5
- Mirroring check. The composite fits the camera's angle both mirrored and not, as before, and now
  records how clearly one wins (`camera_angle.mirroring` in `composite/report.json`, and the log).
  The eclipse decides when the wrong fit is at least 3 times and 2 degrees worse
  (`composite.MIRROR_RATIO`, `MIRROR_MIN_DEG`): a partial-only eclipse, the edge of the path, and
  nearly every lunar eclipse (Earth's shadow). A central total or annular eclipse can't tell (the
  Moon crosses near the Sun's centre, nearly a straight line, and a mirrored line looks like a
  turned one: the real 2024 eclipse frames fit within 0.3 degrees either way). Then the
  gear setup's Mirrored box decides, instead of the slightly better fit (still used with no setup).
- Gear check after stage 4 (composite): clearly mirrored pictures on a setup not ticked Mirrored
  pause (exit 3, `review_needed`, continued with `--from timelapse ... --gear-confirmed`); clearly
  unmirrored ones on a setup ticked Mirrored only warn. Recorded in `gear.json` (`mirroring`) and
  `session.json`.
- A run that starts at a later stage (`--from ...`) now always checks the gear file as it is then,
  so a setup fixed in the Gear tab counts (before, it re-checked only when `--gear-setup` changed).
  Disagreements confirmed in an earlier run stay confirmed.
- Tests: new `tests/mirror_check.py`; both synthetic eclipses can be shot mirrored
  (`eclipse_sim.Sim(mirrored=True)`, `lunar_sim.LunarSim(mirrored=True)`).

## 0.16.4
- The observing site from the frames' own GPS (phones, cameras with GPS): when no site is set,
  the session's frames give it (the median of a sample), and the run says so. When a site is set
  and the GPS is more than 25 km from it, the settings' site is kept and the run warns, with the
  distance. `general.site_from_gps`: `auto` (default), `prefer` (the GPS wins), `off`. Each
  session's `session.json` records the site used and where it came from (new `site.py`).
- `frames.read_exif` reads the GPS position; the frame records keep only their own fields (a
  camera that recorded GPS would otherwise have stopped the inventory).
- New test `tests/site_gps_check.py`.

## 0.16.3
- Solar eclipse sessions are found by their frames' dates too, not only by "eclipse" in the
  folder name: any folder whose frames were taken during a solar eclipse (seen anywhere on Earth,
  from the ephemeris; within 17 h, since the camera's time zone isn't known yet) and show the Sun,
  a bright disc, ring or crescent on a dark sky. A folder whose path says sun, solar or eclipse
  needs only the dates. Ordinary daylight photos and night-sky frames from the eclipse day are
  left alone. `general.solar_by_date` (on) turns it off.
- A folder found by its frames' dates (solar or lunar) may keep them in subfolders named like a
  session's parts (lights, darks, flats, bias ...), which then belong to it.
- New `ephem.solar_eclipse`: whether, and when, a solar eclipse happens anywhere on Earth (no site
  needed). New test `tests/solar_date_check.py`.

## 0.16.2
- New `list` command (every solar and lunar eclipse a run would process, with the newest run
  folder of each; `--json`: an `items` event) and `--only ID` (repeatable):
  `"Solar Eclipse/2024-04-08"` (the results folder's name), or `"Lunar Eclipse"` for every one
  of a kind. AstroGUI's *Choose…* button uses them (`info.choose`).

## 0.16.1
- The tests run on Windows: `run_all_tests` no longer skips eclipseproc there. Their stand-in raw
  readers, and the tables of synthetic frames they read, reach every worker process
  (`tests/_spawn.py`, `ECLIPSEPROC_TEST_READERS`); workers start fresh on every system, as on
  Windows (`ECLIPSEPROC_TEST_START=fork` for the old way). Noise seeds come from `zlib.crc32`
  instead of `hash()` (which differs between processes). Video, GIF and CSV files the tests read
  are closed before their temporary folders are deleted (Windows can't delete an open file), and
  a manifest path is no longer split on `/`.
- Every stage makes its worker pools in one place, `eclipseproc.workers.pool`, whose workers run
  a set-up step as they start (the tests' readers). Results are unchanged.

## 0.16.0
- The gear comes only from the shared gear file (`_tools\astro_gear.json`, AstroGUI's Gear tab),
  read through astrocore 0.7 or later (`astrocore.gear`; `info.requires`). The setting
  `camera.pixel_um` is gone; an older settings file that still has it, or any camera/optics
  section, is ignored with one warning.
- `--gear-setup SETUP` (default `auto`: matched per session by folder, lens focal length or the
  camera's default setup) and `--gear-confirmed` on `run` and every stage command.
- Gear check, recorded in each session's `gear.json` (and under `gear` in `session.json`):
  - right after the inventory: the frames' EXIF (camera model, lens focal length) against the
    setup, and the image scale measured from the eclipse against the setup's: the Moon's radius
    during totality or annularity, else the Sun's fitted in partial phases;
  - lunar eclipses, after stage 3 (hdr): the Moon's radius for each lens or telescope used.
  More than 10 % apart pauses like a review (exit 3, `review_needed` ending with the command that
  continues: `--from <next stage>`, the `--gear-setup` used, `--gear-confirmed`), and the message
  gives the effective focal length the measurement implies. Continuing skips finished sessions and
  carries on in the same run folder. An older run folder is checked from its summary's Moon radius
  when a later stage is run on it. With no gear file or no setups the run carries on from EXIF and
  the built-in camera list, and says so.
- `inventory.moon_sd_arcmin` is gone too: the Moon's and the Sun's apparent sizes come from the
  ephemeris (at the site if set, else geocentric). `summary.json` `plate_scale` holds the measured
  scale (`arcsec_per_px`, `measured_from`, `body`) and, after the gear check, the implied focal length.
- The frames' EXIF lens focal length is read (`focal_mm` in manifest.csv).
- Partial-only eclipses: the Sun's radius measured in the inventory also seeds the composite's
  disc fit (it was a guess from the frame height).
- Tests: new `tests/gear_check.py`; every test points `ASTRO_GEAR` at a file of its own
  (`tests/_testenv.py`, and `tests/conftest.py` for pytest), so the gear file on the computer never
  changes the results.

## 0.15.2
- Every run writes its own folder stamped with the date and version, the first run too:
  `2024-04-08_processed-<date-time>_v0.15.2` (it used to go in the plain `2024-04-08` folder,
  which still counts as the oldest run). `--out DIR` still writes its first run to `DIR` as
  named. Results are unchanged.

## 0.15.1
- A lunar moment's stored radiance (`lunar.load_store`) is closed as soon as it is read. numpy
  keeps an `.npz` file open until it is garbage-collected, and Windows can't move or delete an
  open file. Results are unchanged.
