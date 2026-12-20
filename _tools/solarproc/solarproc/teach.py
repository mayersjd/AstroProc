"""A finish others can teach (#321): references made from hand-processed pictures, one per kind of light.

As planetproc's `fit`: a reference is made from one or more pairs of a stack (stack_linear.tif from a
solarproc run, or another unsharpened stack) and the picture someone made of it by hand.
`solarproc fit STACK RESULT` measures a pair: the settings of solarproc's own finish (finish.py:
sharpening strength and cut-off, limb flattening, contrast, gamma) that reproduce the hand-made picture
best, found by a bounded search that minimises the difference between the two pictures' brightness on
the disc, and the colour the picture was given (grey, the solar tint or the camera's).

Several pairs are averaged (strengths as ratios). A reference holds one set of settings per kind of
light (white light, H-alpha, Ca-K): `fit --light` says which a pair is, and pairs of each kind are
averaged on their own. With finish.reference naming the file, a capture of that kind of light starts
from the reference's settings; a setting given explicitly (in a settings file or --set) still wins.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from astrocore.lucky import sources
from astrocore.lucky.imgutil import to_lum

from . import finish as F

LIGHTS = ("white-light", "h-alpha", "ca-k")
PARAM_KEYS = ("sharpen_strength", "sharpen_cut", "flatten_limb", "contrast", "gamma")
BOUNDS = {"sharpen_strength": (0.0, 3.0), "sharpen_cut": (0.2, 1.2), "flatten_limb": (0.0, 1.0),
          "contrast": (0.0, 4.0), "gamma": (0.6, 3.0)}
STEP = {"sharpen_strength": 0.5, "sharpen_cut": 0.2, "flatten_limb": 0.25, "contrast": 0.6, "gamma": 0.3}
RATIO_KEYS = ("sharpen_strength", "contrast")     # averaged as ratios over the pairs (geometric mean)
INNER = 0.95                                      # the disc out to this share of its radius is compared
MAX_SHIFT_PX = 3.0


# ------------------------------------------------------------------------------------------- files
def read_picture(path) -> np.ndarray:
    """A picture or stack as float32, 0..1 (16-bit and 8-bit files scaled; a float file as it is)."""
    img = sources._imread(str(path))
    if img is None:
        raise ValueError(f"cannot read {path}")
    if img.ndim == 3 and img.shape[2] == 4:
        img = img[..., :3]
    if img.dtype == np.uint16:
        return img.astype(np.float32) / 65535.0
    if img.dtype == np.uint8:
        return img.astype(np.float32) / 255.0
    return img.astype(np.float32)


def load(path) -> dict:
    p = Path(path)
    try:
        ref = json.loads(p.read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"reference file {p}: {e.strerror or e}") from None
    except ValueError as e:
        raise ValueError(f"reference file {p} is not valid JSON: {e}") from None
    if not isinstance(ref, dict) or not isinstance(ref.get("lights"), dict):
        raise ValueError(f"reference file {p} has no 'lights' (make one with: solarproc fit STACK RESULT)")
    for light, entry in ref["lights"].items():
        missing = [k for k in PARAM_KEYS if k not in (entry.get("params") or {})]
        if missing:
            raise ValueError(f"reference file {p}: the {light} settings lack {', '.join(missing)}")
    return ref


def save(ref: dict, path) -> None:
    Path(path).write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")


def _gmean(vals) -> float:
    return float(np.exp(np.mean(np.log(np.maximum(vals, 1e-3)))))


def combine(pairs: list[dict], name: str, version: str) -> dict:
    """One reference from its pairs: for each kind of light, the pairs' settings averaged (strengths as
    ratios, the rest plainly) and the colour most of them were given."""
    lights = {}
    for light in LIGHTS:
        mine = [p for p in pairs if p["light"] == light]
        if not mine:
            continue
        par = {}
        for k in PARAM_KEYS:
            vals = [p["params"][k] for p in mine]
            par[k] = round(_gmean(vals) if k in RATIO_KEYS else float(np.mean(vals)), 4)
        colours = [p["colour"] for p in mine]
        lights[light] = {"params": par, "colour": max(set(colours), key=colours.count), "pairs": len(mine)}
    return {"name": name, "made_with": f"solarproc {version}", "lights": lights, "pairs": pairs}


def settings_for(ref: dict, light: str | None) -> dict | None:
    """The reference's finish settings for a kind of light ({"params", "colour"}), or None."""
    return (ref.get("lights") or {}).get(light or "white-light")


# ------------------------------------------------------------------------------------------ one pair
def align_to_stack(stack: np.ndarray, result: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple]:
    """The hand-made picture in the stack's frame: (luminance, valid mask, offset). It may be a crop of the
    stack's frame and shifted by a fraction of a pixel, but must have the stack's scale and orientation (not
    resized, turned or mirrored)."""
    sl, rl = to_lum(stack), to_lum(result)
    h, w = sl.shape
    rh, rw = rl.shape
    if rh > h or rw > w:
        raise ValueError(f"the result ({rw}x{rh}) is larger than the stack ({w}x{h}): it has been resized; "
                         "a reference needs the result at the stack's own scale")
    x0 = y0 = 0
    if (rh, rw) != (h, w):
        # a crop: find where it sits. The finish changes the fine detail and the tones, not the smoothed outline
        res = cv2.matchTemplate(cv2.GaussianBlur(sl / max(float(sl.max()), 1e-9), (0, 0), 3.0),
                                cv2.GaussianBlur(rl, (0, 0), 3.0), cv2.TM_CCOEFF_NORMED)
        _, score, _, (x0, y0) = cv2.minMaxLoc(res)
        if score < 0.9:
            raise ValueError(f"the result does not match the stack (best match {score:.2f}): is it this stack's, "
                             "at the same scale and orientation (not turned to north)?")
    full = np.zeros((h, w), np.float32)
    full[y0:y0 + rh, x0:x0 + rw] = rl
    valid = np.zeros((h, w), bool)
    valid[y0:y0 + rh, x0:x0 + rw] = True
    a = cv2.GaussianBlur(sl, (0, 0), 2.0) - cv2.GaussianBlur(sl, (0, 0), 6.0)
    b = cv2.GaussianBlur(full, (0, 0), 2.0) - cv2.GaussianBlur(full, (0, 0), 6.0)
    (dx, dy), _ = cv2.phaseCorrelate((a * valid).astype(np.float32), (b * valid).astype(np.float32))
    if abs(dx) > MAX_SHIFT_PX or abs(dy) > MAX_SHIFT_PX:
        raise ValueError(f"the result is shifted by ({dx:.1f}, {dy:.1f}) px against the stack: is it this stack's?")
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    full = cv2.warpAffine(full, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return full, valid, (float(dx + x0), float(dy + y0))


def difference(ours: np.ndarray, theirs: np.ndarray, where: np.ndarray) -> float:
    """rms difference of two brightness pictures over `where`, after matching their middle brightness, as a
    share of the hand-made picture's own contrast there."""
    k = float(np.median(theirs[where])) / max(float(np.median(ours[where])), 1e-6)
    d = (k * ours - theirs)[where]
    return float(np.sqrt(np.mean(d ** 2)) / max(float(np.std(theirs[where])), 1e-6))


def colour_of(result: np.ndarray, where: np.ndarray) -> str:
    """The colour the hand-made picture was given: 'neutral' (grey), 'solar' (warm: red over green over
    blue, as finish.py's tint) or 'as-shot' (anything else)."""
    if result.ndim != 3:
        return "neutral"
    b, g, r = (float(np.median(result[..., c][where])) for c in range(3))
    if max(abs(r - g), abs(g - b)) < 0.03 * max(g, 1e-6):
        return "neutral"
    if r > g > b and b < 0.8 * r:
        return "solar"
    return "as-shot"


def _step(q: dict, k: str, sign: int, step: float) -> dict:
    t = dict(q)
    t[k] = float(np.clip(q[k] + sign * step, *BOUNDS[k]))
    return t


def pattern_search(cost, q: dict, keys=PARAM_KEYS) -> tuple[dict, float, float, int]:
    """Bounded pattern search from `q`: a coarse sharpening x contrast grid (the two that matter most), then
    each setting in turn from the best, steps halved when nothing improves. Returns the best settings,
    their cost, the cost at `q` and the number of trials."""
    step = dict(STEP)
    start = cost(q)
    trials = [(start, dict(q))]
    for s in (0.0, 1.0, 2.0):
        for c in (0.0, 1.0, 2.5):
            t = dict(q, sharpen_strength=s, contrast=c)
            trials.append((cost(t), t))
    best, q = min(trials, key=lambda x: x[0])
    n = len(trials)
    for _ in range(6):
        moved = False
        for k in keys:
            for sign in (1, -1):
                t = _step(q, k, sign, step[k])
                if t[k] == q[k]:
                    continue
                c = cost(t)
                n += 1
                if c < best - 1e-4:
                    q, best, moved = t, c, True
                    break
        if not moved:
            step = {k: v / 2 for k, v in step.items()}
    return q, best, start, n


def fit_pair(stack_path, result_path, fc: dict, light: str = "white-light", noise_path=None,
             log=print) -> dict:
    """Measure one pair (see the module text). fc: the finish settings to start from (the defaults). Returns
    the pair's record for combine()."""
    stack = read_picture(stack_path)
    noise = read_picture(noise_path) if noise_path else None
    result = read_picture(result_path)
    theirs, valid, offset = align_to_stack(stack, result)
    lum = to_lum(stack)
    geo = F.measure(lum)
    fit = geo["fit"]
    if not fit.get("ok"):
        raise ValueError("no limb found in the stack: a reference needs the Sun's disc (or a part of its limb)")
    h, w = lum.shape
    rho = np.hypot(np.arange(w, dtype=np.float32)[None, :] - fit["cx"],
                   np.arange(h, dtype=np.float32)[:, None] - fit["cy"]) / fit["r"]
    where = (rho < INNER) & valid
    if where.sum() < 500:
        raise ValueError("too little of the Sun's disc is in the result")
    base = dict(fc, colour="neutral")

    def ours(q):
        f2 = dict(base, **q)
        sharp, _ = F.sharpen(stack, noise, f2, geo)
        y, _ = F.tone(sharp, f2, geo)
        return to_lum(y)

    def cost(q):
        return difference(ours(q), theirs, where)
    q0 = {k: float(np.clip(float(fc[k]), *BOUNDS[k])) for k in PARAM_KEYS}
    q, best, start, n = pattern_search(cost, q0)
    colour = colour_of(_in_frame(result, valid, offset), where)
    # a setting stopped by its limit (other than at none, which is a setting in itself) may want more
    at_limit = [k for k in PARAM_KEYS if q[k] == BOUNDS[k][1] or (q[k] == BOUNDS[k][0] and BOUNDS[k][0] > 0)]
    log(f"    {Path(result_path).name}: sharpening {q['sharpen_strength']:.2f} (cut {q['sharpen_cut']:.2f}), "
        f"contrast {q['contrast']:.2f}, limb flattened {q['flatten_limb']:.2f}, gamma {q['gamma']:.2f}, "
        f"{colour}; difference {best:.0%} of the result's contrast (the defaults: {start:.0%}; {n} trials)")
    return {"stack": Path(stack_path).name, "result": Path(result_path).name, "light": light,
            "params": {k: round(float(q[k]), 4) for k in PARAM_KEYS}, "colour": colour,
            "difference": round(best, 4), "difference_unfitted": round(start, 4), "at_limit": at_limit,
            "disc_px": round(2 * float(fit["r"]), 1), "offset_px": [round(offset[0], 2), round(offset[1], 2)]}


def _in_frame(result: np.ndarray, valid: np.ndarray, offset: tuple) -> np.ndarray:
    """The result (colour kept) placed in the stack's frame at its whole-pixel offset (for its colour only)."""
    h, w = valid.shape
    out = np.zeros((h, w) + result.shape[2:], np.float32)
    x0, y0 = int(round(offset[0])), int(round(offset[1]))
    rh, rw = result.shape[:2]
    ys, xs = slice(max(0, y0), min(h, y0 + rh)), slice(max(0, x0), min(w, x0 + rw))
    out[ys, xs] = result[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0]
    return out


def earlier_pairs(path, stack, result, light: str = "white-light") -> tuple[list, str | None]:
    """The pairs already in a reference file (this stack and result's own for this light left out, so a
    re-fit replaces it), and its name."""
    ref = load(path)
    me = (Path(stack).name, Path(result).name, light)
    pairs = [p for p in ref.get("pairs", []) if (p.get("stack"), p.get("result"), p.get("light")) != me]
    return pairs, ref.get("name")
