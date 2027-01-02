# How deep-sky processing works

This page explains the methods behind [deep-sky processing](README.md): what each step does, why it
is done that way, where the method comes from, and which test checks it. It is for readers who want
to know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings). Most of the code lives in astrocore,
which comet processing shares.

Most checks quoted here come from `tests/synthetic_check.py`. It renders two nights of a synthetic
nebula at 300 mm whose every star, colour, drift and defect is known, and runs the real command line on
them [[1](#ref-deepskyproc-synthetic_check)].

## Sorting and grading frames

Each frame is measured at reduced size: its stars, their size and roundness, the sky level and the
noise [[2](#ref-astrocore-frames-process_file)]. A folder named like `bias`, `dark` or `flat` sets the class. Otherwise the frame's
own numbers decide [[3](#ref-astrocore-inventory-classify_single)]:

- **Light:** at least 12 stars, or at least 3 stars with bright structure, such as a nebula's core in a
  short exposure.
- **Flat:** starless, lit at least 5 times above its noise, exposed for 5 s or less.
- **Bias:** starless, 1/1000 s or shorter. **Dark:** any other starless frame.

A starless frame taken between two lights with the same settings is a light under cloud [[4](#ref-astrocore-inventory-temporal_pass)].
A "dark" brighter in the middle than in the corners by more than `inventory.dark_max_lit_adu` (0.3 ADU)
caught light through the optics, and is rejected [[5](#ref-astrocore-inventory-reject_lit_darks)]. The test checks both: two frames are
rejected for their reasons, and darks that leaked light are rejected [[6](#ref-deepskyproc-synthetic_check-2), [7](#ref-deepskyproc-synthetic_check-3)].

Lights of one optics, ISO and exposure (within 15 %) form a **light group**. Each frame is graded
against its group's medians [[8](#ref-astrocore-inventory-grade_group)]. It is rejected when:

- its stars are 1.5 times larger;
- they are elongated beyond 1.6, or 1.3 times the group's usual, whichever is larger;
- it has under half the stars;
- its sky is 2.5 times brighter. The test rejects a trailed frame and a cloudy one [[6](#ref-deepskyproc-synthetic_check-2)].

All of a frame's stars count, also when there are more than the 400 brightest that are measured: the rest
are counted, less the share of the measured ones that turned out not to be stars. So a frame that dimmed
until 40 % of 2,000 stars are left is rejected, although it still has 800 [[9](#ref-astrocore-star-count)].

A frame taken before noon belongs to the night that began the evening before [[10](#ref-deepskyproc-synthetic_check-4)].

**Why.** A library holds frames from many nights and programs, often with nothing in their names to say
what they are, so the frames are sorted by their own content. A frame's stars are the plainest sign of
a light, and a dark or bias has none. A leaky dark is rejected because subtracting it would take real
sky away in the optics' vignetting pattern. Grading against the group's own medians, not fixed limits,
works for any camera, focal length and sky. The common alternative is a fixed quality score with a
user-set cut-off, as stacking programs such as Siril offer [[11](#ref-siril-stacking)]; it needs a number chosen per
setup. The four limits are judgements.

## Calibration

### Which calibration frames

Each light group gets a bias of the same camera and ISO, and a dark of the same ISO and exposure
(within 15 %). The night's own frames come first, then the calibration library, nearest in date. A
set of fewer than `calibrate.min_dark_frames` (5) loses to a larger set scaled to the exposure. With
no dark of that exposure, the bias plus the dark current of another exposure, scaled to the lights', is used
[[12](#ref-astrocore-inventory-plan_group)]. The test checks the night's own darks for one group and a scaled dark for another
[[13](#ref-deepskyproc-synthetic_check-5)].

The dark to scale is chosen by the noise it would bring in, which is the exposure ratio divided by the
square root of its number of frames, in units of one frame's read noise [[14](#ref-astrocore-dark-choice)]:

- above 1 the dark isn't used, and the lights get the bias only;
- between 0.5 and 1 the least noisy set wins;
- below 0.5 a set counts as quiet, and among those the night's own comes first, then the nearest exposure
  and date.

So five 1 s darks of the same night (6.7 for 15 s lights) lose to twenty 20 s darks from the library
(0.17), and twelve 10 s darks of the night (0.43) win over it [[14](#ref-astrocore-dark-choice)].

A mono camera's lights take only flats through their own filter, because each filter has its own dust and vignetting. A flat that names no
filter can still be taken when there is nothing better, and the plan says so. Darks and bias frames are the same behind any filter
[[15](#ref-astrocore-mono-flats)].

**Why.** Every light gets the same master taken off, so its noise becomes a pattern that all the lights
share, and stacking averages it down only as far as the frames were shifted against each other. A short dark is nearly all
read noise, and scaling it up scales that noise too [[14](#ref-astrocore-dark-choice)]. Darks of the same night have the right
temperature, which is why they come first when they are quiet; with a fitted dark current (*Dark
optimisation*, below) an older set follows the temperature as well. The common alternative, always the
nearest exposure or the nearest date, ignores the noise. The limits 0.5 and 1 are judgements.

**Flats** are chosen by how well each candidate explains the lights' own vignetting: the lights' median
sky divided by the flat should leave only a smooth plane. "No flat" is scored too. The lights' dark (or,
without one, their bias) is subtracted from their sky first, as each flat's own dark flat or bias is
subtracted from it. Otherwise a camera offset that the file doesn't state, as in FITS files with no
`PEDESTAL` keyword, would dilute the vignetting, and "no flat" could fit better than the right flat.
Among flats that fit about as well as the best (within 15 %), the one nearest in date wins [[16](#ref-astrocore-inventory-flat_check)]. The test's library
holds a decoy flat closer in date that fits worse, and the matching flat is chosen [[17](#ref-deepskyproc-synthetic_check-6)].

**A flat's colour** says something about its light source, not about the sky, so each colour of a flat is scaled to
reach 1 where the flat is brightest (the 95th percentile). Local means are used for that, not single pixels: noise
spreads the pixels' values, and in a faintly exposed flat the brightest ones are mostly noise. Red is often the
faintest colour, would be scaled too low, and would leave the lights too red. In the test, a faint flat's colours
come out within 1 % of each other [[18](#ref-astrocore-calibrate-flat_normaliser)].

**Dust that has moved.** A flat from another session may have dust shadows that the lights no longer have, and
dividing by it leaves a bright spot at each. With `calibrate.flat_dust` on, up to 12 of the group's lights
are calibrated without a flat, and their median is compared with the flat at each of its shadows. The
flat's shadow, as a profile against the field around it, is fitted to the lights by least squares. That gives
the share of the shadow that the lights have: 1 when the dust is still there, 0 when it is gone. The same fit
at 12 places around the shadow gives the share's error. When the share plus twice its error is under a half,
the shadow is filled in: the flat is divided by the shadow's smoothed profile, which fades out around it.
The vignetting and the pixels' own differences stay. This is done in a copy of the master that only this
group uses [[19](#ref-astrocore-flatdust)]. Nothing is changed when:

- the flat is from the lights' own session;
- fewer than 3 lights can be read, or their black level isn't known (no bias, no dark, none in the file);
- the lights can't tell, as with a nebula over the spot.

In the test, a flat has three shadows and the lights have one of them, and a new one of their own. The other
two are gone from the flat afterwards, to 0.6 % at 99.9 % of its pixels, the third is kept, and the calibrated
lights are even to 1.2 % where the old dust was [[19](#ref-astrocore-flatdust)].

**No flats.** With `calibrate.synthetic_flat` on, a group with no flat gets one fitted to its lights' own
sky. Up to 15 lights are calibrated without a flat, each colour's sky is taken as the median of blocks
of 16 x 16 of its pixels (which leaves the stars out), and the frames' median is taken. That sky is fitted,
in logarithms, by a plane plus a bowl around a centre near the middle. The plane is the sky's gradient,
left for the finish, and only the bowl becomes the flat. It is not used when the corners fall off by
under 2 % or over 70 %, or when the fit misses the sky by more than about 3 %, as with a nebula
filling the field [[20](#ref-astrocore-synthflat-build)]. It is approximate: it corrects the fall-off toward the
corners, not dust. The calibration log, `calibration.json`, each stack's `report.json` (`flat`),
`stacks.csv` and the Results tab's summary say when it was used.

**Why darks this way.** Dark current grows with exposure time, so a dark of another exposure can be
scaled once the bias is taken out [[21](#ref-berry2005)]. A master from one or two frames carries their noise into
every light, and stacking can't average it away, because every light gets the same master; a scaled,
larger set has less [[21](#ref-berry2005)]. The minimum of 5 frames is a judgement.

**Why flats by fit, not by date alone.** Dust moves and a flat from another session can leave dust
shadows; the usual rule is "the flat from the same night" [[21](#ref-berry2005)]. But a flat can be badly exposed or
taken with a different setup. Scoring candidates on the lights' own vignetting picks the flat that
fits, and the date only breaks ties. Its vignetting is then right even when its dust is not, which is why
only the dust is repaired. The alternatives lose more: flats taken every night are best but aren't always
there; a flat with all its dust smoothed away leaves the dust that hasn't moved in the lights; and the fixed
sensor pattern (below) takes a constant off each frame, while a flat's error grows with the light.

### Masters and bad pixels

Masters are sigma-clipped means, made in two streaming passes from at most 64 frames
[[22](#ref-astrocore-calibrate-combine)]. Masters from the library are built once, named by a hash of their inputs, and shared by
every night that uses them [[23](#ref-astrocore-calibrate-master_key)]. So are those from frames in the target's folder that were shot
on a date without lights, because they serve several nights [[24](#ref-astrocore-calibrate-master_dest)].

A **ready-made master** from another program is used as it is. Values from 0 to 1 are put on the scale of a 16-bit
camera file, and a master flat has no dark flat or bias taken off, since its own were taken off before. When darks are
chosen, it counts as the number of frames its header or history gives, or as 16, a judgement, when it gives none. The
test calibrates a light with masters from 0 to 1 and with 16-bit ones, and requires the same picture within 0.02 of a
camera unit [[25](#ref-astrocore-ready-made)].

**Why.** Public data and nights begun in another program often have only the masters. Treated as a set of one frame, a
master would be passed over as too noisy, and several flats in one folder would be averaged into one that fits none of
the filters. The alternative is to ask people to complete the headers of masters that lack the gain or the focal
length. The plan names what was missing instead, so that the match can be checked.

Hot pixels come from the dark, or from the median of the
lights when there is no dark, and are replaced by their same-colour neighbours [[26](#ref-astrocore-calibrate-hot_from_dark)].

New hot pixels appear after a dark was made. So with a dark, the median of up to nine of the night's lights is searched
for the ones it doesn't have. On a night without dithering a star is as steady on the sensor as a hot pixel, so the
two are told apart by their width: a pixel counts as hot when none of the eight around it, of whatever colour,
has a tenth of its light, and when it is bright in all the lights but one at most. That is only safe when the stars are
wider, so the night's own bright stars are measured first. When they are narrower than about 1.7 pixels, the limit is a
twenty-fifth in place of a tenth, and only bright pixels are judged. A colour whose stars light no neighbours, as behind a
narrow filter on a colour camera, isn't searched. The test has stars of 1.2 to 4.5 pixels, dithered and not, and requires
that no star pixel is marked, and on a night without dithering that more than nine in ten of the hot ones are [[27](#ref-astrocore-calibrate-lone_pixels)].

With no dark and no stored map, all of the camera's hot pixels are looked for that way, fainter ones too. One of the
pixels around may then be hot itself, and a colour without stars to measure is searched as well. The second case is for a
dithered night, whose stars fade in the median. It also means that stars under 2 pixels wide, not dithered and behind an
H-alpha filter on a colour camera, are still taken for hot pixels [[28](#ref-astrocore-calibrate-no_dark)].

**Why.** The stack's outlier rejection takes a hot pixel out only when the stars move across it. Dithering, or
darks from the same night, make this step needless; without them, the lights are the only record of a new hot pixel.

Cold pixels are those far below the rest of their colour in the dark, or below half their
neighbours in the flat. A row or column that is more than half bad is dead, and all of it is
replaced from the good pixels beside it [[29](#ref-code:astrocore/calibrate.py:bad_pixel_map), [30](#ref-test:astrocore/tests/test_bad_pixels.py:test_dead_column_repaired_from_its_neighbours)]. Each camera's map (per sensor size) is kept beside the
shared masters, the one from the newest darks; a night with no darks uses it, and the calibration index says which map each light group used
[[31](#ref-code:astrocore/calibrate.py:load_bad_map)].

**Why.** A clipped mean keeps most of a mean's lower noise while dropping a cosmic-ray hit or a stray
bright frame; a median is the common alternative and is noisier for the same frames [[21](#ref-berry2005)]. A hot
pixel is replaced rather than subtracted because its dark signal is also noisier than its
neighbours' [[21](#ref-berry2005)].

### Dark optimisation

With `calibrate.dark_optimise` on, each light gets the bias plus k times the dark current, with k fitted
to that light's own pattern of warm and hot pixels [[32](#ref-astrocore-calibrate-fit_dark)]. The test makes the second night 1.5 times
warmer than the library darks; the fitted k must come out between 1.35 and 1.65 [[33](#ref-deepskyproc-synthetic_check-7)].

k is held between 0 and 3, or 3 times what the exposures give when the dark is scaled up. When the lights show less than a fifth of that,
the log says so and names the dark, because the dark then does next to nothing; both numbers are in
`report.json` under `dark_current` [[34](#ref-astrocore-dark-fit)].

**Why.** Dark current doubles for every few degrees of sensor temperature, and an uncooled DSLR warms
and cools through a night [[21](#ref-berry2005)]. A dark taken at another temperature leaves warm pixels over- or
under-subtracted. Fitting k to each light follows the temperature. The alternative, darks matched by
temperature, needs a cooled camera or a temperature for every frame, which a DSLR doesn't record.

### Amp glow

Circuits beside some sensors give off heat or near-infrared light, which shows in a dark as a soft glow in a corner or along
an edge [[35](#ref-zwo-ampglow)]. It needn't grow with exposure as the dark current does [[36](#ref-beltrame-cmos)], so a dark that is scaled whole can leave some of it in
the picture, or cut a dark hole there [[35](#ref-zwo-ampglow)]. When a dark is scaled or fitted to the lights, the glow is therefore looked for first [[37](#ref-astrocore-ampglow)]:

1. **Finding it.** The dark, with the bias taken off, is cut into blocks of 32 px, and each block's median taken. Blocks that stand 6 times
   their own scatter above the rest, and 2 raw units at least, are glow when they touch each other and cover less than 40 % of the
   frame. Light over more of it is taken for uneven dark current.
2. **How it grows.** The nearest shorter and longer darks of the same camera and ISO, at least 1.5 times apart in exposure, show how strong the
   same glow is in them. Straight lines join the exposures measured, starting from none at no exposure.
3. **Taking it off.** The glow is subtracted at the strength that the lights' exposure asks for, and only the rest is scaled by the
   dark current.

With darks of one exposure only, the dark is scaled whole and a warning says so. A sensor without glow is calibrated exactly as before.
In the test, a glow that is 60 raw units strong at 60 s and 100 at 300 s must be taken out of a 120 s light to within 6 units, where the
whole dark leaves over 25 [[37](#ref-astrocore-ampglow)].

**Why.** The usual advice is never to scale darks of a camera with glow [[35](#ref-zwo-ampglow), [36](#ref-beltrame-cmos)], and darks of the lights' own exposure are
still the best answer. This helps when there are none, but some of two other exposures. No law is assumed for the glow's growth, because it
differs from sensor to sensor.

## Stacking

### Registration

Each calibrated light's stars are measured at half resolution. One frame, the reference, sets the
framing that the others are moved to, so the stack's picture is that frame's field. It is chosen in three
steps [[38](#ref-astrocore-reference-frame)]:

1. the frames are matched to the sharpest one with plenty of stars; when fewer than half match, the
   target was somewhere else in the picture then, and the sharpest of the others is tried too;
2. for each frame, the part of its field that the group's frames cover is averaged over the group;
3. the reference is the sharpest frame whose cover is within 3 percentage points of the best one's.

When that isn't the sharpest frame, the log names both and what each covers, and `reference_choice` in
`report.json` keeps it. Each frame is matched to it by triangles of bright stars,
whose shapes don't change under shift, rotation or scale; matching triangles vote for star pairs, and
RANSAC picks the pairs that agree [[39](#ref-astrocore-stars-match)]. All matched stars then give the frame's shift, rotation and
a small change of scale, by least squares [[40](#ref-astrocore-stars-similarity_lsq)]. The test compares each frame's transform with the
true one at three points of the frame: the error must stay under 0.15 px [[41](#ref-deepskyproc-synthetic_check-8)].

A frame whose scale differs from the reference's by more than 5 % is left out, since nothing in one
night's frames from one lens changes it that much. When a tenth of the frames or more are left out, a
warning gives the commonest reason and names them [[38](#ref-astrocore-reference-frame)].

**Why.** The frames of a night drift, rotate a little and change scale slightly with refraction and
focus. Triangle matching finds the transform without knowing it in advance, from star lists alone; it
is the method of Groth and of Valdes and colleagues [[42](#ref-valdes1995-groth)]. RANSAC keeps wrong pairs, such as two
stars mistaken for each other, from pulling the fit [[43](#ref-fischler1981)]. The common alternative,
cross-correlating the whole frame, finds a shift but not a rotation, and a bright nebula or a gradient
pulls it.

The sharpest frame alone is the usual choice of reference, but it is often one of the first, taken before
the target was centred. The rest of the night then falls partly outside its field, and a strip of the
stack is made of a few frames only. The test takes three sharp frames and then moves the target by 15 %
of the picture's height: the reference must be the sharpest of the later frames, which the group covers
by more than 95 %, not one of the first three, covered by less than 90 % [[38](#ref-astrocore-reference-frame)]. The
alternative, a picture large enough for every frame's field, keeps the thin strips and leaves them to be
cropped.

The scale's limit is there to catch wrong matches. It has to leave room for focusing: moving a lens's
elements changes its focal length slightly, so the image of a night's soft frames can be a few percent
smaller than that of the sharp ones. In the test, twenty frames that are 3.2 % smaller than the sharpest
must all be stacked [[38](#ref-astrocore-reference-frame)].

### Lens distortion

A lens draws a star a little closer to the middle of the picture, or further from it, than the ideal
picture would, by an amount that grows quickly toward the corners [[44](#ref-brown1971)]. Frames framed alike are
distorted alike and line up. When the mount was moved or the camera turned, the same star sits at another
distance from the middle, and no shift, rotation and scale can bring its two images together at the edges.

With `stack.distortion` on `auto`, the stars matched so far are used to pair more of them outward, and a
polynomial of degree 2 or 3 in each axis is fitted to all of them. It replaces the plain alignment of that
frame only when three things hold [[45](#ref-astrocore-lensmap-fit)]:

- at least 24 stars for degree 2, or 40 for degree 3, are paired;
- stars left out of the fit, a fifth at a time, land within 0.7 times the plain alignment's error, and at
  least 0.1 px closer;
- the fit is certain to 0.75 px everywhere the two frames overlap, corners included.

Otherwise the frame is aligned as before. The frame is still resampled only once, and the fixed pattern
and Bayer drizzle follow the same mapping. The test draws two framings, 3 degrees and about 420 px apart,
through a lens that moves its corners by 1.2 %: the mapping must be right to 0.1 px for the middle half of
the overlap and within 0.5 px everywhere, where the plain alignment is off by more than 5 px. A second
test makes sure that it isn't used when the lens is perfect or the frames hardly moved [[45](#ref-astrocore-lensmap-fit)].

**Why.** The distortion between two framings is smooth, so a low polynomial follows it; astronomical image
headers describe a camera's distortion the same way [[46](#ref-shupe2005)]. A polynomial with too few stars bends
wildly between and beyond them, so it is judged on stars it hasn't seen [[47](#ref-stone1974)] and by its own
uncertainty at the corners. The main alternative is to measure the lens's distortion once, from a plate
solve, and undo it in every frame. That needs a plate solver and a solve that includes distortion; the
stars of the frames themselves are always there. The finished picture's own plate solve does follow the
distortion (*The lens in the plate solve*, below).

### Brightness, weights and rejection

Each frame's brightness is matched to the reference by the median flux ratio of matched stars, and its
sky level by an offset per colour [[48](#ref-astrocore-stack)]. Frames are weighted by one over their noise squared
[[49](#ref-astrocore-stack-wts)]. With `stack.weights` on `quality`, each weight is also multiplied by (best FWHM / FWHM)²,
(best elongation / elongation) and the frame's star count against the group's median (at most 1), so
soft, trailed and clouded frames count for less. A faint star's light spreads over an area that grows as
FWHM² × elongation, so its signal-to-noise squared, which sets how deep the stack goes, falls by just those
factors [[49](#ref-astrocore-stack-wts)]. The weights, the formula and each part of it are in `report.json` under `weighting`.

With `stack.weights` on `auto` (the default), the group's own best frames decide between the two. The sky
that a star covers, FWHM² × elongation, is compared: the median frame's against the median of the best
quarter. At 1.7 times or more the group is uneven and gets the `quality` weights; below that, or with fewer
than 12 measured frames, it gets the `noise` weights. In the tests, a group of like frames and one with 30 %
poor frames keep exactly the noise weights, and one with 70 % trailed frames gives stars at least 15 %
rounder than with noise weights [[50](#ref-astrocore-stack-auto-weights)].

**Why `auto`.** The grading's limits are relative to the group's median, so they move with a night on which
most frames are poor. Rejecting more frames would lose light: a soft frame still adds signal on a smooth
nebula. Weighting keeps it and lets the sharp frames set the stars. It has a price: weights further from
one over the noise squared raise the background noise, the more the fewer frames carry the weight. When a
third of the frames hold nearly all of it, the noise is about 1.7 times higher (the square root of 3) than
with all of them. So an even night, which has nothing to gain, keeps the plain weights, and `noise` can be
set for a target that is all faint, smooth nebula. The 1.7 and the 12 are judgements: the scatter of a few
frames' measurements alone makes one of them look best.

The stack is made in two streaming passes, so memory doesn't grow with the frame count. The first pass
makes each pixel's weighted mean and spread. The second compares each frame's value with the mean and
spread of the **other** frames. It leaves the value out when it lies beyond a Student's t limit, set to
reject as rarely as a `stack.clip_sigma` (3) sigma clip would on Gaussian noise [[51](#ref-astrocore-stack-_t_thresholds)]. A stack of fewer than
`stack.min_clip_frames` (5) frames isn't clipped [[51](#ref-astrocore-stack-_t_thresholds)]. The test keeps rejection to under 1 % of good
pixels, and reaches at least three quarters of the noise reduction the frame count allows
[[52](#ref-deepskyproc-synthetic_check-9), [53](#ref-deepskyproc-synthetic_check-10)].

`stack.rejection` picks another way to find the outliers; the default, `sigma`, is the one above. With
`winsorized`, three more passes find a centre and spread that outliers can't pull: each value is pulled in to
the centre ± 1.5 spreads, and the spread of what results, times 1.134 (what such clamping takes off a normal
distribution's spread), is the next spread. The last pass leaves out the values beyond the same Student's t
limit around that centre [[54](#ref-astrocore-stack-rejection)]. With `esd`, each pixel's values are tested
one at a time by the generalized extreme studentized deviate test: the value furthest from the mean of the
rest is taken out, up to 30 % of them, and the outliers are as many as the last one that lay beyond its
critical value [[54](#ref-astrocore-stack-rejection), [55](#ref-rosner1983)]. That needs every frame's
values at once, so the frames are read again for each band of rows that fits in memory. `auto` uses ESD up
to 20 frames and Winsorized above. Bayer drizzle keeps `sigma`. The tests stack frames with a satellite
trail, a cosmic ray and hot pixels: each method takes all of them out and rejects under 0.3 % of the plain
sky [[54](#ref-astrocore-stack-rejection)].

A gradient that changes during the night (the Moon rising, twilight) sits differently in each frame, and
one offset per colour leaves a trace of every version of it in the stack. With
`stack.local_normalization` on `plane`, `quadratic` or `smooth` (off by default), each frame's sky is
matched to the reference's place by place instead. Each frame's sky is kept as medians in cells of
64 x 64 pixels, which leaves out the stars. After registration, the reference's cells are read where
the frame's land, and the difference is fitted by the chosen surface. A nebula is in both and cancels.
That surface then takes the place of the single offset [[56](#ref-astrocore-localnorm-correction)]. The report
says how much each frame's gradient differed from the reference's (`ln_spread`).

Saturated pixels (raw level at least 0.85 of clipping) and the area outside the flat's usable field are
left out of each frame, so the stack stays linear [[48](#ref-astrocore-stack)]. Where a star is saturated in every
frame, it is filled with the brightest value in the stack or beside such pixels, so that star cores show white
[[57](#ref-astrocore-stack-fill_clipped)].

**Why.** Weighting by inverse variance gives the least noise for independent measurements [[58](#ref-taylor1997)]. A
plain sigma clip compares a value with a mean and spread that include it. In a small stack, one outlier
can then never lie more than (N − 1)/√N sigma out, 2.3 sigma for 7 frames, so a 3-sigma clip never
fires [[51](#ref-astrocore-stack-_t_thresholds)]. Leaving the frame out of its own mean and spread, and using Student's t for the few
frames left, rejects satellite trails even in small stacks at the same false-rejection rate as a sigma
clip on many frames. Common alternatives are a median, which is noisier [[21](#ref-berry2005)], and winsorized or
linear-fit clipping, which Siril offers [[11](#ref-siril-stacking)]. Winsorizing keeps a large stack's outliers
from widening the spread they are judged by, and ESD finds several outliers in one pixel where a single test
of the furthest value is fooled by the others widening the spread [[55](#ref-rosner1983)]. Linear-fit
clipping isn't offered: it fits each pixel's values against the frames' brightness, which needs every value at
once, and the stack keeps its memory independent of the frame count.

### Satellite and plane trails

Each calibrated frame is searched for straight streaks while it is measured. The smooth sky and the
stars are taken out, and a probabilistic Hough transform finds line pieces. Each line is then checked
along its whole length against the sky beside it [[59](#ref-astrocore-trails), [60](#ref-duda1972)]. A streak at the same place in several
frames is a feature of the sky or the sensor and is kept. With `stack.trails` on `mask` (the default),
each trail's pixels are left out of their frame before both passes [[59](#ref-astrocore-trails)]. The tests remove a trail
from stacks of 11, 6 and 3 frames: on the trail, the stack must match the sky beside it within 3 noise
levels. They also find no trail on the night that has none [[61](#ref-deepskyproc-synthetic_check-11), [62](#ref-deepskyproc-synthetic_check-12), [63](#ref-deepskyproc-synthetic_check-13)].

**Why.** The clip removes a trail only in a stack large enough to clip, and two frames with trails over
the same sky pull the mean up. Masking each trail before stacking removes it at any frame count. The
Hough transform is the standard way to find straight lines in an image [[60](#ref-duda1972)].

### The fixed sensor pattern

When the frames moved on the sensor by at least 20 px or 4 star widths, whichever is larger, whatever stays put on the sensor is measured from
the lights themselves and subtracted from each frame. Up to `stack.pattern_frames` (24) frames are
registered into a sky model; the sky is mapped back onto each frame and taken away; a robust mean of
what is left at each sensor pixel is the pattern [[64](#ref-astrocore-stack-measure_pattern)]. The test adds pixel offsets and a dust
shadow to drifting frames: the pattern found must correlate with the truth above 0.6 [[65](#ref-deepskyproc-synthetic_check-14)].

The frames are worked on by several threads, as many as the processor and the free memory allow, and added
up in a fixed order. The pattern is the same for any number of threads and on any computer
[[66](#ref-astrocore-stack-pattern_threads)].

The pattern also shows what the flat got wrong: spots at least 1.2 % darker than their surroundings are
dust that the flat didn't have, and bright ones are dust that only the flat had. They are listed in
`report.json` (`calibration_check`) and drawn in `calibration_check.jpg`. Two places aren't searched: bright
extended objects, and the part of the field where the flat is under a quarter of its brightest. There the
division by the flat multiplies noise and any small error of the dark by more than 4. The finding says how
much of the field that is. A shadow deeper than all the light is dropped as a failed measurement. The test
makes such a corner with noise and a small dark error, and no dust: nothing may be reported, and a real
shadow nearer the middle must still be found [[67](#ref-astrocore-calcheck-dark_field)].

**Why.** Warm pixels, dark residues and dust shadows that the flat missed stay at one place on the
sensor. When frames drift the same way all night without dithering, stacking smears that pattern into
streaks, often called walking noise. Dithering between exposures prevents it [[21](#ref-berry2005)]; this step repairs
nights that weren't dithered. Stars and the nebula move with the sky, so they cancel out of the pattern.

### Row banding

A DSLR reads each sensor row with a small offset of its own. With `stack.deband_frames` on, each
calibrated frame's rows are measured per colour, on the frame less its smooth sky, with the stars left
out, in eighths of the row. The row-to-row part is taken away when it clearly exceeds the noise
[[68](#ref-astrocore-stack-deband_rows)]. A frame is measured once in a run: its offsets are kept for its later loads,
in both passes and every band, and removed when the stacking ends. The test adds row offsets to a synthetic frame: the rows must spread less than 0.4 times as much
afterwards, with the sky's level and gradient kept, and a clean frame must be left untouched
[[69](#ref-astrocore-test_frame_deband-test_banding_removed)].

**Why.** Averaged over frames, row offsets mostly cancel, unless the frames drifted along the rows
without dithering. Then each sky row sits on the same sensor row in every frame and the banding adds up
to streaks. Removing it per frame, before stacking, stops that. A star's faint outskirts must not count as its
rows' offset, or the sky beside it comes out too dark, by the same little amount in every frame. They are
below the noise in any one pixel, so they are found by smoothing over a star's core and over its outskirts.
In the test, the rows of the brightest stars must end within 0.003 of one frame's noise of the sky around them
[[68](#ref-astrocore-stack-deband_rows)].

A bright nebula with sharp edges raises its rows as well. Two things tell it from banding [[70](#ref-astrocore-stack-_row_to_row)]:

- **It goes on from row to row,** where banding jumps. In an eighth where the brightness changes over 4 to 16 rows by more than
  the jumps explain, that slower part stays in the picture too.
- **It leaves few pixels to measure.** Where a row lost most of its pixels in an eighth, as too bright, the rest of them show the
  nebula, so the offset of the whole row is used there.

In the tests, a synthetic nebula without banding must stay as it is to the last digit. With banding, what is taken out must differ
from the true offsets by less than 0.45 times their spread.

### Large sensors

When even one stacking worker wouldn't fit in memory with the whole frame, each light group is stacked
in bands of rows (`stack.bands`, `auto`). The result is the same as stacking the frame whole, which the
test checks [[71](#ref-astrocore-test_stack_bands-test_deepsky_bands_equal_the_whole_frame)].

### On the graphics card (off by default)

With `stack.graphics_card` on `auto`, the part of stacking that works on every pixel of every frame runs on the computer's graphics
card: filling in the colours, matching the brightness, lining up, the outlier test and the sums [[72](#ref-astrocore-gpustack)]. The
processor reads and calibrates the frames in several threads and sends each one to the card with its masks. A frame
stays there from the colours to the sums, and only the finished sums come back.

The arithmetic is the processor's, written again for 32-bit numbers, which is all that WebGPU has for shaders [[73](#ref-webgpu)]:

- **Lining up** uses the same Lanczos weights at the same 1/32 of a pixel as OpenCV, which the processor uses, so the two agree to the
  last digits [[74](#ref-astrocore-gpustack-lanczos)].
- **The mean and the spread** aren't made from a sum of squares, which loses its last digits in 32 bits. Each pixel keeps a running
  mean, and a running sum of squared differences from it [[75](#ref-welford1962)], counted from the reference's sky level.
- **The outlier test** takes the frame's own value back out of that mean and spread, and then judges it as the processor does, with the
  same Student's t limit.

A frame's work is sent to the card in strips, because Windows restarts a graphics driver that is busy for two seconds
[[76](#ref-windows-tdr)]. When the card's memory is too small for the whole picture's sums, they are made in up to 4 bands of rows, with the same
result. When that isn't enough either, or the driver fails, the processor makes the stack [[77](#ref-astrocore-gpustack-tests)].

**Why WebGPU.** One set of shaders runs on Windows, Linux and macOS [[78](#ref-wgpu-py)], so there is one engine to
test, where the card makers' own languages would need one each. Its price is 32-bit numbers, and a Python interface that may still change
[[78](#ref-wgpu-py)], so AstroProc names the one version that it uses.

**What stays on the processor, and why.** Reading and calibrating a frame, and taking out its row banding. The banding's offsets are
measured once a frame and kept for both passes [[79](#ref-astrocore-deband-kept)], so what is left of it in a pass is subtracting them, which the card would hardly
speed up.

### Bayer drizzle (off by default)

With `stack.drizzle` set to 1.5 or 2, the stack is made on a grid that much finer than the sensor's.
The usual stack fills in each pixel's two missing colours from its neighbours and then resamples the
frame onto the reference, and both steps blur. Bayer drizzle skips both: every raw sample keeps its own
colour and is placed where it falls on the finer grid, spread over the
four output pixels around it in proportion to how close it lands [[80](#ref-code:astrocore/drizzle.py:splat)]. This is Fruchter and Hook's drizzle
[[81](#ref-fruchter2002)], applied to the raw samples. One frame covers only part of each colour's grid. Frames that were
dithered, moved by a few pixels and some fraction of a pixel between exposures, land on different parts,
so together they fill it. The weights are kept per colour, and the outlier clip works on each colour's
samples. Where no frame put a sample of some colour, the gap is filled from the samples around it, and
the report gives how much was filled and how many positions within the 2 by 2 colour pattern the frames
reached. It warns when more than a tenth of the samples were filled or the frames
reached fewer than half of those positions [[82](#ref-code:astrocore/drizzle.py:message)]. The tests stack a field of undersampled
stars (about one pixel across) from 24 dithered frames: the stars come out about 30% narrower than in
the plain stack, with the same sky level, colour and total light, and 8 frames that never moved get the warning
[[83](#ref-test:astrocore/tests/test_drizzle.py:test_drizzle_gives_finer_stars_than_the_plain_stack), [84](#ref-test:astrocore/tests/test_drizzle.py:test_a_night_without_dither_is_warned)].

**Why.** A short lens or large pixels can make stars smaller than two pixels, and then the sensor's
grid, and the colour filter pattern on top of it, set the detail more than the sky does. Dithering
samples the sky at many sub-pixel positions, and drizzle puts those samples back where they belong.
It costs noise per output pixel and memory (four times the pixels at 2x), so it is off by default and
only worth it for undersampled fields with plenty of dithered frames.

## Combining the nights

All nights' stacks of a target and optics, with `use` set to `yes`, are combined into one image
[[85](#ref-deepskyproc-integrate)]:

1. **Aligned** to the stack with the most total exposure, by rotation, shift and scale, so frames with
   and without a focal reducer line up. The test aligns nights with a true scale of 0.8 and a known
   rotation [[86](#ref-deepskyproc-synthetic_check-15)]. The lens's distortion between two nights' framings
   is followed as it is within a night. A warning says when the stars of part of the field are still more than
   1.5 px off. In the test, stars near the edges of two combined nights stay round [[87](#ref-deepskyproc-integrate-bend)].
2. **Brightness** scaled by star fluxes in matched apertures, and by the scale squared. The test checks
   the scale against the exposure ratio [[86](#ref-deepskyproc-synthetic_check-15)]. A night shot through more air or haze is redder as
   well as dimmer, so each colour gets a factor of its own when the stars show it clearly
   (`integrate.brightness_by_colour`, below).
3. **Sky** difference to the reference removed: its brightness as a smooth surface, its colour only as
   a gentle quadratic (`integrate.colour_match`) [[85](#ref-deepskyproc-integrate)].
4. **Weighted** by one over the noise squared, the coverage, and the square of the light the optics
   delivered there, fading in over 8 % of the width from each stack's field edge [[88](#ref-deepskyproc-integrate-w)].
5. **High dynamic range:** where a long exposure saturated, its weight falls with the share of its
   frames that saturated there, so shorter exposures take over [[88](#ref-deepskyproc-integrate-w)]. In the test, a nebula core
   saturates the long exposures; the combined core must match the true brightness profile within 10 %
   [[89](#ref-deepskyproc-synthetic_check-16)].

**Nights of another colour** (`integrate.brightness_by_colour`). Air takes more blue than red from starlight: at La
Silla 0.17 magnitudes for each air mass at 460 nm and 0.08 at 620 nm [[90](#ref-eso-extinction)]; typically 0.25 in B and 0.10
in R [[91](#ref-massey-atmosphere)]. With one factor, a low night's redder colour goes into the combined picture. So up to 150 stars that both nights show, unsaturated in
both, are measured in red, green and blue. Each star is compared with itself, so its own colour and brightness cancel, and the median and
its error follow [[92](#ref-deepskyproc-nightcolour)]. What happens then depends on the difference:

- **under 1 %, or under four times its error in every colour:** one factor for all, as without the setting;
- **as air and haze change light,** green between red and blue, and blue against red at most 0.38 magnitudes: a factor
  for each colour. That much is about 2.5 air masses more at 0.15 magnitudes each;
- **anything else,** a filter on one of the nights above all: one factor, and a warning. A light-pollution filter
  keeps nearly all of a nebula's lines but only part of the starlight, so factors that suit the stars would tint the
  nebula.

In the test, a night through about one more air mass leaves 1.9 % of false colour in the combined stars with one factor, and
under 0.2 % with three. Nights without a difference combine exactly as before, and three filters' changes aren't
taken for air [[93](#ref-deepskyproc-unit_check-nightcolour)].

The combined picture has the colour of the reference night, the one with the most exposure, whatever that was: the
finish sets the overall balance on the stars. A colour that is raised gets noisier, and the stack's weight follows,
because its noise is measured after the scaling.

**Why.** The alternative is to calibrate each night's colours against a star catalogue before combining. That needs
a plate solve and a catalogue for each night, and gives the same colours after the finish's balance. Working
out the change from the target's height would need the site, the clock and the haze. The stars have it all in them.

Each stack's colour change from the centre to the edge is measured on its sky and divided out first
(`integrate.colour_vignetting`) [[94](#ref-deepskyproc-integrate-colour_vignetting)]. The
correction is at most 5 %. It is left out when the fitted change is over 10 % or under 3 times its own
error [[95](#ref-deepskyproc-colour-vignetting-skip)]. While combining, the nights' large-scale colours are compared:
colour that every night shares is kept, colour that differs between nights is marked for the finish
[[96](#ref-astrocore-skycolour-agreementmap)].

A change over 10 % isn't a flat that fits badly. In an exposure of a few seconds the sky is a fraction of
an ADU to a few ADU above black, and what is left of the dark's level then decides its colour. The test
makes a sky of 0.5 ADU with 0.3 ADU left of the dark, which must be left alone
[[95](#ref-deepskyproc-colour-vignetting-skip)].

**A flat's error along an edge** (`integrate.flat_edges`). A flat that is a percent off towards an edge leaves a strip of
the sky's own light there, which looks just like faint nebula. The two part ways over many frames: nebula
moves with the stars when the framing drifts, is dithered or is set anew, while the flat's error stays put on the
sensor and is a fixed share of the sky's brightness. So after stacking, the skies of up to 48 frames of each
group, in cells of 64 pixels, are described together as:

- a sky that is the same in every frame and moves with the stars, free to hold any nebula or galaxy;
- a smooth gradient for each frame of its own;
- an error that stays put on the sensor.

What the last one shows along each edge, up to 512 pixels in, is measured with its uncertainty, from eight
solutions that each leave out a part of the night. It is held towards zero, so light that the frames can't place
counts as sky. How much that is differs: frames that moved by less than a strip's width hardly see one. So the
same equations are also solved for a strip of known size at each edge, and the share of it that comes back is kept with
the measurement [[97](#ref-deepskyproc-flatedges-measure)].

The measurements are kept with the flat, in `_processed/_calibration/deepskyproc/flat_edges/`, because an error of
the flat is the same for every night and target that used it. When nights are combined, all of a flat's
measurements count together, each divided by the share of a strip that it sees at that edge. One that sees less than
half doesn't count there: that it found nothing says nothing. A strip is taken away when it is at least 0.2 % of the sky and 4 times its
uncertainty, or 8 times when only one group of frames speaks for it [[98](#ref-deepskyproc-flatedges-decide)]. In
the test, two made-up nights with a strip lose it along that edge only, two with nebula as bright as that strip keep
every pixel as it was, and with both, the strip goes and the nebula stays. Frames that never moved change
nothing, and nights that hardly moved don't keep two others from taking the strip away
[[99](#ref-deepskyproc-flat_edges_check)].

**Why.** A vignetted corner is noisier once flat-fielded, so it gets less weight. A field's edge often
keeps a little vignetting the flat missed, so it fades in rather than starting at full weight. The sky's
colour is matched only as a gentle quadratic because a smooth colour match would copy one night's
colour blotches onto every other night, and averaging could no longer even them out. Mixing exposures by
saturation gives a high-dynamic-range result without a separate HDR step; the alternative, layering
exposures by hand with masks, needs a person's judgement for each target.

Flats made with a screen, a panel or the twilight sky aren't lit quite like the night sky. One wide-field
survey found its sky flats off by up to 0.13 mag from peak to valley in the near infrared, and up to half that in
visible light, and corrected them from its own overlapping exposures [[100](#ref-wittman2011)]. That a detector's response can be found from displaced exposures of an uneven
scene alone was shown by Kuhn, Lin and Loranz [[101](#ref-kuhn1991)]. Theirs is worked out for each pixel; here only a smooth
strip along each edge is, which a night of short exposures can show. The limits are a judgement, set so that nebula isn't
touched even if a strip is sometimes left. The alternative, to judge the finished picture alone (a strip that is
faint and even), can't tell the two apart when a nebula is faint and even too. Better flats need none of this.

### A mono camera's filters

A mono camera records one colour at a time, through the filter in front of it. Its frames are told apart by the `FILTER`
that their headers name, or else by the name of the folder they are in [[102](#ref-astrocore-monofilter)]. Each filter is a light group
and an optics of its own ("550mm+Ha"): graded, calibrated with its own flats, stacked at the sensor's full resolution without
interpolating any colours, and combined over the nights. Then [[103](#ref-deepskyproc-channels)]:

1. **On one grid.** Every filter's combined stack is lined up by its stars on that of the luminance filter, or of green, red, blue,
   H-alpha and so on, the first there is. A filter that can't be lined up is left out, with a warning.
2. **Put together** into every picture that the filters allow, each in a folder of its own that finish takes like any other:
   RGB from red, green and blue, LRGB when there is luminance too, HOO from H-alpha and OIII, and SHO when there is SII as well.
3. **Luminance** joins the three colours by least squares [[104](#ref-deepskyproc-channels-luminance)]. Its filter lets through what the other
   three let through together, so it is written as their sum, each with a share that the picture itself gives, plus a background of its
   own. Where the sum and the luminance differ, one of them is noisy, and the difference is shared out by how noisy each one is.
4. **HOO and SHO** are single lines and not a camera's colours, so they get no colour calibration. The stars are made equally bright in
   every line. Then the weaker lines are strengthened by their brightest nebulosity: in SHO until all three are alike, by 8 times at most,
   and in HOO until OIII has 0.6 of H-alpha's, by 4 times at most.
   Each star that is measured takes its natural colour from Gaia, and the others are made white [[105](#ref-astrocore-dualband-balanced)].
   Stars that run together are told from a bright knot of nebula by their lines: a star shines about as strongly in all of them, nebula
   doesn't [[106](#ref-astrocore-dualband-whiten)].

A filter's own stack is finished as well, in grey and in the natural look only.

In the tests, seven filters that are each moved and turned a little are lined up, and each colour of the three pictures holds the right
filter's light within 3 % on bright stars [[103](#ref-deepskyproc-channels)]. With luminance, the noise of the brightness must fall to within
5 % of the least that the four filters together allow, and the light of a nebula and of bright stars must stay the same within 2 %
in every colour [[104](#ref-deepskyproc-channels-luminance)]. And a whole night through three narrow filters is made whose nebulae differ
and whose flats have dust in different places: each filter must take its own flat, and each colour of SHO must look like its own
line's true sky and not like another's [[107](#ref-deepskyproc-mono-night)].

**Why.** A luminance picture has the better signal, but no colour. The usual LRGB takes all the brightness from it and only the hue from the
others, which adds light that lacks a colour of its own and loses what the three say apart [[108](#ref-rector2007)]. Weighting by noise uses
all four, so an hour of red isn't thrown away because there is luminance, and a luminance with much noise does no harm. SHO is the order of the
Hubble Space Telescope's picture of the Eagle Nebula, with SII in red, hydrogen in green and OIII in blue [[109](#ref-nasa-m16-palette)]. Hydrogen is
mostly the strongest line by far, and drawn as it is, the picture would be green all over; and stars, bright in H-alpha and
strengthened in the others, would turn magenta. That is why the lines are balanced on their nebulosity and the stars get their
colours from the catalogue.

### Mosaics (off by default)

With `integrate.mosaic` on, a target taken in panels becomes one picture:

1. **Frames are sorted by panel** when they are graded. The place in the header is compared with the others': frames that point within 35 % of
   the field's short side of each other are one panel, which leaves room for dithering and for centring the target anew. Without places, the
   folder or file name tells ("Panel 2") [[110](#ref-astrocore-pointings)]. Each panel is a light group of its own, stacked and combined over
   the nights as above.
2. **Each panel gets its place on the sky** [[111](#ref-deepskyproc-panels-attitudes)]. When all panels are plate-solved, that is the solution, with the
   lens's distortion in it. Otherwise it comes from the stars that neighbours share, beginning at the deepest panel. A place counts only
   when at least half of the brighter stars in the overlap are there in both panels, 8 at the least.
3. **All panels are turned a little, together,** until the shared stars lie on each other as well as they can everywhere at once
   [[112](#ref-deepskyproc-panels-settle), [113](#ref-szeliski2006)]. Stars that don't fit count for less. Without plate solves, what the optics do to the picture is
   found from the same stars: how much further out than on a flat map they draw a corner, growing with the cube of the distance from the
   middle, a slight tilt of the camera, both the same for all panels, and each panel's own scale, which the focus and the air change a
   little. It takes 30 shared stars, and what the overlaps can't tell stays small.
4. **One flat map** of the sky is laid out about the mosaic's middle, the same tangent projection that a plate solve uses [[114](#ref-greisen2002)], and
   each panel is drawn onto it once.
5. **Brightness:** each panel is multiplied so that the shared stars are as bright in all of them, by least squares over all overlaps. Then
   the sky is evened out: each panel gets a sloping plane of its own added, so that the overlaps agree [[115](#ref-deepskyproc-panels-by_stars), [116](#ref-astrocore-mosaic)].
   When the stars' ratio changes by more than 10 % along an overlap, clear of their scatter, a warning says that a flat may not
   fit its panel [[117](#ref-deepskyproc-panels-along)].
6. **Blending** joins the panels at every scale of detail by itself: broad light over a wide strip, stars over a narrow one [[118](#ref-burt1983)].
   Where panels overlap, the deeper one counts for more.

In the tests, four panels that are each turned, with different brightness and sky slopes, make one picture: by their plate solves, also
through a lens that bends the field, and by their stars alone, also when the optics mirrors the sky or moves the panels' edges by 4 pixels of 760
[[119](#ref-deepskyproc-panels)]. And a whole
night of 2 × 2 panels is made and processed: at least 100 of the brightest stars must be where the whole field has them, within a pixel, and along
the seams the nebula may differ from the truth by at most 3 % of its brightness in the middle case and 12 % in the worst twentieth
[[120](#ref-deepskyproc-mosaic-night)].

**Why.** Stacking programs line frames up on one reference, which works only for frames of one place. Lining panels up in a chain, each on the one
before, adds up small errors until the last ones don't meet; settling all at once shares them out [[113](#ref-szeliski2006)]. A plane in brightness is
the most that is taken from a panel, because anything more curved could take a nebula's faint outskirts with it. A narrow feather at the
seams would show where the sky differs a little, and a wide one doubles stars that aren't quite on each other; blending by scale does
neither [[118](#ref-burt1983)].

### Across optics (off by default)

A target taken through more than one optics, such as a short lens and a telescope, ends as one result per
optics. With `integrate.across_optics` set to `align`, each is then lined up on the one with the widest field,
the base, and the figures go to `all_optics/details/report.json` [[121](#ref-deepskyproc-across)]:

1. **Image scale** from each integration's reference stack: its plate solve, or else the scale its gear and
   EXIF give.
2. **Where it sits.** When both are plate-solved, their sky coordinates [[114](#ref-greisen2002)] give the mapping, which
   the stars then refine. Otherwise the other optics' star positions are scaled to the base's image scale, and
   both lists are cut to their brightest stars so that each has as many per square degree. Then the
   neighbouring stars that make up each matched triangle [[42](#ref-valdes1995-groth)] are the same stars in both
   pictures, even though the telescope sees far fainter ones. The brighter 70, 50 and 35 % of both lists are
   tried as well, and the mapping that most stars agree on is kept. An optics that mirrors the picture is tried
   too. The mapping is fitted on every star the two share.
3. **Brightness** from each star's whole light, in apertures of the same size on the sky: twice the base's
   star width, since a short lens draws its stars several times larger. The ratio is given for a star's light
   and for a pixel once on the base's grid, which also scales with the pixel's area. It is measured per colour:
   when the stars' colours differ by more than 10 %, as with another filter, a warning says so, and the light
   alone is matched.

In the test, a field drawn through a 4"/px lens and a 1"/px telescope, turned 7°, half as bright per star,
mirrored in one case and with a different filter in another, is lined up within a pixel by the stars alone
and by the plate solves, and its brightness ratio is found within 5 % [[122](#ref-deepskyproc-unit_check-across)].
In a second test, two views of a field of 6000 stars, whose ranks by brightness differ between the views, are lined
up within a pixel out to the corners [[122](#ref-deepskyproc-unit_check-across)].

**Two lenses.** Each optics draws the sky with its own distortion, so one that lines up in the middle can double
its stars at the corners. The plate solves say how the two differ when they follow their lenses (*The lens in the
plate solve*, below); the shared stars say it again, with the polynomial that lines up frames [[45](#ref-astrocore-lensmap-fit)].
A curved mapping is used only when at least 60 shared stars are left over it and it moves some place in the field by
a pixel or more [[123](#ref-deepskyproc-across-_bent)], and `report.json` gives how far (`distortion_px`). The test gives one optics a lens that
moves its corners by several pixels: every star must land within half a pixel, and a pair without distortion keeps its
plain mapping.

**Why.** Pattern matching needs the same stars on both sides. A telescope at four times the focal length
shows stars far too faint for the lens; cutting both lists to equal density keeps only the ones both can
see, and scaling to one image scale makes the triangles alike in size as well as shape. In a rich field the stars
stand so close that a small error in their places changes a triangle's shape; the brighter stars alone stand
further apart. Comparing whole stars rather than peaks is what makes two optics with very different star sizes
comparable.

**One picture at one scale.** With `one_scale`, a picture is made from every field as well, in `all_optics`,
written as an optics' integration is, so finish takes it like any other [[124](#ref-deepskyproc-across-combine)]:

1. **The grid** is the base's image scale, wide enough for every field.
2. **Each field** is resampled onto it with its mapping. A field drawn smaller is blurred first, by a Gaussian
   of 0.5 √(1/s² − 1) of its own pixels for s of the picture's pixels per its own, so that its finest detail
   doesn't alias. Its brightness is multiplied by the pixel's ratio found above.
3. **Its background** is matched on the base's: a plane fitted, per colour, to the medians of blocks of their
   difference where both have data, leaving out the light within 2 px of anything twice the noise above its
   block's median, and clipped at 3σ. Another sky, or a gradient across the narrow field, is taken out.
4. **Two bands.** Each field is split by a Gaussian blur into large scales and fine detail. The large scales
   are every field's mean weighted by the inverse of its noise variance there [[58](#ref-taylor1997)], so the overlap
   is no noisier than the better field. The fine detail is weighted the same way among the fields drawn at
   their own pixel size or smaller, since a field blown up from coarser pixels has no fine detail of its own.
   Each field's noise in each band is measured by drawing white noise through the same resampling and blur,
   scaled by the field's own noise, which is read from its light's spread around a 5 px median. A star or a
   nebula would add to a noise measured in the picture itself.
5. **Each field fades in** from its edge over 5 % of its smaller side, at least 8 px, so no step shows where
   one ends.

In the test, the telescope's field above, made deep or shallow and given another sky with a gradient across
it, lands on the lens's picture with its stars where the lens shows them, as bright within 5 %. The sky
inside its edge matches the sky outside within half the noise, and the noise where it covers is no more than
the better field's [[125](#ref-deepskyproc-unit_check-one_scale)].

**Inset.** With `inset`, the picture is the base's field instead, at its image scale or, with
`integrate.inset_scale = "finest"`, at the finest field's. That makes as many more pixels as the square of the
ratio, so the picture falls back to the base's scale, with a warning, when it wouldn't fit in memory. The
steps are the same. The base, blown up from coarser pixels, gives its fine detail only where no finer field
covers it, so the inset keeps the telescope's sharpness while the lens's light and sky are kept around it
[[124](#ref-deepskyproc-across-combine)]. In the test, at the telescope's scale (4 times the lens's pixels), the
stars inside the inset are 0.6 of the lens's pixels wide where the lens draws 3.5, they are as bright as the
lens's within 5 %, no step shows at the inset's edge, and away from it the picture is the lens's
[[126](#ref-deepskyproc-unit_check-inset)].

**Why.** Weighting by inverse variance is the least-noise way to average measurements of the same thing, and
splitting by scale keeps it from blurring: a lens and a telescope measure the same large-scale light, but only
the finer one has the small-scale detail. Matching the background on blocks' medians rather than on the
pictures' means keeps the stars, which the two optics draw at different sizes, from looking like a sky
difference.

## Finishing

### Crop, banding and colour fringes

The image is cropped to the largest rectangle where the integration is at least 30 % as deep as its
deepest part (`finish.crop_min_depth`) [[127](#ref-astrocore-finish-auto_crop)]. Rows or columns offset from each other are measured
along each line and removed, but only when lines differ more than diagonals do, since diagonals share
the image's noise and stars but not a row pattern [[128](#ref-astrocore-finish-deband)]. The test removes row offsets and leaves a
clean image alone [[129](#ref-deepskyproc-synthetic_check-17)].

A lens images red and blue at a slightly different scale from green: lateral chromatic aberration
[[130](#ref-hecht2017-chromatic)]. Red and blue are matched to green with a scale and shift fitted to a few hundred stars, only
when the stars clearly show it [[131](#ref-astrocore-finish-align_colours)]. The test's image has none, and none is applied [[132](#ref-deepskyproc-synthetic_check-18)].

### Removing the gradient

The frame is cut into about 32 cells across, and each cell's sky is a median. A smooth polynomial
surface, of degree `finish.background_degree` (3), is fitted again and again. Each round leaves out cells
that stand above it (nebula, galaxy) or below it (dust), until it settles on the sky. That surface is
subtracted from each colour [[133](#ref-astrocore-finish-background_builtin)]. The test adds a light-pollution gradient: after the finish, the sky's
range must be under a fifth of what it was, and its level within 2 noise levels of zero [[134](#ref-deepskyproc-synthetic_check-19)].

**Why.** Light pollution, the Moon and leftover vignetting add a smooth glow that varies across the
field. A low-order polynomial can follow that glow but not a nebula's structure, and leaving out the
cells that stand above it keeps the nebula from being fitted as sky. The common alternatives are
placing sky samples by hand, and machine-learning models such as GraXpert's [[135](#ref-graxpert)]. Hand placement
needs a person; GraXpert is used instead when it is installed (`finish.engine`).

**When the target fills the picture.** Where a nebula or galaxy covers the whole frame, no cell is plain sky, and
the rounds would settle on its faint outer light and take that away. So the finish first looks up the object that
the target folder is named after, in OpenNGC [[136](#ref-openngc)]. When its catalogued size covers at least 90 % of the
picture, whichever way the camera was turned, the surface is a plane with one cell in twenty below it (a quantile
regression [[137](#ref-koenker1978)]), fitted to the tenth of the cells that are lowest against it
[[138](#ref-astrocore-finish-filled)]. This needs the image scale from your gear, and takes the object to be in the middle.
Clusters without a nebula don't count, nor do supernova remnants, which are mostly threads with sky between them.
The log and `report.json` say when it was used, and `finish.background_filled` on `false` turns it off.

The stretch has to know it too, because it puts the picture's median at the sky's place, and here the median is
nebula. So it takes the sky halfway between the median and the brightness that 5 % of the picture stays below, and half the
spread. Taken from the darkest parts alone, the stretch would be several times as strong: the test requires the nebula's
middling light to end well above the darkest parts, with at most three quarters of the noise that such a stretch shows
[[139](#ref-astrocore-finish-level_stats)].

**Why a plane.** A curved surface can follow the nebula's own fall-off towards the edges, and a plane can't. On
made-up nebulae that fill the frame, the shape of the faint light is at least a quarter nearer the truth than with
the usual surface, less of it is taken away, and it keeps more of its colour [[140](#ref-test-filled-frame)]. The price is
that a curved gradient stays in such a picture. The alternative, the sky's true level from a survey picture of the
same field, would need a network connection and a plate solve.

### Deconvolution (off by default)

With `finish.deconvolution` set to `light`, `normal` or `strong` (6, 12 or 25 rounds;
`finish.deconvolution_iterations` overrides the count), the stack is sharpened right after the gradient
is removed, while it is still linear. The star shape is measured from the stack's own stars: up to 400
clean, unclipped stars are cut out around their centres and their median is the star shape. When the
star size differs by more than a fifth between the parts of a 3 by 3 grid, each part gets its own shape
and the results are blended smoothly [[141](#ref-code:astrocore/deconv.py:measure)]. Richardson-Lucy deconvolution [[142](#ref-richardson1972), [143](#ref-lucy1974)] works on the brightness only.
The colour comes from a copy in which red, green and blue stars are the same size: the sharper colours are
softened to match the softest one. The white balance is measured on the picture from before the
sharpening. In the test, white stars that are 20 % wider in red and blue come out white, in their middle and in
their total light, and the balance is the same with and without deconvolution [[144](#ref-astrocore-deconv-_even_colours)]. Three guards stop the usual
damage: no pixel may fall more than one noise level below its darkest neighbour (no dark rings), the
result is blended in only where the signal stands 3 to 10 noise levels above the sky (the sky's noise
is untouched), and the cores of clipped stars are left alone. With fewer than 8 good stars it does
nothing and the report says why [[145](#ref-astrocore-deconv-deconvolve)]. The tests blur a synthetic field
with a known star shape and check that the shape is measured, that stars shrink, that the sky noise and
colours stay, and that no ring forms [[146](#ref-test:astrocore/tests/test_deconv.py:test_known_blur_gives_smaller_stars_and_leaves_the_sky), [147](#ref-test:astrocore/tests/test_deconv.py:test_no_ringing_around_a_bright_star)].

**Why.** The atmosphere and the optics spread each point of light into a small disc, and
deconvolution undoes part of that when the spread is known. Measuring it from the stack's own stars
means no separate star or lab measurement is needed. A lens focuses each colour a little
differently, so its stars differ in size from colour to colour. Scaling the three colours of a pixel by one ratio
would keep the green middle and the red and blue rim that this gives a star, and make them stand out. Taking
the detail from the brightness and the colour from a softer copy avoids that, at the price of slightly softer
colour. Sharpening each colour with its own star shape is the alternative, but nothing then makes the colours end
at one size. Working on the linear stack, before the stretch
and noise reduction, is where the blur model holds. It is off by default because it amplifies noise
on a thin stack. The alternatives are a Wiener filter, which can't keep the result from going below zero, and
neural-network sharpeners, which need a trained model and can draw detail the data doesn't hold; many rounds of
Richardson-Lucy raise noise too, which is why the count is fixed and low [[148](#ref-starck2002)].

### Colour

The camera's own colour matrix and daylight white balance, read from a raw frame, turn camera colour
into real colour [[149](#ref-astrocore-finish-camera_colour)]. Red and blue gains are set in one of two ways (`finish.colour`):

- **Photometric** (`auto` when it can be done): the picture is plate-solved with ASTAP [[150](#ref-astap)], its
  stars are matched to Gaia DR3 [[151](#ref-gaia2023)], and each star's BP-RP colour gives its temperature
  [[152](#ref-mucciarelli2020), [153](#ref-astrocore-gaia-teff_from_bprp)]. A black body at that temperature, relative to a 5800 K star as white, gives the
  colour the star should have; the gains bring the measured colours to those [[154](#ref-astrocore-photocolour-expected_ratios)].
  No camera sees colours just as expected, least of all through a light-pollution filter, so blue and red stars
  ask for different gains. A line through what the stars ask for against their colour is therefore read off
  for a white star. The simpler choice, the median of all stars, depends on which stars are in the field: in the
  test, a field of blue stars and one of red stars both give the right balance within 3 % [[155](#ref-astrocore-photocolour-_gains_at_white)].
  The gains are found on the camera's own colours and used before the colour matrix [[156](#ref-astrocore-filtercolour)].
- **Star balance** (otherwise): after the matrix, the median star on dark sky is made white [[157](#ref-astrocore-finish-star_balance_ex)]. A field whose
  stars aren't typical, such as a cluster of hot blue stars, uses the balance the same camera and optics
  gave on other targets [[158](#ref-astrocore-finish-choose_balance)].

The darkest sky is then set to neutral grey. The test checks the star colours against the true ones
within 6 % in red and blue [[159](#ref-deepskyproc-synthetic_check-20)], and that an unusual field takes the equipment's balance while a
typical one uses its own [[160](#ref-deepskyproc-synthetic_check-21)]. The photometric path is tested with a stand-in for ASTAP and Gaia
[[161](#ref-astrocore-test_photometric_finish-test_gains_undo_the_cast)].

**Behind a light-pollution filter** that the gear setup names, photometric colour also adjusts the colour matrix
[[156](#ref-astrocore-filtercolour)]. From the light curves of the camera and the filter [[162](#ref-astrocore-curves)], two matrices are fitted
to the same smooth lights, one with the filter and one without. The camera's own matrix is multiplied by the first and
the inverse of the second. White stays white. A camera without a curve of its own gets the typical one of its maker. The
error of that curve is in both matrices, so most of it cancels.

The stars then decide whether the adjustment is used. Behind the named filter, their red/green and blue/green should
follow from blue stars to red ones as typical star spectra give it through that filter. The adjustment is used when
they drift from that by less than 0.15 per magnitude of BP-RP, and by less than 0.6 of their drift from what no filter
gives. Stars redder than BP-RP 1.6 are left out: many are ordinary stars reddened by dust, with another spectrum. The
typical spectra come from Hubble's Next Generation Spectral Library [[163](#ref-ngsl)]. The two limits are a judgement: they were
set on simulated fields, so that a wrong filter name seldom does harm. A similar filter's name can pass, and its
adjustment then mostly helps too. A filter is never adjusted for when it would change a part of the matrix by more than 1.2, when it is a narrow-band filter, or when
it has no light curve. In the test, the median distance between star colours with and without an L-Pro, a CLS-CCD or a
Moon & Skyglow filter falls by at least 30 %, though the camera's own curve isn't known. A filter that wasn't there
changes nothing [[164](#ref-astrocore-test_filter_colour)].

**Why.** A camera's raw colour isn't the eye's; its colour matrix maps one to the other. What white is
remains a choice. Making the median star white is the simplest choice and needs no internet, but it
turns a field of blue stars grey. Gaia's measured colour for every star gives an outside reference that
keeps a blue cluster blue. The gains come before the matrix because a filter
dims the camera's colours, and the matrix mixes them: after it, one number per colour can't undo what the filter did. In
the test, star colours with and without an L-Pro end at least 20 % closer together this way than with the gains after
the matrix [[164](#ref-astrocore-test_filter_colour)]. A balance only scales three numbers, so it can't bring back colours that the
filter moved against each other; that takes a matrix.

The main alternative is spectrophotometric calibration, as in Siril: it fits the balance to Gaia DR3's spectra seen
through the camera's and the filters' response, which it needs to be told [[165](#ref-siril-spcc)]. Here the response goes
into the matrix instead, and the stars check what the gear file says, because an old entry there would otherwise spoil a
picture unnoticed. Gaia's spectra aren't used for the check: their licence allows no commercial use [[166](#ref-gaia-licence)], and
AstroProc is free for any use. No method makes an emission nebula look the same through such a filter. The filter passes
the nebula's lines and removes part of the starlight, so the two really do change against each other. A temperature from BP-RP is approximate for stars
reddened by dust, which keep their reddened look here, as they appear [[153](#ref-astrocore-gaia-teff_from_bprp)].

### Noise reduction

Brightness noise is reduced with the à trous wavelet transform: the image is split into detail scales,
and each scale is shrunk where it doesn't stand above the noise measured on the faint sky at that scale
[[167](#ref-astrocore-finish-denoise_builtin), [168](#ref-starck2006)]. At the three finest scales, a pixel is kept by the
strength of the 3 x 3 pixels around it, not by its own. Colour noise is reduced more strongly. Before that, dark
specks a pixel or two across are filled in from their surroundings, if they are darker than the sky or nebula around them and
stand out by 4 times what the pixels round them vary by, or 4 times the sky's noise where that is more; the
darker middle of an out-of-focus star isn't, and stays [[169](#ref-astrocore-finish-_fill_pits)]. The test checks the noise reduced
[[170](#ref-deepskyproc-synthetic_check-22)].

**Why.** A stacked, resampled image's noise is blotchy rather than white: stronger at coarse scales
than white noise would be. Measuring the noise at each scale, rather than assuming white noise, sets the
right amount at each. Real structure sits on the sky at the coarser scales too and must not be counted in, so the
noise there is taken as at most what a blur would make of it. How strong a blur is read from the second-finest
scale, in the emptiest fifth of the picture. In the test, a nebula with blotchy noise ends with at most 0.1 to
0.2 % of its pixels standing out, and threads 4 times as bright as the pixel noise keep over half of their
light [[167](#ref-astrocore-finish-denoise_builtin)]. Where something bright clearly stands out at a star's own size,
half the threshold is used, so stars give up less light.

A speck is judged by its own neighbourhood because light has noise of its own, which grows with its brightness, and because fine detail and
the flanks of stars go up and down as well. How much is measured in eight fields round the pixel, and most of them have to agree: a hot pixel that the stack
didn't reject has a dark ring round it, and would otherwise be kept by the stir it makes itself. Judged by the sky's noise alone, ordinary pixels there would be filled too, which adds error to
the bright parts. In the test, on three drawn stacks, what noise reduction leaves of the stack's error is less than a tenth on the sky and
less than 0.85 in bright nebulosity, the stars stay as they were, and such hot pixels go [[171](#ref-astrocore-finish-_unrest)].

A stack is noisier toward its edges, where vignetting took light away and, after dithering, fewer frames overlap. The
picture is therefore divided by a map of the sky's noise for this step and the clean sky below, and multiplied
back afterwards. One level for the whole picture, the simpler choice, leaves specks at the edges and takes
light from faint stars in the middle. In the test, with 2.2 times the noise in the corners, under 2 % of the pixels there
stand out [[172](#ref-astrocore-finish-_noise_map)].

Bright stars get a step of their own. In wavelets, a bright thing has negative values all round it, which can leave
marks once small values are taken out [[173](#ref-starck1995)]: the noise beside a star passed for part of the star and
stayed, as dark dots. So round the stars that stand out clearly, the picture is cleaned without the stars' light,
which is put back afterwards. In the test, with stars 4, 8 and 12 pixels wide, at most 5, 1.2 and 1 % of the
pixels within 4 pixels of a star are dark dots [[174](#ref-astrocore-finish-_clear_stars)]. The usual alternative, medians in
place of averages, makes no such negative values, but is slow or can't be put together again exactly
[[173](#ref-starck1995)].

Going by the neighbourhood removes the noise's own extremes: a few in a thousand pixels
of pure noise pass any usable limit by themselves, and would stay as black and white dots in a smooth sky,
while a star's light covers several pixels. Cai and Silverman showed that using the neighbours estimates
better than judging each coefficient alone [[175](#ref-cai2001)]. Wavelets separate scales without the ringing of a Fourier filter [[168](#ref-starck2006)].
The alternatives are a single Gaussian blur, which blurs detail as much as noise, and machine-learning
denoisers such as GraXpert's, used instead when installed [[135](#ref-graxpert)].

### Two lines from a dual-band filter

Behind a filter that lets through a red line (H-alpha or SII) and OIII, a camera's red pixels record nearly only the
first, and its green and blue ones nearly only the second. Nearly: green and blue pixels see a little of the red line
too. So the stack's red, green and blue are written as a sum of the two lines, each times how much that colour records
of it by the camera's light curve [[162](#ref-astrocore-curves)], and solved for the two by least squares, each colour weighted by one over
its noise squared [[176](#ref-astrocore-dualband-separate)]. A camera without a curve, such as one whose own filter was replaced, gets the simple way: red is the
red line, and the mean of green and blue is OIII. `report.json` (`dual_band`) says which, and with what numbers. It runs on the linear stack with its
background removed, in the camera's own colours.

In the test, H-alpha 1, 5 and 40 times as strong as OIII is drawn with the camera's curves, and OIII must come out within
2 % each time, where the simple way counts the leak as OIII [[176](#ref-astrocore-dualband-separate)].

For the HOO picture, the stars' light is first made equal in both lines, since a star shines in both. Then OIII is strengthened until its
brightest nebulosity has 0.6 of H-alpha's, by 4 times at most, or by `finish.dualband_oiii`. Noise reduction, the clean sky and
the stretch are those of the natural look, and each star gets the colour it has there; stars at the picture's edge and ones that run
together are made white [[177](#ref-astrocore-dualband)].

**Why.** The leak is small, but OIII is often many times fainter than H-alpha, so a few percent of H-alpha can outshine it
and put a false OIII cloud wherever hydrogen glows. Siril takes the red pixels as H-alpha and the green and blue ones as OIII
[[178](#ref-siril-extraction)], which is the simple way here. The alternative of measuring the leak from frames through a single H-alpha
filter would be more exact than a typical curve, but needs that filter. Two narrow bands say little about a star's
temperature, so painting the stars from the natural look keeps them from all turning teal when OIII is strengthened.

### Sky colour and a clean sky

Large colour blotches of the faint sky are faded by how much the nights disagree on them (the
integration's agreement map), or, for one night, where the sky has no brightness to carry colour
(`finish.sky_colour`) [[179](#ref-astrocore-skycolour-apply)]. For the pictures, but not the linear files, places that hold only sky
are replaced by their local average plus a quarter of the original texture (`finish.background_smoothing`)
[[180](#ref-astrocore-finish-clean_background)]. A small bright spot counts as a star, and is left alone, when it also
stands 4 times above the noise in the picture before noise reduction, averaged over a star's core. On pure
noise, the tests require at least 85 % of the picture to count as sky and under 0.08 % of its pixels to stand
out; stars that peak at 6, 10 and 20 times the pixel noise must keep 60, 70 and 85 % of their light. Fainter stars
can fade into the sky; the linear files keep more of them. The stars that get one colour each are found by the
noise from before noise reduction too, so leftovers of the noise in a smooth sky are not coloured as stars. The test requires the stretched sky's noise to fall below 0.6 of what it was, and the sky to
be neutral grey [[170](#ref-deepskyproc-synthetic_check-22), [181](#ref-deepskyproc-synthetic_check-23)].

**Why.** The faint sky's colour comes partly from light pollution and from each night's flat, which
differ from night to night, and partly from real faint nebulosity, which doesn't. Comparing nights tells
the two apart; with one night, brightness is the only clue. Smoothing only where there is nothing but sky
keeps the nebula's detail.

### Stretches

The finished pictures are stretched with a colour-preserving asinh curve [[182](#ref-lupton2004)]. Its black point sits
a few spreads below the median brightness and its midpoint puts the sky at `finish.stretch_level`, as
Siril's and PixInsight's automatic stretches set theirs. A second curve then takes the sky down to
`finish.sky_level` while what stands above keeps its brightness [[183](#ref-astrocore-finish-stretch_natural)]. The test requires the natural
picture's sky between 3 % and 12 % of white and the nebula's core above 80 % [[184](#ref-deepskyproc-synthetic_check-24)].

`finish.stretch_method` swaps that curve for one of two others; `finish.stretch` still sets how bright the sky
comes out. `ghs` is the generalised hyperbolic stretch: a curve whose contrast is greatest at a symmetry point,
here the sky, and falls off on either side, exponential for `finish.ghs_b` 0, harmonic for 1, tighter around the
sky above that and toward a logarithm below 0. Below `finish.ghs_lp` and above `finish.ghs_hp` it goes on as a
straight line, which keeps the shadows or the star cores from being compressed. Its strength D is chosen so the
sky lands at `finish.sky_level` [[185](#ref-ghs-primer), [186](#ref-astrocore-finish-stretch_methods)]. Siril's tutorial by the curve's authors
advises the same for faint detail: the symmetry point at the background's brightness with a high shape value. When stars or cores swell, a
lower highlight point helps, though its authors would sooner stretch less [[187](#ref-siril-ghs)]. The recipe **Faint detail** in AstroProc's
**Finish** tab has these as sliders.
`arcsinh` is the asinh curve alone, as Siril's asinh stretch: each pixel above the black point is scaled by the
same factor in every colour, so the colour ratios stay as they were and `finish.saturation` isn't used
[[186](#ref-astrocore-finish-stretch_methods)]. The tests check that each curve rises everywhere, keeps black and
white, puts the sky at its level, and that `arcsinh` keeps the colour ratios; on the synthetic night both
put the picture's median within 0.03 of natural's [[186](#ref-astrocore-finish-stretch_methods)].

The `hdr` look compresses the bright regions first, in log brightness, so a nebula's core keeps its
structure while its faint wings stay bright; `enhanced` adds local contrast and colour [[188](#ref-astrocore-finish-hdr_compress)].
With `finish.hdr_method` on `midtones` they do it another way, after the Night Photons guide [[189](#ref-nightphotons-hdr)]: the picture is stretched
as `natural` is, a map of its smooth brightness is made with the stars left out, and the brighter the map is at a place, the more a
midtones curve darkens the picture there. That curve is steep near white, so small differences inside a bright core become larger
ones. The colours go on after it, so a core that the stretch had bleached has its colour back. The guide is written for PixInsight and
says nothing of colour cameras. So the test draws a nebula with a known fine pattern, a core over 100 times brighter than its faint parts, and
a colour camera's noise, and sets `finish.hdr_strength` to 0.9: `midtones` must show at least 1.3 times as much of the pattern in the core as `log` does, with the faint parts
within 0.005 of where they were and no dark ring round the core [[190](#ref-astrocore-finish-hdr_midtones)].

**Why.** A linear image shows only the brightest few percent of its range. The asinh curve is linear for
faint values and logarithmic for bright ones, and applied to brightness alone it keeps each pixel's colour
ratios, so a star's colour doesn't wash out as it brightens [[182](#ref-lupton2004)]. The common alternative is a
midtones transfer function, which the previews here use [[191](#ref-astrocore-render-mtf)]. Applied to each colour on its own, any
curve that isn't a straight line changes the colours' ratios, and so the colours.

### Star colours as the eye sees them

With `finish.star_colour` on `true` (the default), each star's blue-to-red brightness ratio is measured,
a star that the colour calibration made white is taken to be Sun-like (`finish.eye_reference_k`, 5800 K), and each star's ratio gives
its temperature by comparison with black bodies [[192](#ref-astrocore-starcolour-recolour_stars)]. The star's own light is then given that
temperature's colour as a screen shows it: Planck's law through the CIE 1931 colour-matching functions
[[193](#ref-wyman2013)] into sRGB with daylight white [[194](#ref-iec61966)], at the same brightness, with no saturation boost
[[192](#ref-astrocore-starcolour-recolour_stars)]. In the test, the temperatures found must correlate with the true star colours above 0.8
[[195](#ref-deepskyproc-synthetic_check-25)].

**Why.** A star's colour is set by its temperature, and the eye sees star colours as pale; camera colour
and a saturation boost make them neon. Painting each star from its temperature keeps the hue right and
the strength natural. The alternatives, the stars' own camera colour (`measured`) or white, are
settings.

The colour is measured on the picture before noise reduction, which takes the colour out of faint stars. There
a faint star's colour is right on average, but noisy. An aperture of 0.75 star widths in radius, instead of 1.5,
holds about half the noise; a small aperture is the usual choice for faint stars [[196](#ref-howell1989)]. The colours
aren't equally sharp, so the bright stars show what the small aperture gets wrong, and that is taken off. The
colour's distance from white is then scaled by s² / (s² + n²), where n is the star's own noise and s is how much
the picture's bright stars differ. That is the best guess for one noisy value out of a group with a known spread
[[197](#ref-efron1975)], so a star too faint to tell stays near white. In the test, with stars 8 pixels wide on the sky and on
a red nebula, the colours are closer to the true ones than those measured after noise reduction, at every
brightness from 6 times the pixel noise [[198](#ref-astrocore-starcolour-_true_colours)]. The alternative, measuring after
noise reduction, is simpler, but makes most faint stars white.

Up to 20,000 stars are coloured, the brightest first, and the report says when there are more. Two things would
leave faint stars out, with the coloured edges that demosaicing gives them. The glow under the stars is therefore
a median over about six star widths, which takes up no starlight; a blur would hide the faint stars around a
bright one. Stars that touch are divided at their peaks, when these are at least 0.7 star widths apart, so that
an out-of-focus star, a ring of peaks, stays one [[199](#ref-astrocore-starcolour-measure_stars)]. The usual alternative,
SExtractor's, searches each patch again at a series of rising brightness levels [[200](#ref-bertin1996)]; for stars, whose
peaks are clear, one look at the peaks is enough.

A nebula's bright knots can be as round as a star and hardly wider, and would show as pale spots if they were given a
star's colour. On bright nebula, a source therefore counts as a star only when its light is as concentrated as that of
the picture's other stars. The measure is how much of the middle's brightness is left half a star width and one width
out. Anything more than 3 times as bright as the nebula round it is always a star. In the test, on a red nebula, fewer than 5 % of the
knots 1.5 to 1.9 star widths across are coloured, and more than 95 % of the stars are
[[201](#ref-astrocore-starcolour-_nebula_knots)]. DAOPHOT sorts out what isn't a star with a similar measure of sharpness
[[202](#ref-stetson1987)]. A faint star on a bright ridge can fail the test, and then keeps the picture's own colour. The alternative,
looking each source up in a star catalogue, would need a solved picture and a network connection.

A nebula's or a galaxy's core can be round too, but it is wider than the stars, so a source more than twice as wide as
they are isn't one. A star that clipped in the camera is the exception: its middle is cut off flat, and what is left
can be 2.5 times as wide. It may be three times as wide, when it is among the brightest and as bright at a quarter of its
width as in its middle, which a core that rises to a point isn't. Stars close to the picture's edge count as well, although
the search for stars to align on leaves them out. In the test, a clipped star 2.7 times as wide as the others counts as a
star and a core of its width doesn't, and stars 6 pixels from the edge lose their coloured fringes [[203](#ref-astrocore-starcolour-_clipped)].

### Starless and stars-only layers (off by default)

With `finish.star_layers` on, the natural look (or the first look made) is also written as two
16-bit TIFFs, `starless.tif` and `stars.tif`, with JPEGs to look at. Put back together with a screen
blend, 1 - (1 - starless) x (1 - stars), they give the look exactly, so the
nebula can be edited elsewhere without its stars and the stars laid back on top
[[204](#ref-code:astrocore/starlayers.py:stars_only), [205](#ref-test:astrocore/tests/test_starlayers.py:test_classic_removes_stars_and_screens_back)].

Two engines make the starless layer. StarNet, a neural network that isn't bundled, is used when its
command-line program is found (`finish.starnet_path`, else `_tools\StarNet`, Program Files or PATH),
the way GraXpert is used for the gradient; `finish.starnet_args` gives its arguments. Without it, the
classic method covers each star that the star colours measured with a soft disc a little larger than
its halo and fills the disc in from around it, per colour. The starless layer never comes out brighter
than the picture. `auto` uses StarNet when found and the classic method otherwise; StarNet that fails
falls back to the classic method, and the report says which engine was used
[[206](#ref-code:astrocore/starlayers.py:make), [207](#ref-test:astrocore/tests/test_starlayers.py:test_missing_or_failing_starnet_falls_back)].

**Why.** Star removal is the usual first step of editing a nebula by hand, and doing it on the finished
look saves a round trip through another program. The classic method needs nothing installed and leaves the nebula away from the stars untouched. It fills a star's
place from around it, so what a bright star covers is a guess; StarNet guesses it from what nebulae look like, which is
why it is used when it is there.

### Smaller stars (off by default)

`finish.star_reduction` makes the stars of the stretched picture smaller. Inside a soft disc round each star, the picture is mixed
with its own erosion: every pixel takes the darkest value found within a small radius, so a star shrinks from its edge inwards.
What lies between the discs stays as it is. `light` has a radius of about a third of a star's width and mixes in half of the
erosion; `strong` has 0.6 of the width and takes all of it. A number from 0 to 1 gives anything between: up to 0.5, which is `light`,
only the share grows, and from there to 1, which is `strong`, the radius grows too [[208](#ref-astrocore-starcolour-reduce_stars)]. The test requires every step
from 0.1 to 1 to give narrower stars than the one before, and the strongest to leave less than 0.6 of their width.

**Why.** A stretch that shows faint nebulosity makes every star wider, because it lifts the star's faint edge too. Erosion needs no
star removal, so it can't leave holes. The alternative, stretching the stars apart from the nebula, is the next section.

### The nebula and the stars apart (off by default)

With `finish.apart` on, the stretch's settings say how the nebula looks, and three settings of their own how the stars do:

1. **The stars are taken out of the linear picture,** just before the stretch: by StarNet when it is found and `finish.star_layers`
   isn't `classic`, else by filling each star's soft disc in from around it. StarNet expects a stretched picture, so it gets one,
   and the curve is undone on what it gives back [[209](#ref-astrocore-starlayers-without_stars)].
2. **The picture is stretched twice with the stars' settings,** with its stars and without them, by the same curve. What the two differ by, as a
   screen blend, is the stars' layer. The curve is always the natural one, lifted by `finish.apart_stretch`.
3. **The picture without stars is stretched with the nebula's settings,** and the stars' layer is laid over it, times
   `finish.apart_brightness` and with its colours times `finish.apart_colour`.

With the same settings for both, the picture is the one that a single stretch gives: in the test, on a drawn nebula with 90 stars, 99.99 % of
the values are within 0.1 of 255 levels, in every look. With the stars' stretch at 0.05 in place of 0.15, what is brighter than
half of white shrinks to less than 0.7 of its area away from the nebula, and between the stars nothing changes by a level
[[210](#ref-astrocore-looks-apart)]. Drawn from the half-size copy, the natural and HDR looks are within 1.2 levels of the full-size finish on average
[[211](#ref-astrocore-keep-apart)].

**Why.** The stretch that lifts a faint nebula out of the sky also lifts every star's faint edge, and the stars crowd the nebula. Guides
to processing by hand therefore stretch the two apart, the stars more gently [[212](#ref-nightphotons-starless), [213](#ref-siril-synthetic-stars)].
They separate the layers after a stretch or stretch each layer from the start; here the stars' layer is measured by the same curve that draws it, so nothing
shows where the two are joined. What a bright star covers stays a guess, as for the layers above. The alternative that needs no
star removal is `finish.star_reduction`, above; both can be used together.

### Narrowband colours in another mix (off by default)

A narrowband picture reaches the stretch as linear lines: the three of a mono camera's SHO or HOO, or the two of a dual-band filter, cleaned
and balanced. With `finish.palette` or a line's strength changed, the lines are mixed anew there:

- **A palette named by its lines** puts each line, times its strength, in the colour that the name gives it.
- **`dynamic`** takes the weights from how bright the lines are in each place. *H* and *O* are the brightness of H-alpha and OIII with
  the sky at 0 and the brightest nebulosity at 1, under a square root for the stretch. With *f*(*a*) = *a*^(1 − *a*), green is *k* · H-alpha
  + (1 − *k*) · OIII with *k* = *f*(*O* · *H*). Red is H-alpha, or with SII too *m* · SII + (1 − *m*) · H-alpha with *m* = *f*(*O*). Blue is OIII. The weights are
  Ludovic Reymond's [[214](#ref-coldestnights-dynamic)]. On that page they are applied to stretched pictures; here they only weigh, and what is mixed stays linear,
  so the stretch, the HDR compression and the noise figures work on it as on any other picture.
- **The stars** are measured before the mix, and their light and the sky round them are taken through it, so each is given the colour that it had. For the
  weights, what is narrower than 20 pixels is smoothed away, or a star would change the mix round it.

In the test, drawn nebulae of one line each come out in the colour that the palette's name says, and the bright stars' colours in HOO and in
the dynamic mix are within 0.03 of what they are in SHO, on a scale from 0 to 1 [[215](#ref-astrocore-palettes)]. For the live view, the half-size copy
holds the lines from before the mix. The curves need the full picture's brightness, so what is kept of that goes through the same mix, and
its noise changes as much as the copy's does; the picture drawn is then within 1 level of 255 of the full-size finish on average
[[216](#ref-astrocore-palettes-kept)].

**Why.** Which line gets which colour is a convention and a matter of taste. A fixed palette gives every place the same weights, so where two lines overlap,
one colour hides the other; weights that follow the lines keep the places apart by colour. Mixing before the stretch
and not after means that a change of colour can't clip or lift the sky. The alternative, stretching each line by itself and mixing
the stretched pictures, as is usual by hand, makes faint OIII as bright as H-alpha; here the balance does that, by an amount that is
written down.

### The JPEGs

In every finished JPEG, half a level of noise is added before the rounding, the same in every run and in all colours [[217](#ref-astrocore-dither)].

**Why.** A JPEG holds 256 levels. Where a picture is smooth and has little grain, rounding turns a slow change into steps, which
show as contour lines. Noise added before the rounding breaks them up, and the eye minds it less than the steps
[[218](#ref-roberts1962)]. In the test, a smooth ramp keeps under 60 % of its steps in a JPEG of quality 95, after a blur of 4 px [[219](#ref-astrocore-test_dither)]. A
higher JPEG quality alone keeps all of them. What is a whole level already, such as black, white and text, gets no noise. The 16-bit TIFF
needs none: its steps are 257 times finer.

### The copy that a look is redrawn from

A finish keeps `adjust.npz`: the linear picture from just before the star colours and the stretch, at half size, with its stars as
they were measured [[220](#ref-astrocore-keep)]. The looks can be drawn from it again with other settings of the stretch, the colours, the HDR
compression, the local contrast and the stars, by the same code that the finish uses. Behind a dual-band filter, `adjust_lines.npz` keeps
the picture of the two lines in the same way.

- **The curves are the full picture's.** A stretch starts from the sky's level, its noise and the brightest stars. A half-size copy
  has less noise and lower star peaks, so the brightness of up to 4 million pixels of the full picture is kept beside it, and
  the curves are taken from those.
- **Settings in pixels** are halved with the picture.
- **How close it is:** in the test, on a drawn nebula in the middle of the frame and on one that fills it, each look drawn from the
  copy with the run's settings must be within 1 of 255 brightness levels of the full-size finish on average, and with other settings within
  1.2. In both, 99 % of the values must be within 15. The largest differences are at the edges of stars.
- **Noise reduction** can't be judged on the copy: half size averages most of the noise away. So a change of it isn't drawn, and shows in the
  picture that is saved.
- **What is saved** isn't the copy enlarged. `refinish` runs the whole finish on the stack again with the changed settings, so a look
  that was saved unchanged is identical to the run's own picture in every pixel in the test [[221](#ref-astrocore-refinish)].

**Why.** A finish of a large stack takes minutes, nearly all of it for the gradient, the noise and the stars, which come before
the stretch. Choosing a look needs an answer at once. Finishing a stack that was made smaller first would be quick too, but noise
and stars measure differently there, so the noise reduction and the clean sky come out differently from the real finish.

### The picture for finishing by hand

A finish also writes `linear_prepared.fits`: the picture as it goes into noise reduction, with the crop, the gradient and the
colours done [[222](#ref-deepskyproc-linear)]. `linear_calibrated.fits` comes after the noise reduction and *Sky colour and a clean sky*'s first
step, and the middles of its overexposed stars are grey.

**Why.** Noise reduction can't be undone, and programs such as Siril and PixInsight have their own, which you may like better. The gradient and the colours are the other way round: they are the same work in any program, and here they
use the whole library's star colours and the plate solve. So the file stops between the two. Writing the stack alone would leave that work to
you, and `combined.fits` is there for that.

### Chart and plate solve

With a plate solve, `chart.jpg` draws a grid of right ascension and declination, every NGC, IC and
Messier object in the field from OpenNGC [[136](#ref-openngc)], north and east, and a scale bar [[223](#ref-astrocore-chart-draw_chart)]. It also labels
[[224](#ref-astrocore-fieldobjects)]:

- **named stars,** from the catalogue of names that the International Astronomical Union approved [[225](#ref-iau-csn)];
- **four nebula lists:** Sharpless's glowing clouds [[226](#ref-sharpless1959)], Barnard's dark clouds [[227](#ref-barnard1927)], Lynds's dark nebulae
  [[228](#ref-lynds1962)], drawn as circles of their catalogued area, and Abell's planetary nebulae, by their entries in the
  Strasbourg-ESO catalogue [[229](#ref-acker1992)]. A nebula in two lists keeps its better-known name;
- **asteroids and comets,** down to `finish.chart_moving_mag` (magnitude 16). NASA/JPL's small-body search [[230](#ref-jpl-sb-ident)] is asked
  for the field and for the middle of the captures. It integrates each orbit to that moment, so it also holds for photos
  that are years old, which today's orbital elements alone wouldn't. They move while the frames are taken, so their marks are
  approximate, and a picture made from several nights gets none.

A full field takes the most notable first, up to `finish.chart_max_labels`: Messier and named objects, then asteroids and
comets, named stars, the other NGC and IC objects by size, and the nebula lists by size, dark nebulae last.
`finish.chart_labels` turns each kind off. The nebula lists come from VizieR and the asteroids from JPL the first time, and
are kept in `_processed/_calibration` after that; without internet the chart is drawn without them, and the log says so.
`report.json` lists every labelled object with its place in the picture, type, size and magnitude. The tests put each kind at a known
place in synthetic pictures, and compare one asteroid's place with JPL Horizons.

The solve is also written into `linear_calibrated.fits` as standard WCS keywords [[114](#ref-greisen2002)], so Siril,
PixInsight or ASTAP know where it points [[223](#ref-astrocore-chart-draw_chart)]. The stacks get the same keywords from the plate solve that checks their image
scale, added to `stack.fits` and its XISF copy after they are written, with their pixels unchanged; the
integration keeps its reference stack's pixel grid, so `combined.fits` and `combined.xisf` carry the reference's
solution [[231](#ref-astrocore-chart-add_sky)].

### The lens in the plate solve

A plate solve gives where the picture points, its scale and its angle, as a flat projection of the sky
[[114](#ref-greisen2002)]. A camera lens, and many a telescope, bends the picture away from that, most at the corners
[[44](#ref-brown1971)]. With `platesolve.distortion` on `auto`, the picture's stars are found and paired with Gaia's
[[151](#ref-gaia2023)] from the middle outward, and the bend that is left over the flat solution is fitted by the polynomial
that lines up frames, with the same three conditions (*Frames framed differently*, above) [[232](#ref-astrocore-skyfit)]. Without
Gaia, with too few stars, when the bend isn't certain or when it moves no star by 0.3 px, the flat solution stays, and `report.json` says why
(`distortion`).

The chart, the star colours and the files' sky coordinates then use it. FITS and XISF files carry it as SIP keywords
[[46](#ref-shupe2005)], both ways round, from the sky to the picture and back [[233](#ref-astrocore-platesolve-sip_keys)]. The tests draw star fields through lenses that move the
corners by 8 px: every place in the picture must come out within 0.4 px of the truth, astropy must read the written
keywords to the same places, and a field without distortion must keep its flat solution, also when some of its lights are two stars in one.

**Why.** Without it, a chart's labels drift off their objects toward the corners, and stars there aren't matched to the
catalogue. SIP is the convention that FITS readers know for this [[46](#ref-shupe2005)]. The alternative of a lens profile, measured once for
each lens, focal length and focus, needs a library of profiles, and the picture's own stars are there anyway.

### Why the picture looks like this

After the looks are made, `details/finish/diagnosis.md` (and `.json`) says what the natural picture shows that a
`finish` setting could change, how strongly, and to what. It changes nothing in the picture
[[234](#ref-astrocore-diagnose)]. The rules:

- **The sky,** for the gradient and the colour, is the frame's border in eight regions, its corners and the
  middles of its edges, each judged by its darkest quarter of cells. A nebula or galaxy that reaches into a
  region leaves the rest of the region as sky. When too little of the frame is sky by the finish's own
  background fit (under 15 % of its cells, or 20 cells, or on fewer than three quarters of the frame), or the
  target is known to cover the whole picture, the gradient and the cast aren't judged, and the file says so.
- **Black point clipped:** over 5 % of the sky's pixels below 1.5 of 255, or the sky's median below 4 of 255.
  The fix lifts the sky: `finish.sky_level` to 0.07 when it is set below 0.05, else `finish.shadows_mad` up by
  1.5.
- **Gradient left:** one border region brighter than the darkest by at least 4 of 255 and a quarter of the
  sky's brightness, with a region beside it at least 12 % of the way up, and the region opposite within 30 %
  of the darkest. A glow in one region alone is a nebula or galaxy reaching in, and one bright on opposite
  sides too is the glow of something filling the frame: neither counts. The fix is `finish.background_degree`
  one higher, up to 4, or less `finish.graxpert_smoothing` with GraXpert.
- **Banding left:** the means of the linear sky's rows, or columns, against those of their 33 neighbours,
  spreading at least 4 times what the noise alone gives and 8 % of a pixel's noise. The fix is
  `finish.deband`; with it on already, the pattern is the camera's read-out, better taken out of each frame
  (`stack.deband_frames`).
- **Colour cast:** in at least three of the border regions, one colour at least 2.5 of 255 and 12 % of the
  sky's brightness away from the mean of the three. The finish makes the darkest sky neutral already, so what
  is left is a tint that the sky model couldn't follow or that a strong colour setting brings out: the fix is
  `finish.background_colour_detail` on, or `finish.saturation` down to 1.3; otherwise the file names the
  flats.
- **Bloated stars:** the stars' width at half their brightness in the picture at least 2.4 times their width
  in the linear image, and at least 5 px. The fix is `finish.star_reduction` one step up.
- **Soft stars:** wider than 7 px, or elongated beyond 1.5, in the linear image already. That is focus,
  seeing or tracking, and no setting is named.

The tests plant each fault in a synthetic picture, passed through the finish's own background fit, banding
removal, neutral sky and stretch. Each fault is flagged and the clean picture isn't; a nebula that fills the
frame, white or red, gives neither a gradient nor a cast; and the setting named lessens the fault
[[234](#ref-astrocore-diagnose)]. The limits come from those synthetic pictures, not yet from many real ones.

**Why.** Many `finish` settings shape a picture, and a cast, a gradient or a crushed sky doesn't say which one
to change. A false alarm costs more than a missed finding, since it sends someone to change a setting that was
right, so every rule needs a clear margin, and judges the sky only. The sky's darkest parts are the ones free of
nebula, as the background fit assumes. Bloated stars come from the stretch: a star's profile has wide, faint
wings [[235](#ref-moffat1969)], and a curve that lifts the faint parts lifts them too, so the star spreads. Star
reduction shrinks the discs in the picture; nothing in the finish sharpens stars that are already soft, which
is why that finding names no setting.

## Reports about the night

These reports change no result.

- **Session health** reads the night as a timeline from each frame's numbers. It reports cloud or haze
  when the star count falls 40 % or more as the sky rises; trailing; soft stars; a brightening sky; focus
  drift; a group whose usual frame is much poorer than its best; gaps of 5 minutes or more; and, from the registration, drift without dithering. Gaps must also be 5 times the usual time between
  frames [[236](#ref-astrocore-health-night_findings)]. The test
  finds the synthetic night's drift [[237](#ref-deepskyproc-synthetic_check-26)].
  How often to refocus comes from a straight line of star size against time, and against the temperature
  when the files record one. Two things that swell the stars without the focus drifting are kept out of it:
  frames in a stretch of cloud or haze, and one sudden jump. A jump counts when two levels, before and after,
  leave at most 0.6 times the line's squared error.
  A few star sizes that only scatter also fit some jump, because the best of all the places for it is taken
  [[238](#ref-andrews1993)], and some slope. So a jump must also take off 40 times the error that is left per frame. A
  slope's correlation must be 2.6 standard errors from none, by Fisher's transformation [[239](#ref-fisher1921)]. Both
  ask for a clearer change the fewer the frames.
  The tests make a night whose stars grow by 25 % at once, which must give no interval, and a steady drift with
  a refocus half way, whose rate must come out right. They also make groups of 8 to 30 frames that only scatter,
  by 20 %: at most 2 % of them may give an interval, and at most 2 % a jump
  [[240](#ref-astrocore-focus-step)].
  A target that sinks crosses more air, so its stars grow and dim without cloud or a slipping focus. With the
  observing site and the target's place known, each frame gets the target's height, and the height gives the
  air mass: how much air the light crosses, as a multiple of straight up [[241](#ref-kasten1989)]. Seeing makes a
  star's width grow as the air mass to the power 3/5 [[242](#ref-neilsen2019)], and the stars lose 0.25 magnitudes for
  each air mass, a clear night's loss near sea level [[243](#ref-schaefer2013)]. Cloud, soft stars, cooling and focus drift are
  reported only when they remain after that part is taken out. Only the seeing's part of a star
  can grow, so at most 5 arcseconds of its width counts, which leaves the wide stars of a short lens to the focus;
  the 5 is a judgement, a poor night's seeing. A change that the air is enough to explain is reported as the target's height
  [[244](#ref-astrocore-health-height)]. The tests make nights with a setting, a rising and a level target, and one where cloud and a drifting
  focus come on top of the setting.
- **Capture advice** compares each frame's noise with the camera's read noise from the master bias. It
  suggests longer subs until the sky's noise variance is 10 times the read noise's, where read noise adds
  under 5 % [[245](#ref-astrocore-advisor-sub_length), [246](#ref-howell2006-ch4)]. It also advises on dithering, and on sampling from the star size: under
  1.5 px per star width undersampled, over 4 px oversampled [[247](#ref-astrocore-advisor-sampling), [248](#ref-shannon1949)]. Stars that are both oversampled
  and more than 10 arcseconds across get other advice: check the focus, and the tracking or the tilt when
  their shape shows it. Neither binning nor a focal reducer would sharpen
  them. The 10 is a judgement: about three times the seeing that the planner assumes (3 arcseconds), so it
  leaves room for a poor night [[249](#ref-astrocore-advisor-soft)]. The test checks
  the sub-length advice on a read-noise-limited group [[250](#ref-deepskyproc-synthetic_check-27)].
  It also says how high the target stood from the first frame to the last, and compares that with the highest it stood in
  the dark that night, with the Sun at least 12° down. When another hour would have given 1.5 times less air, it says to start
  earlier or later; when that night had nothing better but another month has, it names the month. A
  target that never stands high from the site is compared with its own best, not with straight up. The heights
  include the air's refraction and agree with Astropy's within 0.03° at the Royal Observatory, Greenwich
  [[251](#ref-astrocore-targetheight), [252](#ref-astropy2022)]. They are kept in the night's folder, also as `target_altitude` in
  `session.json`, and stay out of the log, because a log goes into bug reports and heights with times can give a site away.
- **Field flatness** splits each stack into 5 x 5 zones and keeps the median star size and elongation of
  each. A fit of star size over the field, a slope plus a bowl, tells two patterns apart: stars growing
  toward one side is tilt, and stars growing toward every corner alike is field curvature, as when the
  spacing behind a flattener or reducer is off. Either is named once it reaches 15 %, as a pattern only,
  since which screw to turn can't be read reliably from one stack [[253](#ref-astrocore-flatness-measure)]. The
  zones are drawn in `flatness.png`, and `flatness_corners.jpg` shows the corners, the edges' middles and
  the centre at full size side by side [[254](#ref-astrocore-flatness-corners)].
- **Optics history** keeps one row per light group and night in
  `_processed/_calibration/optics_history.csv`, and flags a change in star size, roundness or star count
  on a setup once it has 4 nights [[255](#ref-astrocore-history-drift)].

**Why.** The numbers already measured for grading say a lot about a night. Turning them into plain
findings saves reading tables. The 10-times rule follows from noise adding in quadrature: when the sky's
variance is 10 times the read noise's, the read noise raises the total by √1.1, about 5 % [[246](#ref-howell2006-ch4)].

## References

1. <a id="ref-deepskyproc-synthetic_check"></a>Test: [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py), the synthetic nights.
2. <a id="ref-astrocore-frames-process_file"></a>Code: [`astrocore/frames.py, process_file`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/frames.py#L687).
3. <a id="ref-astrocore-inventory-classify_single"></a>Code: [`astrocore/inventory.py, classify_single`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L56-L70) and the defaults in [`astrocore/defaults.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/defaults.py#L37).
4. <a id="ref-astrocore-inventory-temporal_pass"></a>Code: [`astrocore/inventory.py, temporal_pass`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L73).
5. <a id="ref-astrocore-inventory-reject_lit_darks"></a>Code: [`astrocore/inventory.py, reject_lit_darks`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L94).
6. <a id="ref-deepskyproc-synthetic_check-2"></a>Test: [`deepskyproc/tests/synthetic_check.py, a trailed frame and a cloudy frame rejected`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L323-L327).
7. <a id="ref-deepskyproc-synthetic_check-3"></a>Test: [`deepskyproc/tests/synthetic_check.py, darks that caught light rejected`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L343-L344).
8. <a id="ref-astrocore-inventory-grade_group"></a>Code: [`astrocore/inventory.py, grade_group`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L185-L220).
9. <a id="ref-astrocore-star-count"></a>Code: [`astrocore/stars.py, detect`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stars.py#L184). Tests: [`astrocore/tests/test_star_count.py, test_found_counts_past_the_cap`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_star_count.py#L43) and [`test_a_frame_that_lost_most_of_its_stars_is_rejected`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_star_count.py#L53).
10. <a id="ref-deepskyproc-synthetic_check-4"></a>Test: [`deepskyproc/tests/synthetic_check.py, frames after midnight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L317).
11. <a id="ref-siril-stacking"></a>Siril documentation, *Stacking*: frame filtering, weighting and rejection methods, [siril.readthedocs.io/en/stable/preprocessing/stacking.html](https://siril.readthedocs.io/en/stable/preprocessing/stacking.html).
12. <a id="ref-astrocore-inventory-plan_group"></a>Code: [`astrocore/inventory.py, plan_group`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L419).
13. <a id="ref-deepskyproc-synthetic_check-5"></a>Test: [`deepskyproc/tests/synthetic_check.py, the night's own darks and a scaled dark`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L331-L335).
14. <a id="ref-astrocore-dark-choice"></a>Code: [`astrocore/calib_library.py, nearest_dark_for_scaling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calib_library.py#L350) and [`scaled_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calib_library.py#L338). Tests: [`astrocore/tests/test_dark_choice.py, test_short_session_darks_lose_to_a_quiet_library_set`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L32), [`test_tonights_own_darks_win_when_quiet_enough`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L36), [`test_a_dark_that_does_more_harm_than_good_is_not_used`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L44) and [`test_scaled_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L56).
15. <a id="ref-astrocore-mono-flats"></a>Code: [`astrocore/calib_library.py, _other_optics`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/calib_library.py#L385) and [`guessed_filter`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/calib_library.py#L394). Tests: [`astrocore/tests/test_monofilter.py, test_each_filter_takes_its_own_flats_only`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L81) and [`test_a_flat_that_names_no_filter_is_the_last_choice_and_says_so`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L90).
16. <a id="ref-astrocore-inventory-flat_check"></a>Code: [`astrocore/inventory.py, flat_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/inventory.py#L265-L299). Test: [`astrocore/tests/test_inventory_flat_check.py, test_the_offset_hides_the_vignetting_unless_the_lights_dark_comes_out_first`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_inventory_flat_check.py#L49).
17. <a id="ref-deepskyproc-synthetic_check-6"></a>Test: [`deepskyproc/tests/synthetic_check.py, the matching flat over the closer decoy`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L332-L333).
18. <a id="ref-astrocore-calibrate-flat_normaliser"></a>Code: [`astrocore/calibrate.py, flat_normaliser`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L75). Test: [`astrocore/tests/test_flat_colour.py, test_a_flat_has_no_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flat_colour.py#L28).
19. <a id="ref-astrocore-flatdust"></a>Code: [`astrocore/flatdust.py, repair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatdust.py#L162) and [`shadow_share`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatdust.py#L111); [`astrocore/calibrate.py, _flat_dust`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L551). Tests: [`astrocore/tests/test_flatdust.py, test_only_the_dust_that_is_gone_is_filled`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatdust.py#L64), [`test_a_nebula_over_the_spot_leaves_it_undecided`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatdust.py#L77), [`test_a_library_flat_is_repaired_for_the_group`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatdust.py#L167) and [`test_without_a_black_level_nothing_is_judged`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatdust.py#L187).
20. <a id="ref-astrocore-synthflat-build"></a>Code: [`astrocore/synthflat.py, build`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/synthflat.py#L203), [`fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/synthflat.py#L131) and [`verdict`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/synthflat.py#L188); [`astrocore/calibrate.py, _synthetic_flat`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L583). Tests: [`astrocore/tests/test_synthflat.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_synthflat.py).
21. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
22. <a id="ref-astrocore-calibrate-combine"></a>Code: [`astrocore/calibrate.py, combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L95).
23. <a id="ref-astrocore-calibrate-master_key"></a>Code: [`astrocore/calibrate.py, master_key`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L167).
24. <a id="ref-astrocore-calibrate-master_dest"></a>Code: [`astrocore/calibrate.py, _master_dest`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/astrocore/calibrate.py#L752). Test: [`astrocore/tests/test_calibration_dates.py, test_their_master_is_built_once_for_all_nights`](https://github.com/mayersjd/AstroProc/blob/6d1cc9c377646057b79797006ea8f22b0890d2c5/_tools/astrocore/tests/test_calibration_dates.py#L151).
25. <a id="ref-astrocore-ready-made"></a>Code: [`astrocore/readers.py, master_info`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/astrocore/readers.py#L205) and [`astrocore/calib_library.py, why_not`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/astrocore/calib_library.py#L363). Tests: [`astrocore/tests/test_ready_made_masters.py`](https://github.com/mayersjd/AstroProc/blob/667173659ae6a53e447975a5ca98e09dd1f45bfd/_tools/astrocore/tests/test_ready_made_masters.py).
26. <a id="ref-astrocore-calibrate-hot_from_dark"></a>Code: [`astrocore/calibrate.py, hot_from_dark`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L231), [`hot_from_lights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L271) and [`fix_hot`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L350).
27. <a id="ref-astrocore-calibrate-lone_pixels"></a>Code: [`astrocore/calibrate.py, lone_pixels`](https://github.com/mayersjd/AstroProc/blob/7ca4c6ca8ec63a815eff3dec0341ec0f69e013ff/_tools/astrocore/astrocore/calibrate.py#L348). Tests: [`astrocore/tests/test_bad_pixels.py, test_lone_pixels_are_hot_and_stars_are_not`](https://github.com/mayersjd/AstroProc/blob/7ca4c6ca8ec63a815eff3dec0341ec0f69e013ff/_tools/astrocore/tests/test_bad_pixels.py#L249) and [`test_a_night_gets_the_hot_pixels_its_dark_lacks`](https://github.com/mayersjd/AstroProc/blob/7ca4c6ca8ec63a815eff3dec0341ec0f69e013ff/_tools/astrocore/tests/test_bad_pixels.py#L261).
28. <a id="ref-astrocore-calibrate-no_dark"></a>Code: [`astrocore/calibrate.py, hot_from_lights`](https://github.com/mayersjd/AstroProc/blob/c6e5d15740732528fc3b80b5562ef9e3f03457ac/_tools/astrocore/astrocore/calibrate.py#L390). Test: [`astrocore/tests/test_bad_pixels.py, test_with_no_dark_the_centres_of_stars_stay`](https://github.com/mayersjd/AstroProc/blob/c6e5d15740732528fc3b80b5562ef9e3f03457ac/_tools/astrocore/tests/test_bad_pixels.py#L264).
29. <a id="ref-code:astrocore/calibrate.py:bad_pixel_map"></a>Code: [`astrocore/calibrate.py, bad_pixel_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L412).
30. <a id="ref-test:astrocore/tests/test_bad_pixels.py:test_dead_column_repaired_from_its_neighbours"></a>Test: [`astrocore/tests/test_bad_pixels.py, test_dead_column_repaired_from_its_neighbours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_bad_pixels.py#L80).
31. <a id="ref-code:astrocore/calibrate.py:load_bad_map"></a>Code: [`astrocore/calibrate.py, load_bad_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L456).
32. <a id="ref-astrocore-calibrate-fit_dark"></a>Code: [`astrocore/calibrate.py, fit_dark`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L880).
33. <a id="ref-deepskyproc-synthetic_check-7"></a>Test: [`deepskyproc/tests/synthetic_check.py, the dark current fitted to a warmer night`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L477-L480).
34. <a id="ref-astrocore-dark-fit"></a>Code: [`astrocore/calibrate.py, fit_dark`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calibrate.py#L880) and [`astrocore/stack.py, _dark_report`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1749). Tests: [`astrocore/tests/test_dark_choice.py, test_the_fit_reaches_the_planned_scale`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L78) and [`test_a_dark_current_that_is_not_there_is_reported`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_dark_choice.py#L86).
35. <a id="ref-zwo-ampglow"></a>ZWO, *What is "amp glow"?* (2018), [zwoastro.com/2018/04/03/what-is-amp-glow](https://www.zwoastro.com/2018/04/03/what-is-amp-glow).
36. <a id="ref-beltrame-cmos"></a>A. Beltrame, *CMOS Cameras: Dark current theory, measurement & image calibration*, [pixinsight.com/doc/docs/DC_tutorial/DC_tutorial.pdf](https://pixinsight.com/doc/docs/DC_tutorial/DC_tutorial.pdf).
37. <a id="ref-astrocore-ampglow"></a>Code: [`astrocore/ampglow.py`](https://github.com/mayersjd/AstroProc/blob/ccb458a22583c74eaa5d45a03a2126114a4f9837/_tools/astrocore/astrocore/ampglow.py). Tests: [`astrocore/tests/test_ampglow.py`](https://github.com/mayersjd/AstroProc/blob/ccb458a22583c74eaa5d45a03a2126114a4f9837/_tools/astrocore/tests/test_ampglow.py).
38. <a id="ref-astrocore-reference-frame"></a>Code: [`astrocore/stack.py, _reference_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1711), [`_match_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1668) and [`_warn_left_out`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1735). Tests: [`astrocore/tests/test_reference_frame.py, test_the_sharpest_framed_elsewhere_is_not_the_reference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_reference_frame.py#L43), [`test_refocusing_loses_no_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_reference_frame.py#L66) and [`test_a_warning_names_the_commonest_reason`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_reference_frame.py#L93).
39. <a id="ref-astrocore-stars-match"></a>Code: [`astrocore/stars.py, match`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stars.py#L380-L425).
40. <a id="ref-astrocore-stars-similarity_lsq"></a>Code: [`astrocore/stars.py, similarity_lsq`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stars.py#L320).
41. <a id="ref-deepskyproc-synthetic_check-8"></a>Test: [`deepskyproc/tests/synthetic_check.py, registration against the true drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L380).
42. <a id="ref-valdes1995-groth"></a>F. G. Valdes, L. E. Campusano, J. D. Velasquez and P. B. Stetson (1995), "FOCAS automatic catalog matching algorithms", *Publications of the Astronomical Society of the Pacific* 107, 1119-1128, [1995PASP..107.1119V](https://ui.adsabs.harvard.edu/abs/1995PASP..107.1119V). It builds on E. J. Groth (1986), *The Astronomical Journal* 91, 1244.
43. <a id="ref-fischler1981"></a>M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
44. <a id="ref-brown1971"></a>D. C. Brown (1971), "Close-range camera calibration", *Photogrammetric Engineering* 37(8), 855-866.
45. <a id="ref-astrocore-lensmap-fit"></a>Code: [`astrocore/lensmap.py, fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lensmap.py#L98) and [`_judged`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lensmap.py#L152). Tests: [`astrocore/tests/test_lensmap.py, test_two_framings_line_up_to_the_corners`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lensmap.py#L76) and [`test_a_similarity_that_is_enough_is_left_alone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lensmap.py#L99).
46. <a id="ref-shupe2005"></a>D. L. Shupe, M. Moshir, J. Li, D. Makovoz, R. Narron and R. N. Hook (2005), "The SIP convention for representing distortion in FITS image headers", *Astronomical Data Analysis Software and Systems XIV*, ASP Conference Series 347, 491, [2005ASPC..347..491S](https://ui.adsabs.harvard.edu/abs/2005ASPC..347..491S).
47. <a id="ref-stone1974"></a>M. Stone (1974), "Cross-validatory choice and assessment of statistical predictions", *Journal of the Royal Statistical Society B* 36(2), 111-147, [doi:10.1111/j.2517-6161.1974.tb00994.x](https://doi.org/10.1111/j.2517-6161.1974.tb00994.x).
48. <a id="ref-astrocore-stack"></a>Code: [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1-L38).
49. <a id="ref-astrocore-stack-wts"></a>Code: [`astrocore/stack.py, the weights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L458).
50. <a id="ref-astrocore-stack-auto-weights"></a>Code: [`astrocore/stack.py, unevenness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1427) and [`_auto_method`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1443). Tests: [`astrocore/tests/test_frame_weights.py, test_auto_keeps_noise_weights_for_an_even_group`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_frame_weights.py#L112), [`test_auto_takes_quality_weights_when_most_frames_are_poor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_frame_weights.py#L119) and [`test_auto_gives_rounder_stars_when_most_frames_are_trailed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_frame_weights.py#L136).
51. <a id="ref-astrocore-stack-_t_thresholds"></a>Code: [`astrocore/stack.py, _t_thresholds`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L989-L998) and [`the clip`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1177).
52. <a id="ref-deepskyproc-synthetic_check-9"></a>Test: [`deepskyproc/tests/synthetic_check.py, few good pixels rejected`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L399).
53. <a id="ref-deepskyproc-synthetic_check-10"></a>Test: [`deepskyproc/tests/synthetic_check.py, the noise reduction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L381-L382).
54. <a id="ref-astrocore-stack-rejection"></a>Code: [`astrocore/stack.py, rejection_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L346), [`_winsorize`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L367), [`_pass2_winsor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L424) and [`esd_combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L494). Tests: [`astrocore/tests/test_rejection.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_rejection.py).
55. <a id="ref-rosner1983"></a>B. Rosner (1983), "Percentage Points for a Generalized ESD Many-Outlier Procedure", *Technometrics* 25(2), 165-172.
56. <a id="ref-astrocore-localnorm-correction"></a>Code: [`astrocore/localnorm.py, correction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/localnorm.py#L117), [`sky_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/localnorm.py#L35) and [`apply`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/localnorm.py#L151); [`astrocore/stack.py, normalise_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1019). Tests: [`astrocore/tests/test_localnorm.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_localnorm.py).
57. <a id="ref-astrocore-stack-fill_clipped"></a>Code: [`astrocore/stack.py, fill_clipped`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L1541). Test: [`astrocore/tests/test_clipped_cores.py, test_a_lone_bright_star_gets_no_hole`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_clipped_cores.py#L23).
58. <a id="ref-taylor1997"></a>J. R. Taylor (1997), *An Introduction to Error Analysis*, 2nd edition, University Science Books: chapter 7, weighted averages.
59. <a id="ref-astrocore-trails"></a>Code: [`astrocore/trails.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/trails.py). Tests: [`astrocore/tests/test_trails.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_trails.py).
60. <a id="ref-duda1972"></a>R. O. Duda and P. E. Hart (1972), "Use of the Hough transformation to detect lines and curves in pictures", *Communications of the ACM* 15(1), 11-15, [doi:10.1145/361237.361242](https://doi.org/10.1145/361237.361242).
61. <a id="ref-deepskyproc-synthetic_check-11"></a>Test: [`deepskyproc/tests/synthetic_check.py, the trail removed from 11 frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L397-L398).
62. <a id="ref-deepskyproc-synthetic_check-12"></a>Test: [`deepskyproc/tests/synthetic_check.py, the trail removed from 3 frames, too few to clip`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L804-L805).
63. <a id="ref-deepskyproc-synthetic_check-13"></a>Test: [`deepskyproc/tests/synthetic_check.py, no trail found where there is none`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L408).
64. <a id="ref-astrocore-stack-measure_pattern"></a>Code: [`astrocore/stack.py, measure_pattern`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L844) and [`fixed_pattern`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L705).
65. <a id="ref-deepskyproc-synthetic_check-14"></a>Test: [`deepskyproc/tests/synthetic_check.py, the fixed pattern`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L428-L431).
66. <a id="ref-astrocore-stack-pattern_threads"></a>Code: [`astrocore/stack.py, measure_pattern`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L844) and [`astrocore/workers.py, one_cv_thread`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/workers.py#L112). Tests: [`astrocore/tests/test_pattern_threads.py, test_the_pattern_does_not_depend_on_the_threads`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_pattern_threads.py#L82) and [`test_nor_on_how_many_threads_opencv_has`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_pattern_threads.py#L90).
67. <a id="ref-astrocore-calcheck-dark_field"></a>Code: [`astrocore/calcheck.py, dark_field`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calcheck.py#L605), [`spots`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calcheck.py#L133) and [`_drop_impossible`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/calcheck.py#L412). Tests: [`astrocore/tests/test_calcheck.py, test_a_flats_dark_corners_are_not_searched_for_dust`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_calcheck.py#L113) and [`test_a_shadow_deeper_than_all_the_light_is_no_shadow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_calcheck.py#L128).
68. <a id="ref-astrocore-stack-deband_rows"></a>Code: [`astrocore/stack.py, deband_rows`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L555) and [`_starlight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stack.py#L541). Test: [`astrocore/tests/test_frame_deband.py, test_no_dark_rows_beside_stars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_frame_deband.py#L81).
69. <a id="ref-astrocore-test_frame_deband-test_banding_removed"></a>Tests: [`astrocore/tests/test_frame_deband.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_frame_deband.py#L23-L31).
70. <a id="ref-astrocore-stack-_row_to_row"></a>Code: [`astrocore/stack.py, _row_to_row`](https://github.com/mayersjd/AstroProc/blob/914a83ec1e578a102fb9f3fffd8e7d271878b26c/_tools/astrocore/astrocore/stack.py#L782). Tests: [`astrocore/tests/test_frame_deband.py, test_a_nebulas_edges_are_no_banding`](https://github.com/mayersjd/AstroProc/blob/914a83ec1e578a102fb9f3fffd8e7d271878b26c/_tools/astrocore/tests/test_frame_deband.py#L100) and [`test_banding_goes_and_the_nebula_stays`](https://github.com/mayersjd/AstroProc/blob/914a83ec1e578a102fb9f3fffd8e7d271878b26c/_tools/astrocore/tests/test_frame_deband.py#L107).
71. <a id="ref-astrocore-test_stack_bands-test_deepsky_bands_equal_the_whole_frame"></a>Test: [`astrocore/tests/test_stack_bands.py, test_deepsky_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stack_bands.py#L62).
72. <a id="ref-astrocore-gpustack"></a>Code: [`astrocore/gpustack.py`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/astrocore/gpustack.py#L402) and [`astrocore/gpu.py`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/astrocore/gpu.py#L91).
73. <a id="ref-webgpu"></a>W3C, [*WebGPU*](https://www.w3.org/TR/webgpu/) (Candidate Recommendation Draft).
74. <a id="ref-astrocore-gpustack-lanczos"></a>Code: [`astrocore/gpustack.py, lanczos_table`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/astrocore/gpustack.py#L260). Test: [`astrocore/tests/test_gpustack.py, test_lanczos_weights_are_opencvs`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/tests/test_gpustack.py#L186).
75. <a id="ref-welford1962"></a>B. P. Welford (1962), "Note on a method for calculating corrected sums of squares and products", *Technometrics* 4(3), 419-420, [doi:10.1080/00401706.1962.10490022](https://doi.org/10.1080/00401706.1962.10490022).
76. <a id="ref-windows-tdr"></a>Microsoft, [*Timeout detection and recovery*](https://learn.microsoft.com/en-us/windows-hardware/drivers/display/timeout-detection-and-recovery), Windows drivers.
77. <a id="ref-astrocore-gpustack-tests"></a>Tests: [`astrocore/tests/test_gpustack.py`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/tests/test_gpustack.py#L105): the card's stack against the processor's, in bands, and a card that fails.
78. <a id="ref-wgpu-py"></a>A. Klein and K. van Golen, *wgpu-py*, WebGPU for Python, [github.com/pygfx/wgpu-py](https://github.com/pygfx/wgpu-py).
79. <a id="ref-astrocore-deband-kept"></a>Code: [`astrocore/stack.py, keep_deband`](https://github.com/mayersjd/AstroProc/blob/19413d241355978803ca9ad2285af6bedcadcbb9/_tools/astrocore/astrocore/stack.py#L720).
80. <a id="ref-code:astrocore/drizzle.py:splat"></a>Code: [`astrocore/drizzle.py, splat`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/drizzle.py#L73).
81. <a id="ref-fruchter2002"></a>A. S. Fruchter and R. N. Hook (2002), "Drizzle: a method for the linear reconstruction of undersampled images", *Publications of the Astronomical Society of the Pacific* 114, 144-152, [doi:10.1086/338393](https://doi.org/10.1086/338393).
82. <a id="ref-code:astrocore/drizzle.py:message"></a>Code: [`astrocore/drizzle.py, message`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/drizzle.py#L321).
83. <a id="ref-test:astrocore/tests/test_drizzle.py:test_drizzle_gives_finer_stars_than_the_plain_stack"></a>Test: [`astrocore/tests/test_drizzle.py, test_drizzle_gives_finer_stars_than_the_plain_stack`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_drizzle.py#L102).
84. <a id="ref-test:astrocore/tests/test_drizzle.py:test_a_night_without_dither_is_warned"></a>Test: [`astrocore/tests/test_drizzle.py, test_a_night_without_dither_is_warned`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_drizzle.py#L127).
85. <a id="ref-deepskyproc-integrate"></a>Code: [`deepskyproc/integrate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L1-L31).
86. <a id="ref-deepskyproc-synthetic_check-15"></a>Test: [`deepskyproc/tests/synthetic_check.py, scale, brightness and rotation between nights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L501-L509).
87. <a id="ref-deepskyproc-integrate-bend"></a>Code: [`deepskyproc/integrate.py, _bend`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L337). Test: [`deepskyproc/tests/unit_check.py, test_integration_lens`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L337).
88. <a id="ref-deepskyproc-integrate-w"></a>Code: [`deepskyproc/integrate.py, the weights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L462-L476).
89. <a id="ref-deepskyproc-synthetic_check-16"></a>Test: [`deepskyproc/tests/synthetic_check.py, the core filled from the short exposures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L550-L551).
90. <a id="ref-eso-extinction"></a>European Southern Observatory, "La Silla extinction coefficients", [eso.org](https://www.eso.org/sci/observing/tools/Extinction.html): from the ESO Users Manual 1993.
91. <a id="ref-massey-atmosphere"></a>P. Massey, "The Effects of Earth's Atmosphere (and the ISM) on Astronomical Observations", Lowell Observatory, [lowell.edu](https://ftp.lowell.edu/www_users/massey/7_Atmosphere.pdf): slides of a 2015 lecture, with typical extinction in U, B, V, R and I.
92. <a id="ref-deepskyproc-nightcolour"></a>Code: [`deepskyproc/nightcolour.py, compare`](https://github.com/mayersjd/AstroProc/blob/34421a09f66b6095c93658de357e7f48f5e34abb/_tools/deepskyproc/deepskyproc/nightcolour.py#L43) and [`judge`](https://github.com/mayersjd/AstroProc/blob/34421a09f66b6095c93658de357e7f48f5e34abb/_tools/deepskyproc/deepskyproc/nightcolour.py#L57).
93. <a id="ref-deepskyproc-unit_check-nightcolour"></a>Test: [`deepskyproc/tests/unit_check.py, test_nights_by_colour`](https://github.com/mayersjd/AstroProc/blob/34421a09f66b6095c93658de357e7f48f5e34abb/_tools/deepskyproc/tests/unit_check.py#L339).
94. <a id="ref-deepskyproc-integrate-colour_vignetting"></a>Code: [`deepskyproc/integrate.py, colour_vignetting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L101).
95. <a id="ref-deepskyproc-colour-vignetting-skip"></a>Code: [`deepskyproc/integrate.py, colour_vignetting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L101) and [`_corner_change`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/deepskyproc/integrate.py#L166). Test: [`deepskyproc/tests/unit_check.py, test_integrate_helpers`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/unit_check.py#L206).
96. <a id="ref-astrocore-skycolour-agreementmap"></a>Code: [`astrocore/skycolour.py, AgreementMap`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/skycolour.py#L106).
97. <a id="ref-deepskyproc-flatedges-measure"></a>Code: [`deepskyproc/flatedges.py, measure`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/deepskyproc/flatedges.py#L198) and [`astrocore/stack.py, _write_sky_cells`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/astrocore/astrocore/stack.py#L2269).
98. <a id="ref-deepskyproc-flatedges-decide"></a>Code: [`deepskyproc/flatedges.py, decide`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/deepskyproc/flatedges.py#L242). Test: [`deepskyproc/tests/flat_edges_check.py, test_together`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L161).
99. <a id="ref-deepskyproc-flat_edges_check"></a>Tests: [`deepskyproc/tests/flat_edges_check.py, test_strip_or_nebula`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L99), [`test_no_movement`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L121) and [`test_nights_that_see_nothing_dont_count`](https://github.com/mayersjd/AstroProc/blob/83b5e8a59e669e26380a516d0b8fb1f6b6408bc0/_tools/deepskyproc/tests/flat_edges_check.py#L132).
100. <a id="ref-wittman2011"></a>D. Wittman, R. Ryan and P. Thorman (2011), "Ubercalibration of the Deep Lens Survey", [arXiv:1111.2058](https://arxiv.org/abs/1111.2058).
101. <a id="ref-kuhn1991"></a>J. R. Kuhn, H. Lin and D. Loranz (1991), "Gain calibrating nonuniform image-array data using only the image data", *Publications of the Astronomical Society of the Pacific* 103, 1097-1108, [doi:10.1086/132932](https://doi.org/10.1086/132932).
102. <a id="ref-astrocore-monofilter"></a>Code: [`astrocore/monofilter.py, of_frame`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/astrocore/monofilter.py#L72). Tests: [`astrocore/tests/test_monofilter.py, test_the_ways_a_filter_is_written`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L26), [`test_the_header_names_the_filter_or_else_the_folder`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L41) and [`test_a_mono_frame_keeps_every_pixel`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/astrocore/tests/test_monofilter.py#L97).
103. <a id="ref-deepskyproc-channels"></a>Code: [`deepskyproc/channels.py, run`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/deepskyproc/channels.py#L37). Tests: [`deepskyproc/tests/test_channels.py, test_every_picture_that_the_filters_allow`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L20) and [`test_filters_lined_up_and_put_together`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L102).
104. <a id="ref-deepskyproc-channels-luminance"></a>Code: [`deepskyproc/channels.py, with_luminance`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/deepskyproc/channels.py#L113). Test: [`deepskyproc/tests/test_channels.py, test_luminance_takes_noise_out_and_leaves_the_colours`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/deepskyproc/tests/test_channels.py#L40).
105. <a id="ref-astrocore-dualband-balanced"></a>Code: [`astrocore/dualband.py, balanced`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/astrocore/dualband.py#L140) and [`catalogue_stars`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/astrocore/dualband.py#L156). Test: [`astrocore/tests/test_dualband.py, test_three_lines_are_brought_up_alike_and_two_keep_the_red_one_ahead`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/tests/test_dualband.py#L145).
106. <a id="ref-astrocore-dualband-whiten"></a>Code: [`astrocore/dualband.py, _whiten`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/astrocore/dualband.py#L217). Test: [`astrocore/tests/test_dualband.py, test_a_bright_knot_of_nebula_is_not_painted_white_like_stars_that_run_together`](https://github.com/mayersjd/AstroProc/blob/07d6e7153115c819af8d071fe37e32c0abf13c34/_tools/astrocore/tests/test_dualband.py#L157).
107. <a id="ref-deepskyproc-mono-night"></a>Test: [`dev/tests/test_synthetic_night_deepsky.py, test_a_mono_camera_s_filters_become_one_picture_each_and_one_together`](https://github.com/mayersjd/AstroProc/blob/85fe5b50600fe7c0b9740545b0a9275f8f2e6f18/_tools/dev/tests/test_synthetic_night_deepsky.py#L99).
108. <a id="ref-rector2007"></a>T. A. Rector, Z. G. Levay, L. M. Frattare, J. English and K. Pu'uohau-Pummill (2007), "Image-processing techniques for the creation of presentation-quality astronomical images", *The Astronomical Journal* 133(2), 598-611, [doi:10.1086/510117](https://doi.org/10.1086/510117).
109. <a id="ref-nasa-m16-palette"></a>NASA Space Science Data Coordinated Archive, caption of the Hubble Space Telescope's picture of M 16 by J. Hester and P. Scowen, [nssdc.gsfc.nasa.gov](https://nssdc.gsfc.nasa.gov/photo_gallery/caption/hst_pillars_m16.txt).
110. <a id="ref-astrocore-pointings"></a>Code: [`astrocore/pointings.py`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/astrocore/astrocore/pointings.py#L76). Test: [`deepskyproc/tests/test_panels.py, test_frames_are_sorted_into_panels_by_where_they_point`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L161) and [`test_raw_files_are_sorted_into_panels_by_their_folders_names`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L169).
111. <a id="ref-deepskyproc-panels-attitudes"></a>Code: [`deepskyproc/panels.py, _attitudes`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L234) and [`_agree`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L169). Test: [`deepskyproc/tests/test_panels.py, test_a_panel_that_cannot_be_placed_is_left_out_by_name`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L135).
112. <a id="ref-deepskyproc-panels-settle"></a>Code: [`deepskyproc/panels.py, _settle`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L273).
113. <a id="ref-szeliski2006"></a>R. Szeliski (2006), "Image alignment and stitching: a tutorial", *Foundations and Trends in Computer Graphics and Vision* 2(1), 1-104, [doi:10.1561/0600000009](https://doi.org/10.1561/0600000009).
114. <a id="ref-greisen2002"></a>E. W. Greisen and M. R. Calabretta (2002), "Representations of world coordinates in FITS", *Astronomy & Astrophysics* 395, 1061-1075, [doi:10.1051/0004-6361:20021326](https://doi.org/10.1051/0004-6361:20021326).
115. <a id="ref-deepskyproc-panels-by_stars"></a>Code: [`deepskyproc/panels.py, _by_stars`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L423).
116. <a id="ref-astrocore-mosaic"></a>Code: [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/mosaic.py#L1-L4).
117. <a id="ref-deepskyproc-panels-along"></a>Code: [`deepskyproc/panels.py, _along`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/deepskyproc/panels.py#L453). Test: [`deepskyproc/tests/test_panels.py, test_a_flat_that_does_not_fit_its_panel_is_said`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L186).
118. <a id="ref-burt1983"></a>P. J. Burt and E. H. Adelson (1983), "A multiresolution spline with application to image mosaics", *ACM Transactions on Graphics* 2(4), 217-236, [doi:10.1145/245.247](https://doi.org/10.1145/245.247).
119. <a id="ref-deepskyproc-panels"></a>Test: [`deepskyproc/tests/test_panels.py, test_solved_panels_make_one_even_picture`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L94) and [`test_panels_without_a_plate_solve_are_placed_by_their_stars`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/deepskyproc/tests/test_panels.py#L110).
120. <a id="ref-deepskyproc-mosaic-night"></a>Test: [`dev/tests/test_synthetic_night_deepsky.py, test_a_mosaic_s_panels_become_one_even_picture`](https://github.com/mayersjd/AstroProc/blob/1e89e65f6b8a4b1fb93f8c071449bd1979114e35/_tools/dev/tests/test_synthetic_night_deepsky.py#L136).
121. <a id="ref-deepskyproc-across"></a>Code: [`deepskyproc/across.py`](https://github.com/mayersjd/AstroProc/blob/3261bd44b2c2c67f3b815b4dd07eeec06af70a35/_tools/deepskyproc/deepskyproc/across.py#L184), [`_by_pattern`](https://github.com/mayersjd/AstroProc/blob/3261bd44b2c2c67f3b815b4dd07eeec06af70a35/_tools/deepskyproc/deepskyproc/across.py#L156) and [`brightness`](https://github.com/mayersjd/AstroProc/blob/3261bd44b2c2c67f3b815b4dd07eeec06af70a35/_tools/deepskyproc/deepskyproc/across.py#L224).
122. <a id="ref-deepskyproc-unit_check-across"></a>Test: [`deepskyproc/tests/unit_check.py, test_across_optics`](https://github.com/mayersjd/AstroProc/blob/3261bd44b2c2c67f3b815b4dd07eeec06af70a35/_tools/deepskyproc/tests/unit_check.py#L573) and [`test_across_rich_field`](https://github.com/mayersjd/AstroProc/blob/3261bd44b2c2c67f3b815b4dd07eeec06af70a35/_tools/deepskyproc/tests/unit_check.py#L614).
123. <a id="ref-deepskyproc-across-_bent"></a>Code: [`deepskyproc/across.py, _bent`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/deepskyproc/deepskyproc/across.py#L224) and [`_worth`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/deepskyproc/deepskyproc/across.py#L242). Test: [`deepskyproc/tests/unit_check.py, test_across_lens`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/deepskyproc/tests/unit_check.py#L614).
124. <a id="ref-deepskyproc-across-combine"></a>Code: [`deepskyproc/across.py, combine`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L436), [`_background_fit`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L319), [`_band_noise`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L421) and [`write_picture`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/deepskyproc/across.py#L525).
125. <a id="ref-deepskyproc-unit_check-one_scale"></a>Test: [`deepskyproc/tests/unit_check.py, test_across_one_scale`](https://github.com/mayersjd/AstroProc/blob/4323bc93e8549381512d50fce42646aa689072b2/_tools/deepskyproc/tests/unit_check.py#L531).
126. <a id="ref-deepskyproc-unit_check-inset"></a>Test: [`deepskyproc/tests/unit_check.py, test_across_inset`](https://github.com/mayersjd/AstroProc/blob/3b943798de334d67164b79151b3c12bcc6bdfcdb/_tools/deepskyproc/tests/unit_check.py#L603).
127. <a id="ref-astrocore-finish-auto_crop"></a>Code: [`astrocore/finish.py, auto_crop`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L89).
128. <a id="ref-astrocore-finish-deband"></a>Code: [`astrocore/finish.py, deband`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L107).
129. <a id="ref-deepskyproc-synthetic_check-17"></a>Test: [`deepskyproc/tests/synthetic_check.py, banding removed and a clean image left alone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L820-L824).
130. <a id="ref-hecht2017-chromatic"></a>E. Hecht (2017), *Optics*, 5th edition, Pearson: chromatic aberrations.
131. <a id="ref-astrocore-finish-align_colours"></a>Code: [`astrocore/finish.py, align_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L595).
132. <a id="ref-deepskyproc-synthetic_check-18"></a>Test: [`deepskyproc/tests/synthetic_check.py, no colour fringes applied where there are none`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L563-L564).
133. <a id="ref-astrocore-finish-background_builtin"></a>Code: [`astrocore/finish.py, background_builtin`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L264).
134. <a id="ref-deepskyproc-synthetic_check-19"></a>Test: [`deepskyproc/tests/synthetic_check.py, the light-pollution gradient`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L599-L601).
135. <a id="ref-graxpert"></a>S. Hirschmann and contributors, *GraXpert*, software for background extraction and noise reduction, [github.com/Steffenhir/GraXpert](https://github.com/Steffenhir/GraXpert).
136. <a id="ref-openngc"></a>M. Verga, *OpenNGC*, a database of NGC and IC objects, CC BY-SA 4.0, [github.com/mattiaverga/OpenNGC](https://github.com/mattiaverga/OpenNGC). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
137. <a id="ref-koenker1978"></a>R. Koenker and G. Bassett (1978), "Regression Quantiles", *Econometrica* 46(1), 33-50, [econometricsociety.org/publications/econometrica/1978/01/01/regression-quantiles](https://www.econometricsociety.org/publications/econometrica/1978/01/01/regression-quantiles).
138. <a id="ref-astrocore-finish-filled"></a>Code: [`astrocore/finish.py, _under_the_glow`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/astrocore/finish.py#L383) and [`_filling`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/astrocore/finish.py#L399), and [`astrocore/skycat.py, covers`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/astrocore/skycat.py#L141).
139. <a id="ref-astrocore-finish-level_stats"></a>Code: [`astrocore/finish.py, level_stats`](https://github.com/mayersjd/AstroProc/blob/6dd0801915d2b754afc5668f0ff5ef1b950b834d/_tools/astrocore/astrocore/finish.py#L1517). Test: [`astrocore/tests/test_filled_frame.py, test_the_finished_faint_light_stands_above_the_sky`](https://github.com/mayersjd/AstroProc/blob/6dd0801915d2b754afc5668f0ff5ef1b950b834d/_tools/astrocore/tests/test_filled_frame.py#L116).
140. <a id="ref-test-filled-frame"></a>Tests: [`astrocore/tests/test_filled_frame.py, test_a_nebula_that_fills_the_frame_keeps_its_faint_light`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/tests/test_filled_frame.py#L55), [`test_the_faint_light_keeps_more_of_its_colour`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/tests/test_filled_frame.py#L114) and [`test_what_fills_a_picture`](https://github.com/mayersjd/AstroProc/blob/bf13cc2235b0aac09ec33b6897aa8ea41f0b97d3/_tools/astrocore/tests/test_filled_frame.py#L70).
141. <a id="ref-code:astrocore/deconv.py:measure"></a>Code: [`astrocore/deconv.py, measure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/deconv.py#L93).
142. <a id="ref-richardson1972"></a>W. H. Richardson (1972), "Bayesian-based iterative method of image restoration", *Journal of the Optical Society of America* 62(1), 55-59, [doi:10.1364/JOSA.62.000055](https://doi.org/10.1364/JOSA.62.000055).
143. <a id="ref-lucy1974"></a>L. B. Lucy (1974), "An iterative technique for the rectification of observed distributions", *The Astronomical Journal* 79(6), 745-754, [doi:10.1086/111605](https://doi.org/10.1086/111605).
144. <a id="ref-astrocore-deconv-_even_colours"></a>Code: [`astrocore/deconv.py, _even_colours`](https://github.com/mayersjd/AstroProc/blob/789f36f7ce77247cbd52ad2ae4200a0d2a56d143/_tools/astrocore/astrocore/deconv.py#L141). Tests: [`astrocore/tests/test_deconv.py, test_white_stars_stay_white_when_red_and_blue_stars_are_wider`](https://github.com/mayersjd/AstroProc/blob/789f36f7ce77247cbd52ad2ae4200a0d2a56d143/_tools/astrocore/tests/test_deconv.py#L158) and [`test_the_white_balance_is_the_same_with_deconvolution`](https://github.com/mayersjd/AstroProc/blob/789f36f7ce77247cbd52ad2ae4200a0d2a56d143/_tools/astrocore/tests/test_deconv.py#L177).
145. <a id="ref-astrocore-deconv-deconvolve"></a>Code: [`astrocore/deconv.py, deconvolve`](https://github.com/mayersjd/AstroProc/blob/789f36f7ce77247cbd52ad2ae4200a0d2a56d143/_tools/astrocore/astrocore/deconv.py#L231).
146. <a id="ref-test:astrocore/tests/test_deconv.py:test_known_blur_gives_smaller_stars_and_leaves_the_sky"></a>Test: [`astrocore/tests/test_deconv.py, test_known_blur_gives_smaller_stars_and_leaves_the_sky`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_deconv.py#L55).
147. <a id="ref-test:astrocore/tests/test_deconv.py:test_no_ringing_around_a_bright_star"></a>Test: [`astrocore/tests/test_deconv.py, test_no_ringing_around_a_bright_star`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_deconv.py#L71).
148. <a id="ref-starck2002"></a>J.-L. Starck, E. Pantin and F. Murtagh (2002), "Deconvolution in astronomy: a review", *Publications of the Astronomical Society of the Pacific* 114, 1051-1069, [doi:10.1086/342606](https://doi.org/10.1086/342606).
149. <a id="ref-astrocore-finish-camera_colour"></a>Code: [`astrocore/finish.py, camera_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L486).
150. <a id="ref-astap"></a>H. Kleijn, *ASTAP*, astrometric stacking program and plate solver, [hnsky.org/astap.htm](https://www.hnsky.org/astap.htm).
151. <a id="ref-gaia2023"></a>Gaia Collaboration, A. Vallenari et al. (2023), "Gaia Data Release 3: summary of the content and survey properties", *Astronomy & Astrophysics* 674, A1, [doi:10.1051/0004-6361/202243940](https://doi.org/10.1051/0004-6361/202243940).
152. <a id="ref-mucciarelli2020"></a>A. Mucciarelli and M. Bellazzini (2020), "Gaia DR2 colour-temperature relations based on infrared flux method results", *Research Notes of the AAS*, [arXiv:2004.06140](https://arxiv.org/abs/2004.06140).
153. <a id="ref-astrocore-gaia-teff_from_bprp"></a>Code: [`astrocore/gaia.py, teff_from_bprp`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gaia.py#L301-L309).
154. <a id="ref-astrocore-photocolour-expected_ratios"></a>Code: [`astrocore/photocolour.py, expected_ratios`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/photocolour.py#L34) and [`gains_from`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/photocolour.py#L147).
155. <a id="ref-astrocore-photocolour-_gains_at_white"></a>Code: [`astrocore/photocolour.py, _gains_at_white`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/photocolour.py#L114). Tests: [`astrocore/tests/test_photometric_finish.py, test_the_balance_does_not_depend_on_the_fields_stars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py#L152) and [`test_the_balance_is_not_guessed_beyond_the_stars_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py#L160).
156. <a id="ref-astrocore-filtercolour"></a>Code: [`astrocore/filtercolour.py, adjustment`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/filtercolour.py#L71) and [`agrees`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/filtercolour.py#L139); used by [`astrocore/photocolour.py, calibrate`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/astrocore/photocolour.py#L217). Tests: [`astrocore/tests/test_filter_colour.py, test_the_finish_uses_the_filter_when_the_stars_agree`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L188) and [`test_what_is_not_adjusted_says_why`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L104).
157. <a id="ref-astrocore-finish-star_balance_ex"></a>Code: [`astrocore/finish.py, star_balance_ex`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L821).
158. <a id="ref-astrocore-finish-choose_balance"></a>Code: [`astrocore/finish.py, choose_balance`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L730).
159. <a id="ref-deepskyproc-synthetic_check-20"></a>Test: [`deepskyproc/tests/synthetic_check.py, star colours against the truth`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L613-L615).
160. <a id="ref-deepskyproc-synthetic_check-21"></a>Test: [`deepskyproc/tests/synthetic_check.py, an unusual field takes the equipment's balance`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L832-L834).
161. <a id="ref-astrocore-test_photometric_finish-test_gains_undo_the_cast"></a>Tests: [`astrocore/tests/test_photometric_finish.py, test_gains_undo_the_cast`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py#L80) and [`test_teff_and_expected_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py#L129).
162. <a id="ref-astrocore-curves"></a>Code: [`astrocore/curves.py, filter_curve`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L121) and [`camera_response`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/astrocore/curves.py#L161); the readings, [`dev/read_filter_charts.py`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/dev/read_filter_charts.py). Tests: [`astrocore/tests/test_curves.py, test_a_chart_passes_the_nebula_lines_and_blocks_the_lamps`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L20) (over 85 percent at the nebula lines, under 12 percent at the lamps') and [`test_a_worked_out_band_passes_as_much_as_the_makers_chart`](https://github.com/mayersjd/AstroProc/blob/7c5a4dfeee384bed851600ca02f910b6c6cde7f4/_tools/astrocore/tests/test_curves.py#L48) (within 15 percent).
163. <a id="ref-ngsl"></a>S. R. Heap and D. Lindler (2010), *STIS Next Generation Spectral Library*, version 2, Mikulski Archive for Space Telescopes, [archive.stsci.edu/prepds/stisngsl](https://archive.stsci.edu/prepds/stisngsl/).
164. <a id="ref-astrocore-test_filter_colour"></a>Tests: [`astrocore/tests/test_filter_colour.py, test_star_colours_through_a_filter_come_closer_to_those_without`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L64), [`test_the_balance_before_the_matrix_beats_the_one_after_it`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L73) and [`test_a_filter_that_was_not_there_changes_nothing`](https://github.com/mayersjd/AstroProc/blob/add4046025b0d753d6f7988d0ec2255e343c64fc/_tools/astrocore/tests/test_filter_colour.py#L87).
165. <a id="ref-siril-spcc"></a>Siril documentation, *Spectrophotometric Color Calibration*, [siril.readthedocs.io/en/stable/processing/color-calibration/spcc.html](https://siril.readthedocs.io/en/stable/processing/color-calibration/spcc.html).
166. <a id="ref-gaia-licence"></a>ESA, *Gaia Data License*, [cosmos.esa.int/web/gaia-users/license](https://www.cosmos.esa.int/web/gaia-users/license).
167. <a id="ref-astrocore-finish-denoise_builtin"></a>Code: [`astrocore/finish.py, denoise_builtin`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1154), [`_shrink_brightness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1023), [`_blotchiness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L962), [`_star_ease`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L980) and [`_keep_by_neighbours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L950). Tests: [`astrocore/tests/test_finish_clean.py, test_a_lone_pixel_goes_and_a_star_stays`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L233), [`test_faint_stars_outlive_the_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L213), [`test_the_blotchiness_table`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L322) and [`test_no_specks_in_a_nebula_either`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L341).
168. <a id="ref-starck2006"></a>J.-L. Starck and F. Murtagh (2006), *Astronomical Image and Data Analysis*, 2nd edition, Springer, [doi:10.1007/978-3-540-33025-7](https://doi.org/10.1007/978-3-540-33025-7): the à trous wavelet transform and noise filtering.
169. <a id="ref-astrocore-finish-_fill_pits"></a>Code: [`astrocore/finish.py, _fill_pits`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L925). Test: [`astrocore/tests/test_finish_clean.py, test_out_of_focus_stars_keep_their_middles`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L489).
170. <a id="ref-deepskyproc-synthetic_check-22"></a>Test: [`deepskyproc/tests/synthetic_check.py, the sky cleaned`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L640-L644).
171. <a id="ref-astrocore-finish-_unrest"></a>Code: [`astrocore/finish.py, _unrest`](https://github.com/mayersjd/AstroProc/blob/cfc7a67c81046810e7a5ff8073a54855781c5709/_tools/astrocore/astrocore/finish.py#L929). Tests: [`astrocore/tests/test_finish_clean.py, test_noise_reduction_makes_no_part_of_the_picture_worse`](https://github.com/mayersjd/AstroProc/blob/cfc7a67c81046810e7a5ff8073a54855781c5709/_tools/astrocore/tests/test_finish_clean.py#L608), [`test_specks_in_a_bright_nebula_are_still_filled`](https://github.com/mayersjd/AstroProc/blob/cfc7a67c81046810e7a5ff8073a54855781c5709/_tools/astrocore/tests/test_finish_clean.py#L622) and [`test_a_leftover_hot_pixel_in_the_dark_sky_goes`](https://github.com/mayersjd/AstroProc/blob/cfc7a67c81046810e7a5ff8073a54855781c5709/_tools/astrocore/tests/test_finish_clean.py#L634).
172. <a id="ref-astrocore-finish-_noise_map"></a>Code: [`astrocore/finish.py, _noise_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L888). Tests: [`astrocore/tests/test_finish_clean.py, test_noisier_edges_and_a_quiet_middle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L512) and [`test_the_noise_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L538).
173. <a id="ref-starck1995"></a>J.-L. Starck, F. Murtagh and A. Bijaoui (1995), "Multiresolution and astronomical image processing", *Astronomical Data Analysis Software and Systems IV*, ASP Conference Series 77, 279-288, [articles.adsabs.harvard.edu/pdf/1995ASPC...77..279S](https://articles.adsabs.harvard.edu/pdf/1995ASPC...77..279S).
174. <a id="ref-astrocore-finish-_clear_stars"></a>Code: [`astrocore/finish.py, _ClearStars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L991) and [`_shrink_brightness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1023). Test: [`astrocore/tests/test_finish_clean.py, test_no_dark_dots_beside_bright_stars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L429).
175. <a id="ref-cai2001"></a>T. T. Cai and B. W. Silverman (2001), "Incorporating information on neighbouring coefficients into wavelet estimation", *Sankhya, Series B* 63, 127-148, [repository.upenn.edu](https://repository.upenn.edu/handle/20.500.14332/47500).
176. <a id="ref-astrocore-dualband-separate"></a>Code: [`astrocore/dualband.py, separate`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L98) and [`weights`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L82). Test: [`astrocore/tests/test_dualband.py, test_faint_oiii_keeps_its_true_strength_beside_strong_h_alpha`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/tests/test_dualband.py#L71).
177. <a id="ref-astrocore-dualband"></a>Code: [`astrocore/dualband.py, make`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L197) and [`palette_gains`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/astrocore/dualband.py#L117). Test: [`astrocore/tests/test_dualband.py, test_the_finish_writes_both_lines_and_an_hoo_picture`](https://github.com/mayersjd/AstroProc/blob/b47e0084f462c4b6e101a20dd8aa14d10559bd8f/_tools/astrocore/tests/test_dualband.py#L114).
178. <a id="ref-siril-extraction"></a>Siril documentation, *Split Channels*, Extract Ha/OIII, [siril.readthedocs.io/en/latest/processing/extraction.html](https://siril.readthedocs.io/en/latest/processing/extraction.html).
179. <a id="ref-astrocore-skycolour-apply"></a>Code: [`astrocore/skycolour.py, apply`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/skycolour.py#L171).
180. <a id="ref-astrocore-finish-clean_background"></a>Code: [`astrocore/finish.py, clean_background`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1227) and [`_real_small_things`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1208). Tests: [`astrocore/tests/test_finish_clean.py, test_clean_background_smooths_sky_only`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L44), [`test_pure_noise_leaves_no_dots_and_counts_as_sky`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L202), [`test_faint_stars_outlive_the_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L213) and [`test_stars_are_judged_by_the_noise_from_before`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L241).
181. <a id="ref-deepskyproc-synthetic_check-23"></a>Test: [`deepskyproc/tests/synthetic_check.py, the stretched sky neutral`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L646-L648).
182. <a id="ref-lupton2004"></a>R. Lupton, M. R. Blanton, G. Fekete, D. W. Hogg, W. O'Mullane, A. Szalay and N. Wherry (2004), "Preparing red-green-blue images from CCD data", *Publications of the Astronomical Society of the Pacific* 116, 133-137, [doi:10.1086/382245](https://doi.org/10.1086/382245).
183. <a id="ref-astrocore-finish-stretch_natural"></a>Code: [`astrocore/finish.py, stretch_natural`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1414).
184. <a id="ref-deepskyproc-synthetic_check-24"></a>Test: [`deepskyproc/tests/synthetic_check.py, the natural stretch`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L637-L640).
185. <a id="ref-ghs-primer"></a>D. Payne and M. Cranfield, *Generalised Hyperbolic Stretch script primer*, [ghsastro.co.uk/doc/scripts/GeneralisedHyperbolicStretch/GeneralisedHyperbolicStretch.html](https://www.ghsastro.co.uk/doc/scripts/GeneralisedHyperbolicStretch/GeneralisedHyperbolicStretch.html).
186. <a id="ref-astrocore-finish-stretch_methods"></a>Code: [`astrocore/finish.py, ghs_base`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1497), [`ghs_curve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1515), [`stretch_ghs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1548) and [`stretch_arcsinh`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1476). Tests: [`astrocore/tests/test_stretch_methods.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_stretch_methods.py).
187. <a id="ref-siril-ghs"></a>D. Payne and M. Cranfield, *Generalized Hyperbolic Stretch (GHS) Transformations*, Siril tutorial, [siril.org/tutorials/ghs](https://siril.org/tutorials/ghs/).
188. <a id="ref-astrocore-finish-hdr_compress"></a>Code: [`astrocore/finish.py, hdr_compress`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/finish.py#L1576).
189. <a id="ref-nightphotons-hdr"></a>Night Photons, *HDR* (a guide), [nightphotons.com/guides/hdr](https://www.nightphotons.com/guides/hdr).
190. <a id="ref-astrocore-finish-hdr_midtones"></a>Code: [`astrocore/finish.py, hdr_midtones`](https://github.com/mayersjd/AstroProc/blob/740d75d04975014dcb1143bae5b6668bae3e9ea0/_tools/astrocore/astrocore/finish.py#L1625). Test: [`astrocore/tests/test_hdr.py`](https://github.com/mayersjd/AstroProc/blob/740d75d04975014dcb1143bae5b6668bae3e9ea0/_tools/astrocore/tests/test_hdr.py).
191. <a id="ref-astrocore-render-mtf"></a>Code: [`astrocore/render.py, mtf`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/render.py#L280-L282).
192. <a id="ref-astrocore-starcolour-recolour_stars"></a>Code: [`astrocore/starcolour.py, recolour_stars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L461) and [`temperature_from_index`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L94).
193. <a id="ref-wyman2013"></a>C. Wyman, P.-P. Sloan and P. Shirley (2013), "Simple analytic approximations to the CIE XYZ color matching functions", *Journal of Computer Graphics Techniques* 2(2), 1-11, [jcgt.org](https://jcgt.org/published/0002/02/01/).
194. <a id="ref-iec61966"></a>International Electrotechnical Commission (1999), IEC 61966-2-1, *Default RGB colour space: sRGB*.
195. <a id="ref-deepskyproc-synthetic_check-25"></a>Test: [`deepskyproc/tests/synthetic_check.py, the star temperatures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L630-L632).
196. <a id="ref-howell1989"></a>S. B. Howell (1989), "Two-dimensional aperture photometry: Signal-to-noise ratio of point-source observations and optimal data-extraction techniques", *Publications of the Astronomical Society of the Pacific* 101, 616, [doi:10.1086/132477](https://doi.org/10.1086/132477).
197. <a id="ref-efron1975"></a>B. Efron and C. Morris (1975), "Data analysis using Stein's estimator and its generalizations", *Journal of the American Statistical Association* 70, 311-319, [doi:10.1080/01621459.1975.10479864](https://doi.org/10.1080/01621459.1975.10479864).
198. <a id="ref-astrocore-starcolour-_true_colours"></a>Code: [`astrocore/starcolour.py, _true_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L244). Tests: [`astrocore/tests/test_finish_clean.py, test_faint_stars_keep_their_real_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L360) and [`test_a_star_too_noisy_to_tell_stays_near_white`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L394).
199. <a id="ref-astrocore-starcolour-measure_stars"></a>Code: [`astrocore/starcolour.py, measure_stars`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L142) and [`_glow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L125); [`astrocore/stars.py, _split_patches`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/stars.py#L116). Tests: [`astrocore/tests/test_finish_clean.py, test_stars_past_three_thousand_get_their_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L277), [`test_a_star_beside_a_brighter_one_gets_its_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L296) and [`test_an_out_of_focus_star_stays_one`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L308).
200. <a id="ref-bertin1996"></a>E. Bertin and S. Arnouts (1996), "SExtractor: Software for source extraction", *Astronomy and Astrophysics Supplement Series* 117, 393-404, [doi:10.1051/aas:1996164](https://doi.org/10.1051/aas:1996164).
201. <a id="ref-astrocore-starcolour-_nebula_knots"></a>Code: [`astrocore/starcolour.py, _nebula_knots`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L373) and [`_spread`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starcolour.py#L355). Test: [`astrocore/tests/test_finish_clean.py, test_round_knots_of_a_nebula_keep_their_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_finish_clean.py#L554).
202. <a id="ref-stetson1987"></a>P. B. Stetson (1987), "DAOPHOT: a computer program for crowded-field stellar photometry", *Publications of the Astronomical Society of the Pacific* 99, 191-222, [doi:10.1086/131977](https://doi.org/10.1086/131977).
203. <a id="ref-astrocore-starcolour-_clipped"></a>Code: [`astrocore/starcolour.py, _clipped`](https://github.com/mayersjd/AstroProc/blob/a89c4864c3dda4c8b744bb1c7a7467150dac013d/_tools/astrocore/astrocore/starcolour.py#L341) and [`_starlike`](https://github.com/mayersjd/AstroProc/blob/a89c4864c3dda4c8b744bb1c7a7467150dac013d/_tools/astrocore/astrocore/starcolour.py#L359). Tests: [`astrocore/tests/test_finish_clean.py, test_a_clipped_star_is_a_star_although_it_is_wide`](https://github.com/mayersjd/AstroProc/blob/a89c4864c3dda4c8b744bb1c7a7467150dac013d/_tools/astrocore/tests/test_finish_clean.py#L351) and [`test_a_star_near_the_edge_gets_its_colour`](https://github.com/mayersjd/AstroProc/blob/a89c4864c3dda4c8b744bb1c7a7467150dac013d/_tools/astrocore/tests/test_finish_clean.py#L370).
204. <a id="ref-code:astrocore/starlayers.py:stars_only"></a>Code: [`astrocore/starlayers.py, stars_only`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starlayers.py#L156).
205. <a id="ref-test:astrocore/tests/test_starlayers.py:test_classic_removes_stars_and_screens_back"></a>Test: [`astrocore/tests/test_starlayers.py, test_classic_removes_stars_and_screens_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_starlayers.py#L61).
206. <a id="ref-code:astrocore/starlayers.py:make"></a>Code: [`astrocore/starlayers.py, make`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/starlayers.py#L167).
207. <a id="ref-test:astrocore/tests/test_starlayers.py:test_missing_or_failing_starnet_falls_back"></a>Test: [`astrocore/tests/test_starlayers.py, test_missing_or_failing_starnet_falls_back`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_starlayers.py#L113).
208. <a id="ref-astrocore-starcolour-reduce_stars"></a>Code: [`astrocore/starcolour.py, reduce_stars`](https://github.com/mayersjd/AstroProc/blob/95de86116d23cf57b9b7589c5b7cc1aed486e51c/_tools/astrocore/astrocore/starcolour.py#L562). Tests: [`astrocore/tests/test_finish_options.py, test_the_larger_the_star_reductions_number_the_smaller_the_stars`](https://github.com/mayersjd/AstroProc/blob/95de86116d23cf57b9b7589c5b7cc1aed486e51c/_tools/astrocore/tests/test_finish_options.py#L88).
209. <a id="ref-astrocore-starlayers-without_stars"></a>Code: [`astrocore/starlayers.py, without_stars`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/astrocore/starlayers.py#L189). Tests: [`astrocore/tests/test_apart.py, test_the_stars_are_taken_out_of_the_linear_picture`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_apart.py#L46) and [`test_starnet_gets_a_stretched_picture_and_its_answer_is_linear_again`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_apart.py#L104).
210. <a id="ref-astrocore-looks-apart"></a>Code: [`astrocore/looks.py, _apart`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/astrocore/looks.py#L79). Tests: [`astrocore/tests/test_apart.py, test_with_the_same_settings_for_both_the_picture_is_the_one_of_a_single_stretch`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_apart.py#L59), [`test_the_stars_get_smaller_and_the_nebula_stays`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_apart.py#L66) and [`test_the_stars_have_a_brightness_and_a_colour_of_their_own`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_apart.py#L77).
211. <a id="ref-astrocore-keep-apart"></a>Test: [`astrocore/tests/test_keep.py, test_the_stars_apart_are_the_same_on_the_smaller_copy`](https://github.com/mayersjd/AstroProc/blob/058bc71b59476f5bf2e21f6ab2daf4db1d9420cd/_tools/astrocore/tests/test_keep.py#L106).
212. <a id="ref-nightphotons-starless"></a>C. Hagen (2022), *Independent Starless Processing*, a guide on Night Photons, [nightphotons.com/guides/star-addition](https://www.nightphotons.com/guides/star-addition/).
213. <a id="ref-siril-synthetic-stars"></a>A. Knagg-Baugh, *Synthetic Stars*, Siril tutorial, [siril.org/tutorials/synthetic-stars](https://siril.org/tutorials/synthetic-stars/).
214. <a id="ref-coldestnights-dynamic"></a>L. Reymond (2020), *Dynamic Narrowband Combinations with PixelMath*, The Coldest Nights, [thecoldestnights.com](https://thecoldestnights.com/2020/06/pixinsight-dynamic-narrowband-combinations-with-pixelmath/).
215. <a id="ref-astrocore-palettes"></a>Code: [`astrocore/palettes.py, mixed`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/astrocore/palettes.py#L46) and [`mixed_stars`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/astrocore/palettes.py#L53). Tests: [`astrocore/tests/test_palettes.py, test_each_palette_puts_the_lines_where_its_name_says`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L36), [`test_the_dynamic_mix_goes_by_how_bright_the_lines_are`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L54), [`test_a_finish_gives_the_stated_colours`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L111) and [`test_the_stars_keep_their_colour_whatever_the_palette`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L140).
216. <a id="ref-astrocore-palettes-kept"></a>Code: [`astrocore/keep.py, remixed`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/astrocore/keep.py#L124). Tests: [`astrocore/tests/test_palettes.py, test_the_smaller_copy_draws_what_a_new_finish_makes`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L130) and [`test_the_smaller_copy_knows_the_new_noise`](https://github.com/mayersjd/AstroProc/blob/ad611f091203a359e74ed1053fd5cb5398b402b4/_tools/astrocore/tests/test_palettes.py#L153).
217. <a id="ref-astrocore-dither"></a>Code: [`astrocore/dither.py`](https://github.com/mayersjd/AstroProc/blob/d4ab0373b7c2875ac40d51000127a58e4c2981c6/_tools/astrocore/astrocore/dither.py).
218. <a id="ref-roberts1962"></a>L. G. Roberts (1962), "Picture coding using pseudo-random noise", *IRE Transactions on Information Theory* 8(2), 145-154, [doi:10.1109/TIT.1962.1057702](https://doi.org/10.1109/TIT.1962.1057702).
219. <a id="ref-astrocore-test_dither"></a>Test: [`astrocore/tests/test_dither.py`](https://github.com/mayersjd/AstroProc/blob/d4ab0373b7c2875ac40d51000127a58e4c2981c6/_tools/astrocore/tests/test_dither.py).
220. <a id="ref-astrocore-keep"></a>Code: [`astrocore/keep.py`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/astrocore/keep.py) and [`astrocore/looks.py, draw`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/astrocore/looks.py#L20). Tests: [`astrocore/tests/test_keep.py, test_the_same_settings_give_the_finished_picture`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/tests/test_keep.py#L63) and [`test_other_settings_give_the_picture_that_a_new_finish_makes`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/tests/test_keep.py#L73).
221. <a id="ref-astrocore-refinish"></a>Code: [`astrocore/refinish.py, Earlier`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/astrocore/astrocore/refinish.py#L49). Tests: [`deepskyproc/tests/test_refinish.py, test_with_nothing_changed_the_pictures_are_the_same`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/deepskyproc/tests/test_refinish.py#L62) and [`test_changes_come_on_top_and_one_picture_can_be_made_alone`](https://github.com/mayersjd/AstroProc/blob/7c5f6b4bf87bf457d18516c9cbd485842094dc61/_tools/deepskyproc/tests/test_refinish.py#L76).
222. <a id="ref-deepskyproc-linear"></a>Code: [`astrocore/finish.py, _write_prepared`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/astrocore/astrocore/finish.py#L2087). Tests: [`deepskyproc/tests/test_linear.py, test_the_prepared_picture_has_the_gradient_removed_and_the_stack_s_own_noise`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L44) and [`deepskyproc/tests/test_linear.py, test_with_no_noise_reduction_the_two_differ_only_in_the_middles_of_overexposed_stars`](https://github.com/mayersjd/AstroProc/blob/610587ec8fdfe8246a222fe733ce4989e3594a05/_tools/deepskyproc/tests/test_linear.py#L56).
223. <a id="ref-astrocore-chart-draw_chart"></a>Code: [`astrocore/chart.py, draw_chart`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/chart.py#L187) and [`wcs_header`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/chart.py#L243). Test: [`astrocore/tests/test_photometric_finish.py, test_chart_and_wcs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_photometric_finish.py#L102).
224. <a id="ref-astrocore-fieldobjects"></a>Code: [`astrocore/fieldobjects.py, in_field`](https://github.com/mayersjd/AstroProc/blob/c877cd4fb97da949b48879d59cab827b1756eab6/_tools/astrocore/astrocore/fieldobjects.py#L319) and [`moving`](https://github.com/mayersjd/AstroProc/blob/c877cd4fb97da949b48879d59cab827b1756eab6/_tools/astrocore/astrocore/fieldobjects.py#L238). Tests: [`astrocore/tests/test_fieldobjects.py`](https://github.com/mayersjd/AstroProc/blob/c877cd4fb97da949b48879d59cab827b1756eab6/_tools/astrocore/tests/test_fieldobjects.py).
225. <a id="ref-iau-csn"></a>IAU Working Group on Star Names, "IAU Catalog of Star Names", [pas.rochester.edu](https://www.pas.rochester.edu/~emamajek/WGSN/IAU-CSN.txt): version of 4 April 2022.
226. <a id="ref-sharpless1959"></a>S. Sharpless (1959), "A Catalogue of H II Regions", *The Astrophysical Journal Supplement Series* 4, 257-279, [doi:10.1086/190049](https://doi.org/10.1086/190049).
227. <a id="ref-barnard1927"></a>E. E. Barnard (1927), *A Photographic Atlas of Selected Regions of the Milky Way*, Carnegie Institution of Washington.
228. <a id="ref-lynds1962"></a>B. T. Lynds (1962), "Catalogue of Dark Nebulae", *The Astrophysical Journal Supplement Series* 7, 1-52, [doi:10.1086/190072](https://doi.org/10.1086/190072).
229. <a id="ref-acker1992"></a>A. Acker, J. Marcout, F. Ochsenbein et al. (1992), *The Strasbourg-ESO Catalogue of Galactic Planetary Nebulae*, European Southern Observatory.
230. <a id="ref-jpl-sb-ident"></a>NASA/JPL, "Small-Body Identification API", [ssd-api.jpl.nasa.gov](https://ssd-api.jpl.nasa.gov/doc/sb_ident.html).
231. <a id="ref-astrocore-chart-add_sky"></a>Code: [`astrocore/chart.py, add_sky`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/astrocore/astrocore/chart.py#L257), [`astrocore/render.py, add_fits_keywords`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/astrocore/astrocore/render.py#L127) and [`astrocore/xisf.py, add_keywords`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/astrocore/astrocore/xisf.py#L357); [`deepskyproc/gearcheck.py, _keep_sky`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/deepskyproc/deepskyproc/gearcheck.py#L199) and [`deepskyproc/integrate.py, _reference_sky`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/deepskyproc/deepskyproc/integrate.py#L518). Tests: [`astrocore/tests/test_sky_keywords.py`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/astrocore/tests/test_sky_keywords.py) and [`dev/tests/test_synthetic_night_deepsky.py, test_the_stack_is_placed_on_the_sky`](https://github.com/mayersjd/AstroProc/blob/d16a44491189916adc0cce2fb2570f45bae8e003/_tools/dev/tests/test_synthetic_night_deepsky.py#L148).
232. <a id="ref-astrocore-skyfit"></a>Code: [`astrocore/skyfit.py, follow_lens`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/astrocore/skyfit.py#L56) and [`refine`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/astrocore/skyfit.py#L26). Tests: [`astrocore/tests/test_skyfit.py`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/tests/test_skyfit.py).
233. <a id="ref-astrocore-platesolve-sip_keys"></a>Code: [`astrocore/platesolve.py, sip_keys`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/astrocore/astrocore/platesolve.py#L179); [`astrocore/chart.py, wcs_header`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/astrocore/astrocore/chart.py#L323). Tests: [`astrocore/tests/test_skyfit.py`](https://github.com/mayersjd/AstroProc/blob/9b5d4fdfcd459ca2984462673ec88d4e0f21f5df/_tools/astrocore/tests/test_skyfit.py).
234. <a id="ref-astrocore-diagnose"></a>Code: [`astrocore/diagnose.py, diagnose`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L372), [`regions`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L148), [`black_point`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L115), [`gradient`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L182), [`banding`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L278), [`colour_cast`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L229) and [`stars`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L318). Tests: [`astrocore/tests/test_diagnose.py`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/tests/test_diagnose.py).
235. <a id="ref-moffat1969"></a>A. F. J. Moffat (1969), "A theoretical investigation of focal stellar images in the photographic emulsion and application to photographic photometry", *Astronomy and Astrophysics* 3, 455-461.
236. <a id="ref-astrocore-health-night_findings"></a>Code: [`astrocore/health.py, night_findings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L229) and [`drift_findings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L472). Tests: [`astrocore/tests/test_health.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_health.py).
237. <a id="ref-deepskyproc-synthetic_check-26"></a>Test: [`deepskyproc/tests/synthetic_check.py, the drift found`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L449-L450).
238. <a id="ref-andrews1993"></a>D. W. K. Andrews (1993), "Tests for parameter instability and structural change with unknown change point", *Econometrica* 61(4), 821-856, [doi:10.2307/2951764](https://doi.org/10.2307/2951764).
239. <a id="ref-fisher1921"></a>R. A. Fisher (1921), "On the "probable error" of a coefficient of correlation deduced from a small sample", *Metron* 1, 3-32, [hdl.handle.net/2440/15169](https://hdl.handle.net/2440/15169).
240. <a id="ref-astrocore-focus-step"></a>Code: [`astrocore/focus.py, step`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/focus.py#L78), [`_trend`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/focus.py#L65) and [`analyse`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/focus.py#L199); [`astrocore/health.py, _night_trends`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/health.py#L641). Tests: [`astrocore/tests/test_focus.py, test_a_jump_is_not_a_drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_focus.py#L75), [`test_a_drift_with_a_jump_keeps_its_rate`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_focus.py#L85), [`test_scatter_in_a_short_group_is_neither_a_jump_nor_a_drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_focus.py#L110), [`test_a_clear_change_shows_in_a_short_group`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_focus.py#L119) and [`test_health_marks_the_haze`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_focus.py#L141).
241. <a id="ref-kasten1989"></a>F. Kasten and A. T. Young (1989), "Revised optical air mass tables and approximation formula", *Applied Optics* 28(22), 4735-4738, [doi:10.1364/AO.28.004735](https://doi.org/10.1364/AO.28.004735).
242. <a id="ref-neilsen2019"></a>E. H. Neilsen, J. T. Annis, H. T. Diehl et al. (2019), "Dark Energy Survey's Observation Strategy, Tactics, and Exposure Scheduler", [arXiv:1912.06254](https://arxiv.org/abs/1912.06254): appendix C, equation 29.
243. <a id="ref-schaefer2013"></a>B. E. Schaefer (2013), "The Thousand Star Magnitudes in the Catalogues of Ptolemy, Al Sufi, and Tycho Are All Corrected for Atmospheric Extinction", [arXiv:1303.1833](https://arxiv.org/abs/1303.1833): section 2: 0.23 magnitudes for each air mass on the best nights near sea level, about 0.4 on average ones.
244. <a id="ref-astrocore-health-height"></a>Code: [`astrocore/health.py, _height`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/astrocore/health.py#L452) and [`_Night`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/astrocore/health.py#L212). Tests: [`astrocore/tests/test_targetheight.py`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/tests/test_targetheight.py).
245. <a id="ref-astrocore-advisor-sub_length"></a>Code: [`astrocore/advisor.py, sub_length`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L261). Tests: [`astrocore/tests/test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py).
246. <a id="ref-howell2006-ch4"></a>S. B. Howell (2006), *Handbook of CCD Astronomy*, 2nd edition, Cambridge University Press: chapter 4, the CCD equation.
247. <a id="ref-astrocore-advisor-sampling"></a>Code: [`astrocore/advisor.py, sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L143).
248. <a id="ref-shannon1949"></a>C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
249. <a id="ref-astrocore-advisor-soft"></a>Code: [`astrocore/advisor.py, sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L143) and [`_soft_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L181). Tests: [`astrocore/tests/test_advisor.py, test_soft_stars_are_not_a_sampling_problem`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L38) and [`test_night_report_names_the_focus`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L55).
250. <a id="ref-deepskyproc-synthetic_check-27"></a>Test: [`deepskyproc/tests/synthetic_check.py, the sub-length advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/deepskyproc/tests/synthetic_check.py#L457-L458).
251. <a id="ref-astrocore-targetheight"></a>Code: [`astrocore/targetheight.py, Track`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/astrocore/targetheight.py#L52) and [`astrocore/advisor.py, height_item`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/astrocore/advisor.py#L500). Test: [`test_heights_agree_with_astropy`](https://github.com/mayersjd/AstroProc/blob/860a25245b9c3a491a7fce8a178a0a7d44042d8c/_tools/astrocore/tests/test_targetheight.py#L51).
252. <a id="ref-astropy2022"></a>Astropy Collaboration (2022), "The Astropy Project: Sustaining and Growing a Community-oriented Open-source Project and the Latest Major Release (v5.0) of the Core Package", *The Astrophysical Journal* 935(2), [doi:10.3847/1538-4357/ac7c74](https://doi.org/10.3847/1538-4357/ac7c74).
253. <a id="ref-astrocore-flatness-measure"></a>Code: [`astrocore/flatness.py, measure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatness.py#L152), [`fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatness.py#L62) and [`_patterns`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatness.py#L87). Tests: [`astrocore/tests/test_flatness.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatness.py).
254. <a id="ref-astrocore-flatness-corners"></a>Code: [`astrocore/flatness.py, heat_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatness.py#L180) and [`corners`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/flatness.py#L241). Test: [`astrocore/tests/test_flatness.py, test_report_writes_pictures_and_json`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_flatness.py#L66).
255. <a id="ref-astrocore-history-drift"></a>Code: [`astrocore/history.py, drift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/history.py#L311). Tests: [`astrocore/tests/test_history.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_history.py).
