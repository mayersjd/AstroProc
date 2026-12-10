# How planetary processing works

This page explains the methods behind [planetary processing](README.md): what each step does, why,
where the method comes from, and which test checks it. It is for readers who want to know how far to
trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings).

## Lucky imaging

The air above a telescope bends light a little differently from one moment to the next, so a planet
blurs and shimmers. In very short exposures the air is frozen, and now and then it is calm enough
that a frame comes out nearly as sharp as the telescope allows [1]. Lucky imaging films many short
frames, keeps the sharpest, and averages them: averaging lowers the noise that each short frame
carries [2]. Different parts of the disc are sharp at different moments [1], which is why the
sharpest frames are chosen for small areas of the disc separately (alignment points, below).

## From frames to a stack

### Calibration

Each frame has a master dark of the same camera, frame size, gain and exposure (within 15 %, `calibration.max_exposure_mismatch`) subtracted, or a
master bias when no dark matches [3]. Hot pixels are found in the dark, or, without one, in the median
of the capture's own frames, and replaced [4]. A flat of the same camera, frame size and session,
less its dark or bias, divides each frame of a raw capture [3]. A planet usually moves enough on the
sensor that dust shadows average out, so a flat matters most with good tracking and at long focal
ratios.

### Finding and grading the planet

The planet is found in every frame: its centre, size, signal-to-noise ratio and whether it is
saturated. A square around it is cut out, keeping the camera's colour pattern [5]. Frames whose size,
brightness or shape is far from the rest (dropped or broken frames, cloud) are rejected [6]. Each
remaining frame is graded by its **gradient energy**: how strongly the brightness changes from pixel to
pixel, after slight smoothing, which is higher for a sharper frame [7].

### The rotation limit

A planet turns while you film it, and its details move across the disc. Near the centre of a disc
`d` pixels across, a planet with rotation period `P` moves its details by `π·d·t / P` pixels in time
`t`. Only frames from a stretch of time short enough that this stays under `stack.max_rotation_smear_px`
(0.8 px) are stacked; when the capture is longer, the stretch with the most good frames is used [8].
For Jupiter, the period is set in `planets.Jupiter.rotation_period_h` (#166 asks which of Jupiter's
rotation systems it should be).

### Alignment

Each frame is aligned to a reference made from the best frames, by cross-correlation refined to a
fraction of a pixel with the upsampled discrete Fourier transform of Guizar-Sicairos, Thurman and
Fienup [9]. The test shifts a synthetic disc by known amounts and requires the shift to be found within
0.08 px [10].

For a disc of 60 px or more, the disc is also split into a grid of **alignment points**. Each point is
aligned on its own and smoothly warped into place, and each point keeps its own sharpest frames [11].

### How many frames are kept

Each alignment point keeps a share of the frames, `stack.keep_fraction`. Left on `auto`, the share
follows the frame count, from 25 % to 50 %, and is raised towards 50 % when the seeing was even through the
capture. The evenness is the frames' 90th-percentile grade over their 10th. At 1.12 or less the share is
50 %; at 1.16 or more it is left as it was; in between it goes over in a straight line [12]. The test checks the rule on grades with a known spread [13].

### The noise image

The frames are stacked twice more, in two halves. The two half-stacks hold the same planet but
independent noise, so their difference measures the stack's noise at every scale and place; it is
saved as `noise_linear.tif` [14]. The sensor's fixed pattern, which both halves share, is measured
from the sky around the planet and added [15].

With alignment points, each frame's shift at a point is measured on that point's own noisy patch, so
noise that happens to look like the reference is moved into line with it, the same way in both
halves. The half-stacks' difference then misses it. This is the bias known in cryo-electron
microscopy as "Einstein from noise" [16]. To bound it, the same frames are also stacked aligned as a
whole, which is far less biased, and the noise image is raised, scale by scale, to at least that
stack's half-difference [17].

`stack.split_alignment` (off by default) removes the bias at its source on raw colour frames. Each
2×2 block of the colour pattern is split in two like a chessboard. Each half is stacked with
shifts measured on the other half, so no frame's noise aligns itself [18]. The shifts, measured on half
the light, are less precise, which is why it is off by default.

### Drizzle

The stack is at the camera's own resolution. `stack.drizzle` (1.5 or 2) places each pixel of each
frame onto a finer grid instead, the method of Fruchter and Hook [19]. Its default, `auto`, stays at
the camera's own resolution, because the finish's sharpening, fitted to stacks at that resolution,
brings out mottling at finer scales [20].

## The finish

### The reference style

Comparing unsharpened stacks with pictures made from them by hand in AutoStakkert and RegiStax showed
that the hand processing amounts to one linear filter and a black point [21]. Each spatial frequency
`f`, in cycles per pixel, is multiplied by

    T(f) = (1 + s·(2π·σ·f)²) · exp(−(f·σ / c)²)

where `σ` is the stack's blur measured at the limb, `s` the strength and `c` the cut-off [21]. Detail a
little larger than the blur is boosted most; larger scales are left alone; anything finer than the blur
lets through is removed. The colour is filtered the same way, a little more strongly [21]. The test
checks the filter's shape [22].

The **reference** stores what its pictures look like, in numbers that don't depend on the capture:
the contrast of fine structure against the belts' own contrast, and the belts' contrast, measured in
fractions of the disc's diameter [23]. Each capture of the reference's planet is then fitted. The
strength with which this stack reaches the reference's look is solved for. The result moves
`post.adapt`, by default half, of the way from the reference's strength towards it, never outside 0.5 to 1.6 times
the reference's [24]. The test checks that a blurrier stack gets more and a crisp one less, within
those bounds [25]. A disc under 36 px is too small to measure [23].

Three limits keep the sharpening away from artefacts:

- **Noise:** at each frequency, the boost is scaled by how far the disc's signal stands above the noise
  measured from the half-stacks, so a noisy stack is sharpened less [26].
- **Grain:** for the reference's planet, the finished picture's grain is measured directly and held to
  1.25 times the reference's [27].
- **The limb:** outside the planet, the result stays within the values the stack has nearby, so no halo
  forms, and the colour boost fades at the limb [28].

A compressed capture, such as a phone video, gets a quarter of the sharpening, because compression
leaves edges that ring; an overexposed disc gets gentle sharpening [29].

### The faithful finish (experimental)

The faithful finish restores what the data measurably holds, and nothing more [30]:

- **Noise at every scale and place**, from the noise image, decides how far to restore: a Wiener filter
  [31], weighed by where the noise is, so bright zones keep their detail and dark belts are smoothed
  [32].
- **The telescope's resolution limit**: a circular aperture `D` passes no detail finer than `D/λ`
  cycles per radian [33]. From the setup's aperture and the measured image scale, nothing finer is
  restored, and the restoration goes only as far as the telescope's own response [34].
- **The blur**, measured against how a planet's detail is shared out across scales:
  - Jupiter, Saturn's globe, Uranus and Neptune: from Hubble's OPAL maps [35][36], each year drawn as
    seen from Earth [37]. The capture's own year is used when there is one within a year [38].
  - Saturn: first from its limb, where the rings leave it clear; with the rings nearly edge-on, from
    the OPAL curve [39].
  - Mars: from its albedo map from Mars Global Surveyor's Thermal Emission Spectrometer [40][41].
  - Venus and Mercury: nothing can be measured, so nothing is restored [42].
- **Each colour on its own**: its own diffraction limit, and the smear the air's dispersion leaves
  inside it [43].
- **The planet's colour**: its published geometric albedos in the blue, green and red bands [44][45],
  read at the middle of a colour camera's channels [46].

The glow the air scatters around the planet is measured in the sky beyond the limb and taken out [47].
The brightness stays linear, with the planet's brightest just below white and no black point [30].

What it doesn't do: noise that both half-stacks share, and so the noise image misses, comes out as
grain. The reference style's grain limit isn't applied here [30].

## Checking the gear

The planet's diameter in pixels is measured by fitting a limb-darkened disc, blurred by the seeing, to
the best frames; for Saturn, the span of its rings [48]. The darkening towards the limb follows
Minnaert's law, `μ^k` [49]. The planet's size in arcseconds that night comes from JPL Horizons [50], or
from a built-in ephemeris offline, which the test compares with Horizons' values [51]. With the setup's
image scale, that predicts the diameter in pixels; more than 10 % off pauses the run [52].

## Capture advice: the focal ratio

A telescope passes no detail finer than `1/(λ·N)` cycles per millimetre on the sensor, where `N` is the
focal ratio [33]. To sample that, a pixel `p` must be at most half of a cycle: `N ≥ 2p/λ`, or about
`3.6·p` for green light (`p` in micrometres). The advice calls 3 to 5 times the pixel size well
sampled: f/11 to f/19 for 3.75 µm pixels [53]. The test checks the advice on an oversampled setup [54].

## Combining a night's captures

### Pooled frames

Captures of one planet with the same camera and image scale, less than 20 minutes apart, are stacked
as one, choosing the best frames across all of them. Each capture's grades are divided by its own
median first, so a noisier capture isn't favoured [55]. The frames come from a window short
enough that the disc's centre turns by no more than `combine.max_rotation_blur`, by default half the blur
measured in the stacks [56].

### Across image scales

Stacks at different image scales are resampled to the finest one, by the ratio of their measured disc
sizes, and lined up. They are combined spatial frequency by spatial frequency, each weighted by its own signal
over its noise there [57]. The test checks this against a known answer: a fine noisy stack and a coarse
clean one combine nearer the truth than either [58].

### Derotation

Each stack's details are moved back to where they were at one moment. Every point of the disc is treated as a
point on the planet's flattened globe, and turned about its axis by the rotation between the two
times [59]. The axis's direction comes from the planet's outline, or for a round planet from the direction
that best lines up the stacks' details [59]. The tests render a textured globe at several times, and
check that a derotated stack matches the truth, that the axis is found, and that derotated stacks
combine nearer the truth than one alone [60].

## Testing against a known answer

`tools/truth_test.py` films a planet whose every detail is known, drawn from its OPAL map. The light passes
through a simulated telescope and a turbulent atmosphere with Kolmogorov statistics, set by Fried's
parameter `r0` [61][62], onto a colour sensor with photon and read noise. The tool runs the result through stacking and
both finishes, and measures, ring by ring of spatial frequency, how much of the true detail each
result holds and how much else it adds [63]. It needs the OPAL maps, about 750 MB, which
`tools/opal_maps.py` downloads [64].

`tools/truth_calibrate.py` makes the simulation match one real capture, and compares the alignment
methods on it [65].

These tools measure; the guide states only what the unit tests above check.

## References

1. D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658.
2. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
3. [`planetproc/config.py`, `calibration`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L46-L54) and [`astrocore/lucky/calib.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/calib.py). Test: [`planetproc/tests/test_planet_flats.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_flats.py).
4. [`astrocore/lucky/disctool.py`, the hot-pixel map](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/disctool.py#L418). Test: [`astrocore/tests/test_lucky.py`, `test_keep_share_and_hot_pixels`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L106).
5. [`planetproc/detect.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/detect.py).
6. [`astrocore/lucky/stack.py`, the frames rejected](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L643).
7. [`astrocore/lucky/imgutil.py`, `gradient_energy`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/imgutil.py#L46).
8. Code: [`planetproc/stack.py`, `_rotation_window`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/stack.py#L176-L190). Test: [`astrocore/tests/test_lucky.py`, `test_the_time_window_is_the_tools`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L75).
9. M. Guizar-Sicairos, S. T. Thurman and J. R. Fienup (2008), "Efficient subpixel image registration algorithms", *Optics Letters* 33(2), 156-158, [doi:10.1364/OL.33.000156](https://doi.org/10.1364/OL.33.000156). Code: [`astrocore/lucky/align.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/align.py#L5).
10. Test: [`astrocore/tests/test_lucky.py`, `test_registration_is_sub_pixel`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L44-L50).
11. Code: [`astrocore/lucky/stack.py`, `LOCAL_ALIGN_MIN_PX`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L651). Test: [`planetproc/tests/test_noise.py`, `test_alignment_points_get_the_floor`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L113).
12. [`astrocore/lucky/stack.py`, `keep_fraction` "auto"](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L510-L518).
13. Test: [`planetproc/tests/test_noise.py`, `test_the_share_of_frames_kept`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L160-L181).
14. Code: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L320). Test: [`astrocore/tests/test_lucky.py`, `test_stack_and_its_noise_image`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L56).
15. Test: [`planetproc/tests/test_noise.py`, `test_the_fixed_pattern_is_in_the_noise_image`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L50).
16. R. Henderson (2013), "Avoiding the pitfalls of single particle cryo-electron microscopy: Einstein from noise", *Proceedings of the National Academy of Sciences* 110(45), 18037-18041, [doi:10.1073/pnas.1314449110](https://doi.org/10.1073/pnas.1314449110).
17. Test: [`planetproc/tests/test_noise.py`, `test_the_noise_floor_raises_only_what_falls_short`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L92).
18. Code: [`astrocore/lucky/stack.py`, the split](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L653-L657). Tests: [`test_split_halves_see_independent_noise`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L121) and [`test_alignment_points_on_bayer_frames_can_use_the_split`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L134).
19. A. S. Fruchter and R. N. Hook (2002), "Drizzle: a method for the linear reconstruction of undersampled images", *Publications of the Astronomical Society of the Pacific* 114, 144-152, [doi:10.1086/338393](https://doi.org/10.1086/338393).
20. [`planetproc/config.py`, `stack.drizzle`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L67) and [`astrocore/lucky/stack.py`, `_drizzle_plan`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L721).
21. [`planetproc/post.py`, the fitted filter](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L10) and [its values](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L49). The hand-made results are the built-in reference, [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/reference.py).
22. Test: [`planetproc/tests/test_post.py`, `test_transfer_is_the_fitted_shape`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L81).
23. Code: [`planetproc/look.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/look.py#L24). Test: [`planetproc/tests/test_reference.py`, `test_look_numbers_do_not_depend_on_sampling_or_brightness`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L43).
24. [`planetproc/post.py`, `ADAPT_RANGE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L53) and [`post.adapt`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L110).
25. Test: [`planetproc/tests/test_reference.py`, `test_per_capture_fit_moves_towards_the_references_look`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L154).
26. Test: [`planetproc/tests/test_post.py`, `test_noisy_stack_is_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L133).
27. Code: [`planetproc/post.py`, `GRAIN_ALLOW`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L55). Test: [`test_grain_is_held_to_the_references`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L148).
28. Test: [`planetproc/tests/test_post.py`, `test_no_halo_outside_the_limb`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L104).
29. Code: [`planetproc/post.py`, `LOSSY_STRENGTH`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L54). Test: [`test_lossy_and_overexposed_are_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L195).
30. Code: [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py). Test: [`planetproc/tests/test_faithful.py`, `test_faithful_finish_restores_and_keeps_the_sky`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L85). Experimental: #134.
31. R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering. Code: [`astrocore/lucky/restore.py`, `wiener_transfer`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L226).
32. Test: [`planetproc/tests/test_faithful.py`, `test_local_wiener_keeps_detail_where_the_signal_is`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L154).
33. J. W. Goodman (2005), *Introduction to Fourier Optics*, 3rd edition, Roberts & Company, ISBN 0-9747077-2-4: chapter 6, frequency analysis of optical imaging systems.
34. Code: [`astrocore/lucky/restore.py`, `diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L36-L41). Tests: [`test_diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L25) and [`test_the_target_is_the_telescope`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L176).
35. A. A. Simon, M. H. Wong and G. S. Orton (2015), "First results from the Hubble OPAL program: Jupiter in 2015", *The Astrophysical Journal* 812, 55, [doi:10.1088/0004-637X/812/1/55](https://doi.org/10.1088/0004-637X/812/1/55).
36. The OPAL maps: NASA/ESA Hubble Space Telescope, OPAL program GO13937 (PI A. Simon), archived by the Space Telescope Science Institute, [doi:10.17909/T9G593](http://dx.doi.org/10.17909/T9G593). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
37. [`planetproc/faithful.py`, `BALANCE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L87-L95), measured with [`tools/opal_balance.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/opal_balance.py). Test: [`test_blur_from_balance_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L32).
38. Test: [`planetproc/tests/test_faithful.py`, `test_the_capture_year_picks_its_hubble_curve`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L110).
39. Code: [`planetproc/limbfit.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/limbfit.py). Tests: [`test_limb_fit_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L50) and [`test_rings_edge_on_leave_the_limb_to_the_balance`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L144).
40. P. R. Christensen et al. (2001), "Mars Global Surveyor Thermal Emission Spectrometer experiment: investigation description and surface science results", *Journal of Geophysical Research* 106(E10), 23823-23871, [doi:10.1029/2000JE001370](https://doi.org/10.1029/2000JE001370).
41. The map: MGS TES bolometric albedo, USGS Astrogeology Science Center; [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L103).
42. Test: [`planetproc/tests/test_faithful.py`, `test_venus_is_not_restored_and_mars_uses_its_map`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L118).
43. Code: [`astrocore/lucky/restore.py`, `dispersion_smear`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L297). Test: [`test_dispersion_smear_and_its_correction`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L166).
44. A. Mallama, B. Krobusek and H. Pavlov (2017), "Comprehensive wide-band magnitudes and albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33, doi:10.1016/j.icarus.2016.09.023.
45. A. Mallama and J. L. Hilton (2018), "Computing apparent planetary magnitudes for The Astronomical Almanac", *Astronomy and Computing* 25, 10, arXiv:1808.01973: the bands' effective wavelengths.
46. Code: [`planetproc/faithful.py`, `ALBEDO` and `CAMERA_RGB_UM`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L55-L66). Test: [`test_true_colour_from_the_albedos`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L18).
47. Test: [`planetproc/tests/test_faithful.py`, `test_the_glow_is_measured_and_taken_out`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L62).
48. Tests: [`planetproc/tests/test_planet_gear.py`, `test_measure_disc_limb_darkened_and_blurred`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L96) and [`test_saturn_ring_tilt`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L53).
49. M. Minnaert (1941), "The reciprocity principle in lunar photometry", *The Astrophysical Journal* 93, 403-410, [doi:10.1086/144279](https://doi.org/10.1086/144279).
50. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`astrocore/horizons.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/horizons.py).
51. Test: [`planetproc/tests/test_planet_gear.py`, `test_builtin_ephemeris_matches_horizons`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L43).
52. Code: [`astrocore/lucky/gearcheck.py`, `SCALE_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/gearcheck.py#L32). Test: [`test_disc_check_ok_and_missing_barlow`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L187).
53. [`astrocore/advisor.py`, `lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/advisor.py#L164-L167).
54. Test: [`astrocore/tests/test_advisor.py`, `test_capture_oversampled_dim_rotation`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_advisor.py#L211).
55. Code: [`planetproc/combine.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine.py), [`astrocore/lucky/stack.py`, the grades divided](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L405) and [`planetproc/config.py`, `combine`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L72-L84). Tests: [`test_candidates_group_by_night_camera_and_gap`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L72) and [`test_run_writes_a_combined_result`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L140).
56. [`planetproc/combine.py`, the rotation blur allowed](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine.py#L143).
57. Code: [`planetproc/combine_scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine_scales.py) and [`astrocore/scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/scales.py). Test: [`test_run_combines_across_image_scales`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L204).
58. Test: [`astrocore/tests/test_scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_scales.py).
59. [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/derotate.py).
60. Tests: [`test_derotation_map_turns_back_to_the_truth`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L65), [`test_the_axis_is_found_from_the_stacks`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L98) and [`test_derotated_stacks_combine_nearer_the_truth`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L118).
61. D. L. Fried (1966), "Optical resolution through a randomly inhomogeneous medium for very long and very short exposures", *Journal of the Optical Society of America* 56(10), 1372-1379.
62. Fried's parameter `r0` and its use: D. L. Fried (1978), reference 1.
63. [`planetproc/tools/truth_test.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/truth_test.py).
64. [`planetproc/tools/opal_maps.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/opal_maps.py).
65. [`planetproc/tools/truth_calibrate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/truth_calibrate.py).
