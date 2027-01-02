"""The settings the shared building blocks read (frame sorting, calibration, stacking,
integration, finishing, rendering), with their defaults.

deepskyproc uses them as they are (they started as its settings), and cometproc builds a copy
with its own values on top (cometproc.config.deepsky_settings). Each tool's own config module
adds its sections, loads files and describes the settings for a GUI (astrocore.settings).
"""
from __future__ import annotations

DEFAULTS: dict = {
    "general": {
        "workers": 0,                 # 0 = as many as the processor and free memory allow, leaving some of both
        "review": False,              # pause at the review points (same as `run --review`)
        "review_points": ["inventory", "stack"],   # where a review pauses: after sorting, after stacking
        "output_dirname": "_processed",    # shared output folder in the library (as planetproc/eclipseproc)
        "combined_dirname": "combined",    # <library>\_processed\<object>\combined\<optics>\ (all nights together)
        # Target folders: names starting with a catalogue designation, e.g. "M42 - Great Orion Nebula",
        # "NGC 7000", "IC 434", "Sh2-155", "C 20", "B33", or with the catalogue's full name, "Barnard 33" (regular
        # expressions, case-insensitive)
        "target_match": [r"^(M|Messier|NGC|IC|Sh\s?2-?|Sharpless(\s?2-)?|C|Caldwell|B|Barnard|LDN|LBN|vdB|Mel|Melotte|Cr|Collinder|Abell|"
                         r"Arp|UGC|PGC)\s?-?\d+\b"],
        # "catalogue": target folders are the ones named as above; "any": every folder at the top of
        # the library that holds raw files is a target (calibration-named folders and the
        # exclusions below aside), so any folder names work
        "target_mode": "catalogue",
        "target_include": [],         # extra folder names to treat as targets, e.g. ["Night Sky"]
        "target_exclude": [r"^C\s?\d{4}", "comet", "eclipse", "lunar", "moon", "jupiter", "saturn",
                           "mars", "venus", "planet", "sun\\b"],
        "skip_folders": [r"manual", r"process", r"\bedit", r"export", r"\bfinal", r"backup", r"^te?mp$"],  # folders
                                      # never searched for targets (regular expressions): your own processing
                                      # and exports, e.g. a DSS result in a "Manual Processing" folder
        "calibration_dirs": ["Cameras"],   # calibration library folders under the library (Bias/Darks/Flats/Dark Flats)
        "calibration_auto_dirs": True,     # top-level library folders named like Darks/Flats/Bias/Calibration are calibration libraries too
        "min_session_files": 5,       # a night needs at least this many raw files
        "small_sets": True,           # a target with no night that big is still processed (stacked from even 1 frame)
        "night_split_hour": 12,       # camera-clock hour where one night ends and the next begins
        "telescope_label": "telescope",    # optics name for frames with no lens focal length in EXIF
    },
    "inventory": {
        "folder_hints": True,         # trust "bias"/"dark"/"flat" in folder names
        "bias_max_exposure": 0.001,   # dark-looking frames this short (s) are bias
        "min_stars": 12,              # a light frame shows at least this many stars ...
        "star_sigma": 5.0,            # star detection threshold (x background noise)
        "flat_min_snr": 5.0,          # starless frame with signal >= 5x its noise and ...
        "flat_max_exposure": 5.0,     # ... exposure up to 5 s is a flat
        "light_min_structure": 15.0,  # ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core)
        "exposure_tolerance": 0.15,   # exposures within +/-15% are stacked together
        "contact_sheets": True,
        # Automatic rejection, relative to the frame's own light group (same night, optics, ISO, exposure)
        "reject_fwhm_ratio": 1.5,     # star size above 1.5x the group median: soft (focus, seeing, shake)
        "reject_elongation": 1.6,     # star elongation (major/minor axis) above this: trailing or wind
        "reject_elongation_ratio": 1.3,    # ...or 1.3x the group median, whichever is larger
        "reject_star_ratio": 0.5,     # fewer than half the group's median star count: cloud, haze, dew
        "reject_background_ratio": 2.5,    # sky 2.5x brighter than the group median: twilight, Moon, cloud glow
        "flat_check": True,           # rank candidate flats by how well they explain the lights' vignetting
        "flat_check_frames": 5,       # frames read per candidate flat for that check
        "flat_exposure_check": True,  # measure each flat set's level against the target, suggest an exposure
        "flat_target_level": 0.45,    # flats' target level, as a share of the camera's range (black to clip)
        "flat_level_low": 0.2,        # flats below this share of the range are under-exposed ...
        "flat_level_high": 0.75,      # ... and above it over-exposed (the sensor stops being linear)
        "dark_max_lit_adu": 0.3,      # a 'dark' this much brighter (ADU) in the middle than in the corners
                                      # caught light (cover leak, cloud): rejected, not used as a dark
    },
    "calibrate": {
        "clip_sigma": 3.0,            # sigma clipping when combining frames
        "max_frames": 64,             # use at most this many frames per master (evenly spaced)
        "dark_exposure_tolerance": 0.15,   # a dark matches a light within +/-15% exposure
        "scale_darks": True,          # no matching dark: bias + dark current scaled from another exposure (the least noisy)
        "min_dark_frames": 5,         # a matching dark set with fewer frames loses to a larger set scaled
        "dark_optimise": True,        # fit the dark current to each light (temperature changes, library darks)
        "flat_dust": True,            # a flat from another session: fill in the dust shadows that the lights don't have
        "flat_min_level": 0.10,       # flat below this fraction of its peak = outside the image circle
        "hot_sigma": 8.0,             # hot pixels: this many robust sigmas above the master dark's median
        "hot_from_lights": True,      # find hot pixels in the median of the lights: with a dark, the ones it doesn't have
        "cold_sigma": 10.0,           # cold pixels: this many robust sigmas below the master dark's median
        "cold_flat_level": 0.5,       # cold pixels: below this fraction of their neighbours in the flat (0 = off)
        "synthetic_flat": False,      # no flat: fit the vignetting to the lights' own sky and divide by it (approximate;
                                      # corrects the fall-off toward the corners, not dust)
        "bad_line_fraction": 0.5,     # a row or column with more than this share of bad pixels is dead
        "keep_bad_pixel_maps": True,  # keep each camera's bad-pixel map; a night with no darks uses it
        "share_library_masters": True,     # masters from the calibration library, or from frames in a target's folder that
                                      # several nights use, are built once and shared
        "workers": 0,                 # 0 = as many as the processor and free memory allow, leaving some of both
    },
    "stack": {
        "graphics_card": "off",       # "auto": stack on the computer's graphics card when it can (other
                                      # work, and the outlier methods other than "sigma", stay on the processor; the wgpu
                                      # package that it needs is added when it's missing), or "off"
        "bands": "auto",              # stack in bands of rows so a large sensor fits in memory: "auto" (only when
                                      # one worker wouldn't fit whole), or a number (1 = the whole frame at once)
        "min_frames": 5,              # light groups with fewer frames are not stacked
        "max_stars": 150,             # stars used for registration
        "match_tol_px": 2.0,          # star match tolerance after alignment (full-res px)
        "min_matches": 8,             # matched stars needed to accept a frame's alignment
        "clip_sigma": 3.0,            # outlier rejection (satellites, planes, hot pixels, cosmic rays)
        "min_clip_frames": 5,         # rejection only where at least this many frames cover a pixel
        "rejection": "sigma",         # how outliers are found: "sigma" (each frame against the mean and spread of the
                                      # others), "winsorized" (against a centre and spread the outliers can't pull;
                                      # 3 more passes over the frames), "esd" (each pixel's values tested one by one;
                                      # the frames are read again for each band of rows, so best for smaller stacks),
                                      # or "auto" (ESD up to 20 frames, Winsorized above)
        "distortion": "auto",         # lens distortion between framings: "auto" (stars line up to the corners after the
                                      # camera was moved or turned; used only where the stars show it) or "off"
                                      # (shift, rotation and scale only); for aligning frames and nights
        "interpolation": "lanczos",   # "lanczos", "cubic" or "linear" (resampling when aligning)
        "drizzle": "off",             # Bayer drizzle for undersampled fields (short lenses, big pixels): "off", or the
                                      # stack's scale, 1.5 or 2 (x the sensor's pixels). Each raw sample keeps its own
                                      # colour and lands where it falls on the finer grid; needs dithered frames
        "saturation_level": 0.85,     # raw level (fraction of clipping) treated as saturated
        "normalise": "stars",         # "stars" (matched star fluxes) or "background" (noise scale)
        "local_normalization": "off", # each frame's sky matched to the reference's place by place, so a gradient that
                                      # moves during the night averages out: "off", "plane", "quadratic" or "smooth"
        "weights": "auto",            # "noise" (1/noise^2 after normalisation), "quality" (also sharpness, roundness, star count), "equal", or "auto" (quality when many frames are much softer or more trailed than the best, else noise)
        "pattern_removal": True,      # measure the fixed sensor pattern from the lights and remove it
                                      # (stops 'walking noise' streaks when frames drift without dithering)
        "pattern_frames": 24,         # frames used to measure it (memory: ~16 MB each)
        "pattern_min_frames": 10,     # smaller stacks skip it
        "deband_frames": True,        # remove each frame's row banding (DSLR read-out) before stacking;
                                      # only frames whose rows clearly differ more than noise are changed
        "trails": "mask",             # satellite and plane trails: "mask" (found in each frame and left out of it
                                      # before stacking), "report" (found and reported; the clipping alone
                                      # removes them), "off"
        "trail_sigma": 2.5,           # trail pixels: this many x the noise of the slightly smoothed frame
        "trail_min_length": 0.08,     # shortest trail, as a share of the frame's shorter side
        "outputs": {"tiff16": True, "float32": True, "fits": True, "xisf": False},   # the preview JPEGs are always
                                      # written; xisf: the linear stack for PixInsight too (stack.xisf)
        "jpeg_quality": 95,
        "workers": 0,                 # 0 = as many as the processor and free memory allow, leaving some of both (about
                                      # 210 bytes per sensor pixel each), at most 16; the stack is the same for any number
    },
    "integrate": {
        "min_star_matches": 8,        # matched stars to align a stack to the reference
        "gradient_match": "smooth",   # matching each stack's sky brightness to the reference: "smooth" surface, "quadratic", "plane", "offset"
        "colour_match": "quadratic",  # matching each stack's sky colour to the reference (same choices; "smooth" would
                                      # copy the reference night's large colour blotches onto every stack)
        "brightness_by_colour": True, # match each stack's brightness to the reference in red, green and blue apart, when
                                      # its stars are clearly redder or bluer: a target lower in the sky, or haze
        "colour_vignetting": True,    # even out each stack's colour from the middle of the field to its edge
                                      # (a flat that doesn't quite match leaves pink or blue corners)
        "flat_edges": True,           # take away the light that a flat which is a little off leaves along an edge of the
                                      # frame. Told from faint nebula by whether it stays put on the sensor or moves
                                      # with the stars, in all the nights that used the flat; in doubt it stays
        "saturation_feather_px": 6,   # soft hand-over where a long exposure saturates (HDR)
        "edge_feather_px": None,      # each stack's weight fades in over this distance from the edge of its field
                                      # (None = 8% of the width)
        "outputs": {"tiff16": True, "float32": True, "fits": True, "xisf": False},   # the preview JPEGs are always
                                      # written; xisf: the linear integration for PixInsight too (combined.xisf)
        "jpeg_quality": 95,
        "across_optics": "off",       # a target taken through more than one optics: "off" (a result per optics),
                                      # "align" (also line each up on the widest field and match its brightness:
                                      # all_optics/details/report.json, no new picture), "one_scale" (also one picture
                                      # from every optics at the widest field's image scale, in all_optics),
                                      # "inset" (also the widest field with the others blended in, in all_optics)
        "mosaic": "off",              # "on": frames that point at different places are panels of one large picture:
                                      # each panel is stacked by itself, and they are joined into one
        "inset_scale": "base",        # the inset's image scale: "base" (the widest field's) or "finest" (the
                                      # finest field's, when it fits in memory: pixels grow with the ratio squared)
    },
    "finish": {
        "engine": "auto",             # "auto" (GraXpert when installed, else built in), "builtin", "graxpert"
        "graxpert_path": None,        # GraXpert executable; None = look in _tools\\GraXpert, Program Files, PATH
        "graxpert_smoothing": 0.1,    # GraXpert background extraction smoothing (0..1)
        "graxpert_denoise_strength": 0.5,  # GraXpert AI denoising strength (0..1)
        "crop": "auto",               # "auto" = largest rectangle with data everywhere, "none"
        "crop_min_depth": 0.3,        # ...and at least this fraction of the full integration (when a weight map exists)
        "crop_margin": 0.01,          # trim this fraction more on each side
        "background_degree": 3,       # built-in sky model: polynomial degree (1 plane .. 4); higher follows more,
                                      # but can eat faint nebulosity that fills the frame
        "background_filled": True,    # when the nebula or galaxy the target folder is named after covers the whole
                                      # picture, by its catalogued size: a plane under the darkest parts instead, and a
                                      # stretch that takes the sky to be darker than the picture's median
        "background_cells": 32,       # sky sampled in about this many cells across
        "background_colour_detail": True,  # also remove a colour tint the polynomial can't follow (along an edge,
                                      # in a corner); the sky's brightness and the nebula's colour are left alone
        "deband": True,               # remove row/column banding (Canon read-out pattern) when it stands out
        "align_colours": True,        # correct colour fringes on stars (a lens's lateral chromatic aberration)
        "colour": "auto",             # "auto": star colours matched to Gaia when the picture can be plate-solved
                                      # (ASTAP installed, Gaia reachable or cached), else the star balance;
                                      # "photometric": the same, warning when it can't; "matrix": camera colour
                                      # matrix + star balance; "none"
        "photometric_min_stars": 20,  # photometric colour needs at least this many stars matched to Gaia
        "photometric_mag_limit": None,  # faintest Gaia stars downloaded (G); None = from the field size
        "filter_colour": "auto",      # colours behind a light-pollution filter that the gear setup names: "auto" (the
                                      # camera's colour matrix is adjusted by the filter's light curve, when the stars'
                                      # colours agree that it was in use) or "off"
        "chart": True,                # chart.jpg (with a plate solve): RA/Dec grid, NGC/IC/Messier objects, N/E
        "chart_max_labels": 40,       # label at most this many objects (Messier and named ones first)
        "chart_labels": ["stars", "sharpless", "barnard", "ldn", "abell", "asteroids", "comets"],  # what chart.jpg
                                      # labels besides NGC, IC and Messier: named stars; the nebula lists of Sharpless,
                                      # Barnard, Lynds (dark nebulae) and Abell (planetary nebulae); asteroids and
                                      # comets passing on the night (one-night pictures). [] = none of them
        "chart_moving_mag": 16.0,     # label asteroids and comets of this magnitude or brighter
        "star_white_balance": "auto", # make the average star white (also removes a filter's tint): "auto" (the
                                      # image's stars, unless few or unusual -- then the balance this camera and
                                      # optics gave on other targets), "image", "equipment", "none"
        "balance_min_stars": 40,      # fewer stars than this: the image's own balance isn't trusted (auto)
        "balance_tolerance": 1.3,     # own balance differs from the equipment's by more than this factor (auto)
        "deconvolution": "off",       # sharpen with the PSF measured from the stack's own stars (Richardson-Lucy, on
                                      # the linear picture before noise reduction; clipped stars and the sky's
                                      # noise are left alone): "off", "light", "normal" or "strong"
        "deconvolution_iterations": None,  # detailed: Richardson-Lucy iterations; None = from deconvolution
                                      # (light 6, normal 12, strong 25)
        "noise_reduction": "normal",  # noise reduction: "off", "light", "normal" or "strong" (sets denoise and
                                      # colour_denoise below, unless those are given)
        "denoise": None,              # detailed: luminance noise reduction (0 = off, 1 = normal, 2 = strong); None = from noise_reduction
        "colour_denoise": None,       # detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction
        "looks": ["natural", "hdr", "enhanced"],   # also "eye": as natural, stars always in their true colour
        "star_colour": "true",        # star colours in natural/hdr/enhanced: "true" (from each star's temperature:
                                      # pale, as the eye sees them), "measured" (each star's average camera colour,
                                      # vivid) or "white"
        "star_colour_amount": 1.0,    # how much star colour (0 = white, 1 = as chosen above, 1.5 = stronger)
        "star_saturation": 1.0,       # colour strength of the stars (1 = as painted above; the nebula's is saturation)
        "star_reduction": "off",      # make stars smaller so the nebula stands out: "off", "light" or "strong", or a
                                      # number from 0 to 1 (0.5 is light, 1 strong)
        "star_layers": "off",         # also write a starless and a stars-only picture of the natural look, for editing
                                      # elsewhere (a screen blend of the two gives the look back): "off", "auto"
                                      # (StarNet if found, else the classic method), "classic" or "starnet"
        "apart": False,               # stretch the nebula and the stars apart: the settings of the stretch then say how the
                                      # nebula looks, and the three below how the stars do, which are laid back on top.
                                      # The stars are taken out as star_layers says (StarNet if found, else classic)
        "apart_stretch": None,        # apart: how far the stars' faint glow is lifted, as stretch_level; None = as the nebula's
        "apart_brightness": 1.0,      # apart: the stars' brightness (0 = no stars, 1 = as they come out of the stretch)
        "apart_colour": 1.0,          # apart: the stars' colour strength (0 = grey, 1 = as they come out of the stretch)
        "starnet_path": None,         # StarNet's command-line program; None = look in _tools\\StarNet, Program Files, PATH
        "starnet_args": ["{input}", "{output}", "256"],   # StarNet's arguments ({input}/{output}: 16-bit TIFFs)
        "dualband": "auto",           # behind a dual-band filter (named in the gear setup), also write H-alpha and OIII
                                      # as pictures of their own and an HOO picture of the two: "auto" or "off"
        "dualband_oiii": None,        # how much OIII is strengthened in the HOO picture (1 = as strong as the stars'
                                      # light in it says); None = until faint OIII shows beside H-alpha
        "palette": "own",             # the colours of narrowband pictures, a mono camera's or a dual-band filter's HOO: "own" (as
                                      # each is named), "SHO", "HSO", "OHS", "HOO" (the lines that are red, green and blue: S is SII, H is H-alpha,
                                      # O is OIII) or "dynamic" (the mix goes by how bright the lines are in each place)
        "palette_ha": 1.0,            # how strong H-alpha is in them (1 = as balanced, 0 = left out)
        "palette_oiii": 1.0,          # how strong OIII is in them
        "palette_sii": 1.0,           # how strong SII is in them
        "eye_reference_k": 5800,      # a star this hot is white: in the eye look (the median star) and in
                                      # photometric colour (Sun-like); lower = warmer stars
        "eye_colour_scale": 1.0,      # eye: spread of temperatures (1 = as measured; <1 calmer, >1 stronger)
        "sky_colour": "compare",      # large colour blotches in the faint sky: "compare" (keep the colour the nights
                                      # agree on, fade the rest), "smooth" (fade colour where the sky has no
                                      # brightness to carry it), "neutral" (stronger: only bright nebula keeps
                                      # its colour) or "keep" (leave as stacked)
        "stretch": "normal",          # brightness of the faint parts: "gentle" (darker sky, quieter -- for short
                                      # total exposures), "normal" or "strong" (sets sky_level and shadows_mad below)
        "stretch_method": "natural",  # the curve: "natural" (an arcsinh curve, then the sky darkened while the faint
                                      # parts keep their brightness), "ghs" (the generalised hyperbolic stretch, its
                                      # contrast greatest at the sky; ghs_b, ghs_lp, ghs_hp below) or "arcsinh" (plain,
                                      # colour-preserving: every pixel keeps its colour ratios, finish.saturation unused)
        "ghs_b": 2.0,                 # ghs: the curve's shape (-5..15): 0 exponential, 1 harmonic, higher puts the
                                      # contrast more tightly at the sky, below 0 toward a logarithm (-1)
        "ghs_lp": 0.0,                # ghs: shadows kept straight below this (0..1 of the black-to-white range)
        "ghs_hp": 1.0,                # ghs: highlights kept straight above this (lower it to keep star cores from flattening)
        "sky_level": None,            # detailed: brightness of the sky in the pictures (0..1; normal 0.07, about 18 of
                                      # 255); None = from stretch
        "stretch_level": None,        # detailed: how far the faint parts are lifted: the sky's level before it is darkened
                                      # to sky_level (normal 0.15); None = from stretch
        "shadows_mad": None,          # detailed: black point this many noise levels below the sky (normal 2.8); None = from stretch
        "background_smoothing": 1.0,  # clean sky in the pictures: where there is only sky (no nebula, galaxy or star),
                                      # brightness and colour are averaged out (0 = off, 1 = normal, 2 = wider)
        "sky_smoothing_px": 12,       # ...over about this many pixels
        "sky_grain": 0.25,            # ...keeping this much of the sky's own texture (0 = perfectly smooth)
        "saturation": 1.25,           # colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid)
        "hdr_method": "log",          # hdr, enhanced: how bright cores are brought down: "log" (their own glow, before the
                                      # stretch) or "midtones" (after the stretch, by how bright the surroundings are,
                                      # which shows more fine detail inside a core)
        "hdr_scale": 0.02,            # hdr: size of the brightness 'base' that is compressed (fraction of width)
        "hdr_strength": 0.6,          # hdr: how much brighter-than-usual regions are compressed (0..1)
        "enhance_contrast": 0.6,      # enhanced: local contrast
        "enhance_scale_px": 12,       # enhanced: scale of that contrast (px)
        "enhance_saturation": 1.35,   # enhanced: extra colour on top of saturation
        "linear_prepared": True,      # write linear_prepared.fits: cropped, gradient removed, colour calibrated and not noise reduced,
                                      # for finishing by hand (12 MB per megapixel)
        "adjustable": True,           # keep adjust.npz, a half-size copy of the picture from before the stretch, so that
                                      # its look can be changed at once (about 2 MB per megapixel)
        "tiff16": True,
        "jpeg_quality": 95,
    },
    "platesolve": {                   # ASTAP (free, https://www.hnsky.org/astap.htm) for photometric colour and the chart
        "enabled": "auto",            # "auto" = when ASTAP is installed; True = warn if it isn't; False = never
        "astap_path": None,           # astap_cli / astap executable; None = look in the usual places
        "database": None,             # ASTAP star database, e.g. "d50"; None = ASTAP's own choice
        "radius_deg": 15,             # search radius around the object the folder is named after
        "timeout_s": 180,             # give ASTAP this long (s)
        "distortion": "auto",         # the lens's distortion in the plate solve: "auto" (from the picture's stars and
                                      # Gaia's, when they show one) or "off" (a flat projection)
        "check_stacks": True,         # plate-solve each stack and check its image scale against the gear setup's
    },
    "video": {
        "seconds_per_frame": 10.0,    # SER/AVI/MP4: average this much video into one frame
    },
    "render": {
        "gradient_degree": 1,         # previews only: sky gradient removed (0 = none, 1 = plane, 2 = quadratic)
        "stf_target": 0.20,           # previews: the sky background is stretched to this level
        "stf_shadows_mad": 2.8,       # previews: black point this many MADs below the background
        "hdr_strength": 600.0,        # HDR preview: asinh softening (higher = more compression of bright cores)
        "colour_saturation": 1.3,     # previews: colour boost after stretching
    },
}


def _limits() -> tuple[dict, dict]:
    """RANGES and NEEDS (astrocore.limits) of the settings above. A range is what makes sense, not what is allowed."""
    from .limits import either, needs, span, unless
    share = span(0, 1, 0.05)
    ranges = {
        "inventory.flat_target_level": span(0.2, 0.7, 0.05), "inventory.flat_level_low": span(0, 0.5, 0.05),
        "inventory.flat_level_high": span(0.5, 1, 0.05),
        "calibrate.bad_line_fraction": share, "calibrate.flat_min_level": share, "calibrate.cold_flat_level": share,
        "stack.saturation_level": span(0.5, 1, 0.01), "stack.trail_min_length": span(0.02, 1, 0.01),
        "stack.jpeg_quality": span(1, 100, 1), "integrate.jpeg_quality": span(1, 100, 1),
        "finish.graxpert_smoothing": share, "finish.graxpert_denoise_strength": share,
        "finish.crop_min_depth": share, "finish.crop_margin": span(0, 0.2, 0.005),
        "finish.background_degree": span(1, 4, 1), "finish.background_cells": span(8, 64, 4),
        "finish.photometric_min_stars": span(5, 200, 5, "stars"), "finish.photometric_mag_limit": span(8, 18, 0.5, "mag"),
        "finish.chart_max_labels": span(0, 200, 5, "labels"), "finish.chart_moving_mag": span(6, 22, 0.5, "mag"),
        "finish.balance_min_stars": span(10, 200, 5, "stars"), "finish.balance_tolerance": span(1, 3, 0.05),
        "finish.deconvolution_iterations": span(0, 50, 1), "finish.denoise": span(0, 3, 0.1),
        "finish.colour_denoise": span(0, 4, 0.1), "finish.star_colour_amount": span(0, 2, 0.05),
        "finish.star_reduction": {**span(0, 1, 0.05), "names": {"off": 0, "light": 0.5, "strong": 1}},
        "finish.star_saturation": span(0, 3, 0.05), "finish.eye_reference_k": span(3000, 10000, 100, "K"),
        "finish.eye_colour_scale": span(0, 2, 0.05), "finish.ghs_b": span(-5, 15, 0.1), "finish.ghs_lp": span(0, 1, 0.01),
        "finish.ghs_hp": span(0, 1, 0.01), "finish.sky_level": span(0.02, 0.3, 0.005),
        **{f"finish.palette_{k}": span(0, 3, 0.05) for k in ("ha", "oiii", "sii")},
        "finish.apart_stretch": span(0.03, 0.5, 0.01), "finish.apart_brightness": span(0, 1.5, 0.05),
        "finish.apart_colour": span(0, 2, 0.05),
        "finish.dualband_oiii": span(0.1, 10, 0.1), "finish.stretch_level": span(0.03, 0.5, 0.01), "finish.shadows_mad": span(0, 8, 0.1),
        "finish.background_smoothing": span(0, 2, 0.1), "finish.sky_smoothing_px": span(2, 60, 1, "px"),
        "finish.sky_grain": share, "finish.saturation": span(0, 3, 0.05), "finish.hdr_scale": span(0.002, 0.1, 0.002),
        "finish.hdr_strength": share, "finish.enhance_contrast": span(0, 2, 0.05),
        "finish.enhance_scale_px": span(2, 60, 1, "px"), "finish.enhance_saturation": span(0, 3, 0.05),
        "finish.jpeg_quality": span(1, 100, 1),
        "render.stf_target": span(0.05, 0.5, 0.01), "render.colour_saturation": span(0, 3, 0.05),
        "render.gradient_degree": span(0, 2, 1),
    }
    graxpert = needs("finish.engine", "auto", "graxpert")
    photometric = needs("finish.colour", "auto", "photometric")
    denoised = [unless("finish.denoise", 0), either(unless("finish.denoise", None), unless("finish.noise_reduction", "off"))]
    painted = needs("finish.looks", "natural", "hdr", "enhanced")
    flats, trails, pattern = (needs("inventory.flat_exposure_check", True), unless("stack.trails", "off"),
                              needs("stack.pattern_removal", True))
    solve = unless("platesolve.enabled", False)
    starnet = [either(needs("finish.star_layers", "auto", "starnet"), needs("finish.apart", True))]
    need = {
        "inventory.flat_check_frames": [needs("inventory.flat_check", True)],
        "inventory.flat_target_level": [flats], "inventory.flat_level_low": [flats], "inventory.flat_level_high": [flats],
        "calibrate.min_dark_frames": [needs("calibrate.scale_darks", True)],
        "stack.trail_sigma": [trails], "stack.trail_min_length": [trails],
        "stack.pattern_frames": [pattern], "stack.pattern_min_frames": [pattern],
        "general.target_match": [needs("general.target_mode", "catalogue")],
        "integrate.inset_scale": [needs("integrate.across_optics", "inset")],
        "finish.graxpert_path": [graxpert], "finish.graxpert_smoothing": [graxpert],
        "finish.graxpert_denoise_strength": [graxpert, *denoised],
        "finish.crop_min_depth": [needs("finish.crop", "auto")], "finish.crop_margin": [needs("finish.crop", "auto")],
        "finish.photometric_min_stars": [photometric, solve], "finish.photometric_mag_limit": [photometric, solve],
        "finish.filter_colour": [photometric, solve],
        "finish.chart": [solve], "finish.chart_max_labels": [needs("finish.chart", True), solve],
        "finish.chart_labels": [needs("finish.chart", True), solve],
        "finish.chart_moving_mag": [needs("finish.chart", True), solve, needs("finish.chart_labels", "asteroids", "comets")],
        "finish.balance_min_stars": [unless("finish.star_white_balance", "none")],
        "finish.balance_tolerance": [needs("finish.star_white_balance", "auto")],
        # a detailed setting that is given wins over the preset it belongs to
        "finish.deconvolution": [needs("finish.deconvolution_iterations", None)],
        "finish.noise_reduction": [either(needs("finish.denoise", None), needs("finish.colour_denoise", None)),
                                   unless("finish.denoise", 0)],
        "finish.colour_denoise": denoised,
        "finish.stretch": [either(needs("finish.sky_level", None), needs("finish.shadows_mad", None),
                                  needs("finish.stretch_level", None))],
        "finish.stretch_level": [needs("finish.stretch_method", "natural")],
        "finish.star_colour": [painted], "finish.star_colour_amount": [painted, unless("finish.star_colour", "white")],
        "finish.star_saturation": [unless("finish.stretch_method", "arcsinh")],
        "finish.saturation": [unless("finish.stretch_method", "arcsinh")],
        "finish.dualband_oiii": [needs("finish.dualband", "auto")],
        **{f"finish.apart_{k}": [needs("finish.apart", True)] for k in ("stretch", "brightness", "colour")},
        "finish.starnet_path": starnet, "finish.starnet_args": starnet,
        "finish.eye_reference_k": [either(photometric, needs("finish.looks", "eye"), needs("finish.star_colour", "true"))],
        "finish.eye_colour_scale": [either(needs("finish.looks", "eye"), needs("finish.star_colour", "true"))],
        **{f"finish.{k}": [needs("finish.stretch_method", "ghs")] for k in ("ghs_b", "ghs_lp", "ghs_hp")},
        "finish.sky_smoothing_px": [unless("finish.background_smoothing", 0)],
        "finish.sky_grain": [unless("finish.background_smoothing", 0)],
        "finish.hdr_method": [needs("finish.looks", "hdr", "enhanced"), unless("finish.hdr_strength", 0)],
        "finish.hdr_strength": [needs("finish.looks", "hdr", "enhanced")],
        "finish.hdr_scale": [needs("finish.looks", "hdr", "enhanced"), unless("finish.hdr_strength", 0)],
        "finish.enhance_contrast": [needs("finish.looks", "enhanced")],
        "finish.enhance_scale_px": [needs("finish.looks", "enhanced"), unless("finish.enhance_contrast", 0)],
        "finish.enhance_saturation": [needs("finish.looks", "enhanced")],
        **{f"platesolve.{k}": [solve] for k in ("astap_path", "database", "radius_deg", "timeout_s", "distortion", "check_stacks")},
    }
    return ranges, need


RANGES, NEEDS = _limits()
