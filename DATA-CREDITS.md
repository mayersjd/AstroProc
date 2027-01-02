# Data and software credits

AstroProc stands on other people's data and software. This page says what the suite bundles, what
it downloads while it runs, and which outside programs and libraries it uses. The suite's own code
is MIT licensed (see [`LICENSE`](LICENSE)); the items below keep their own terms.

## Bundled in this repository

| What | Where | Credit and terms |
|---|---|---|
| **OpenNGC**, the NGC and IC catalogue (with its addendum), compacted | `_tools/astrocore/astrocore/data/openngc.csv.gz` | Mattia Verga, <https://github.com/mattiaverga/OpenNGC>, DOI 10.21938/y.1ejWUD_MQ6b_eDFoVbbw. Licence: Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0). The licence text and credit travel with the file in `_tools/astrocore/astrocore/data/OPENNGC-LICENSE.txt`. The ShareAlike condition applies to the catalogue data, not to the suite's code. |
| **Gear database**: cameras, lenses, telescopes, filters and accessories with their published specifications | `_tools/astrocore/astrocore/data/gear_db.json` | Compiled from manufacturers' published specifications; each entry names its source and whether it was verified. Corrections are welcome. |
| **Colour response of 29 cameras**, and the typical curves made from 46 | `cameras` and `typical` in `_tools/astrocore/astrocore/data/light_curves.json` | From the Academy Software Foundation's `rawtoaces-data` (<https://github.com/AcademySoftwareFoundation/rawtoaces-data>, commit `e9b8503`), measured by Weta Digital, scitech and the National Physical Laboratory. Licence: Apache License 2.0, named in each of its files; the text is in `_tools/astrocore/astrocore/data/RAWTOACES-LICENSE.txt`. Changed here: each colour is a share of the green's peak, rounded to a thousandth, by `_tools/dev/camera_curves.py`. |
| **Transmission curves of filters** | `filters` in the same file | Numbers read off the charts that Optolong (<https://optolong.com>) and Astronomik (<https://www.astronomik.com>) publish on their product pages, by `_tools/dev/read_filter_charts.py`, which names each page. The charts aren't included. Neither maker has checked the readings. |
| **Typical star spectra**, for the colours behind a light-pollution filter | `_tools/astrocore/astrocore/data/star_spectra.json` | Made from the STIS Next Generation Spectral Library, version 2, by Sara R. Heap (NASA/Goddard) and Don Lindler (Sigma Space), a high-level science product of the Mikulski Archive for Space Telescopes (<https://archive.stsci.edu/prepds/stisngsl/>), from observations with the NASA/ESA Hubble Space Telescope. Licence: Creative Commons Attribution 4.0 (CC BY 4.0), by the archive's [data use policy](https://archive.stsci.edu/hst/proprietary_rights.html). Changed here: the middle spectrum of the 15 stars nearest to each of 13 colours, every 5 nm from 380 to 720 nm, by `_tools/dev/star_spectra.py`. The zero point of the colours is Vega's spectrum in STScI's [CALSPEC](https://www.stsci.edu/hst/instrumentation/reference-data-for-calibration-and-tools/astronomical-catalogs/calspec) standards. |
| **Planetary colours** (planetproc) | built into planetproc (`faithful.py`) | Each planet's geometric albedos in the Johnson-Cousins bands, from Mallama, Krobusek and Pavlov (2017), and the bands' effective wavelengths, from Mallama and Hilton (2018); both under *Methods and published values* below. |
| **Planetary detail curves** (planetproc's faithful finish) | built into planetproc (`faithful.py`) | Measured from Hubble's OPAL maps (Jupiter, Saturn, Uranus, Neptune) and the MGS TES albedo map (Mars); see *Downloaded while the tools run* below. The maps themselves are not included. |
| **Maps of the Moon and the planets** for astroplan's framing preview, the sample library's Moon and Jupiter, and eclipseproc's check that an earthshine stack shows the Moon | `_tools/astroplan/astroplan/data/maps` (listed in its `CREDITS.txt`); a small grey copy of the Moon's in `_tools/eclipseproc/eclipseproc/data/moon_map.png` | The **Moon**: NASA's Scientific Visualization Studio, CGI Moon Kit (<https://svs.gsfc.nasa.gov/4720>), from the LRO LROC WAC colour mosaic (NASA/GSFC/Arizona State University). **Jupiter**: PIA07782, Cassini's best maps of Jupiter (NASA/JPL/Space Science Institute). **Mercury, Venus, Mars, Saturn and its rings, Uranus, Neptune**: Solar System Scope (<https://www.solarsystemscope.com/textures/>), based on NASA imagery and elevation data, Creative Commons Attribution 4.0 International; resized. |
| **The real sample photos** | Not in the repository or a download: files of the release [`sample-photos-1`](https://github.com/mayersjd/AstroProc/releases/tag/sample-photos-1), listed in `_tools/sample_data/real_samples.json`, which AstroProc downloads when asked to | Jupiter and the total solar eclipse of 8 April 2024: photos by Joshua Mayersky. The Whirlpool Galaxy and comet C/2022 E3 (ZTF): photos and calibration masters by the Moana Project, <https://erellaz.com/moana/open-datasets/m51-the-whirlpool-galaxy/> and <https://erellaz.com/moana/open-datasets/comet-c2022-e3-ztf/>. All under Creative Commons Attribution 4.0 (CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>). Changed: cropped, all but Jupiter's made smaller by averaging pixels of the same colour, the galaxy's and the comet's hot pixels replaced by their neighbours and their numbers rounded, and written anew without the original metadata, by `_tools/dev/real_samples.py`. The pictures `real-*.jpg` in `_tools/docs/images` are made from them. |
| **The synthetic sample library and its pictures in the user guide** | `_tools/sample_data/synthetic-sample` (made on first use, not stored), `sample-*.jpg` in `_tools/docs/images` | Synthetic, made by the suite's own scripts (`make_sample_data.py`, `make_guide_images.py`); MIT, like the code. The sample Moon and Jupiter are the LRO and Cassini maps above. |
| **The sample comet's sky** | `_tools/sample_data/comet_neowise_sky.json` | C/2020 F3 (NEOWISE)'s track from NASA/JPL's Horizons system (<https://ssd.jpl.nasa.gov/horizons>), and 150 stars around it from the Two Micron All Sky Survey (2MASS), as in the next row. |
| **Comet phase-angle regression** | `_tools/cometproc/tests/data/horizons_c2022_e3_*.txt` | Two geocentric observer tables for C/2022 E3 (ZTF) from [NASA/JPL Horizons](https://ssd.jpl.nasa.gov/horizons), recorded with and without the phase-angle column. |
| **The sample nebula's stars** | `_tools/sample_data/nebula_sky.json` | 2,150 stars within 0.42 deg of RA 105.0, Dec +35.0 from the 2MASS All-Sky Point Source Catalog ([doi:10.26131/IRSA2](https://doi.org/10.26131/IRSA2)), from the NASA/IPAC Infrared Science Archive. The 2MASS project puts its catalogues in the public domain ([its statement, quoted by Debian](https://sources.debian.org/copyright/license/astrometry-data-2mass/1.1/)) and asks for this line: *This publication makes use of data products from the Two Micron All Sky Survey, which is a joint project of the University of Massachusetts and the Infrared Processing and Analysis Center/California Institute of Technology, funded by the National Aeronautics and Space Administration and the National Science Foundation.* Changed here: G and BP-RP are estimated from J and Ks with the relations of Riello et al. (2021), by `_tools/dev/sample_stars.py`. Up to AstroProc 1.6.0 both lists held stars of ESA's Gaia DR3, whose [licence](https://www.cosmos.esa.int/web/gaia-users/license) (CC BY-NC 3.0 IGO) allows no commercial use. |
| **Sun and Moon ephemerides for the 2025 March 14 lunar eclipse** | `_tools/astroplan/tests/data/lunar-eclipse-2025-03-14.csv` | Geocentric positions and distances from [NASA/JPL Horizons](https://ssd.jpl.nasa.gov/horizons), sampled every five minutes from 03:45 to 10:15 UTC. The test compares its result with [Fred Espenak's eclipse chart for NASA/GSFC](https://eclipse.gsfc.nasa.gov/LEplot/LEplot2001/LE2025Mar14T.pdf). |
| **The Moon's elevations around its limb** for Baily's beads and exact eclipse contacts | `_tools/astrocore/astrocore/data/moon_limb.xz` | From the LOLA elevation map `LDEM_16` (16 pixels per degree), Lunar Reconnaissance Orbiter: NASA/GSFC/MIT, <https://imbrium.mit.edu/DATA/LOLA_GDR/CYLINDRICAL/IMG/>, PDS data set LRO-L-LOLA-4-GDR-V1.0; public domain. Cut to the strip that can be on the limb in a solar eclipse and rounded to 20 m by `_tools/dev/make_moon_limb.py`. |
| **The land and the cities** on astroplan's eclipse maps | `_tools/astroplan/astroplan/data/land.xz`, `cities.csv` | [Natural Earth](https://www.naturalearthdata.com/)'s 1:50m land and lakes (versions 4.1.0 and 5.0.0) and its 1:110m populated places (5.1.2), which it [puts in the public domain](https://www.naturalearthdata.com/about/terms-of-use/). Changed here: small lakes and islands left out, and the outlines rounded to a hundredth of a degree, by `_tools/dev/make_land_map.py`. |
| **Tables of eclipse paths** that a test compares with | `_tools/astroplan/tests/data/nasa_eclipse_paths.csv` | Rows from the [path tables](https://eclipse.gsfc.nasa.gov/SEpath/SEpath2001/SE2027Aug02Tpath.html) of four solar eclipses of 2023 to 2028. Eclipse predictions by Fred Espenak, NASA's GSFC. |
| **The Moon's named features** for lunarproc's labels near the terminator and astroplan's `moon` | `_tools/astrocore/astrocore/data/lunar_features.csv` | The IAU's named lunar craters of 20 km or more (not the lettered satellite craters), maria, lakes, bays, marshes, mountain ranges, mountains of 10 km or more, scarps, valleys and promontories, with their positions and sizes, selected from Jonathan McDowell's lunar nomenclature lists (<https://planet4589.org/astro/lunar/>; the 2023 revision), which merge the NASA Catalog of Lunar Nomenclature (Andersson and Whitaker 1982, NASA RP-1097) with the USGS Gazetteer of Planetary Nomenclature (<https://planetarynames.wr.usgs.gov>). The names are the IAU's. |
| **The Moon's place in every solar eclipse from 1980 to 2060** | `_tools/astrocore/astrocore/data/eclipse_moon.csv` | How far NASA/JPL's Horizons system (<https://ssd.jpl.nasa.gov/horizons>) puts the Moon from where the built-in ephemeris does; made by the same script. |
| **Names of stars** for the charts of deepskyproc and cometproc | `_tools/astrocore/astrocore/data/star_names.csv` | The *IAU Catalog of Star Names* (4 April 2022), by the Working Group on Star Names of the International Astronomical Union (<https://www.pas.rochester.edu/~emamajek/WGSN/IAU-CSN.txt>), which releases it under Creative Commons Attribution and calls the names themselves public domain (<https://exopla.net/star-names/modern-iau-star-names/>). Changed here: only the names, letters, magnitudes and positions are kept, by `_tools/dev/make_star_names.py`. |
| **The motions of Jupiter's moons** for planetproc's labels | the terms in `_tools/astrocore/astrocore/jupitermoons.py`; the licence text in `_tools/astrocore/astrocore/data/ASTRONOMY-ENGINE-LICENSE.txt` | The L1.2 theory by V. Lainey, L. Duriez and A. Vienne (IMCCE, 2006, *Astronomy & Astrophysics* 456, 783-788), as Don Cross's [Astronomy Engine](https://github.com/cosinekitty/astronomy) 2.1.19 gives it. MIT licence. The tests' reference positions are NASA/JPL Horizons' (`_tools/astrocore/tests/data/jupiter_moons_horizons.json`). |
| **sRGB colour profiles** that the finished pictures carry | `_tools/astrocore/astrocore/data/sRGB.icc`, `sGray.icc` | Made by the suite's own `_tools/dev/make_srgb_icc.py` from the published values of the sRGB standard (IEC 61966-2-1: its primaries and white, adapted to D50 with the Bradford transform as ICC profiles ask, and its tone curve). No one else's profile is copied; dedicated to the public domain (CC0), so a picture that carries them can go anywhere. |
| **cometproc's test crops** | `_tools/cometproc/tests/data` | Small crops of the author's own frames; MIT, like the code. |

## Downloaded while the tools run

Nothing here is bundled. The tools ask for it when a run needs it and keep a local cache, so a
field or an orbit is downloaded once.

- **Gaia DR3 stars**, for photometric star colours and magnitude zero points, from the first of these that answers:
  the VizieR service (catalogue I/355/gaiadr3), [ESA's Gaia archive](https://gea.esac.esa.int/archive/) and the
  [GAVO data center](https://dc.zah.uni-heidelberg.de/tableinfo/gaia.dr3lite) in Heidelberg (table `gaia.dr3lite`), whose
  [terms](https://dc.zah.uni-heidelberg.de/static/doc/disclaimer.shtml) leave a table's own conditions in force.
  This work has made use of data from the European Space Agency (ESA) mission
  [Gaia](https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis
  Consortium ([DPAC](https://www.cosmos.esa.int/web/gaia/dpac/consortium)). Their
  [licence](https://www.cosmos.esa.int/web/gaia-users/license) is CC BY-NC 3.0 IGO, which allows no commercial use of the
  downloaded stars. The Gaia G and BP-RP to
  Johnson V conversion follows Riello et al. (2021). VizieR: Ochsenbein, Bauer and Marcout (2000),
  A&AS 143, 23; the tools use the CDS and its mirrors. Gaia data are distributed
  under [CC BY-NC 3.0 IGO](https://www.cosmos.esa.int/web/gaia-users/license), which doesn't cover commercial use:
  the stars are downloaded to measure your own pictures and are not shipped with AstroProc.
- **Nebula lists for the charts** of deepskyproc and cometproc, through VizieR: Sharpless (1959), *A Catalogue of H II
  Regions* (VII/20); Barnard (1927), *A Photographic Atlas of Selected Regions of the Milky Way* (VII/220A); Lynds (1962),
  *Catalogue of Dark Nebulae* (VII/7A); and Acker and others (1992), the *Strasbourg-ESO Catalogue of Galactic Planetary
  Nebulae* (V/84), for Abell's planetary nebulae. VizieR's rules clear its data for scientific use and leave other uses to each
  catalogue's origin (<https://vizier.cds.unistra.fr/viz-bin/cite/IX/56>), so AstroProc doesn't bundle them.
- **Orbits and ephemerides** from NASA/JPL: the Small-Body Database (comets and asteroids, used by
  astroplan and cometproc), its small-body identification service (the asteroids and comets in a picture's field)
  and Horizons (positions of moving targets, cross-checks of the Sun and Moon). <https://ssd.jpl.nasa.gov>.
- **Weather forecasts** in astroplan and AstroProc's Planner, when switched on: weather data by
  [Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The free service is for
  non-commercial use only ([its terms](https://open-meteo.com/en/terms)). The planner makes sentences of its numbers, and
  credits it wherever a forecast shows. None of its data is in the repository: the tests make up their own.
- **Sky survey images for astroplan's framing preview**, cut out by NASA's **SkyView** (below) or, as
  the backup, CDS's **hips2fits** service
  (<https://alasky.cds.unistra.fr/hips-image-services/hips2fits>): this research made use of
  hips2fits, a service provided by CDS, Strasbourg, France. The surveys:
  - **Pan-STARRS1 DR1** colour (z, z+g, g): the Pan-STARRS1 Surveys (PS1) and the PS1 public science
    archive were made possible through contributions by the Institute for Astronomy, the University
    of Hawaii, the Pan-STARRS Project Office, the Max-Planck Society and its participating
    institutes, and their partners (Chambers et al. 2016, arXiv:1612.05560); colour HiPS by CDS.
  - **DSS2 colour**: the Digitized Sky Surveys were produced at the Space Telescope Science Institute
    under U.S. Government grant NAG W-2166, from photographic data of the Oschin Schmidt Telescope
    (Palomar Observatory, Caltech) and the UK Schmidt Telescope (Royal Observatory Edinburgh, then
    the Anglo-Australian Observatory); colour composition by CDS. The images are under the copyright of
    the survey institutions (the California Institute of Technology, the Anglo-Australian Observatory, UK
    SERC/PPARC and AURA), with the notice in each file's header:
    [STScI's DSS copyright page](https://archive.stsci.edu/dss/copyright.html).
  - **Mellinger colour panorama**: Axel Mellinger, "A Color All-Sky Panorama Image of the Milky Way",
    PASP 121, 1180 (2009); free for non-commercial use. HiPS by CDS.

  SkyView's fields (DSS2 red and blue plates, or Mellinger's R, G and B bands, merged into colour by
  astrocore) come from **SkyView**
  (<https://skyview.gsfc.nasa.gov>), developed under the auspices of the High Energy Astrophysics
  Science Archive Research Center (HEASARC) at NASA's Goddard Space Flight Center.
- **The Sun's picture of the day** in astroplan's framing preview: SDO/HMI continuum images (courtesy
  of NASA/SDO and the AIA, EVE and HMI science teams), through Helioviewer (<https://helioviewer.org>).
- **Hubble OPAL maps**, only when you remake planetproc's colour curves with `tools/opal_maps.py`
  (about 750 MB). This work used data acquired from the NASA/ESA HST Space Telescope, associated
  with the OPAL program (PI: Simon, GO13937), and archived by the Space Telescope Science
  Institute, which is operated by the Association of Universities for Research in Astronomy, Inc.,
  under NASA contract NAS 5-26555. All maps are available at <http://dx.doi.org/10.17909/T9G593>.
  Mars: MGS TES bolometric albedo map, USGS Astrogeology Science Center.

## Methods and published values

- Jean Meeus, *Astronomical Algorithms*: the Sun and Moon positions, precession, the Sun's rotation
  elements and the Moon's libration are written from it and checked against its worked examples.
- Anthony Mallama, Bruce Krobusek and Hristo Pavlov (2017), "Comprehensive wide-band magnitudes and
  albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33,
  doi:10.1016/j.icarus.2016.09.023, arXiv:1609.05048: the planets' geometric albedos (Table 7),
  which set planetproc's planet colours.
- Anthony Mallama and James L. Hilton (2018), "Computing apparent planetary magnitudes for The
  Astronomical Almanac", *Astronomy and Computing* 25, 10, arXiv:1808.01973: the effective
  wavelengths of the photometric bands (Table 9), used with the albedos above.
- Sebastián F. Sánchez and others (2007), "PPAK integral field spectroscopy survey of the Orion nebula", *Astronomy &
  Astrophysics* 465, 207-217, doi:10.1051/0004-6361:20066620: the strengths of the Orion Nebula's lines, which astroplan's
  filter preview takes for the light of a glowing nebula.
- Iñigo Mendikoa and others (2017), "Temporal and spatial variations of the absolute reflectivity of Jupiter
  and Saturn from 0.38 to 1.7 μm with PlanetCam-UPV/EHU", *Astronomy & Astrophysics* 607, A72,
  doi:10.1051/0004-6361/201731109 (table A1, from VizieR's catalogue J/A+A/607/A72): how bright Jupiter's belts are
  beside its zones, against which the sample library's Jupiter is checked.
- The meteor-shower calendar in astroplan: the International Meteor Organization's calendar of
  showers (<https://www.imo.net>), taken from Wikipedia's *List of meteor showers* (2026 values;
  Wikipedia's text is licensed CC BY-SA 4.0). Only the facts are used: active dates, peak (solar longitude), radiant, speed and rate (ZHR).
- *HDR*, a guide on the Night Photons website (<https://www.nightphotons.com/guides/hdr>): the method of
  `finish.hdr_method` `midtones` is the one described there, in code of AstroProc's own. Nothing of the guide's text, pictures or
  scripts is included.
- *Independent Starless Processing* by Charles Hagen on Night Photons (<https://www.nightphotons.com/guides/star-addition/>) and
  *Synthetic Stars* by Adrian Knagg-Baugh on Siril's website (<https://siril.org/tutorials/synthetic-stars/>): the idea behind
  `finish.apart`, to stretch the stars and the nebula by themselves and join them again. The method and the code are AstroProc's own.
- *Dynamic Narrowband Combinations with PixelMath* by Ludovic Reymond on The Coldest Nights
  (<https://thecoldestnights.com/2020/06/pixinsight-dynamic-narrowband-combinations-with-pixelmath/>): `finish.palette` `dynamic` takes the weights of
  its mix from the expressions given there, whose author asks for credit. The code is AstroProc's own.
- Fred Espenak's eclipse photography guides (NASA Goddard): the exposure values behind
  `astroplan shoot`.
- Eclipse contact times are checked against published tables for the 2024-04-08 total eclipse.
- Juan Conejero, *XISF Version 1.0 Specification* (Pleiades Astrophoto,
  <https://pixinsight.com/doc/docs/XISF-1.0-spec/XISF-1.0-spec.html>): astrocore reads and writes
  PixInsight's XISF files with its own code, written from this published specification. No third-party
  XISF library is used.

## Photographs used for testing (not included)

- Comet C/2022 E3 (ZTF), January and February 2023: raw frames and calibration masters by the **Moana Project**,
  <https://erellaz.com/moana/open-datasets/comet-c2022-e3-ztf/>, licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). cometproc's comet search, star alignment, star masks
  and sky model, and the use of ready-made calibration masters, were checked and tuned on them. None of the frames is in this repository.
  A cropped and reduced part of them is one of the real sample photo sets, above.
- The Lagoon Nebula (M 8), July and August 2023: raw frames of two panels through seven filters and calibration masters by the
  **Moana Project**, <https://erellaz.com/moana/open-datasets/lagoon-nebula/>, licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). deepskyproc's mono camera pictures were checked on them.
  None of the frames is in this repository.

## Programs the tools can use (not included)

- **ASTAP**, the plate solver, by Han Kleijn, <https://www.hnsky.org/astap.htm>. deepskyproc and
  cometproc call it if it is installed; its star databases are separate downloads.
- **GraXpert**, <https://github.com/Steffenhir/GraXpert>, its background extraction and noise
  reduction are used by deepskyproc's finish when it is installed.

## Python libraries

The setup scripts install these from PyPI into each tool's own environment. They are not part of
this repository and each keeps its own licence: NumPy, SciPy, OpenCV (`opencv-python-headless`),
Pillow, rawpy (LibRaw), ExifRead, inflate64 (photos in zip files that Windows packed; LGPL 2.1 or later), imageio-ffmpeg (FFmpeg), PySide6 (Qt for Python, AstroProc's
window), Astropy (FITS files in AstroProc's viewer, with PyERFA, PyYAML and astropy-iers-data),
ReportLab (the planner's pages to print; BSD licence, with the Bitstream Vera fonts that the pages use),
psutil (a running tool's processor and memory use), tzdata, truststore and certifi (the system's and
Mozilla's certificates, for the online services). Python itself is fetched with
[uv](https://docs.astral.sh/uv) by the one-click
setup. The tests also use pytest.

For stacking on a graphics card, setup also adds [wgpu-py](https://github.com/pygfx/wgpu-py) (BSD 2-Clause licence), with the
wgpu-native library inside it (MIT or Apache 2.0 licence), to deepskyproc's Python, and what it needs: rendercanvas (BSD 2-Clause
licence), cffi (MIT-0) and pycparser (BSD 3-Clause licence), and on macOS rubicon-objc (BSD 3-Clause licence).

The AstroProc program, which setup builds and which is in each release's downloads, does have
libraries inside: Qt and Qt for Python (used under the GNU LGPL, version 3), Python, NumPy, Astropy,
psutil and what these need, and on Linux some of the system's libraries. The file
`THIRD-PARTY-LICENSES.txt` beside the program lists each one, with its licence text and where its
source code is. AstroProc's Help tab shows it too.

The DejaVu Sans fonts in `_tools/astrogui/tests/screenshots`, which only the pictures of the window's test use, are under
the Bitstream Vera licence, with DejaVu's changes in the public domain ([DejaVu Fonts](https://dejavu-fonts.github.io/)). The licence is beside them, in `LICENSE-DejaVu.txt`.

If you spot a source that should be credited and is not, please open an issue.
