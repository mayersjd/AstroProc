# How solar processing works

This page explains what solar processing does at each step, why it does it that way, and what else
could have been done. Each method states the problem it solves, the reason for the choice, and the main
alternatives, with references. A claim about AstroProc's own results cites the test that checks it, on
synthetic captures with a known answer. How to run the tool is in [its guide](README.md).

Much of the work is shared with lunar processing and planetary processing, and lives in astrocore. Where
a method is the same as for the planets, this page says so and links to
[How planetary processing works](../planetproc/HOW-IT-WORKS.md) for the details.

## Lucky imaging

**The problem.** The air above a telescope blurs and moves the picture many times a second. The Sun is
worse than the night sky here, since it heats the ground and the air in the daytime.

**The method.** Solar processing films many short frames, keeps the sharpest moments of each part of the
disc, and stacks them [[1](#ref-fried1978), [2](#ref-law2006)]. This is the same lucky imaging that planetary processing does,
with the same stacker and alignment points: see
[Lucky imaging](../planetproc/HOW-IT-WORKS.md#lucky-imaging) and
[Alignment](../planetproc/HOW-IT-WORKS.md#alignment) there [[3](#ref-astrocore-stack-7)].

## Calibration and flats

**The problem.** Dust on the sensor, the darkening towards the edges of the field, and the rings and
uneven field of a solar filter all stay put on the sensor while the Sun moves across it. A whole Sun
fills most of the frame, so these show more than on a small planet.

**The method.** A master flat is the sigma-clipped mean of a flat video's frames, less its flat-dark,
scaled to 1. Every frame is divided by it after the dark is taken off [[4](#ref-astrocore-flats-master_flat)]. A sensor's two green
pixels share one scale, so that the flat takes out the small difference between them. The test puts a
known vignette, dust shadows and rings into a capture and checks that dividing by the flat takes them
out; another shows that leaving out the flat-dark leaves an error [[5](#ref-astrocore-test_lucky_flats-test_the_flat_takes_out_vignetting_dust_and_rings)]. A flat from another session
is checked for dust, and a dusty one gives a warning [[6](#ref-astrocore-flats-check)].

**Why.** A flat measures the actual light path, with its own dust and filter, so it corrects what is
there; this is the standard method [[7](#ref-berry2005)]. The alternatives are to model the field, for example by
fitting a smooth surface to the disc, or to leave the field alone. A model can't follow dust shadows, and
on a disc that fills the frame it can't tell the vignette from the Sun's own limb darkening.

## Following the disc, and close-ups on their texture

**The problem.** The stacker has to know where the Sun is in every frame. A whole disc has a sharp limb
to follow. A close-up of the surface has no limb, and its large scales are the vignette and the filter's
unevenness, which don't move with the Sun.

**The method.** A whole disc's limb is measured on a few frames spread through the capture, and the disc is then followed frame by frame by the centre of its lit part [[8](#ref-astrocore-stack-extract_disc)]. A close-up is
aligned on its texture: the frames are high-passed first, so the large scales fixed to the sensor are
taken out, and then cross-correlated as planetary processing does [[9](#ref-astrocore-align-highpass)]. With a ringed vignette fixed
to the sensor and known shifts, the test requires every shift to be found within 0.1 px [[10](#ref-astrocore-test_lucky-test_registration_on_surface_detail)].

**Why.** The granulation and sunspots move with the Sun; the vignette doesn't. Correlating on the
high-passed frames uses what moves. Solar physicists track granulation the same way, by local cross-
correlation [[11](#ref-november1988)]. The alternative of correlating the frames as they are can lock onto the vignette
instead; the test shows high-passing does at least as well [[10](#ref-astrocore-test_lucky-test_registration_on_surface_detail)].

## Finding the limb

**The problem.** Sharpening, limb darkening, the gear check and the crop all need the Sun's centre and
radius, to a fraction of a percent. Part of the disc may be off the frame, or covered by the Moon.

**The method.** The disc is found by RANSAC on the outline of the lit part, then refined by least squares
on the limb found along many directions [[12](#ref-astrocore-disks-fit_limb)]. RANSAC fits a model to the points that agree with it
and ignores the rest [[13](#ref-fischler1981)]. The test requires the radius within 0.4 % and the centre within 0.5 % of
the radius, for a whole Sun, an arc with the centre off the frame, and a Sun larger than the frame
[[14](#ref-astrocore-test_disks-test_the_suns_limb_whole_arc_or_larger_than_the_frame)].

A close-up of the surface has edges too, and a circle can be found on them. So the circle has to divide
surface from sky: nearly everywhere along it, the picture is lit just inside and dark just outside. When the gear
setup gives the image scale, a close-up's circle must also have the Sun's size [[15](#ref-astrocore-disks-limb_edge_share)]. The tests make
surfaces with bright patches, on which at most one in twenty may get a limb, and require that a true limb is kept
under haze of up to 60 % of the light [[16](#ref-astrocore-test_limb_or_surface-surface)].

**Why.** A circle fit to all the outline points would be pulled by sunspots near the limb or by the
Moon's edge; RANSAC leaves those points out. One alternative is the centroid of the lit area, which
fails on an arc or a covered disc. Another is the Hough transform for circles [[17](#ref-duda1972)], which searches a
grid of centres and radii and is slower for the same precision. Comparing the two sides of the circle works
in haze, which a limit on how bright the sky may be doesn't.

## Checking the gear

**The problem.** A wrong gear setup gives a wrong image scale. Everything that uses the scale is then
wrong, and nothing in the picture shows it.

**The method.** The Sun's radius measured in pixels is compared with the radius its distance that day
and the setup's image scale give. More than 10 % apart is a mismatch, and the run pauses with the focal
length the measurement implies [[18](#ref-astrocore-gearcheck-scale_tolerance-3)]. The end-to-end check pauses on a wrong setup and continues
with `--gear-confirmed` [[19](#ref-solarproc-synthetic_check)].

**Why.** The Sun's size is known for every moment from the ephemeris, so it is a ruler in every capture.
The alternative is to trust the headers, which hold no focal length for a camera on a telescope.

## Sharpening

**The problem.** The stack is still blurred by the air and the telescope. Sharpening too much raises the
noise and makes rings at the limb.

**The method.** The blur is measured across the limb, from the width of the edge, as the size of a
Gaussian [[20](#ref-astrocore-sharpen-estimate_psf_sigma)]. The limb darkening is divided out first, since it is no blur. The filter undoes that blur
at each spatial frequency only as far as the stack's signal stands above its noise there, and holds the
limb so that it doesn't ring [[21](#ref-astrocore-sharpen-sharpen_disc)]. The test on a synthetic Sun blurred by 1.5 px requires the measured blur between 1.0 and
2.2 px [[22](#ref-solarproc-test_solarproc-test_blur_measured_without_the_limb_darkening)]; another checks that the limb gets steeper with no dark ring outside it [[23](#ref-astrocore-test_lucky-test_sharpening_undoes_blur_and_holds_the_limb)].

A close-up with no limb has its blur measured from its own detail. The power of a scene's detail falls smoothly
towards finer scales, about as a power of the frequency, and a blur makes it fall ever faster. Both are fitted
where the detail stands clear of the noise, and the result is held between 1 and 4 px. With too little such detail, 1.5 px is
assumed, and the report says so. The test requires blurs of 1.5 to 3.5 px on made-up craters within 25 %
[[24](#ref-astrocore-sharpen-blur_from_detail)].

**Why.** A filter weighted by the signal-to-noise ratio is the Wiener filter's idea: restore what the data
supports and no more [[25](#ref-gonzalez2018-wiener)]. Measuring the blur on the limb fits it to this capture instead of a
fixed guess. In a close-up the detail is all there is to measure: pictures of natural scenes have a power spectrum
close to such a power law [[26](#ref-field1987)], so a faster fall is the blur's. That is less exact than a limb, and so it's used only
without one. The alternatives are an unsharp mask or wavelet sharpening,
as in RegiStax, both set by hand. Iterative deconvolution such as Richardson-Lucy [[27](#ref-richardson1972), [28](#ref-lucy1974)] is
another; it raises the noise as it iterates unless it is stopped or regularised [[29](#ref-starck2002)].

## Limb darkening

**The problem.** The Sun's disc is darker towards its edge, since we see higher, cooler layers there. The
darkening is real, but it can hide the faculae near the limb.

**The method.** The disc's median brightness in rings is fitted with the quadratic law
`I(μ) = I0 (1 − a (1 − μ) − b (1 − μ)²)`, where μ is the cosine of the angle from the disc's centre
[[30](#ref-astrocore-disks-limb_darkening)]. The fit is always reported. `finish.flatten_limb` divides it out from 0 (as it looks) to 1 (an evenly
lit disc). The test fits synthetic Suns with known laws and requires `a` and `b` within 0.05, and a
flattened disc even to 2 % [[31](#ref-astrocore-test_disks-test_limb_darkening_and_flattening)].

**Why.** The quadratic law is a common fit to measured solar limb darkening [[32](#ref-neckel1994)]. Medians in rings
are not moved by sunspots and faculae. The alternatives are a radial gradient drawn by hand, or a
higher-order polynomial, which follows the noise near the limb.

## Contrast and colour

**The method.** The detail at the scale of the granules and above is raised by `finish.contrast`, kept off
the limb so that the step there doesn't ring [[33](#ref-solarproc-finish-tone)]. The colour is grey, a fixed warm tint, or the
camera's own.

Black is the sky. A close-up without a limb has none, so there black is the darkest part of a spot, and the granulation
keeps nearly all of its contrast: a spot's parts share the lowest three tenths of the scale. The test requires a penumbra at 75 % of
the surface's brightness to come out between the umbra and the surface, and a surface without spots to stay as it is
[[34](#ref-solarproc-finish-spots)].

**Why.** White light through a solar filter has no colour of its own worth keeping: the filter sets it.
So grey is the default, and the tint is a choice for those who want the Sun to look warm.

## H-alpha and Ca-K

**The method.** A narrowband Sun is two subjects: the chromosphere on the disc, and the prominences beyond
the limb, a few percent as bright. The disc gets its own stretch: part of its limb darkening divided out, the
detail at the chromosphere's scale raised, black at the sky and white at the disc's brightest. Beyond the
limb, what every direction shares at each distance from it (the sky, and the limb's glow spread by the
seeing) is taken off, so only what stands out at some angles is left; that is scaled so the brightest
prominence reaches a set share of the disc's white, and what is within three noise of the sky stays black.
The two are blended across a band two blur widths wide at the limb. The colour is a brightness ramp per
channel: red, then orange and yellow for H-alpha; violet-blue for Ca-K. The inverted picture turns the disc
negative and leaves the prominences as they are [[35](#ref-solarproc-narrowband)]. The tests draw a mottled disc with a
dark filament and three prominences at 3 to 6 % of the disc: each must come out well above a black sky,
where one stretch for both leaves them nearly black, the filament must stay dark and turn bright in the
inverted picture, the limb must show no ring, and a flat must even an etalon's field that is a third brighter
on one side [[35](#ref-solarproc-narrowband)].

**Why.** One curve can show either the disc or the prominences, not both: prominences bright enough to see
burn the disc out. Stretching them apart and joining them at the limb is what observers do by hand with two
exposures or two layers. The inverted view is a common way to show the chromosphere's texture in relief.

## Which way is north

**The problem.** Which way north lies in a frame depends on how the camera sat on the telescope, which
nothing in the frame records. A solar frame has no stars to plate-solve.

**The method.** With `finish.camera_pa_deg`, the camera's angle is given. Otherwise, with the mount's
tracking off, the disc drifts due west across the frames, and the direction of that drift gives north
[[36](#ref-astrocore-orient)]. A star diagonal's mirror image is turned back first. For the Sun's own north, the picture is
then turned by the position angle of its axis, P, from the ephemeris [[37](#ref-astrocore-sunmoon-2)]. The test checks north from a
known drift within 0.5° [[38](#ref-astrocore-test_lucky_sun-test_north_from_drift_and_camera_angle)], and the end-to-end check requires the turn within 3° of −P [[39](#ref-solarproc-synthetic_check-2)].

**Why.** The drift is in every untracked capture and needs no extra input. Plate solving, which finds
north on the night sky, has no stars to use here [[7](#ref-berry2005)]. With tracking on, the disc barely moves, so no
direction is guessed and the picture stays as shot, with a warning.

## Sunspots

**The problem.** A sunspot count is only worth keeping if it is made the same way each time. It has to tell
a spot from the granulation's dark lanes and from the dark limb. Each group's place on the Sun shifts with
the Sun's tilt toward us (B0) and its turn (L0), not only with where it sits in the picture.

**The method.** The photosphere is taken from the stack itself: the median of each ring about the disc's
centre, which the spots barely move, times a smooth correction for light that is uneven across the disc
[[40](#ref-solarproc-spots-photosphere_ratio)]. The stack is lightly smoothed to the size of a granule, then
divided by it. What is darker than 86 % of the photosphere is a spot (lower on a mottled disc: five times
the photosphere's own spread below it), and what is darker than 55 % is an umbra. Each umbra counts as a
spot, and so does a pore with none. Spots within 10° of each other on the Sun, one after another, form a
group. The relative sunspot number is R = 10 × groups + spots, with no observer's factor
[[41](#ref-clette2014)]. The outer 5 % of the radius is left out.

With the picture turned to the Sun's north, each group's latitude, Carrington longitude and distance from
the central meridian follow from where it sits on the disc and the ephemeris's B0 and L0
[[42](#ref-solarproc-spots-heliographic), [43](#ref-thompson2006), [44](#ref-meeus1998-ch29)]. Areas are in millionths of the
visible hemisphere, corrected for foreshortening. The test puts three groups at known places on a made-up
Sun and finds them, their four spots and R = 34, each group within 2° of where it was put
[[45](#ref-solarproc-test_spots-test_spots_groups_and_positions)]. A made-up Sun with no spots gives
none [[46](#ref-solarproc-test_spots-test_a_spotless_sun_and_no_limb)].

**Why.** Ring medians follow the limb darkening without assuming its law, and they ignore the spots.
Fixed levels below the photosphere make counts from different nights comparable. Without the Sun's north
or the capture time, the groups are given only by where they sit on the disc, so no position is guessed.

## A finish others can teach

**The problem.** A good hand-made picture of the Sun shows how strongly someone likes it sharpened and how
much contrast they give the spots and granulation. Those choices are hard to write down as settings.

**The method.** `solarproc fit` takes the stack and the picture made from it by hand, finds where the
picture sits on the stack, and runs solarproc's own finish many times [[47](#ref-solarproc-teach-fit_pair)]. It
searches the sharpening strength and cut-off, the limb flattening, the contrast and the gamma for the
settings whose picture is closest to the hand-made one on the disc. The closeness is the rms difference of
the brightness after matching the middle tone, as a share of the hand-made picture's own contrast. The
search is a bounded pattern search, as planetproc's `fit` uses [[48](#ref-planetproc-reference)]. Pairs are
averaged for each kind of light, strengths as ratios. The test finishes a made-up Sun with known settings,
crops it and fits it: the difference falls from over half the picture's contrast with the defaults to
under a tenth [[49](#ref-solarproc-test_teach-test_the_fit_reproduces_the_hand_made_look)].

**Why.** The finished picture is what the person judged, so the fit matches pictures rather than asking
for numbers. Sharpening and contrast both raise the detail, so several settings can give much the same
picture; the fit keeps whichever it reaches first, which is why it reports the difference it reached and
not a claim that these were the settings used.

## Mosaics

**The problem.** A close-up shows more detail than a whole disc, but only part of the Sun.

**The method.** The panels are aligned on their overlaps, by shift and rotation. Every panel's place is
solved from all the pairs at once by weighted least squares. A gain and offset match their
brightness, and the seams are blended [[50](#ref-astrocore-mosaic-2)]. Where the panels' detail matches well, the gain is the fitted one. Where it
doesn't, because of noise, seeing or changes on the Sun between them, the gain comes from their levels instead
[[51](#ref-astrocore-mosaic-pair_gain)]. The assembled disc is checked against the Sun's size from
the ephemeris. What the panels don't cover is filled smoothly from their edges while the picture is
finished, and emptied again afterwards [[52](#ref-astrocore-mosaic-fill_outside)]. The tests require the panels' places within 0.3 px and the seams' brightness steps under
1 % after matching [[53](#ref-astrocore-test_mosaic-test_moon_poses_seams_and_disc)].

**Why.** Where a mosaic ends on the surface, the step to the empty outside is no edge of the Sun. Sharpened as one, it
gives a bright rim. Cutting a border off would lose some of the picture.

A fitted gain is too small when the two panels differ in detail, and the panel would come out flat. The true
gain lies between the slope of one panel on the other and that of the reverse fit [[54](#ref-erickson1993)], so the ratio of the
levels is used only within those two. The tests require the gain within 5 % with as much unshared detail as shared.

Solving all the pairs at once spreads the error, where chaining panel to panel adds it up; this
is the global registration of image stitching [[55](#ref-szeliski2006)]. The multi-band blend joins panels of different
sharpness without a visible seam [[56](#ref-burt1983)]. The alternative is to feather the seams only, which the test
shows agrees closely on well-matched panels [[57](#ref-astrocore-test_mosaic-test_feather_and_multiband_agree)].

## A session's time-lapse

**The problem.** Prominences, filaments and active regions change in minutes, and a series of whole-disc
captures shows them change only if the disc stays put from one picture to the next.

**The method.** After a run, whole-disc captures through the same filter and camera, each starting within
30 minutes of the one before, are a session when there are at least three. Each capture's finished
picture is placed on the middle one's: its limb is found, and the picture is moved and scaled so the two
discs coincide. Its brightness is matched on the middle of the disc, so the animation doesn't flicker. The
frames go into `finished/timelapse.gif` and `details/frames/` [[58](#ref-solarproc-timelapse)]. The test places three captures, nudged
by several pixels, to within a few tenths of a pixel [[58](#ref-solarproc-timelapse)].

**Why.** The finished pictures are already turned to the Sun's north, so only the position and a small
change of size are left. The Sun turns about half a degree in an hour, which is too little to undo
within a session.

## The Sun's rotation, across days

**The problem.** The Sun turns about 13 degrees a day, so spots and filaments cross the disc in about two
weeks. A whole-disc capture a day shows that, if the days' pictures line up.

**The method.** After a run, every whole-disc capture's newest result in the library is read. Those through the
same filter and camera, turned to the Sun's north, give one picture a day: the day's middle capture. Days
at most three apart make a series, and a series of at least three days that holds one of the run's own
captures is placed and animated as a session is, into `rotation_processed-…/` beside the date folders
[[59](#ref-solarproc-rotation)]. The test takes three days' captures, the spot moved across the disc each
day, and gets one time-lapse of three frames a day apart [[59](#ref-solarproc-rotation)].

**Why.** A picture turned to the Sun's north has the Sun's axis straight up whatever the date, so a day's
picture differs from the next only by where the disc sits, its size (the Earth's distance changes it by
about 3 % over the year) and the rotation itself, which is what the animation shows. A picture left
as shot, or turned to celestial north, has the axis at an angle that changes through the year, so it is
left out. A series is made again only when a run adds to it, so runs on other targets don't repeat it.

## Eclipses

**The problem.** During an eclipse the Moon covers part of the Sun. A stack and a limb fit that don't know
this go wrong, and eclipse captures want their own results: the phase composite and the corona.

**The method.** A capture is handed to eclipse processing when it falls between first and last contact
where it was taken, from the frames' GPS or your site [[60](#ref-astrocore-disctool-eclipse_of)]. The contacts come from the built-in
ephemeris [[37](#ref-astrocore-sunmoon-2), [61](#ref-espenak2006)]. A capture also counts when its GPS puts it where an eclipse was seen within
17 hours, or its folder is named for a solar eclipse within 17 hours of one. The tests check the windows
and the hand-off [[62](#ref-astrocore-test_lucky_sun-test_eclipse_windows-2)].

**Why.** A camera's clock is often set to the home time zone on a trip, so a strict window at the place
could miss a real eclipse. 17 hours is eclipse processing's own window, wide enough for a clock left on
another time zone; the width is a judgement. The
alternative, asking you to sort eclipse captures by hand, is what the hands-off tools set out to avoid.

## Capture advice: sampling

**The method.** The focal ratio is compared with the pixel size: 3 to 5 times the pixel size in
micrometres samples best [[63](#ref-astrocore-advisor-capture_advice)]. It only advises.

**Why.** Sampling theory asks for at least two samples across the finest detail the telescope passes
[[64](#ref-shannon1949)]; the range is a judgement that leaves room for the seeing.

## References

1. <a id="ref-fried1978"></a>D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658, [doi:10.1364/JOSA.68.001651](https://doi.org/10.1364/JOSA.68.001651).
2. <a id="ref-law2006"></a>N. M. Law, C. D. Mackay and J. E. Baldwin (2006), "Lucky imaging: high angular resolution imaging in the visible from the ground", *Astronomy & Astrophysics* 446(2), 739-745, [doi:10.1051/0004-6361:20053695](https://doi.org/10.1051/0004-6361:20053695).
3. <a id="ref-astrocore-stack-7"></a>Code: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py). Test: [`astrocore/tests/test_lucky_sun.py, test_whole_sun_extracted_followed_and_stacked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L33).
4. <a id="ref-astrocore-flats-master_flat"></a>Code: [`astrocore/lucky/flats.py, master_flat`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/flats.py#L104) and [`astrocore/lucky/flats.py, attach`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/flats.py#L140).
5. <a id="ref-astrocore-test_lucky_flats-test_the_flat_takes_out_vignetting_dust_and_rings"></a>Tests: [`astrocore/tests/test_lucky_flats.py, test_the_flat_takes_out_vignetting_dust_and_rings`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_flats.py#L83); [`astrocore/tests/test_lucky_flats.py, test_the_flat_dark_matters`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_flats.py#L132).
6. <a id="ref-astrocore-flats-check"></a>Code: [`astrocore/lucky/flats.py, check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/flats.py#L258). Test: [`astrocore/tests/test_calcheck.py, test_lucky_flat_check_from_a_match`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_calcheck.py#L174).
7. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
8. <a id="ref-astrocore-stack-extract_disc"></a>Code: [`astrocore/lucky/stack.py, extract_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L158). Test: [`astrocore/tests/test_lucky_sun.py, test_whole_sun_extracted_followed_and_stacked`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L33).
9. <a id="ref-astrocore-align-highpass"></a>Code: [`astrocore/lucky/align.py, highpass`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/align.py#L43) and [`astrocore/lucky/stack.py, extract_surface`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/stack.py#L83).
10. <a id="ref-astrocore-test_lucky-test_registration_on_surface_detail"></a>Test: [`astrocore/tests/test_lucky.py, test_registration_on_surface_detail`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L332).
11. <a id="ref-november1988"></a>L. J. November and G. W. Simon (1988), "Precise proper-motion measurement of solar granulation", *The Astrophysical Journal* 333, 427-442, [doi:10.1086/166758](https://doi.org/10.1086/166758).
12. <a id="ref-astrocore-disks-fit_limb"></a>Code: [`astrocore/disks.py, fit_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/disks.py#L405).
13. <a id="ref-fischler1981"></a>M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
14. <a id="ref-astrocore-test_disks-test_the_suns_limb_whole_arc_or_larger_than_the_frame"></a>Test: [`astrocore/tests/test_disks.py, test_the_suns_limb_whole_arc_or_larger_than_the_frame`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_disks.py#L50).
15. <a id="ref-astrocore-disks-limb_edge_share"></a>Code: [`astrocore/disks.py, limb_edge_share`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/disks.py#L462) and [`astrocore/lucky/disctool.py, _close_up_radius`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/lucky/disctool.py#L954).
16. <a id="ref-astrocore-test_limb_or_surface-surface"></a>Tests: [`astrocore/tests/test_limb_or_surface.py, test_a_surface_has_no_limb`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L68); [`astrocore/tests/test_limb_or_surface.py, test_a_real_limb_is_kept_in_any_haze`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L80).
17. <a id="ref-duda1972"></a>R. O. Duda and P. E. Hart (1972), "Use of the Hough transformation to detect lines and curves in pictures", *Communications of the ACM* 15(1), 11-15, [doi:10.1145/361237.361242](https://doi.org/10.1145/361237.361242).
18. <a id="ref-astrocore-gearcheck-scale_tolerance-3"></a>Code: [`astrocore/lucky/gearcheck.py, SCALE_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L32) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/gearcheck.py#L253). Test: [`astrocore/tests/test_lucky_sun.py, test_disc_check_against_the_ephemeris`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L162).
19. <a id="ref-solarproc-synthetic_check"></a>Test: [`solarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py#L217).
20. <a id="ref-astrocore-sharpen-estimate_psf_sigma"></a>Code: [`astrocore/lucky/sharpen.py, estimate_psf_sigma`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sharpen.py#L21).
21. <a id="ref-astrocore-sharpen-sharpen_disc"></a>Code: [`astrocore/lucky/sharpen.py, sharpen_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sharpen.py#L89), [`astrocore/lucky/sharpen.py, signal_weight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sharpen.py#L172) and [`astrocore/lucky/sharpen.py, hold_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sharpen.py#L196).
22. <a id="ref-solarproc-test_solarproc-test_blur_measured_without_the_limb_darkening"></a>Test: [`solarproc/tests/test_solarproc.py, test_blur_measured_without_the_limb_darkening`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L56).
23. <a id="ref-astrocore-test_lucky-test_sharpening_undoes_blur_and_holds_the_limb"></a>Test: [`astrocore/tests/test_lucky.py, test_sharpening_undoes_blur_and_holds_the_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky.py#L138).
24. <a id="ref-astrocore-sharpen-blur_from_detail"></a>Code: [`astrocore/lucky/sharpen.py, blur_from_detail`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/lucky/sharpen.py#L72). Tests: [`astrocore/tests/test_limb_or_surface.py, test_the_blur_is_measured_from_the_detail`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L110); [`astrocore/tests/test_limb_or_surface.py, test_no_blur_is_read_from_noise`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L120).
25. <a id="ref-gonzalez2018-wiener"></a>R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering.
26. <a id="ref-field1987"></a>D. J. Field (1987), "Relations between the statistics of natural images and the response properties of cortical cells", *Journal of the Optical Society of America A* 4(12), 2379-2394, [doi:10.1364/JOSAA.4.002379](https://doi.org/10.1364/JOSAA.4.002379).
27. <a id="ref-richardson1972"></a>W. H. Richardson (1972), "Bayesian-based iterative method of image restoration", *Journal of the Optical Society of America* 62(1), 55-59, [doi:10.1364/JOSA.62.000055](https://doi.org/10.1364/JOSA.62.000055).
28. <a id="ref-lucy1974"></a>L. B. Lucy (1974), "An iterative technique for the rectification of observed distributions", *The Astronomical Journal* 79(6), 745-754, [doi:10.1086/111605](https://doi.org/10.1086/111605).
29. <a id="ref-starck2002"></a>J.-L. Starck, E. Pantin and F. Murtagh (2002), "Deconvolution in astronomy: a review", *Publications of the Astronomical Society of the Pacific* 114, 1051-1069, [doi:10.1086/342606](https://doi.org/10.1086/342606).
30. <a id="ref-astrocore-disks-limb_darkening"></a>Code: [`astrocore/disks.py, limb_darkening`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/disks.py#L482) and [`solarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/finish.py#L77).
31. <a id="ref-astrocore-test_disks-test_limb_darkening_and_flattening"></a>Tests: [`astrocore/tests/test_disks.py, test_limb_darkening_and_flattening`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_disks.py#L83); [`solarproc/tests/test_solarproc.py, test_limb_darkening_kept_or_flattened`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L44).
32. <a id="ref-neckel1994"></a>H. Neckel and D. Labs (1994), "Solar limb darkening 1986-1990 (λλ 303 to 1099 nm)", *Solar Physics* 153, 91-114, [doi:10.1007/BF00712494](https://doi.org/10.1007/BF00712494).
33. <a id="ref-solarproc-finish-tone"></a>Code: [`solarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/finish.py#L77). Test: [`solarproc/tests/test_solarproc.py, test_crop_rotation_and_colour`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_solarproc.py#L62).
34. <a id="ref-solarproc-finish-spots"></a>Code: [`solarproc/finish.py, _spots_in_view`](https://github.com/mayersjd/AstroProc/blob/fe49b7543851ec43d1c9ad7ee5b5a45cef4c5e16/_tools/solarproc/solarproc/finish.py#L142). Test: [`solarproc/tests/test_surface_spots.py`](https://github.com/mayersjd/AstroProc/blob/fe49b7543851ec43d1c9ad7ee5b5a45cef4c5e16/_tools/solarproc/tests/test_surface_spots.py).
35. <a id="ref-solarproc-narrowband"></a>Code: [`solarproc/narrowband.py, disc_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L41), [`limb_layer`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L67), [`join`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L114) and [`colourise`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/narrowband.py#L124). Tests: [`solarproc/tests/test_narrowband.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_narrowband.py) and [`solarproc/tests/halpha_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/halpha_check.py).
36. <a id="ref-astrocore-orient"></a>Code: [`astrocore/lucky/orient.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/orient.py) and [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L552).
37. <a id="ref-astrocore-sunmoon-2"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 25, 29, 32 and 47. Code: [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py). Test: [`astrocore/tests/test_sunmoon.py, test_sun_disc_example_29a`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sunmoon.py#L68).
38. <a id="ref-astrocore-test_lucky_sun-test_north_from_drift_and_camera_angle"></a>Test: [`astrocore/tests/test_lucky_sun.py, test_north_from_drift_and_camera_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L178).
39. <a id="ref-solarproc-synthetic_check-2"></a>Test: [`solarproc/tests/synthetic_check.py, the turn to the Sun's north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py#L159).
40. <a id="ref-solarproc-spots-photosphere_ratio"></a>Code: [`solarproc/spots.py, photosphere_ratio`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/spots.py#L43) and [`solarproc/spots.py, find_spots`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/spots.py#L102).
41. <a id="ref-clette2014"></a>F. Clette, L. Svalgaard, J. M. Vaquero and E. W. Cliver (2014), "Revisiting the Sunspot Number. A 400-Year Perspective on the Solar Cycle", *Space Science Reviews* 186, 35-103, [doi:10.1007/s11214-014-0074-2](https://doi.org/10.1007/s11214-014-0074-2).
42. <a id="ref-solarproc-spots-heliographic"></a>Code: [`solarproc/spots.py, heliographic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/spots.py#L133). Test: [`solarproc/tests/test_spots.py, test_heliographic_is_the_inverse_of_the_projection`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_spots.py#L39).
43. <a id="ref-thompson2006"></a>W. T. Thompson (2006), "Coordinate systems for solar image data", *Astronomy & Astrophysics* 449(2), 791-803, [doi:10.1051/0004-6361:20054262](https://doi.org/10.1051/0004-6361:20054262).
44. <a id="ref-meeus1998-ch29"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 29, ephemeris for physical observations of the Sun (P, B0 and L0).
45. <a id="ref-solarproc-test_spots-test_spots_groups_and_positions"></a>Test: [`solarproc/tests/test_spots.py, test_spots_groups_and_positions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_spots.py#L50).
46. <a id="ref-solarproc-test_spots-test_a_spotless_sun_and_no_limb"></a>Test: [`solarproc/tests/test_spots.py, test_a_spotless_sun_and_no_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_spots.py#L64).
47. <a id="ref-solarproc-teach-fit_pair"></a>Code: [`solarproc/teach.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/teach.py#L51), [`astrocore/lucky/teach.py, fit_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L231) and [`astrocore/lucky/teach.py, with_reference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L267). Test: [`solarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_teach.py#L52).
48. <a id="ref-planetproc-reference"></a>Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/reference.py). Test: [`planetproc/tests/test_reference.py`, `test_builtin_reference_and_resolve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L69).
49. <a id="ref-solarproc-test_teach-test_the_fit_reproduces_the_hand_made_look"></a>Test: [`solarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_teach.py#L52).
50. <a id="ref-astrocore-mosaic-2"></a>Code: [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/mosaic.py).
51. <a id="ref-astrocore-mosaic-pair_gain"></a>Code: [`astrocore/mosaic.py, pair_gain`](https://github.com/mayersjd/AstroProc/blob/e82c5a89b7ae889d3663c283ef51e09034149fd5/_tools/astrocore/astrocore/mosaic.py#L581). Tests: [`astrocore/tests/test_mosaic.py, test_a_panel_keeps_its_contrast_when_the_detail_differs`](https://github.com/mayersjd/AstroProc/blob/e82c5a89b7ae889d3663c283ef51e09034149fd5/_tools/astrocore/tests/test_mosaic.py#L288) and [`test_an_offset_is_told_from_a_gain_where_the_panels_match`](https://github.com/mayersjd/AstroProc/blob/e82c5a89b7ae889d3663c283ef51e09034149fd5/_tools/astrocore/tests/test_mosaic.py#L300).
52. <a id="ref-astrocore-mosaic-fill_outside"></a>Code: [`astrocore/mosaic.py, fill_outside`](https://github.com/mayersjd/AstroProc/blob/8c099a31c762bef6b998422ab41533dab28ecc00/_tools/astrocore/astrocore/mosaic.py#L881) and [`astrocore/lucky/disctool.py, only_covered`](https://github.com/mayersjd/AstroProc/blob/8c099a31c762bef6b998422ab41533dab28ecc00/_tools/astrocore/astrocore/lucky/disctool.py#L881). Test: [`solarproc/tests/test_mosaic_edge.py`](https://github.com/mayersjd/AstroProc/blob/8c099a31c762bef6b998422ab41533dab28ecc00/_tools/solarproc/tests/test_mosaic_edge.py#L33).
53. <a id="ref-astrocore-test_mosaic-test_moon_poses_seams_and_disc"></a>Test: [`astrocore/tests/test_mosaic.py, test_moon_poses_seams_and_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_mosaic.py#L116).
54. <a id="ref-erickson1993"></a>T. Erickson (1993), "Restricting regression slopes in the errors-in-variables model by bounding the error correlation", *Econometrica* 61(4), 959-969, [bls.gov/pir/journal/et02.pdf](https://www.bls.gov/pir/journal/et02.pdf).
55. <a id="ref-szeliski2006"></a>R. Szeliski (2006), "Image alignment and stitching: a tutorial", *Foundations and Trends in Computer Graphics and Vision* 2(1), 1-104, [doi:10.1561/0600000009](https://doi.org/10.1561/0600000009).
56. <a id="ref-burt1983"></a>P. J. Burt and E. H. Adelson (1983), "A multiresolution spline with application to image mosaics", *ACM Transactions on Graphics* 2(4), 217-236, [doi:10.1145/245.247](https://doi.org/10.1145/245.247).
57. <a id="ref-astrocore-test_mosaic-test_feather_and_multiband_agree"></a>Test: [`astrocore/tests/test_mosaic.py, test_feather_and_multiband_agree`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_mosaic.py#L144).
58. <a id="ref-solarproc-timelapse"></a>Code: [`solarproc/timelapse.py, sessions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/timelapse.py#L55), [`align`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/timelapse.py#L112) and [`run_auto`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/timelapse.py#L260). Tests: [`solarproc/tests/test_timelapse.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_timelapse.py) and [`solarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py), step 4b.
59. <a id="ref-solarproc-rotation"></a>Code: [`solarproc/timelapse.py, days_runs`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/timelapse.py#L185) and [`run_days`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/solarproc/timelapse.py#L226). Tests: [`solarproc/tests/test_timelapse.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/test_timelapse.py) and [`solarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/solarproc/tests/synthetic_check.py), step 4c.
60. <a id="ref-astrocore-disctool-eclipse_of"></a>Code: [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L192) and [`astrocore/sunmoon.py, NEAR_ECLIPSE_H`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L945).
61. <a id="ref-espenak2006"></a>F. Espenak and J. Meeus (2006), *Five Millennium Canon of Solar Eclipses: −1999 to +3000*, NASA/TP-2006-214141, [NTRS 20070003587](https://ntrs.nasa.gov/citations/20070003587).
62. <a id="ref-astrocore-test_lucky_sun-test_eclipse_windows-2"></a>Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L211); [`astrocore/tests/test_lucky_sun.py, test_eclipse_near`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L223); [`astrocore/tests/test_lucky_sun.py, test_eclipse_handoff_away_from_the_saved_site`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L248).
63. <a id="ref-astrocore-advisor-capture_advice"></a>Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L746). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_advisor.py#L63).
64. <a id="ref-shannon1949"></a>C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
