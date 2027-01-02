# How lunar processing works

This page explains what lunar processing does at each step, why it does it that way, and what else could
have been done. Each method states the problem it solves, the reason for the choice, and the main
alternatives, with references. A claim about AstroProc's own results cites the test that checks it, on
synthetic captures with a known answer. How to run the tool is in [its guide](README.md).

Lunar processing shares most of its work with solar processing, in astrocore. These steps are the same,
and are explained on [How solar processing works](../solarproc/HOW-IT-WORKS.md):

- [lucky imaging](../solarproc/HOW-IT-WORKS.md#lucky-imaging), with planetary processing's stacker;
- [calibration and flats](../solarproc/HOW-IT-WORKS.md#calibration-and-flats);
- [close-ups aligned on their texture](../solarproc/HOW-IT-WORKS.md#following-the-disc-and-close-ups-on-their-texture),
  the craters here;
- [checking the gear](../solarproc/HOW-IT-WORKS.md#checking-the-gear) against the disc's size;
- [mosaics](../solarproc/HOW-IT-WORKS.md#mosaics);
- [capture advice on sampling](../solarproc/HOW-IT-WORKS.md#capture-advice-sampling).

What is the Moon's own is below.

## Finding the Moon at any phase

**The problem.** The Moon is a whole disc only at full. Otherwise the lit part is bounded by the bright
limb on one side and the terminator on the other. The terminator is soft and curved, and a circle fitted
to the whole outline goes wrong.

**The method.** The circle is fitted by RANSAC to the sharp edges only, with the whole lit part inside it,
then refined on the directions where the limb itself is lit and in the frame [[1](#ref-astrocore-disks-fit_limb), [2](#ref-fischler1981)]. The test
requires the radius within 0.5 % at phases from nearly full to a thin crescent [[3](#ref-astrocore-test_disks-test_the_moon_at_any_phase)].
Near the poles, mountains and long shadows at the edge offer a small circle through the ground instead. As for the
[Sun](../solarproc/HOW-IT-WORKS.md#finding-the-limb), a circle counts only where it divides surface from sky [[4](#ref-astrocore-disks-limb_edge_share)]. On made-up edges of that
kind, the tests allow one such circle in twenty [[5](#ref-astrocore-test_limb_or_surface-uneven)].

**Why.** The bright limb is the only part of the outline on the Moon's true circle. The alternative is the
two-arc fit that eclipse processing uses for the Moon over the Sun. It takes a crescent's terminator for
an eclipsing body, and its radius drifts outwards; the test shows that failure next to the fit used here
[[6](#ref-astrocore-test_disks-test_the_old_fit_drifts_on_a_crescent_and_calls_its_terminator_a_moon)].

## Sharpening on the lit limb

**The problem.** The blur is measured across the limb, as for the Sun. But the Moon's dark limb and its
terminator are edges too, and they are soft for reasons that have nothing to do with the blur.

**The method.** The blur is measured only on the part of the limb within a few pixels of the lit part
[[7](#ref-lunarproc-finish-lit_limb)], then undone as far as the noise allows, as solar processing does
([Sharpening](../solarproc/HOW-IT-WORKS.md#sharpening)). On a synthetic Moon blurred by 1.6 px, the test
requires the blur measured on the lit limb within 0.45 px of it [[8](#ref-astrocore-test_lucky_moon-test_psf_measured_on_the_lit_limb_only)]. A close-up
without a limb has it measured from its detail instead [[9](#ref-astrocore-sharpen-blur_from_detail)].

**Why.** Measuring on the whole edge would mix in the terminator's soft shading and overestimate the blur,
which would then oversharpen. The lit limb is a true edge of the Moon's disc, blurred only by the air and
the telescope.

## Lifting the terminator

**The problem.** The Moon's surface is lit most brightly near the bright limb and falls off to almost
nothing at the terminator. The craters near the terminator, with their long shadows, are often the most
detailed part of the picture, and they end up nearly black.

**The method.** The brightness is split, on a log scale, into its slow change across the disc and the
detail on top of it. The slow change is lifted by `finish.terminator_lift`, from 0 to 1, up to 30 times at
most, and the detail is kept [[10](#ref-lunarproc-finish-tone)]. The lift fades out below the lit part, so the night side and the sky
stay dark. The test requires a lift of more than 2 times where the ground is dimmest, a wider spread of brightness on
the lit ground, and the night side left under 5 % of white [[11](#ref-lunarproc-test_lunarproc-test_terminator_lift_brings_up_the_dim_ground)].

**Why.** On a log scale, the slow change is the light falling on the ground, and the detail is the
ground's own shading. Lifting one and keeping the other is the base-and-detail split that tone mapping
uses for high-dynamic-range pictures [[12](#ref-durand2002)]. The alternatives are a global curve, such as a stronger gamma, which
lifts the shadows inside the craters as much as the ground and flattens them; or several exposures merged,
which needs captures taken for it.

## The mineral Moon

**The problem.** The Moon's colours are real but faint: the titanium-rich maria lean blue and other ground
leans orange-brown, by a few percent [[13](#ref-charette1974)]. Raising the saturation shows them, but raises the colour
noise and any coloured fringe just as much.

**The method.** The steps go in an order that keeps those down [[14](#ref-astrocore-colour)]:

1. Red and blue are aligned onto green to a fraction of a pixel, since the air's dispersion leaves them
   apart and saturation would turn that into coloured rims.
2. Each channel is scaled so that the Moon's median colour is grey.
3. The picture is split into brightness and colour ratios, and the ratios are smoothed, wider than the
   detail, so the colour noise goes while the brightness keeps every detail.
4. The ratios' distance from grey is multiplied by `finish.saturation`.

The test requires the colour raised more than 2.5 times while its noise rises less than 2 times, and the
brightness unchanged within 2 % [[15](#ref-astrocore-test_lucky_moon-test_mineral_raises_colour_keeps_brightness)].

**Why.** The eye takes detail from brightness and much less from colour, so colour can be smoothed where
brightness can't. That is also the idea behind LRGB imaging [[16](#ref-berry2005)]. The alternative, raising the
saturation of the picture as it is, raises the colour noise as much as the colour.

## Colour from a mono camera

**The problem.** A mono camera behind a filter wheel takes the Moon once per filter, minutes apart. On an
alt-az mount the field turns between them, and each stack has its own small warp from its alignment points.
Laid on top of each other as they are, the channels give coloured fringes on every crater rim.

**The method.** Each channel is turned and shifted onto the luminance, else green, found on the detail as
mosaic panels are. What is left is taken out by a smoothed optical flow (OpenCV's dense inverse search)
[[17](#ref-astrocore-lrgb-register), [18](#ref-kroeger2016)]. With a luminance, the brightness and detail are the luminance's and the colour comes from
red, green and blue. The test turns the channels by known angles and requires the angles within 0.1° and
the channels within 0.1 px after alignment [[19](#ref-astrocore-test_lucky_moon-test_register_and_combine_lrgb)].

**Why.** A turn and a shift take out the large motion, which the flow could follow only poorly. The flow,
smoothed over 8 px, takes out only a slow warp, not the detail. The alternative of shifting the channels
only, as for a single colour capture, leaves the field rotation in.

## Which way is north

**The problem.** As for the Sun, nothing in a frame says which way north lies. The Moon has two more
difficulties: it moves among the stars by about its own width an hour, and with the mount tracking there
is no drift at all.

**The method.** With the camera's angle given, that is used. Otherwise, with tracking off, the disc's drift
gives west, corrected for the Moon's own motion, which turns the drift by about a degree [[20](#ref-astrocore-orient-drift_offset_deg)]. Failing
that, the lit side gives north: the bright limb's position angle comes from the ephemeris, and the lit part
lies towards it [[21](#ref-astrocore-orient-north_from_bright_limb), [22](#ref-astrocore-sunmoon-moon_disc)]. At full there is no lit side to read, and none is guessed. The tests
require the Moon's drift offset between 0.1° and 3°, and north from the lit side within 3° [[23](#ref-astrocore-test_lucky_moon-test_drift_offset_moon_and_sun)].

With only part of the disc in the frame, where the lit part lies says more about the frame than about the
Sun. So the lit part is predicted for the phase, in the part of the disc that the frame holds, turned to every angle, and
compared with the lit part found. The best angle counts only when the two agree well and no other does about as
well; otherwise the picture is left as shot. The test requires north within 15° at four phases, and none from a patch
that is lit all over or from the night side [[24](#ref-astrocore-orient-north_from_lit_part)].

**Why.** The drift is the most direct measure, and the lit side works with any mount. Plate solving has
no stars to use, as for the Sun. Matching the whole lit part uses the terminator as well as the limb, where the
direction to its centre, which is enough for a whole disc, is off by tens of degrees for a part.

## Phase, libration and colongitude

**The method.** The phase, the bright limb's position angle, libration and the colongitude come from the
built-in ephemeris, as seen from your site, from Meeus's chapters on the Moon [[22](#ref-astrocore-sunmoon-moon_disc)]. The test requires
Meeus's own worked examples to within their printed precision [[25](#ref-astrocore-test_sunmoon-test_moon_disc_examples_48a_53a)]. The lit share of the disc is also
measured; when it differs from the ephemeris's by more than 15 % of the disc, a warning asks whether the capture's time
is right [[26](#ref-lunarproc-pipeline)].

**Why.** These numbers are what an observer records with a lunar picture, and the time is all they need.
A wrong camera clock is a common error, and the lit share catches it from the picture alone.

## The named features near the terminator

**The method.** The report lists the largest named features that the Sun has just risen or is about to set on:
those with the Sun between 1 deg below and `labels.sun_max_deg` (10 deg) above their horizon, on the side of the
Moon turned to us. The Sun's altitude over a point follows from the colongitude and the Sun's selenographic
latitude, and the libration says which side faces us [[27](#ref-lunarproc-labels), [28](#ref-meeus1998-ch53)]. The features come from a
bundled list of 1,367: the IAU's named craters of 20 km or more (not the lettered satellite craters), the maria,
mountain ranges, valleys and the like, with their positions and sizes [[29](#ref-mcdowell-lunar), [30](#ref-andersson1982), [31](#ref-usgs-gazetteer)].
The list and these sums are astrocore's, which
astroplan's `moon` uses to say when a feature will be well lit. With `labels.picture`, `final_labels.jpg` names them on the finished picture of a whole disc turned to the Moon's
or the sky's north: each is placed by an orthographic view from the libration's point, turned by the axis's
position angle for the sky's north; a crater is ringed at its size, and a name that would cover another is left
off [[27](#ref-lunarproc-labels)]. The tests check the Sun's altitude at first quarter, that first quarter lists only
features at sunrise near the central meridian and last quarter only at sunset, and that each mark lands where its
feature is [[27](#ref-lunarproc-labels)].

**Why.** Low sun is where the Moon shows its relief, so these are the features worth looking at in that
night's picture, and their names are what an observer writes down with it.

## Lunar eclipses

**The method.** A capture between the first and last penumbral contacts of a lunar eclipse is handed to
eclipse processing [[32](#ref-astrocore-sunmoon-eclipse_at)]. Unlike a solar eclipse, a lunar eclipse looks the same from everywhere the
Moon is up, so no site is needed [[33](#ref-espenak2009)]. The test checks the windows [[34](#ref-astrocore-test_lucky_sun-test_eclipse_windows)].

## A finish others can teach

**The problem.** Someone who finishes their Moon pictures by hand has a look in mind: how far the
terminator is lifted, how crisp the craters are. Those choices are hard to write down as settings.

**The method.** `lunarproc fit` takes the stack and the picture made from it by hand, finds where the
picture sits on the stack, and runs lunarproc's own finish many times [[35](#ref-lunarproc-teach)]. It searches the
sharpening strength and cut-off, the terminator lift, the contrast and the gamma for the settings whose
picture is closest to the hand-made one on the lit part of the disc. The closeness is the rms difference
of the brightness after matching the middle tone, as a share of the hand-made picture's own contrast. The
search is astrocore's, shared with solarproc's `fit`, and works as planetproc's does
[[36](#ref-astrocore-teach), [37](#ref-planetproc-reference)]. The test finishes a made-up Moon with known settings, crops it
and fits it: the difference falls to under half of what the defaults give, and the terminator lift
comes back within 0.3 of the one used [[38](#ref-lunarproc-test_teach)].

**Why.** The finished picture is what the person judged, so the fit matches pictures rather than asking
for numbers. Only the lit part is compared, since the night side holds nothing a setting changes.

## Earthshine

**The problem.** In a thin crescent the earthlit part is lit by sunlight the Earth reflects. It is
around a thousand times fainter than the sunlit crescent, more than one exposure can hold: an exposure
that shows the earthlit part clips the crescent, and one that holds the crescent leaves the earthlit
part in the noise.

**The method.** `lunarproc earthshine` merges runs of the crescent at different exposures, as
high-dynamic-range photography merges brackets [[39](#ref-debevec1997), [40](#ref-lunarproc-earthshine)]. Each run's stack
is first put back on its capture's own level, since a run saves it divided by its brightest part, and
read with its exposure [[41](#ref-lunarproc-earthshine-read_run)]. The longest exposure sets the frame. Each
shorter one is placed on it by the centre of its limb, refined by phase correlation on the detail the
two share. It is scaled by the median ratio of the two where both are reliable: brighter than five
times the shorter one's noise, and a few pixels clear of anything clipped, since values beside a
clipped area are mixed with it. When too little is shared, the ratio of the exposure times is used.
Where the picture so far is clipped, the shorter exposure takes over, blended over the top quarter
below the clip so no seam shows. The result is stretched (asinh) so the earthlit part sits at a fifth
of the way up and the crescent's brightest at white. The report gives the earthlit part's brightness
against the crescent's, which follows the Earth's phase as seen from the Moon [[42](#ref-qiu2003)]. The test
merges a made-up crescent shot at 1, 20 and 300 times, shifted between exposures: the factors come
back within 2 %, the places within 0.6 px, and the brightness ratio within 5 % of the true one
[[43](#ref-lunarproc-test_earthshine)].

A normal run does this by itself. After its captures it groups the crescents taken through the same filter,
each starting within ten minutes of the one before, and keeps a group whose longest exposure is at least
twice its shortest. Each group is merged as above and turned by the angle the longest exposure's run was
turned, since the merge is on that run's frame, so the picture has the Moon's north up like the run's own
[[44](#ref-lunarproc-earthshine-run_auto)].

**Why.** Merging the linear stacks, rather than the finished pictures, keeps the earthlit part's
brightness true to the crescent's, so the ratio can be read off and one stretch shows both.

## References

1. <a id="ref-astrocore-disks-fit_limb"></a>Code: [`astrocore/disks.py, fit_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/disks.py#L405).
2. <a id="ref-fischler1981"></a>M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
3. <a id="ref-astrocore-test_disks-test_the_moon_at_any_phase"></a>Test: [`astrocore/tests/test_disks.py, test_the_moon_at_any_phase`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_disks.py#L60).
4. <a id="ref-astrocore-disks-limb_edge_share"></a>Code: [`astrocore/disks.py, limb_edge_share`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/disks.py#L462) and [`astrocore/lucky/disctool.py, _close_up_radius`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/lucky/disctool.py#L954).
5. <a id="ref-astrocore-test_limb_or_surface-uneven"></a>Tests: [`astrocore/tests/test_limb_or_surface.py, test_an_uneven_limb_gets_no_small_circle`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L74); [`astrocore/tests/test_limb_or_surface.py, test_an_uneven_limb_isnt_oversharpened`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L127).
6. <a id="ref-astrocore-test_disks-test_the_old_fit_drifts_on_a_crescent_and_calls_its_terminator_a_moon"></a>Test: [`astrocore/tests/test_disks.py, test_the_old_fit_drifts_on_a_crescent_and_calls_its_terminator_a_moon`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_disks.py#L70).
7. <a id="ref-lunarproc-finish-lit_limb"></a>Code: [`lunarproc/finish.py, lit_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/finish.py#L58) and [`astrocore/lucky/sharpen.py, estimate_psf_sigma`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/sharpen.py#L21).
8. <a id="ref-astrocore-test_lucky_moon-test_psf_measured_on_the_lit_limb_only"></a>Test: [`astrocore/tests/test_lucky_moon.py, test_psf_measured_on_the_lit_limb_only`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L97).
9. <a id="ref-astrocore-sharpen-blur_from_detail"></a>Code: [`astrocore/lucky/sharpen.py, blur_from_detail`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/astrocore/lucky/sharpen.py#L72). Tests: [`astrocore/tests/test_limb_or_surface.py, test_the_blur_is_measured_from_the_detail`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L110); [`astrocore/tests/test_limb_or_surface.py, test_no_blur_is_read_from_noise`](https://github.com/mayersjd/AstroProc/blob/0379a70b9e7065422d35fb31750658b2a0ffa0d1/_tools/astrocore/tests/test_limb_or_surface.py#L120).
10. <a id="ref-lunarproc-finish-tone"></a>Code: [`lunarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/finish.py#L146) and [`MAX_LIFT`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/finish.py#L35).
11. <a id="ref-lunarproc-test_lunarproc-test_terminator_lift_brings_up_the_dim_ground"></a>Test: [`lunarproc/tests/test_lunarproc.py, test_terminator_lift_brings_up_the_dim_ground`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_lunarproc.py#L44).
12. <a id="ref-durand2002"></a>F. Durand and J. Dorsey (2002), "Fast bilateral filtering for the display of high-dynamic-range images", *ACM Transactions on Graphics* 21(3), 257-266, [doi:10.1145/566654.566574](https://doi.org/10.1145/566654.566574).
13. <a id="ref-charette1974"></a>M. P. Charette, T. B. McCord, C. Pieters and J. B. Adams (1974), "Application of remote spectral reflectance measurements to lunar geology classification and determination of titanium content of lunar soils", *Journal of Geophysical Research* 79(11), 1605-1613, [doi:10.1029/JB079i011p01605](https://doi.org/10.1029/JB079i011p01605).
14. <a id="ref-astrocore-colour"></a>Code: [`astrocore/lucky/colour.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/colour.py).
15. <a id="ref-astrocore-test_lucky_moon-test_mineral_raises_colour_keeps_brightness"></a>Test: [`astrocore/tests/test_lucky_moon.py, test_mineral_raises_colour_keeps_brightness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L170).
16. <a id="ref-berry2005"></a>R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
17. <a id="ref-astrocore-lrgb-register"></a>Code: [`astrocore/lucky/lrgb.py, register`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lrgb.py#L171), [`astrocore/lucky/lrgb.py, local_flow`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lrgb.py#L146) and [`astrocore/lucky/lrgb.py, combine`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/lrgb.py#L237).
18. <a id="ref-kroeger2016"></a>T. Kroeger, R. Timofte, D. Dai and L. Van Gool (2016), "Fast optical flow using dense inverse search", *Computer Vision – ECCV 2016*, Lecture Notes in Computer Science 9908, 471-488, [doi:10.1007/978-3-319-46493-0_29](https://doi.org/10.1007/978-3-319-46493-0_29).
19. <a id="ref-astrocore-test_lucky_moon-test_register_and_combine_lrgb"></a>Test: [`astrocore/tests/test_lucky_moon.py, test_register_and_combine_lrgb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L151).
20. <a id="ref-astrocore-orient-drift_offset_deg"></a>Code: [`astrocore/lucky/orient.py, drift_offset_deg`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/orient.py#L80) and [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/disctool.py#L552).
21. <a id="ref-astrocore-orient-north_from_bright_limb"></a>Code: [`astrocore/lucky/orient.py, north_from_bright_limb`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/orient.py#L173).
22. <a id="ref-astrocore-sunmoon-moon_disc"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 47, 48 and 53. Code: [`astrocore/sunmoon.py, moon_disc`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L790).
23. <a id="ref-astrocore-test_lucky_moon-test_drift_offset_moon_and_sun"></a>Tests: [`astrocore/tests/test_lucky_moon.py, test_drift_offset_moon_and_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L69); [`astrocore/tests/test_lucky_moon.py, test_north_from_the_lit_side`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_moon.py#L54).
24. <a id="ref-astrocore-orient-north_from_lit_part"></a>Code: [`astrocore/lucky/orient.py, north_from_lit_part`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/astrocore/lucky/orient.py#L206). Tests: [`astrocore/tests/test_lucky_moon.py, test_north_from_part_of_the_disc`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/tests/test_lucky_moon.py#L75) and [`test_no_north_from_a_part_that_doesnt_say`](https://github.com/mayersjd/AstroProc/blob/e3ae7e82b3224caf63ea94162e46cbfb17bfdc77/_tools/astrocore/tests/test_lucky_moon.py#L97).
25. <a id="ref-astrocore-test_sunmoon-test_moon_disc_examples_48a_53a"></a>Test: [`astrocore/tests/test_sunmoon.py, test_moon_disc_examples_48a_53a`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_sunmoon.py#L103).
26. <a id="ref-lunarproc-pipeline"></a>Code: [`lunarproc/pipeline.py, the lit share`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L92) and [`astrocore/disks.py, lit_share`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/disks.py#L542).
27. <a id="ref-lunarproc-labels"></a>Code: [`lunarproc/labels.py, draw`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/lunarproc/lunarproc/labels.py#L50), [`astrocore/moonfeatures.py, near_terminator`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/astrocore/moonfeatures.py#L131), [`sun_altitude_deg`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/astrocore/moonfeatures.py#L91) and [`disc_xy`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/astrocore/moonfeatures.py#L105). Tests: [`lunarproc/tests/test_labels.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/lunarproc/tests/test_labels.py) and [`astrocore/tests/test_moonfeatures.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/tests/test_moonfeatures.py).
28. <a id="ref-meeus1998-ch53"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 53, ephemeris for physical observations of the Moon: the libration, the axis's position angle, the Sun's selenographic colongitude and its altitude over a point of the Moon.
29. <a id="ref-mcdowell-lunar"></a>J. C. McDowell, "Lunar Nomenclature", [planet4589.org](https://planet4589.org/astro/lunar/): the named lunar craters and other features, merging NASA RP-1097 with the USGS Gazetteer of Planetary Nomenclature; 2023 revision.
30. <a id="ref-andersson1982"></a>L. E. Andersson and E. A. Whitaker (1982), *NASA Catalogue of Lunar Nomenclature*, NASA, Reference Publication 1097.
31. <a id="ref-usgs-gazetteer"></a>IAU WG for Planetary System Nomenclature and USGS Astrogeology Science Center, "Gazetteer of Planetary Nomenclature", [planetarynames.wr.usgs.gov](https://planetarynames.wr.usgs.gov).
32. <a id="ref-astrocore-sunmoon-eclipse_at"></a>Code: [`astrocore/sunmoon.py, eclipse_at`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/sunmoon.py#L908).
33. <a id="ref-espenak2009"></a>F. Espenak and J. Meeus (2009), *Five Millennium Canon of Lunar Eclipses: −1999 to +3000*, NASA/TP-2009-214172, [eclipse.gsfc.nasa.gov/SEpubs/5MCLE.html](https://eclipse.gsfc.nasa.gov/SEpubs/5MCLE.html).
34. <a id="ref-astrocore-test_lucky_sun-test_eclipse_windows"></a>Test: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_sun.py#L211).
35. <a id="ref-lunarproc-teach"></a>Code: [`lunarproc/teach.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/teach.py#L50), [`astrocore/lucky/teach.py, fit_pair`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py#L231) and [`lunarproc/pipeline.py, _with_reference`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L170). Test: [`lunarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_teach.py#L48).
36. <a id="ref-astrocore-teach"></a>Code: [`astrocore/lucky/teach.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/lucky/teach.py). Test: [`astrocore/tests/test_lucky_teach.py, test_the_search_finds_the_settings_of_a_made_picture`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/tests/test_lucky_teach.py#L26).
37. <a id="ref-planetproc-reference"></a>Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/planetproc/reference.py). Test: [`planetproc/tests/test_reference.py`, `test_builtin_reference_and_resolve`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/planetproc/tests/test_reference.py#L69).
38. <a id="ref-lunarproc-test_teach"></a>Test: [`lunarproc/tests/test_teach.py, test_the_fit_reproduces_the_hand_made_look`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_teach.py#L48).
39. <a id="ref-debevec1997"></a>P. E. Debevec and J. Malik (1997), "Recovering high dynamic range radiance maps from photographs", *Proceedings of SIGGRAPH 97*, 369-378, [doi:10.1145/258734.258884](https://doi.org/10.1145/258734.258884).
40. <a id="ref-lunarproc-earthshine"></a>Code: [`lunarproc/earthshine.py, merge`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L198), [`_add`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L166), [`_factor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L137), [`_weight`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L148) and [`show`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L235).
41. <a id="ref-lunarproc-earthshine-read_run"></a>Code: [`lunarproc/earthshine.py, read_run`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L51) and [`effective_exposures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L70).
42. <a id="ref-qiu2003"></a>J. Qiu, P. R. Goode, E. Pallé, V. Yurchyshyn, J. Hickey, P. Montañés Rodriguez, M.-C. Chu, E. Kolbe, C. T. Brown and S. E. Koonin (2003), "Earthshine and the Earth's albedo: 1. Earthshine observations and measurements of the lunar phase function for accurate measurements of the Earth's Bond albedo", *Journal of Geophysical Research: Atmospheres* 108(D22), [doi:10.1029/2003JD003610](https://doi.org/10.1029/2003JD003610).
43. <a id="ref-lunarproc-test_earthshine"></a>Test: [`lunarproc/tests/test_earthshine.py, test_merge_scales_places_and_keeps_the_earthlit_part`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_earthshine.py#L67).
44. <a id="ref-lunarproc-earthshine-run_auto"></a>Code: [`lunarproc/earthshine.py, bracket_sets`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L285), [`run_auto`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L333) and [`turn_to_north`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/earthshine.py#L322); [`lunarproc/pipeline.py, after_process`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/lunarproc/pipeline.py#L215). Tests: [`lunarproc/tests/test_earthshine.py, test_a_run_merges_them_and_turns_the_picture_like_its_own`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_earthshine.py#L142) and [`test_a_run_merges_after_the_captures`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/lunarproc/tests/test_earthshine.py#L178).
