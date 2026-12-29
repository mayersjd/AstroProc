# How the planner works

This page explains how the planner works out where things are, how it rates targets for your gear, and
how it plans eclipses, and why it does each that way. Each method states the problem it solves, the reason
for the choice, and the main alternatives, with references. A claim about AstroProc's own results cites
the test that checks it, on known answers. How to run the tool is in [its guide](README.md).

## Where things are

**The problem.** A night's list needs the positions of thousands of objects every few minutes, and should
work without the internet. A plan for one target wants the best position there is.

**The method.** There are two sources:

- **Worked out here, offline**, for the sky list and as a fall-back [[1](#ref-astroplan-orbits)]:
  - the planets from JPL's approximate Keplerian elements, good to about an arcminute for the inner
    planets and a few for the outer ones [[2](#ref-standish-kepler)];
  - comets and asteroids from their orbital elements, as two-body orbits, good to a few arcminutes over
    months [[3](#ref-astroplan-orbits-kepler_e)];
  - the Sun and the Moon from low-precision series, good to a few hundredths and a few tenths of a degree
    [[4](#ref-astroplan-sky-sun_radec)].
- **JPL Horizons** for one target's plan, which asks for its exact track [[5](#ref-astrocore-horizons-query)]. When Horizons can't
  be reached, the plan works the target out here and says so [[6](#ref-astroplan-test_sky-test_plan_falls_back_to_local_positions)].

The tests check planets at known oppositions and greatest elongations (Venus within 1.5° of its 45.4°
elongation, declinations within 0.5°), and Kepler's equation for ellipses, parabolas and hyperbolas
[[7](#ref-astroplan-test_sky-test_planet_events)].

**Why.** For planning, an arcminute is far smaller than any field of view. Working the positions out
here makes a list of thousands of targets take a fraction of a second, and needs no internet. The
alternative, asking Horizons for everything, would take minutes and fail offline; a full numerical
ephemeris such as JPL's DE series would add accuracy that planning doesn't need.

## Altitude, refraction and darkness

**The method.** Catalogue positions are precessed to the date, then turned into altitude and azimuth for
your site [[8](#ref-astroplan-sky-precession_angles)]. The air lifts everything near the horizon; the lift is added with Sæmundsson's formula
for 10 °C and 1010 hPa, about half a degree at the horizon [[9](#ref-astroplan-sky-refraction)]. The tests check the precession
against Meeus's worked example within 1.5″, and the refraction at the horizon, at 10° and at 45°
[[10](#ref-astroplan-test_sky-test_precession_meeus_example)].

**The dark window** depends on the target [[11](#ref-astroplan-plan-darkness_for)]:

| Target | The Sun below |
|---|---|
| The Moon and the planets | −6° (civil twilight) |
| A comet brighter than magnitude 5 | −12° (nautical twilight) |
| Everything else | −18° (astronomical twilight) |

**Why.** Bright targets are photographed in twilight; faint ones need a dark sky. These are the standard
definitions of twilight, measured on the Sun's geometric altitude [[12](#ref-usno-rst)]. A single dark window for
everything would waste the planets' best hours, or fill a faint galaxy's with sky glow.

## Brightness

**The method.** Each kind of target has its own brightness law [[13](#ref-astroplan-orbits-planet_mag)]:

- the planets from the Astronomical Almanac's expressions, with the phase angle [[14](#ref-meeus1998-ch41)];
- asteroids from the H, G system [[15](#ref-bowell1989)];
- comets from their published total-magnitude law, `m = M1 + 5 log Δ + K1 log r`, with the parameters JPL
  lists [[16](#ref-meeus1998-ch33)].

The tests check the comet and asteroid laws, and Jupiter's brightness at opposition within 0.2
magnitudes [[17](#ref-astroplan-test_sky-test_magnitude_laws)].

**Why.** These are the laws the orbit lists come with, so no other data is needed. Comets often differ
from their law by a magnitude or more, which the guide states as a limit.

## Rating targets for your gear

**The problem.** The same target suits one setup and is lost in another. A 3° galaxy needs a lens; a
small nebula needs a long focal length.

**The method.** Each setup's field and image scale come from its camera's sensor and the focal length,
with reducers and Barlows [[18](#ref-astroplan-gear-setup)]. Then each kind of target is rated from 0 to 1 [[19](#ref-astroplan-gear-_fill_score)]:

- **Deep-sky objects, the Moon and the Sun** by how much of the field's short side they fill: 30 % to 80 %
  is rated 1. Larger needs a mosaic, whose panels are estimated; much smaller is lost in the frame.
- **Planets** by how many pixels the disc covers, up to what the seeing allows.
- **Comets** by the size of the coma and tail their brightness suggests: a magnitude-3 comet's tail spans
  degrees, a magnitude-11 comet is a small coma.
- **Asteroids and positions** are points of light, so any setup works; ties go to the longer focal length.

The test ranks setups of 200, 800 and 1250 mm for M 31, M 42, M 57, Jupiter and a bright and a faint comet,
and checks each choice [[20](#ref-astroplan-test_plan-test_fit_ranks_by_size)].

**Why.** Framing is the first question for a target, and the field's short side is what limits it. The
ranges are judgements, not measurements: no study fixes what share of the field looks best, and the
comet sizes are rough by nature. The alternative, a fixed list of targets for each focal length, can't
follow a comet that brightens or a setup you add.

## Sampling

**The method.** For deep sky, comets and asteroids, the seeing (`plan.seeing_arcsec`) should span 1.5 to
4 pixels. For the planets, the Sun and the Moon, the focal ratio should be 3 to 5 times the pixel size in
micrometres [[21](#ref-astroplan-gear-sampling_notes)]. Under or over, the plan and the framing preview say what to change: a longer focal
length, binning, a reducer or a Barlow. The test checks the warnings [[22](#ref-astroplan-test_frame-test_sampling_warnings_before_shooting)].

**Why.** Sampling theory asks for at least two samples across the finest detail [[23](#ref-shannon1949)]. For long
exposures that detail is the seeing's blur; for lucky imaging it is the telescope's own limit, which the
focal ratio sets. The ranges leave room either side, and are the same rules the processing tools use for
their advice afterwards, so the advice before and after agree.

## How long before a target trails

**The method.** The allowed trail is `plan.max_trail_px` pixels, or half the seeing if that is larger
[[24](#ref-astroplan-plan)]. On a tracking mount, a moving target trails at its own speed against the stars. On a fixed
tripod, everything trails at the sky's rate, 15.04″ a second times the cosine of the declination.

**Why.** Working from the image scale and the declination gives the limit for this setup and this target.
The common alternatives are rules of thumb such as the 500 rule, which divides 500 by the focal length and
ignores the pixel size; the NPF rule adds the pixel size and aperture [[25](#ref-michaud-npf)]. Neither covers a comet's own
motion on a tracking mount.

## The sky list's score

**The method.** Each target's score is three numbers multiplied, scaled so that the night's best is 100
[[26](#ref-astroplan-whatsup-_session)]:

1. **The night:** the sine of its altitude, times the Moon's effect, summed over its best
   `sky.session_hours`. With `--time`, its height at that moment.
2. **The fit** of your best setup, as above.
3. **Brightness and interest:** Messier and named objects before anonymous ones, big planets before small
   ones, and asteroids at half weight since they are points of light.

**Why.** The sine of the altitude follows how much air the light passes through. Taking the best few hours
stops a target that is up all night from beating one that is high for a whole session. The interest
weights are judgements; the test checks that a known night lists the expected targets [[27](#ref-astroplan-test_sky-test_sky_night)].

## Meteor showers and close pairs

**The method.** The showers come from the International Meteor Organization's calendar: the active dates,
the peak's solar longitude (so the peak is found for any year), the radiant and the zenithal hourly rate
(ZHR) [[28](#ref-imo-calendar)]. The rate you might see is the ZHR, less as the date leaves the peak, times the sine of the
radiant's altitude, times the Moon's effect [[29](#ref-astroplan-events)]. Close pairs are planets, the Moon and comets
brighter than magnitude 9 within `sky.conjunction_deg` of each other.

**Why.** The sine of the radiant's altitude is the usual correction for a low radiant [[30](#ref-olech2002)]. How
sharply each peak falls, and the Moon's effect, are rough values per shower: a judgement good enough to say
whether a night is worth going out for. The test checks the peaks and the Moon's phases [[31](#ref-astroplan-test_sky-test_events)].

## Highlights ahead

**The method.** `highlights` steps through the coming weeks with the positions the sky list uses: the planets
from JPL's approximate elements [[2](#ref-standish-kepler)] and the low-precision Moon, both offline
[[32](#ref-astroplan-highlights)].

- **Close pairs:** the separation of each two bodies every hour; at each least separation, a parabola through
  the three hours around it gives the time and the separation, as for planetary conjunctions
  [[33](#ref-meeus1998-ch18)]. Pairs are geocentric: seen from a site, the Moon can be up to a degree off, which the
  calendar says.
- **Oppositions:** when a planet's geocentric ecliptic longitude is 180° from the Sun's, found by halving the
  day that brackets it to a few seconds. **Greatest elongations:** the largest angle between Mercury or Venus and
  the Sun, by golden-section search on the day around each daily maximum; east of the Sun is the evening sky
  [[34](#ref-meeus1998-ch36)].
- **Meteor peaks:** when the Sun reaches each shower's peak longitude [[28](#ref-imo-calendar)]. **Eclipses:** as below.
  **Comets:** each comet's forecast magnitude from JPL's orbit list each day, at its brightest when 15° or more
  from the Sun.
- **Seen from the site:** the night the event falls in, every 10 minutes, with the body's position at each
  time (the Moon moves several degrees in a night): seen when it is above `highlights.min_altitude_deg` and
  above the site's horizon profile while the Sun is 12° or more below the horizon, or 6° for Mercury and
  Venus. Local times come from the site's time zone with its daylight saving time.

The tests compare against published values: Mars's, Saturn's, Neptune's and Uranus's 2025 oppositions within 3
hours, and Mercury's and Venus's 2025 greatest elongations within a day and 0.15° [[35](#ref-starwalk-2025)]; and the
2020 great conjunction of Jupiter and Saturn, 0.1° apart at about 18:20 UTC on December 21, within 0.03° and 12
hours [[36](#ref-timeanddate-conjunction2020)]. They also check that the times follow daylight saving time, and that the
command works offline [[32](#ref-astroplan-highlights)].

**Why.** The sky list sees one night, so an opposition or a close pair was found only on the night itself.
Searching the positions astroplan already has keeps the calendar offline and fast; JPL Horizons would be more
precise, but needs the internet for every body and every day. An arcminute in a planet's position moves an
opposition by about half an hour, since the Sun gains a degree a day on it, which is well within what planning a
night needs. A close pair's least separation is a flat minimum: two planets closing at a few arcminutes a day
shift it by hours for an arcminute's error, which is why that tolerance is 12 hours.

## The Moon's features

**The method.** `moon` looks for the times a feature stands in low sunlight [[37](#ref-astroplan-moon)].

- **The Sun's height over the feature** follows from the Moon's colongitude and the Sun's latitude on the Moon
  [[38](#ref-meeus1998-ch53), [39](#ref-astrocore-moonfeatures)]. A feature is well lit from `moon.sun_min_deg` to `moon.sun_max_deg`.
- **When to look:** every hour of the nights asked for, then every 10 minutes where the light is about right. A time
  counts when the Moon is high enough over the site and above its horizon profile, in a sky dark enough, and the
  feature is on the side turned to the site. The best moment of each is when the Moon stands highest.
- **The Moon's tilt** is the libration as seen from the site, which differs by up to about 1° from that at the Earth's
  centre. How well a feature shows is how high the Earth stands over it: 90° in the middle of the disc, 0° at the edge.
  Below 25° on average, the nights with the highest Earth and the Sun up over the feature are listed too.
- **The features** are astrocore's list of 1,367 named ones [[40](#ref-mcdowell-lunar), [41](#ref-andersson1982), [42](#ref-usgs-gazetteer)].

The tests compare with times other people published. At the six 2007 appearances of the "Lunar X", which the source
puts at the moment the Sun is 1.5° over the crater Werner [[43](#ref-chapman2007)], astrocore has it 1.5° up within 0.05°. The
published times for two well-known sunrise effects in 2026, in Clavius and on the rim of Sinus Iridum
[[44](#ref-mcintyre2026)], fall in the windows found, with the Sun 0.5° to 2.4° up. The sizes of six of 2026's largest
librations agree within 0.07° and their times within 2 hours [[39](#ref-astrocore-moonfeatures), [45](#ref-urania2026)].

**Why.** The colongitude alone says when the Sun rises at the Moon's equator. The Sun's latitude on the Moon moves by
about 1.5° either way, and far from the equator that shifts a sunrise by hours, so the Sun's own height is used. The names'
positions are of their centres: a wide crater's western floor sees the Sun hours after its eastern one, and a high
rim before both.

## Eclipses

**The problem.** Eclipses are rare, and finding them needs the Sun and the Moon precisely. Searching every
minute of two years with a precise ephemeris would be slow.

**The method.** It goes in two steps [[46](#ref-astroplan-eclipses-limit_deg)]:

1. **Candidates:** at every new and full Moon, the low-precision Moon says how far it is from the
   ecliptic. The search keeps candidates less than 1.7° from the ecliptic. This works offline.
2. **Details**, from JPL Horizons' Sun and Moon minute by minute:
   - **lunar:** the Earth's umbra and penumbra, enlarged by 2 %, the Moon's path through them, the contact times, the magnitudes, and the Moon's altitude at your site at each
     contact;
   - **solar:** seen from your site, the contacts, the magnitude, the share of the Sun's area covered, and
     the Sun's altitude. Totality's start, end and length are for the
     [Moon's real edge](#contact-times-with-the-moons-real-edge).

The test finds every eclipse from 2025 to 2027 among the candidates, and checks lunar and solar geometry
on synthetic tables with known answers [[47](#ref-astroplan-test_live-test_candidates_find_known_eclipses)].

**Why.** An eclipse needs the Moon near the ecliptic at new or full Moon [[48](#ref-meeus1998-ch54)], so the screen is cheap
and needs no internet; the test shows it finds every eclipse from 2025 to 2027. The air around the Earth
makes its shadow larger than geometry says. The 2 % enlargement of the shadow is Chauvenet's conventional
value; NASA's eclipse catalog uses Danjon's method, which enlarges the Earth's radius and gives a
slightly smaller umbra [[49](#ref-espenak2009-shadow)]. A reference test compares the 2025 March 14 lunar eclipse with NASA's
published contacts and umbral magnitude, allowing for differences in the shadow model and ephemeris [[50](#ref-espenak-le2025)].

## Where to go for an eclipse

**The method.** The Moon's full shadow is a cone round the line from the Sun's centre through the Moon's
[[51](#ref-espenak2006)]. `path` follows it over the Earth with the Sun and the Moon of astrocore's ephemeris [[52](#ref-astroplan-path)]:

- **The centre line** is where the cone's middle line meets the Earth, taken as the ellipsoid of maps and satellite
  navigation at sea level.
- **The limits** are the points where the edge of the shadow only touches the ground: for a moment it comes no nearer and
  leaves no further. They are found on the edge of the cone, at each moment, from how the shadow moves over the turning
  Earth in the 5 seconds either side.
- **How long it lasts** on the centre line is the time that a point there is inside the cone. Past the cone's tip the Moon
  is too small to cover the Sun, and the eclipse is annular there; an eclipse that has both is hybrid.
- **The path is for a smooth Moon**, with the same size as in NASA's tables. The Moon's mountains and valleys move the
  limits by 1 to 3 km [[53](#ref-nasa-path-2027)], so within 10 km of a limit the text warns that totality is unsure.
- **The Earth's rotation** isn't quite even, and its error (delta T) is a forecast for the years ahead. One second more
  moves the whole path 0.004° west. The text says which value was used.
- **At a place**, the contact times are the shooting plan's, with
  [the Moon's real edge](#contact-times-with-the-moons-real-edge). Second and third contact are given only where the real
  and the smooth edge both have them.
- **A lunar eclipse** is seen from wherever the Moon is up. The map tries 25 moments between the first and last touch of
  the umbra, or of the outer shadow for a penumbral eclipse, over a flat horizon.
- **The map** is Natural Earth's land [[54](#ref-natural-earth)] in Lambert's azimuthal equal-area projection [[55](#ref-snyder1987)] round
  the path's middle, so a path over a pole or the date line is drawn as well as any other.

A test compares the path with NASA's tables for a total eclipse (2027), two annular ones (2023 and 2028) and a hybrid one
(2023), with NASA's own delta T: the centre line and both limits agree within 2 km across the shadow, the length of
totality within 1.5 seconds and the Sun's height within a degree [[53](#ref-nasa-path-2027), [56](#ref-astroplan-test_path-nasa)]. Others check
places in the path, 5 km inside a limit, on it and outside it.

**Why.** Published tables give the path but not what you get at your own place. With the shadow worked out here, any place
and any eclipse can be compared without the internet, and the times agree with the plan that `shoot` then makes. The map
is a plain one on purpose: map tiles would need the internet and their owners' terms.

## The eclipse shooting plan

**The method.** The eclipse is worked out offline with astrocore's ephemeris; the test checks the 2024
total eclipse from Dallas, with totality between 226 and 231 seconds [[57](#ref-astroplan-test_shoot-test_total_2024_dallas)]. Exposures follow Espenak's
eclipse exposure guide, `t = f² / (ISO × 2^Q)`, with a brightness value Q for each subject, bracketed a stop
either side [[58](#ref-espenak2004-tab23), [59](#ref-astroplan-shoot-exposure_s)]. The lunar values are from Espenak's lunar eclipse guide, as written out
in the code. The tests check the formula against the published tables [[60](#ref-astroplan-test_shoot-test_espenak_solar_table_iso100_f16)].

**Why.** The guide's values come from eclipse photographs, and are the usual starting point. Haze and a
low Sun or Moon need more light, so every exposure is bracketed.

### Contact times with the Moon's real edge

**The method.** For second and third contact, astrocore works out the Moon's outline as seen from the site, from
NASA's map of the Moon's heights [[61](#ref-lola-ldem16)], and finds when the last sunlight in its valleys goes out and
when the first comes back [[62](#ref-astroplan-edge)]. The plan and the list of eclipses give these times. The plan's JSON
has those of a smooth Moon as well (`contacts_smooth`).

The times for your eyes go by both outlines, whichever is the more careful: the glasses come off at the later of the
two starts of totality, and go back on 5 seconds before the earlier of the two ends. Where the two never give totality
at the same moment, the place is on the limit of the path: the plan treats the eclipse as partial and says so. With
less than 20 seconds of totality by both, the glasses stay on too. The camera's filter goes by the same two times.

The burst for the diamond ring starts 10 seconds before Baily's beads: when the sunlight that is left shows in four
separate spots or more, along no more than 30° of the Moon's edge.

The real outline is used for the solar eclipses of 1980 to 2060, for which astrocore has the Moon's exact place. For
other years the plan uses a smooth Moon, and warns that totality can end several seconds sooner.

**Why.** For a smooth Moon, the times can be several seconds off: at Cádiz on 2 August 2027, totality ends 6.9 seconds
sooner than for a smooth one [[63](#ref-astroplan-test_edge-cadiz)]. That matters for a line that says when to protect your
eyes. A test compares the shift with photographs of the 2024 eclipse, taken by volunteers all along its path: second contact came
0.4 to 1.0 seconds early on average against times for a round Moon, and third contact 2.0 to 2.1 seconds early [[64](#ref-emslie2026)].
The real outline shifts them by the same amount, within 0.8 seconds [[65](#ref-astroplan-test_edge-photographed)]. Close to the limit of
the path the outline decides whether there is any totality [[66](#ref-quaglia2021)], so no time is given there for taking the
glasses off. Another test takes nine places, six of them close to a limit, and checks that no sunlight can be seen, by either
outline, between the times that the plan prints [[67](#ref-astroplan-test_edge-never)]. The 5 and 20 seconds are margins chosen for safety, for a slow
reaction and a clock that is a little off.

## The night's weather

**The method.** Open-Meteo gives each hour's cloud as a share of the sky, in all and for low (to 3 km), middle (3 to 8
km) and high cloud, with the temperature, the dew point, the humidity, the wind and the strongest gust of the hour before
[[68](#ref-open-meteo-docs)]. The planner takes the hours from sunset to sunrise and puts them in words [[69](#ref-astroplan-weather)]:

- **Clear** is an hour with 25 % cloud or less (`weather.clear_pct`). That is where "mostly clear" ends for the US
  National Weather Service: one or two eighths of the sky [[70](#ref-nws-terms)].
- **Only high cloud** is said when no hour is clear but the low and middle cloud are within that share.
- **Dew is likely** when the air is within 2.5 °C of its dew point (`weather.dew_spread_c`). A telescope under a clear sky
  gives off heat to it and ends up 1 to 2 °C colder than the air, or more on a still night [[71](#ref-arditti2021)], so it reaches the dew point
  before the air does. Below freezing it is frost.
- **Gusts** are named from 8 m/s (`weather.gust_ms`), where the Beaufort scale's fresh breeze begins [[72](#ref-metoffice-beaufort)].

**Why.** The words answer what decides an evening: whether to set up, when, and whether to bring a heater. The numbers
stay beside them, since nobody's gear and patience are the same.

**The alternatives.** Forecasts made for astronomers also give the seeing. Open-Meteo gives none, but it covers the
world, needs no account or key, and takes a rounded position. The ranking of targets leaves the weather out: a forecast
changes by the hour, and a plan shouldn't.

## Preparing for a trip

**The problem.** A dark site often has no internet, and what the planner downloaded at home is for the nights and the
place that were asked for then.

**The method.** `prepare` asks JPL Horizons for each target's positions from two days before the trip's first night to
well after its last, at the place [[73](#ref-astroplan-prepare)]. Without a network, a plan takes the nights it needs out of
that longer table: the rows themselves where the times agree, else a position between two of them [[74](#ref-astrocore-horizons-covering)]. The
table has to be for the same target and values, at the same step or a finer one, and for a site within half a
degree. That is about 50 km, which moves even the Moon by only about 0.01° in the sky. An eclipse needs the same place,
because its contact times change from town to town.

The test prepares a trip with stand-ins for the services, cuts them off, and then runs `plan`, `sky`, `frame`, `eclipses` and
`shoot` for other nights of it; it also leaves out one service at a time and checks that the list names it and the rest
works [[73](#ref-astroplan-prepare)].

**Why.** The planner could download a whole ephemeris instead, but no such file has comets' brightness or next month's comet. Asking for
each night on its own would mean many small requests, and a plan for a night nobody thought of would find nothing. One longer
table for each target is one request, and any night of the trip is in it.

## Framing

**The method.** Fields and mosaic panels are laid out on the tangent plane around the target, at the camera
angle; the best angle is the one, in 5° steps, that needs the fewest panels [[75](#ref-astroplan-framing-panels)]. The sky image is a
survey cut-out from SkyView, else hips2fits, at that projection. The Sun, the Moon and the planets aren't
where a survey shows them, so each is drawn from a map projected onto its globe as seen at that time. The
globe has the body's size, the face turned to us, its pole and its phase [[76](#ref-astroplan-discs)]. The tests check the panels' spacing at any
angle, and the Moon's map facing us and lit from the Sun's side [[77](#ref-astroplan-test_frame-test_rotation_and_panels)].

**Why.** On the tangent plane, a camera's rectangular field is a rectangle, so panels and angles are simple
to lay out. A survey image shows what the camera will see, with the right stars; an alternative such as a
plain star chart shows positions but not how faint nebulosity fills the frame.

## A filter's effect on the colours

**The method.** A filter works on the spectrum, but a camera and a sky survey record only three colours. So the
planner takes the target's light from its type, and adds up that light times the filter's curve times the camera's
sensitivity, wavelength by wavelength, with and without the filter [[78](#ref-astroplan-filterview)]. The ratio, for red, green
and blue each, is the change shown.

- **Nebulae that glow** (emission and planetary nebulae, supernova remnants) shine in lines. Their strengths are
  those of the whole Orion Nebula as observed [[79](#ref-sanchez2007)].
- **Everything else** in the deep sky shines by starlight, taken as a black body at the Sun's 5772 K [[80](#ref-prsa2016)].
- **Stars in a nebula's field** get starlight's change. They are told from the nebula by an opening by
  reconstruction, which removes what is narrow and gives wide shapes back whole [[81](#ref-vincent1993)]. A target as small as
  a star, such as a planetary nebula, is left out of that.
- **The sky's glow** is taken as starlight too, which is what the Moon and, roughly, white lamps give.

Both halves are drawn as if exposed until the target is equally bright, with the sky as neutral grey. So a filter that
helps shows a darker sky. The colours are as the camera records them, before any colour balance.

**How far to trust it.** The curve and what it passes at each line are as exact as the filter's data. The picture is an
estimate. The tests compare it with nebulae whose O III, N II and S II lines run from weak to strong, and with stars
from 3500 to 10,000 K [[82](#ref-astroplan-test_filterview)]. For light-pollution filters, the share kept of a nebula's red is
within 0.02, of its green within 0.04 and of its blue within 0.15, and for starlight all three are within 0.08. For
dual-band filters it is up to 0.32 off in a nebula's blue, because that depends on how strong its O III is. A galaxy's
red knots, a comet's gas and a filter without a curve are beyond it: the first is said in words, and the others get
no picture.

**Why.** The question is which filter suits a target, and the answer depends on the kind of light: a narrow filter
that lifts a nebula out of the sky dims a galaxy as much as the sky. Showing it on the target itself says that at
a glance. The main alternative is a table of filters by target type, which hides the camera and the size of the
effect. Real spectra for each point of the sky would give a truer picture, but there is no such survey to download
for every target. Changing the survey picture's three colours by a fixed tint would look alike but ignore the light.

## References

1. <a id="ref-astroplan-orbits"></a>Code: [`astroplan/orbits.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/orbits.py).
2. <a id="ref-standish-kepler"></a>E. M. Standish, "Keplerian elements for approximate positions of the major planets", JPL Solar System Dynamics, [ssd.jpl.nasa.gov/planets/approx_pos.html](https://ssd.jpl.nasa.gov/planets/approx_pos.html).
3. <a id="ref-astroplan-orbits-kepler_e"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 30, 33, 34 and 35, Kepler's equation and elliptic, parabolic and near-parabolic motion. Code: [`astroplan/orbits.py, kepler_E`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/orbits.py#L63).
4. <a id="ref-astroplan-sky-sun_radec"></a>Code: [`astroplan/sky.py, sun_radec`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L104) and [`astroplan/sky.py, moon_radec`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L113). Tests: [`astroplan/tests/test_plan.py, test_sun_positions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L30); [`astroplan/tests/test_plan.py, test_moon_phases`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L39).
5. <a id="ref-astrocore-horizons-query"></a>J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`astrocore/horizons.py, query`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/horizons.py#L95).
6. <a id="ref-astroplan-test_sky-test_plan_falls_back_to_local_positions"></a>Test: [`astroplan/tests/test_sky.py, test_plan_falls_back_to_local_positions`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L236).
7. <a id="ref-astroplan-test_sky-test_planet_events"></a>Tests: [`astroplan/tests/test_sky.py, test_planet_events`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L32); [`astroplan/tests/test_sky.py, test_kepler_and_conics`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L56).
8. <a id="ref-astroplan-sky-precession_angles"></a>Code: [`astroplan/sky.py, precess`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L38) and [`astroplan/sky.py, alt_az`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L73).
9. <a id="ref-astroplan-sky-refraction"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 16, atmospheric refraction (Sæmundsson's formula). Code: [`astroplan/sky.py, refraction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/sky.py#L60).
10. <a id="ref-astroplan-test_sky-test_precession_meeus_example"></a>Tests: [`astroplan/tests/test_sky.py, test_precession_meeus_example`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L267); [`astroplan/tests/test_sky.py, test_refraction`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L281).
11. <a id="ref-astroplan-plan-darkness_for"></a>Code: [`astroplan/plan.py, darkness_for`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/plan.py#L39) and [`astroplan/plan.py, DARK`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/plan.py#L36).
12. <a id="ref-usno-rst"></a>U.S. Naval Observatory, "Rise, set, and twilight definitions", [aa.usno.navy.mil/faq/RST_defs](https://aa.usno.navy.mil/faq/RST_defs).
13. <a id="ref-astroplan-orbits-planet_mag"></a>Code: [`astroplan/orbits.py, planet_mag`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/orbits.py#L33) and [`astroplan/orbits.py, comet_mag`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/orbits.py#L199).
14. <a id="ref-meeus1998-ch41"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 41, illuminated fraction and magnitude of the planets.
15. <a id="ref-bowell1989"></a>E. Bowell, B. Hapke, D. Domingue, K. Lumme, J. Peltoniemi and A. W. Harris (1989), "Application of photometric models to asteroids", in *Asteroids II*, University of Arizona Press, 524-556.
16. <a id="ref-meeus1998-ch33"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 33, the magnitude of a comet. The parameters: JPL Small-Body Database Query API, [ssd-api.jpl.nasa.gov/doc/sbdb_query.html](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html).
17. <a id="ref-astroplan-test_sky-test_magnitude_laws"></a>Tests: [`astroplan/tests/test_sky.py, test_magnitude_laws`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L71); [`astroplan/tests/test_sky.py, test_planet_sizes_and_brightness`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L49).
18. <a id="ref-astroplan-gear-setup"></a>Code: [`astroplan/gear.py, Setup`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L27). Test: [`astroplan/tests/test_plan.py, test_setup_field_and_scale`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L105).
19. <a id="ref-astroplan-gear-_fill_score"></a>Code: [`astroplan/gear.py, _fill_score`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L112), [`astroplan/gear.py, comet_extent_deg`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L125) and [`astroplan/gear.py, fit`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L165).
20. <a id="ref-astroplan-test_plan-test_fit_ranks_by_size"></a>Test: [`astroplan/tests/test_plan.py, test_fit_ranks_by_size`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_plan.py#L115).
21. <a id="ref-astroplan-gear-sampling_notes"></a>Code: [`astroplan/gear.py, sampling_notes`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/gear.py#L232) and [`astrocore/advisor.py, lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astrocore/astrocore/advisor.py#L194).
22. <a id="ref-astroplan-test_frame-test_sampling_warnings_before_shooting"></a>Test: [`astroplan/tests/test_frame.py, test_sampling_warnings_before_shooting`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_frame.py#L106).
23. <a id="ref-shannon1949"></a>C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
24. <a id="ref-astroplan-plan"></a>Code: [`astroplan/plan.py, the exposure limits`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/plan.py#L89).
25. <a id="ref-michaud-npf"></a>F. Michaud, "Règle NPF : temps de pose pour éviter le filé d'étoiles", Société Astronomique du Havre, [sahavre.fr](http://www.sahavre.fr/tutoriels/astrophoto/34-regle-npf-temps-de-pose-pour-eviter-le-file-d-etoiles).
26. <a id="ref-astroplan-whatsup-_session"></a>Code: [`astroplan/whatsup.py, _session`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/whatsup.py#L186), [`astroplan/whatsup.py, _interest`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/whatsup.py#L194) and [`astroplan/whatsup.py, _bright_factor`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/whatsup.py#L207).
27. <a id="ref-astroplan-test_sky-test_sky_night"></a>Test: [`astroplan/tests/test_sky.py, test_sky_night`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L154).
28. <a id="ref-imo-calendar"></a>International Meteor Organization, *2026 Meteor Shower Calendar*, edited by J. Rendtel, [imo.net](https://www.imo.net/files/meteor-shower/cal2026.pdf), table 5 and the abbreviations.
29. <a id="ref-astroplan-events"></a>Code: [`astroplan/events.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/events.py).
30. <a id="ref-olech2002"></a>A. Olech and M. Wiśniewski (2002), "An artificial meteor database as a test for the presence of weak showers", *Astronomy & Astrophysics* 384, 711-724, [doi:10.1051/0004-6361:20020054](https://doi.org/10.1051/0004-6361:20020054). Equation 2: a shower's zenithal hourly rate.
31. <a id="ref-astroplan-test_sky-test_events"></a>Test: [`astroplan/tests/test_sky.py, test_events`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_sky.py#L200).
32. <a id="ref-astroplan-highlights"></a>Code: [`astroplan/highlights.py, find`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L286), [`close_pairs`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L90), [`oppositions`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L134), [`greatest_elongations`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L166) and [`seen_from`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/astroplan/highlights.py#L256). Tests: [`astroplan/tests/test_highlights.py`](https://github.com/mayersjd/AstroProc/blob/5a8e6c00793d6965f3121e0e0bc46331863a3984/_tools/astroplan/tests/test_highlights.py).
33. <a id="ref-meeus1998-ch18"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 18, planetary conjunctions.
34. <a id="ref-meeus1998-ch36"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 36, the calculation of some planetary phenomena.
35. <a id="ref-starwalk-2025"></a>Star Walk, "Calendar of all astronomical events 2025", [starwalk.space/en/news/astronomy-calendar-2025](https://starwalk.space/en/news/astronomy-calendar-2025).
36. <a id="ref-timeanddate-conjunction2020"></a>timeanddate.com, "The December 2020 great conjunction", [timeanddate.com/astronomy/planets/great-conjunction](https://www.timeanddate.com/astronomy/planets/great-conjunction).
37. <a id="ref-astroplan-moon"></a>Code: [`astroplan/moon.py, windows`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L109), [`best_tilts`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L143) and [`tonight`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/astroplan/moon.py#L171). Tests: [`astroplan/tests/test_moon.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astroplan/tests/test_moon.py).
38. <a id="ref-meeus1998-ch53"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 53, ephemeris for physical observations of the Moon: the libration, the axis's position angle, the Sun's selenographic colongitude and its altitude over a point of the Moon.
39. <a id="ref-astrocore-moonfeatures"></a>Code: [`astrocore/moonfeatures.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/astrocore/moonfeatures.py). Tests: [`astrocore/tests/test_moonfeatures.py`](https://github.com/mayersjd/AstroProc/blob/517fde8f26750a4b4916563e8f6ac39ef830bd1f/_tools/astrocore/tests/test_moonfeatures.py).
40. <a id="ref-mcdowell-lunar"></a>J. C. McDowell, "Lunar Nomenclature", [planet4589.org](https://planet4589.org/astro/lunar/): the named lunar craters and other features, merging NASA RP-1097 with the USGS Gazetteer of Planetary Nomenclature; 2023 revision.
41. <a id="ref-andersson1982"></a>L. E. Andersson and E. A. Whitaker (1982), *NASA Catalogue of Lunar Nomenclature*, NASA, Reference Publication 1097.
42. <a id="ref-usgs-gazetteer"></a>IAU WG for Planetary System Nomenclature and USGS Astrogeology Science Center, "Gazetteer of Planetary Nomenclature", [planetarynames.wr.usgs.gov](https://planetarynames.wr.usgs.gov).
43. <a id="ref-chapman2007"></a>D. M. F. Chapman (2007), "The Lunar-X Files: A Fleeting Vision near the Crater Werner", *Journal of the Royal Astronomical Society of Canada* 101(2), 51-56, [rasc.ca](https://www.rasc.ca/sites/default/files/publications/JRASC-2007-04-lr.pdf). Table III: L. Phillips's predictions with the Lunar Terminator Visualization Tool.
44. <a id="ref-mcintyre2026"></a>M. McIntyre, "Popular Clair-Obscur Effects: Times for 2026", [marymcintyreastronomy.co.uk](https://marymcintyreastronomy.co.uk/wp-content/uploads/sites/2/2026/01/Lunar-Clair-Obscur-Times-2026-Mary-McIntyre.pdf).
45. <a id="ref-urania2026"></a>"Almanach astronomiczny 2026", Urania, [urania.edu.pl](https://www.urania.edu.pl/pliki/almanach/2026/Bloki/LibrKs.pdf): page 81, the Moon's largest librations in 2026.
46. <a id="ref-astroplan-eclipses-limit_deg"></a>Code: [`astroplan/eclipses.py, LIMIT_DEG`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/eclipses.py#L27), [`astroplan/eclipses.py, lunar`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/eclipses.py#L107) and [`astroplan/eclipses.py, solar_local`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/eclipses.py#L230).
47. <a id="ref-astroplan-test_live-test_candidates_find_known_eclipses"></a>Tests: [`astroplan/tests/test_live.py, test_candidates_find_known_eclipses`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L121); [`astroplan/tests/test_live.py, test_lunar_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L50); [`astroplan/tests/test_live.py, test_solar_local_geometry`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_live.py#L101).
48. <a id="ref-meeus1998-ch54"></a>J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 54, eclipses.
49. <a id="ref-espenak2009-shadow"></a>F. Espenak and J. Meeus (2009), *Five Millennium Canon of Lunar Eclipses: −1999 to +3000*, NASA/TP-2009-214172, [eclipse.gsfc.nasa.gov/LEcat5/shadow.html](https://eclipse.gsfc.nasa.gov/LEcat5/shadow.html): "Enlargement of Earth's shadows".
50. <a id="ref-espenak-le2025"></a>F. Espenak, NASA/GSFC, [Total Lunar Eclipse of 2025 Mar 14](https://eclipse.gsfc.nasa.gov/LEplot/LEplot2001/LE2025Mar14T.pdf). The offline comparison uses the published UT contacts and umbral magnitude with bundled [NASA/JPL Horizons](https://ssd.jpl.nasa.gov/horizons) samples.
51. <a id="ref-espenak2006"></a>F. Espenak and J. Meeus (2006), *Five Millennium Canon of Solar Eclipses: −1999 to +3000*, NASA/TP-2006-214141, [NTRS 20070003587](https://ntrs.nasa.gov/citations/20070003587).
52. <a id="ref-astroplan-path"></a>Code: [`astroplan/shadow.py, path`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L185), [`limits`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L119) and [`centre`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/shadow.py#L83); [`astroplan/trip.py, at_place`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/trip.py#L185) and [`moon_up`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/trip.py#L242); [`astroplan/landmap.py`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/astroplan/landmap.py). Tests: [`astroplan/tests/test_path.py`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/tests/test_path.py).
53. <a id="ref-nasa-path-2027"></a>F. Espenak, NASA/GSFC, [Path of the Total Solar Eclipse of 2027 Aug 02](https://eclipse.gsfc.nasa.gov/SEpath/SEpath2001/SE2027Aug02Tpath.html), and the same table for 2023 April 20, 2023 October 14 and 2028 January 26. The tables leave the Moon's outline out, which they say moves the limits by 1 to 3 km.
54. <a id="ref-natural-earth"></a>"Natural Earth", free vector and raster map data, [naturalearthdata.com](https://www.naturalearthdata.com/).
55. <a id="ref-snyder1987"></a>J. P. Snyder (1987), *Map Projections: A Working Manual*, US Geological Survey, Professional Paper 1395, [pubs.usgs.gov](https://pubs.usgs.gov/publication/pp1395): pages 182--190, the Lambert azimuthal equal-area projection.
56. <a id="ref-astroplan-test_path-nasa"></a>Test: [`astroplan/tests/test_path.py, test_nasas_path_tables`](https://github.com/mayersjd/AstroProc/blob/598dadaacb81c612307bfcba2f3fe68e81fb4c24/_tools/astroplan/tests/test_path.py#L36).
57. <a id="ref-astroplan-test_shoot-test_total_2024_dallas"></a>Test: [`astroplan/tests/test_shoot.py, test_total_2024_dallas`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_shoot.py#L95).
58. <a id="ref-espenak2004-tab23"></a>F. Espenak and J. Anderson (2004), *Total Solar Eclipse of 2006 March 29*, NASA/TP-2004-212762, [eclipse.gsfc.nasa.gov](https://eclipse.gsfc.nasa.gov/SEmono/TSE2006/TSE2006tab/TSE2006-tab23.html): Table 23, solar eclipse exposure guide.
59. <a id="ref-astroplan-shoot-exposure_s"></a>Code: [`astroplan/shoot.py, exposure_s`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/shoot.py#L48) and [`astroplan/shoot.py, bracket`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/shoot.py#L87).
60. <a id="ref-astroplan-test_shoot-test_espenak_solar_table_iso100_f16"></a>Tests: [`astroplan/tests/test_shoot.py, test_espenak_solar_table_iso100_f16`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_shoot.py#L40); [`astroplan/tests/test_shoot.py, test_espenak_lunar_partial_iso400_f8`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_shoot.py#L46).
61. <a id="ref-lola-ldem16"></a>G. A. Neumann (2010), *Lunar Reconnaissance Orbiter Lunar Orbiter Laser Altimeter gridded data records*, NASA Planetary Data System, data set LRO-L-LOLA-4-GDR-V1.0: elevation map [LDEM_16](https://imbrium.mit.edu/DATA/LOLA_GDR/CYLINDRICAL/IMG/LDEM_16.LBL), 16 pixels per degree (1.9 km).
62. <a id="ref-astroplan-edge"></a>Code: [`astroplan/edge.py, contacts`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/astroplan/edge.py#L78) and [`astroplan/shoot.py, with_real_edge`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/astroplan/shoot.py#L226). Tests: [`astroplan/tests/test_edge.py, test_never_glasses_off_outside_totality`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L73) and [`astroplan/tests/test_edge.py, test_short_totality_keeps_the_glasses_on`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L97).
63. <a id="ref-astroplan-test_edge-cadiz"></a>Test: [`astroplan/tests/test_edge.py, test_cadiz_2027_has_the_glasses_back_on_in_time`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L58).
64. <a id="ref-emslie2026"></a>A. G. Emslie, H. S. Hudson et al. (2026), "SunSketcher: a citizen science network project for the heliophysics big year", *Frontiers in Astronomy and Space Sciences* 12, 1724714, [doi:10.3389/fspas.2025.1724714](https://doi.org/10.3389/fspas.2025.1724714): table 3, the mean difference between the contact times measured in 2024 and those the app had worked out.
65. <a id="ref-astroplan-test_edge-photographed"></a>Test: [`astroplan/tests/test_edge.py, test_2024_as_photographed`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L42).
66. <a id="ref-quaglia2021"></a>L. Quaglia, J. Irwin, K. Emmanouilidis and A. Pessi (2021), "Estimation of the eclipse solar radius by flash spectrum video analysis", *The Astrophysical Journal Supplement Series* 256(2), 36, [doi:10.3847/1538-4365/ac1279](https://doi.org/10.3847/1538-4365/ac1279).
67. <a id="ref-astroplan-test_edge-never"></a>Test: [`astroplan/tests/test_edge.py, test_never_glasses_off_outside_totality`](https://github.com/mayersjd/AstroProc/blob/430ff60012620fa02ea646f8118c458ded368c7e/_tools/astroplan/tests/test_edge.py#L73).
68. <a id="ref-open-meteo-docs"></a>Open-Meteo, "Weather Forecast API", [open-meteo.com/en/docs](https://open-meteo.com/en/docs).
69. <a id="ref-astroplan-weather"></a>Code: [`astroplan/weather.py, words`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L196), [`url`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L38) and [`forecasts`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/astroplan/weather.py#L117). Tests: [`astroplan/tests/test_weather.py`](https://github.com/mayersjd/AstroProc/blob/59ac338e154d1a1b34980309054b50ec5c1a233f/_tools/astroplan/tests/test_weather.py).
70. <a id="ref-nws-terms"></a>National Weather Service, Birmingham, Alabama, "National Weather Service Terminology", [weather.gov/bmx/nwsterms](https://www.weather.gov/bmx/nwsterms).
71. <a id="ref-arditti2021"></a>D. Arditti (2021), "Dealing with dew", British Astronomical Association, [britastro.org/node/25816](https://britastro.org/node/25816).
72. <a id="ref-metoffice-beaufort"></a>Met Office, "Beaufort wind force scale", [weather.metoffice.gov.uk/guides/coast-and-sea/beaufort-scale](https://weather.metoffice.gov.uk/guides/coast-and-sea/beaufort-scale).
73. <a id="ref-astroplan-prepare"></a>Code: [`astroplan/prepare.py, survey`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L274), [`Polite`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L62) and [`fetch`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/astroplan/prepare.py#L310). Tests: [`astroplan/tests/test_prepare.py`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astroplan/tests/test_prepare.py).
74. <a id="ref-astrocore-horizons-covering"></a>Code: [`astrocore/horizons.py, covering`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astrocore/astrocore/horizons.py#L189). Tests: [`astrocore/tests/test_horizons.py`](https://github.com/mayersjd/AstroProc/blob/4901f4f6a87fe429665b43e1b19c222d27900880/_tools/astrocore/tests/test_horizons.py#L97).
75. <a id="ref-astroplan-framing-panels"></a>Code: [`astroplan/framing.py, panels`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/framing.py#L118), [`astroplan/framing.py, auto_panels`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/framing.py#L86) and [`astroplan/framing.py, best_angle`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/framing.py#L105).
76. <a id="ref-astroplan-discs"></a>Code: [`astroplan/discs.py`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/astroplan/discs.py).
77. <a id="ref-astroplan-test_frame-test_rotation_and_panels"></a>Tests: [`astroplan/tests/test_frame.py, test_rotation_and_panels`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_frame.py#L60); [`astroplan/tests/test_frame.py, test_moon_map_faces_us_and_is_lit_toward_the_sun`](https://github.com/mayersjd/AstroProc/blob/86a9a1a4b3668ff88a85722cc7aef3d86c7d180f/_tools/astroplan/tests/test_frame.py#L267).
78. <a id="ref-astroplan-filterview"></a>Code: [`astroplan/filterview.py, study`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astroplan/astroplan/filterview.py#L96) and [`recolour`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astroplan/astroplan/filterview.py#L200); the sum over the wavelengths, [`astrocore/curves.py, recorded`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astrocore/astrocore/curves.py#L184).
79. <a id="ref-sanchez2007"></a>S. F. Sánchez, N. Cardiel, M. A. W. Verheijen, D. Martín-Gordón, J. M. Vilchez and J. Alves (2007), "PPAK integral field spectroscopy survey of the Orion nebula", *Astronomy & Astrophysics* 465, 207-217, [doi:10.1051/0004-6361:20066620](https://doi.org/10.1051/0004-6361:20066620). tables 1 and 3.
80. <a id="ref-prsa2016"></a>A. Prša, P. Harmanec, G. Torres et al. (2016), "Nominal values for selected solar and planetary quantities: IAU 2015 Resolution B3", *The Astronomical Journal* 152, 41, [doi:10.3847/0004-6256/152/2/41](https://doi.org/10.3847/0004-6256/152/2/41).
81. <a id="ref-vincent1993"></a>L. Vincent (1993), "Morphological grayscale reconstruction in image analysis: applications and efficient algorithms", *IEEE Transactions on Image Processing* 2, 176-201, [doi:10.1109/83.217222](https://doi.org/10.1109/83.217222).
82. <a id="ref-astroplan-test_filterview"></a>Tests: [`astroplan/tests/test_filterview.py, test_a_light_pollution_filters_change_is_close_for_any_nebula_and_star`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astroplan/tests/test_filterview.py#L44), [`test_a_dual_band_filters_change_is_rougher`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astroplan/tests/test_filterview.py#L52) and [`test_the_picture_changes_as_the_spectra_say`](https://github.com/mayersjd/AstroProc/blob/d991fc48ba33c7146a52bca24b7aded617377141/_tools/astroplan/tests/test_filterview.py#L69).
