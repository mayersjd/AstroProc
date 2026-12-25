"""Post-processing of a stacked planet image.

Steps: background -> RGB (dispersion) alignment -> white balance -> sharpening -> black point and
linear stretch -> crop.

The sharpening is one linear filter, the one a hand-tuned RegiStax wavelet scheme amounts to (found by
comparing AutoStakkert stacks with the RegiStax results made from them by hand). The result is the
stack with every spatial frequency f (cycles/px) multiplied by

    T(f) = (1 + s * (2 pi sigma f)^2) * exp(-(f * sigma / c)^2)

sigma is the blur of the stack (the Gaussian sigma of its limb), s the strength and c the cut; the
colour (each channel minus the luminance) is filtered the same way with its own s and c: colour
contrast is sharpened like detail, which is where the orange belts and bluish zones come from. The
first factor undoes the blur (a boost of about ten at periods of 1.3 sigma), the second removes what
is finer than the blur let through (noise). A share of the disc's brightness is then taken off
everything (the black point) and the stretch is linear.

The values of s, c, the black point, colour and brightness come from a reference (reference.py:
hand-made results, measured by `planetproc fit`). For a capture of the reference's planet the
strength and the black point are then fitted to the capture itself, so that its finished picture has
the reference's look (look.py; adapt_to_reference below).

Three things are added to what RegiStax does. The boost is scaled per frequency by how far the
disc's signal stands above the noise there (noise from the difference of two half-stacks; without
one, from the stack's own high-frequency floor), so a noisy stack is sharpened less instead of turning
grainy. The limb cannot overshoot outwards: outside the limb the result is held within the values the
stack has nearby (no bright halo, no dark moat in the sky), and just inside it below the stack's
brightest nearby value (no bright rim), and the colour boost fades out at the limb
(no coloured rim). A flat-topped (overexposed) disc and a lossy source (phone video) are sharpened
less.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import dispersion, ephem, faithful, gearcheck, limbfit, look, reference, trust
from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore.lucky.align import _centroid, rgb_shift  # noqa: F401
from astrocore.lucky.sharpen import (_F_CENTERS, _F_EDGES, _ring_power, estimate_psf_sigma,  # noqa: F401
                                     hold_limb, planet_region, radial_filter, sharpen_transfer,
                                     signal_weight, signed_distance)
from astrocore.lucky.align import Registrar, translate  # noqa: F401
from .detect import disc_mask
from astrocore.lucky.imgutil import robust_bg_noise, to_lum  # noqa: F401

# the look when there is no reference (post.reference = none): the filter of the module text, as first
# fitted by hand. A reference (reference.py) carries its own values of these.
FIT = {"strength": 1.4, "cut": 0.75, "chroma_strength": 1.7, "chroma_cut": 0.65,
       "black": 0.2, "brightness": 0.62, "noise_k": 2.0}

# how far the per-capture fit may move the reference's sharpening, as a factor either way
ADAPT_RANGE = (0.5, 1.6)
LOSSY_STRENGTH = 0.25
GRAIN_ALLOW = 1.25         # the finished picture may be this grainy against the reference's (look.py `grain`)
FINE_ALLOW = 1.0           # ...and have this much of its fine contrast, where the noise image can't be relied on (_held_limits)
NOISE_SHOWN = 0.25         # ...and its own noise, sharpened, may reach this share of the belts' contrast (look.py `coarse`)
GRAIN_MAX_K = 64.0         # the noise limit is tightened by at most this factor to get there
GRAIN_MIN_CUT = 0.5        # ...and then the filter's cut-off lowered to no less than this share
CLIP_RING_SIGMA = 1.5      # px: the soft edge of the part where a colour channel is clipped
CLIPPED = 0.9              # a channel this close to its brightest value is taken as clipped: at the edge of the
#                            clipped part, the seeing clips it in some of the stacked frames only
NO_DISC_FIT = ("Saturn", "Venus", "Mercury")        # planets whose edge isn't a whole limb: no disc fit for the blur
BLUR_MAX_PHASE = 30.0      # deg: at a larger phase the terminator, part of the edge, spoils the disc fit
FLAT_DISC_K = 0.15         # a fitted limb darkening below this may be a flat (overexposed) disc's, not a planet's
FLAT_TOP = 0.15            # a larger share of the disc's core than this at its brightest value: overexposed


# ---------------------------------------------------------------------------------------- the planet
def disc_blur(lum, mask, planet=None, phase_deg=None):
    """(the picture's blur, a Gaussian sigma in px, or None; "disc" or "limb", how it was measured). From a
    blurred, limb-darkened disc fitted to the planet (gearcheck.fit_disc), which tells the blur from the
    planet's own fading towards its limb. Where that model doesn't hold, from the brightness across the
    limb, which counts the fading as blur and reads no more than about 6 px: Saturn (rings), Venus and
    Mercury and a phase above BLUR_MAX_PHASE (a terminator), a flat disc (overexposed) and an unnamed
    planet. A flat disc is one fitted without limb darkening and with a flat top (_flat_top): a very soft
    disc hides its limb darkening from the fit, but not its blur. This is the finish's own measure, which
    the references were fitted with: a Gaussian that follows the blur's wings too. seeing_sigma gives the
    blur itself."""
    if planet in ephem.POLAR_RATIO and planet not in NO_DISC_FIT and (phase_deg or 0.0) <= BLUR_MAX_PHASE:
        fit = gearcheck.fit_disc(lum, ephem.POLAR_RATIO[planet])
        if fit is not None and (fit["limb_k"] >= FLAT_DISC_K or _flat_top(lum, _core(mask), False) <= FLAT_TOP):
            return float(fit["blur_sigma_px"]), "disc"
    return estimate_psf_sigma(lum, mask), "limb"


def seeing_sigma(lum, planet) -> float | None:
    """The blur's width as a star would show it (px; the Gaussian sigma as wide at half the peak), from a disc
    blurred by a star's real shape, with its wings (gearcheck.fit_disc). disc_blur reads about 1.4 times more.
    None when the disc can't be fitted."""
    fit = gearcheck.fit_disc(lum, ephem.POLAR_RATIO[planet], wings=True)
    return None if fit is None else float(fit["blur_sigma_px"])


def geometry(lum, mask, scale=1.0, planet=None, phase_deg=None, blur=None):
    """The planet in a background-subtracted luminance image: {"sigma" (blur, px), "psf" (None if
    not measurable), "blur_from" (disc_blur's), "diameter", "sd" (signed distance to the limb,
    or None on a tiny disc), "inner"
    (the disc without its limb), "deep" (its middle), "look" (where the look is measured)}. `blur`:
    disc_blur's answer when it is known already (fitting it takes half a second)."""
    psf, blur_from = blur or disc_blur(lum, mask, planet, phase_deg)
    region = planet_region(lum)
    sig = max(psf or 1.5 * scale, 0.8)
    ys, xs = np.nonzero(region)
    diameter = float(max(np.ptp(xs), np.ptp(ys)) + 1) if len(xs) else 0.0
    sd = signed_distance(region) if diameter >= 12 else None
    inner = (sd > 1.5 * sig) if sd is not None else (mask > 0)
    if inner.sum() < 40:
        inner = mask > 0
    deep = (sd > 0.35 * float(sd.max())) if sd is not None else (cv2.erode(mask, np.ones((5, 5), np.uint8)) > 0)
    if not np.any(deep):
        deep = mask > 0
    # where the look is measured (look.py): in disc units like the look itself, 12 % of the way in
    whole = (sd > 0.12 * float(sd.max())) if sd is not None else inner
    return {"psf": psf, "blur_from": blur_from, "sigma": sig, "diameter": diameter, "sd": sd, "inner": inner, "deep": deep,
            "look": whole}


def limit_grain(lum, nlum, geo, strength, cut, k, targets, noise_estimated=False):
    """Keeps the finished picture no grainier than the reference's: its `grain` (look.metrics: contrast
    at scales finer than the telescope resolves, against the belts') within GRAIN_ALLOW of the
    reference's. The stack's measured noise, sharpened alike, is kept within NOISE_SHOWN of the belts'
    contrast (`noise`), so a noisy stack isn't sharpened into mottling that the picture itself can't tell
    from detail. The half-stack noise image can miss noise both halves share (a video's compression), so
    the grain is measured on the sharpened picture itself. `fine` is measured too, but it is mostly the
    planet's own detail, so it is a limit (FINE_ALLOW) only where the other two can't tell the noise
    (_held_limits); `noise_estimated`: nlum was estimated from the sky, not measured from half-stacks.
    First the noise limit's k is raised, by up to GRAIN_MAX_K: the frequencies nearest the noise lose
    their boost first, the belts and the larger detail keep theirs. If that is not enough (a noise
    estimate that sees too little of the noise), the filter's cut-off is lowered, to no less than
    GRAIN_MIN_CUT of its value: the finest scales go.
    Returns (weights, k factor, cut, report); weights None when nothing needs doing or can be measured."""
    limits = _grain_limits(targets)
    if nlum is not None:
        limits["noise"] = NOISE_SHOWN

    def weights(factor):
        return signal_weight(lum, nlum, geo["inner"], k * factor)

    def measured(w, c=cut):
        t = sharpen_transfer(geo["sigma"], strength, c, w)
        sharp = radial_filter(lum, t)
        m = look.metrics(sharp, geo["look"], geo["diameter"]) or {}
        if m and nlum is not None:
            on = geo["look"]
            m["noise"] = float(np.std(radial_filter(nlum, t)[on])) / max(float(np.median(sharp[on])) * m["coarse"], 1e-9)
        return m

    m0 = measured(weights(1.0))
    if _worst_excess(m0, limits) is None:
        return None, 1.0, cut, None
    rep = {key: {"limit": round(lim, 3), "measured": round(m0[key], 3)} for key, lim in limits.items() if m0.get(key)}
    limits = _held_limits(limits, m0, nlum is not None and not noise_estimated)
    if "fine" in rep and "fine" not in limits:
        rep["fine"]["held"] = False
    if _worst_excess(m0, limits) <= 1.0:
        return None, 1.0, cut, rep
    inv, e1, n = look.solve(lambda x: _worst_excess(measured(weights(1.0 / x)), limits), 1.0, 1.0 / GRAIN_MAX_K, 1.0)
    w = weights(1.0 / inv)
    rep.update({"noise_limit_factor": round(1.0 / inv, 1), "evaluations": n + 1})
    if e1 > 1.03:
        cf, _, n2 = look.solve(lambda x: _worst_excess(measured(w, cut * x), limits), 1.0, GRAIN_MIN_CUT, 1.0)
        cut = cut * cf
        rep.update({"cut": round(cut, 2), "evaluations": n + n2 + 1})
    _note_reached(rep, measured(w, cut))
    return w, 1.0 / inv, cut, rep


def _grain_limits(targets) -> dict:
    """limit_grain's limits: GRAIN_ALLOW times the reference's grain and FINE_ALLOW times its fine, for those it has."""
    return {key: allow * targets[key] for key, allow in (("grain", GRAIN_ALLOW), ("fine", FINE_ALLOW))
            if targets.get(key)}


def _held_limits(limits: dict, m0: dict, own_noise: bool) -> dict:
    """The limits that are held to. `fine` is left out where the stack has a noise image of its own and the
    disc is large enough for `grain`: what its contrast holds beyond the noise is then the planet's detail,
    and noise that the noise image misses shows in `grain`, where the telescope resolves nothing."""
    if own_noise and m0.get("grain") and "grain" in limits:
        return {key: lim for key, lim in limits.items() if key != "fine"}
    return limits


def _worst_excess(m: dict, limits: dict):
    """The worst of the measures against its limit (<= 1 is within); None when none was measured."""
    r = [m[key] / lim for key, lim in limits.items() if m.get(key)]
    return max(r) if r else None


def _note_reached(rep: dict, m1: dict) -> None:
    """Add what each measure in limit_grain's report reached after the change."""
    for key in ("grain", "fine", "noise"):
        if key in rep:
            rep[key]["reached"] = round(m1[key], 3)


FAITHFUL_TOP = 0.95


# where the faithful finish takes the blur from: "auto" = by planet, BLUR_ORDER (the first that
# works); or one of "balance" (the planet's balance of scales from Hubble, faithful.BALANCE), "limb"
# (limbfit) or "spectrum" (faithful.blur_from_spectrum, the fallback)
FAITHFUL_BLUR = "auto"
BLUR_ORDER = {
    # Saturn's rings and globe limb are sharp, known edges: measured there first (it gave a real
    # Saturn capture more detail than the balance, which is of the globe alone, and agrees with it at
    # mid scales); the balance when the rings hide the limb (edge-on)
    "Saturn": ("limb", "balance"),
    # a planet with a phase has a terminator for half its edge, which the limb fit can't take for a
    # limb: the balance only (Mars, from its albedo map)
    "Mars": ("balance",),
    # Venus shows no detail in visible light, and Mercury a little only to telescopes far larger
    # than the seeing allows for it so low in the sky; with a phase as well, no blur can be
    # measured: the noise is suppressed but nothing is restored
    "Venus": (),
    "Mercury": (),
    None: ("balance", "limb"),
}
FAITHFUL_HALO = True            # take the scattered-light glow out first (faithful.remove_halo)
FAITHFUL_LOCAL = True           # the Wiener factor by the local noise (faithful.local_wiener)
FAITHFUL_CHANNELS = True        # each colour's own diffraction limit and dispersion smear in its colour
FAITHFUL_CHANNEL_BLUR = False   # and each colour's own blur, from its spectrum against the balance curve:
#                                 off, the curve is the brightness's and a colour's own balance differs
#                                 (Jupiter's red has less fine detail); the truth test showed it adds error
#                                 (each channel restored whole on its own instead brought out colour
#                                 noise on a real capture)
CHANNEL_UM = {"B": 0.465, "G": 0.535, "R": 0.600}     # where a colour camera's channels are centred


def _disc_curve(x, nx, sd, diameter, inner, win):
    """(SNR curve, shared-noise factor, signal spectrum, noise spectrum) of an image on the disc."""
    ps = faithful.disc_spectrum(x, sd, diameter, _F_EDGES, inner, win)
    if nx is not None:
        pn = faithful.disc_spectrum(nx, sd, diameter, _F_EDGES, inner, win)
    else:                  # no noise image: the level the stack's spectrum settles at
        pn = np.full(len(_F_CENTERS), float(np.median(ps[_F_CENTERS > faithful.HIGH_F])))
    snr, share = faithful.snr_curve(ps, pn, _F_CENTERS)
    return snr, share, ps, pn * share


def _blur_estimate(lum, planet, ps, pn, d_true, optics, fc, sig, diameter):
    """The stack's blur (its MTF at _F_CENTERS) from the first way that gives one: the planet's
    known brightness balance, a fit to its limb, else the spectrum. Returns (h, source, limb)."""
    limb, h, source = None, None, None
    order = BLUR_ORDER.get(planet, BLUR_ORDER[None]) if FAITHFUL_BLUR == "auto" else (FAITHFUL_BLUR,)
    for way in order:
        if way == "balance":
            h = faithful.blur_from_balance(planet, _F_CENTERS, ps, pn, d_true, optics.get("year"))
        elif way == "limb":
            limb = limbfit.measure(lum, planet_region(lum), planet, fc, optics.get("ring_tilt_deg"), sig)
            h = None if limb is None else np.maximum(limbfit.transfer_at(limb, _F_CENTERS), 1e-6)
        if h is not None:
            source = way
            break
    if h is None and order:
        h, source = faithful.blur_from_spectrum(_F_CENTERS, ps, pn, diameter), "spectrum"
    return h, source, limb


def _colour_fade(sd, sig):
    """How much of the colour's restoration to keep: none at the limb, all inside it."""
    return np.clip((sd - 0.5 * sig) / (1.5 * sig), 0, 1) if sd is not None else 1.0


def _local_colour(img, noise, lum, nlum, new_lum, k: dict, rep: dict):
    """The colour (each channel less the brightness), restored by its own noise (it has far less
    signal than the brightness) with each channel's own blur and diffraction limit, and the smear
    the atmosphere's dispersion leaves inside the channel undone."""
    out, rep["channels"] = [], {}
    cfade = _colour_fade(k["sd"], k["sig"])
    for c, name in enumerate("BGR"):
        ch, nch = img[..., c], noise[..., c]
        hc = None
        if k["source"] == "balance" and FAITHFUL_CHANNELS and FAITHFUL_CHANNEL_BLUR:
            _, _, cps, cpn = k["curve"](ch, nch)
            hc = faithful.blur_from_balance(k["planet"], _F_CENTERS, cps, cpn, k["d_true"], k["optics"].get("year"))
        hc = k["h"] if hc is None else hc
        fcc = k["fc"] * faithful.WAVELENGTH_UM / CHANNEL_UM[name] if k["fc"] else None
        chroma, nchroma = ch - lum, nch - nlum
        csnr = k["curve"](chroma, nchroma)[0]
        tc = faithful.wiener_transfer(_F_CENTERS, csnr, hc, k["ft"], fc=fcc)
        length, angle = faithful.dispersion_smear(k["disp"] or (0.0, 0.0), name) if FAITHFUL_CHANNELS \
            else (0.0, 0.0)
        corr = faithful.smear_correction(length, angle)
        rc = faithful.filter2d(chroma, lambda fy, fx, tc=tc, corr=corr: tc(np.hypot(fy, fx)) * corr(fy, fx))
        out.append(new_lum + chroma + cfade * (rc - chroma))
        rep["channels"][name] = {"smear_px": round(length, 2),
                                 "blur_mtf": None if hc is None else [round(float(x), 3) for x in hc[::3]]}
    return np.dstack(out)


def _global_colour(img, noise, lum, nlum, new_lum, k: dict, clipped):
    """The colour restored with the brightness's blur, one Wiener filter over the whole disc."""
    chroma = [img[..., c] - lum for c in range(3)]
    out = []
    for c in range(3):
        nch = (noise[..., c] - nlum) if noise is not None else None
        csnr = k["curve"](chroma[c], nch)[0]
        tc = faithful.wiener_transfer(_F_CENTERS, csnr, k["h"], k["ft"], fc=k["fc"])
        if clipped:
            tc = lambda f: np.ones_like(np.asarray(f, np.float64))  # noqa: E731
        cfade = _colour_fade(k["sd"], k["sig"])
        out.append(new_lum + chroma[c] + cfade * (radial_filter(chroma[c], tc) - chroma[c]))
    return np.dstack(out)


def _sharpen_report(halo, source, planet, optics, limb, h, d_true, share, ft, snr, tl, arcsec_px, fc) -> dict:
    """The faithful restoration's report."""
    rep = {"halo": halo, "blur_from": source,
           "balance_year": faithful.balance_curve(planet, optics.get("year"))[1] if source == "balance" else None,
           "limb_fit": None if limb is None else {k: (round(v, 4) if isinstance(v, float) else v) for k, v in limb.items()},
           "blur_mtf": None if h is None else [round(float(x), 3) for x in h[::3]],
           "diameter_px": None if not d_true else round(float(d_true), 1),
           "shared_noise_factor": round(share, 2), "target_cutoff": round(ft, 3),
           "snr": [round(float(x), 2) for x in snr[::3]],
           "peak_gain": round(float(np.max(tl(_F_CENTERS))), 1)}
    rep.update(faithful.resolution_report(_F_CENTERS, snr, arcsec_px, fc))
    return rep


RIM_DEPTH = 2.0                 # the band inside the limb held from a bright rim, in limb-blur sigmas


def _hold_rim(new, old, sd, sig):
    """Inside the limb, in a band RIM_DEPTH sigmas deep (fading out inwards), the sharpened image is
    held below the brightest the stack has within 1.5 sigma. Sharpening the limb's step rings, and its
    first lobe lands just inside the limb as a bright rim that isn't on the planet (#313); detail in
    the band can still gain contrast up to its neighbourhood's brightest value."""
    r = max(1, int(round(1.5 * sig)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    w = np.clip((RIM_DEPTH * sig - sd) / sig, 0.0, 1.0) * (sd > -0.5 * sig)
    if new.ndim == 3:
        w = w[..., None]
        hi = np.dstack([cv2.dilate(old[..., c], ker) for c in range(old.shape[2])])
    else:
        hi = cv2.dilate(old, ker)
    return w * np.minimum(new, hi) + (1.0 - w) * new


def _keep_sky(new, img, sd, sig):
    """Hold the limb, and keep the stack's sky beyond the limb's glow: it holds no detail, so the
    restoration's faint ripples off the bright limb don't show as rings around the planet."""
    if sd is not None:
        new = _hold_rim(hold_limb(new, img, sd, sig), img, sd, sig)
        w = np.clip((sd + 3.0 * sig) / (2.0 * sig), 0.0, 1.0)
        new = img + (w[..., None] if new.ndim == 3 else w) * (new - img)
    return new


def _without_halo(img, noise, lum, geo):
    """The wide halo taken out (faithful.remove_halo) when the disc's edge was measured: (img, noise, lum,
    halo), halo None when none was taken out."""
    halo = None
    if geo["sd"] is not None and FAITHFUL_HALO:
        img, noise, halo = faithful.remove_halo(img, lum, geo["sd"], geo["sigma"], geo["diameter"], noise)
        if halo is not None:
            lum = to_lum(img) if img.ndim == 3 else img
    return img, noise, lum, halo


def _cutoff(optics, scale):
    """The optics (an empty dict for none), the image's arcsec per pixel and its diffraction cutoff (None
    when unknown)."""
    optics = optics or {}
    arcsec_px = (optics.get("arcsec_px") or 0) / max(scale, 1e-6) or None
    return optics, arcsec_px, faithful.diffraction_cutoff(optics.get("aperture_mm"), arcsec_px)


def _gentle(tl, clipped):
    """A flat-topped (clipped) disc gets little of the restoration, or its edge rings."""
    if not clipped:
        return tl
    return lambda f: 1.0 + 0.35 * (tl(f) - 1.0)


def _restored(img, noise, lum, nlum, new_lum, k, rep, color, clipped, share):
    """The restored image: through the local Wiener filter where the noise is known (and the disc isn't
    clipped), else the global one; the colour too when there is one."""
    if FAITHFUL_LOCAL and noise is not None and not clipped:
        g = faithful.restore_transfer(_F_CENTERS, k["h"], k["ft"], fc=k["fc"])
        new_lum, wts = faithful.local_wiener(radial_filter(lum, g), radial_filter(nlum, g), share)
        rep["local_weight"] = [round(x, 2) for x in wts]
        return _local_colour(img, noise, lum, nlum, new_lum, k, rep) if color else new_lum
    if color:
        return _global_colour(img, noise, lum, nlum, new_lum, k, clipped)
    return new_lum


def _faithful_sharpen(img, noise, lum, geo, color, clipped, scale, optics, planet=None, disp=None):
    """The faithful finish's restoration (faithful.py): a Wiener filter from the measured noise, blur
    and diffraction limit, on the luminance and, with the colour's own noise, on the colour."""
    sig, sd = geo["sigma"], geo["sd"]
    img, noise, lum, halo = _without_halo(img, noise, lum, geo)
    if sd is None:         # a disc under 12 px: no signed distance was measured
        return img, {"halo": halo, "skipped": "the disc is too small to measure its detail"}
    inner, win = faithful.disc_window(sd, geo["diameter"], sig)
    if int(inner.sum()) < 12:
        return img, {"halo": halo, "skipped": "the disc is too small to measure its detail"}
    optics, arcsec_px, fc = _cutoff(optics, scale)
    nlum = to_lum(noise) if noise is not None else None

    def curve(x, nx):
        return _disc_curve(x, nx, sd, geo["diameter"], inner, win)
    snr, share, ps, pn = curve(lum, nlum)
    d_true = faithful.true_diameter(planet, geo["diameter"])     # BALANCE's u is per equatorial diameter
    h, source, limb = _blur_estimate(lum, planet, ps, pn, d_true, optics, fc, sig, geo["diameter"])
    ft = faithful.supported_cutoff(_F_CENTERS, snr, fc)
    # restored to a response that falls smoothly past the finest scale the data support (no rings
    # from stopping abruptly), and the Wiener factor where the noise wins
    tl = _gentle(faithful.wiener_transfer(_F_CENTERS, snr, h, ft, fc=fc), clipped)
    new_lum = radial_filter(lum, tl)
    rep = _sharpen_report(halo, source, planet, optics, limb, h, d_true, share, ft, snr, tl, arcsec_px, fc)
    k = {"sd": sd, "sig": sig, "curve": curve, "h": h, "ft": ft, "fc": fc, "source": source, "planet": planet,
         "d_true": d_true, "optics": optics, "disp": disp}
    new = _restored(img, noise, lum, nlum, new_lum, k, rep, color, clipped, share)
    return np.maximum(_keep_sky(new, img, sd, sig), 0), rep


def adapt_to_reference(lum, geo, weights, par, targets, amount):
    """The per-capture fit: the sharpening strength with which this stack's finished luminance reaches
    the reference's fine-to-coarse contrast (look.metrics), and the black point with which its belts
    reach the reference's contrast. `amount` (0..1) is how far to go from the reference's own values
    towards the solved ones; the strength stays within ADAPT_RANGE of the reference's.
    Returns (strength, black, report) - the reference's values when the look cannot be measured."""
    rep = {"amount": round(float(amount), 2)}
    key = "fine" if (targets.get("fine") and geo["diameter"] >= look.MIN_DISC_FINE) else "detail"
    before = look.metrics(lum, geo["look"], geo["diameter"])
    if before is None or not targets.get(key) or not targets.get("coarse"):
        rep["skipped"] = "the disc is too small to measure its look"
        return par["strength"], par["black"], rep
    s0 = par["strength"]

    def finished(strength):
        return look.metrics(radial_filter(lum, sharpen_transfer(geo["sigma"], strength, par["cut"], weights)),
                            geo["look"], geo["diameter"])
    solved, _, n = look.solve(lambda x: finished(x)[key], targets[key], s0 / 3.0, s0 * 3.0)
    strength = float(np.clip(s0 * (solved / s0) ** amount, s0 * ADAPT_RANGE[0], s0 * ADAPT_RANGE[1]))
    after = finished(strength)
    black_solved = float(np.clip(1.0 - after["coarse"] / targets["coarse"], 0.0, 0.45))
    black = par["black"] + (black_solved - par["black"]) * amount
    rep.update({"measure": key, "target": round(targets[key], 3), "stack": round(before[key], 3),
                "reached": round(after[key], 3), "strength_solved": round(solved, 2),
                "strength": round(strength, 2), "reference_strength": round(s0, 2),
                "coarse_target": round(targets["coarse"], 4), "coarse": round(after["coarse"], 4),
                "black_solved": round(black_solved, 3), "black": round(black, 3), "evaluations": n})
    return strength, black, rep


def _wb_target(params, pc: dict, planet: str, planet_prof: dict, ref, same_planet: bool):
    """The disc's target colour and where it came from: the planet's true colour in sunlight (its
    published albedos, as the faithful finish), or with white_balance "reference" the hand results'
    (whose blue zones are a tint); given params win."""
    wb_target = faithful.true_colour(planet) or planet_prof.get("wb_target")
    wb_from = "true colour" if faithful.true_colour(planet) else "planet profile"
    if params is not None and params.get("wb_target"):
        return params["wb_target"], "given"
    if pc["white_balance"] == "reference":
        if ref is not None and same_planet and ref.get("wb_target"):
            return ref["wb_target"], "reference"
        return planet_prof.get("wb_target"), "planet profile"
    return wb_target, wb_from


def _look(faithful_style, params, pc, planet, planet_prof, report):
    """The look: a reference's values or the built-in filter, and the disc's target colour."""
    # ---- the look: a reference's values, or the built-in filter
    par = dict(FIT)
    ref, same_planet = (None, False) if params is not None else reference.resolve(pc.get("reference", "auto"), planet)
    if ref is not None:
        par.update(ref["params"])
        report["reference"] = {"name": ref.get("name"), "planet": ref.get("planet"), "for_this_planet": same_planet}
    if params is not None:
        par.update({k: v for k, v in params.items() if k != "wb_target"})
    wb_target, wb_from = _wb_target(params, pc, planet, planet_prof, ref, same_planet)
    if faithful_style:
        ref, same_planet = None, False
        report.pop("reference", None)
        wb_target = faithful.true_colour(planet) or planet_prof.get("wb_target")
        report["style"] = "faithful"
    return par, ref, same_planet, wb_from, wb_target


def align_colours(img, noise, mask, scale) -> dict:
    """Red and blue lined up on green (atmospheric dispersion), in place, and the noise image with them.
    Returns their shifts {"R": [dx, dy], "B": ...} in native px (stack px over `scale`), with "R_from" or
    "B_from" when a shift comes from the disc's outline or centroid; a channel that can't be measured stays."""
    shifts = {}
    for c, name in ((2, "R"), (0, "B")):
        dx, dy, how = rgb_shift(img[..., 1], img[..., c], mask)
        if dx is not None:
            img[..., c] = translate(img[..., c], dx, dy, interp=cv2.INTER_CUBIC)
            if noise is not None:
                noise[..., c] = translate(noise[..., c], dx, dy, interp=cv2.INTER_CUBIC)
            shifts[name] = [round(dx / scale, 2), round(dy / scale, 2)]
            if how != "registered":
                shifts[name + "_from"] = how
    return shifts


def _background_and_dispersion(color, img, mask, noise, pc, report, scale, before=None):
    """The background taken off, and the colour channels aligned (atmospheric dispersion). `before`: the
    shifts taken out of the stacks this one was combined from; it is not aligned again, since what a second
    measurement finds is its own error."""
    # ---- background
    bgm = cv2.dilate(mask, np.ones((9, 9), np.uint8)) == 0
    if bgm.sum() > 100:
        if color:
            for c in range(3):
                img[..., c] -= float(np.median(img[..., c][bgm]))
        else:
            img -= float(np.median(img[bgm]))
    # ---- RGB alignment (atmospheric dispersion)
    if color and pc["rgb_align"]:
        report["rgb_shift_native_px"] = before or align_colours(img, noise, mask, scale)
    return img


def _white_balance(color, img, mask, noise, pc, report, wb_from, wb_target):
    """The white balance, and the luminance and noise after it."""
    # ---- white balance
    core = _core(mask)
    wb = pc["white_balance"]
    if color and wb != "none" and core.any():
        med = np.array([max(float(np.median(img[..., c][core])), 1e-6) for c in range(3)])  # B,G,R
        target = wb_target if wb in ("planet", "reference") else None
        if target:
            r, gg, b = target
            want = np.array([b, gg, r], np.float64) / gg
        else:
            want = np.ones(3)
        gains = (want / (med / med[1])).astype(np.float32)
        img *= gains
        if noise is not None:
            noise *= gains
        report["white_balance"] = wb
        if target:
            report["wb_target"] = [round(float(x), 3) for x in target]
            report["wb_from"] = wb_from
        report["wb_gains_BGR"] = [round(float(x), 3) for x in gains]
    lum = to_lum(img)
    return core, img, lum, noise


def _sharpening_plan(color, core, faithful_style, geo, img, inner, lossy, lum, noise, par, pc, psf, ref, report,
                     same_planet):
    """How much to sharpen: from the reference's look, the disc's size and the noise."""
    # ---- how much to sharpen
    flat_top = _flat_top(img, core, color)
    clipped = flat_top > FLAT_TOP
    if clipped:
        report["overexposed"] = round(flat_top, 3)
    sharpening, faithful_sharpen = _sharpen_modes(pc, inner, faithful_style)
    k = par["noise_k"] * float(pc["denoise"]) ** 2
    nlum = to_lum(noise) if noise is not None else None
    wl = signal_weight(lum, nlum, inner, k) if sharpening else None
    strength, black, cut = par["strength"], par["black"], par["cut"]
    amount = float(np.clip(pc.get("adapt", 0.5), 0.0, 1.0))
    if sharpening and amount > 0 and not clipped and _reference_applies(ref, same_planet):
        strength, black = _fit_to_reference(lum, geo, wl, par, ref, amount, lossy, report)
    chroma_ratio = par["chroma_strength"] / max(par["strength"], 1e-6)
    strength *= float(pc["sharpen_strength"])
    strength, cut = _lossy_sharpening(strength, cut, lossy, ref, same_planet, report)
    if psf:
        strength = _small_disc_sharpening(strength, lum, psf, report)
    if clipped:
        strength = _gentle_for_overexposed(strength, flat_top, report)
    return black, chroma_ratio, clipped, cut, faithful_sharpen, flat_top, k, nlum, sharpening, strength, wl


def _sharpen_modes(pc: dict, inner, faithful_style: bool) -> tuple[bool, bool]:
    """(the usual sharpening, the faithful style's own): sharpening is on with a disc to sharpen, and
    the faithful style sharpens its own way instead."""
    sharpening = pc["sharpen"] != "none" and bool(inner.any())
    return sharpening and not faithful_style, sharpening and faithful_style


def _reference_applies(ref, same_planet: bool) -> bool:
    """A reference look to fit to: one for this planet, with targets."""
    return bool(ref is not None and same_planet and ref.get("targets"))


def _gentle_for_overexposed(strength: float, flat_top: float, report: dict) -> float:
    """A flat-topped disc is overexposed: there is no detail under the flat part, and its edge would be
    sharpened into rings, so it is sharpened gently."""
    report["note"] = f"overexposed ({flat_top:.0%} of the disc at its brightest value): gentle sharpening"
    return strength * 0.35


def _core(mask):
    """The disc without its outermost pixels; the whole of it when that leaves nothing."""
    core = cv2.erode(mask, np.ones((5, 5), np.uint8)) > 0
    return core if core.any() else mask > 0


def _flat_top(img, core, color) -> float:
    """The largest share of the disc's core at its brightest value in any channel; 0 with no core."""
    if not core.any():
        return 0.0
    chans = [img[..., c] for c in range(3)] if color else [img]
    return max(float((ch[core] >= 0.97 * np.percentile(ch[core], 99.9)).mean()) for ch in chans)


def _clip_ring(img, core, mask):
    """Where a colour channel is at its brightest value, so the ratio of the channels isn't the planet's
    colour: on an overexposed disc the channels clip at different radii, which leaves a coloured ring, and
    where all of them are clipped the white balance paints a grey middle its own colour (a cyan spot on
    Mars). A soft weight (0 to 1) over that part, or None where there is none."""
    clip = [img[..., c] >= CLIPPED * np.percentile(img[..., c][core], 99.9) for c in range(3)]
    band = ((clip[0] | clip[1] | clip[2]) & (mask > 0)).astype(np.float32)
    if not band.any():
        return None
    return np.clip(2.0 * cv2.GaussianBlur(band, (0, 0), CLIP_RING_SIGMA), 0, 1)


def _clip_ring_colour(img, ring, core, mask, report):
    """The clipped part given the disc's own colour (its median colour, at each pixel's brightness), so its
    false colour doesn't show."""
    med = np.array([float(np.median(img[..., c][core])) for c in range(3)], np.float32)
    ratio = med / max(float(to_lum(med[None, None, :])[0, 0]), 1e-6)
    target = to_lum(img)[..., None] * ratio
    report["clip_ring"] = {"share_of_disc": round(float((ring > 0.5).sum()) / max(int((mask > 0).sum()), 1), 3)}
    return np.maximum(img + ring[..., None] * (target - img), 0)


def _fit_to_reference(lum, geo, wl, par, ref, amount, lossy, report):
    """Strength and black point fitted to the reference's look, held at the default for a lossy
    source when the reference is not lossy."""
    strength, black, report["fit"] = adapt_to_reference(lum, geo, wl, par, ref["targets"], amount)
    if lossy and strength > par["strength"] and not ref.get("lossy"):
        # a compressed video that falls short of the look is short of detail, not of sharpening:
        # more of it only brings out the compression's own edges
        strength = par["strength"]
        report["fit"]["strength"] = round(strength, 2)
        report["fit"]["held"] = "lossy source: not sharpened more than the reference"
    return strength, black


def _lossy_sharpening(strength, cut, lossy, ref, same_planet, report):
    """Strength and cut for a lossy source: as the reference when it was lossy too, else a quarter."""
    lossy_ref = bool(ref is not None and same_planet and ref.get("lossy"))
    if lossy and lossy_ref:
        report["note"] = "lossy source: sharpened as the reference made from a lossy capture"
    if lossy and not lossy_ref:
        # 8-bit lossy sources (phone/DSLR video, JPG): compression has removed fine detail and left
        # its own edges, which ring when boosted; the hand results from such videos are sharpened
        # about a quarter as much as those from raw captures
        strength *= LOSSY_STRENGTH
        cut = min(cut, 0.6)
        report["note"] = "lossy source: a quarter of the sharpening"
    return strength, cut


def _small_disc_sharpening(strength, lum, psf, report):
    """Gentler sharpening for a disc that is small relative to the seeing blur (little real detail)."""
    m45 = disc_mask(lum, rel=0.45, dilate=0)
    ys45, xs45 = np.nonzero(m45)
    d45 = float(max(np.ptp(xs45), np.ptp(ys45)) + 1) if len(xs45) else 0.0  # extent incl. rings
    ratio = d45 / (2.355 * psf)
    report["disc_to_psf_ratio"] = round(ratio, 2)
    if ratio < 4.0:
        strength *= float(np.clip((ratio - 1.0) / 3.0, 0.15, 1.0))
        report["note"] = "small disc relative to seeing blur: gentle sharpening"
    return strength


def _limit_grain(lum, nlum, geo, strength, cut, k, wl, ref, report, noise_estimated):
    """Grain: no grainier than the reference's pictures (a little more is allowed: detail first).
    Returns (wl, k, cut)."""
    w2, kf, cut, grep_ = limit_grain(lum, nlum, geo, strength, cut, k, ref["targets"], noise_estimated)
    if grep_:
        report["grain"] = grep_
    if w2 is not None:
        wl, k = w2, k * kf
    return wl, k, cut


def _sharpen_colour(img, noise, lum, nlum, new_lum, par, chroma_ratio, strength, cut, sig, sd, inner, k,
                    clipped, report):
    """The colour sharpened on its own (softer), on top of the sharpened brightness."""
    cs = chroma_ratio * strength
    cc = cut * par["chroma_cut"] / max(par["cut"], 1e-6)
    chroma = [img[..., c] - lum for c in range(3)]
    nchroma = [noise[..., c] - nlum for c in range(3)] if noise is not None else [None] * 3
    wc = np.minimum(signal_weight(chroma[0], nchroma[0], inner, 2 * k),
                    signal_weight(chroma[2], nchroma[2], inner, 2 * k))
    tc = sharpen_transfer(sig, cs, cc, wc)
    # at the limb the colour is left as stacked: what differs between the channels there is
    # left-over dispersion and their different sizes, and boosting it paints a coloured rim
    cfade = np.clip((sd - 0.5 * sig) / (1.5 * sig), 0, 1) if sd is not None else 1.0
    if clipped:
        cfade = 0.0
    new = np.dstack([new_lum + ch + cfade * (radial_filter(ch, tc) - ch) for ch in chroma])
    report["sharpen"]["colour_weight"] = [round(float(x), 2) for x in wc[::3]]
    return new


def _sharpen(img, noise, lum, nlum, color, par, chroma_ratio, strength, cut, sig, sd, inner, k, wl, clipped,
             report):
    """The look's sharpening: one radial filter on the brightness, a softer one on the colour."""
    if noise is None:
        report["noise_from"] = "stack"
    tl = sharpen_transfer(sig, strength, cut, wl)
    new_lum = radial_filter(lum, tl)
    peak_f = _F_CENTERS[int(np.argmax(tl(_F_CENTERS)))]
    report["sharpen"] = {"strength": round(strength, 2), "cut": round(cut, 2), "sigma_px": round(sig, 2),
                         "peak_gain": round(float(tl(peak_f)), 1),
                         "peak_period_px": round(float(1.0 / peak_f), 1),
                         "signal_weight": [round(float(x), 2) for x in wl[::3]]}
    if color:
        new = _sharpen_colour(img, noise, lum, nlum, new_lum, par, chroma_ratio, strength, cut, sig, sd, inner,
                              k, clipped, report)
    else:
        new = new_lum
    if sd is not None:
        new = _hold_rim(hold_limb(new, img, sd, sig), img, sd, sig)
    return np.maximum(new, 0)


def _setup_dispersion(color, scale, optics, report):
    """The measured separation of the colours against the setup's ADC and the planet's altitude
    (dispersion.py): the report's "dispersion" record (with a warning when an ADC should have taken it
    out), and the smear for the faithful style to undo (None: the measured one)."""
    if not color:
        return None
    rec, warning, smear = dispersion.assess(report.get("rgb_shift_native_px"), scale, optics)
    if rec is not None:
        if warning:
            rec["warning"] = warning
        report["dispersion"] = rec
    return smear


def _faithful_step(img, noise, lum, geo, color, clipped, flat_top, scale, optics, planet, report, smear=None):
    """The faithful style's own sharpening, with the dispersion the alignment measured (its length from
    the planet's altitude when `smear` gives it)."""
    disp = smear
    sh = report.get("rgb_shift_native_px")
    if disp is None and sh and sh.get("B") and sh.get("R") and not sh.get("B_from") and not sh.get("R_from"):
        # the red-blue offset the alignment took out (stack px): the dispersion's size and direction
        disp = ((sh["B"][0] - sh["R"][0]) * scale, (sh["B"][1] - sh["R"][1]) * scale)
    img, report["faithful"] = _faithful_sharpen(img, noise, lum, geo, color, clipped, scale, optics, planet,
                                                disp)
    report.pop("note", None)
    if clipped:
        report["note"] = f"overexposed ({flat_top:.0%} of the disc at its brightest value): gentle sharpening"
    return img


def _black_point(img, med, black, geo, color, planet_prof, report):
    """Take a share of the disc's middle brightness off everything."""
    black = float(np.clip(black, 0.0, 0.6))
    if planet_prof.get("max_black") is not None and black > float(planet_prof["max_black"]):
        report["black_point_capped"] = round(black, 3)
        black = float(planet_prof["max_black"])
    if black > 0 and med > 0:
        if color:      # per channel, so the disc's colour (its median R:G:B) stays what it was
            meds = np.array([float(np.median(img[..., c][geo["deep"]])) for c in range(3)], np.float32)
            img = np.maximum(img - black * meds, 0) / (1.0 - black)
        else:
            img = np.maximum(img - black * med, 0) / (1.0 - black)
        report["black_point"] = round(black, 3)
    return img


def _stretch(img, mask, geo, black, color, faithful_style, par, pc, planet_prof, report):
    """Stretch: linear, like the hand results, with their raised black point: a share of the disc's
    middle brightness is taken off everything (the limb darkens, belts and zones gain contrast), then
    the middle of the disc is put at the look's brightness, less if the brightest parts would clip."""
    lumf = to_lum(img)
    if mask.any():
        med = float(np.median(lumf[geo["deep"]]))
        img = _black_point(img, med, black, geo, color, planet_prof, report)
        top = float(np.percentile(img[mask > 0].max(axis=-1) if color else img[mask > 0], 99.9))
        if faithful_style:     # no taste: the brightest of the planet just below white
            gain = FAITHFUL_TOP / max(top, 1e-6)
        else:
            gain = min(par["brightness"] / max(med, 1e-6), 0.98 / max(top, 1e-6))
        report["stretch_gain"] = round(gain, 3)
    else:
        gain = 1.0 / max(float(lumf.max()), 1e-6)
    img = np.clip(img * gain, 0, 1)
    if pc["gamma"] and pc["gamma"] != 1.0:
        img = img ** (1.0 / pc["gamma"])
    return img


def _crop_and_scale(img, mask, pc):
    """Crop around the planet, then the final scale."""
    ys, xs = np.nonzero(mask)
    if len(xs):
        cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
        ext_ = max(xs.max() - xs.min(), ys.max() - ys.min()) + 1
        half = int(round(ext_ * pc["pad_factor"] / 2))
        img = _crop_pad(img, cx, cy, half)
    if pc["final_scale"] and pc["final_scale"] != 1.0:
        f = pc["final_scale"]
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_LANCZOS4)
    return np.clip(img, 0, 1).astype(np.float32)


def crop_corner(stack_img, pc) -> tuple[int, int]:
    """Where the finished picture's top left corner lies in the stack (_crop_and_scale's crop)."""
    ys, xs = np.nonzero(disc_mask(to_lum(np.asarray(stack_img, np.float32)) if stack_img.ndim == 3 else np.asarray(stack_img, np.float32),
                                  rel=0.12, dilate=0))
    if not len(xs):
        return 0, 0
    half = int(round((max(xs.max() - xs.min(), ys.max() - ys.min()) + 1) * pc["pad_factor"] / 2))
    return int(round((xs.min() + xs.max()) / 2)) - half, int(round((ys.min() + ys.max()) / 2)) - half


def process(stack_img, noise_img, planet_prof, cfg, scale=1.0, log=print, lossy=False, planet=None,
            params=None, full_frame=False, optics=None, noise_estimated=False):
    """Finish a stack. `planet` (its name) picks the reference; `params` (strength, cut, chroma_strength,
    chroma_cut, black, brightness, wb_target, and blur: disc_blur's when known)
    replaces the reference's values and switches the per-capture fit off (reference.fit_pair uses it); `full_frame` skips the crop; `noise_estimated`: noise_img was estimated from the sky (stacknoise.py), not measured."""
    pc = cfg["post"]
    faithful_style = pc.get("style") == "faithful" and params is None
    img = stack_img.astype(np.float32).copy()
    noise = None if noise_img is None else noise_img.astype(np.float32).copy()
    color = img.ndim == 3
    lum0 = to_lum(img)
    mask = disc_mask(lum0, rel=0.12, dilate=0)
    report = {}
    par, ref, same_planet, wb_from, wb_target = _look(faithful_style, params, pc, planet, planet_prof, report)
    img = _background_and_dispersion(color, img, mask, noise, pc, report, scale,
                                     (optics or {}).get("rgb_shift_before"))
    smear = _setup_dispersion(color, scale, optics, report)
    core, img, lum, noise = _white_balance(color, img, mask, noise, pc, report, wb_from, wb_target)
    # ---- the planet and its limb
    geo = geometry(lum, mask, scale, planet, (optics or {}).get("phase_deg"), (params or {}).get("blur"))
    psf, sig, sd, inner = geo["psf"], geo["sigma"], geo["sd"], geo["inner"]
    _report_geometry(geo, lum, planet, params, report)
    (black, chroma_ratio, clipped, cut, faithful_sharpen, flat_top, k, nlum, sharpening, strength, wl) = _sharpening_plan(
            color, core, faithful_style, geo, img, inner, lossy, lum, noise, par, pc, psf, ref, report,
            same_planet)
    ring = _clip_ring(img, core, mask) if color and clipped else None
    if sharpening and strength > 0 and params is None and _fits_reference(ref, same_planet):
        wl, k, cut = _grain_step(lum, nlum, geo, strength, cut, k, wl, ref, clipped, report,
                                 noise_estimated)
    if sharpening and strength > 0:
        img = _sharpen(img, noise, lum, nlum, color, par, chroma_ratio, strength, cut, sig, sd, inner, k, wl,
                       clipped, report)
    if faithful_sharpen:
        img = _faithful_step(img, noise, lum, geo, color, clipped, flat_top, scale, optics, planet, report, smear)
    if ring is not None:
        img = _clip_ring_colour(img, ring, core, mask, report)
    if faithful_style:
        black = 0.0
    img = _saturate(img, color, pc)
    img = _stretch(img, mask, geo, black, color, faithful_style, par, pc, planet_prof, report)
    if params is None:
        _trust(img, lum, nlum, geo, optics, scale, pc, clipped, lossy, noise_estimated, mask, report)
    if full_frame:
        return img.astype(np.float32), report
    return _crop_and_scale(img, mask, pc), report


def _trust(img, lum, nlum, geo, optics, scale, pc, clipped, lossy, noise_estimated, mask, report) -> None:
    """report["detail"]: the finest reliable scale (trust.py); report["_noise_wins"]: its map, cropped as the
    finished picture is, for the caller to draw and take out. Only measures: the picture stays as it is."""
    why = ("the disc is too small" if geo["sd"] is None or geo["inner"].sum() < 40 else
           "the disc is overexposed" if clipped else
           trust.NO_NOISE if nlum is None or noise_estimated else "")
    if why:
        report["detail"] = trust.unknown(why)
        return
    _, arcsec_px, fc = _cutoff(optics, scale)
    inner, win = faithful.disc_window(geo["sd"], geo["diameter"], geo["sigma"])
    snr, share, _, _ = _disc_curve(lum, nlum, geo["sd"], geo["diameter"], inner, win)
    report["detail"], wins = trust.judge(lum, nlum, (snr, share), geo, to_lum(img) if img.ndim == 3 else img, arcsec_px, fc,
                                         float(pc["final_scale"] or 1.0), lossy)
    if wins is not None:
        report["_noise_wins"] = _crop_and_scale(wins.astype(np.float32), mask, pc) > 0.5


def _report_geometry(geo, lum, planet, params, report):
    """The report's measured blur, where it was measured, the seeing (not in a reference's fit) and the
    disc's size."""
    psf = geo["psf"]
    report["psf_sigma_px"] = round(psf, 2) if psf else None
    report["psf_from"] = geo["blur_from"] if psf else None
    if geo["blur_from"] == "disc" and params is None:
        seeing = seeing_sigma(lum, planet)
        report["seeing_sigma_px"] = None if seeing is None else round(seeing, 2)
    report["disc_px"] = round(geo["diameter"], 1)


def _fits_reference(ref, same_planet):
    """Whether the reference is for this planet and has targets to fit the grain limit to."""
    return ref is not None and same_planet and bool(ref.get("targets"))


def _grain_step(lum, nlum, geo, strength, cut, k, wl, ref, clipped, report, noise_estimated):
    """The grain limit on the sharpening (wl, k, cut), or the values as they were on an overexposed disc:
    it has no fine detail to keep grain off, and on its flat top the limit only lowers the cut-off and
    softens the limb; the per-capture fit is skipped there too."""
    if clipped:
        report["grain"] = {"skipped": "overexposed"}
        return wl, k, cut
    return _limit_grain(lum, nlum, geo, strength, cut, k, wl, ref, report, noise_estimated)


def _saturate(img, color, pc):
    """The style's saturation around each pixel's luminance; the image as it is at 1."""
    if not color or pc["saturation"] == 1.0:
        return img
    y = to_lum(img)[..., None]
    return np.maximum(y + float(pc["saturation"]) * (img - y), 0)


def _crop_pad(img, cx, cy, half):
    h, w = img.shape[:2]
    x0, y0 = int(round(cx)) - half, int(round(cy)) - half
    out = np.zeros((2 * half, 2 * half) + img.shape[2:], img.dtype)
    sx0, sy0 = max(x0, 0), max(y0, 0)
    sx1, sy1 = min(x0 + 2 * half, w), min(y0 + 2 * half, h)
    out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
    return out
