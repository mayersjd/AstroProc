# How planetary processing works

This page explains the methods behind [planetary processing](README.md): what each step does, why,
where the method comes from, and which test checks it. It is for readers who want to know how far to
trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings).

## Lucky imaging

The air above a telescope bends light a little differently from one moment to the next, so a planet
blurs and shimmers. In very short exposures the air is frozen, and now and then it is calm enough
that a frame comes out nearly as sharp as the telescope allows [[1](#ref-fried1978)]. Lucky imaging films many short
frames, keeps the sharpest, and averages them: averaging lowers the noise that each short frame
carries [[2](#ref-berry2005)]. Different parts of the disc are sharp at different moments [[1](#ref-fried1978)], which is why the
sharpest frames are chosen for small areas of the disc separately (alignment points, below).

**Why.** A long exposure through the air is blurred to the seeing, far coarser than a telescope can
resolve, and no later processing brings back the detail that blur removed [[3](#ref-fried1966)]. Lucky imaging gets past
the air with only a fast camera: on a 2.5 m telescope it reached near the diffraction limit in good seeing
[[4](#ref-law2006)]. The alternative, adaptive optics, corrects the air as it changes, but needs a wavefront sensor
and a deformable mirror [[4](#ref-law2006)].

## From frames to a stack

### Calibration

Each frame has a master dark of the same camera, frame size, gain and exposure (within 15 %, `calibration.max_exposure_mismatch`) subtracted, or a
master bias when no dark matches [[5](#ref-planetproc-config-5)]. Hot pixels are found in the dark, or, without one, in the median
of the capture's own frames, and replaced [[6](#ref-astrocore-disctool-hot)]. A flat of the same camera, frame size and session,
less its dark or bias, divides each frame of a raw capture [[5](#ref-planetproc-config-5)]. A planet usually moves enough on the
sensor that dust shadows average out, so a flat matters most with good tracking and at long focal
ratios.

A dark, bias or flat that can't be read is left out with a message, and the capture is processed without it [[7](#ref-planetproc-unreadable_dark)].

**Why.** Dark current and the camera's bias add a signal of their own, and dust and vignetting dim parts
of the frame; dark frames and flats measure both so they can be taken out [[5](#ref-planetproc-config-5)]. A hot pixel is replaced,
not just subtracted, because its dark signal also carries more noise, which subtraction leaves behind
[[2](#ref-berry2005)]. Skipping calibration is the common alternative for planets. It works better there than for deep sky,
because the planet moves on the sensor and fixed defects spread out in the stack.

### Finding and grading the planet

The planet is found in every frame: its centre, size, signal-to-noise ratio and whether it is
saturated. A square around it is cut out, keeping the camera's colour pattern [[8](#ref-planetproc-detect)]. Frames whose size,
brightness or shape is far from the rest (dropped or broken frames, cloud) are rejected [[9](#ref-astrocore-stack-3)]. Each
remaining frame is graded by its **gradient energy**: how strongly the brightness changes from pixel to
pixel, after slight smoothing, which is higher for a sharper frame [[10](#ref-astrocore-imgutil-gradient_energy)].

**Why.** The stack is only as sharp as the frames kept, so frames have to be ranked without knowing the
true picture. Gradient energy is one of the standard focus measures [[11](#ref-pertuz2013)]. It needs no model of the
blur, and the test shows that it follows the blur and not the brightness [[12](#ref-astrocore-test_lucky-test_stacking_a_closeup)]. Two common
alternatives are the energy of the Laplacian and the power at high spatial frequencies [[11](#ref-pertuz2013)]. Both
weight the finest scales more, where a short exposure is mostly noise: the Laplacian's energy grows as
the fourth power of the frequency, the gradient's as the square.

### The rotation limit

A planet turns while you film it, and its details move across the disc. Near the centre of a disc
`d` pixels across, a planet with rotation period `P` moves its details by `π·d·t / P` pixels in time
`t`. Only frames from a stretch of time short enough that this stays under `stack.max_rotation_smear_px`
(0.8 px) are stacked; when the capture is longer, the stretch with the most good frames is used [[13](#ref-planetproc-stack-_rotation_window)].
The period is `planets.<name>.rotation_period_h`. Jupiter's is System II, 9 h 55 m 40.632 s, the period of
its mid-latitude clouds and the Great Red Spot, the details a stack shows [[14](#ref-pds-longitude)]; Saturn's is 10 h 33 m 38 s,
its interior's period found from waves in its rings [[15](#ref-mankovich2019)], between its cloud bands' 10 h 14 m and
10 h 39 m [[14](#ref-pds-longitude)].

**Why.** Frames from a stretch too long would blur the planet's own detail, however sharp each frame is.
The alternative is to derotate, which lets a capture run longer; WinJUPOS does it for stacks and frames
[[16](#ref-winjupos)], and planetproc does it for stacks ([Derotation](#derotation)). The limit, 0.8 px, is a
judgement: a smear below a pixel is finer than the sampling. No test shows that this value is best.

### Alignment

Each frame is aligned to a reference made from the best frames, by cross-correlation refined to a
fraction of a pixel with the upsampled discrete Fourier transform of Guizar-Sicairos, Thurman and
Fienup [[17](#ref-astrocore-align)]. The test shifts a synthetic disc by known amounts and requires the shift to be found within
0.08 px [[18](#ref-astrocore-test_lucky-test_registration_is_sub_pixel)].

For a disc of 60 px or more, the disc is also split into a grid of **alignment points**. Each point is
aligned on its own and smoothly warped into place, and each point keeps its own sharpest frames [[19](#ref-astrocore-stack-local_align_min_px)].

**Which scales count.** The blur leaves nothing of the planet at a frame's finest scales, only noise. So
each scale counts in the shifts by how far the planet stands above the noise there. The best frames, lined up on each other, tell
the two apart: what differs between them is noise, what they share is the planet. The weight is the planet's
share of the power at that scale, S / (S + N), and both the frame and the reference are filtered by it [[20](#ref-astrocore-align-signal_weight)].

**Why.** The reference is made of noisy frames too. Where every scale counts, a frame is moved a little to where
its noise looks like the reference's noise. That happens the same way in every frame, so that noise doesn't average
out, and the frames can follow the sensor's fixed pattern instead of the planet. Filtering by signal and noise before correlating is
the standard answer for finding a delay in noise [[21](#ref-knapp1976)]. In the test, two captures of a soft, noisy planet differ by at
least 10 % less when stacked this way, and by as much as their noise images say. A fixed blur is simpler, but it would have
to be chosen for each capture: a sharp one needs its fine detail to line up well.

**Why the upsampled DFT.** Cross-correlation uses every pixel of the disc, so noise in single pixels
moves it little. The upsampled DFT gives the same sub-pixel precision as cross-correlating a fully
zero-padded transform, with far less memory and time; it was compared with that method and with
non-linear optimisation [[13](#ref-planetproc-stack-_rotation_window)]. A centroid, the simplest alternative, follows the disc's brightness, which
the seeing changes from frame to frame, more than its detail.

**Why alignment points.** The air shifts and blurs one part of the field differently from another a few
arcseconds away; the angle over which it acts alike is the isoplanatic angle [[22](#ref-fried1982)]. A planet's disc
can be larger, so one shift for the whole frame leaves parts of it misaligned. On a warped test frame,
alignment points beat aligning the frame as one [[12](#ref-astrocore-test_lucky-test_stacking_a_closeup)]. Below 60 px each point would hold too few
pixels to align on its own, so a small disc is aligned as a whole [[18](#ref-astrocore-test_lucky-test_registration_is_sub_pixel)].

**Between the points.** A frame's shift at a pixel is the mean of the points' shifts, each weighted by a
Gaussian around its point, half the points' box wide (its standard deviation) [[23](#ref-astrocore-lucky-point_maps)].

**Why.** The weights fall off smoothly, so no seam shows where one point's area meets the next. A Gaussian is
a factor for the column times a factor for the row, and the points lie on a grid, so the sum over all points is
two small matrix products. Keeping a map of weights for each point instead gives the same picture, but for the
1,100 points of a Sun 1,900 px across the maps would fill 21 GB [[23](#ref-astrocore-lucky-point_maps)].

**Measuring in several processes.** Measuring every frame's shift, and its shift and sharpness at every
alignment point, is the slowest part of the stack: tens of thousands of small cross-correlations. The
frames don't depend on each other, so a capture of 200 frames or more shares them out to several
worker processes, set by `stack.measure_workers`. On `auto` that is as many as the processor and the free
memory allow, leaving some of both. Each worker reads its frames from the capture's extracted frames on
disk, so the frames aren't copied into every worker, and runs its maths libraries on one thread, because the workers
already share the cores. The result is the same, to the bit, as measuring in one process. On a 4-core
computer a 1,500-frame capture's stack took 21 s instead of 44 s.

**Reading a compressed video.** A phone's or camera's video has to be decoded frame by frame, and for 4K video
that takes longer than everything done to the planet. It is decoded on up to 8 threads; the frames are the same for any number
[[24](#ref-astrocore-lucky-read_videos)]. A phone or camera held upright records its video sideways, with a note to turn
it. Only the parts around the planet are turned, not every whole frame, and the planet's crops, positions
and grades are the same [[25](#ref-planetproc-upright_video)].

**Several captures at a time.** Finding the planet, adding the frames up and the finish are one process's
work, so a single capture can't keep a processor with many threads busy. A run with several captures works on
several at a time, each in a process of its own, and shares the remaining threads out among them for the
measuring [[26](#ref-astrocore-lucky-sidebyside)].

**Why.** Captures don't depend on each other, so nothing has to wait. Splitting the other steps of one capture
among processes would help a run with a single long video, but its frames would have to be added up in parts
and sent between the processes. How many captures fit is worked out from the size of
their planets, told from a few frames of each [[27](#ref-planetproc-first_look)]. The longest ones start first, so that none is left
to run on its own at the end. A
capture's process that the system stops, most likely for its memory, takes no other capture with it: those
without a result are processed again one at a time [[26](#ref-astrocore-lucky-sidebyside)].

### How many frames are kept

Each alignment point keeps a share of the frames, `stack.keep_fraction`. Left on `auto`, the share
follows the frame count, from 25 % to 50 %, and is raised towards 50 % when the seeing was even through the
capture. The evenness is the frames' 90th-percentile grade over their 10th. At 1.12 or less the share is
50 %; at 1.16 or more it is left as it was; in between it goes over in a straight line [[28](#ref-astrocore-stack-4)]. The test checks the rule on grades with a known spread [[29](#ref-planetproc-test_noise-test_the_share_of_frames_kept)].

**Why.** Keeping more frames lowers the noise; keeping fewer keeps only the sharpest. Lucky imaging trades
one against the other by its selection [[4](#ref-law2006)]. The common alternative is a fixed share for every capture,
which the setting also takes as a number. The automatic values, 25 % to 50 % by the frame count, are a
judgement: no test in the repository yet shows that they are the best shares [[30](#ref-issue170)].

### The noise image

The frames are stacked twice more, in two halves. The two half-stacks hold the same planet but
independent noise, so their difference measures the stack's noise at every scale and place; it is
saved as `noise_linear.tif` [[31](#ref-astrocore-stack-5)]. The sensor's fixed pattern, which both halves share, is measured
from the sky around the planet and added [[32](#ref-planetproc-test_noise-test_the_fixed_pattern_is_in_the_noise_image)].

With alignment points, each frame's shift at a point is measured on that point's own noisy patch, so
noise that happens to look like the reference can be moved into line with it, the same way in both
halves. The half-stacks' difference then misses it. This is the bias known in cryo-electron
microscopy as "Einstein from noise" [[33](#ref-henderson2013)]. The weights above keep it small. As a second guard, the same frames
are also stacked aligned as a whole, where a shift rests on far more pixels, and the noise image is raised, scale by scale, to at least that
stack's half-difference [[34](#ref-planetproc-test_noise-test_the_noise_floor_raises_only_what_falls_short)].

`stack.split_alignment` (off by default) goes further on raw colour frames: no frame's own noise takes part in its shift at all. Each
2×2 block of the colour pattern is split in two like a chessboard. Each half is stacked with
shifts measured on the other half, so no frame's noise aligns itself [[35](#ref-astrocore-stack-6)]. The shifts, measured on half
the light, are less precise, which is why it is off by default.

**Why.** The finish needs the noise at every scale and place to know how far it can sharpen. The noise
in the sky around the planet is the common alternative, but it misses the planet's own photon noise,
which grows with brightness and is largest on the disc [[2](#ref-berry2005)]. Two independent halves hold the same signal,
so their difference is noise alone. Electron microscopy measures resolution from two independent
half-sets in the same way [[36](#ref-vanheel2005)]. The split alignment is off by default as a judgement: it halves
the light each shift is measured on.

### Noise without a noise image

A stack from another program (AutoStakkert's or RegiStax's, finished with `post`) comes without the
half-stacks. Its own finest frequencies are a poor stand-in: the alignment's interpolation has already
smoothed the noise there, so the finish would see far less noise than there is and sharpen grain. The
noise is estimated from the sky around the planet instead, which holds the same noise smoothed the same
way. The sky, less its own smooth background, gives the noise's spectrum and how much the colours'
noise moves together; the finest differences on the disc against the same on the sky give how much
more noise the disc holds, and between the sky's brightness and the disc's the variance grows with the
brightness, as photon noise does. White noise shaped and scaled that way stands in for the noise image
[[37](#ref-planetproc-stacknoise)]. It is made the same way each time and is only measured from, never saved. A crop
with too little sky falls back to the stack's own floor [[38](#ref-planetproc-test_stacknoise-test_a_tight_crop_falls_back_to_the_stack)].

**Why.** On simulated captures stacked here, the estimate's noise spectrum on the disc comes within a
factor of about 1.1 to 1.2 of the half-stacks' difference, against 1.3 to 5 for the stack's own floor,
and the finished pictures come out several times closer to those finished with the real noise image.
It is one possible noise of the stack, not its actual noise, which is why it is never saved as one.

### Drizzle

The stack is at the camera's own resolution. `stack.drizzle` (1.5 or 2) places each pixel of each
frame onto a finer grid instead, the method of Fruchter and Hook [[39](#ref-fruchter2002)]. Its default, `auto`, stays at
the camera's own resolution, because the finish's sharpening, fitted to stacks at that resolution,
brings out mottling at finer scales [[40](#ref-planetproc-config-6)].

**Why.** Drizzle recovers detail that pixels too large would lose, when frames fall at different
sub-pixel positions, as a planet's frames do [[35](#ref-astrocore-stack-6)]. The alternative is to enlarge the stack by
interpolation, which adds pixels but no detail. The default stays at the camera's resolution as a
judgement for now: no test yet shows the reason the code gives [[30](#ref-issue170)].

## The finish

### The reference style

Comparing unsharpened stacks with pictures made from them by hand in AutoStakkert and RegiStax showed
that the hand processing amounts to one linear filter and a black point [[41](#ref-planetproc-post)]. Each spatial frequency
`f`, in cycles per pixel, is multiplied by

    T(f) = (1 + s·(2π·σ·f)²) · exp(−(f·σ / c)²)

where `σ` is the stack's blur, `s` the strength and `c` the cut-off [[41](#ref-planetproc-post)]. Detail a
little larger than the blur is boosted most; larger scales are left alone; anything finer than the blur
lets through is removed. The colour is filtered the same way, a little more strongly [[41](#ref-planetproc-post)]. The test
checks the filter's shape [[42](#ref-planetproc-test_post-test_transfer_is_the_fitted_shape)].

The blur is that of a disc fitted to the planet: one that fades towards its limb and is blurred by a Gaussian, with
its size, fading and blur free [[43](#ref-planetproc-post-disc_blur)]. **Why:** the width of the brightness step at the limb is simpler to measure, but
a planet fades towards its limb by itself, and that counts as blur. In the test, discs blurred by 1 to 8 px all read 3 to 6 px
that way, and the fitted disc gives each one's blur within 15 % or 0.35 px. Where a planet isn't such a disc,
the limb's step is used: Saturn with its rings, Venus, Mercury, a phase angle above 30 degrees, and an overexposed disc,
which doesn't fade [[43](#ref-planetproc-post-disc_blur)]. A disc counts as overexposed here when the fit finds almost no
fading and more than 15 % of the disc is at its brightest value. The fading alone isn't enough: on a disc blurred by more
than a tenth of its size it can't be told from the blur and changes with the noise, while the fitted blur
stays within 10 % in the test [[43](#ref-planetproc-post-disc_blur)].

That number is the sharpening's own unit, not the seeing. A star's image isn't a Gaussian: it is better described by a
Moffat profile, a core with wide, faint wings [[44](#ref-trujillo2001)]. A Gaussian fitted to the limb stretches to cover the
wings, and reads 1.2 to 1.7 times the core's width in the test [[45](#ref-planetproc-post-seeing_sigma)]. The sharpening keeps it, because the
references were fitted with the same measure, so the same factor is on both sides. The seeing itself comes from a second fit, of a disc
blurred by a Moffat profile of exponent 2.5, written as three Gaussians; the test gets the core's width within 20 %
[[45](#ref-planetproc-post-seeing_sigma)]. `report.json` gives both under `post`: `psf_sigma_px` and `seeing_sigma_px`. The exponent is a judgement:
turbulence alone gives 4.765 [[44](#ref-trujillo2001)], and a smaller one has wider wings.

The **reference** stores what its pictures look like, in numbers that don't depend on the capture:
the contrast of fine structure against the belts' own contrast, and the belts' contrast, measured in
fractions of the disc's diameter [[46](#ref-planetproc-look-min_disc)]. Each capture of the reference's planet is then fitted. The
strength with which this stack reaches the reference's look is solved for. The result moves
`post.adapt`, by default half, of the way from the reference's strength towards it, never outside 0.5 to 1.6 times
the reference's [[47](#ref-planetproc-post-adapt_range)]. The test checks that a blurrier stack gets more and a crisp one less, within
those bounds [[48](#ref-planetproc-test_reference-test_per_capture_fit_moves_towards_the_references_look)]. A disc under 36 px is too small to measure [[46](#ref-planetproc-look-min_disc)].

Four limits keep the sharpening away from artefacts:

- **Noise:** at each frequency, the boost is scaled by how far the disc's signal stands above the noise
  measured from the half-stacks, so a noisy stack is sharpened less [[49](#ref-planetproc-test_post-test_noisy_stack_is_sharpened_less)].
- **Grain:** for the reference's planet, the finished picture's grain is measured directly and held to
  1.25 times the reference's [[50](#ref-planetproc-post-grain_allow)]. An overexposed disc is left out,
  as it is from the fit: its flat top has no fine detail, and the limit would only soften its limb.
  Grain here is contrast finer than 1/80 of the disc's diameter, where a small telescope resolves nothing.
  One step coarser, up to 1/35, the picture holds the planet's own detail. That contrast is held to the reference's only
  where the noise can't be told otherwise: a stack whose noise was estimated from the sky, or a disc under 60 px, too small
  for the grain to be measured. **Why:** a clean stack can show more detail than the reference did, and limiting it
  as grain takes the boost off the finest real detail [[51](#ref-planetproc-post-_held_limits)].
- **Noise that shows:** the half-stacks' noise goes through the same sharpening, and what comes out is held to a
  quarter of the belts' contrast. **Why:** the grain limit can't tell noise from fine detail in the picture itself. In the test a noisy disc is held to it, and a clean one is sharpened as without it [[52](#ref-planetproc-post-noise_shown)].
- **The limb:** outside the planet, the result stays within the values the stack has nearby, so no halo
  forms, and the colour boost fades at the limb [[53](#ref-planetproc-test_post-test_no_halo_outside_the_limb)].
  Just inside the limb, within two noise levels of the edge, it also stays below the stack's brightest
  nearby value, so sharpening's overshoot doesn't leave a bright ring around the disc
  [[54](#ref-planetproc-test_post-test_no_bright_rim_inside_the_limb)]. **Why:** on synthetic captures the band just inside the edge is 32 to 47 % brighter than the disc in the reference
  style without this limit, and 1.5 to 4 % darker with it.

A compressed capture, such as a phone video, gets a quarter of the sharpening, because compression
leaves edges that ring; an overexposed disc gets gentle sharpening [[55](#ref-planetproc-post-lossy_strength)]. On an overexposed
disc the colour channels clip at different radii, which leaves a coloured ring, and where all of them clip
no colour is left. Every pixel with a clipped channel is given the disc's own colour
[[56](#ref-planetproc-post-_clip_ring)], and the result's warnings say the disc is overexposed. The index lists an overexposed
capture after the other captures of its night rather than leaving it out, so a better capture of the same
night comes first and nothing disappears without notice [[57](#ref-planetproc-report-ranked)].

**Why.** A stack keeps the blur the seeing left, and how much to sharpen is a matter of taste that users
judge against pictures from AutoStakkert and RegiStax. A linear filter was chosen because its effect on
the noise is known exactly at every frequency, so the noise limit can be applied, and it adds nothing at
frequencies the stack doesn't hold [[58](#ref-planetproc-faithful)]. The common alternatives are wavelet sharpening by detail
scale, as in RegiStax, and Richardson-Lucy deconvolution [[59](#ref-richardson1972), [60](#ref-lucy1974)]. Both are reviewed by Starck,
Pantin and Murtagh: deconvolution amplifies noise as it goes on and needs a rule for when to stop, and
most recent methods work scale by scale [[61](#ref-starck2002)]. The filter's single strength and cut-off can be fitted
to a reference; a set of wavelet layers or an iteration count is harder to fit.

### The colours' separation and the ADC

Air bends blue light a little more than red, so low in the sky the planet's colours land apart. Both
styles line red and blue up on green, by correlating the channels or, when the two disagree, by the
planet's outline. On each of 180 rays from the disc's middle, the place where each colour's edge falls most steeply is
compared with green's. A shift moves the edges out on one side and in on the other, so it is fitted to the
differences, with rays that stand out counted less. On test planets with belts, moved by up to 4 px, the result
is within 0.4 px at the median and 1.4 px at worst [[62](#ref-astrocore-align-outline_shift)]. The faithful finish also undoes the smear the
dispersion leaves inside each colour band. The separation to expect without an atmospheric dispersion corrector
(ADC) comes from the refractive index of air at the site's pressure [[63](#ref-edlen1966)] and the planet's
altitude at the capture's middle, from the saved site and the built-in ephemeris: each band is raised
by (n - 1) tan z, about 1.1" between a colour camera's blue and red bands at 30 deg altitude
[[64](#ref-planetproc-dispersion)]. When the setup has an ADC, the colours should already line up; a measured
separation of more than a pixel, more than 0.5" and more than a third of the expected one is reported
as a warning, since the ADC may have been off or set for another altitude
[[65](#ref-planetproc-test_dispersion-test_the_finish_reports_an_adc_that_left_the_colours_apart)]. Without an ADC,
the faithful finish takes the smear's length from the altitude and only its direction from the measured
separation [[66](#ref-planetproc-test_dispersion-test_without_an_adc_the_faithful_finish_undoes_the_smear_the_altitude_gives)].
With no site or capture time the finish uses the measured separation.

**Why the outline.** Comparing the edges ray by ray cancels what the colours share, such as the planet's
flattening. Fitting one centre to each colour's outline is simpler, but a circle doesn't fit a flattened disc, and a brightness
centroid follows the colours inside it: on a smooth disc whose brightness changes 15% across, it is more than 2 px off where
the outline is within 0.1 px [[62](#ref-astrocore-align-outline_shift)]. The other choice is to match the belts and spots themselves. They
differ from colour to colour, which can move the best match, so planetproc doesn't rely on them. That is a judgement: no test
here measures it.

**Why the altitude.** The measured separation is a pixel or two off on smooth or noisy discs, such as a phone's,
while the altitude and the refraction of air are known well. The warning's limits are a judgement:
0.5" is about a third of good seeing, and a third of the uncorrected separation leaves room for an
ADC set by eye.

### The faithful finish (experimental)

The faithful finish restores what the data measurably holds, and nothing more [[58](#ref-planetproc-faithful)]:

- **Noise at every scale and place**, from the noise image, decides how far to restore: a Wiener filter
  [[67](#ref-astrocore-restore-wiener_transfer)], weighed by where the noise is, so bright zones keep their detail and dark belts are smoothed
  [[68](#ref-planetproc-test_faithful-test_local_wiener_keeps_detail_where_the_signal_is)].
- **The telescope's resolution limit**: a circular aperture `D` passes no detail finer than `D/λ`
  cycles per radian [[69](#ref-goodman2005-ch6)]. From the setup's aperture and the measured image scale, nothing finer is
  restored, and the restoration goes only as far as the telescope's own response [[70](#ref-astrocore-restore-diffraction_cutoff)].
- **The blur**, measured against how a planet's detail is shared out across scales:
  - Jupiter, Saturn's globe, Uranus and Neptune: from Hubble's OPAL maps [[71](#ref-simon2015), [72](#ref-opal-maps)], each year drawn as
    seen from Earth [[73](#ref-planetproc-faithful-balance)]. The capture's own year is used when there is one within a year [[74](#ref-planetproc-test_faithful-test_the_capture_year_picks_its_hubble_curve)].
  - Saturn: first from its limb, where the rings leave it clear; with the rings nearly edge-on, from
    the OPAL curve [[75](#ref-planetproc-limbfit)].
  - Mars: from its albedo map from Mars Global Surveyor's Thermal Emission Spectrometer [[76](#ref-christensen2001), [77](#ref-planetproc-faithful-2)].
  - Venus and Mercury: nothing can be measured, so nothing is restored [[78](#ref-planetproc-test_faithful-test_venus_is_not_restored_and_mars_uses_its_map)].
- **Each colour on its own**: its own diffraction limit, and the smear the air's dispersion leaves
  inside it [[79](#ref-astrocore-restore-dispersion_smear)].
- **The planet's colour**: its published geometric albedos in the blue, green and red bands [[80](#ref-mallama2017), [81](#ref-mallama2018-bands)],
  read at the middle of a colour camera's channels [[82](#ref-planetproc-faithful-albedo_bands_um)].

The glow the air scatters around the planet is measured in the sky beyond the limb and taken out [[83](#ref-planetproc-test_faithful-test_the_glow_is_measured_and_taken_out)].
The brightness stays linear, with the planet's brightest just below white and no black point [[58](#ref-planetproc-faithful)].

What it doesn't do: noise that both half-stacks share, and so the noise image misses, comes out as
grain. The reference style's grain limit isn't applied here [[58](#ref-planetproc-faithful)].

Why it is experimental: OPAL's years differ by up to about 2x at fine scales, so the blur measured
against them is uncertain by about that much [[73](#ref-planetproc-faithful-balance)]; the albedos are fixed while the planets' belts and
storms change [[80](#ref-mallama2017)]; and no real capture with a known answer has tested it yet [[58](#ref-planetproc-faithful)].

**Why.** The faithful finish asks a different question: what the data can show, rather than what looks
right. Of all linear filters, the Wiener filter gives the least mean square error for a known signal
spectrum and noise spectrum [[58](#ref-planetproc-faithful)], and here both are measured. Non-linear restorations such as
Richardson-Lucy and regularised deconvolution can go further, but they can produce detail where the
noise is stronger than the signal [[61](#ref-starck2002)]. A telescope passes nothing beyond its cut-off, so anything
restored there would be noise; that is why the restoration stops at it [[68](#ref-planetproc-test_faithful-test_local_wiener_keeps_detail_where_the_signal_is)].

### Which detail can be trusted

Every result says how fine a detail in it is reliable, in arcseconds and pixels: in the log, `report.json` (`detail`), the
index and AstroProc's Results tab. `reliable_detail.jpg` shows the finished picture in grey, with amber where the noise is stronger than
the planet's own detail already at that size.

The disc's power at each spatial frequency is compared with the noise image's, from coarse to fine. The figure is the size
(the length of one period) at which the noise becomes as strong as the planet's own detail, or the telescope's resolution limit where
that is coarser [[84](#ref-planetproc-trust)]. It holds for the finished picture: sharpening multiplies detail and noise alike at each
frequency, so it doesn't change which of them wins. A warning is added when the finished picture still shows texture finer than the figure.

The tests blur a disc of known detail, add noise and finish it. Compared with the truth ring by ring of frequency
[[36](#ref-vanheel2005)], the finished picture's correlation is above 0.8 at sizes a third coarser than the figure and below 0.5 at sizes a quarter
finer; where noise and detail are equal, theory puts it at 0.71 [[85](#ref-planetproc-test_trust)].

- **It can be too hopeful.** What all the frames share isn't in the noise image: lasting distortions of the
  seeing, a video's compression, dust. A compressed video gets a sentence that says so. A small, very soft disc (60 pixels across, blurred by
  2.6) read up to 40 % too fine in a trial, because its edge leaks into the finer rings.
- **Near the limb the map says little:** the disc's own edge counts as detail there, so it is hardly ever amber.
- **Not known:** a stack from another program, which has no noise image of its own; an overexposed disc; a disc too small to
  measure. The result then says why.

**Why.** Sharpening makes noise look like detail, and no look at the picture alone tells them apart. The half-stacks do, because
they hold the same planet and different noise. The alternatives are the telescope's limit alone, which the seeing seldom lets a stack
reach, and the sky's noise, which misses the noise of the planet's own light [[2](#ref-berry2005)]. The figure is a judgement about where to draw the line: at equal strength
half of what is seen at that size is noise.

### Jupiter's moons and shadows

A Jupiter capture with a time of day gets its four large moons and their shadows named on an extra picture, `moons_labelled.jpg`; the finished
picture stays without labels (`post.label_moons` turns it off). `report.json` (`moons`) says for each moon whether it stood beside
the disc, in front of it, behind it or in its shadow.

Their places come from L1.2, a published theory of their motions [[86](#ref-lainey2006)], in the form that Astronomy Engine gives it
[[87](#ref-astronomy-engine)], so it works offline. Against JPL Horizons over 35 years, a moon comes within 0.05 arcseconds plus 0.15 % of the
size of its orbit, 0.8 arcseconds at worst; the stored reference values also check 480 cases of what is in front, behind or eclipsed, and 51 shadows on
the disc [[88](#ref-astrocore-jupitermoons)].

The prediction alone isn't enough to label by: the time may be wrong, and the picture may be turned or mirrored. So it is laid over
the picture, and only what is found there gets a name [[89](#ref-planetproc-moons)]:

1. The disc's flattening gives the planet's axis, and its width the scale.
2. Bright spots beside the disc are matched with the moons for both ends of the axis, plain and mirrored. The way that puts the most moons on spots
   wins. Two moons are enough. A moon on its own must be the only spot and the only one expected, at the right distance and in line with
   the axis, and the report adds that its name rests on the clock.
3. A shadow is named where the disc is at least 8 % darker than around it. When no moon is in the frame, a shadow can still tell which end is
   north, if it is 15 % darker there and twice as dark as at the other end.

This also gives the picture's orientation, drawn as north and east. When only a mirrored picture fits, a warning says to mark the setup as mirrored.
The moons lie nearly on one line, so often neither way can be ruled out, and the report then says so. When the
moons fit another whole hour but not the capture's, nothing is labelled and a warning names the difference: a time zone or daylight saving.

The tests draw Jupiter with moons and shadows, turned, mirrored and with a wrong clock. In a trial with 60 such pictures,
120 unrelated times gave one false label, of a single moon. A moon in front of the disc hardly shows, so it is marked where the
ephemeris puts it and called that. In a stack made from many minutes, moons are smeared, because the stack follows the planet; one that is too smeared to stand out is
left out.

**Why.** L1.2 agrees with JPL's own positions far better than labels need and takes 75 terms. The alternative, asking Horizons
for each capture, needs the internet. Matching first is what makes a label worth trusting: an hour's error moves Io by about 19 arcseconds, nearly half of
the disc's width.

## Checking the gear

The planet's diameter in pixels is measured by fitting a limb-darkened disc, blurred by the seeing, to
the best frames; for Saturn, the span of its rings [[90](#ref-planetproc-test_planet_gear-test_measure_disc_limb_darkened_and_blurred)]. The darkening towards the limb follows
Minnaert's law, `μ^k` [[91](#ref-minnaert1941)]. The planet's size in arcseconds that night comes from JPL Horizons [[92](#ref-astrocore-horizons-3)], or
from a built-in ephemeris offline, which the test compares with Horizons' values [[93](#ref-planetproc-test_planet_gear-test_builtin_ephemeris_matches_horizons)]. With the setup's
image scale, that predicts the diameter in pixels; more than 10 % off pauses the run [[94](#ref-astrocore-gearcheck-scale_tolerance)].

The best frames are chosen among those that look like the rest: the planet's size within 20 % of the
median, and its brightness 0.4 to 2.5 times the median. A fit with limb darkening steeper than any
planet's (`k` above 2), or a disc more than 5 % larger than the part brighter than a fifth of its peak, is
not used [[95](#ref-planetproc-gearcheck-reference_image)].

The same measurement gives each capture's image scale, and with the camera's pixel size its effective
focal length. After a run, `_processed/focal_lengths.csv` lists them for every capture, and a night
whose focal length, for one setup, changed by more than 1 % across three or more captures is reported,
as deepskyproc and eclipseproc report it for frames: the 5th to 95th percentile, so one odd capture
doesn't count. Refocusing a Schmidt-Cassegrain or Maksutov moves its mirror and changes the focal length.

**Why.** Every later step uses the image scale, so a wrong setup in the gear file would quietly put the
rotation limit, the sharpening and the restoration on the wrong scale. A planet frame has no stars, so
plate solving can't measure the scale; the planet's known size can. A disc fit with a darkened limb is
used because a plain disc would put the edge too far in, and the test checks the fit on a darkened,
blurred disc [[95](#ref-planetproc-gearcheck-reference_image)]. A missing Barlow is the case the test checks [[93](#ref-planetproc-test_planet_gear-test_builtin_ephemeris_matches_horizons)].
While a planet is out of the frame, noise or a hot pixel can be taken for it. Such a blob is small and
sharp, so its grade is far above the planet's, and choosing by the grade alone would measure the blob.

## Finding the planet

When neither a folder nor the file's name says which planet a capture shows (a file run with
`planetproc file`, or `Unknown` in `catalog.csv`), planetproc looks for it after the frames are
read [[96](#ref-planetproc-identify)]. The capture time rules out the planets closer than 5 degrees
to the Sun and, with a saved site, those below the horizon. Then the disc rules out the rest: its size
at the setup's image scale against each planet's size that night (within 15 %), its outline (Saturn's
rings, or the lit share of Venus or Mercury that night), and whether it looks the same turned half round
(a whole disc or Saturn does, a crescent doesn't). A planet is named only when exactly one is left, and
the log says what told it; otherwise the capture stays `Unknown`, with the planets left and why the
others were ruled out in its `result.json`. The tests draw Jupiter, a third-lit Venus and Saturn with
open rings at known dates and find each [[97](#ref-planetproc-test_identify)].

**Why.** The planet sets the white balance, the rotation limit and which captures are combined, so an
`Unknown` capture is finished worse than a named one. Positions and sizes are the built-in ephemeris,
so this works offline. Without the image scale, Jupiter, Mars and Saturn's globe all look like round
discs, so a round disc needs the size. A planet found by its size can't also check the gear's scale, so
the result says so; with a setup that is missing a 2x Barlow, about one capture in ten would be
named wrongly in a simulation over ten years of dates, which is why the time and the shape are checked
too and nothing is named when more than one planet fits.

## Capture advice: the focal ratio

A telescope passes no detail finer than `1/(λ·N)` cycles per millimetre on the sensor, where `N` is the
focal ratio [[69](#ref-goodman2005-ch6)]. To sample that, a pixel `p` must be at most half of a cycle: `N ≥ 2p/λ`, or about
`3.6·p` for green light (`p` in micrometres). The advice calls 3 to 5 times the pixel size well
sampled: f/11 to f/19 for 3.75 µm pixels [[98](#ref-astrocore-advisor-lucky_sampling)]. The test checks the advice on an oversampled setup [[99](#ref-astrocore-test_advisor-test_capture_oversampled_dim_rotation)].

**Why.** Below two pixels per cycle of the finest detail, that detail aliases into false patterns; this
is the sampling theorem [[100](#ref-shannon1949)]. Above it, the same light is spread over more pixels, so each frame
is noisier and needs a longer exposure. The 3 to 5 times margin above the minimum is a judgement.

The advice also says when the seeing, not the focal ratio, set the detail: when the stack's blur is wider than 6 px at half
its peak, it names the smaller focal ratio that would hold the same detail [[101](#ref-astrocore-advisor-seeing)]. The blur is the seeing
(`seeing_sigma_px`) where the disc could be fitted, and otherwise the sharpening's number.

## Combining a night's captures

### Pooled frames

Captures of one planet with the same camera and image scale, less than 20 minutes apart, are stacked
as one, choosing the best frames across all of them. Each capture's grades are divided by its own
median first, so a noisier capture isn't favoured [[102](#ref-planetproc-combine)]. The frames come from a window short
enough that the disc's centre turns by no more than `combine.max_rotation_blur`, by default half the blur
measured in the stacks [[103](#ref-planetproc-combine-2)].

The captures' exposures and gains may differ. Each one's frames are scaled to the brightest capture's
median brightness, and weighted by the inverse square of their noise, measured on the disc in single
frames with Immerkær's method [[104](#ref-immerkaer1996), [105](#ref-astrocore-stack-pool_weights)].

**Why.** Pooling lets the stack take the moments of best seeing from the whole session, where stacking each
capture alone keeps the best of each. Each capture's grades are divided by their median because the
grade also depends on the noise, the brightness and the image scale; the test checks that the pooled
grades centre on one [[106](#ref-astrocore-test_lucky-test_pool_and_saving)]. A shorter
exposure scaled up is noisier: at equal weights, a capture at a quarter of the light could add more noise than it
takes away. Inverse-variance weights give the mean with the least noise [[107](#ref-taylor1997)]. Leaving such a
capture out is the alternative, but it holds moments of good seeing too. The test pools a capture
with one at half its exposure: both are used, and the noise stays within 15 % of the better one's
alone [[105](#ref-astrocore-stack-pool_weights)].

### Across image scales

Stacks at different image scales are resampled to the finest one, by the ratio of their measured disc
sizes: the width of an ellipse fitted to the outline where the brightness is 12 % of the way from the sky to the
brightest level [[108](#ref-astrocore-scales-disc)]. Counting from the sky matters at dusk, when the sky alone can be above 12 %
and the outline would be the frame's. Each stack's red and blue are lined up on its green before anything else.
The air's shift between them changes with the altitude and with the way the camera is turned, so once two stacks are
blended no single shift can line their colours up. The test gives two stacks opposite shifts of 2 to 3 px, and finds
the colours of the combined one within half a pixel [[109](#ref-planetproc-combine_scales-measure)]. The finish
doesn't line them up again: a second measurement would add only its own error. The camera is often turned when a Barlow goes in, so each stack is then lined up by the planet's own
detail: every turn is tried 3 degrees apart, then the turn, the scale within 8 % and the centre are refined to the
best correlation. The limb darkening is taken out first, since it looks the same at every turn. A stack
that matches less than 0.8 is left out, with a warning. The tests turn a stack by up to 140 degrees and find it
within half a degree and 1 % of scale, and refuse one with other belts or none [[110](#ref-astrocore-scales-line_up)]. They are combined spatial frequency by spatial frequency, each weighted by its own signal
over its noise there [[111](#ref-planetproc-combine_scales)]. The test checks this against a known answer: a fine noisy stack and a coarse
clean one combine nearer the truth than either [[112](#ref-astrocore-test_scales)].

**Why.** A stack at a finer scale holds finer detail; one at a coarser scale may hold less noise. Weighting
each by its inverse noise variance gives the combination with the least noise for independent
measurements [[107](#ref-taylor1997)], and doing so per spatial frequency keeps each stack where it is best. The
alternatives, averaging the pictures equally or keeping only the finest, lose one or the other, and the
test shows the combination beating either stack [[111](#ref-planetproc-combine_scales)]. Lining
stacks up by their outlines alone is simpler, but an almost round disc doesn't show its turn, and the blur widens a
small disc's outline more than a large one's, so its size gives the wrong scale. A planet without
visible detail can't be lined up this way, so its stacks aren't combined across scales; there is little to gain there.

### Derotation

Each stack's details are moved back to where they were at one moment. Every point of the disc is treated as a
point on the planet's flattened globe, and turned about its axis by the rotation between the two
times [[113](#ref-planetproc-derotate)]. Before that, a stack taken with the camera turned is turned back, as above, and each one's match with the target
is checked again once it is derotated [[110](#ref-astrocore-scales-line_up)]. The axis's direction comes from the planet's outline, or for a round planet from the direction
that best lines up the stacks' details [[113](#ref-planetproc-derotate)]. It must do better than leaving the
stacks as they are, and than its opposite, which turns them the wrong way and is off by twice the rotation. After a
few degrees the first difference is tiny and the second still shows. Belts alone look the same turned either way, so
they give no axis and no derotated result [[114](#ref-planetproc-derotate-find_pole)]. The tests render a textured globe at several times, and
check that a derotated stack matches the truth, that the axis is found, and that derotated stacks
combine nearer the truth than one alone [[115](#ref-planetproc-test_derotate-test_derotation_map_turns_back_to_the_truth)].

The globe's size and limb darkening come from a limb-darkened, blurred disc fitted to the finest stack. As a
detail moves, its brightness changes by what a plain globe with that blur shows at its old and new places, with each
stack's own fading at the edge. The outline alone is simpler, but the blur widens it: the globe comes out too large and
its edge too dark, which painted arcs along the limb. In the test, globes blurred by 2 to 6 px are combined within 5 %
of full brightness everywhere at the limb. Saturn and a planet with a phase keep the outline: rings and a terminator
aren't a limb the fit can use [[116](#ref-planetproc-derotate-fit_globe)].

A derotated result is written when the planet turned by more than one blur between two stacks, or when the rotation
limit made the pooled result leave a tenth or more of the good frames out. In the second case the captures' own stacks are
derotated in place of the pooled one, so every capture counts, weighted by its noise [[117](#ref-planetproc-derotate-units)]. The tenth
is a judgement: below it there is little noise to gain.

**Why.** Derotation lets captures spread over longer than the rotation limit add their light. WinJUPOS is
the common tool for it; there the user fits an outline to each image by hand [[16](#ref-winjupos)]. planetproc finds
the axis from the stacks themselves, so it runs without help, and the tests check it against a known
globe [[113](#ref-planetproc-derotate)].

### Mars across nights

`planetproc nights` combines results of Mars from several nights. Mars turns 15 degrees an hour, so a
face comes round about 37 minutes later each night, but between nights the disc's size, the tilt of
its axis and the phase change. Each night's picture is therefore put on the planet's latitude and
longitude: the axis's direction in the picture from the night's derotation, the central meridian (the
longitude facing us), the tilt and the Sun's direction from the ephemeris [[118](#ref-planetproc-nights-geometry), [119](#ref-astrocore-planets-central_meridian)]. Which side the Sun is on in the picture is read from the disc's
own brightness, since a mirrored picture swaps it. The disc's centre comes from its limb's arc, as the
outline leans to the lit side when there is a phase.

Each night's brightness is taken as the ground's albedo times Minnaert's law, `μ0^k μ^(k-1)`, with `μ`
the cosine from the line of sight and `μ0` from the Sun [[91](#ref-minnaert1941)]. On the night with the biggest
disc, each pixel is looked up in the other nights. Their axis and longitude are nudged by up to 3
degrees where their details line up best, and a night that wasn't derotated has its axis searched all
round [[120](#ref-planetproc-nights)]. The albedo of each night is scaled to the target's on ground both saw
well, and the nights are averaged, each weighted by how squarely it saw and lit each point. The result
is lit again as the target night was, and also drawn as a map. The test renders a made-up Mars for
three nights, with the Sun where the ephemeris puts it: the searched axis comes within 3 degrees, the
combined albedo follows the truth (correlation above 0.97) over more of the disc than the target night
saw, and the map matches the truth [[121](#ref-planetproc-test_nights)].

**Why.** Albedo, not brightness, is what stays the same from night to night, so the lighting is taken
out before the nights are compared and put back afterwards. Looking each point up on the globe handles
the changing size, tilt and phase in one step, where shifting and scaling pictures can't.

## Testing against a known answer

`tools/truth_test.py` films a planet whose every detail is known, drawn from its OPAL map. The light passes
through a simulated telescope and a turbulent atmosphere with Kolmogorov statistics, set by Fried's
parameter `r0` [[1](#ref-fried1978), [3](#ref-fried1966)], onto a colour sensor with photon and read noise. The tool runs the result through stacking and
both finishes, and measures, ring by ring of spatial frequency, how much of the true detail each
result holds and how much else it adds [[122](#ref-planetproc-truth_test)]. It needs the OPAL maps, about 750 MB, which
`tools/opal_maps.py` downloads [[123](#ref-planetproc-opal_maps)].

`tools/truth_calibrate.py` makes the simulation match one real capture, and compares the alignment
methods on it [[124](#ref-planetproc-truth_calibrate)].

These tools measure; the guide states only what the unit tests above check.

**Why.** A real capture has no known answer, so a method can't be checked on one. A simulation with the
statistics of real turbulence gives one [[1](#ref-fried1978), [3](#ref-fried1966)].

## References

1. <a id="ref-fried1978"></a>D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658, [doi:10.1364/JOSA.68.001651](https://doi.org/10.1364/JOSA.68.001651).
2. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
3. <a id="ref-fried1966"></a>D. L. Fried (1966), "Optical resolution through a randomly inhomogeneous medium for very long and very short exposures", *Journal of the Optical Society of America* 56(10), 1372-1379, [doi:10.1364/JOSA.56.001372](https://doi.org/10.1364/JOSA.56.001372).
4. <a id="ref-law2006"></a>N. M. Law, C. D. Mackay and J. E. Baldwin (2006), "Lucky imaging: high angular resolution imaging in the visible from the ground", *Astronomy & Astrophysics* 446(2), 739-745, [doi:10.1051/0004-6361:20053695](https://doi.org/10.1051/0004-6361:20053695).
5. <a id="ref-planetproc-config-5"></a>[`planetproc/config.py`, `calibration`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L47-L55) and [`astrocore/lucky/calib.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/calib.py). Test: [`planetproc/tests/test_planet_flats.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_flats.py).
6. <a id="ref-astrocore-disctool-hot"></a>[`astrocore/lucky/disctool.py`, the hot-pixel map](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L477). Test: [`astrocore/tests/test_lucky.py`, `test_keep_share_and_hot_pixels`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L107).
7. <a id="ref-planetproc-unreadable_dark"></a>Code: [`planetproc/pipeline.py`, `_dark`](https://github.com/mayersjd/AstroProc/blob/d412072f2738cd92cdc3d098a8da178bb343a4d7/_tools/planetproc/planetproc/pipeline.py#L212). Test: [`planetproc/tests/test_unreadable_dark.py`](https://github.com/mayersjd/AstroProc/blob/d412072f2738cd92cdc3d098a8da178bb343a4d7/_tools/planetproc/tests/test_unreadable_dark.py#L10).
8. <a id="ref-planetproc-detect"></a>[`planetproc/detect.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/detect.py).
9. <a id="ref-astrocore-stack-3"></a>[`astrocore/lucky/stack.py`, the frames rejected](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L834).
10. <a id="ref-astrocore-imgutil-gradient_energy"></a>[`astrocore/lucky/imgutil.py`, `gradient_energy`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/imgutil.py#L63).
11. <a id="ref-pertuz2013"></a>S. Pertuz, D. Puig and M. A. Garcia (2013), "Analysis of focus measure operators for shape-from-focus", *Pattern Recognition* 46(5), 1415-1432, [doi:10.1016/j.patcog.2012.11.011](https://doi.org/10.1016/j.patcog.2012.11.011).
12. <a id="ref-astrocore-test_lucky-test_stacking_a_closeup"></a>Test: [`astrocore/tests/test_lucky.py`, `test_stacking_a_closeup`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L356-L377).
13. <a id="ref-planetproc-stack-_rotation_window"></a>Code: [`planetproc/stack.py`, `_rotation_window`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stack.py#L247-L261). Test: [`astrocore/tests/test_lucky.py`, `test_the_time_window_is_the_tools`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L76).
14. <a id="ref-pds-longitude"></a>New Mexico State University, PDS Atmospheres Node, "Longitude Systems and Conversion", [pds-atmospheres.nmsu.edu](https://pds-atmospheres.nmsu.edu/education_and_outreach/encyclopedia/longitude.htm).
15. <a id="ref-mankovich2019"></a>C. Mankovich, M. S. Marley, J. J. Fortney and N. Movshovitz (2019), "Cassini Ring Seismology as a Probe of Saturn's Interior. I. Rigid Rotation", *The Astrophysical Journal* 871(1), 1, [doi:10.3847/1538-4357/aaf798](https://doi.org/10.3847/1538-4357/aaf798).
16. <a id="ref-winjupos"></a>G. Hahn, *WinJUPOS*, software for planetary measurement and derotation, [jupos.hier-im-netz.de/rWinJupos.htm](https://jupos.hier-im-netz.de/rWinJupos.htm).
17. <a id="ref-astrocore-align"></a>M. Guizar-Sicairos, S. T. Thurman and J. R. Fienup (2008), "Efficient subpixel image registration algorithms", *Optics Letters* 33(2), 156-158, [doi:10.1364/OL.33.000156](https://doi.org/10.1364/OL.33.000156). Code: [`astrocore/lucky/align.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/align.py#L5).
18. <a id="ref-astrocore-test_lucky-test_registration_is_sub_pixel"></a>Test: [`astrocore/tests/test_lucky.py`, `test_registration_is_sub_pixel`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L45-L51).
19. <a id="ref-astrocore-stack-local_align_min_px"></a>Code: [`astrocore/lucky/stack.py`, `LOCAL_ALIGN_MIN_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L842). Test: [`planetproc/tests/test_noise.py`, `test_alignment_points_get_the_floor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L118).
20. <a id="ref-astrocore-align-signal_weight"></a>Code: [`astrocore/astrocore/lucky/align.py`, `signal_weight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/align.py#L64) and [`astrocore/astrocore/lucky/stack.py`, `_frame_signal`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L939). Tests: [`astrocore/tests/test_lucky.py`, `test_a_frames_signal_is_told_from_its_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L177) and [`planetproc/tests/test_noise.py`, `test_the_noise_image_holds_all_the_noise_of_a_soft_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L157).
21. <a id="ref-knapp1976"></a>C. H. Knapp and G. C. Carter (1976), "The generalized correlation method for estimation of time delay", *IEEE Transactions on Acoustics, Speech, and Signal Processing* 24(4), 320-327, [doi:10.1109/TASSP.1976.1162830](https://doi.org/10.1109/TASSP.1976.1162830).
22. <a id="ref-fried1982"></a>D. L. Fried (1982), "Anisoplanatism in adaptive optics", *Journal of the Optical Society of America* 72(1), 52-61, [doi:10.1364/JOSA.72.000052](https://doi.org/10.1364/JOSA.72.000052).
23. <a id="ref-astrocore-lucky-point_maps"></a>Code: [`astrocore/lucky/stack.py, _PointMaps`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L758). Tests: [`astrocore/tests/test_lucky.py, test_the_points_weights_add_up_as_full_size_maps_would`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L547) and [`test_a_large_disc_needs_no_map_for_each_point`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L560).
24. <a id="ref-astrocore-lucky-read_videos"></a>Code: [`astrocore/lucky/sources.py, VideoSource`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sources.py#L287) and [`decode_threads`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sources.py#L250). Tests: [`astrocore/tests/test_read_videos.py, test_the_frames_are_the_same_for_any_number_of_threads`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_read_videos.py#L58) and [`test_an_upright_video_gives_the_same_frames_without_turning_them`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_read_videos.py#L68).
25. <a id="ref-planetproc-upright_video"></a>Test: [`planetproc/tests/test_upright_video.py, test_the_planet_is_the_same_as_in_turned_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_upright_video.py#L46).
26. <a id="ref-astrocore-lucky-sidebyside"></a>Code: [`astrocore/lucky/sidebyside.py, plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L63), [`run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L115) and [`BYTES_PER_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sidebyside.py#L29). Tests: [`astrocore/tests/test_sidebyside.py, test_captures_at_a_time_and_the_threads_they_measure_with`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L34), [`test_large_captures_follow_the_free_memory`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L45) [`test_one_large_capture_does_not_hold_back_small_ones`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L65), [`test_the_longest_capture_comes_first`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L83) and [`test_a_stopped_process_loses_no_other_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sidebyside.py#L124).
27. <a id="ref-planetproc-first_look"></a>Code: [`planetproc/pipeline.py, _side_by_side_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/pipeline.py#L709) and [`planetproc/stack.py, crop_in_a_few_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stack.py#L88). Test: [`planetproc/tests/test_first_look.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_first_look.py#L31).
28. <a id="ref-astrocore-stack-4"></a>[`astrocore/lucky/stack.py`, `keep_fraction` "auto"](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L635-L643).
29. <a id="ref-planetproc-test_noise-test_the_share_of_frames_kept"></a>Test: [`planetproc/tests/test_noise.py`, `test_the_share_of_frames_kept`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L220-L241).
30. <a id="ref-issue170"></a>Issue [#170](https://github.com/mayersjd/AstroProc/issues/170): tests that show why the keep share and the drizzle default are what they are.
31. <a id="ref-astrocore-stack-5"></a>Code: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L383). Test: [`astrocore/tests/test_lucky.py`, `test_stack_and_its_noise_image`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L57).
32. <a id="ref-planetproc-test_noise-test_the_fixed_pattern_is_in_the_noise_image"></a>Test: [`planetproc/tests/test_noise.py`, `test_the_fixed_pattern_is_in_the_noise_image`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L50).
33. <a id="ref-henderson2013"></a>R. Henderson (2013), "Avoiding the pitfalls of single particle cryo-electron microscopy: Einstein from noise", *Proceedings of the National Academy of Sciences* 110(45), 18037-18041, [doi:10.1073/pnas.1314449110](https://doi.org/10.1073/pnas.1314449110).
34. <a id="ref-planetproc-test_noise-test_the_noise_floor_raises_only_what_falls_short"></a>Test: [`planetproc/tests/test_noise.py`, `test_the_noise_floor_raises_only_what_falls_short`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L97).
35. <a id="ref-astrocore-stack-6"></a>Code: [`astrocore/lucky/stack.py`, the split](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L844-L848). Tests: [`test_split_halves_see_independent_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L181) and [`test_alignment_points_on_bayer_frames_can_use_the_split`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_noise.py#L194).
36. <a id="ref-vanheel2005"></a>M. van Heel and M. Schatz (2005), "Fourier shell correlation threshold criteria", *Journal of Structural Biology* 151(3), 250-262, [doi:10.1016/j.jsb.2005.05.009](https://doi.org/10.1016/j.jsb.2005.05.009).
37. <a id="ref-planetproc-stacknoise"></a>Code: [`planetproc/stacknoise.py`, `estimate`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/stacknoise.py#L115). Test: [`planetproc/tests/test_stacknoise.py`, `test_the_estimate_follows_the_half_stacks_difference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_stacknoise.py#L59).
38. <a id="ref-planetproc-test_stacknoise-test_a_tight_crop_falls_back_to_the_stack"></a>Test: [`planetproc/tests/test_stacknoise.py`, `test_a_tight_crop_falls_back_to_the_stack`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_stacknoise.py#L72).
39. <a id="ref-fruchter2002"></a>A. S. Fruchter and R. N. Hook (2002), "Drizzle: a method for the linear reconstruction of undersampled images", *Publications of the Astronomical Society of the Pacific* 114, 144-152, [doi:10.1086/338393](https://doi.org/10.1086/338393).
40. <a id="ref-planetproc-config-6"></a>[`planetproc/config.py`, `stack.drizzle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L67) and [`astrocore/lucky/stack.py`, `_drizzle_plan`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L912).
41. <a id="ref-planetproc-post"></a>[`planetproc/post.py`, the fitted filter](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L10) and [its values](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L50). The hand-made results are the built-in reference, [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/reference.py).
42. <a id="ref-planetproc-test_post-test_transfer_is_the_fitted_shape"></a>Test: [`planetproc/tests/test_post.py`, `test_transfer_is_the_fitted_shape`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L81).
43. <a id="ref-planetproc-post-disc_blur"></a>Code: [`planetproc/post.py, disc_blur`](https://github.com/mayersjd/AstroProc/blob/c9a5804826ef7fb4cef2494fb16ac33b21b4516f/_tools/planetproc/planetproc/post.py#L71) and [`planetproc/gearcheck.py, fit_disc`](https://github.com/mayersjd/AstroProc/blob/c9a5804826ef7fb4cef2494fb16ac33b21b4516f/_tools/planetproc/planetproc/gearcheck.py#L178). Tests: [`planetproc/tests/test_post.py, test_the_blur_is_read_right_on_a_planet_that_fades_to_its_limb`](https://github.com/mayersjd/AstroProc/blob/c9a5804826ef7fb4cef2494fb16ac33b21b4516f/_tools/planetproc/tests/test_post.py#L219) and [`test_the_blur_of_a_soft_disc_does_not_jump`](https://github.com/mayersjd/AstroProc/blob/c9a5804826ef7fb4cef2494fb16ac33b21b4516f/_tools/planetproc/tests/test_post.py#L238).
44. <a id="ref-trujillo2001"></a>I. Trujillo, J. A. L. Aguerri, J. Cepa and C. M. Gutiérrez (2001), "The effects of seeing on Sérsic profiles – II. The Moffat PSF", *Monthly Notices of the Royal Astronomical Society* 328(3), 977-985, [doi:10.1046/j.1365-8711.2001.04937.x](https://doi.org/10.1046/j.1365-8711.2001.04937.x).
45. <a id="ref-planetproc-post-seeing_sigma"></a>Code: [`planetproc/post.py, seeing_sigma`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L85) and [`planetproc/gearcheck.py, WINGS`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/gearcheck.py#L115). Test: [`planetproc/tests/test_post.py, test_the_seeing_is_read_right_through_a_stars_wings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L238).
46. <a id="ref-planetproc-look-min_disc"></a>Code: [`planetproc/look.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/look.py#L24). Test: [`planetproc/tests/test_reference.py`, `test_look_numbers_do_not_depend_on_sampling_or_brightness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L43).
47. <a id="ref-planetproc-post-adapt_range"></a>[`planetproc/post.py`, `ADAPT_RANGE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L54) and [`post.adapt`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L122).
48. <a id="ref-planetproc-test_reference-test_per_capture_fit_moves_towards_the_references_look"></a>Test: [`planetproc/tests/test_reference.py`, `test_per_capture_fit_moves_towards_the_references_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L154).
49. <a id="ref-planetproc-test_post-test_noisy_stack_is_sharpened_less"></a>Test: [`planetproc/tests/test_post.py`, `test_noisy_stack_is_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L166).
50. <a id="ref-planetproc-post-grain_allow"></a>Code: [`planetproc/post.py`, `GRAIN_ALLOW`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/planetproc/post.py#L56). Test: [`test_grain_is_held_to_the_references`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/tests/test_post.py#L181).
51. <a id="ref-planetproc-post-_held_limits"></a>Code: [`planetproc/post.py, _held_limits`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/planetproc/post.py#L173). Test: [`planetproc/tests/test_post.py, test_real_fine_detail_is_not_limited_as_grain`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/tests/test_post.py#L275).
52. <a id="ref-planetproc-post-noise_shown"></a>Code: [`planetproc/post.py, NOISE_SHOWN`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/planetproc/post.py#L58) and [`limit_grain`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/planetproc/post.py#L117). Test: [`planetproc/tests/test_post.py, test_a_noisy_stack_is_not_sharpened_into_mottling`](https://github.com/mayersjd/AstroProc/blob/9ad0fb7a25661a7693504e59a96e5c42d1223c1e/_tools/planetproc/tests/test_post.py#L263).
53. <a id="ref-planetproc-test_post-test_no_halo_outside_the_limb"></a>Test: [`planetproc/tests/test_post.py`, `test_no_halo_outside_the_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L104).
54. <a id="ref-planetproc-test_post-test_no_bright_rim_inside_the_limb"></a>Test: [`planetproc/tests/test_post.py`, `test_no_bright_rim_inside_the_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L131).
55. <a id="ref-planetproc-post-lossy_strength"></a>Code: [`planetproc/post.py`, `LOSSY_STRENGTH`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L55). Test: [`test_lossy_and_overexposed_are_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L303).
56. <a id="ref-planetproc-post-_clip_ring"></a>Code: [`planetproc/post.py, _clip_ring`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L584) and [`_clip_ring_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L596). Tests: [`planetproc/tests/test_post.py, test_an_overexposed_mars_keeps_one_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L353) and [`test_overexposed_ring_takes_the_discs_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_post.py#L315).
57. <a id="ref-planetproc-report-ranked"></a>Code: [`planetproc/report.py, ranked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/report.py#L138) and [`overexposed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/report.py#L131). Test: [`planetproc/tests/test_overexposed_rank.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_overexposed_rank.py).
58. <a id="ref-planetproc-faithful"></a>Code: [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py). Test: [`planetproc/tests/test_faithful.py`, `test_faithful_finish_restores_and_keeps_the_sky`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L85). Experimental: #134.
59. <a id="ref-richardson1972"></a>W. H. Richardson (1972), "Bayesian-based iterative method of image restoration", *Journal of the Optical Society of America* 62(1), 55-59, [doi:10.1364/JOSA.62.000055](https://doi.org/10.1364/JOSA.62.000055).
60. <a id="ref-lucy1974"></a>L. B. Lucy (1974), "An iterative technique for the rectification of observed distributions", *The Astronomical Journal* 79(6), 745-754, [doi:10.1086/111605](https://doi.org/10.1086/111605).
61. <a id="ref-starck2002"></a>J.-L. Starck, E. Pantin and F. Murtagh (2002), "Deconvolution in astronomy: a review", *Publications of the Astronomical Society of the Pacific* 114, 1051-1069, [doi:10.1086/342606](https://doi.org/10.1086/342606).
62. <a id="ref-astrocore-align-outline_shift"></a>Code: [`astrocore/astrocore/lucky/align.py`, `outline_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/align.py#L199) and [`rgb_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/align.py#L254). Tests: [`astrocore/tests/test_lucky.py`, `test_the_channels_offset_from_their_outlines`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L210) and [`test_the_channels_offset_on_a_flattened_planet_with_belts`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L252).
63. <a id="ref-edlen1966"></a>B. Edlén (1966), "The refractive index of air", *Metrologia* 2(2), 71-80, [doi:10.1088/0026-1394/2/2/002](https://doi.org/10.1088/0026-1394/2/2/002).
64. <a id="ref-planetproc-dispersion"></a>Code: [`planetproc/dispersion.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/dispersion.py). Tests: [`test_the_refractive_index_of_air`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_dispersion.py#L16) and [`test_the_separation_grows_towards_the_horizon_and_falls_with_height`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_dispersion.py#L24).
65. <a id="ref-planetproc-test_dispersion-test_the_finish_reports_an_adc_that_left_the_colours_apart"></a>Test: [`planetproc/tests/test_dispersion.py`, `test_the_finish_reports_an_adc_that_left_the_colours_apart`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_dispersion.py#L73).
66. <a id="ref-planetproc-test_dispersion-test_without_an_adc_the_faithful_finish_undoes_the_smear_the_altitude_gives"></a>Test: [`planetproc/tests/test_dispersion.py`, `test_without_an_adc_the_faithful_finish_undoes_the_smear_the_altitude_gives`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_dispersion.py#L86).
67. <a id="ref-astrocore-restore-wiener_transfer"></a>R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering. Code: [`astrocore/lucky/restore.py`, `wiener_transfer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/restore.py#L235).
68. <a id="ref-planetproc-test_faithful-test_local_wiener_keeps_detail_where_the_signal_is"></a>Test: [`planetproc/tests/test_faithful.py`, `test_local_wiener_keeps_detail_where_the_signal_is`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L154).
69. <a id="ref-goodman2005-ch6"></a>J. W. Goodman (2005), *Introduction to Fourier Optics*, 3rd edition, Roberts & Company, ISBN 0-9747077-2-4: chapter 6, frequency analysis of optical imaging systems.
70. <a id="ref-astrocore-restore-diffraction_cutoff"></a>Code: [`astrocore/lucky/restore.py`, `diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/restore.py#L36-L41). Tests: [`test_diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L25) and [`test_the_target_is_the_telescope`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L176).
71. <a id="ref-simon2015"></a>A. A. Simon, M. H. Wong and G. S. Orton (2015), "First results from the Hubble OPAL program: Jupiter in 2015", *The Astrophysical Journal* 812, 55, [doi:10.1088/0004-637X/812/1/55](https://doi.org/10.1088/0004-637X/812/1/55).
72. <a id="ref-opal-maps"></a>The OPAL maps: NASA/ESA Hubble Space Telescope, OPAL program GO13937 (PI A. Simon), archived by the Space Telescope Science Institute, [doi:10.17909/T9G593](https://doi.org/10.17909/T9G593). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
73. <a id="ref-planetproc-faithful-balance"></a>[`planetproc/faithful.py`, `BALANCE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py#L87-L95), measured with [`tools/opal_balance.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tools/opal_balance.py). Test: [`test_blur_from_balance_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L32).
74. <a id="ref-planetproc-test_faithful-test_the_capture_year_picks_its_hubble_curve"></a>Test: [`planetproc/tests/test_faithful.py`, `test_the_capture_year_picks_its_hubble_curve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L110).
75. <a id="ref-planetproc-limbfit"></a>Code: [`planetproc/limbfit.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/limbfit.py). Tests: [`test_limb_fit_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L50) and [`test_rings_edge_on_leave_the_limb_to_the_balance`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L144).
76. <a id="ref-christensen2001"></a>P. R. Christensen et al. (2001), "Mars Global Surveyor Thermal Emission Spectrometer experiment: investigation description and surface science results", *Journal of Geophysical Research* 106(E10), 23823-23871, [doi:10.1029/2000JE001370](https://doi.org/10.1029/2000JE001370).
77. <a id="ref-planetproc-faithful-2"></a>The map: MGS TES bolometric albedo, USGS Astrogeology Science Center; [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py#L103).
78. <a id="ref-planetproc-test_faithful-test_venus_is_not_restored_and_mars_uses_its_map"></a>Test: [`planetproc/tests/test_faithful.py`, `test_venus_is_not_restored_and_mars_uses_its_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L118).
79. <a id="ref-astrocore-restore-dispersion_smear"></a>Code: [`astrocore/lucky/restore.py`, `dispersion_smear`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/restore.py#L306). Test: [`test_dispersion_smear_and_its_correction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L166).
80. <a id="ref-mallama2017"></a>A. Mallama, B. Krobusek and H. Pavlov (2017), "Comprehensive wide-band magnitudes and albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33, [doi:10.1016/j.icarus.2016.09.023](https://doi.org/10.1016/j.icarus.2016.09.023).
81. <a id="ref-mallama2018-bands"></a>A. Mallama and J. L. Hilton (2018), "Computing apparent planetary magnitudes for The Astronomical Almanac", *Astronomy and Computing* 25, 10, [arXiv:1808.01973](https://arxiv.org/abs/1808.01973): the bands' effective wavelengths.
82. <a id="ref-planetproc-faithful-albedo_bands_um"></a>Code: [`planetproc/faithful.py`, `ALBEDO` and `CAMERA_RGB_UM`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/faithful.py#L55-L66). Test: [`test_true_colour_from_the_albedos`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L18).
83. <a id="ref-planetproc-test_faithful-test_the_glow_is_measured_and_taken_out"></a>Test: [`planetproc/tests/test_faithful.py`, `test_the_glow_is_measured_and_taken_out`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_faithful.py#L62).
84. <a id="ref-planetproc-trust"></a>Code: [`planetproc/trust.py`](https://github.com/mayersjd/AstroProc/blob/69bc9852c0d7fd125fe8e86a8c0833eff8a84f04/_tools/planetproc/planetproc/trust.py) and [`planetproc/post.py, _trust`](https://github.com/mayersjd/AstroProc/blob/69bc9852c0d7fd125fe8e86a8c0833eff8a84f04/_tools/planetproc/planetproc/post.py#L849).
85. <a id="ref-planetproc-test_trust"></a>Test: [`planetproc/tests/test_trust.py`](https://github.com/mayersjd/AstroProc/blob/69bc9852c0d7fd125fe8e86a8c0833eff8a84f04/_tools/planetproc/tests/test_trust.py).
86. <a id="ref-lainey2006"></a>V. Lainey, L. Duriez and A. Vienne (2006), "Synthetic representation of the Galilean satellites' orbital motions from L1 ephemerides", *Astronomy & Astrophysics* 456, 783-788, [doi:10.1051/0004-6361:20064941](https://doi.org/10.1051/0004-6361:20064941).
87. <a id="ref-astronomy-engine"></a>D. Cross, *Astronomy Engine*, astronomy library, MIT licence, [github.com/cosinekitty/astronomy](https://github.com/cosinekitty/astronomy).
88. <a id="ref-astrocore-jupitermoons"></a>Code: [`astrocore/jupitermoons.py`](https://github.com/mayersjd/AstroProc/blob/1a8cdb575764e0d230fba3f50331c3831cf62eaf/_tools/astrocore/astrocore/jupitermoons.py). Tests: [`astrocore/tests/test_jupitermoons.py`](https://github.com/mayersjd/AstroProc/blob/1a8cdb575764e0d230fba3f50331c3831cf62eaf/_tools/astrocore/tests/test_jupitermoons.py).
89. <a id="ref-planetproc-moons"></a>Code: [`planetproc/moons.py`](https://github.com/mayersjd/AstroProc/blob/ee8a02c59b4c6a1d20b44eb456b8db70eba31a4a/_tools/planetproc/planetproc/moons.py). Tests: [`planetproc/tests/test_moons.py`](https://github.com/mayersjd/AstroProc/blob/ee8a02c59b4c6a1d20b44eb456b8db70eba31a4a/_tools/planetproc/tests/test_moons.py).
90. <a id="ref-planetproc-test_planet_gear-test_measure_disc_limb_darkened_and_blurred"></a>Tests: [`planetproc/tests/test_planet_gear.py`, `test_measure_disc_limb_darkened_and_blurred`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L111) and [`test_saturn_ring_tilt`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L53).
91. <a id="ref-minnaert1941"></a>M. Minnaert (1941), "The reciprocity principle in lunar photometry", *The Astrophysical Journal* 93, 403-410, [doi:10.1086/144279](https://doi.org/10.1086/144279).
92. <a id="ref-astrocore-horizons-3"></a>J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`astrocore/horizons.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/horizons.py).
93. <a id="ref-planetproc-test_planet_gear-test_builtin_ephemeris_matches_horizons"></a>Test: [`planetproc/tests/test_planet_gear.py`, `test_builtin_ephemeris_matches_horizons`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L43).
94. <a id="ref-astrocore-gearcheck-scale_tolerance"></a>Code: [`astrocore/lucky/gearcheck.py`, `SCALE_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L32). Test: [`test_disc_check_ok_and_missing_barlow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L232).
95. <a id="ref-planetproc-gearcheck-reference_image"></a>Code: [`planetproc/gearcheck.py, reference_image`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/gearcheck.py#L57), [`fit_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/gearcheck.py#L178) and [`astrocore/lucky/stack.py, typical_frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L780). Tests: [`planetproc/tests/test_planet_gear.py, test_false_detections_dont_spoil_the_measured_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L143), [`test_a_fit_no_planet_could_have_failed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L153) and [`test_fit_disc_small_soft_discs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L119).
96. <a id="ref-planetproc-identify"></a>Code: [`planetproc/identify.py`, `identify`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/identify.py#L188).
97. <a id="ref-planetproc-test_identify"></a>Tests: [`planetproc/tests/test_identify.py`, `test_venus_by_its_phase`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_identify.py#L81), [`test_jupiter_by_its_size`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_identify.py#L70) and [`test_saturn_by_its_rings_and_size`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_identify.py#L104).
98. <a id="ref-astrocore-advisor-lucky_sampling"></a>[`astrocore/advisor.py`, `lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L194-L197).
99. <a id="ref-astrocore-test_advisor-test_capture_oversampled_dim_rotation"></a>Test: [`astrocore/tests/test_advisor.py`, `test_capture_oversampled_dim_rotation`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L250).
100. <a id="ref-shannon1949"></a>C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
101. <a id="ref-astrocore-advisor-seeing"></a>Code: [`astrocore/advisor.py, _seeing_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L644) and [`SEEING_PX`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L78). Test: [`astrocore/tests/test_advisor.py, test_capture_oversampled_dim_rotation`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L250).
102. <a id="ref-planetproc-combine"></a>Code: [`planetproc/combine.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine.py), [`astrocore/lucky/stack.py`, the grades divided](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L468) and [`planetproc/config.py`, `combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/config.py#L82-L94). Tests: [`test_candidates_group_by_night_camera_and_gap`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L76) and [`test_run_writes_a_combined_result`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L174).
103. <a id="ref-planetproc-combine-2"></a>[`planetproc/combine.py`, the rotation blur allowed](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine.py#L143).
104. <a id="ref-immerkaer1996"></a>J. Immerkær (1996), "Fast noise variance estimation", *Computer Vision and Image Understanding* 64(2), 300-302, [doi:10.1006/cviu.1996.0060](https://doi.org/10.1006/cviu.1996.0060).
105. <a id="ref-astrocore-stack-pool_weights"></a>Code: [`astrocore/lucky/stack.py, Pool`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L462), [`_relative_noise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L550) and [`_noise_weights`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L572). Tests: [`astrocore/tests/test_lucky.py, test_captures_of_different_exposures_are_pooled`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L440) and [`planetproc/tests/test_combine.py, test_run_writes_a_combined_result`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L174).
106. <a id="ref-astrocore-test_lucky-test_pool_and_saving"></a>Test: [`astrocore/tests/test_lucky.py`, `test_pool_and_saving`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L88-L105).
107. <a id="ref-taylor1997"></a>J. R. Taylor (1997), *An Introduction to Error Analysis*, 2nd edition, University Science Books: chapter 7, weighted averages.
108. <a id="ref-astrocore-scales-disc"></a>Code: [`astrocore/scales.py, disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/scales.py#L55). Tests: [`astrocore/tests/test_scales.py, test_disc_finds_centre_size_and_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L37) and [`test_a_bright_sky_is_not_the_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L46).
109. <a id="ref-planetproc-combine_scales-measure"></a>Code: [`planetproc/combine_scales.py, measure`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py#L120) and [`planetproc/post.py, align_colours`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/post.py#L468). Test: [`planetproc/tests/test_combine.py, test_colours_are_lined_up_before_stacks_are_combined`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L291).
110. <a id="ref-astrocore-scales-line_up"></a>Code: [`astrocore/scales.py, line_up`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/scales.py#L159), [`planetproc/combine_scales.py, on_target_grid`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py#L203) and [`planetproc/derotate.py, turn_like_target`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L317). Tests: [`astrocore/tests/test_scales.py, test_a_turned_stack_is_lined_up_by_its_detail`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L77), [`test_stacks_that_show_different_pictures_are_not_lined_up`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py#L96), [`planetproc/tests/test_combine.py, test_run_combines_across_image_scales`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L324) and [`planetproc/tests/test_derotate.py, test_a_turned_camera_is_undone_before_derotating`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L241).
111. <a id="ref-planetproc-combine_scales"></a>Code: [`planetproc/combine_scales.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/combine_scales.py) and [`astrocore/scales.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/scales.py). Test: [`test_run_combines_across_image_scales`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_combine.py#L324).
112. <a id="ref-astrocore-test_scales"></a>Test: [`astrocore/tests/test_scales.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_scales.py).
113. <a id="ref-planetproc-derotate"></a>[`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py).
114. <a id="ref-planetproc-derotate-find_pole"></a>Code: [`planetproc/derotate.py, find_pole`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L257). Test: [`planetproc/tests/test_derotate.py, test_an_axis_is_found_after_a_small_turn_but_not_from_belts_alone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L205).
115. <a id="ref-planetproc-test_derotate-test_derotation_map_turns_back_to_the_truth"></a>Tests: [`test_derotation_map_turns_back_to_the_truth`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L68), [`test_the_axis_is_found_from_the_stacks`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L146) and [`test_derotated_stacks_combine_nearer_the_truth`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L166).
116. <a id="ref-planetproc-derotate-fit_globe"></a>Code: [`planetproc/derotate.py, fit_globe`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L94) and [`_edge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L213). Tests: [`planetproc/tests/test_derotate.py, test_a_blurred_globe_is_derotated_right_up_to_its_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L87) and [`test_a_planet_with_a_phase_keeps_its_outline`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L112).
117. <a id="ref-planetproc-derotate-units"></a>Code: [`planetproc/derotate.py`, `units`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L439) and [`choose`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/derotate.py#L447). Tests: [`planetproc/tests/test_derotate.py`, `test_a_cut_combined_result_gives_way_to_its_captures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L326) and [`test_run_derotates_what_the_rotation_limit_left_out`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_derotate.py#L348).
118. <a id="ref-planetproc-nights-geometry"></a>Code: [`planetproc/nights.py, view_to_body`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L51), [`sun_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L82), [`sun_side`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L164) and [`read_night`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L126).
119. <a id="ref-astrocore-planets-central_meridian"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd ed., chapters 42 and 43; the poles and rotations of the IAU WGCCRE (2015). Code: [`astrocore/planets.py`, `central_meridian`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/planets.py#L123-L144) and [`planetproc/ephem.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/ephem.py#L77-L105). Tests: [`astrocore/tests/test_central_meridian.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_central_meridian.py#L30-L49) and [`test_central_meridian_in_the_middle_of_a_capture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_planet_gear.py#L58).
120. <a id="ref-planetproc-nights"></a>Code: [`planetproc/nights.py, combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L263), [`place`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L217), [`albedo_on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L181), [`lighting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L105) and [`planet_map`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/nights.py#L314).
121. <a id="ref-planetproc-test_nights"></a>Test: [`planetproc/tests/test_nights.py, test_the_nights_combine_on_the_planets_longitude`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_nights.py#L100) and [`test_the_map_matches_the_planet`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_nights.py#L120).
122. <a id="ref-planetproc-truth_test"></a>[`planetproc/tools/truth_test.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tools/truth_test.py).
123. <a id="ref-planetproc-opal_maps"></a>[`planetproc/tools/opal_maps.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tools/opal_maps.py).
124. <a id="ref-planetproc-truth_calibrate"></a>[`planetproc/tools/truth_calibrate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tools/truth_calibrate.py).
