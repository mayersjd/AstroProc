"""Atmospheric dispersion and the setup's ADC (#316).

Air bends blue light a little more than red, so low in the sky a planet's colours land apart: the blue
image sits above the red one, by an amount that grows with the zenith distance. The finish lines the
colours up (post.rgb_align) and, in the faithful style, undoes the smear left inside each colour band
(restore.dispersion_smear). An atmospheric dispersion corrector (ADC) in front of the camera takes it
out at the telescope.

- **The expected separation** between a colour camera's blue and red bands, without an ADC, from the
  refractive index of air (Edlén's dispersion formula at the site's pressure) and the planet's altitude
  at the capture's middle (the built-in ephemeris and the saved site): R = (n - 1) tan z for each band.
- **With an ADC in the setup** the colours should line up already; when the stacker measures a
  separation of more than a pixel and more than `ADC_LIMIT_ARCSEC` and a third of what the altitude
  alone would give, the report says so (the ADC may be off, or set for another altitude).
- **Without an ADC** the faithful finish takes the smear's length from the altitude and only its
  direction from the measured separation: the measurement on a smooth or noisy disc is a pixel or two
  off, the altitude isn't.

None of this applies without a capture time or a saved site (no altitude), or for a mono camera.
"""
from __future__ import annotations

import datetime as dt
import math

ARCSEC = 206264.806
BAND_UM = {"B": 0.465, "R": 0.600}   # where a colour camera's blue and red bands are centred (post.CHANNEL_UM)
TEMP_C = 10.0                      # a night's air temperature, taken as typical
SEA_LEVEL_TORR = 760.0
SCALE_HEIGHT_M = 8434.0            # the pressure falls by e with this much height
MIN_ALTITUDE_DEG = 5.0             # lower than this, tan z (and the plane-parallel air) no longer holds
ADC_LIMIT_ARCSEC = 0.5             # with an ADC, a measured separation above this (and a third of the
                                   # uncorrected one) is flagged: a judgement, about a third of good seeing


def refractivity(um: float, p_torr: float = SEA_LEVEL_TORR, t_c: float = TEMP_C) -> float:
    """n - 1 of dry air at wavelength `um` (micrometres, in vacuum), pressure (torr) and temperature
    (deg C), from Edlén (1966): the dispersion formula for standard air (15 C, 760 torr) and its
    correction for density."""
    s2 = (1.0 / um) ** 2
    std = (8342.13 + 2406030.0 / (130.0 - s2) + 15997.0 / (38.9 - s2)) * 1e-8
    return std * p_torr * (1.0 + p_torr * (0.817 - 0.0133 * t_c) * 1e-6) / (720.775 * (1.0 + 0.003661 * t_c))


def pressure_torr(elevation_m: float | None) -> float:
    """The air pressure at the site's height (an isothermal atmosphere)."""
    return SEA_LEVEL_TORR * math.exp(-max(float(elevation_m or 0.0), 0.0) / SCALE_HEIGHT_M)


def separation_arcsec(alt_deg: float, elevation_m: float | None = 0.0) -> float:
    """How far apart (arcsec) the blue and red bands land without an ADC at this altitude."""
    alt = max(float(alt_deg), MIN_ALTITUDE_DEG)
    p = pressure_torr(elevation_m)
    dn = refractivity(BAND_UM["B"], p) - refractivity(BAND_UM["R"], p)
    return dn * math.tan(math.radians(90.0 - alt)) * ARCSEC


def altitude(planet: str | None, start_utc: str | None, duration_s=None, site: dict | None = None):
    """(altitude in deg, site elevation in m) of the planet at the capture's middle from the saved site;
    None without a planet, a capture time or a site."""
    from . import identify
    if not planet or identify.is_unknown(planet) or not start_utc:
        return None
    from astrocore.lucky.sources import parse_iso_utc
    ts = parse_iso_utc(str(start_utc))
    if ts is None:
        return None
    t0 = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    if site is None:
        try:
            from astrocore import site as _site
            site = _site.get()
        except (ValueError, OSError):
            site = None
    if not site:
        return None
    t = t0 + dt.timedelta(seconds=float(duration_s or 0) / 2.0)
    try:
        s = identify.sky(planet, t)
    except (KeyError, ValueError):
        return None
    return (identify.altitude(s["ra"], s["dec"], t, site["latitude"], site["longitude"]),
            float(site.get("elevation_m") or 0.0))


def assess(shifts: dict | None, scale: float, optics: dict | None):
    """What the setup says about the colours' separation the finish measured.

    `shifts`: the red and blue channels' shifts onto green (native px, report["rgb_shift_native_px"]);
    `optics`: pipeline.optics_of's (adc, altitude_deg, elevation_m, arcsec_px). Returns (the report's
    "dispersion" record or None, a warning or None, the smear to undo as (dx, dy) stack px or None to
    use the measured one)."""
    o = optics or {}
    alt, arcsec_px, adc = o.get("altitude_deg"), o.get("arcsec_px"), o.get("adc")
    measured = _measured_separation(shifts or {})
    if adc is None and alt is None:
        return None, None, None
    rec, expected = _dispersion_record(adc, alt, o.get("elevation_m"), arcsec_px, measured)
    warning = _adc_warning(adc, rec, expected, measured)
    smear = None
    if not adc and expected is not None and arcsec_px and measured is not None and measured[2]:
        smear = _altitude_smear(measured, expected / float(arcsec_px) * scale)
        if smear is not None:
            rec["smear_from"] = "altitude"
    return rec, warning, smear


def _dispersion_record(adc, alt, elevation_m, arcsec_px, measured):
    """The report's record (the ADC, the altitude and the separation expected there without one, the
    separation measured) and the expected separation (arcsec, None without an altitude)."""
    rec = {"adc": adc}
    expected = None
    if alt is not None:
        rec["altitude_deg"] = round(float(alt), 1)
        expected = separation_arcsec(alt, elevation_m)
        rec["expected_without_adc_arcsec"] = round(expected, 2)
    if measured is not None:
        rec["measured_px"] = round(math.hypot(measured[0], measured[1]), 2)
        if arcsec_px:
            rec["measured_arcsec"] = round(rec["measured_px"] * float(arcsec_px), 2)
    return rec, expected


def _measured_separation(sh: dict):
    """Blue's shift from red (dx, dy, whether both were measured on the planet itself); None without both."""
    if not (sh.get("B") and sh.get("R")):
        return None
    dx, dy = sh["B"][0] - sh["R"][0], sh["B"][1] - sh["R"][1]
    return dx, dy, not sh.get("B_from") and not sh.get("R_from")


def _altitude_smear(measured, length: float):
    """The smear to undo: the altitude's expected length (stack px) along the measured direction; None when
    no direction was measured."""
    m = math.hypot(measured[0], measured[1])
    if m > 0:
        return measured[0] / m * length, measured[1] / m * length
    return None


def _adc_warning(adc, rec, expected, measured):
    """With an ADC, a separation that it should have taken out."""
    if not adc or measured is None or not measured[2] or "measured_arcsec" not in rec:
        return None
    limit = max(ADC_LIMIT_ARCSEC, (expected or 0.0) / 3.0)
    if rec["measured_px"] <= 1.0 or rec["measured_arcsec"] <= limit:
        return None
    alt = f" at {rec['altitude_deg']:.0f} deg altitude" if "altitude_deg" in rec else ""
    unc = f" (about {expected:.1f}\" without one)" if expected is not None else ""
    return (f"the colours were {rec['measured_arcsec']:.1f}\" apart{alt} with an ADC in the setup{unc}: "
            "it may have been off, or set for another altitude")
