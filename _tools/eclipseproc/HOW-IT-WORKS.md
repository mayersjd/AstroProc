# How eclipse processing works

This page explains the methods behind [eclipse processing](README.md): what each step does, why it
is done that way, where the method comes from, and which test checks it. It is for readers who want
to know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings).

The tests render synthetic eclipses from the ephemeris, with every drift, haze change and shutter error
known, and run the real tool on them [[1](#ref-eclipseproc-eclipse_sim)].

## The ephemeris

Every step that needs to know where the Sun and the Moon were uses astrocore's built-in ephemeris. It
has the main terms of VSOP87 for the Sun and of ELP-2000/82 for the Moon, as Meeus gives them. ΔT comes
from measured values and the expressions of Espenak and Meeus [[2](#ref-meeus1998-ch25-32-47), [3](#ref-espenak2006), [4](#ref-astrocore-sunmoon)]. For a lunar eclipse,
Earth's shadow is enlarged for the atmosphere by the rule NASA's eclipse pages have used since 2014,
calibrated on crater timings by Herald and Sinnott [[5](#ref-herald2014), [6](#ref-astrocore-sunmoon-shadow_k)].

During a solar eclipse from 1980 to 2060 the Moon is moved to where JPL Horizons puts it relative to the
Sun, from a table made once with Horizons for every eclipse in those years. Meeus's terms leave the Moon up
to 15 arcsec off, which makes the contacts up to half a minute late; with the table they are within 2 s of
NASA's published ones on the central line of three eclipses [[7](#ref-astrocore-sunmoon-eclipse_moon), [8](#ref-espenak1999), [9](#ref-espenak2004-tab05), [10](#ref-espenak-ase2005)].

The test compares contact times for a site on the 2024 path with published values: each within 3 s,
totality's length within 5 s, magnitude and obscuration within 0.005. Lunar eclipses' contacts are
checked within 60 s and their umbral magnitude within 0.01 [[11](#ref-eclipseproc-ephem_check)].

**Why.** The clock, the camera's angle, the phase pictures and the image-scale check all compare the
photographs with where the Sun and the Moon were. A built-in ephemeris runs with no network and no extra
package. Its accuracy, seconds of time, is far finer than any of those comparisons need. The alternative,
JPL Horizons [[12](#ref-giorgini1996)], needs the internet; astrocore uses it where it is reachable for the apparent
sizes, and the built-in values otherwise [[4](#ref-astrocore-sunmoon)].

## Finding the sessions

A folder whose name has "eclipse" and not "lunar" is a solar eclipse session. Any other folder is one
when its frames were taken within 17 hours of a solar eclipse and show the Sun: a bright disc, ring or
crescent on a dark sky [[13](#ref-eclipseproc-sessions-find_sessions)]. A lunar eclipse session is any folder of short exposures, 8 s or
less, taken during a lunar eclipse [[13](#ref-eclipseproc-sessions-find_sessions)]. The tests find a folder named "Sun" and one named
"Backyard" by their dates, and leave daylight photos, that night's deep-sky frames and the Sun a week
later alone [[14](#ref-eclipseproc-solar_date_check)]. A deep-sky folder and a Moon folder from other nights aren't taken as a
lunar eclipse [[15](#ref-eclipseproc-lunar_check)].

**Why.** People keep eclipse photos under many names, and the ephemeris knows every eclipse, so the
date and the picture are a surer sign than the folder name. The 17 hours allow for a camera clock in
any time zone. Checking that the frames show the Sun keeps daylight photos from the same day out.

## Sorting the frames

Folder names come first: a folder named like `bias`, `dark` or `flat` sets the class. Then each frame's
own picture decides [[16](#ref-eclipseproc-inventory-classify_single)]:

- **totality:** a bright region around a dark disc, the corona around the Moon;
- **bias or dark:** nothing above the noise, with a peak under 8 times the pixel noise; 1/2000 s or
  shorter is bias;
- **flat:** an evenly lit frame, or a soft-edged lit image circle;
- **contact:** a light frame within 10 s inside, or 20 s outside, either end of totality;
- **partial:** any other light frame.

Light frames from another outing in the same folder, such as the Sun a week later, are set aside as
`other`: the lights are split wherever 12 hours pass with none, and the eclipse's run is kept
[[17](#ref-eclipseproc-inventory-set_aside_other_days)]. The type, total or annular or partial only, comes from the site's ephemeris when it is
known. Otherwise the frames decide: a ring whose outer edge is as sharp as its inner one is the ring of
fire, the Sun's own limb; one that fades outward is the corona [[18](#ref-eclipseproc-inventory)].

The tests sort 87 synthetic frames at an APS-C camera's size and check every class, the exposure runs,
a soft frame and a hand override [[19](#ref-eclipseproc-synthetic_check)]. A test of Sun frames from other days keeps only the
eclipse's [[20](#ref-eclipseproc-mixed_dates_check)].

**Why.** The corona is the one thing that sets totality apart, and its shape, a bright ring around a
dark disc, is easy to find at any exposure. Contact frames are timed from totality because the diamond
ring and Baily's beads come seconds either side of it.

## Calibration

Masters are sigma-clipped means at 3 sigma, made in two streaming passes from at most 64 frames: bias
per ISO, dark per ISO and exposure, flat per ISO. Flats are scaled per colour to 1 at the 95th
percentile of their local means, so that noise doesn't tint a faint flat [[21](#ref-astrocore-calibrate-flat_normaliser)], and where they fall below 10 % of that is outside the image circle. A light gets a dark of
its ISO and exposure within 15 %, else bias plus dark current scaled from the nearest dark, else bias
alone [[22](#ref-eclipseproc-calibrate)]. The test checks the masters against a known bias, dark current and flat, and that the
flat-fielded field is flat within 3 % [[23](#ref-eclipseproc-calibration_check)].

**Why.** The same reasons as for deep sky: the bias and dark current add a signal of their own, and the
flat evens out vignetting [[24](#ref-berry2005)]. For a corona that matters more than for most targets: the corona's
brightness falls a thousandfold from the limb outward, and vignetting would read as a corona fainter
on one side.

## The HDR corona

The corona's brightness falls from the limb outward by more than any single exposure records, so it is
photographed as a bracket of exposures, and the brackets are merged into one linear image [[25](#ref-eclipseproc-hdr)].

### Aligning on the Sun

The Moon moves against the Sun through totality, so frames are aligned on the corona, not the Moon
[[25](#ref-eclipseproc-hdr)]. Each frame gets a small registration image in log brightness, band-passed, with the
Moon, saturated pixels and noise masked by normalised convolution, so masked edges make no false
features [[26](#ref-eclipseproc-align-reg_image), [27](#ref-knutsson1993)]. Frames are aligned to their own exposure run, and runs to their
neighbours, by coarse-to-fine ECC for shift and rotation [[28](#ref-eclipseproc-align-solve), [29](#ref-evangelidis2008)]. The Moon's straight-line
track and the field's rotation are then fitted from the trusted frames. A frame that disagrees with the
Moon's predicted place, or that ECC couldn't align, is placed by the Moon's track; a run too overexposed
for either is placed by time between the frames around it [[28](#ref-eclipseproc-align-solve)].

The track's speed comes from the ephemeris when the site is known; its direction comes from the picture
(`hdr.moon_direction`). One frame of each run is placed by its Moon for every direction, 4° apart, and each
time the detail just outside the limb, out to 1.12 lunar radii, is correlated between all pairs of runs:
each frame's brightness over its own smoothed surroundings, which leaves prominences and the inner corona's
fine structure. The best direction is refined together with the field's rotation. It is used only when it
stands clearly above every direction more than 25° away; then each frame whose Moon is fitted is placed by
that track [[30](#ref-eclipseproc-align-limb_direction)].

The partial phases give the direction too: the Moon's place beside the Sun in six of them shows the camera's angle on
the sky, and the ephemeris the way the Moon goes [[31](#ref-eclipseproc-composite-moon_direction)]. When both are
there, they are compared [[32](#ref-eclipseproc-hdr-choose_direction)]:

- **They agree,** to 0.002 lunar radii at the limb between the first exposure and the last: the partial phases' is used.
- **They differ:** the corona decides. Up to three frames of each run are placed by each of the two directions. Patches
  of the corona's fine structure, all round the Sun and further out than the limb's search looks, are then looked up
  from one run in another, and a steady shift and turn are fitted to how far they moved. The direction that leaves less
  of this drift is used, and the log gives both numbers.
- **The corona can't tell,** because too few patches are found or the drift's error is more than a quarter of what
  separates the two: the partial phases' is used, and the log warns.

Without partial phases the limb's direction is used alone. Without a clear direction at the limb, it is fitted to the
aligned frames; when their speed is more than 15 % off the ephemeris, their direction can't be trusted either, and the
partial phases' is used [[31](#ref-eclipseproc-composite-moon_direction)]. The log warns when that can't be had.

**Why.** The frames aligned well on the corona can span a small part of totality, and then the direction
fitted to them is loose. Every run placed by the track drifts off the Sun with it, by more the further it is
in time, which doubles prominences and leaves arcs where runs hand over. Aligning short and long exposures
directly doesn't settle it, since they share only the smooth corona. Detail at the limb stands still on the
Sun and shows in most exposures, and with the speed known only the direction is left to find. In the test, features
at the limb wander by more than 4 px between runs with the direction 30° off, and by under 1 px with the
one found; in a corona without detail, none is claimed [[33](#ref-eclipseproc-moon_direction_check)].

A direction that stands out at the limb can still be wrong by some degrees: anything there that doesn't stand still on
the Sun, such as glare, pulls the search with it. The camera's angle on the sky has no such weakness, and gives the direction
within 0.3° in the test [[34](#ref-eclipseproc-composite_check-3)], so it comes first. A camera turned between the partial phases
and totality spoils it, and nothing in the phases shows that. The corona does: it stands still on the Sun, and what
misled the limb's search is left out of the patches. In the test, with detail at the limb that moves 7° another way, the
corona by the limb drifts by more than 3 px from the first run to the last with the limb's direction alone, and by under 1 px
with the one chosen, also with a camera turned by 15° after the partial phases [[35](#ref-eclipseproc-direction_choice_check)].
Fitting the drift in every eclipse and correcting it would need neither source, but a corona that shows too little
detail would then be placed by noise. Between two directions, only which one is nearer has to be seen.

The Moon's radius hardly changes during totality, so a limb fit whose radius is more than 1 % off the
median of the others has found something other than the limb. It is refitted with that radius, from
its neighbours' positions [[36](#ref-eclipseproc-hdr-odd_radius_fits)]. A frame of a run that its Moon fit still
puts more than twice `hdr.moon_tol_px` off the run's steady drift is placed from that drift instead
(method `moon+run`); this needs three frames of the run that agree [[37](#ref-eclipseproc-align-_run_outliers)].

**Why.** In the shortest exposures at second and third contact only an arc of chromosphere shows. A
circle with a free radius fitted to a short noisy arc can come out several percent too small or too
large, its centre shifted to match, and still fit the arc well. The test fits arcs of 70 to 100°: free
fits are off by up to 8 % in radius and 8.7 px across the arc, fits held to the known radius by under
1.5 px [[38](#ref-eclipseproc-moon_radius_check)]. Along the arc the centre stays less certain, and a prominence
can pull it by a few pixels. Neighbouring frames of a run share the mount's pointing to within a pixel or
two, so the run's drift places such a frame. The test offsets three frames of a run by 8 to 30 px, and
the drift places them within 0.5 px of the truth [[38](#ref-eclipseproc-moon_radius_check)]. The alternative, a radius within 15 % of the size the gear file
predicts, allows for a focal length that is only roughly known, but not for a fit that finds the wrong circle.

Each frame's Moon centre is then refined at the frame's own resolution, before the frames are placed
and stacked (`hdr.moon_refine`) [[39](#ref-eclipseproc-hdr-refine_moon_centre)]. Around the limb, in 120 sectors of
8 rays each, the dark edge is where the sector's profile crosses half way from the Moon's level to the
corona's just outside; a circle of the fitted radius is fitted to those points, dropping sectors that
disagree, such as prominences. A frame whose coarse fit came from
a neighbour's position is refined the same way: it is a short exposure, so it needs it most. A frame's refined centre is used only when at least half the sectors
give an edge, they scatter by under 0.6 % of the radius, and the centre moves by under 3 % of it. Every
fitted frame of a run then moves by the run's median refinement, when at least half of the run's frames
were refined [[39](#ref-eclipseproc-hdr-refine_moon_centre)].

**Why.** The coarse fit runs on a grid 4 to 8 times coarser than the frame, where a bright chromosphere
on one side pulls the circle toward it. A centre a few pixels off puts the dark edge farther out than
fitted on one side and closer in on the other, so the Moon masks and the correction for the blurred
edge come out too small on one side and too large on the other, and a frame placed by the Moon is off
by as much. The half-way point needs no slope, so it holds in short exposures, where the corona next to
the Moon is faint and the steepest rise lands on noise. In the test, with a blurred edge, a bright
chromosphere arc and a prominence, coarse fits 5 to 6.5 px off are refined to within 0.3 px, and a
frame whose corona is only three times its noise to within 0.6 px [[40](#ref-eclipseproc-moon_centre_check)]. A
run's frames share the coarse fit's bias, while each frame's own refinement carries its noise, so the
run's median is the better estimate for each of them. The alternatives were to fit the blur of the
Moon's edge in sectors around the limb, which would absorb an off-centre Moon without finding it and
leave frames placed by the Moon where they were, or a per-run offset fitted from the overlap between
runs, which needs runs to overlap on every side of each Moon.

In a run placed by time, each frame's alignment to the run's middle frame is used only if it agrees
with the mount's drift between the two frames' times: a rotation under 0.2° and a place within twice
`hdr.moon_tol_px` of the drift's. Otherwise the frame is placed by the drift
[[41](#ref-eclipseproc-align-_within_plausible)]. **Why.** Such runs are overexposed over most of the frame,
with only faint structure outside, and ECC between them can pass its correlation threshold with a
rotation of degrees and a shift of tens of pixels. The field turns by a small fraction of a degree in a
run's few seconds, and the drift is known from the aligned frames around it. The test gives two frames
of a time-placed run alignments 0.8° and 2.2° off: both are set aside, and every frame of the run lands
within 0.01 px of the truth [[42](#ref-eclipseproc-within_run_check)]. Before the first aligned frame or after the
last, the drift is carried on along a straight line fitted to the aligned frames in the 20 s at that end; holding the end frame's place instead put a run 5 s away 2.6 px off. The test places
runs 5 s before and after the aligned frames within 1 px [[42](#ref-eclipseproc-within_run_check)].

**The turn of long exposures.** A run placed by time takes its rotation from the field's steady turn, measured on
the frames that show the Moon, and only the shift of each frame is fitted [[43](#ref-eclipseproc-align-_within_steady)]. **Why.**
A long exposure's inner corona is saturated, and the faint outer part holds too little detail to fit a turn. In
the test, frames of a faint run fitted freely are turned by more than 0.02° too much; with the mount's turn, every
frame is within 1.5 px of the truth over the whole picture [[44](#ref-eclipseproc-within_run_check-steady)].

**On a fixed tripod.** The Sun crosses the frame by tens of pixels between runs. So each link between two
runs starts ECC both from no shift and from phase correlation's shift and keeps the better match. A link
that turns by more than the sky can, 0.3°, is fitted again as a shift alone. A link must carry one run's Moon to
within the Moon's own motion, plus 3 px, of the other run's Moon; otherwise it is started again from the
two places of the Moon, or the run is left to the Moon's track [[45](#ref-eclipseproc-tripod-links)]. **Why.**
Between a short and a long exposure that share only the smooth outer corona, a large shift can be fitted
as a shift and a turn of a degree or two about the picture's corner. The Moon moves against the Sun by
less than a pixel a second, so its place in each frame bounds the link. The test lets the sky drift
3.5 px a second and turn 15° an hour: the merged corona is within 0.1 % of the truth at every distance, and
each frame is placed within 3.4 px at 1.5 lunar radii, half of them within 0.62 px
[[45](#ref-eclipseproc-tripod-links)].

The test recovers the Moon's speed within 0.08 px/s and the field's rotation within 0.0012°/s, and
places one run by time [[46](#ref-eclipseproc-hdr_check)].

When the site is known, the track's speed comes from the ephemeris, with its direction still fitted
(`hdr.moon_speed`) [[47](#ref-eclipseproc-align-_track)]. The speed is the change of the Sun-Moon separation over two minutes around
the eclipse's maximum, seen from the site, in lunar radii per second, times the Moon's measured radius
[[48](#ref-eclipseproc-hdr-moon_speed_px)]. The report gives both the fitted and the ephemeris speed, the time span of the trusted frames,
and how far apart each Moon-placed run's frames put the same point [[47](#ref-eclipseproc-align-_track)].

**Why the ephemeris speed.** The track places every frame that ECC couldn't align, often the runs near
second and third contact, which supply the prominences and the innermost corona. When the trusted
frames span only part of totality, the fitted speed is the least certain part of the track, and its
error grows with the time to the frames placed by it. The test fits trusted frames over 20 s with
0.3 px of noise: 100 s away the fitted track is off by 1.5 px, the track at the true speed by under half
that [[49](#ref-eclipseproc-align_track_check-check_track_speed)]. The Moon's limb fits themselves are within 0.1 px of the synthetic scene's truth, and the HDR test checks every frame's placement against the true geometry: median under 0.5 px, none over
2.5 px [[50](#ref-eclipseproc-hdr_check-2)]. The alternative, `fit`, needs no site, and is what runs without one.

**Why.** In log brightness, a different exposure only adds a constant, and the ECC criterion ignores
a change of level and contrast between images, so frames of very different exposure line up [[29](#ref-evangelidis2008)].
Masking by normalised convolution keeps the saturated core and the Moon's edge from pulling the
alignment. The common alternative is Druckmüller's phase correlation [[51](#ref-druckmuller2009)], which finds rotation
and scale as well; it has been described as needing its starting parameters set by hand, so it is hard
to run without a person [[52](#ref-arxiv2507.17670)]. The Moon's track is a check that costs nothing, since the Moon moves
in a straight line at a steady speed over a few minutes.

### Stacking each exposure run

Each run is stacked at full resolution as a sigma-clipped (`hdr.clip_sigma`, 2.5) weighted mean of its
warped frames. Pixels that were saturated, outside the image circle or behind the Moon in that frame are
left out. Each frame is scaled to the run's middle frame first, for haze, and its weight tapers as its raw
level nears clipping. Past the Moon's edge and a margin (`hdr.moon_margin_px`, 4 px), a frame's weight
rises smoothly from 0 to full over a rim (`hdr.moon_rim`, 0.012 of the Moon's radius)
[[53](#ref-eclipseproc-hdr-moon_rim_weight)]. Rejection only acts where at least 3 frames are usable, and never tighter than
the expected photon and read noise [[54](#ref-eclipseproc-hdr-_stack_run)].

**Why.** Leaving out what the Moon covered in each frame keeps a dark crescent from forming along the
limb as the Moon moves. Seeing and the optics blur the Moon's dark edge into the corona, so the corona just past
each frame's Moon reads low, and a run with a longer exposure outweighs the shorter runs there in the
merge. Without the rim weight, each run then leaves a thin dark arc along its Moon's edge. In the test, a
run 4 times longer than its neighbour leaves an arc more than 2 % deep without the rim weight and under 0.7 % with it
[[55](#ref-eclipseproc-moon_rim_check)]. Lowering the weight lowers the run's count there, so the merge takes the
corona from runs whose Moon was elsewhere, and still keeps it where no other run sees it, as at the base
of a prominence. A wider margin would instead leave nothing there. Measuring the blur in each frame
would fit the rim to the night, but the Moon is fitted on the coarse alignment grid, where the blur spans
only a pixel or two. Thin cloud changes a frame's brightness by tens of percent within a run, and
without the haze scaling the dimmest frames decide where the others saturated, which draws wavy lines
along brightness contours. Keeping the rejection at the noise level stops it from cutting into real
gradients.

The stacking holds about ten full-size colour pictures at once, so it is the stage that needs the most memory: about
2.8 GB per worker for an 18-megapixel camera. The arithmetic goes in blocks of 64 rows, and the number of
workers follows the processor and the free memory unless `hdr.workers` sets it [[56](#ref-eclipseproc-hdr-stack_workers)]. The runs with
the most frames start first, so that none of them is left to one worker at the end.

**Why.** Worked out on whole frames, each step of the arithmetic makes a temporary picture of its own, and
the peak in the test's scene is 235 bytes per pixel. In blocks of rows it stays under 150, and the files are the
same bit for bit, whatever the size of the blocks [[57](#ref-eclipseproc-stack_memory_check)]. The alternative, reading every frame again for each band of the picture, as
the deep-sky and comet stacks can [[58](#ref-astrocore-stack-stack_memory)], needs less still but takes longer for every band.

Where no other run sees the corona just past a run's Moon, the rim weight can't help, and the merge
keeps the low data there. So the blur itself is measured where one run's frames see the corona next to
their Moon and another run's frames see the same corona clear of theirs (at least 0.04 lunar radii away).
The ratio of the two, by distance from the first frame's Moon edge, is fitted with a Gaussian core,
exponential wings and a shift for a fitted edge that falls short of the dark one. Each frame's corona next
to its Moon is then divided by the fraction of it the blurred Moon leaves, never by less than 0.4
(`hdr.moon_edge_correction`) [[54](#ref-eclipseproc-hdr-_stack_run)]. In the test, with a 3 px core and 8 % of the light in wings
6 px wide, the corona just past the margin, where only one run has data, reads more than 8 % low without
the correction and within 2.5 % with it [[59](#ref-eclipseproc-moon_edge_check-runs)]. Where the runs' Moons never overlap that way, nothing is
corrected, and the log says so.

**Why.** Without it a thin dark ring hugs the black Moon wherever only rim data exists. Growing the black
disk over that band would hide real inner corona, and filling it from farther out would make it up.

Each run then gets a blur of its own, core and shift, from its own comparisons; the wings, which belong to
the optics, are fitted once for all [[60](#ref-eclipseproc-hdr-fit_moon_edge-runs)]. The comparison is made in 30°
sectors of the limb, and each is first levelled by a straight line fitted beyond the blur's reach, so
haze and exposure differences between runs don't pass for blur. The brightness is summed before the ratio
is taken, and the dark Moon's own level is taken off, so the shortest exposures can be measured too, where
one pixel is mostly noise. A long exposure is saturated right at its Moon's edge and shows only the
blur's tail; its fit is held loosely to the other runs' median. A run with too few comparisons uses the
shared blur.

**Why.** The runs' edges differ: the seeing changes, a long exposure adds the mount's drift, and the
fitted radius falls short of the dark edge by more in a short exposure. One blur for all then corrects
some runs too little and others too much, which shows as a dark ring on one side of the Moon and a bright
one on the other. In the test, two runs with cores of 3 and 5 px and dark edges 0.8 and 4 px past the
fitted ones are corrected wrong by more than 8 % under one blur, and within 5 % each under its own, though
one of them has only about 15 ADU of corona under 8 ADU of read noise. With no data within 9 px of the
edge, a free fit is off by more than 10 % closer in, and the held one by under 5 %
[[59](#ref-eclipseproc-moon_edge_check-runs)]. The alternatives were a blur per sector of the limb, which most
sectors have too little overlap for, and a blur read from each frame's own profile, which needs no overlap
but can't tell the blur from the corona flattening toward the Sun's limb.

The result is checked on the finished stacks: next to each run's Moon, in five ranges of distance (about 4
to 30 px past the edge for a Moon 1000 px in radius), the run is compared with the runs that see the same
corona clear of theirs, levelled the same way. `details/hdr/report.json` gives each run's percent high or low
(`moon_edge_check`), and the log the worst. It changes no picture. In the test, a run made low next to its
Moon by 11.6 % is reported 11.3 % low, and clean runs agree within 0.1 % [[61](#ref-eclipseproc-hdr-moon_edge_check)].

### Merging the runs

Each run's true exposure is measured from where it overlaps the runs up to three exposure steps away,
and the exposures of all runs are solved together by least squares in log brightness; this also corrects
shutter error and changing haze [[62](#ref-eclipseproc-hdr-exposure_factors), [63](#ref-eclipseproc-hdr-_pair_ratio)]. A smooth correction across the field, on a scale of
`hdr.gain_match_scale` (0.08 lunar radii), removes differences that haze across the sky or the flat's edge
leave between runs [[64](#ref-eclipseproc-hdr-gain_fields)]. It is measured right up to where each run starts next to the Moon, in blocks with at least 90 % of the run's frame count, since that is where a mismatch would show as a thin arc; only the frame's outer edges are kept at a distance. `details/hdr/brightness_matching.jpg` draws each run's correction, all on one scale: blue where the run was made brighter, red where dimmer [[65](#ref-eclipseproc-render-matching_picture)]. Haze shows as a gradient across the field, or, when thin cloud spreads the bright limb's light outward, as a band around the Moon; a band along the frame's edge has another cause. Each run hands over to the next shorter one where its response falls
1.5 % behind it, since a sensor's response compresses before clipping [[66](#ref-eclipseproc-hdr-linearity)]. Its weight reaches zero 0.1 below that knee, in raw level [[67](#ref-eclipseproc-hdr-tapers_from_linearity)]. The runs are combined
with weights for the least noise, each tapering as it nears saturation and near the edges of its
coverage [[68](#ref-eclipseproc-hdr-merge)].

Near the edges of a run's coverage its weight rises from zero over `hdr.edge_feather_px` (96 px), as the square of
a smoothstep; in the first few pixels, where that is still under 0.02, it rises as the smoothstep itself
[[69](#ref-eclipseproc-hdr-edge_feather)].

**Why it rises so gently.** A run is least accurate in its first pixels past an edge. Next to its own Moon it can
still read a few percent high or low, since thin haze spreads light wider than the correction for the Moon's
blurred edge follows. A longer exposure has many times the weight of the run already there, so with a plain
smoothstep it took over within those pixels, and the step showed as a thin arc around the Moon. In the test, a run
20 times better exposed, 5 % off next to its Moon, draws an arc of more than 0.5 % with the plain ramp and under half as strong with this one, and the
noise further out grows by under 5 % [[70](#ref-eclipseproc-fade_in_check)]. Correcting each run from the runs that see the
same corona further from their own Moons would remove more, but where only faint short exposures are clear of the Moon
their own errors, larger than the arc, would be copied into the good runs.

Squaring stops short of the edge because every run is close to its own Moon there. Between two runs 4 and 2 px from
their Moons, the square would give the first 16 times the weight where the plain ramp gives 4, so the limb would
go to whichever Moon stood a pixel or two further away, however noisy that run [[70](#ref-eclipseproc-fade_in_check)].

A run's weight is also lowered where its stack speckles beyond its photon and read noise
[[68](#ref-eclipseproc-hdr-merge)]. Near the top of a run's range its frames stop agreeing once scaled, since a
brighter frame compresses more, and the clipping and saturation masks then keep a different mix of
frames in each pixel. While stacking, each frame's brightness smoothed over 4 px is averaged twice, with
the stack's own weights and with those weights smoothed. Noise and the corona's own structure are the
same in both, so their difference is the speckle alone. Where it lifts the stack's noise more than
1.5 times its model, the run's weight falls with the extra variance, and the report names the run. No
speckle is measured where a frame's smoothing window is lopsided, next to the edge of its Moon, a
saturated area or its coverage [[71](#ref-eclipseproc-hdr-SpeckleAcc)]. There its smoothed brightness is a one-sided
mean, which the corona's steep fall biases, and frames whose masks differ seem to disagree. Pixels left
out one by one, scattered as clipping leaves them, hardly shift the window's centre, so their speckle
is still measured. In the test, a clean run next to its moving Moon read 2.2 times its noise model at
the Moon's edge when lopsided windows were counted, and 1.0 without them
[[72](#ref-eclipseproc-noisy_run_check-moving_moon)].

**Why.** Speckle that the noise model doesn't know about gets too much weight in the merge, and the enhanced look
then shows it above the limb. The test leaves out 6 % of a long
run's frames pixel by pixel where they compress: the merged corona there drops from 0.40 % to 0.32 %
pixel noise, below the 0.34 % of the short run alone, and a run whose frames are all kept is merged the
same either way.

The test eclipse has drift, field rotation and a moving Moon. Its 8-run ladder has ±12 % shutter errors,
±15 % haze from frame to frame, and haze gradients across the sky up to 8 %. One run's response
compresses from 45 % of full scale, and there are skylight, saturation and vignetting. Against the truth, the test requires
[[73](#ref-eclipseproc-hdr_check-3)]:

- each run's measured exposure within 3 % plus the haze gradient;
- the merged brightness within 6 % at every distance from 1.0 to 3.0 solar radii;
- small-scale scatter, which would show seams between runs, under 0.3 %;
- the corona's structure correlated with the truth above 0.97 between 1.3 and 1.8 radii.

**Why the handover ends before the knee.** The knee is a median over the whole field, found in steps
of 0.05 in level, and the brightest part of a picture can compress before the field as a whole does. A
run still weighted just below its knee then adds data that is already a few percent low, and the merge
steps along the handover, which the enhanced look shows as a thin dark line. The test measures a long
run's knee at 0.6 over the field while a quarter of the field compresses from 0.42: with the weight
ending at the knee the merged radiance is more than 1 % off the truth, ending 0.1 below it under 0.3 %
[[74](#ref-eclipseproc-merge_taper_check)]. The cost is a little more noise where the shorter run takes over
sooner. The alternative, measuring the knee in each part of the picture, needs overlap between the two
runs at every level in every part, which the corona's steep fall with distance rarely gives.

**Why.** Merging exposures needs each one's true exposure. A shutter's real speed differs from its
setting by several percent, and haze changes during totality, so the nominal exposure would leave steps
between runs. Measuring each run against its neighbours where both are well exposed gives the true ratio.
This is Debevec and Malik's approach of recovering radiance from differently exposed photographs, with
the camera's raw response taken as linear up to its knee [[75](#ref-debevec1997)]. Solving all the pairs together, instead
of chaining neighbour to neighbour, keeps one poorly measured pair (a small overlap, haze changing
between two runs) from shifting every run beyond it. In the test, one pair measured 20 % off leaves the
chained exposures 20 % off and the joint ones within 6 %, and the pair is reported [[76](#ref-eclipseproc-exposure_factors_check-check_shutter_errors)]. A pair far off
the joint solution, or two shutter speeds of 1/60 s or longer that differ by more than 20 %, is reported
as a warning; mechanical shutters are accurate at those speeds, so such a difference points to haze or
cloud. The alternative, the chain alone, needs no redundant overlaps but has no way to tell a bad pair.

### The looks

**Natural:** the inner corona is made neutral white, then mildly compressed toward the limb out to
`hdr.natural_compression_radius` (2.2 lunar radii), then given an asinh tone curve with its colour kept.
The sky's black point comes from beyond that radius [[77](#ref-eclipseproc-render-look_natural)]. The white point is the brightest pixels, but at most `hdr.natural_white_cap` (3.5) times the inner corona's brightest, between 1.05 and 1.3 lunar radii [[78](#ref-eclipseproc-render-natural_params-white)]. Streamers and loops up to `hdr.natural_local_contrast_scale` (0.15 lunar radii) are brought out a little, by `hdr.natural_local_contrast` (1.5) [[79](#ref-eclipseproc-render-natural_local_contrast)]. **Enhanced:** radial normalisation (NRGF)
plus multi-scale detail in log space [[80](#ref-eclipseproc-render-look_enhanced), [81](#ref-morgan2006)]. Where the signal-to-noise falls from 25 to 6,
the image fades to black [[82](#ref-eclipseproc-render-quality_map)]. Near the edge of the data it also fades out over `hdr.fade_edge`
(0.25 lunar radii), measured toward the Sun from a smooth line that follows how far the data reaches in
each direction [[83](#ref-eclipseproc-render-_edge_radius)]. With `hdr.edge_shape circle`, that line is one circle around the Sun, at the data's shortest reach or `hdr.edge_circle_radius` lunar radii, whichever is smaller [[84](#ref-eclipseproc-render-quality_map-circle)].

**Why.** The eye sees the corona's inner structure and its long outer streamers together, which no
single tone curve can show. NRGF subtracts the typical brightness at each distance from the Sun and
divides by its spread, which takes out the steep fall with distance and shows the structure at every
height [[81](#ref-morgan2006)]. The detail step follows the spirit of Druckmüller's adaptive filters, which bring out
fine structure much as the eye adapts [[80](#ref-eclipseproc-render-look_enhanced), [85](#ref-druckmuller2006)]. The common alternative is unsharp
masking with a radially blurred mask, which Druckmüller's adaptive filters were made to improve on
[[85](#ref-druckmuller2006)].

The typical brightness is a median in narrow rings, smoothed, and each pixel takes a value between the two rings
nearest to it. Taking its own ring's value instead makes steps a few pixels wide, which show as fine rings hugging the
Moon once the detail is raised. In the test, a corona that falls as the fourth power of the distance keeps under
0.05 % of such rings [[86](#ref-eclipseproc-render_check-check_radial_profile)].

Where the frame's edge cuts the circles round the Sun, the directions that are left change with distance. The
corona falls faster in some directions than in others, so a median over what is left would move with them and draw a
wide dark band parallel to the limb. From the last whole circle outward, the fall is therefore followed in steps from
one distance to the next, each the mean over the middle 60 % of the directions that have data at both [[87](#ref-eclipseproc-render-_fall_by_steps)]. A
direction that ends then takes nothing with it. The profile is smoothed with the same weight for every distance: weighted by
the number of pixels, a steep fall shifts toward the side that has more. The test draws a smooth corona without detail on such a
frame. Its profile bends by less than 0.15 %, and neither the streamers nor the enhanced look shows a band of 3 of 255
levels [[88](#ref-eclipseproc-render_check-check_profile_frame_edge), [89](#ref-eclipseproc-streamers_check-check_no_band)]. The alternative, using only the distances with a whole circle, would leave out the outer
corona, which is where the streamers are.

Next to the black disk, the radial profile is measured from the Moon's edge outward, and the detail
filters see the corona's falloff continued into the disk [[90](#ref-eclipseproc-render-_extend_into_disk)]. A blur that ignores the disk averages
only the dimmer side of the steep falloff, so every detail filter would come out positive there and draw
a bright ring along the limb. The test renders a smooth corona with no structure, and requires the
enhanced look within 4 px of the disk to stay within 0.05 of its level 10 to 40 px out [[91](#ref-eclipseproc-render_check-check_enhanced_limb)].
The alternative, leaving the band next to the limb out of the detail step, would also hide the
prominences' bases and the innermost loops there.

**Noise at the black disk's edge.** Where the first few pixels past the disk hold only noise, or no data, the
looks take the brightness and colour of the corona just outside, at the same angle, and continue them
inward with that corona's own slope [[92](#ref-eclipseproc-render-fill_limb_noise)]. Noise here means more than 5 % of the
corona's brightness, and three times the noise a little further out. The linear file keeps the data as they are.

**Why.** Along the Moon's motion, early and late runs see the corona clear of the Moon. At right angles to it,
every run's Moon ends at nearly the same place, so only a few frames reach the disk's edge. When those are the
shortest exposures, their signal there is less than the noise, and the looks drew coloured and black marks.
In the test, two such stretches and a spot without data come within 3 % of the true corona, and the linear
file doesn't change [[93](#ref-eclipseproc-render_check-check_limb_noise)]. A larger black disk would hide the marks too, but
also the corona and the prominences' bases all round.

**Why the natural look has some local contrast.** A tone curve alone leaves the corona a smooth
glow, while the eye at totality sees its streamers. The natural look multiplies the brightness by
exp(1.5 × structure), where structure is the log brightness less its radial profile and less a
Gaussian blur of 0.15 lunar radii [[79](#ref-eclipseproc-render-natural_local_contrast)]. Taking out the radial profile first keeps the steep fall with
distance from counting as structure, so the limb gets no halo. The tone curve's black point and range
are measured before the gain, so the brightness at each distance stays the same. The test adds a narrow,
faint streamer to a smooth corona, and requires its contrast to rise by at least 25 %, the mean
brightness to stay within 2 %, and the step at the limb to change by less than 0.02 [[94](#ref-eclipseproc-render_check-check_natural_local_contrast)]. The
alternatives are the plain tone curve (`hdr.natural_local_contrast` 0) and the gentle enhanced look, which
normalises the radial falloff completely [[81](#ref-morgan2006)].

**Why the white point has a cap.** The brightest pixels are the chromosphere and prominences, which
come from the shortest exposures, and those runs' exposure factors are the least certain of the merge.
Left to set the white point, they would make the whole picture brighter or darker with them. The inner
corona just outside them is measured by many runs. The test scales a bright chromosphere and prominence
by 15 % either way: with the cap the corona's look changes by under 1 %, without it by over three times
as much; a corona without a bright limb keeps its old white point [[95](#ref-eclipseproc-render_check-check_natural_white_point)].
The alternative, a white point from the inner corona alone, would turn every bright limb white.

**Why the gentle enhanced look is smoothed where it is noisy.** NRGF divides by the spread of brightness at
each distance. In a faint, smooth stretch of corona that spread is mostly noise, so NRGF stretches the
noise to the same contrast as structure. Before NRGF and the detail step, the log image is smoothed
only where its noise per pixel, measured from the image, is above `hdr.enhanced_denoise` (0.001), with
the blur that brings it down to that level [[96](#ref-eclipseproc-render-reject_dark_specks)]. Small dark clusters, pixels more than three noise
sigma under their 5 x 5 median, are filled in before both looks, because the log scale turns them into
black specks [[96](#ref-eclipseproc-render-reject_dark_specks)]. The test adds 1 % noise, one faint streamer and dark specks to a synthetic corona.
It requires the grain to drop by at least a third, the streamer's contrast to stay within 5 %, and the
specks to be gone [[97](#ref-eclipseproc-render_check-check_enhanced_noise)]. The usual alternatives are wavelet thresholding and non-local means, which
keep more fine detail at the same noise but cost much more computation on a 20-megapixel image [[98](#ref-buades2005)].

**The streamers look** shows detail only where it stands above the noise, and shows it far out too, though fainter there
[[99](#ref-eclipseproc-streamers)].

1. The log brightness, less its fall with distance, is split into bands by the size of the detail, each the difference of
   two Gaussian blurs [[100](#ref-starck2006)]. The finest starts at 1.2 px and the widest ends at 0.065 of the Moon's radius.
2. The noise is measured in the picture. The lens and the air blur everything finer than a few pixels, so what the finest
   band holds is noise. Its share in the other bands is measured on drawn noise taken through the same colour
   interpolation and sub-pixel shift. An allowance is added near the Moon for small brightness mismatches between
   exposures; its size is a choice.
3. Each band keeps, place by place, the part of its variance above the noise, a Wiener filter [[101](#ref-gonzalez2018-wiener)].
   The noise is counted 5 times over, a choice that leaves fewer false details at the cost of the faintest real ones. The
   test limits it from both sides: with a smaller factor, streamers of 0.2 % don't stand 5 times above the grain, and
   with a larger one, those of 0.4 % don't come out at least 0.8 times as strong as in the gentle look [[102](#ref-eclipseproc-streamers_check)].
   The share that is kept is measured over 6 times the band's blur. Over a smaller stretch it changes from place to place by
   chance, and a streamer is drawn in patches.
4. The bands are brought to one contrast at each distance, partly place by place, so a prominence doesn't burn out. That
   contrast falls with distance, as the fifth root of the corona's own [[103](#ref-eclipseproc-streamers-detail)], and a band is raised 38 times at most. The strongest
   detail levels off smoothly.

**Why.** The gentle enhanced look raises each size of detail by one recipe, so where the photographs recorded nothing at
that size it raises noise. In the test, with streamers of 0.4 % in noise, the streamers come out at least 0.8 times as
strong as in the gentle look with less than a quarter of its grain, and a corona with the same noise and no streamers shows
none [[102](#ref-eclipseproc-streamers_check)]. Both are made, because a gentle picture looks more like the corona
in the sky.

**Why the contrast falls with distance.** The corona's fine structure fades steeply outward. Drawn equally strongly at
every distance, the faintest of it turns into black gouges and mottling, and any noise that the filter leaves is raised
with it. Drawn with its own fall, it can't be seen at all. A fifth root lies between the two and is a choice: in the test, streamers that are 16 times fainter
at 1.5 Moon radii than at the limb are drawn there with 0.15 to 0.4 of the strength they have next to the
Moon, and stand more than 8 times above the noise [[104](#ref-eclipseproc-streamers_check-check_fading)]. `hdr.streamers_strength` makes all of it stronger or fainter.

**Arcs of the optics.** A flat field that fits the lens's darkening imperfectly leaves arcs round the middle of the frame, which
a strong look brings out. They keep their brightness along the arc over tens of degrees, while streamers run across them. So
the average along each arc is taken out, never more than the arc shows at that place, from 1.2 Moon radii on. The
test draws arcs as strong as the streamers: under 35 % of them stays. In a corona without arcs, looking for them leaves over 85 % of the streamers
[[102](#ref-eclipseproc-streamers_check)].

**The JPEGs.** In every JPEG picture, half a level of noise is added before the rounding, the same in every run and in all colours [[105](#ref-astrocore-dither)].

**Why.** A JPEG holds 256 levels. Where a picture is smooth and has little grain, rounding turns a slow change into steps, which
show as contour lines. Noise added before the rounding breaks them up, and the eye minds it less than the steps
[[106](#ref-roberts1962)]. In the test, a smooth ramp keeps under 60 % of its steps in a JPEG of quality 95, after a blur of 4 px [[107](#ref-astrocore-test_dither)]. A
higher JPEG quality alone keeps all of them. What is a whole level already, such as black, white and text, gets no noise. The 16-bit TIFF
needs none: its steps are 257 times finer.

**Why the edge fades along a smooth line.** The edge of the data is the telescope's image circle or
the frame's border, and the last pixels inside an image circle are the noisiest, because the flat field
is dim there. A fade that follows the coverage mask itself traces that noise as a ragged line. Along each
ray from the Sun, the edge is where the data stops for at least 0.1 lunar radii, taken as the lowest
value within 3° and smoothed. The test puts an image circle off the Sun's centre with noise growing
toward its rim, and requires the fade from 90 % to 10 % to take at least 0.1 lunar radii in every
direction, and nothing to show within 10 px of the data's edge [[108](#ref-eclipseproc-render_check-check_edge_fade)]. A circle around the Sun
at the data's shortest reach throws away the corona wherever the data reaches further, so it is the
option, `hdr.edge_shape circle`, for a picture where no direction shows more corona than another. Its
test puts the same image circle off the Sun: halfway into the fade, the circle's level varies by under
0.01 around the Sun, against over 0.3 with the data's edge, and nothing shows beyond the circle
[[109](#ref-eclipseproc-render_check-check_edge_circle)].

### The black Moon's size

By default the black Moon is drawn as at mid-totality. The Moon looks a few percent larger than the Sun, so a band above the solar limb stays hidden, with the bases of the prominences. The frames near second
and third contact record part of that band, each on its own side. With `hdr.moon_disk` `sun`, the black
disk goes down to where the stack's good data stops in each direction, but never below the solar limb;
`prominences` does the same only in the directions of a prominence [[110](#ref-eclipseproc-render-disk_radius)]. The Sun's radius is the
Moon's measured radius times the ratio of their apparent radii from the ephemeris [[111](#ref-eclipseproc-hdr-sun_radius_px)].

**Why.** No single moment of totality shows a prominence's base on both sides, so `sun` and
`prominences` show what was recorded over the whole of totality, as a composite. That is why `moon`
stays the default. The test puts a prominence whose base lies under the Moon's edge, with data there on
one side only. It requires `moon` to hide the base, `sun` and `prominences` to show it, `prominences` to
leave the corona elsewhere unchanged, and nothing to show inside the solar limb [[112](#ref-eclipseproc-render_check-check_moon_disk)]. The alternative,
a disk at the solar limb all round, would show black gaps wherever no frame recorded the band.

### The contact pictures

The frames around second and third contact are also shown one by one: the diamond ring, Baily's beads and
the chromosphere. Each is drawn on an arcsinh scale whose knee is the brightness of the faint corona, but never
below three times the noise of a pixel. The noise is measured in the frame itself, in blocks, since the flat
field lifts it toward the corners. Where the light is less than the noise, the picture is grey and smoothed over
3 pixels; from 1.5 to 5 times the noise, each pixel's own detail and colour come in
[[113](#ref-eclipseproc-render-contact_look)].

Each tile is cut out round the Moon. Where the diamond ring's glare hides the limb, the Moon's place comes from
the frames next to it, as in the timelapse [[114](#ref-eclipseproc-render-contact-places)]. The time on a tile is local
time: the camera's, less what its clock was ahead, from the middle of the totality frames against mid-totality
at the site. Without a site it is the camera's own [[115](#ref-eclipseproc-composite-contact_clock)]. In the test, every
Moon is within 2 % of a tile's width of the middle, a blown-out ring that covers much of the tile is white, and
the times are right within a second [[116](#ref-eclipseproc-contact_pictures_check)]. The session health report uses the
same clock, and says how far the camera's was off.

**Which zone.** What the eclipse gives is the camera clock's distance from UTC, which is its time zone and its error
together. The camera's zone is taken as the nearest whole hour, or a zone off the whole hour that fits 10 minutes better: the
site's own, or without that one a half-hour zone in use within 2,200 km of the site or a quarter-hour one within 500 km. These
limits are choices: the half-hour zones belong to large countries, and the quarter-hour ones are small
[[117](#ref-eclipseproc-clockzone)]. The times on the pictures are in the site's own zone when it is set, because a camera may be on
winter time or on the time at home; the report gives its clock's error in its own zone. The zones come from the IANA time zone
database, which the tool has with it for its names. Whole hours alone would be simpler, but every time in central Australia or
India would then be half an hour off. In the test, a clock right within 50 s gives the zone in use in 15 cities, in January
and in July, and one 10 min 41 s off does in the 8 that keep whole hours [[118](#ref-eclipseproc-clock_zone_check)]. Without the site's
zone, a clock that is off by a quarter of an hour or more can be taken for one in another zone.

**Why.** The shortest exposures record the chromosphere without clipping it, but over most of the frame they have
less light than noise. A scale set by the picture alone started in that noise and drew it as coloured speckle.
In the test, with exposures 40 times apart, the spread on the Moon in the short one falls from 0.21 to under
0.03 of the scale, the inner corona shows, and a prominence keeps its colour within 10 %; in the long one the limb,
the prominence and a bead stay within 0.02 of the picture without this step
[[119](#ref-eclipseproc-render_check-check_contact_look)]. Averaging the frames of a run would lower the noise too, but a
contact changes from frame to frame, and the beads would blur.

### The diamond-ring pictures

For each contact, one photograph's ring is laid on the HDR corona [[120](#ref-eclipseproc-diamond)]. The photograph is the one whose
blown-out part is nearest 0.12 of the Moon's radius; with none between 0.02 and 0.45 there is no picture. It is placed by
its Moon and turned by the field's rotation, and the black Moon stands where it was at that moment. Its brightness
comes from the exposure run nearest in time. The ring's glare is held back: it is divided by (1 + d / 0.15)^1.5 at d Moon
radii from the bead, and on the corona it fades out within 0.4 to 1.3 Moon radii, further for a larger ring. Beyond that
the corona is the natural look's.

**Why.** An exposure short enough to keep the ring small shows little of the corona, and the glare of a large ring is
brighter than the corona everywhere, which hides it. Kept at its full strength near the bead, the glare is past the
picture's white and shows as an even disc instead of a glow. The picture joins photographs taken at different moments, so
`details/hdr/diamond_ring.md` names them. Drawing a ring where none was photographed would be simpler to make look good, but
would show something nobody recorded. In the test the bead is within 0.3° and 1 px of its true place, and the corona away
from it within 2 % of the natural look [[121](#ref-eclipseproc-diamond_check)]; through the whole HDR stage the bead is within 3 %
of the Moon's radius [[122](#ref-eclipseproc-hdr_check-diamond)].

**The strip the Moon leaves open.** At a contact the Moon stands to one side of its place at mid-totality, and uncovers a
few pixels of corona that only the first or last exposures saw. Inward from where their noise passes 5 % of the
corona's brightness, as at the black disk's edge above, the strip is drawn from the corona just outside. What is 1.6 to 2.2 times brighter than
that corona is kept as photographed: it is a prominence [[120](#ref-eclipseproc-diamond)]. **Why.** When those exposures are the shortest,
the strip was drawn as coloured specks. Averaging it would leave blotches, because there are only a handful of pixels
between the noise and the Moon. In the test, a strip whose noise grows to 70 % of the corona keeps the
corona's colour within 10 %, and a prominence in it stays red [[121](#ref-eclipseproc-diamond_check)].

### The earthshine Moon

The Moon is stacked from the longest exposures, aligned on the Moon itself, with the same saturation
tapering and haze scaling as the corona stacks. Light scattered from the bright corona over the Moon's
face is modelled as a smooth radial profile plus angular terms, and taken out [[123](#ref-eclipseproc-render-earthshine_layer)]. The test
requires the result to correlate with the true lunar pattern above 0.9, with a contrast-to-noise above 5
[[73](#ref-eclipseproc-hdr_check-3)].

**Why.** The Moon's face during totality is lit only by sunlight reflected from Earth, far fainter than
the corona beside it, and light scattered from the corona would otherwise cover it.

**Is it the Moon?** What is left can also be reflections of the corona inside the optics, or uneven
scattered light. Both have far more structure than noise, so the stack's contrast alone can't tell them
from the Moon. The disc is therefore compared with a map of the Moon [[124](#ref-moon-kit)], as it looked
from the site that day (its libration), at every angle in steps of 3°, and mirrored, as a star diagonal
shows it. The scattered light's smooth shapes are taken out of both first. The Moon counts as seen when
the best angle's correlation is at least 0.40 and beats every angle more than 15° away, and every mirrored
one, by at least 0.12 [[125](#ref-eclipseproc-moonmap-match)]. In the test the Moon is found, at the right angle, under
reflections 0.7 times as strong as its own markings, and 300 discs with only reflections, scattered light
or noise are taken for the Moon at most 3 times [[126](#ref-eclipseproc-moon_match_check-found)].

When the Moon isn't seen, the pictures with the earthshine Moon are left out, the log says why, and the
stack is still saved. `hdr.earthshine_check` `false` makes the pictures anyway
[[127](#ref-eclipseproc-moon_match_check-pictures)].

## An annular eclipse

Every frame is taken through the solar filter, so the ring of fire is photographed like the partial
phases. The Sun and the Moon are fitted in every frame, and the Moon's motion across the Sun as a
straight line in time, which gives greatest eclipse and the internal contacts. The sharpest frames near
greatest eclipse, taken while the Moon moved at most `ring.max_motion_px` (1 px), are stacked
[[128](#ref-eclipseproc-ring)]. `ring_enhanced` divides out limb darkening, `I ∝ 1 − u(1 − μ)`, fitted on the ring, to show
sunspots and faculae [[128](#ref-eclipseproc-ring), [129](#ref-gray2005-limb)]. The tests recover the Moon's speed within 10 % and the contact
times within 5 s on a synthetic annular eclipse [[130](#ref-eclipseproc-annular_check)].

**Why.** A ring's edges are sharp only while the Moon hasn't moved, so the stack is limited by the
Moon's motion. Limb darkening, the Sun's disc dimming toward its edge, hides faint structure near the
limb; a linear law fitted on the ring itself is the simplest that removes it [[129](#ref-gray2005-limb)].

## A lunar eclipse

Frames are grouped into moments: brackets taken less than `lunar.bracket_gap_s` (30 s) apart. Each
moment's frames are aligned on the Moon's centre and merged per unit exposure, each pixel weighted by its
photons and left out where saturated [[131](#ref-eclipseproc-lunar)]. One tone curve per moment keeps the sunlit part near white
and the deepest shadow at `lunar.shadow_level`, by default 18 % of it, with colour balanced on the sunlit Moon
[[132](#ref-eclipseproc-lunar-tone)]. Each moment's umbral coverage is measured, and compared with the ephemeris it sets the
camera clock [[131](#ref-eclipseproc-lunar), [133](#ref-eclipseproc-composite)]. The test requires the coverage of every moment within 0.08 of the
ephemeris, the clock within 60 s and the camera's angle within 1.5° [[15](#ref-eclipseproc-lunar_check)].

**Why.** The sunlit part of the Moon is hundreds to thousands of times brighter than the part in the
umbra, so one exposure can't hold both. Holding the shadow at a set fraction of the sunlit Moon shows
the red umbra beside the lit limb, as the eye sees it.

**Earth's shadow.** The composite stage also makes `phases_shadow`: every moment's Moon placed where it was
against the centre of Earth's shadow, from the ephemeris's distance and direction between the two, turned
north up with the camera's angle, and all on one brightness scale [[134](#ref-eclipseproc-lunar-shadow)]. Each Moon's
sunlit part lies outside the umbra and its shadowed part inside, so where the Moons overlap the brighter one
shows and the outline survives. `composite.lunar_shadow` draws the ephemeris umbra as a thin circle
("outline"), leaves it out ("plain") or skips the picture ("off"). On the synthetic eclipse, the Moons
brighten most steeply within 7 % of the umbra's radius, under 5 % of the Moon just inside it is sunlit and
under 5 % just outside is in shadow. With each Moon turned 40° the wrong way, those two are 25 % and 28 %
[[135](#ref-eclipseproc-lunar-shadow-check)].

**Why.** A single photograph shows only the part of the shadow that the Moon covers at that moment. Placed
against the shadow instead of along the sky, the moments add up to the whole curved edge of Earth's shadow.

## The phase composite

1. **The camera clock:** the middle of totality in the frames is matched with mid-totality at the site,
   then refined from the partial phases' measured Sun–Moon separation; a phase whose Moon fit disagrees
   with the rest is left out [[136](#ref-eclipseproc-composite-solve_clock)].
2. **The phases:** `composite.phases` (10) moments, evenly spread from first contact to last. Around each, the
   frames within `composite.stack_window_s` (30 s), at most `composite.max_frames` (10), are stacked
   [[137](#ref-eclipseproc-composite-_stack_phase)]. Faint frames need more: as many as bring the noise to 1 % of the Sun's
   brightness, up to `composite.faint_max_frames` (60) within `composite.faint_window_s` (90 s). A moment that
   falls between two bursts of photographs moves into the nearest burst, far enough to fill its window
   [[138](#ref-eclipseproc-composite-phase_frames)]. The test shoots 60-frame bursts 5 minutes apart: every phase comes
   from one burst, with 10 bright frames, or the whole burst when it is faint [[139](#ref-eclipseproc-phase_groups_check)].
3. **The camera's angle:** the direction from the Sun to the Moon in each phase, compared with the
   ephemeris, gives the camera's angle on the sky and its drift [[140](#ref-eclipseproc-composite-solve_camera_angle)].
4. **Mirroring:** both the plain and the mirrored fit are tried. When the Moon's track misses the Sun's
   centre, the wrong one fits tens of degrees worse and the eclipse decides; when it crosses near the
   centre, the two fit within a degree, and the gear setup's **Mirrored** box decides. The eclipse
   decides when the wrong fit is at least 3 times and 2° worse [[140](#ref-eclipseproc-composite-solve_camera_angle)].
5. **A fixed tripod:** the camera's angle is also fitted as a level camera on a tripod, where the sky
   turns in the picture with the Sun's or the Moon's parallactic angle. The tripod fit is used when its
   residual is at most 0.7 times the tracking mount's and the sky turned at least 3° between the phases.
   The composites and the time-lapse then turn each picture by that angle at its own time
   [[141](#ref-eclipseproc-tripod-angle)].
6. **A Moon that couldn't be measured:** on a faint stack the fit can miss the Moon or land in the wrong
   place. Such a phase gets the ephemeris's Moon, turned by the camera's angle, when the clock is known and
   the angle's fit residual is at most 3°. Without a site, the noise is taken out of the disc's dark side
   instead: where the blurred brightness is under 8 % of the Sun's middle it is drawn black
   [[142](#ref-eclipseproc-composite-moons)]. In the test, with noise a fifth of the Sun's brightness, the placed Moons
   are within 1 % of the Sun's radius and drawn black [[143](#ref-eclipseproc-doubtful_moon_check)].
7. **Stacked again on the Sun:** each phase's frames are lined up a second time, each on a drawn crescent: a
   limb-darkened Sun with the Moon where it was at that moment. The crescent is found by phase correlation and
   placed by least squares. The Moon's motion between frames comes from the ephemeris, or without a site from
   a smooth path through the measured Moons. The clock and the camera's angle are then solved again [[144](#ref-eclipseproc-composite-sun_in_frame)]. In the test the Moon moves
   14 px over 12 frames, and every frame lands within 0.35 px of the Sun's true place, with noise up to a fifth
   of the Sun's brightness [[145](#ref-eclipseproc-sun_align_check)].
8. **The Moon's motion:** the Moon moves about half an arcsecond a second against the Sun, so in a stack its
   edge is a gradual shade as wide as it moved. The Moon is placed by fitting a crescent drawn with that shade to
   the whole disc. Each pixel is then divided by the share of the frames that saw the Sun there, which gives the
   Sun its full brightness up to the Moon's edge [[146](#ref-eclipseproc-composite-uncover)]. In the test, with 14 px of
   motion, the Moon is within 0.5 px of its true place, and the Sun beside it within 6 % of its true brightness,
   where the plain average is under 90 % [[145](#ref-eclipseproc-sun_align_check)].

The tests set a wrong camera clock and a drifting camera. The clock is recovered within 3 s, the angle
within 1° and its drift within 0.5° an hour. The Moon's direction is within 2° in at least 9 of the 10
phase pictures [[147](#ref-eclipseproc-composite_check)]. The mirroring rule is tested on central, partial-only and lunar eclipses [[148](#ref-eclipseproc-mirror_check)].
On a tripod, aimed every 90 s with the Sun drifting up to 300 px between aims and the sky turning 30° over
the eclipse, the clock is within 0.1 s and the angle within 0.1°, and the time-lapse holds the Sun within
0.3 px [[141](#ref-eclipseproc-tripod-angle)].

**Short lenses.** On a small disc, tens of pixels across, each step is made to fit it. The Moon's
outline needs fewer edge points, in proportion to the disc. The fits blur the disc by at most a tenth of
its radius. The clock's refinement and the camera's drift are kept only when each is at least twice its
standard error, and the clock is refined only from 5 or more phases with a Moon fit: a small disc's Moon fits
scatter by tens of seconds of the Moon's motion. The composites
draw a small disc at most 2.5 times its size, instead of `composite.disk_radius_px`
[[149](#ref-eclipseproc-small-discs)]. With the Sun 60 px across, the test keeps the clock within 3 s and finds the
camera's angle within 1.5° from the phases that show their Moon [[149](#ref-eclipseproc-small-discs)].
The HDR stage accepts a small Moon's fits to a fraction of a pixel: the limb points may scatter by up to
0.6 px and the radius differ from the set's by 0.3 px, where 2 % and 1 % of a 15 px radius would turn most
fits away. The timelapse draws a small Sun at most 2.5 times its size too, and when it enlarges the
photographs more than twice, the Moon's path is the ephemeris alone, without the correction fitted
through the stacks' Moon positions: on a blurred small disc those fits are off by a fraction of a pixel,
which the video enlarges into a second Moon edge [[150](#ref-eclipseproc-small-hdr-timelapse)].
An annular eclipse through a short lens has a ring of fire a pixel or two wide. There the limb points
that a fit takes where the brightness crosses half its level are pulled by the blur: the ring's two edges
merge, the Sun comes out about a pixel too large, the Moon a pixel and a half too small, and the Moon's
offset from the Sun's centre is a pixel off near the contacts. So when the Sun is under 80 px in radius
the picture is fitted whole, at full resolution: a limb-darkened Sun less a dark Moon, each a disc with
soft edges, blurred by a Gaussian, on a flat sky, adjusted by least squares from the first fit. The ring
stage measures its frames that way, takes the Moon's radius from the two bodies' sizes at the site, and
leaves out of the Moon's motion the frames whose ring is thinner than a pixel at the contacts, where the
Moon's mountains decide its edge. The image scale comes from the Sun's radius in the partial phases,
fitted the same way, and the composite fits its small phases so too [[151](#ref-eclipseproc-small-annular)]. With the
Sun 60 px across, the test finds the image scale within 0.2 %, files every frame, measures the Moon's speed
within 2 % and the contact times within 3 s, finds the beads, and keeps the clock within 2 s and the
camera's angle within 0.2° [[151](#ref-eclipseproc-small-annular)].

**Why.** Camera clocks are rarely right to the second, and the composite needs each phase's true time to
lay the suns along their real track. The eclipse's own geometry, measured in the photographs, is a
better clock than any setting. A straight line through a circle's centre looks the same mirrored and
turned, which is why a central eclipse can't tell mirroring apart and the gear setup decides. Leaving out a
doubtful Moon and showing the photograph alone was the simpler choice, but the display stretch turns a faint
stack's dark side into bright grain.
A short window alone would keep the Moon's edge sharp, but a faint burst then gives three or four frames and a
grainy Sun; with the motion taken out, the whole burst can be used.
Lining frames up on one another is simpler than on a drawn crescent, and is what the first stacks do. But the
Moon's edge is sharper than the Sun's limb, so the frames follow the Moon: in the test, spots on the Sun keep
under two thirds of their depth that way, against over 90 % on the drawn crescent [[145](#ref-eclipseproc-sun_align_check)].

## The timelapse

The Sun is held still in the frame, turned zenith-up. Each burst of the partial phases is cut into at most
`timelapse.max_steps_per_burst` (4) steps, or, when they would last longer than `timelapse.max_step_s` (30 s), into as many
of that length as it takes [[152](#ref-eclipseproc-timelapse-_cut_burst)]. Each step stacks all of its photographs, up to `timelapse.max_frames_per_step`
(25) [[153](#ref-eclipseproc-timelapse-_burst_jobs)]. They are lined up on the Sun as in the composite [[144](#ref-eclipseproc-composite-sun_in_frame)], and
each stack is centred on a clean Sun built from all the stacks by correlation over shifts up to 4 % of the Sun's
radius [[154](#ref-eclipseproc-timelapse-_align_shift)]. The Moon is cut out along one smooth path fitted through all its measured positions
[[155](#ref-eclipseproc-timelapse-_moon_track)]. In totality each real frame is put in the HDR's brightness units, with the HDR result filling
saturated or faint parts and one tone curve for all [[156](#ref-eclipseproc-timelapse-_totality_frames)].

**Why every photograph.** A few photographs spread over a step would read faster, but they span the same time, so the
Moon moves as far in the stack, and they leave more noise. In the test, 15 photographs give the noise expected against
6 of them, within 10 %, and the Moon's edge is no wider [[157](#ref-eclipseproc-burst_steps_check)].

**Why a limit in time.** Photographs taken at a steady pace are one burst for the whole partial phase. Cut into a fixed
number of steps, each step would last many minutes, and the Moon's edge would be smeared over the Sun. In 30 s the Moon moves
less than 2 % of the Sun's radius, and with a photograph every 2 to 29 s for an hour, no step in the test lasts longer
[[157](#ref-eclipseproc-burst_steps_check)]. A limit on the number of photographs would be simpler, but it holds only for one pace.

The test, through seeing and in bursts, requires the Sun to stay within 0.5 px, the Moon's path within
2° of the ephemeris's direction, totality's brightness steady within 3 %, and visible beads [[158](#ref-eclipseproc-timelapse_check)].

The corona fades out where its data ends in each direction, along a smoothed line [[159](#ref-eclipseproc-timelapse-_corona_alpha)].
Trimming all of it to one circle is simpler, but a frame that cuts the corona on one side then hides the streamers on
every other. Along the Moon's edge in the partial phases, the clean Sun fills a narrow band, matched to the photograph's
brightness beside it. In the test, where haze has dimmed the limb by a quarter, the band is within 3 % of the photograph
instead of 24 % too bright [[160](#ref-eclipseproc-contact_video_check)].

**The diamond ring's frames.** The Moon is fitted in each one, and the Sun placed from the ephemeris relative to it.
In the brightest frames the glare hides most of the Moon's edge, and a very short exposure shows only part
of it. Such a frame gets a second fit with the Moon's size held, starting where the frames within 15 s of it have the
Moon, and takes that place itself when the fit doesn't hold. The test drowns the limb in glare and in
noise, and requires every frame within 2 px of its true place, with the Moon's radius 170 px
[[161](#ref-eclipseproc-timelapse-_contact_moons)]. A fit counts when its radius is
within 2 % of the Moon's, or within 1.5 px on a Moon so small that 2 % is less, because a small Moon's fits are off by up to about a pixel
whatever its size. The test's short lens, with a Moon 15 px in radius, requires every frame within 1 px [[161](#ref-eclipseproc-timelapse-_contact_moons)].

A contact photograph is shown only within 2 s of its own time, because the beads change in about a second. The
photograph's saturated part stays white, with a soft edge. Its glare is measured against the HDR corona at each distance
from the bead, and carried on to where the photograph is too faint, so the two meet without a step. On the Moon the
glare fades out over 0.6 of the Moon's radius from the bead. A large ring's glare covers the whole picture, and a
brightness matched on it comes out far too dark; such a frame takes the brightness of the totality frames next to it
[[162](#ref-eclipseproc-timelapse-_contact_look)]. In the test the picture is within 6 % of the drawn scene outside the Moon
[[160](#ref-eclipseproc-contact_video_check)], and no contact photograph is held longer [[163](#ref-eclipseproc-totality_hold_check)].

On the Moon, light shows only where, smoothed, it stands 15 to 40 times above its noise, a choice
[[162](#ref-eclipseproc-timelapse-_contact_look)]. A photograph of 1/4000 s holds hardly any light, and raising it to the brightness of
the others makes its read noise as bright as a ring's glare. In the test, with noise like that and no bead, the Moon stays
within 1 of 255 levels of black [[160](#ref-eclipseproc-contact_video_check)]. Leaving the glare off the Moon in every photograph would
be simpler, but the glare is part of how a diamond ring looks.

The glare counts only at the distances where the photograph is good on at least half of what it shows. Beyond the last of
them it falls at least with the square of the distance and turns neutral over the next 2.5 times that distance; both are
choices [[162](#ref-eclipseproc-timelapse-_contact_look)]. Measuring wherever any part of the photograph is good is simpler and reaches
farther. But with a small bead, the only good parts far from it are the red chromosphere on the limb, whose light would
then pass for glare and tint the whole corona. In the test, with 60° of chromosphere to either side of a small bead,
the corona on the far side keeps its red over green, and its brightness, within 5 % [[160](#ref-eclipseproc-contact_video_check)].

**Why.** Fits of the Sun's limb on hazy or blurred stacks wobble by several pixels, and a gradient
search such as ECC wanders on a smooth, featureless disc [[154](#ref-eclipseproc-timelapse-_align_shift)]. Correlating with a clean Sun uses
its limb and sunspots together. One smooth path through all of the Moon's positions is steadier than any
single measurement. Putting every totality frame in the same brightness units keeps exposures that
differ 500-fold from flickering.

### The real-time video

`eclipse_realtime.mp4` shows a solar eclipse from first to last contact in one file, with totality at its true
speed [[164](#ref-eclipseproc-realtime)]. The clock runs `timelapse.realtime_partial_speed` (60) times fast through the partial phases.
It slows down to real time `timelapse.realtime_pad_s` (60) seconds before second contact, and speeds up again as
long after third. The test requires totality to last as long in the video as in the sky, within 0.1 s
[[165](#ref-eclipseproc-realtime-schedule)].

**Every frame is drawn** for the moment its clock shows, from what the photographs recorded: the clean Sun
through a solar filter, or the HDR corona without one, with the Moon where the ephemeris puts it. The line at the bottom
says what each frame is:

- **PHOTOGRAPHED MOMENT:** a photograph was taken then.
- **INTERPOLATED** (in amber): none was. It adds how far apart the photographs on either side are.
- **The dot** before the words fills at each photograph.

**Why.** Real time leaves about 36 frames between photographs taken 1.5 s apart. Fading from one photograph
to the next shows Baily's beads double, because they change faster than that, and makes the corona pulse with the
exposures. Drawing every frame has neither fault, and fills the contacts nobody photographed. The price is that a frame is a
reconstruction, so each one is marked.

**Baily's beads and the diamond ring.** Sunlight gets past the Moon through the valleys on its edge. The edge comes from
NASA's LOLA elevation map [[166](#ref-lola-ldem16)], seen from the observing site at that moment [[167](#ref-astrocore-lunarlimb)]. At a site on the
edge of the 2017 path, where the edge decides everything, it gives second and third contact within 2.5 s of a published
calculation [[168](#ref-quaglia2021)]. The built-in Moon is a few arcseconds off, as much as the mountains are high, so
a table made with JPL Horizons corrects it for every solar eclipse from 1980 to 2060 [[169](#ref-astrocore-lunarlimb-moon_shift)].

The light past the edge is the Sun's area there times its brightness. The Sun's disc is darker toward its limb [[129](#ref-gray2005-limb)],
and outside the limb the light is made to fall by a factor of e every 0.14 arcsec, which is a choice. The corona
sets the scale: 1.1 solar radii out it has 1.3 millionths of the brightness in the middle of the Sun's disc [[170](#ref-turyshev2022)]. The test requires the beads
within 3 degrees of where the edge lets the Sun through [[171](#ref-eclipseproc-realtime-light)].

**The glare, and the clock.** The Moon's dark face shows nothing but light scattered in the air and the telescope. So the contact
photographs show how far the glare spreads for the light past the edge at that moment. That light changes tenfold in a
second or two, and only with the right clock is the spread the same in every photograph. This sets the camera's clock.
The test gives the clock an error of 1.7 s and of -2.4 s, and requires it found within 0.3 s, and the spread within
25 % [[172](#ref-eclipseproc-realtime-measure_glare)]. With fewer than three usable photographs, or when no clock makes them agree, the clock stays and a typical glare is drawn.

**The solar filter** comes off with the first contact photograph and goes back on with the last, when they
are 4 to 30 s outside totality. When only one of them is, the other side takes as long. When neither is, it is 9 s.
The text names the beads and the diamond ring only while the filter is off.

**The corona** is held still, because the HDR stage has already joined all exposures into one picture. It fades out where the
data ends in each direction, along a smoothed line.
As the Moon moves, it uncovers a ring next to the Sun that few or no photographs show. Each direction there takes the
colour and brightness of a band 3.5 to 7.5 px outside the last photographed pixel, evened out over a degree or two, and
goes on getting brighter inward at the corona's own rate. The last pixels themselves are the noisiest, and carried inward
they showed as coloured specks along the moving Moon. The test puts coloured noise there: the ring keeps the corona's
colour within 5 % and its brightness within 12 %, and a prominence is carried on [[173](#ref-eclipseproc-realtime-fill_inward)].

### A lunar eclipse's timelapse

The Moon is held still and Earth's shadow crosses it. The stepping version shows each
moment in turn. The smooth version runs on an even clock and holds each photograph for
`timelapse.lunar_photo_hold` (0.15) of the gap on either side. In between, the shadow is drawn where the
ephemeris puts it at that instant, and those frames are marked as rendered [[174](#ref-eclipseproc-shadowmodel)]. The
drawing comes from a model fitted to the photographs:

- **The sunlit Moon:** pixel by pixel, from the moments when the pixel was outside the penumbra.
- **The shadow:** the light left at each distance from the shadow's axis, in each colour, never brighter
  further in.
- **Each moment's brightness:** against the sunlit Moon, in time between moments.

The test leaves out a moment 58 % in the umbra and fits the rest. The model draws that moment within 3.3 %
of the photograph (median), with its shadowed part 0.503 of the disc against 0.524. It requires 12 % and
0.03 [[174](#ref-eclipseproc-shadowmodel)].

**Why.** The moments of a lunar eclipse are often minutes apart. Blending two of them shows the shadow's
edge twice, and holding each one makes the shadow jump. The shadow's position is known at every instant,
and its depth and colour are in the photographs, so the frames between them can be drawn.

## The image scale from the eclipse

The Moon's radius during totality or annularity, or the Sun's fitted in the partial phases, against its
apparent size from the ephemeris gives the image scale [[175](#ref-eclipseproc-inventory-plate_scale)]. For each frame, the limb is where
the brightness is half-way between the disc and the sky, in each direction. A frame counts when that was
found over at least 180° of the limb, with its points within 0.4 % of a circle [[176](#ref-eclipseproc-gearcheck)]. The tests
recover a known telescope's focal length within 1 %, and a 3 % slip in the spacing halfway through
[[177](#ref-eclipseproc-frame_focal_check)]; the gear check finds a setup's focal length within 2 % [[178](#ref-eclipseproc-gear_check)].

**Why.** An eclipse needs no stars to measure its scale: the Sun and the Moon are discs of known size.
Taking the limb at the half-way level makes the measurement independent of the exposure and the haze.

## References

1. <a id="ref-eclipseproc-eclipse_sim"></a>Tests: [`eclipseproc/tests/eclipse_sim.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/eclipse_sim.py) and [`lunar_sim.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_sim.py).
2. <a id="ref-meeus1998-ch25-32-47"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 25, 32 and 47.
3. <a id="ref-espenak2006"></a>F. Espenak and J. Meeus (2006), *Five Millennium Canon of Solar Eclipses: −1999 to +3000*, NASA/TP-2006-214141, [NTRS 20070003587](https://ntrs.nasa.gov/citations/20070003587).
4. <a id="ref-astrocore-sunmoon"></a>Code: [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L1-L25).
5. <a id="ref-herald2014"></a>D. Herald and R. W. Sinnott (2014), "Analysis of lunar crater timings, 1842-2011", *Journal of the British Astronomical Association* 124(5), 247-253, [britastro.org](https://britastro.org/?p=213568).
6. <a id="ref-astrocore-sunmoon-shadow_k"></a>Code: [`astrocore/sunmoon.py, SHADOW_K`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L517) and [`shadow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L532).
7. <a id="ref-astrocore-sunmoon-eclipse_moon"></a>Code: [`astrocore/sunmoon.py, eclipse_moon_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L369) and [`circumstances`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L385); the table, [`astrocore/data/eclipse_moon.csv`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/data/eclipse_moon.csv), from [`dev/make_moon_limb.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/dev/make_moon_limb.py). Test: [`astrocore/tests/test_sunmoon.py, test_solar_eclipse_contacts_published`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sunmoon.py#L228).
8. <a id="ref-espenak1999"></a>F. Espenak and J. Anderson (1999), *Total Solar Eclipse of 2001 June 21*, NASA/TP-1999-209484, [eclipse.gsfc.nasa.gov](https://eclipse.gsfc.nasa.gov/SEmono/TSE2001/T01tab05.html): Tables 3 and 5, the path of the umbral shadow and local circumstances on the central line.
9. <a id="ref-espenak2004-tab05"></a>F. Espenak and J. Anderson (2004), *Total Solar Eclipse of 2006 March 29*, NASA/TP-2004-212762, [eclipse.gsfc.nasa.gov](https://eclipse.gsfc.nasa.gov/SEmono/TSE2006/TSE2006tab/TSE2006-tab05.html): Tables 3 and 5, the path of the umbral shadow and local circumstances on the central line.
10. <a id="ref-espenak-ase2005"></a>F. Espenak, NASA/GSFC, [Annular Solar Eclipse of 2005 October 03](https://eclipse.gsfc.nasa.gov/SEmono/ASE2005/ASE2005tab/ASE2005-Tab05.html), tables 3 and 5: the path of the umbral shadow and local circumstances on the central line.
11. <a id="ref-eclipseproc-ephem_check"></a>Test: [`eclipseproc/tests/ephem_check.py, contact times`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/ephem_check.py#L53-L54), [`magnitude`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/ephem_check.py#L77) and [`lunar contacts`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/ephem_check.py#L96-L97).
12. <a id="ref-giorgini1996"></a>J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597).
13. <a id="ref-eclipseproc-sessions-find_sessions"></a>Code: [`eclipseproc/sessions.py, find_sessions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L88), [`solar_session`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L251), [`shows_the_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L200) and [`lunar_session`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/sessions.py#L128).
14. <a id="ref-eclipseproc-solar_date_check"></a>Test: [`eclipseproc/tests/solar_date_check.py, sessions found by date`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/solar_date_check.py#L172-L173).
15. <a id="ref-eclipseproc-lunar_check"></a>Test: [`eclipseproc/tests/lunar_check.py, one lunar session among other nights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L162), [`coverage`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L188) and [`clock and angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L209-L210).
16. <a id="ref-eclipseproc-inventory-classify_single"></a>Code: [`eclipseproc/inventory.py, classify_single`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L139) and [`temporal_pass`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L362).
17. <a id="ref-eclipseproc-inventory-set_aside_other_days"></a>Code: [`eclipseproc/inventory.py, set_aside_other_days`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L203).
18. <a id="ref-eclipseproc-inventory"></a>Code: [`eclipseproc/inventory.py, eclipse_type`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L288).
19. <a id="ref-eclipseproc-synthetic_check"></a>Test: [`eclipseproc/tests/synthetic_check.py, exposure runs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/synthetic_check.py#L180), [`a hand override`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/synthetic_check.py#L193) and [`a soft frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/synthetic_check.py#L200).
20. <a id="ref-eclipseproc-mixed_dates_check"></a>Test: [`eclipseproc/tests/mixed_dates_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/mixed_dates_check.py).
21. <a id="ref-astrocore-calibrate-flat_normaliser"></a>Code: [`astrocore/calibrate.py, flat_normaliser`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L75). Test: [`astrocore/tests/test_flat_colour.py, test_a_flat_has_no_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flat_colour.py#L28).
22. <a id="ref-eclipseproc-calibrate"></a>Code: [`eclipseproc/calibrate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/calibrate.py#L1-L31).
23. <a id="ref-eclipseproc-calibration_check"></a>Test: [`eclipseproc/tests/calibration_check.py, the flat-fielded field`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/calibration_check.py#L146).
24. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
25. <a id="ref-eclipseproc-hdr"></a>Code: [`eclipseproc/hdr.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1-L18).
26. <a id="ref-eclipseproc-align-reg_image"></a>Code: [`eclipseproc/align.py, reg_image`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L45).
27. <a id="ref-knutsson1993"></a>H. Knutsson and C.-F. Westin (1993), "Normalized and differential convolution", *Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition*, 515-523, [doi:10.1109/CVPR.1993.341081](https://doi.org/10.1109/CVPR.1993.341081).
28. <a id="ref-eclipseproc-align-solve"></a>Code: [`eclipseproc/align.py, solve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L759) and [`align_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L131).
29. <a id="ref-evangelidis2008"></a>G. D. Evangelidis and E. Z. Psarakis (2008), "Parametric image alignment using enhanced correlation coefficient maximization", *IEEE Transactions on Pattern Analysis and Machine Intelligence* 30(10), 1858-1865, [doi:10.1109/TPAMI.2008.113](https://doi.org/10.1109/TPAMI.2008.113).
30. <a id="ref-eclipseproc-align-limb_direction"></a>Code: [`eclipseproc/align.py, limb_direction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L654) and [`limb_view`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L612), [`eclipseproc/hdr.py, moon_direction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1558).
31. <a id="ref-eclipseproc-composite-moon_direction"></a>Code: [`eclipseproc/composite.py, moon_direction`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/eclipseproc/composite.py#L824), which [`eclipseproc/hdr.py, _align_frames`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/eclipseproc/hdr.py#L1671) asks when the fitted speed is off, and [`choose_direction`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/eclipseproc/hdr.py#L1610) compares with the limb's.
32. <a id="ref-eclipseproc-hdr-choose_direction"></a>Code: [`eclipseproc/hdr.py, choose_direction`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/eclipseproc/hdr.py#L1610), and [`eclipseproc/drift.py, left`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/eclipseproc/drift.py#L187). Test: [`eclipseproc/tests/direction_choice_check.py`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/tests/direction_choice_check.py#L192).
33. <a id="ref-eclipseproc-moon_direction_check"></a>Test: [`eclipseproc/tests/moon_direction_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_direction_check.py#L103).
34. <a id="ref-eclipseproc-composite_check-3"></a>Test: [`eclipseproc/tests/composite_check.py, check_direction`](https://github.com/mayersjd/AstroProc/blob/89d70fda26519f960a19843cafcd6d8bc7c14895/_tools/eclipseproc/tests/composite_check.py#L168).
35. <a id="ref-eclipseproc-direction_choice_check"></a>Test: [`eclipseproc/tests/direction_choice_check.py`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/tests/direction_choice_check.py#L129), and [`check_camera_turned`](https://github.com/mayersjd/AstroProc/blob/5ff52a984bd9ffee2f3db05026c5536a005aa239/_tools/eclipseproc/tests/direction_choice_check.py#L143).
36. <a id="ref-eclipseproc-hdr-odd_radius_fits"></a>Code: [`eclipseproc/hdr.py, odd_radius_fits`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L236), [`its use in _prepare_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1444-L1457) and [`fit_moon_checked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L329).
37. <a id="ref-eclipseproc-align-_run_outliers"></a>Code: [`eclipseproc/align.py, _run_outliers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L549) and [`_robust_drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L533).
38. <a id="ref-eclipseproc-moon_radius_check"></a>Test: [`eclipseproc/tests/moon_radius_check.py, check_short_arcs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_radius_check.py#L39) and [`check_run_outliers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_radius_check.py#L72).
39. <a id="ref-eclipseproc-hdr-refine_moon_centre"></a>Code: [`eclipseproc/hdr.py, refine_moon_centre`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L293), [`moon_edge_points`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L257) [`refine_rescued`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L188) and [`share_refinement`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L134).
40. <a id="ref-eclipseproc-moon_centre_check"></a>Test: [`eclipseproc/tests/moon_centre_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_centre_check.py#L144).
41. <a id="ref-eclipseproc-align-_within_plausible"></a>Code: [`eclipseproc/align.py, _within_plausible`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L515), [`_drift_from`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L528) and [`their use in _place_the_rest`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L506-L510).
42. <a id="ref-eclipseproc-within_run_check"></a>Test: [`eclipseproc/tests/within_run_check.py, check_bad_within_maps`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/within_run_check.py#L34) and [`check_plausible`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/within_run_check.py#L75).
43. <a id="ref-eclipseproc-align-_within_steady"></a>Code: [`eclipseproc/align.py, _within_steady`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L450).
44. <a id="ref-eclipseproc-within_run_check-steady"></a>Test: [`eclipseproc/tests/within_run_check.py, check_steady_turn`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/within_run_check.py#L116).
45. <a id="ref-eclipseproc-tripod-links"></a>Code: [`eclipseproc/align.py, _linked_maps`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L295), [`_link_fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L273) and [`align_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L131). Test: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py) with its tripod option.
46. <a id="ref-eclipseproc-hdr_check"></a>Test: [`eclipseproc/tests/hdr_check.py, the Moon's track and the field rotation`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L307-L308), and [`a run placed by time`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L390).
47. <a id="ref-eclipseproc-align-_track"></a>Code: [`eclipseproc/align.py, _track`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L214-L231), [`its use in solve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L792) and [`_run_spread`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/align.py#L578-L598).
48. <a id="ref-eclipseproc-hdr-moon_speed_px"></a>Code: [`eclipseproc/hdr.py, moon_speed_px`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1885-L1925) and [`its use in run_hdr`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L2009).
49. <a id="ref-eclipseproc-align_track_check-check_track_speed"></a>Test: [`eclipseproc/tests/align_track_check.py, check_track_speed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/align_track_check.py#L20-L37) and [`check_speed_from_ephemeris`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/align_track_check.py#L40-L54).
50. <a id="ref-eclipseproc-hdr_check-2"></a>Test: [`eclipseproc/tests/hdr_check.py, every frame's placement`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L290-L299).
51. <a id="ref-druckmuller2009"></a>M. Druckmüller (2009), "Phase correlation method for the alignment of total solar eclipse images", *The Astrophysical Journal* 706, 1605-1608, [2009ApJ...706.1605D](https://ui.adsabs.harvard.edu/abs/2009ApJ...706.1605D).
52. <a id="ref-arxiv2507.17670"></a>"Mapping ground-based coronagraphic images to Helioprojective-Cartesian coordinate system by image registration" (2025), [arXiv:2507.17670](https://arxiv.org/abs/2507.17670): its review of eclipse alignment methods.
53. <a id="ref-eclipseproc-hdr-moon_rim_weight"></a>Code: [`eclipseproc/hdr.py, moon_rim_weight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L404).
54. <a id="ref-eclipseproc-hdr-_stack_run"></a>Code: [`eclipseproc/hdr.py, _stack_run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L863).
55. <a id="ref-eclipseproc-moon_rim_check"></a>Test: [`eclipseproc/tests/moon_rim_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_rim_check.py#L110).
56. <a id="ref-eclipseproc-hdr-stack_workers"></a>Code: [`eclipseproc/hdr.py, stack_workers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L780). Test: [`eclipseproc/tests/stack_memory_check.py, check_workers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/stack_memory_check.py#L110).
57. <a id="ref-eclipseproc-stack_memory_check"></a>Test: [`eclipseproc/tests/stack_memory_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/stack_memory_check.py#L72-L93).
58. <a id="ref-astrocore-stack-stack_memory"></a>Code: [`astrocore/stack.py, STACK_MEMORY`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1300) and [`astrocore/resources.py, stack_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/resources.py#L213).
59. <a id="ref-eclipseproc-moon_edge_check-runs"></a>Test: [`eclipseproc/tests/moon_edge_check.py, check_runs_differ`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_edge_check.py#L149), [`check_fit_and_ring`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_edge_check.py#L108) and [`check_saturated_at_the_edge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_edge_check.py#L173).
60. <a id="ref-eclipseproc-hdr-fit_moon_edge-runs"></a>Code: [`eclipseproc/hdr.py, fit_moon_edge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L652) and [`edge_profiles`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L522).
61. <a id="ref-eclipseproc-hdr-moon_edge_check"></a>Code: [`eclipseproc/hdr.py, moon_edge_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L730). Test: [`eclipseproc/tests/moon_edge_report_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_edge_report_check.py#L62).
62. <a id="ref-eclipseproc-hdr-exposure_factors"></a>Code: [`eclipseproc/hdr.py, exposure_factors`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1053).
63. <a id="ref-eclipseproc-hdr-_pair_ratio"></a>Code: [`eclipseproc/hdr.py, _pair_ratio and exposure_factors`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L990-L1069).
64. <a id="ref-eclipseproc-hdr-gain_fields"></a>Code: [`eclipseproc/hdr.py, gain_fields`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1102).
65. <a id="ref-eclipseproc-render-matching_picture"></a>Code: [`eclipseproc/render.py, matching_picture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L1172). Test: [`eclipseproc/tests/matching_picture_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/matching_picture_check.py#L43).
66. <a id="ref-eclipseproc-hdr-linearity"></a>Code: [`eclipseproc/hdr.py, linearity`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1184).
67. <a id="ref-eclipseproc-hdr-tapers_from_linearity"></a>Code: [`eclipseproc/hdr.py, tapers_from_linearity`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1243) and [`KNEE_MARGIN`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1240).
68. <a id="ref-eclipseproc-hdr-merge"></a>Code: [`eclipseproc/hdr.py, merge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1359).
69. <a id="ref-eclipseproc-hdr-edge_feather"></a>Code: [`eclipseproc/hdr.py, edge_feather`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1346).
70. <a id="ref-eclipseproc-fade_in_check"></a>Test: [`eclipseproc/tests/fade_in_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/fade_in_check.py#L70) and [`check_at_the_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/fade_in_check.py#L90).
71. <a id="ref-eclipseproc-hdr-SpeckleAcc"></a>Code: [`eclipseproc/hdr.py, SpeckleAcc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1270).
72. <a id="ref-eclipseproc-noisy_run_check-moving_moon"></a>Test: [`eclipseproc/tests/noisy_run_check.py, check_moving_moon_not_flagged`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/noisy_run_check.py#L137).
73. <a id="ref-eclipseproc-hdr_check-3"></a>Test: [`eclipseproc/tests/hdr_check.py, exposures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L281), [`brightness and seams`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L373-L374), [`structure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L382) and [`the earthshine`](<pin:eclipseproc/tests/hdr_check.py#'assert es.get("contrast_to_noise", 0) > 5, es'>), [`its pattern`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L427).
74. <a id="ref-eclipseproc-merge_taper_check"></a>Test: [`eclipseproc/tests/merge_taper_check.py, check_handover`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/merge_taper_check.py#L78).
75. <a id="ref-debevec1997"></a>P. E. Debevec and J. Malik (1997), "Recovering high dynamic range radiance maps from photographs", *Proceedings of SIGGRAPH 97*, 369-378, [doi:10.1145/258734.258884](https://doi.org/10.1145/258734.258884).
76. <a id="ref-eclipseproc-exposure_factors_check-check_shutter_errors"></a>Test: [`eclipseproc/tests/exposure_factors_check.py, check_shutter_errors and check_one_bad_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/exposure_factors_check.py#L41-L76).
77. <a id="ref-eclipseproc-render-look_natural"></a>Code: [`eclipseproc/render.py, look_natural`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L336) and [`natural_params`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L270).
78. <a id="ref-eclipseproc-render-natural_params-white"></a>Code: [`eclipseproc/render.py, natural_params: the white point`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L297-L306).
79. <a id="ref-eclipseproc-render-natural_local_contrast"></a>Code: [`eclipseproc/render.py, natural_local_contrast`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L433-L460), [`look_natural`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L336-L346) and [`its use in render_all`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L1071-L1072).
80. <a id="ref-eclipseproc-render-look_enhanced"></a>Code: [`eclipseproc/render.py, look_enhanced`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L594) and [`its note`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L7-L8).
81. <a id="ref-morgan2006"></a>H. Morgan, S. R. Habbal and R. Woo (2006), "The depiction of coronal structure in white-light images", *Solar Physics* 236, 263-272, [doi:10.1007/s11207-006-0113-6](https://doi.org/10.1007/s11207-006-0113-6).
82. <a id="ref-eclipseproc-render-quality_map"></a>Code: [`eclipseproc/render.py, quality_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L160).
83. <a id="ref-eclipseproc-render-_edge_radius"></a>Code: [`eclipseproc/render.py, _edge_radius`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L122-L157) and [`its use in quality_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L188-L195).
84. <a id="ref-eclipseproc-render-quality_map-circle"></a>Code: [`eclipseproc/render.py, quality_map: the circular edge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L191-L195).
85. <a id="ref-druckmuller2006"></a>M. Druckmüller, V. Rušin and M. Minarovjech (2006), "A new numerical method of total solar eclipse photography processing", *Contributions of the Astronomical Observatory Skalnaté Pleso* 36, 131-148, [2006CoSka..36..131D](https://ui.adsabs.harvard.edu/abs/2006CoSka..36..131D).
86. <a id="ref-eclipseproc-render_check-check_radial_profile"></a>Test: [`eclipseproc/tests/render_check.py, check_radial_profile`](https://github.com/mayersjd/AstroProc/blob/42aa7854123a8c800c196c848b86bbc5e20a8c39/_tools/eclipseproc/tests/render_check.py#L38-L57).
87. <a id="ref-eclipseproc-render-_fall_by_steps"></a>Code: [`eclipseproc/render.py, _fall_by_steps`](https://github.com/mayersjd/AstroProc/blob/28e05baeba2364b9336a0362e42cc4d1f3dadbcd/_tools/eclipseproc/eclipseproc/render.py#L372).
88. <a id="ref-eclipseproc-render_check-check_profile_frame_edge"></a>Test: [`eclipseproc/tests/render_check.py, check_profile_frame_edge`](https://github.com/mayersjd/AstroProc/blob/28e05baeba2364b9336a0362e42cc4d1f3dadbcd/_tools/eclipseproc/tests/render_check.py#L57).
89. <a id="ref-eclipseproc-streamers_check-check_no_band"></a>Test: [`eclipseproc/tests/streamers_check.py, check_no_band`](https://github.com/mayersjd/AstroProc/blob/28e05baeba2364b9336a0362e42cc4d1f3dadbcd/_tools/eclipseproc/tests/streamers_check.py#L108).
90. <a id="ref-eclipseproc-render-_extend_into_disk"></a>Code: [`eclipseproc/render.py, _extend_into_disk`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L403-L416), [`_profile_into_disk`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L419-L430) and [`their use in look_enhanced`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L614-L616).
91. <a id="ref-eclipseproc-render_check-check_enhanced_limb"></a>Test: [`eclipseproc/tests/render_check.py, check_enhanced_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L38-L55).
92. <a id="ref-eclipseproc-render-fill_limb_noise"></a>Code: [`eclipseproc/render.py, fill_limb_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L516).
93. <a id="ref-eclipseproc-render_check-check_limb_noise"></a>Test: [`eclipseproc/tests/render_check.py, check_limb_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L277).
94. <a id="ref-eclipseproc-render_check-check_natural_local_contrast"></a>Test: [`eclipseproc/tests/render_check.py, check_natural_local_contrast`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L170-L200).
95. <a id="ref-eclipseproc-render_check-check_natural_white_point"></a>Test: [`eclipseproc/tests/render_check.py, check_natural_white_point`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L203).
96. <a id="ref-eclipseproc-render-reject_dark_specks"></a>Code: [`eclipseproc/render.py, reject_dark_specks and denoise_log`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L463-L502), [`their use in look_enhanced`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L609) and [`in render_all`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L1123).
97. <a id="ref-eclipseproc-render_check-check_enhanced_noise"></a>Test: [`eclipseproc/tests/render_check.py, check_enhanced_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L129-L167).
98. <a id="ref-buades2005"></a>A. Buades, B. Coll and J.-M. Morel (2005), "A review of image denoising algorithms, with a new one", *Multiscale Modeling & Simulation* 4(2), 490-530, [doi:10.1137/040616024](https://doi.org/10.1137/040616024).
99. <a id="ref-eclipseproc-streamers"></a>Code: [`eclipseproc/streamers.py`](https://github.com/mayersjd/AstroProc/blob/938186f84f4e996101ec106fa3ad5b88d0f8b8c6/_tools/eclipseproc/eclipseproc/streamers.py).
100. <a id="ref-starck2006"></a>J.-L. Starck and F. Murtagh (2006), *Astronomical Image and Data Analysis*, 2nd edition, Springer, [doi:10.1007/978-3-540-33025-7](https://doi.org/10.1007/978-3-540-33025-7): the à trous wavelet transform and noise filtering.
101. <a id="ref-gonzalez2018-wiener"></a>R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering.
102. <a id="ref-eclipseproc-streamers_check"></a>Test: [`eclipseproc/tests/streamers_check.py`](https://github.com/mayersjd/AstroProc/blob/938186f84f4e996101ec106fa3ad5b88d0f8b8c6/_tools/eclipseproc/tests/streamers_check.py).
103. <a id="ref-eclipseproc-streamers-detail"></a>Code: [`eclipseproc/streamers.py, detail`](https://github.com/mayersjd/AstroProc/blob/938186f84f4e996101ec106fa3ad5b88d0f8b8c6/_tools/eclipseproc/eclipseproc/streamers.py#L141).
104. <a id="ref-eclipseproc-streamers_check-check_fading"></a>Test: [`eclipseproc/tests/streamers_check.py, check_fading`](https://github.com/mayersjd/AstroProc/blob/938186f84f4e996101ec106fa3ad5b88d0f8b8c6/_tools/eclipseproc/tests/streamers_check.py#L109).
105. <a id="ref-astrocore-dither"></a>Code: [`astrocore/dither.py`](https://github.com/mayersjd/AstroProc/blob/d4ab0373b7c2875ac40d51000127a58e4c2981c6/_tools/astrocore/astrocore/dither.py).
106. <a id="ref-roberts1962"></a>L. G. Roberts (1962), "Picture coding using pseudo-random noise", *IRE Transactions on Information Theory* 8(2), 145-154, [doi:10.1109/TIT.1962.1057702](https://doi.org/10.1109/TIT.1962.1057702).
107. <a id="ref-astrocore-test_dither"></a>Test: [`astrocore/tests/test_dither.py`](https://github.com/mayersjd/AstroProc/blob/d4ab0373b7c2875ac40d51000127a58e4c2981c6/_tools/astrocore/tests/test_dither.py).
108. <a id="ref-eclipseproc-render_check-check_edge_fade"></a>Test: [`eclipseproc/tests/render_check.py, check_edge_fade`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L58-L89).
109. <a id="ref-eclipseproc-render_check-check_edge_circle"></a>Test: [`eclipseproc/tests/render_check.py, check_edge_circle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L92).
110. <a id="ref-eclipseproc-render-disk_radius"></a>Code: [`eclipseproc/render.py, disk_radius`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L652-L692) and [`its use in render_all`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L1129-L1131).
111. <a id="ref-eclipseproc-hdr-sun_radius_px"></a>Code: [`eclipseproc/hdr.py, sun_radius_px`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L1928-L1948).
112. <a id="ref-eclipseproc-render_check-check_moon_disk"></a>Test: [`eclipseproc/tests/render_check.py, check_moon_disk`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L237-L274).
113. <a id="ref-eclipseproc-render-contact_look"></a>Code: [`eclipseproc/render.py, contact_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L894) and [`local_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L882).
114. <a id="ref-eclipseproc-render-contact-places"></a>Code: [`eclipseproc/render.py, _contact_places`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L929), and [`eclipseproc/contacts.py, contact_moons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/contacts.py#L46).
115. <a id="ref-eclipseproc-composite-contact_clock"></a>Code: [`eclipseproc/composite.py, contact_clock`](https://github.com/mayersjd/AstroProc/blob/32ea6638376166b47003576a0cad64472fa54ea5/_tools/eclipseproc/eclipseproc/composite.py#L799).
116. <a id="ref-eclipseproc-contact_pictures_check"></a>Test: [`eclipseproc/tests/contact_pictures_check.py`](https://github.com/mayersjd/AstroProc/blob/11ed8abb75c61816089e2d901897b20190fd6dc9/_tools/eclipseproc/tests/contact_pictures_check.py).
117. <a id="ref-eclipseproc-clockzone"></a>Code: [`eclipseproc/clockzone.py`](https://github.com/mayersjd/AstroProc/blob/32ea6638376166b47003576a0cad64472fa54ea5/_tools/eclipseproc/eclipseproc/clockzone.py).
118. <a id="ref-eclipseproc-clock_zone_check"></a>Test: [`eclipseproc/tests/clock_zone_check.py`](https://github.com/mayersjd/AstroProc/blob/32ea6638376166b47003576a0cad64472fa54ea5/_tools/eclipseproc/tests/clock_zone_check.py).
119. <a id="ref-eclipseproc-render_check-check_contact_look"></a>Test: [`eclipseproc/tests/render_check.py, check_contact_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/render_check.py#L348).
120. <a id="ref-eclipseproc-diamond"></a>Code: [`eclipseproc/diamond.py`](https://github.com/mayersjd/AstroProc/blob/5aa5c5692e2b06bce189dee7163e01a301762c0d/_tools/eclipseproc/eclipseproc/diamond.py), and [`eclipseproc/contacts.py, contact_look`](https://github.com/mayersjd/AstroProc/blob/5aa5c5692e2b06bce189dee7163e01a301762c0d/_tools/eclipseproc/eclipseproc/contacts.py#L151).
121. <a id="ref-eclipseproc-diamond_check"></a>Test: [`eclipseproc/tests/diamond_check.py`](https://github.com/mayersjd/AstroProc/blob/5aa5c5692e2b06bce189dee7163e01a301762c0d/_tools/eclipseproc/tests/diamond_check.py).
122. <a id="ref-eclipseproc-hdr_check-diamond"></a>Test: [`eclipseproc/tests/hdr_check.py, _diamond_rings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py#L215).
123. <a id="ref-eclipseproc-render-earthshine_layer"></a>Code: [`eclipseproc/render.py, earthshine_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L771).
124. <a id="ref-moon-kit"></a>NASA's Scientific Visualization Studio, [*CGI Moon Kit*](https://svs.gsfc.nasa.gov/4720): the Moon's colour map, from the LRO LROC WAC mosaic (NASA/GSFC/Arizona State University). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
125. <a id="ref-eclipseproc-moonmap-match"></a>Code: [`eclipseproc/moonmap.py, match`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/moonmap.py#L86), with [its limits](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/moonmap.py#L26), and [`eclipseproc/render.py, earthshine_visible`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/render.py#L837).
126. <a id="ref-eclipseproc-moon_match_check-found"></a>Test: [`eclipseproc/tests/moon_match_check.py, check_found`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_match_check.py#L75) and [`check_not_fooled`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_match_check.py#L88).
127. <a id="ref-eclipseproc-moon_match_check-pictures"></a>Test: [`eclipseproc/tests/moon_match_check.py, check_pictures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/moon_match_check.py#L100).
128. <a id="ref-eclipseproc-ring"></a>Code: [`eclipseproc/ring.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/ring.py#L1-L26) and [`the limb darkening`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/ring.py#L160-L161).
129. <a id="ref-gray2005-limb"></a>D. F. Gray (2005), *The Observation and Analysis of Stellar Photospheres*, 3rd edition, Cambridge University Press: limb darkening.
130. <a id="ref-eclipseproc-annular_check"></a>Test: [`eclipseproc/tests/annular_check.py, the Moon's speed and the contacts`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/annular_check.py#L219-L220).
131. <a id="ref-eclipseproc-lunar"></a>Code: [`eclipseproc/lunar.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar.py#L1-L23) and [`merge_moment`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar.py#L138).
132. <a id="ref-eclipseproc-lunar-tone"></a>Code: [`eclipseproc/lunar.py, tone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar.py#L312).
133. <a id="ref-eclipseproc-composite"></a>Code: [`eclipseproc/composite.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L1-L23).
134. <a id="ref-eclipseproc-lunar-shadow"></a>Code: [`eclipseproc/lunar_composite.py, shadow_positions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar_composite.py#L283) and [`_shadow_layout`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar_composite.py#L307).
135. <a id="ref-eclipseproc-lunar-shadow-check"></a>Test: [`eclipseproc/tests/lunar_check.py, the Earth's-shadow composite`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L60).
136. <a id="ref-eclipseproc-composite-solve_clock"></a>Code: [`eclipseproc/composite.py, solve_clock`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L546).
137. <a id="ref-eclipseproc-composite-_stack_phase"></a>Code: [`eclipseproc/composite.py, _stack_phase`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L207).
138. <a id="ref-eclipseproc-composite-phase_frames"></a>Code: [`eclipseproc/composite.py, _phase_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L905) and [`_in_window`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L889).
139. <a id="ref-eclipseproc-phase_groups_check"></a>Test: [`eclipseproc/tests/phase_groups_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/phase_groups_check.py).
140. <a id="ref-eclipseproc-composite-solve_camera_angle"></a>Code: [`eclipseproc/composite.py, solve_camera_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L450).
141. <a id="ref-eclipseproc-tripod-angle"></a>Code: [`eclipseproc/composite.py, _fit_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L399) and [`_psi_at`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L518). Test: [`eclipseproc/tests/annular_check.py, the tripod case`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/annular_check.py#L52) on [`eclipseproc/tests/eclipse_sim.py, _on_tripod`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/eclipse_sim.py#L103).
142. <a id="ref-eclipseproc-composite-moons"></a>Code: [`eclipseproc/composite.py, _moons_from_ephemeris`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L1110), and [`_lit_part`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L639).
143. <a id="ref-eclipseproc-doubtful_moon_check"></a>Test: [`eclipseproc/tests/doubtful_moon_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/doubtful_moon_check.py).
144. <a id="ref-eclipseproc-composite-sun_in_frame"></a>Code: [`eclipseproc/composite.py, _sun_in_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L113), [`_refine_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L88) and [`_restack`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L1079).
145. <a id="ref-eclipseproc-sun_align_check"></a>Test: [`eclipseproc/tests/sun_align_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/sun_align_check.py).
146. <a id="ref-eclipseproc-composite-uncover"></a>Code: [`eclipseproc/composite.py, _refine_moon`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L153), [`_sun_seen`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L140) and [`_uncover`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L190).
147. <a id="ref-eclipseproc-composite_check"></a>Test: [`eclipseproc/tests/composite_check.py, the clock and the camera's angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/composite_check.py#L176-L182), and [`the Moon's direction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/composite_check.py#L202).
148. <a id="ref-eclipseproc-mirror_check"></a>Test: [`eclipseproc/tests/mirror_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/mirror_check.py).
149. <a id="ref-eclipseproc-small-discs"></a>Code: [`eclipseproc/composite.py, smoothings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L351), [`display_radius`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L345), [`_clock_error_s`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L604) and [`_fit_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/composite.py#L399); [`astrocore/disks.py, moon_points`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/disks.py#L215). Tests: [`eclipseproc/tests/composite_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/composite_check.py) in its small-disc mode, [`eclipseproc/tests/small_disc_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/small_disc_check.py) and [`astrocore/tests/test_small_discs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_small_discs.py).
150. <a id="ref-eclipseproc-small-hdr-timelapse"></a>Code: [`eclipseproc/imaging.py, limb_rms_limit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/imaging.py#L132), [`eclipseproc/hdr.py, radius_tol`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/hdr.py#L92), [`eclipseproc/timelapse.py, _video_sun_radius`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L1355) and [`PATH_MAX_ENLARGE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L662). Tests: [`eclipseproc/tests/hdr_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/hdr_check.py) and [`eclipseproc/tests/timelapse_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/timelapse_check.py) in their small-disc modes.
151. <a id="ref-eclipseproc-small-annular"></a>Code: [`eclipseproc/smallfit.py, refine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/smallfit.py#L48), [`mosaic_lum`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/smallfit.py#L24), [`eclipseproc/ring.py, _ephemeris_moon`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/ring.py#L371), [`_motion`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/ring.py#L96) and [`eclipseproc/inventory.py, _small_sun_radius`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L511). Test: [`eclipseproc/tests/annular_check.py`, the short lens case](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/annular_check.py).
152. <a id="ref-eclipseproc-timelapse-_cut_burst"></a>Code: [`eclipseproc/timelapse.py, _cut_burst`](https://github.com/mayersjd/AstroProc/blob/5634efe2711b6bd65c819acb2be2c77602c8b594/_tools/eclipseproc/eclipseproc/timelapse.py#L506-L525).
153. <a id="ref-eclipseproc-timelapse-_burst_jobs"></a>Code: [`eclipseproc/timelapse.py, _burst_jobs`](https://github.com/mayersjd/AstroProc/blob/5634efe2711b6bd65c819acb2be2c77602c8b594/_tools/eclipseproc/eclipseproc/timelapse.py#L525-L546).
154. <a id="ref-eclipseproc-timelapse-_align_shift"></a>Code: [`eclipseproc/timelapse.py, _align_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L232).
155. <a id="ref-eclipseproc-timelapse-_moon_track"></a>Code: [`eclipseproc/timelapse.py, _moon_track`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L315) and [`_path_model`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L273).
156. <a id="ref-eclipseproc-timelapse-_totality_frames"></a>Code: [`eclipseproc/timelapse.py, _totality_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L967).
157. <a id="ref-eclipseproc-burst_steps_check"></a>Test: [`eclipseproc/tests/burst_steps_check.py`](https://github.com/mayersjd/AstroProc/blob/5634efe2711b6bd65c819acb2be2c77602c8b594/_tools/eclipseproc/tests/burst_steps_check.py).
158. <a id="ref-eclipseproc-timelapse_check"></a>Test: [`eclipseproc/tests/timelapse_check.py, the Sun held still`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/timelapse_check.py#L385), [`the Moon's path`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/timelapse_check.py#L389), [`totality steady`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/timelapse_check.py#L394) and [`the beads`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/timelapse_check.py#L402).
159. <a id="ref-eclipseproc-timelapse-_corona_alpha"></a>Code: [`eclipseproc/timelapse.py, _corona_alpha`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/timelapse.py#L820) and [`eclipseproc/realtime.py, taper`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L507).
160. <a id="ref-eclipseproc-contact_video_check"></a>Test: [`eclipseproc/tests/contact_video_check.py`](https://github.com/mayersjd/AstroProc/blob/de2f026538c63d25319e6e3c6becbde4b236dc88/_tools/eclipseproc/tests/contact_video_check.py).
161. <a id="ref-eclipseproc-timelapse-_contact_moons"></a>Code: [`eclipseproc/contacts.py, contact_moons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/contacts.py#L46). Test: [`eclipseproc/tests/contact_place_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/contact_place_check.py).
162. <a id="ref-eclipseproc-timelapse-_contact_look"></a>Code: [`eclipseproc/contacts.py, contact_look`](https://github.com/mayersjd/AstroProc/blob/de2f026538c63d25319e6e3c6becbde4b236dc88/_tools/eclipseproc/eclipseproc/contacts.py#L151), [`_glare_fall`](https://github.com/mayersjd/AstroProc/blob/de2f026538c63d25319e6e3c6becbde4b236dc88/_tools/eclipseproc/eclipseproc/contacts.py#L103) and [`eclipseproc/timelapse.py, _brightness_from_others`](https://github.com/mayersjd/AstroProc/blob/de2f026538c63d25319e6e3c6becbde4b236dc88/_tools/eclipseproc/eclipseproc/timelapse.py#L930).
163. <a id="ref-eclipseproc-totality_hold_check"></a>Test: [`eclipseproc/tests/totality_hold_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/totality_hold_check.py).
164. <a id="ref-eclipseproc-realtime"></a>Code: [`eclipseproc/realtime.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py). Test: [`eclipseproc/tests/realtime_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py).
165. <a id="ref-eclipseproc-realtime-schedule"></a>Code: [`eclipseproc/realtime.py, schedule`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L289) and [`Photos`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L340). Test: [`eclipseproc/tests/realtime_check.py, schedule_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py#L59) and [`words_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py#L208).
166. <a id="ref-lola-ldem16"></a>G. A. Neumann (2010), *Lunar Reconnaissance Orbiter Lunar Orbiter Laser Altimeter gridded data records*, NASA Planetary Data System, data set LRO-L-LOLA-4-GDR-V1.0: elevation map [LDEM_16](https://imbrium.mit.edu/DATA/LOLA_GDR/CYLINDRICAL/IMG/LDEM_16.LBL), 16 pixels per degree (1.9 km).
167. <a id="ref-astrocore-lunarlimb"></a>Code: [`astrocore/lunarlimb.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lunarlimb.py). Test: [`astrocore/tests/test_lunarlimb.py, test_contacts_at_the_edge_of_the_path`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lunarlimb.py#L23) and [`test_a_mountain_shows_where_it_stands`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lunarlimb.py#L60).
168. <a id="ref-quaglia2021"></a>L. Quaglia, J. Irwin, K. Emmanouilidis and A. Pessi (2021), "Estimation of the eclipse solar radius by flash spectrum video analysis", *The Astrophysical Journal Supplement Series* 256(2), 36, [doi:10.3847/1538-4365/ac1279](https://doi.org/10.3847/1538-4365/ac1279).
169. <a id="ref-astrocore-lunarlimb-moon_shift"></a>Code: [`astrocore/lunarlimb.py, moon_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lunarlimb.py#L146) and [`dev/make_moon_limb.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/dev/make_moon_limb.py). Test: [`astrocore/tests/test_lunarlimb.py, test_contacts_at_the_edge_of_the_path`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lunarlimb.py#L23).
170. <a id="ref-turyshev2022"></a>S. G. Turyshev and V. T. Toth (2022), "Resolved imaging of exoplanets with the solar gravitational lens", [arXiv:2204.04866](https://arxiv.org/abs/2204.04866): equation 9, Baumbach's (1937) brightness of the corona.
171. <a id="ref-eclipseproc-realtime-light"></a>Code: [`eclipseproc/realtime.py, light`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L49). Test: [`eclipseproc/tests/realtime_check.py, picture_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py#L136).
172. <a id="ref-eclipseproc-realtime-measure_glare"></a>Code: [`eclipseproc/realtime.py, measure_glare`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L119). Test: [`eclipseproc/tests/realtime_check.py, glare_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py#L109).
173. <a id="ref-eclipseproc-realtime-fill_inward"></a>Code: [`eclipseproc/realtime.py, fill_inward`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/realtime.py#L439). Test: [`eclipseproc/tests/realtime_check.py, limb_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/realtime_check.py#L178).
174. <a id="ref-eclipseproc-shadowmodel"></a>Code: [`eclipseproc/shadowmodel.py, fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/shadowmodel.py#L82) and [`shadow_x`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/shadowmodel.py#L45); [`eclipseproc/lunar_timelapse.py, _model_renderer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/lunar_timelapse.py#L149). Test: [`eclipseproc/tests/lunar_check.py, the shadow model`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/lunar_check.py#L90).
175. <a id="ref-eclipseproc-inventory-plate_scale"></a>Code: [`eclipseproc/inventory.py, plate_scale`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/inventory.py#L577).
176. <a id="ref-eclipseproc-gearcheck"></a>Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/eclipseproc/gearcheck.py).
177. <a id="ref-eclipseproc-frame_focal_check"></a>Test: [`eclipseproc/tests/frame_focal_check.py, a known telescope`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/frame_focal_check.py#L111) and [`a 3 % slip`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/frame_focal_check.py#L124).
178. <a id="ref-eclipseproc-gear_check"></a>Test: [`eclipseproc/tests/gear_check.py, the focal length from the Moon`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/eclipseproc/tests/gear_check.py#L123).
