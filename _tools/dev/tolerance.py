"""Is the difference between two results small enough? The rules behind `compare_runs.py --tolerance` (#1289).

An exact comparison can't judge a second way of doing the same arithmetic (a graphics card's sums differ from
the processor's in the last digits). This one asks whether the difference matters, and it is measured against
the picture's own noise, block by block (a stretch gives the dark parts more of it than the bright ones), so
one limit fits a faint stack and a bright one.

A picture is within the tolerance when all of these hold, in every colour:

  size        no more than SHARE of its pixels differ by more than the limit (0.1 = a tenth of the noise);
  groups      those pixels are scattered: no GROUP of them touch, as they would along an edge or in a patch;
  smooth      averaged over blocks of BLOCK pixels, it differs by less than half the limit (a gradient, a stain);
  place       it hasn't moved by more than SHIFT pixels;
  brightness  it isn't brighter or fainter by more than GAIN, colour by colour (a colour change is just that).

The last four are what a limit on size alone would hide. Whole-number pictures may also differ by one step of
their scale (rounding), and JPEGs by JPEG_STEPS, since the compression spreads a rounding step over its blocks:
a JPEG shows coarse changes only, and the TIFF or FITS beside it is the better judge.

Numbers in reports: a decimal may differ by NUMBER of its value, or by one step of its last written digit
(it was rounded the other way), when that is a hundredth or finer, or under 1 % of the value. Whole numbers, words and yes/no must be the same.
"""
from __future__ import annotations

import math
import re
from decimal import Decimal

LIMIT = 0.1             # of the picture's own noise
SHARE = 1e-4            # of the pixels may differ by more: a rejected frame more or less at a pixel here and there
GROUP = 9               # touching pixels over the limit: an edge or a patch, not scattered ones
BLOCK = 16              # px
SHIFT = 0.01            # px
GAIN = 0.0005           # 0.05 %
JPEG_STEPS = 8          # of 255
ROUNDING = 0.1          # of a step: how far roundings the other way may move a block of a whole-number picture ...
JPEG_ROUNDING = 2.0     # ... and of a JPEG, whose colours are kept in blocks this size
NUMBER = 0.001          # 0.1 %
_NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.]*\w)")


# ----------------------------------------------------------------------------------- numbers
def _step(x: float) -> float:
    """One step of the last digit a number is written with: 0.01 for 3.25."""
    e = Decimal(repr(x)).as_tuple().exponent
    return 10.0 ** e if isinstance(e, int) else 0.0


def close(a: float, b: float) -> bool:
    """Do two decimals agree within NUMBER of their value, or one step of their last written digit?"""
    if a == b or (math.isnan(a) and math.isnan(b)):
        return True
    if not (math.isfinite(a) and math.isfinite(b)):
        return False
    size, step = max(abs(a), abs(b)), min(_step(a), _step(b))
    if step > max(0.01, 0.01 * size) * 1.0001:          # 2.0 / 2.1 is a change, not a rounding
        step = 0.0
    return abs(a - b) <= max(NUMBER * size, step * 1.0001)


def same_value(a, b) -> bool:
    """Two JSON values (or table cells) within the tolerance: decimals by `close`, all else equal."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b if isinstance(a, int) and isinstance(b, int) else close(float(a), float(b))
    if isinstance(a, str) and isinstance(b, str):
        return same_text(a, b)
    return a == b


def same_text(a: str, b: str) -> bool:
    """Two texts with the same words, whose decimals agree within the tolerance (whole numbers: equal)."""
    if a == b:
        return True
    if _NUM.sub("#", a) != _NUM.sub("#", b):
        return False
    for x, y in zip(_NUM.findall(a), _NUM.findall(b), strict=True):
        if x != y and (("." not in x and "." not in y) or not close(float(x), float(y))):
            return False
    return True


# ----------------------------------------------------------------------------------- pictures
def noise_map(x):
    """A picture's pixel noise in each block of BLOCK pixels, one value a pixel (one colour). From the differences
    between neighbours that differ at all: where a picture is cut off at black, most are 0 and say nothing."""
    import numpy as np
    h, w = x.shape
    d = np.abs(np.diff(x.astype(np.float64), axis=1, append=np.nan))
    d[~np.isfinite(d) | (d == 0)] = np.nan
    ny, nx = -(-h // BLOCK), -(-w // BLOCK)
    full = np.full((ny * BLOCK, nx * BLOCK), np.nan)
    full[:h, :w] = d
    cells = full.reshape(ny, BLOCK, nx, BLOCK).swapaxes(1, 2).reshape(ny, nx, -1)
    n = np.isfinite(cells).sum(axis=2)
    cells[n < 10] = np.nan
    some = n >= 10
    out = np.full((ny, nx), np.nan)
    if some.any():
        out[some] = 1.4826 * np.nanmedian(cells[some], axis=1) / math.sqrt(2)
        out[~some] = np.median(out[some])       # a block with nothing in it: the picture's usual noise
    return np.nan_to_num(np.repeat(np.repeat(out, BLOCK, axis=0), BLOCK, axis=1)[:h, :w])


def noise_of(x) -> float:
    """A picture's usual pixel noise: the middle one of its blocks' (one colour)."""
    import numpy as np
    return float(np.median(noise_map(x)))


def _planes(x):
    """An array's 2-D planes, one a colour (or one a frame); None for arrays that aren't pictures."""
    if x.ndim == 2:
        return [x]
    if x.ndim == 3 and x.shape[2] <= 4:
        return [x[..., c] for c in range(x.shape[2])]
    if x.ndim == 3 and x.shape[0] <= 64:
        return list(x)
    return None


def _largest_group(mask) -> int:
    """How many pixels the largest group of touching ones has."""
    import numpy as np
    from scipy import ndimage
    if not mask.any():
        return 0
    lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
    return int(np.bincount(lab.ravel())[1:].max()) if n else 0


def _block_means(d, ok):
    """Mean of d in blocks of BLOCK pixels, where at least half of a block is valid."""
    import numpy as np
    h, w = (s // BLOCK * BLOCK for s in d.shape)
    if not h or not w:
        return np.zeros(0)
    shape = (h // BLOCK, BLOCK, w // BLOCK, BLOCK)
    n = ok[:h, :w].reshape(shape).sum(axis=(1, 3))
    s = np.where(ok, d, 0.0)[:h, :w].reshape(shape).sum(axis=(1, 3))
    return s[n >= BLOCK * BLOCK / 2] / n[n >= BLOCK * BLOCK / 2]


def _moved(x, d, ok) -> tuple[float, float]:
    """(shift in px, relative change in brightness) that best explain the difference d of a picture x: a
    least-squares fit of d to x's slopes and to x itself."""
    import numpy as np
    gy, gx = np.gradient(np.where(ok, x, 0.0))
    inner = ok.copy()                   # a slope beside a gap or the edge isn't the picture's
    inner[1:] &= ok[:-1]
    inner[:-1] &= ok[1:]
    inner[:, 1:] &= ok[:, :-1]
    inner[:, :-1] &= ok[:, 1:]
    inner[[0, -1]] = False
    inner[:, [0, -1]] = False
    if inner.sum() < 100:
        return 0.0, 0.0
    v = x[inner]
    cols = [gx[inner], gy[inner], v - v.mean(), np.ones(v.size)]
    m = np.array([[float(np.dot(p, q)) for q in cols] for p in cols])
    r = np.array([float(np.dot(p, d[inner])) for p in cols])
    scale = np.sqrt(np.maximum(np.diag(m), 1e-300))
    if (scale[:3] < 1e-9 * scale[3] * (float(np.abs(v).max()) or 1.0)).all():
        return 0.0, 0.0                 # a flat picture: nothing to move
    c = np.linalg.lstsq(m / np.outer(scale, scale), r / scale, rcond=1e-10)[0] / scale
    return float(math.hypot(c[0], c[1])), float(abs(c[2]))


def _plane(a, b, limit: float, steps: float, rounding: float) -> dict:
    """One colour's difference, in units of its noise, with the first reason it isn't within the tolerance."""
    import numpy as np
    x, y = a.astype(np.float64), b.astype(np.float64)
    ok = np.isfinite(x) & np.isfinite(y)
    if not np.array_equal(np.isfinite(x), np.isfinite(y)):
        return {"why": f"{int((np.isfinite(x) != np.isfinite(y)).sum())} pixels are empty in one of them only"}
    if not ok.any():
        return {"largest": 0.0, "typical": 0.0, "share": 0.0, "why": ""}
    d = np.where(ok, y - x, 0.0)
    top = float(np.abs(x[ok]).max())
    # a picture without noise (a mask, a map) is judged by a millionth of its range; whole numbers by one step
    unit = np.maximum(noise_map(np.where(ok, x, np.nan)), max(1e-6 * top, 1.0 if steps else 0.0) or 1.0)
    size = np.maximum(np.abs(d) - steps, 0.0) / unit
    over = size > limit
    out = {"largest": float(size.max()), "typical": float(np.sqrt(np.mean(size[ok] ** 2))),
           "share": float(over.sum() / ok.sum())}
    # a block's mean difference, less what rounding alone can do to it, against its noise
    mean, level = np.abs(_block_means(d, ok)), _block_means(unit, ok)
    smooth = float((np.maximum(mean - rounding, 0.0) / level).max()) if mean.size else 0.0
    group = _largest_group(over)
    # a shift or a change in brightness, unless the difference is all rounding
    shift, gain = _moved(x, d, ok) if out["largest"] > 1e-3 else (0.0, 0.0)
    out["why"] = (f"it moved by {shift:.3f} px" if shift > SHIFT else
                  f"its brightness changed by {100 * gain:.2f} %" if gain > GAIN else
                  f"{100 * out['share']:.3g} % of the pixels are over the limit" if out["share"] > SHARE else
                  f"{group} touching pixels are over the limit" if group >= GROUP else
                  f"a smooth difference of {smooth:.3g} x the noise" if smooth > limit / 2 else "")
    return out


def pictures(a: dict, b: dict, limit: float = LIMIT, jpeg: bool = False) -> tuple[bool, str]:
    """(within the tolerance, the difference in words) for two pictures' arrays, as `compare_runs` reads them.
    The words are "" when they are equal."""
    import numpy as np
    if a.keys() != b.keys():
        return False, f"different arrays ({sorted(a)} / {sorted(b)})"
    worst = {"largest": 0.0, "typical": 0.0, "share": 0.0}
    equal = True
    for k in a:
        x, y = a[k], b[k]
        name = k or "image"
        if x.shape != y.shape or x.dtype != y.dtype:
            return False, f"{name}: shape/type {x.shape} {x.dtype} / {y.shape} {y.dtype}"
        if np.array_equal(x, y, equal_nan=x.dtype.kind == "f"):
            continue
        equal = False
        planes = _planes(x) if x.dtype.kind in "fiu" else None
        if planes is None:              # a list of numbers, a mask of yes and no, words
            if x.dtype.kind == "f" and np.allclose(x, y, rtol=NUMBER, atol=0, equal_nan=True):
                continue
            return False, f"{name}: {int((x != y).sum())} of {x.size} values differ"
        steps, rounding = (0, 0.0) if x.dtype.kind == "f" else (JPEG_STEPS, JPEG_ROUNDING) if jpeg else (1, ROUNDING)
        for i, (p, q) in enumerate(zip(planes, _planes(y), strict=True)):
            r = _plane(p, q, limit, steps, rounding)
            if r["why"]:
                more = (f" (largest {r['largest']:.3g}, typical {r['typical']:.3g} x the noise)" if "largest" in r else "")
                return False, f"{name}{f', colour {i + 1}' if len(planes) > 1 else ''}: {r['why']}{more}"
            worst = {n: max(worst[n], r[n]) for n in worst}
    if equal:
        return True, ""
    return True, (f"largest {worst['largest']:.3g}, typical {worst['typical']:.3g} x the noise, "
                  f"{100 * worst['share']:.3g} % of the pixels over the limit")
