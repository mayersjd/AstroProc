# Synthetic nights: test data for gear you don't own

`dev/synthetic_night.py` writes a deep-sky night as a camera and telescope (or lens) of your choice would
have taken it: lights, darks, flats and bias in a photo library, and beside them the answers the tools
should find. Use it to try a feature on gear nobody on the project owns, to reproduce a bug report
without the reporter's files, or to write a test with a known answer. Nothing in it is a real photo.

It makes deep-sky nights only (deepskyproc). Planets, the Sun and Moon, and comets have their own
generators in the tools' tests and in [`sample_data`](../sample_data); they may join this one later.

## Quick start

From `_tools`, with any tool's environment (deepskyproc's has everything it needs):

```
python dev/synthetic_night.py --list cameras ASI              # names in the built-in gear list
python dev/synthetic_night.py --list optics Esprit
python dev/synthetic_night.py --out D:\Synth --camera "ZWO ASI2600MC Pro" --optic "Sky-Watcher Esprit 100ED" --target "M 42" --object-sb 21
```

The stars come from Gaia's catalogue. When its servers don't answer, the generator makes up a star field and says so. `--object-sb 21`
draws the nebula fainter than it is, so that enough stars show through it for deepskyproc to line the lights up, with either field
(*Enough stars?*, below) [[1](#ref-synthetic-night-stars)].

That writes, in a few seconds:

```
D:\Synth\
  library\M 42\2026-03-14\        12 lights (Light_000.fits ...), and Darks\, Flats\, Bias\
  synthetic_gear.json             the camera, the telescope and one setup joining them (locked)
  truth\M 42\2026-03-14\truth.json   the answers (below)
  truth\M 42\2026-03-14\sky.fits     the noise-free sky
  gaia_cache\                     the stars downloaded for the field, kept for next time
```

Run deepskyproc on it with the night's gear file, from its folder:

```
cd deepskyproc
set ASTRO_GEAR=D:\Synth\synthetic_gear.json                     (macOS/Linux: export ASTRO_GEAR=...)
.venv\Scripts\python.exe -m deepskyproc run --root D:\Synth\library
```

It matches the night's setup by itself: an astronomy camera's FITS frames by the telescope's focal
length in their headers (`FOCALLEN`), a DSLR's raws (no focal length on a telescope) by the camera's
locked setup.

The same command always writes the same night (`--seed`, 1 unless given). An `--out` whose `library`
already holds files is refused: nothing is overwritten [[2](#ref-synthetic-night-same)].

## Choosing the gear

`--camera`, `--optic` and `--accessory` (a reducer or Barlow; repeat it for more) name parts as in a
gear file. They come from `--gear FILE` if you give one (your own `astro_gear.json`, say) and otherwise
from the built-in list that AstroProc's Gear tab offers (over 200 cameras and 260 telescopes and lenses). The image scale, field and aperture follow from them.

- **Astronomy cameras** write 16-bit FITS with the headers NINA, SharpCap and ASIAIR write
  (`IMAGETYP`, `EXPTIME`, `GAIN`, `OFFSET`, `DATE-OBS`, `INSTRUME`, `TELESCOP`, `FOCALLEN`, `XPIXSZ`,
  and `BAYERPAT` for a colour camera; a mono camera writes grey frames). Unless told otherwise: gain
  1 e⁻/ADU, offset 500 ADU, read noise 2 e⁻, dark current 0.01 e⁻/s.
- **DSLR and mirrorless cameras** write DNG raws (`sample_data/dng.py`), read through LibRaw like a
  CR2 or NEF, with the camera's name in EXIF. Unless told otherwise: ISO 800, gain 400/ISO e⁻/ADU,
  black level 2048, white level 15000 (14-bit), read noise 4 e⁻, dark current 0.05 e⁻/s.

The frames are a window of the sensor (`--size`, 600 x 400 pixels unless given) at its real pixel size,
so a night stays a few MB. A window that is larger than the sensor is cut to fit [[3](#ref-synthetic-night-files)].

## The sky and the night

| Setting | Default | What it does |
|---|---|---|
| `--target` | `NGC 9999 - Synthetic Field` | An object name ("M 42", "NGC 7000", "Andromeda Galaxy"): it sets the position, the object's kind and size. The folder takes this name, so deepskyproc needs it to start with a designation. |
| `--ra`, `--dec` | | A position in degrees instead (no object from the catalogue) |
| `--object` | auto | `nebula`, `galaxy` or `none`; auto takes it from the catalogue's type (a made-up field gets a nebula) |
| `--object-arcmin`, `--object-sb` | catalogue size, 18 mag/arcsec² | The object's major axis, and its brightest part |
| `--random-stars` | | Made-up stars instead of Gaia's (no internet needed) |
| `--mag-limit` | 20 | The faintest star drawn (Gaia G) |
| `--frames`, `--exposure` | 12, 120 s | Lights (deepskyproc stacks 5 or more) |
| `--filters` | | A mono camera's filters, such as `L,R,G,B` or `Ha,OIII,SII`: `--frames` lights and `--flats` flats through each. OIII and SII show the nebula mirrored and upside down, so no two lines look alike, and each filter has dust of its own |
| `--panels` | `1x1` | A mosaic's panels, columns x rows, such as `2x2`: `--frames` lights of each, with 15 % of their side in common. The object is drawn over the whole mosaic. For a DSLR or mirrorless camera, each panel's lights are in a folder of their own (`Panel 1`). Not together with `--filters` |
| `--darks`, `--flats`, `--bias` | 5 each | Calibration frames (darks at the lights' exposure) |
| `--seeing` | 3.5″ | Star size (FWHM), guiding and optics included |
| `--sky-mag`, `--gradient` | 20 mag/arcsec², 0.15 | Sky glow, and how much it changes across the window |
| `--vignetting` | 0.3 | How much darker the corners are (a dust shadow is added too; the flats show both) |
| `--dither`, `--drift` | 12 px, 0.4 px per frame | Dither steps between lights, and slow tracking drift |
| `--rotation` | 0° | Field rotation from the first light to the last (an alt-az mount) |
| `--clouds`, `--trails`, `--blurred` | 0 | Lights dimmed by passing cloud, crossed by a satellite or plane, smeared by wind |
| `--angle` | 0° | Which way north points: degrees east of up (90: north to the left) |
| `--date` | 2026-03-14 | The night; lights start at 21:00 UTC |
| `--read-noise`, `--dark-current`, `--gain`, `--iso`, `--hot-pixels` | see above, 20 hot pixels | The sensor |

The troubles (`--clouds`, `--trails`, `--blurred`) go on different lights while there are enough of
them, never the first [[4](#ref-synthetic-night-troubles)].

**Enough stars?** deepskyproc's inventory needs a dozen or so stars in each light to grade and align
it. The generator measures its first light the way inventory does and prints a note when it finds fewer
than 20. Bright nebulosity or a large galaxy hides the stars in front of it from that measurement, and a
field far from the Milky Way at a short focal length has few stars in a small window. For more, use a
larger `--size`, a fainter `--object-sb`, or a richer field.

## The answers (`truth.json`, `sky.fits`)

- **`sky.fits`**: the noise-free sky the lights were drawn from (stars and object; no sky glow,
  vignetting or noise), electrons per second per pixel, one plane each for R, G and B (one for a mono
  camera), as seen from the *reference pointing*. Its header has the pointing as a WCS (`CRVAL`,
  `CRPIX`, `CD`). This is what a perfect calibration, registration and gradient removal would give. With
  `--filters` there is also one for each filter, `sky_Ha.fits` and so on. With `--panels` it is the whole mosaic's sky, as are the `stars`, and
  `pointing.panels` in `truth.json` gives each panel's place.
- **`frames`**: for each light, `dx`, `dy` and `rot_deg`: a reference pixel (x, y) lands in that light
  by rotating it `rot_deg` (counter-clockwise on screen) about the window's centre (width/2, height/2),
  then adding (`dx`, `dy`). Also its `transparency` (1 clear, below 0.7 cloud), the star size
  `fwhm_px` (longer for a blurred frame), and `flags` (`cloud`, `trail`, `blurred`).
- **`stars`**: every star in and just around the window: position at the reference pointing (`x`, `y`),
  `ra`, `dec`, Gaia `g` and `bprp`, and `e_s`, its electrons per second in R, G and B.
- **`setup`**, **`pointing`** (centre, image scale, angle, size, WCS), **`object`** (kind, size,
  position angle), **`sensor`** (gain, offset, noise, the hot pixels' positions), **`sky`** (sky glow in
  electrons per second per pixel, star FWHM in pixels, aperture), `stars_source` (Gaia, or made up),
  `first_light_measured` (the stars, FWHM and elongation inventory measures in the first light), and
  every setting, so the night can be made again [[5](#ref-synthetic-night-truth)].

`dev/synthetic_night.py` has the helpers a test needs to use these: `Pointing` (pixels to sky and
back), `transform` (a reference position into a light) and `warp_object` (the truth image as a light,
or the stack aligned to it, sees it). `dev/tests/test_synthetic_night_deepsky.py` runs deepskyproc on a
FITS night and a DSLR night and checks its stack against them [[6](#ref-synthetic-night-deepsky)].

## The model, briefly

A pinhole (gnomonic) projection about the target; Moffat stars (β 3) from the seeing; a star's
electrons from its Gaia G through the aperture, with throughput and quantum efficiency folded into
10¹⁰ e⁻/s/m² for G = 0, and its colour from BP-RP; the object as a smooth shape (a nebula's lobes with
filaments, a galaxy's disc and bulge) scaled to its brightest surface brightness; sky glow from its
surface brightness, a little orange, with a straight gradient; vignetting and a dust donut, shared by
lights and flats; then the sensor: dark current, hot pixels, Poisson shot noise, read noise, gain,
offset with row banding, clipping, and an RGGB mosaic for colour cameras. The numbers are typical, not
any one camera's measurements: good enough to exercise the tools, not to judge a camera [[7](#ref-synthetic-night-model)].

## References

1. <a id="ref-synthetic-night-stars"></a>Code: [`dev/synthetic_night.py, stars_for`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L227) and [`main`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L883). Test: [`dev/tests/test_synthetic_night.py, test_gaia_stars_are_placed_by_their_coordinates`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L145).
2. <a id="ref-synthetic-night-same"></a>Tests: [`dev/tests/test_synthetic_night.py, test_same_seed_same_night_and_a_new_seed_another`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L50) and [`test_the_command_refuses_to_overwrite_and_checks_its_settings`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L166).
3. <a id="ref-synthetic-night-files"></a>Code: [`dev/synthetic_night.py, _night_size`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L543) and [`noise_defaults`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L161). Test: [`dev/tests/test_synthetic_night.py, test_files_say_what_the_tools_read`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L115).
4. <a id="ref-synthetic-night-troubles"></a>Code: [`dev/synthetic_night.py, plan_frames`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L330). Test: [`dev/tests/test_synthetic_night.py, test_frame_troubles_are_drawn_and_recorded`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L100).
5. <a id="ref-synthetic-night-truth"></a>Tests: [`dev/tests/test_synthetic_night.py, test_projection_round_trip_and_orientation`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L33) and [`test_truth_says_where_each_star_lands`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night.py#L65).
6. <a id="ref-synthetic-night-deepsky"></a>Test: [`dev/tests/test_synthetic_night_deepsky.py, test_deepskyproc_stacks_the_sky_the_generator_drew`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/tests/test_synthetic_night_deepsky.py#L37).
7. <a id="ref-synthetic-night-model"></a>Code: [`dev/synthetic_night.py, render_stars`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L375) and [`object_light`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L264), with [`mag_rate`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L308), [`sky_glow`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L424) and [`flat_field`](https://github.com/mayersjd/AstroProc/blob/d42cc8b197539745b888aebad92e4a89023692fd/_tools/dev/synthetic_night.py#L413).
