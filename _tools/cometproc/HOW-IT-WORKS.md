# How comet processing works

This page explains the methods behind [comet processing](README.md): what each step does, why it is
done that way, where the method comes from, and which test checks it. It is for readers who want to
know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings). Calibration, the stack's clipping, the
fixed-pattern removal, trail masking and the night reports are astrocore's, shared with deep-sky
processing, and are explained in [How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md).

Most checks quoted here come from `tests/synthetic_check.py`. It renders a synthetic comet whose centre
saturates, with an ion tail, moving against a sparse star field. The mount drifts, rotates a little and
is re-centred; one frame is trailed, one cloudy, one crossed by a satellite; some frames show a bright
star instead of the comet. A stand-in ASTAP and a stand-in Gaia catalogue know the truth [[1](#ref-cometproc-synthetic_check)].

## Telling the comet from a star

Each frame's bright extended objects are found at several scales, and the most comet-like one is the
comet [[2](#ref-cometproc-comet-detect)]. Comet-like means its brightness falls off slowly outside its core. A steady coma's
surface brightness falls about as 1/ρ with the distance ρ from the nucleus, a log-log slope of −1
[[3](#ref-ahearn1984)]; a star's glare falls much faster. An object steeper than `inventory.star_slope` (−2.2) is
star-like [[4](#ref-cometproc-comet-profile_slope)]. A small, elongated object must also be wide across its long axis, since a trailed
star can fade slowly along its trail but is only as wide as the seeing across it [[5](#ref-cometproc-comet-cross_extent)]. A frame
whose only bright object is star-like is rejected.

The five strongest objects are looked at first. In a rich field several stars can stand out more than the comet, so
when none of the five is comet-like, the search goes on through the twenty strongest
[[6](#ref-cometproc-comet-more_candidates)].

A saturated centre is left out of the profile, which is measured from its edge outwards. Only the saturated
patch at the comet's own centre counts. A bright comet's coma can hold saturated stars, and they say nothing
about the comet [[7](#ref-cometproc-comet-saturated_core)].

The tests detect a coma and not a star beside it, flag a lone bright star, a trailed star and crops of
real frames of a bright star, and keep a small faint comet [[8](#ref-cometproc-test_units-test_detect_finds_coma_not_star)]. On the synthetic night, the five
bright-star frames are rejected as star-like, and a trailed and a cloudy frame are rejected
[[9](#ref-cometproc-synthetic_check-2)].

**Why.** Aiming at a bright star or planet, or losing the comet out of the field, gives frames whose
brightest object isn't the comet. The coma's 1/ρ profile is the one property every comet shares and a
star doesn't, at any brightness and focal length. The alternative, catalogue matching against JPL
Horizons' position, needs the internet and a plate solve; it is used as a check when both are there
(see [Checking against the sky](#checking-against-the-sky)).

## Aligning the frames twice

A comet moves against the stars, so every frame needs two alignments: one on the stars and one on the
comet [[10](#ref-cometproc-stack)].

**On the stars.** Frames are matched to their neighbours in time, using the comet as a guide. Between
frames close in time the stars shift almost as the comet does on the sensor, so the star patterns are
compared only near that shift [[11](#ref-cometproc-register-guided_shift)]. Runs of frames that share stars are joined into one star system,
also across a re-centring and with field rotation [[12](#ref-cometproc-night)]. A match must have more stars than two
unrelated fields would share by chance anywhere in the search, at a false-match rate of
`locate.chance_alpha` (1 %) [[13](#ref-cometproc-register-chance_limit)].

Warm pixels and dark residue can make a moving field appear stationary. Locate normally removes
detections that recur at the same sensor positions. On a well-tracked night, real stars can stay
there too. So Locate first asks how the field moved: the shift that most of a frame's brightest
detections agree on. When that is certain for more than four frames in five, and the field moved by more
than two pixels, a recurring detection is removed only if it is seen at one place on the sensor in more
frames than at one place on the sky [[14](#ref-cometproc-register-field_shifts)].

A field that moved by less stays within a pixel or so of the same places, so counting can't tell a star
from a warm pixel. Their scatter can: the field's motion adds to a star's scatter on the sensor, and to a
warm pixel's on the sky. A recurring detection is removed when it is steadier on the sensor, by more than
the noise of the positions explains. With hardly any motion nothing is removed, and that does no harm:
what stays put then shows the same shift as the stars [[15](#ref-cometproc-register-steadier)]. The master
dark would show warm pixels too, but not every night has one, and new ones appear after it was made.
When most detections stay put and another group moves together, that group is the stars, and the many
that stay put are the sensor's: a few stars among many warm pixels. The check for slow drift below then
decides.

When the field's motion isn't certain, as with a few stars among many warm pixels, and few frames
would still have enough stars to match, Locate checks for slow drift. Over a long run a star can leave its original neighbourhood. Locate follows nearby
detections across consecutive frames, ignoring empty frames and allowing one missed detection.
Two stars can then pass through the same spot at different times on separate tracks [[16](#ref-cometproc-register-_sensor_tracks)].

Locate compares an early group of detections with a later one. It looks for groups whose spread
is smaller than the shift between them and checks whether several tracks share that shift.
Gaps can split a track, so Locate also checks individual neighbourhoods when the tracks leave
frames out. It keeps the fit that covers more frames. Strong rotation combined with drift can
still defeat both checks. If the repeated pattern is the only one that could support alignment,
Locate retains it for the usual matching checks. Position alone cannot distinguish a completely
stationary star field from a fixed sensor pattern [[16](#ref-cometproc-register-_sensor_tracks)].

**On the comet.** The comet's position against the stars over time is fitted as a smooth path. A frame
whose comet lies off the path had a wrong star alignment and gets one from the path. Frames that share no
stars with the rest go into the comet stack only [[17](#ref-cometproc-register-fit_track)].

The tests check that each star transform maps the stars onto the reference within 0.05 px on made-up
measurements, and that a frame without stars is placed from the path [[18](#ref-cometproc-test_night-test_star_alignment_matches_truth)]. On the synthetic
night, the star alignment matches the true transforms with a median under 0.3 px, and the comet's
speed is within 5 % [[19](#ref-cometproc-synthetic_check-3)]. Unrelated fields aren't joined, and the chance limit grows with the
field's density and the search [[20](#ref-cometproc-test_night-test_unrelated_field_not_joined)].

**Why.** A comet field at a long focal length or in haze may hold only a handful of stars, too few for
the triangle matching that deep-sky frames use [[21](#ref-valdes1995)]. The comet's own motion predicts the stars'
shift, so only a small window needs searching, and a few real stars are enough. The chance limit keeps a
dense field from joining an unrelated one, since searched widely enough any two fields share a few stars
by chance.

## Two stacks

Both stacks use astrocore's two-pass stack with the leave-one-out clip [[10](#ref-cometproc-stack), [22](#ref-deepsky-howitworks)]:

- **The star stack:** every frame by its star alignment, with its comet, a circle of
  `stack.comet_mask_scale` times its coma radius, left out. The result is a deep, sharp star field.
- **The comet stack:** every frame by its comet alignment, with the stars found in the star stack mapped
  back onto it and left out. The clipping takes care of the rest. A frame that couldn't be aligned on the
  stars is in this stack only, and its stars are left to the clipping [[23](#ref-cometproc-stack-star_stack)].

The stars are the small objects that stand out in the star stack. Light that is wide against a star is first
taken off, as the median of each pixel's surroundings: the sky's own slopes, up to the corners, and the
comet's light outside the cut-out circle. What is left has to stand out from the noise measured at that place,
which is higher in the coma and where few frames cover a pixel. What the mask covers is left out of the comet
stack, so sky or tail taken for stars would leave a hole there [[24](#ref-cometproc-stack-star_mask)].

A very bright star with its glow and spikes is one large object, and so are stars that touch. In a large or
long object, each peak about as wide as this picture's other stars is a star, and is covered out to where its
own light ends. A piece of a gas tail is far wider, and stays [[24](#ref-cometproc-stack-star_mask)]. A star
that is much fainter than the coma around it isn't found; the clipping has to remove it.

Saturated pixels of each frame are left out, so shorter exposures fill in a saturated centre. Each frame
is weighted by one over its noise squared, and its brightness is matched on the coma in a ring outside
every frame's saturated core [[10](#ref-cometproc-stack), [25](#ref-cometproc-locate)]. The test requires the stacked centre, which
saturates in the 10 s frames, within 15 % of the true brightness, and its position within 0.5 px. It
also requires the stars gone from the comet stack, and the comet gone from the star stack [[26](#ref-cometproc-synthetic_check-4)].

**Why.** Stacked on the stars, the comet smears along its path; stacked on the comet, the stars trail.
Two stacks, each leaving out what moves against it, give a sharp comet and sharp stars in the same
coordinates, which the finish puts together. Leaving saturated pixels out, rather than merging separate
exposure sets, makes a high-dynamic-range centre whenever any frames are short enough.

## Checking against the sky

With ASTAP installed, the reference frame is plate-solved [[27](#ref-astap)]. That gives the image scale, where
north is, and whether the image is mirrored, without needing the comet to move [[28](#ref-cometproc-skygeom-sky_geometry)]. With JPL
Horizons [[29](#ref-giorgini1996)], each solved frame's tracked object is compared with where the comet should be:

- every frame off by the same amount along the comet's path means the camera clock is off, and the
  correction is reported. An offset smaller than `platesolve.max_offset_arcmin` counts only when at least
  three frames agree on it, it lies along the path, it is five times the frames' scatter, and it is over 15",
  or more without an observing site, when the comet's place is reckoned from the Earth's centre
  [[30](#ref-cometproc-skycheck-small_clock)];
- one frame's object more than `platesolve.max_offset_arcmin` away is searched again near the right
  place, and left out as "not the comet" if there is no coma there [[31](#ref-cometproc-skycheck-sky_checks)].

The solve is a flat projection of the sky, and a lens bends the picture away from it toward the corners
[[32](#ref-brown1971)]. With `platesolve.distortion` on `auto`, the frame's stars are paired with Gaia's
and the bend is fitted, when stars left out of the fit land clearly closer with it [[33](#ref-astrocore-skyfit)]; otherwise the flat solution stays.
The predicted place of a comet far from the middle, and the stars its magnitude is measured against, are then right too.

Without ASTAP, the image scale and north come from the comet's measured motion against Horizons' motion
[[28](#ref-cometproc-skygeom-sky_geometry)]. The tests check a consistent night, a wrong object found again or dropped, a clock error not
taken for a wrong object, and a bright star framed by mistake [[34](#ref-cometproc-test_skycheck)].

**Why.** A plate solve and the ephemeris together say whether the object tracked is the comet. A wrong
clock and a wrong object both put the comet off its predicted place; a clock error does it the same way
in every frame, which is how the two are told apart.

## The finish

- **Gradient:** a smooth polynomial for the sky is fitted together with a coma that falls as 1/ρ, and only
  the sky is taken off. JPL Horizons gives the two directions that a tail lies between: away from the Sun, and
  against the comet's motion. Outside that fan every part of the picture counts as sky and coma, however bright;
  inside it, only the parts as dark as the sky around them. The brightest coma is left out of the fit
  [[35](#ref-cometproc-skymodel)]. Without north or those directions, astrocore's iterative polynomial through the darkest
  cells is used [[22](#ref-deepsky-howitworks)].
- **Colour:** it comes from the camera's matrix and the stars' white balance [[22](#ref-deepsky-howitworks), [36](#ref-cometproc-finish-run_finish)].
- **Layers:** the comet layer has its holes and leftover star traces filled from the sky round them
  [[37](#ref-cometproc-finish-inpaint)], and is noise-reduced; the
  star layer is the star stack less its starless copy; the composite puts the two together [[36](#ref-cometproc-finish-run_finish)].
  Stars are taken only from where at least half as many frames saw them as elsewhere, so that noise at the
  edge of the comet's cut-out doesn't pass for stars. Frames in which a star's core was saturated count as
  having seen it [[38](#ref-cometproc-finish-seen_share)]. Round each star, where its light ends in the noise, the layer
  fades out: half of the noise is above nothing, and would show as a grainy disc [[39](#ref-cometproc-finish-above_noise)].
- **The copy that a look is redrawn from:** `adjust.npz` keeps the comet and the stars from before the stretch, at half size, as
  deepskyproc's finish does [[40](#ref-astrocore-keep)]. The composite, comet and HDR looks drawn from it must be within 1 of 255 levels of
  the full-size finish on average in the test [[41](#ref-cometproc-adjust)].
- **Structure images** [[42](#ref-cometproc-finish-structure_images)]:
  - **Larson–Sekanina:** twice the image less two copies rotated by ±`finish.ls_angle_deg` about the
    nucleus. It shows jets and shells that a rotation changes, and removes what is radially symmetric
    [[43](#ref-larson1984)].
  - **1/ρ:** the image times the distance from the nucleus, which flattens a steady coma and shows what
    departs from it [[3](#ref-ahearn1984)].
  - **Radial:** the image less, then divided by, the median of each ring around the nucleus.
- **The tail:** the comet without stars, smoothed more the further from the coma, with a logarithmic
  stretch that keeps the inner coma [[44](#ref-cometproc-tail-adaptive_smooth)]. Comet-aligned stacks over windows of `stack.tail_series_min`
  minutes, each less the night's median, show knots moving down an ion tail. The test makes a knot move
  down a synthetic tail and finds it in the series [[45](#ref-cometproc-test_tail-test_series_shows_a_moving_knot)].

**Why.** A bright corner and a broad tail look alike to a sky model. One that follows the darkest cells takes the
corner for nebula and leaves it in as a second tail; one that follows every cell takes much of the tail and the outer
coma away. Where the tail can be tells them apart, and the coma's shape keeps its faint outer light from being taken
for sky. On synthetic comets the error of the sky is at least halved in all eight cases of the test, which also holds
for comas that fall as ρ to the power −0.8 to −1.6 [[35](#ref-cometproc-skymodel)]. A gradient behind the tail itself is only
partly found, since nothing shows how much of the light there is sky. The alternative is a flat or a sky frame taken
away from the comet, which costs time under the sky.

A coma's structure, such as jets from active areas on a rotating nucleus, is faint against its
smooth fall with distance. The rotational gradient of Larson and Sekanina was made for this on
photographs of Halley's comet [[43](#ref-larson1984)], and it remains the common tool. Its alternatives, the 1/ρ
and radial views, don't depend on an angle and are easier to read; all three are made, since each shows
something the others miss. The adaptive smoothing of the tail follows its falling signal, so the faint
tail gets more averaging than the bright coma.

The composite is also checked for a clipped black point, a gradient or banding left, a colour cast and bloated
or soft stars, as deepskyproc's pictures are, with cometproc's own `finish` settings named where one mends it
[[46](#ref-astrocore-diagnose)].

## Science

**Photometry.** With a plate solve, stars in the star stack are matched to Gaia DR3 from VizieR, ESA's archive or GAVO's
[[47](#ref-gaia2023)], and their V magnitudes come from Gaia's G and BP−RP by the relation of Riello and colleagues
[[48](#ref-riello2021), [49](#ref-astrocore-gaia)]. That gives a zero point for the camera's green channel [[50](#ref-cometproc-science-zero_point)]. The comet is then
measured in apertures of `science.aperture_arcsec`, and of `science.aperture_km` at the comet's distance
[[51](#ref-cometproc-science-comet_fluxes)]. The test recovers the synthetic comet's magnitudes within 0.05 mag of the truth [[52](#ref-cometproc-synthetic_check-5)]. A
DSLR's green channel is close to, but not, Johnson V, so real magnitudes are good to about 0.1 to 0.2
mag; that figure is a judgement.

The total magnitude is estimated from the widest aperture measured to better than 0.1 mag, so a coma that
reaches beyond it is brighter than the estimate. The chart gives it with its aperture, beside the magnitude
that Horizons predicts for the whole coma; the two can differ by a magnitude or more, because a comet's
brightness is hard to predict [[53](#ref-cometproc-science-m1)].

**Afρ.** A'Hearn and colleagues' measure of dust production, Afρ, is the grains' albedo A times their
filling factor f times the aperture's radius ρ [[3](#ref-ahearn1984)]. For a steady 1/ρ coma it doesn't depend on the
aperture. It is computed from each aperture's magnitude, the comet's distances from the Sun and Earth,
and the Sun's magnitude, without a phase-angle correction, which is reported [[54](#ref-cometproc-science-afrho)]. The test checks
the formula against its closed form, and that doubling the aperture halves it for the same magnitude
[[55](#ref-cometproc-test_science-test_afrho)].

**The dust tail.** With Horizons' orbit, syndynes and synchrones are drawn over the composite: syndynes
are grains of one size released over the past `science.tail_days`, synchrones are grains of every size
released on one day [[56](#ref-cometproc-science-tail_model)]. Each grain's size is its β, radiation pressure over the Sun's gravity,
and its path is a Kepler orbit under the reduced gravity (1 − β) [[57](#ref-cometproc-science-kepler)]. This is the model of Finson
and Probstein [[58](#ref-finson1968)]. The tests check Kepler orbits, circular and hyperbolic, and the model's
geometry [[59](#ref-cometproc-test_science-test_kepler_circular_and_hyperbolic)].

**The light curve.** Across nights, the total magnitudes are fitted with the usual law for comets:

    m = H + 5 log Δ + 2.5 n log r

Δ and r are the distances from Earth and the Sun in au. H is the
absolute magnitude and n how steeply the comet brightens towards the Sun [[60](#ref-arxiv2610.33167), [61](#ref-cometproc-lightcurve-fit_law)]. With fewer
than `lightcurve.fit_min_nights` (3) nights spread in distance, n is held at `lightcurve.n_fixed` (4). The
test recovers H within 0.15 and n within 0.4 from six noisy nights [[62](#ref-cometproc-test_lightcurve-test_fit_recovers_h_and_n)].

**Why.** These are the measures comet observers report: total magnitudes for the light curve, and Afρ
because, unlike a magnitude, it doesn't change with the aperture or the distance, so nights and observers
can be compared [[3](#ref-ahearn1984)]. Gaia gives a zero point in every field with no standard stars to observe.
The syndyne and synchrone model shows what grain sizes and release dates the tail's shape implies, and
needs only the orbit [[58](#ref-finson1968)]. The magnitude law is the one JPL Horizons and the Minor Planet Center
fit [[60](#ref-arxiv2610.33167)].

## References

1. <a id="ref-cometproc-synthetic_check"></a>Test: [`cometproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py).
2. <a id="ref-cometproc-comet-detect"></a>Code: [`cometproc/comet.py, detect`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/comet.py#L246).
3. <a id="ref-ahearn1984"></a>M. F. A'Hearn, D. G. Schleicher, P. D. Feldman, R. L. Millis and D. T. Thompson (1984), "Comet Bowell 1980b", *The Astronomical Journal* 89, 579-591, [1984AJ.....89..579A](https://ui.adsabs.harvard.edu/abs/1984AJ.....89..579A).
4. <a id="ref-cometproc-comet-profile_slope"></a>Code: [`cometproc/comet.py, profile_slope`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/comet.py#L83) and [`the setting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/config.py#L23).
5. <a id="ref-cometproc-comet-cross_extent"></a>Code: [`cometproc/comet.py, cross_extent`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/comet.py#L114).
6. <a id="ref-cometproc-comet-more_candidates"></a>Code: [`cometproc/comet.py, detect`](https://github.com/mayersjd/AstroProc/blob/2e66d7d26f4f2d6d5ba0eb02d465fb132066f41a/_tools/cometproc/cometproc/comet.py#L263). Tests: [`cometproc/tests/test_units.py, test_a_comet_is_found_among_many_brighter_stars`](https://github.com/mayersjd/AstroProc/blob/2e66d7d26f4f2d6d5ba0eb02d465fb132066f41a/_tools/cometproc/tests/test_units.py#L92) and [`test_many_bright_stars_without_a_comet_stay_star_like`](https://github.com/mayersjd/AstroProc/blob/2e66d7d26f4f2d6d5ba0eb02d465fb132066f41a/_tools/cometproc/tests/test_units.py#L100).
7. <a id="ref-cometproc-comet-saturated_core"></a>Code: [`cometproc/comet.py, saturated_core`](https://github.com/mayersjd/AstroProc/blob/4e721a792c1bdd054b39e66c70fe25c114cd6e59/_tools/cometproc/cometproc/comet.py#L180). Tests: [`cometproc/tests/test_units.py, test_a_saturated_star_in_the_coma_is_not_its_core`](https://github.com/mayersjd/AstroProc/blob/4e721a792c1bdd054b39e66c70fe25c114cd6e59/_tools/cometproc/tests/test_units.py#L58) and [`test_the_comets_own_saturated_core_is_measured`](https://github.com/mayersjd/AstroProc/blob/4e721a792c1bdd054b39e66c70fe25c114cd6e59/_tools/cometproc/tests/test_units.py#L69).
8. <a id="ref-cometproc-test_units-test_detect_finds_coma_not_star"></a>Tests: [`cometproc/tests/test_units.py, test_detect_finds_coma_not_star`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_units.py#L29), [`test_detect_flags_lone_bright_star`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_units.py#L38), [`test_trailed_star_is_star_like`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_units.py#L73), [`test_small_faint_comet_stays_comet_like`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_units.py#L87) and [`cometproc/tests/test_real_snippets.py, test_bright_star_is_star_like`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_real_snippets.py#L25).
9. <a id="ref-cometproc-synthetic_check-2"></a>Test: [`cometproc/tests/synthetic_check.py, the rejected frames`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L335-L338).
10. <a id="ref-cometproc-stack"></a>Code: [`cometproc/stack.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/stack.py#L1-L31).
11. <a id="ref-cometproc-register-guided_shift"></a>Code: [`cometproc/register.py, guided_shift`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L255).
12. <a id="ref-cometproc-night"></a>Code: [`cometproc/night.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/night.py).
13. <a id="ref-cometproc-register-chance_limit"></a>Code: [`cometproc/register.py, chance_limit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L58).
14. <a id="ref-cometproc-register-field_shifts"></a>Code: [`cometproc/register.py, _field_shifts`](https://github.com/mayersjd/AstroProc/blob/5f7cace6ecdc88845b39bde4d058b4f3eb893823/_tools/cometproc/cometproc/register.py#L226) and [`_on_the_sensor`](https://github.com/mayersjd/AstroProc/blob/5f7cace6ecdc88845b39bde4d058b4f3eb893823/_tools/cometproc/cometproc/register.py#L244). Tests: [`cometproc/tests/test_night.py, test_a_guided_night_keeps_its_stars`](https://github.com/mayersjd/AstroProc/blob/5f7cace6ecdc88845b39bde4d058b4f3eb893823/_tools/cometproc/tests/test_night.py#L148) and [`cometproc/tests/test_units.py, test_remove_fixed_pattern_even_when_it_outnumbers_moving_stars`](https://github.com/mayersjd/AstroProc/blob/5f7cace6ecdc88845b39bde4d058b4f3eb893823/_tools/cometproc/tests/test_units.py#L234).
15. <a id="ref-cometproc-register-steadier"></a>Code: [`cometproc/register.py, _steadier_on_the_sensor`](https://github.com/mayersjd/AstroProc/blob/d24cc85c0a88069f87d9586248d3fea7afea2ad4/_tools/cometproc/cometproc/register.py#L267) and [`_others_move`](https://github.com/mayersjd/AstroProc/blob/d24cc85c0a88069f87d9586248d3fea7afea2ad4/_tools/cometproc/cometproc/register.py#L254). Test: [`cometproc/tests/test_units.py, test_a_guided_field_that_moves_by_less_than_two_pixels_keeps_its_stars`](https://github.com/mayersjd/AstroProc/blob/d24cc85c0a88069f87d9586248d3fea7afea2ad4/_tools/cometproc/tests/test_units.py#L273).
16. <a id="ref-cometproc-register-_sensor_tracks"></a>[Slow drift](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L127), [sensor filter](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L175), [tracked star field test](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L122) and [fixed pattern tests](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_units.py#L163).
17. <a id="ref-cometproc-register-fit_track"></a>Code: [`cometproc/register.py, fit_track`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/register.py#L304).
18. <a id="ref-cometproc-test_night-test_star_alignment_matches_truth"></a>Tests: [`cometproc/tests/test_night.py, test_star_alignment_matches_truth`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L207) and [`test_starless_frame_aligned_from_the_path`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L221).
19. <a id="ref-cometproc-synthetic_check-3"></a>Test: [`cometproc/tests/synthetic_check.py, the star alignment and the comet's speed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L375-L377).
20. <a id="ref-cometproc-test_night-test_unrelated_field_not_joined"></a>Tests: [`cometproc/tests/test_night.py, test_unrelated_field_not_joined`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L177) and [`test_chance_limit_scales_with_density_and_search`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_night.py#L190).
21. <a id="ref-valdes1995"></a>F. G. Valdes, L. E. Campusano, J. D. Velasquez and P. B. Stetson (1995), "FOCAS automatic catalog matching algorithms", *Publications of the Astronomical Society of the Pacific* 107, 1119-1128, [1995PASP..107.1119V](https://ui.adsabs.harvard.edu/abs/1995PASP..107.1119V).
22. <a id="ref-deepsky-howitworks"></a>[How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md), *Stacking* and *Finishing*.
23. <a id="ref-cometproc-stack-star_stack"></a>Code: [`cometproc/stack.py, _star_stack`](https://github.com/mayersjd/AstroProc/blob/961bd12b0ddbf4f609ff86650761441f5dc4c522/_tools/cometproc/cometproc/stack.py#L417). Test: [`cometproc/tests/test_star_stack.py, test_a_frame_without_a_star_alignment_is_used_for_the_comet_only`](https://github.com/mayersjd/AstroProc/blob/961bd12b0ddbf4f609ff86650761441f5dc4c522/_tools/cometproc/tests/test_star_stack.py#L91).
24. <a id="ref-cometproc-stack-star_mask"></a>Code: [`cometproc/stack.py, star_mask`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/cometproc/stack.py#L210) and [`_stars_within`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/cometproc/stack.py#L125). Tests: [`cometproc/tests/test_star_mask.py, test_a_sky_that_brightens_towards_a_corner_is_no_star`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L61), [`test_noisy_edges_of_the_cut_out_are_no_stars`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L73), [`test_a_gas_tail_is_no_star_and_the_stars_in_it_are`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L85), [`test_stars_inside_a_bright_coma_are_masked`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L32), [`test_a_coma_without_stars_leaves_no_mask`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L46) and [`test_a_very_bright_star_is_masked_with_its_glow`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_star_mask.py#L51).
25. <a id="ref-cometproc-locate"></a>Code: [`cometproc/locate.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/locate.py).
26. <a id="ref-cometproc-synthetic_check-4"></a>Test: [`cometproc/tests/synthetic_check.py, the centre's brightness and position`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L440-L441), [`stars removed`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L462) and [`the comet left out of the star stack`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L486).
27. <a id="ref-astap"></a>H. Kleijn, *ASTAP*, astrometric stacking program and plate solver, [hnsky.org/astap.htm](https://www.hnsky.org/astap.htm).
28. <a id="ref-cometproc-skygeom-sky_geometry"></a>Code: [`cometproc/skygeom.py, sky_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skygeom.py#L248).
29. <a id="ref-giorgini1996"></a>J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597).
30. <a id="ref-cometproc-skycheck-small_clock"></a>Code: [`cometproc/skycheck.py, _agreed`](https://github.com/mayersjd/AstroProc/blob/c66c957ebddea9160543f21822a5724ba51e41c5/_tools/cometproc/cometproc/skycheck.py#L55) and [`_clock_floor`](https://github.com/mayersjd/AstroProc/blob/c66c957ebddea9160543f21822a5724ba51e41c5/_tools/cometproc/cometproc/skycheck.py#L94). Tests: [`cometproc/tests/test_skycheck.py, test_clock_errors_of_a_slow_comet`](https://github.com/mayersjd/AstroProc/blob/c66c957ebddea9160543f21822a5724ba51e41c5/_tools/cometproc/tests/test_skycheck.py#L165) and [`test_small_offsets_that_are_not_the_clock`](https://github.com/mayersjd/AstroProc/blob/c66c957ebddea9160543f21822a5724ba51e41c5/_tools/cometproc/tests/test_skycheck.py#L175).
31. <a id="ref-cometproc-skycheck-sky_checks"></a>Code: [`cometproc/skycheck.py, sky_checks`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skycheck.py#L238) and [`consensus`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/skycheck.py#L52).
32. <a id="ref-brown1971"></a>D. C. Brown (1971), "Close-range camera calibration", *Photogrammetric Engineering* 37(8), 855-866.
33. <a id="ref-astrocore-skyfit"></a>Code: [`astrocore/skyfit.py, follow_lens`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/astrocore/skyfit.py#L56) and [`refine`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/astrocore/skyfit.py#L26). Tests: [`astrocore/tests/test_skyfit.py`](https://github.com/mayersjd/AstroProc/blob/b3c79c9e556f24913a7f2a3d34eeb6f81ee3570d/_tools/astrocore/tests/test_skyfit.py).
34. <a id="ref-cometproc-test_skycheck"></a>Tests: [`cometproc/tests/test_skycheck.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_skycheck.py).
35. <a id="ref-cometproc-skymodel"></a>Code: [`cometproc/skymodel.py`](https://github.com/mayersjd/AstroProc/blob/92eddc648921311bf39e205d518672ce2cf22e6b/_tools/cometproc/cometproc/skymodel.py). Tests: [`cometproc/tests/test_skymodel.py, test_the_gradient_goes_and_the_tails_stay`](https://github.com/mayersjd/AstroProc/blob/92eddc648921311bf39e205d518672ce2cf22e6b/_tools/cometproc/tests/test_skymodel.py#L58) and [`test_a_coma_that_is_not_quite_one_over_r`](https://github.com/mayersjd/AstroProc/blob/92eddc648921311bf39e205d518672ce2cf22e6b/_tools/cometproc/tests/test_skymodel.py#L77).
36. <a id="ref-cometproc-finish-run_finish"></a>Code: [`cometproc/finish.py, run_finish`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/finish.py#L592).
37. <a id="ref-cometproc-finish-inpaint"></a>Code: [`cometproc/finish.py, inpaint`](https://github.com/mayersjd/AstroProc/blob/ffacb82a447506dfe5c52a1ca3a9f01a0515fc55/_tools/cometproc/cometproc/finish.py#L145). Test: [`cometproc/tests/test_inpaint.py, test_a_filled_hole_looks_like_the_sky_round_it`](https://github.com/mayersjd/AstroProc/blob/ffacb82a447506dfe5c52a1ca3a9f01a0515fc55/_tools/cometproc/tests/test_inpaint.py#L9).
38. <a id="ref-cometproc-finish-seen_share"></a>Code: [`cometproc/finish.py, _seen_share`](https://github.com/mayersjd/AstroProc/blob/61c9e8ddaf3872c942bdab1b41bafa646f22eb36/_tools/cometproc/cometproc/finish.py#L424). Test: [`cometproc/tests/test_finish_stars.py, test_saturated_stars_are_kept_in_the_composite`](https://github.com/mayersjd/AstroProc/blob/61c9e8ddaf3872c942bdab1b41bafa646f22eb36/_tools/cometproc/tests/test_finish_stars.py#L17).
39. <a id="ref-cometproc-finish-above_noise"></a>Code: [`cometproc/finish.py, _above_noise`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/cometproc/finish.py#L446). Test: [`cometproc/tests/test_finish_stars.py, test_the_sky_round_a_star_adds_no_grain`](https://github.com/mayersjd/AstroProc/blob/950d2d76d3fa7ab3e538c7d64f0a0a414489230a/_tools/cometproc/tests/test_finish_stars.py#L46).
40. <a id="ref-astrocore-keep"></a>Code: [`astrocore/keep.py`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/astrocore/keep.py) and [`astrocore/looks.py, draw`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/astrocore/looks.py#L20). Tests: [`astrocore/tests/test_keep.py, test_the_same_settings_give_the_finished_picture`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/tests/test_keep.py#L63) and [`test_other_settings_give_the_picture_that_a_new_finish_makes`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/astrocore/tests/test_keep.py#L73).
41. <a id="ref-cometproc-adjust"></a>Code: [`cometproc/adjust.py`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/cometproc/cometproc/adjust.py). Test: [`cometproc/tests/test_adjust.py, test_the_looks_drawn_from_the_kept_copy_are_the_finished_ones`](https://github.com/mayersjd/AstroProc/blob/713080f6cea09273813c354d8defdb9d13b7d43f/_tools/cometproc/tests/test_adjust.py#L42).
42. <a id="ref-cometproc-finish-structure_images"></a>Code: [`cometproc/finish.py, structure_images`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/finish.py#L173).
43. <a id="ref-larson1984"></a>S. M. Larson and Z. Sekanina (1984), "Coma morphology and dust-emission pattern of periodic Comet Halley. I. High-resolution images taken at Mount Wilson in 1910", *The Astronomical Journal* 89, 571-578, [1984AJ.....89..571L](https://ui.adsabs.harvard.edu/abs/1984AJ.....89..571L).
44. <a id="ref-cometproc-tail-adaptive_smooth"></a>Code: [`cometproc/tail.py, adaptive_smooth`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/tail.py#L33) and [`series`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/tail.py#L117).
45. <a id="ref-cometproc-test_tail-test_series_shows_a_moving_knot"></a>Test: [`cometproc/tests/test_tail.py, test_series_shows_a_moving_knot`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_tail.py#L70).
46. <a id="ref-astrocore-diagnose"></a>Code: [`astrocore/diagnose.py, diagnose`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L372), [`regions`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L148), [`black_point`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L115), [`gradient`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L182), [`banding`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L278), [`colour_cast`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L229) and [`stars`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/astrocore/diagnose.py#L318). Tests: [`astrocore/tests/test_diagnose.py`](https://github.com/mayersjd/AstroProc/blob/55a30f1a794778ac49797728afd0240f6307bbab/_tools/astrocore/tests/test_diagnose.py).
47. <a id="ref-gaia2023"></a>Gaia Collaboration, A. Vallenari et al. (2023), "Gaia Data Release 3: summary of the content and survey properties", *Astronomy & Astrophysics* 674, A1, [doi:10.1051/0004-6361/202243940](https://doi.org/10.1051/0004-6361/202243940).
48. <a id="ref-riello2021"></a>M. Riello et al. (2021), "Gaia Early Data Release 3: photometric content and validation", *Astronomy & Astrophysics* 649, A3, [doi:10.1051/0004-6361/202039587](https://doi.org/10.1051/0004-6361/202039587).
49. <a id="ref-astrocore-gaia"></a>Code: [`astrocore/gaia.py, gaia_v`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/gaia.py#L31).
50. <a id="ref-cometproc-science-zero_point"></a>Code: [`cometproc/science.py, zero_point`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/science.py#L175).
51. <a id="ref-cometproc-science-comet_fluxes"></a>Code: [`cometproc/science.py, comet_fluxes`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/science.py#L204).
52. <a id="ref-cometproc-synthetic_check-5"></a>Test: [`cometproc/tests/synthetic_check.py, the comet's magnitudes`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/synthetic_check.py#L452).
53. <a id="ref-cometproc-science-m1"></a>Code: [`cometproc/science.py, _m1_estimate`](https://github.com/mayersjd/AstroProc/blob/970acad77428f10bbe4cc66f292a0a9244921b19/_tools/cometproc/cometproc/science.py#L368) and [`cometproc/finish.py, _chart_lines`](https://github.com/mayersjd/AstroProc/blob/970acad77428f10bbe4cc66f292a0a9244921b19/_tools/cometproc/cometproc/finish.py#L548). Test: [`cometproc/tests/test_chart_magnitude.py`](https://github.com/mayersjd/AstroProc/blob/970acad77428f10bbe4cc66f292a0a9244921b19/_tools/cometproc/tests/test_chart_magnitude.py).
54. <a id="ref-cometproc-science-afrho"></a>Code: [`cometproc/science.py, afrho`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/science.py#L241-L247).
55. <a id="ref-cometproc-test_science-test_afrho"></a>Test: [`cometproc/tests/test_science.py, test_afrho`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_science.py#L123).
56. <a id="ref-cometproc-science-tail_model"></a>Code: [`cometproc/science.py, tail_model`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/science.py#L96).
57. <a id="ref-cometproc-science-kepler"></a>Code: [`cometproc/science.py, kepler`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/science.py#L52).
58. <a id="ref-finson1968"></a>M. L. Finson and R. F. Probstein (1968), "A theory of dust comets. I. Model and equations", *The Astrophysical Journal* 154, 327-352, [doi:10.1086/149761](https://doi.org/10.1086/149761).
59. <a id="ref-cometproc-test_science-test_kepler_circular_and_hyperbolic"></a>Tests: [`cometproc/tests/test_science.py, test_kepler_circular_and_hyperbolic`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_science.py#L19) and [`test_tail_model_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_science.py#L51).
60. <a id="ref-arxiv2610.33167"></a>"Empirical brightening model for distant long-period comets" (2026), [arXiv:2610.33167](https://arxiv.org/abs/2610.33167): the traditional H, n model, which JPL Horizons and the Minor Planet Center fit.
61. <a id="ref-cometproc-lightcurve-fit_law"></a>Code: [`cometproc/lightcurve.py, fit_law`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/cometproc/lightcurve.py#L114).
62. <a id="ref-cometproc-test_lightcurve-test_fit_recovers_h_and_n"></a>Test: [`cometproc/tests/test_lightcurve.py, test_fit_recovers_h_and_n`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/cometproc/tests/test_lightcurve.py#L78).
