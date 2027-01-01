"""A finish others can teach: references made from hand-processed pictures, for the Sun and Moon tools.

As planetproc's `fit` (planetproc/reference.py): a reference is made from one or more pairs of a stack
(stack_linear.tif from a run, or another unsharpened stack) and the picture someone made of it by hand.
`<tool> fit STACK RESULT` measures a pair: the settings of the tool's own finish that reproduce the
hand-made picture best, found by a bounded search that minimises the difference between the two
pictures' brightness on the disc (Teacher.region), and, where the tool says how, the colour the picture
was given.

Several pairs are averaged (strengths as ratios). A reference holds one set of settings per kind of light
(Teacher.lights; `fit --light` says which a pair is). With finish.reference naming the file, a capture of
that kind of light starts from the reference's settings (with_reference); a setting given explicitly (in
a settings file or --set) still wins.

What differs between the tools is a Teacher: the settings searched and their limits, the tool's finish
in the stack's own frame (no turn, no crop), and where on the disc the pictures are compared.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .. import layout

MAX_SHIFT_PX = 3.0


@dataclass
class Teacher:
    """What one tool's references are made of (see the module text)."""
    tool: str                                  # "solarproc"
    version: str
    body: str                                  # "the Sun": its messages
    lights: tuple                              # the kinds of light a reference holds settings for
    keys: tuple                                # the finish settings searched
    bounds: dict                               # key -> (low, high)
    steps: dict                                # key -> the search's first step
    ratio_keys: tuple                          # averaged over the pairs as ratios (geometric mean)
    grid: tuple                                # ((key, values), (key, values)): the coarse first look
    measure: Callable                          # luminance -> geometry with "fit" (the limb)
    finish_lum: Callable                       # (stack, noise, fc, geo) -> the finished brightness, 0..1,
                                               # in the stack's frame
    region: Callable                           # (geo, shape) -> where the pictures are compared (bool)
    colour_of: Callable | None = None          # (result in the stack's frame, where) -> a finish.colour
    fixed: dict = field(default_factory=dict)  # finish settings held during the fit (the colour, say)


# ------------------------------------------------------------------------------------------- files
def read_picture(path) -> np.ndarray:
    """A picture or stack as float32, 0..1 (16-bit and 8-bit files scaled; a float file as it is)."""
    from . import sources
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


def load(path, keys) -> dict:
    """A reference file, checked: every kind of light in it has each of `keys`."""
    p = Path(path)
    try:
        ref = json.loads(p.read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"reference file {p}: {e.strerror or e}") from None
    except ValueError as e:
        raise ValueError(f"reference file {p} is not valid JSON: {e}") from None
    if not isinstance(ref, dict) or not isinstance(ref.get("lights"), dict):
        raise ValueError(f"reference file {p} has no 'lights' (make one with the fit command)")
    for light, entry in ref["lights"].items():
        missing = [k for k in keys if k not in (entry.get("params") or {})]
        if missing:
            raise ValueError(f"reference file {p}: the {light} settings lack {', '.join(missing)}")
    return ref


def save(ref: dict, path) -> None:
    Path(path).write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")


def _gmean(vals) -> float:
    return float(np.exp(np.mean(np.log(np.maximum(vals, 1e-3)))))


def combine(t: Teacher, pairs: list[dict], name: str) -> dict:
    """One reference from its pairs: for each kind of light, the pairs' settings averaged (strengths as
    ratios, the rest plainly) and the colour most of them were given."""
    lights = {}
    for light in t.lights:
        mine = [p for p in pairs if p["light"] == light]
        if not mine:
            continue
        par = {}
        for k in t.keys:
            vals = [p["params"][k] for p in mine]
            par[k] = round(_gmean(vals) if k in t.ratio_keys else float(np.mean(vals)), 4)
        entry = {"params": par, "pairs": len(mine)}
        colours = [p["colour"] for p in mine if p.get("colour")]
        if colours:
            entry["colour"] = max(set(colours), key=colours.count)
        lights[light] = entry
    return {"name": name, "made_with": f"{t.tool} {t.version}", "lights": lights, "pairs": pairs}


def settings_for(ref: dict, light: str | None, default: str) -> dict | None:
    """The reference's finish settings for a kind of light ({"params", "colour"}), or None."""
    return (ref.get("lights") or {}).get(light or default)


def earlier_pairs(t: Teacher, path, stack, result, light: str) -> tuple[list, str | None]:
    """The pairs already in a reference file (this stack and result's own for this light left out, so a
    re-fit replaces it), and its name."""
    ref = load(path, t.keys)
    me = (Path(stack).name, Path(result).name, light)
    pairs = [p for p in ref.get("pairs", []) if (p.get("stack"), p.get("result"), p.get("light")) != me]
    return pairs, ref.get("name")


# ------------------------------------------------------------------------------------------ one pair
def align_to_stack(stack: np.ndarray, result: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple]:
    """The hand-made picture's brightness in the stack's frame: (luminance, valid mask, offset). It may be a
    crop of the stack's frame and shifted by a fraction of a pixel, but must have the stack's scale and
    orientation (not resized, turned or mirrored)."""
    import cv2

    from ..phaseshift import phase_correlate

    from .imgutil import to_lum
    sl, rl = to_lum(stack), to_lum(result)
    h, w = sl.shape
    rh, rw = rl.shape
    if rh > h or rw > w:
        raise ValueError(f"the result ({rw}x{rh}) is larger than the stack ({w}x{h}): it has been resized; "
                         "a reference needs the result at the stack's own scale")
    x0 = y0 = 0

    def edges(x):
        # the outline and the larger detail (limb, spots, craters): what a finish moves least. Not the tones:
        # a lifted terminator or a flattened limb would pull a match of the brightness itself aside
        x = x / max(float(np.percentile(x, 99.5)), 1e-9)
        return np.abs(cv2.GaussianBlur(x, (0, 0), 1.5) - cv2.GaussianBlur(x, (0, 0), 5.0)).astype(np.float32)
    if (rh, rw) != (h, w):
        # a crop: find where it sits
        res = cv2.matchTemplate(edges(sl), edges(rl), cv2.TM_CCOEFF_NORMED)
        _, score, _, (x0, y0) = cv2.minMaxLoc(res)
        if score < 0.5:
            raise ValueError(f"the result does not match the stack (best match {score:.2f}): is it this stack's, "
                             "at the same scale and orientation (not turned to north)?")
    full = np.zeros((h, w), np.float32)
    full[y0:y0 + rh, x0:x0 + rw] = rl
    valid = np.zeros((h, w), bool)
    valid[y0:y0 + rh, x0:x0 + rw] = True
    # the fraction of a pixel: phase correlation of the two over the result's own box (its edge left out,
    # so the box's border isn't what lines up), each band-passed and windowed
    box = (slice(y0, y0 + rh), slice(x0, x0 + rw))

    def band(x):
        return (cv2.GaussianBlur(x, (0, 0), 2.0) - cv2.GaussianBlur(x, (0, 0), 6.0)).astype(np.float32)
    win = cv2.createHanningWindow((rw, rh), cv2.CV_32F)
    (dx, dy), _ = phase_correlate(band(np.ascontiguousarray(sl[box])) * win, band(rl) * win)
    if abs(dx) > MAX_SHIFT_PX or abs(dy) > MAX_SHIFT_PX:
        raise ValueError(f"the result is shifted by ({dx:.1f}, {dy:.1f}) px against the stack: is it this stack's?")
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    full = cv2.warpAffine(full, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return full, valid, (float(dx + x0), float(dy + y0))


def in_frame(result: np.ndarray, shape: tuple, offset: tuple) -> np.ndarray:
    """The result (colour kept) placed in a frame of `shape` at its whole-pixel offset (for its colour only)."""
    h, w = shape
    out = np.zeros((h, w) + result.shape[2:], np.float32)
    x0, y0 = int(round(offset[0])), int(round(offset[1]))
    rh, rw = result.shape[:2]
    ys, xs = slice(max(0, y0), min(h, y0 + rh)), slice(max(0, x0), min(w, x0 + rw))
    out[ys, xs] = result[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0]
    return out


def difference(ours: np.ndarray, theirs: np.ndarray, where: np.ndarray) -> float:
    """rms difference of two brightness pictures over `where`, after matching their middle brightness, as a
    share of the hand-made picture's own contrast there."""
    k = float(np.median(theirs[where])) / max(float(np.median(ours[where])), 1e-6)
    d = (k * ours - theirs)[where]
    return float(np.sqrt(np.mean(d ** 2)) / max(float(np.std(theirs[where])), 1e-6))


def _step(t: Teacher, q: dict, k: str, sign: int, step: float) -> dict:
    out = dict(q)
    out[k] = float(np.clip(q[k] + sign * step, *t.bounds[k]))
    return out


def pattern_search(t: Teacher, cost, q: dict) -> tuple[dict, float, float, int]:
    """Bounded pattern search from `q`: a coarse grid of the two settings that matter most (t.grid), then
    each setting in turn from the best, steps halved when nothing improves. Returns the best settings,
    their cost, the cost at `q` and the number of trials."""
    step = dict(t.steps)
    start = cost(q)
    trials = [(start, dict(q))]
    (k1, v1), (k2, v2) = t.grid
    for a in v1:
        for b in v2:
            trial = dict(q, **{k1: a, k2: b})
            trials.append((cost(trial), trial))
    best, q = min(trials, key=lambda x: x[0])
    n = len(trials)
    for _ in range(6):
        moved = False
        for k in t.keys:
            for sign in (1, -1):
                trial = _step(t, q, k, sign, step[k])
                if trial[k] == q[k]:
                    continue
                c = cost(trial)
                n += 1
                if c < best - 1e-4:
                    q, best, moved = trial, c, True
                    break
        if not moved:
            step = {k: v / 2 for k, v in step.items()}
    return q, best, start, n


def fit_pair(t: Teacher, stack_path, result_path, fc: dict, light: str, noise_path=None, log=print) -> dict:
    """Measure one pair (see the module text). fc: the finish settings to start from (the defaults). Returns
    the pair's record for combine()."""
    from .imgutil import to_lum
    stack = read_picture(stack_path)
    noise = read_picture(noise_path) if noise_path else None
    result = read_picture(result_path)
    theirs, valid, offset = align_to_stack(stack, result)
    geo = t.measure(to_lum(stack))
    if not geo["fit"].get("ok"):
        raise ValueError(f"no limb found in the stack: a reference needs {t.body}'s disc (or a part of its limb)")
    where = t.region(geo, theirs.shape) & valid
    if where.sum() < 500:
        raise ValueError(f"too little of {t.body}'s disc is in the result")
    base = dict(fc, **t.fixed)

    def cost(q):
        return difference(t.finish_lum(stack, noise, dict(base, **q), geo), theirs, where)
    q0 = {k: float(np.clip(float(fc[k]), *t.bounds[k])) for k in t.keys}
    q, best, start, n = pattern_search(t, cost, q0)
    colour = t.colour_of(in_frame(result, theirs.shape, offset), where) if t.colour_of else None
    # a setting stopped by its limit (other than at none, which is a setting in itself) may want more
    at_limit = [k for k in t.keys if q[k] == t.bounds[k][1] or (q[k] == t.bounds[k][0] and t.bounds[k][0] > 0)]
    log(f"    {Path(result_path).name}: " + ", ".join(f"{k} {q[k]:.2f}" for k in t.keys)
        + (f", {colour}" if colour else "")
        + f"; difference {best:.0%} of the result's contrast (the defaults: {start:.0%}; {n} trials)")
    pair = {"stack": Path(stack_path).name, "result": Path(result_path).name, "light": light,
            "params": {k: round(float(q[k]), 4) for k in t.keys},
            "difference": round(best, 4), "difference_unfitted": round(start, 4), "at_limit": at_limit,
            "disc_px": round(2 * float(geo["fit"]["r"]), 1), "offset_px": [round(offset[0], 2), round(offset[1], 2)]}
    if colour:
        pair["colour"] = colour
    return pair


# ------------------------------------------------------------------------------------- using one
def with_reference(t: Teacher, fc: dict, defaults: dict, light, result: dict) -> dict:
    """The finish settings with finish.reference's for this kind of light where they are still the defaults
    (`defaults`: the tool's finish section): a setting given explicitly wins. Recorded in result["reference"];
    a reference that can't be used is a warning."""
    path = fc.get("reference") or ""
    if not path:
        return fc
    try:
        ref = load(path, t.keys)
    except ValueError as e:
        result["warnings"].append(f"finish.reference not used: {e}")
        return fc
    light = light if light in t.lights else t.lights[0]
    got = settings_for(ref, light, t.lights[0])
    if got is None:
        result["warnings"].append(f"finish.reference ({ref.get('name')}) has no {light} settings: the finish's own "
                                  f"are used (it has {', '.join(ref['lights']) or 'none'})")
        return fc
    out, kept, used = dict(fc), [], {}
    for k, v in [*got["params"].items(), ("colour", got.get("colour"))]:
        if v is None:
            continue
        if fc.get(k) == defaults.get(k):
            out[k] = used[k] = v
        else:
            kept.append(k)
    result["reference"] = {"file": str(path), "name": ref.get("name"), "light": light, "used": used,
                           "kept_as_set": kept}
    return out


# ----------------------------------------------------------------------------------- the command
def run_fit(t: Teacher, args, load_config, reporter, default_name: str) -> int:
    """`<tool> fit STACK RESULT` (its arguments: discargs.add_fit_parser): one pair measured and added to a
    reference file. Returns the exit code."""
    from .discargs import EXIT_ARGS, EXIT_OK
    rep = reporter(t.tool, json_mode=args.json)

    def error(message):
        rep.error(message)
        rep.run_done("error", {})
        return EXIT_ARGS
    try:
        from ..settings import apply_sets
        cfg = load_config(args.config, apply_sets({}, args.sets))
    except (OSError, ValueError) as e:
        return error(f"bad arguments or config: {e}")
    stack, result = Path(args.stack), Path(args.result)
    noise = Path(args.noise) if args.noise else layout.at(layout.result_of(stack), "noise_linear.tif")
    for f in (stack, result) + ((noise,) if args.noise else ()):
        if not f.is_file():
            return error(f"file not found: {f}")
    out = Path(args.out) if args.out else layout.result_of(result) / f"{t.tool}_reference.json"
    pairs, name = [], args.name
    if out.is_file():
        try:
            pairs, old_name = earlier_pairs(t, out, stack, result, args.light)
        except ValueError as e:
            return error(str(e))
        name = name or old_name
    rep.run_start(["fit"], result.parent, out.parent, [])
    rep.stage_start("fit", total=None, text=f"{stack.name} -> {result.name}")
    try:
        pair = fit_pair(t, stack, result, dict(cfg["finish"], reference=""), args.light,
                        noise if noise.is_file() else None, rep.info)
    except ValueError as e:
        return error(str(e))
    pairs.append(pair)
    ref = combine(t, pairs, name or default_name)
    save(ref, out)
    if pair["at_limit"]:
        rep.warning(f"the fit ran into its limit for these settings. The hand-made picture may have been made in "
                    f"a way {t.tool}'s finish cannot follow (strong curves, heavy denoise)", items=pair["at_limit"])
    if pair["difference"] > 0.5:
        rep.warning(f"the best fit still differs from the hand-made picture by {pair['difference']:.0%} of its "
                    "contrast: check that it is this stack's result, at the same scale and orientation")
    got = ref["lights"][args.light]
    rep.info(f"wrote {out} ({len(pairs)} pair{'s' if len(pairs) != 1 else ''}); {args.light}: "
             + ", ".join(f"{k} {v:g}" for k, v in got["params"].items())
             + (f", colour {got['colour']}" if got.get("colour") else ""))
    rep.info(f"use it with: --set finish.reference=\"{out}\"   (or \"reference\" under \"finish\" in a settings file)")
    rep.stage_done({"pairs": len(pairs), "light": args.light, "params": got["params"], "colour": got.get("colour"),
                    "difference": pair["difference"], "difference_unfitted": pair["difference_unfitted"]},
                   {"reference": str(out)})
    rep.run_done("ok", {"reference": str(out)})
    return EXIT_OK
