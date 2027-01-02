"""Stage 5: the finished pictures, fully automatic.

From the two stacks (same reference coordinates):

1. Crop to the largest rectangle around the comet where both stacks have data
   from at least finish.crop_min_depth of the frames.
2. Sky gradient removed from each: a polynomial fitted together with the coma, away from
   where a tail can be (skymodel.py); without north or Horizons' directions, deepskyproc's
   iterative polynomial through the darkest cells. The bright coma is kept out of both.
3. Colour: the camera's colour matrix (from a raw frame), then the median star
   in the star stack made white (also removes a filter's tint); the same gains
   go to the comet.
4. Layers:
   - comet: the comet stack with the stars it still holds removed (the holes
     where stars were left out of every frame, and any faint leftovers away
     from the coma, are filled from their surroundings), then noise-reduced.
   - stars: the star stack minus a starless copy of itself (stars inpainted),
     inside the star mask: the stars alone, on black.
5. Pictures (16-bit TIFF and JPEG):
   - composite: comet + stars (finish.stars sets the star layer's brightness)
   - comet: the comet alone, stars removed
   - hdr: composite with the bright inner coma compressed
   - structure_ls / structure_rho / structure_radial: the coma and tail's
     structure. Larson-Sekanina (the image minus copies rotated by +-angle about
     the nucleus: jets, shells, tail rays stand out), 1/rho (the image times
     the distance from the nucleus: a steady coma becomes flat), radial
     (divided by the average brightness at each distance from the nucleus).
   - composite_chart: the composite with north/east, the comet's motion and the
     direction of the Sun (from JPL Horizons, when it answered).
6. Animation (animation.gif/.mp4): the star-aligned runs of frames from the
   stack stage, all stretched the same way, so the comet moves across the stars.

Linear, cropped layers are kept as 32-bit float TIFFs for your own processing.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time
from pathlib import Path

import numpy as np

from astrocore import dither
from astrocore import layout
from astrocore import finish as _dfin
from astrocore import frames as _frames
from astrocore import keep as _keep
from astrocore import stars as _stars
from astrocore.again import WHOLE
from astrocore.events import clean, write_json
from astrocore import xmp as _xmp
from astrocore.render import load_npz, read_float, write_float, write_jpeg, write_tiff16
from astrocore.starlayers import fill as inpaint

from . import skymodel as _skymodel


# --------------------------------------------------------------------------- geometry helpers

def crop_around(good: np.ndarray, x: float, y: float, keep_r: float) -> tuple[slice, slice]:
    """Largest rectangle of good pixels that contains the circle (x, y, keep_r), if there is one;
    otherwise the largest rectangle containing the point."""
    h, w = good.shape
    f = max(1, w // 300)
    small = _frames.block_mean(good.astype(np.float32), f) > 0.999
    sh, swd = small.shape
    cx, cy = int(np.clip(x / f, 0, swd - 1)), int(np.clip(y / f, 0, sh - 1))
    if not small[cy, cx]:
        return slice(None), slice(None)
    left, right = _runs_through(small, cx)
    best = _best_box(left, right, cx, cy, keep_r / f)
    if best is None:
        return slice(None), slice(None)
    top, bot, lo, hi = best
    return slice(top * f, (bot + 1) * f), slice(lo * f, (hi + 1) * f)


def _runs_through(small: np.ndarray, cx: int) -> tuple[np.ndarray, np.ndarray]:
    """For each row, the first and last column of its run of good cells through column cx (left -1
    where cx itself is not good)."""
    sh, swd = small.shape
    left = np.zeros_like(small, dtype=np.int32)
    right = np.zeros_like(small, dtype=np.int32)
    for r in range(sh):
        row = small[r]
        if not row[cx]:
            left[r] = -1
            continue
        a = cx
        while a > 0 and row[a - 1]:
            a -= 1
        b = cx
        while b < swd - 1 and row[b + 1]:
            b += 1
        left[r], right[r] = a, b
    return left, right


def _best_box(left: np.ndarray, right: np.ndarray, cx: int, cy: int, kr: float) -> tuple[int, int, int, int] | None:
    """(top, bottom, left, right) of the largest box of good cells around (cx, cy), one holding the
    circle of radius kr first; None if there is none."""
    sh = left.shape[0]
    best = None
    for top in range(cy, -1, -1):
        if left[top, 0] < 0:
            break
        lo, hi = left[top, 0], right[top, 0]
        for bot in range(cy, sh):
            if left[bot, 0] < 0:
                break
            lo2 = max(lo, int(left[top:bot + 1, 0].max()))
            hi2 = min(hi, int(right[top:bot + 1, 0].min()))
            if hi2 < lo2:
                break
            ok_circle = (cy - top >= kr and bot - cy >= kr and cx - lo2 >= kr and hi2 - cx >= kr)
            area = (bot - top + 1) * (hi2 - lo2 + 1)
            key = (ok_circle, area)
            if best is None or key > best[0]:
                best = (key, top, bot, lo2, hi2)
    return None if best is None else best[1:]


def compact_sources(img: np.ndarray, valid: np.ndarray, keep_out: np.ndarray | None, k: float = 4.0,
                    max_area: int = 3000) -> np.ndarray:
    """Small bright things (stars, their leftovers) in a linear RGB image: a mask, grown a little."""
    from scipy import ndimage
    lum = np.nan_to_num(img).mean(axis=2)
    bg = ndimage.median_filter(_frames.block_mean(lum, 4), size=9)
    bg = np.repeat(np.repeat(bg, 4, axis=0), 4, axis=1)
    full = np.zeros_like(lum)
    full[:bg.shape[0], :bg.shape[1]] = bg[:lum.shape[0], :lum.shape[1]]
    res = np.where(valid, lum - full, 0.0)
    noise = _stars.robust_noise(np.where(valid, res, np.nan)) or 1e-9
    sm = ndimage.gaussian_filter(ndimage.median_filter(res, size=3), 1.0)
    det = sm > k * noise * 0.282 * 1.2
    lab, n = ndimage.label(det, structure=np.ones((3, 3)))
    if n == 0:
        return np.zeros(lum.shape, bool)
    idx = np.arange(1, n + 1)
    area = ndimage.sum(det, lab, idx)
    keep = (area >= 3) & (area <= max_area)
    if keep_out is not None:
        keep &= ndimage.maximum(keep_out.astype(np.float32), lab, idx) == 0
    m = np.isin(lab, idx[keep])
    return ndimage.binary_dilation(m, iterations=3)


def _rotate_about(img: np.ndarray, x: float, y: float, deg: float, shift: float = 0.0) -> np.ndarray:
    import cv2
    m = cv2.getRotationMatrix2D((float(x), float(y)), deg, 1.0)
    out = cv2.warpAffine(img.astype(np.float32), m, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE)
    if shift:
        # radial shift: scale about the nucleus by (r + shift) / r is not uniform; approximate with
        # a resample along the radius
        h, w = img.shape
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.hypot(xx - x, yy - y) + 1e-6
        f = (r - shift) / r
        out = cv2.remap(out, (x + (xx - x) * f).astype(np.float32), (y + (yy - y) * f).astype(np.float32),
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def structure_images(lum: np.ndarray, x: float, y: float, r_coma: float, noise: float, fs: dict,
                     valid: np.ndarray) -> dict[str, np.ndarray]:
    """Coma/tail structure enhancements of a linear, background-free brightness image; 0..1 each."""
    from scipy import ndimage
    h, w = lum.shape
    # the distance from the nucleus, from a row and a column (a full grid of each would be a
    # frame's worth of 64-bit numbers on a large sensor, #328)
    rho = np.hypot(np.arange(w)[None, :] - x, np.arange(h)[:, None] - y).astype(np.float32)
    L = ndimage.gaussian_filter(np.nan_to_num(lum), 0.8).astype(np.float32)
    out = {}
    region = valid & (rho <= max(3 * r_coma, 60))

    def grey_signed(d: np.ndarray) -> np.ndarray:
        s = float(np.percentile(np.abs(d[region]), 99.0)) or 1e-9
        return np.clip(0.5 + 0.5 * np.arcsinh(3 * d / s) / np.arcsinh(3), 0, 1)
    if "ls" in fs["structure"]:
        a = fs["ls_angle_deg"]
        d = 2 * L - _rotate_about(L, x, y, a, fs["ls_shift_px"]) - _rotate_about(L, x, y, -a, fs["ls_shift_px"])
        out["structure_ls"] = grey_signed(d).astype(np.float32, copy=False)
        del d
    if "rho" in fs["structure"]:
        z = np.clip(L, 0, None) * rho
        z = ndimage.gaussian_filter(z, 1.0)
        lo = float(np.percentile(z[region], 1))
        hi = float(np.percentile(z[region], 99.7)) or 1.0
        y0 = np.clip((z - lo) / max(hi - lo, 1e-12), 0, 1)
        out["structure_rho"] = (np.arcsinh(4 * y0) / np.arcsinh(4)).astype(np.float32, copy=False)
        del z, y0
    if "radial" in fs["structure"]:
        ri = rho.astype(np.int32)
        nmax = int(ri[region].max()) + 1 if region.any() else 1
        # median per ring (stars and jets don't pull it), smoothed along the radius
        prof = np.zeros(nmax, np.float32)
        order = np.argsort(ri[region], kind="stable")
        rs, vs = ri[region][order], L[region][order]
        st = np.searchsorted(rs, np.arange(nmax))
        en = np.searchsorted(rs, np.arange(nmax), side="right")
        for k in range(nmax):
            prof[k] = float(np.median(vs[st[k]:en[k]])) if en[k] > st[k] else np.nan
        prof = np.nan_to_num(ndimage.uniform_filter1d(np.nan_to_num(prof), 3))
        base = prof[np.clip(ri, 0, nmax - 1)]
        d = (L - base) / (np.abs(base) + 3 * noise)
        out["structure_radial"] = grey_signed(d).astype(np.float32, copy=False)
    for k in out:
        out[k][~valid] = 0
    return out


# --------------------------------------------------------------------------- chart

def draw_chart(img01: np.ndarray, sky: dict, title: str, lines: list[str], objects: list[dict] = ()) -> np.ndarray:
    """North/east, motion and Sun arrows in a corner, a caption, and the known objects (fieldobjects.in_field)."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.fromarray(dither.to_uint8(img01))
    d = ImageDraw.Draw(im)
    W, H = im.size
    fsz = max(12, W // 90)
    try:
        font = ImageFont.load_default(size=fsz)
        big = ImageFont.load_default(size=int(fsz * 1.4))
    except TypeError:
        font = big = ImageFont.load_default()
    if objects:
        from astrocore.chart import draw_objects
        draw_objects(d, objects, W, H, fsz, font)
    L = max(40, W // 14)
    cx, cy = W - L - 3 * fsz, H - L - 3 * fsz

    def arrow(angle_deg, length, colour, label):
        a = math.radians(angle_deg)
        ex, ey = cx + length * math.cos(a), cy - length * math.sin(a)
        d.line([(cx, cy), (ex, ey)], fill=colour, width=max(2, W // 900))
        for s in (-1, 1):
            b = a + math.pi + s * 0.45
            d.line([(ex, ey), (ex + 0.18 * length * math.cos(b), ey - 0.18 * length * math.sin(b))], fill=colour,
                   width=max(2, W // 900))
        d.text((cx + (length + fsz) * math.cos(a) - fsz / 2, cy - (length + fsz) * math.sin(a) - fsz / 2), label,
               fill=colour, font=font)
    if sky.get("north_deg") is not None:
        arrow(sky["north_deg"], L, (255, 255, 255), "N")
        arrow(sky["east_deg"], 0.7 * L, (200, 200, 200), "E")
        if sky.get("sun_deg") is not None:
            arrow(sky["sun_deg"], 0.8 * L, (255, 210, 80), "Sun")
        arrow(math.degrees(math.atan2(-sky["_vy"], sky["_vx"])) if "_vx" in sky else sky.get("motion_img_deg", 0),
              0.8 * L, (120, 200, 255), "motion")
    y = 2 * fsz
    d.text((2 * fsz, y), title, fill=(255, 255, 255), font=big)
    y += int(fsz * 2.2)
    for t in lines:
        d.text((2 * fsz, y), t, fill=(220, 220, 220), font=font)
        y += int(fsz * 1.5)
    return np.asarray(im).astype(np.float32) / 255.0


# --------------------------------------------------------------------------- animation

def _cropped_frames(info: dict, data, crop: tuple[slice, slice]) -> tuple[list, list]:
    """Each animation frame and its weight map, cut to the finished picture's crop (in the frames'
    own scale)."""
    s = info["scale"]
    ry, rx = crop
    sl = (slice(int((ry.start or 0) * s), int(ry.stop * s) if ry.stop else None),
          slice(int((rx.start or 0) * s), int(rx.stop * s) if rx.stop else None))
    frames, wts = [], []
    for fi in info["frames"]:
        b = fi["bin"]
        frames.append(data[f"f{b:03d}"].astype(np.float32)[sl])
        wts.append(data[f"w{b:03d}"].astype(np.float32)[sl])
    return frames, wts


def _balanced_frame(img: np.ndarray, common: np.ndarray, colour: dict, gains: np.ndarray) -> np.ndarray:
    """One frame with each colour's sky level (its median where every frame has data) taken away,
    the camera's colour matrix applied when there is one, and the star colour balance."""
    x = img.copy()
    for c in range(3):
        x[..., c] -= float(np.median(x[..., c][common]))
    if colour.get("matrix") is not None:
        x = _dfin.apply_matrix(x, colour["daylight_wb"], colour["matrix"])
    return x * gains


def make_animation(adir: Path, crop: tuple[slice, slice], colour: dict, gains: np.ndarray, fs: dict,
                   out_dir: Path, label_time, rep) -> list[str]:
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    info = json.loads((adir / "frames.json").read_text(encoding="utf-8"))
    data = load_npz(adir / "frames.npz")
    frames, wts = _cropped_frames(info, data, crop)
    if not frames:
        return []
    common = np.min(np.stack(wts), axis=0) > 0.5
    if common.mean() < 0.2:
        common = np.ones_like(common)
    out = []
    proc = [_balanced_frame(img, common, colour, gains) for img in frames]
    med = np.median(np.stack(proc), axis=0)
    lum = med.mean(axis=2)
    v = lum[common]
    m0 = float(np.median(v))
    mad = 1.4826 * float(np.median(np.abs(v - m0)))
    black = m0 - fs["shadows_mad"] * mad
    white = float(np.percentile(np.stack([p.mean(axis=2)[common] for p in proc]), 99.99))
    x0 = (m0 - black) / max(white - black, 1e-12)
    a = _dfin._solve_asinh(x0, fs["sky_level"])
    try:
        font = ImageFont.load_default(size=max(12, proc[0].shape[1] // 60))
    except TypeError:
        font = ImageFont.load_default()
    rgb8 = []
    for x, fi in zip(proc, info["frames"], strict=True):
        L = x.mean(axis=2)
        y = np.arcsinh(a * np.clip((L - black) / max(white - black, 1e-12), 0, None)) / math.asinh(a)
        lp = np.clip(L - black, 0, None)
        base = lp[..., None] + (x - L[..., None]) * (lp / np.maximum(lp, 3.0 * max(mad, 1e-12)))[..., None]
        col = _dfin.colour_stretch(base, np.clip(y, 0, 1), np.maximum(lp, 1e-12), fs["saturation"])
        im = Image.fromarray((col * 255 + 0.5).astype(np.uint8))
        ImageDraw.Draw(im).text((10, 10), label_time(fi["time_min"]), fill=(255, 255, 255), font=font)
        rgb8.append(np.asarray(im))
    h, w = rgb8[0].shape[:2]
    # MP4 (even size, at most 1920 wide)
    sc = min(1.0, 1920 / w)
    vw, vh = int(w * sc) // 2 * 2, int(h * sc) // 2 * 2
    mp4 = layout.to(out_dir, "finish/animation.mp4")
    vid = cv2.VideoWriter(str(mp4), cv2.VideoWriter_fourcc(*"mp4v"), float(fs["animation_fps"]), (vw, vh))
    if vid.isOpened():
        for f in rgb8 + rgb8[-1:] * max(1, fs["animation_fps"] // 2):
            vid.write(cv2.resize(f, (vw, vh), interpolation=cv2.INTER_AREA)[..., ::-1])
        vid.release()
        out.append(str(mp4))
    gw = min(fs["animation_width"], w)
    gh = int(round(h * gw / w))
    gif = layout.to(out_dir, "finish/animation.gif")
    ims = [Image.fromarray(f).resize((gw, gh), Image.LANCZOS) for f in rgb8]
    dur = [int(1000 / max(1, fs["animation_fps"]))] * len(ims)
    dur[-1] = 1500
    ims[0].save(gif, save_all=True, append_images=ims[1:], duration=dur, loop=0, optimize=True)
    out.append(str(gif))
    return out


# --------------------------------------------------------------------------- stage

def _crop(C, S, c_cov, c_depth, c_hole, cx, cy, fs, have_stars, r_coma, rep, s_cov, s_depth, s_hole, smask):
    """Step 1: the crop to where enough frames overlap."""
    # 1. crop
    good = (c_cov >= fs["crop_min_depth"])
    if have_stars:
        good &= s_cov >= fs["crop_min_depth"]
    if fs["crop"] == "auto":
        ry, rx = crop_around(good, cx, cy, 1.2 * r_coma)
    else:
        ry, rx = slice(None), slice(None)
    C = C[ry, rx]
    c_hole, c_cov, c_depth = c_hole[ry, rx], c_cov[ry, rx], c_depth[ry, rx]
    valid = c_cov > 0
    if have_stars:
        S, s_hole, s_cov, smask = S[ry, rx], s_hole[ry, rx], s_cov[ry, rx], smask[ry, rx]
        s_depth = s_depth[ry, rx]
        valid &= s_cov > 0
    ox, oy = (rx.start or 0), (ry.start or 0)
    x, y = cx - ox, cy - oy
    h, w = C.shape[:2]
    rep.info(f"cropped to {w} x {h} px around the comet")
    return C, S, c_depth, c_hole, h, ox, oy, rx, ry, s_depth, s_hole, smask, valid, w, x, y


def _sky(img: np.ndarray, valid: np.ndarray, fs: dict, r_coma: float, xy: tuple[float, float], fan) -> dict:
    """A stack's sky model. With the fan of directions that a tail can lie in: fitted together with the coma
    (skymodel.fit), which needs less of the coma left out and holds one degree more. Else, or when that has too
    few cells: astrocore's, through the darkest cells."""
    shape = img.shape[:2]
    if fan is not None:
        near = _comet_disc(shape, *xy, 2 / 3 * fs["coma_exclude_scale"] * r_coma)
        found = _skymodel.fit(img, valid & ~near, xy, fan, min(4, int(fs["background_degree"]) + 1), fs["background_cells"])
        if found is not None:
            return {**found, "fitted": "with the comet"}
    near = _comet_disc(shape, *xy, fs["coma_exclude_scale"] * r_coma)
    return {**_dfin.background_builtin(img, valid & ~near, fs["background_degree"], fs["background_cells"]),
            "fitted": "darkest cells"}


def _background_and_colour(C, S, c_hole, fs, have_stars, notes, r_coma, ref, s_hole, sky, valid, x, y):
    """Steps 2-3: the background (gradient) taken out, and the colour calibrated."""
    h, w = valid.shape
    # 2. background
    fan = _skymodel.tail_fan(sky) if fs["sky_model"] == "comet" else None
    if fan is None and fs["sky_model"] == "comet":
        notes.append("sky model through the darkest cells: north or the tail's directions (JPL Horizons) aren't known")
    bgc = _sky(C, valid & ~c_hole, fs, r_coma, (x, y), fan)
    # the stacks are this step's own (read for it): changed in place, not copied (#328)
    C = _in_place(C, bgc.pop("model"), np.subtract)
    if have_stars:
        S = _in_place(S, _sky(S, valid & ~s_hole, fs, r_coma, (x, y), fan)["model"], np.subtract)

    # 3. colour
    colour = {"matrix": None}
    gains = np.ones(3, np.float32)
    nstars = 0
    if fs["colour"] == "matrix":
        colour = _dfin.camera_colour(ref["path"])
        if colour.get("source"):
            C = _dfin.apply_matrix(C, colour["daylight_wb"], colour["matrix"])
            if have_stars:
                S = _dfin.apply_matrix(S, colour["daylight_wb"], colour["matrix"])
        else:
            colour["matrix"] = None
            notes.append(colour.get("note", "camera colour matrix not applied"))
        if fs["star_white_balance"]:
            src = S if have_stars else C
            g, nstars = star_balance(src, valid & ~_comet_disc((h, w), x, y, 1.2 * r_coma))
            if nstars >= 5:
                gains = np.asarray(g, np.float32)
            else:
                notes.append(f"only {nstars} stars to balance colour: camera colour kept")
        C = _in_place(C, gains, np.multiply)
        if have_stars:
            S = _in_place(S, gains, np.multiply)
    return C, S, bgc, colour, gains, nstars


def _in_place(a: np.ndarray, b, op) -> np.ndarray:
    """a op b (op: one of numpy's arithmetic functions), in a's own memory when that gives the very
    same numbers: on a large sensor each new result would be another frame (#328)."""
    if (a.flags.writeable and a.shape == np.broadcast_shapes(a.shape, np.shape(b))
            and np.result_type(a, b) == a.dtype):
        return op(a, b, out=a)
    return op(a, b)


def _seen_share(maps) -> np.ndarray:
    """The share of the frames that saw each pixel of the star stack: the ones stacked there, and the ones
    left out there because they were saturated. A bright star's core is saturated in every frame: nothing
    was stacked, yet the star is there, and its core shows the brightest value (#1385)."""
    seen = maps["depth"].astype(np.float32)
    if "saturated" in maps:                                  # (a share of the frames that cover the pixel)
        sat = maps["saturated"].astype(np.float32)
        sat *= maps["coverage"].astype(np.float32)
        seen += sat
    return seen


def _above_noise(stars: np.ndarray, S: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """How much of the star layer to keep at each pixel (0..1): all of a star's own light, and none of the sky's noise
    round it. The mask reaches past what can be seen of a star, and there half of the noise is above nothing: with its
    other half cut off at 0, each star had a grainy disc round it (#1593)."""
    from scipy import ndimage

    from .stack import _noise_here
    small = _frames.block_mean(S.mean(axis=2), 2)
    noise = 2.0 * _noise_here(small, _frames.block_mean(ok.astype(np.float32), 2) > 0.99)        # of one full-size pixel
    noise = np.repeat(np.repeat(noise, 2, axis=0), 2, axis=1)
    noise = np.pad(noise, [(0, n - m) for n, m in zip(ok.shape, noise.shape, strict=True)], mode="edge")
    keep = np.zeros(ok.shape, np.float32)
    lum = stars.mean(axis=2)
    for sigma in (1.0, 2.5):                                 # a star's sharp middle, then its wide faint glow
        seen = ndimage.gaussian_filter(lum, sigma) / np.maximum(noise / (2 * np.sqrt(np.pi) * sigma), 1e-12)
        np.maximum(keep, _dfin._smoothstep(seen, 2.0, 6.0), out=keep)
    return keep[..., None]


def _whole_stars(smask: np.ndarray, deep: np.ndarray, seen: np.ndarray, lum: np.ndarray) -> np.ndarray:
    """`deep` (the pixels that enough frames saw), with the rest of each star that its border cuts (#1694): a star's own
    part of the star mask, where its brightest pixel is in `deep` and `seen` (at least some frames) holds."""
    from scipy import ndimage
    lab, n = ndimage.label(smask)
    cut = np.setdiff1d(np.intersect1d(lab[deep], lab[seen & ~deep]), [0])
    if n == 0 or not len(cut):
        return deep
    tops = ndimage.maximum_position(np.where(seen, lum, -np.inf), lab, cut)
    whole = [k for k, top in zip(cut, tops, strict=True) if deep[tuple(int(v) for v in top)]]
    return deep | (np.isin(lab, whole) & seen)


def _layers(C, S, c_depth, c_hole, fdir, fs, h, have_stars, r_coma, s_depth, s_hole, smask, valid, w, x, y):
    """Step 4: the comet, star and composite layers (star holes filled)."""
    # 4. layers
    keep_coma = _comet_disc((h, w), x, y, 1.2 * r_coma)
    leftovers = compact_sources(C, valid & ~c_hole, keep_coma)
    # where stars were left out of most frames, the few frames left are noisy: filled as well
    shallow = c_depth < 0.25 * float(np.percentile(c_depth[valid], 90))
    fill = (c_hole | leftovers | shallow) & valid
    comet = inpaint(C, fill)
    dn = _dfin.denoise_builtin(comet, valid, fs["denoise"], fs["colour_denoise"]) if fs["denoise"] > 0 else \
        {"rgb": comet, "noise": _stars.robust_noise(comet.mean(axis=2))}
    comet, noise = dn["rgb"], dn["noise"]
    comet[~valid] = 0
    if have_stars:
        # only where many frames saw the stars: at the edge of where the comet was left out, few frames
        # cover a pixel and their noise would pass for faint stars
        usual = float(np.percentile(s_depth[valid], 90))
        deep = valid & ~s_hole & (s_depth >= 0.5 * usual)
        deep = _whole_stars(smask, deep, valid & ~s_hole & (s_depth >= 0.25 * usual), S.mean(axis=2))
        more = compact_sources(S, deep, None, k=5.0)
        sm = (smask | more) & deep
        stars = S - inpaint(S, sm | (s_hole & valid))      # S less its starless self
        stars *= _above_noise(stars, S, deep)
        np.clip(stars, 0, None, out=stars)
        stars[~sm] = 0
        stars = stars.astype(np.float32, copy=False)
        from scipy import ndimage
        soft = ndimage.gaussian_filter(sm.astype(np.float32), 1.0)[..., None]
        stars *= soft
        composite = _in_place(fs["stars"] * stars, comet, np.add)      # comet + the stars at their brightness
    else:
        stars = None
        composite = comet.copy()
    write_float(layout.to(fdir, "finish/comet_linear_float32.tif"), comet)
    if stars is not None:
        write_float(layout.to(fdir, "finish/stars_linear_float32.tif"), stars)
    write_float(layout.to(fdir, "finish/composite_linear_float32.tif"), composite)
    return comet, composite, fill, noise, stars


def _pictures(c_hole, comet, composite, fdir, fs, loc, noise, notes, r_coma, rep, settings, valid, x, y):
    """Step 5: the pictures: the looks, and the tail look turned with the tail to the right."""
    # 5. pictures
    images = []
    looks = _stretched_looks(composite, comet, valid, noise, fs)
    for name, img in looks.items():
        images += _look_files(fdir, name, np.where(valid[..., None], img, 0), fs)
    lum = comet.mean(axis=2)
    for name, g in structure_images(lum, x, y, r_coma, noise, fs, valid & ~c_hole).items():
        images += _look_files(fdir, name, np.repeat(g[..., None], 3, axis=2), fs)

    # tail look, and the same turned with the tail (away from the Sun) to the right
    ts = settings["tail"]
    if ts["enabled"]:
        try:
            _tail_pictures(images, c_hole, comet, fdir, fs, loc, noise, r_coma, ts, valid, x, y)
        except Exception as e:  # noqa: BLE001
            notes.append(f"tail pictures not made ({type(e).__name__}: {e})")
            rep.warning(notes[-1])
    return images, looks, ts


def _stretched_looks(composite, comet, valid, noise, fs) -> dict:
    """The looks asked for (composite, comet, hdr; the comet when none of them is), stretched."""
    wanted = [look for look in LOOKS if look in fs["looks"]]
    if not wanted or wanted == ["hdr"]:
        wanted.insert(0, "comet")
    return {look: draw_look(comet if look == "comet" else composite, valid, noise, fs, look == "hdr") for look in wanted}


LOOKS = ("composite", "comet", "hdr")


def draw_look(x, valid, noise, fs, hdr=False, px=1.0, levels=None, steps=WHOLE):
    """One look (0..1) from its linear picture; hdr: with the bright coma compressed first. px, levels: for a
    smaller copy (astrocore.keep), its size against the full picture's, and a function that gives the full picture's
    brightness from the picture before and after the compression. steps: what takes the steps, with the same numbers
    either way (astrocore.again)."""
    y = steps.compress(x, valid, noise, fs, px)[0] if hdr else x
    return steps.stretch(y, valid, noise, fs, levels=levels and steps.levels(levels, x, y))[0]


def _look_files(fdir, name: str, img, fs) -> list:
    """Write one look as <name>.jpg (and <name>.tif when 16-bit TIFFs are on); the files written."""
    hist = _xmp.with_look(name)
    files = [write_jpeg(layout.to(fdir, f"finish/{name}.jpg", layout.FINISHED), img, fs["jpeg_quality"], history=hist)]
    if fs["tiff16"]:
        files.append(write_tiff16(layout.to(fdir, f"finish/{name}.tif", layout.FINISHED), img, history=hist))
    return files


def _tail_pictures(images, c_hole, comet, fdir, fs, loc, noise, r_coma, ts, valid, x, y) -> None:
    """The tail look, and the same turned with the tail (away from the Sun) to the right when asked and
    the Sun's direction is known; each added to images as it is written."""
    from .tail import sun_right, tail_look, tail_params
    tp = tail_params(comet, valid & ~c_hole, x, y, r_coma, noise, ts)
    tail_img = tail_look(comet, valid, x, y, tp, fs["saturation"])
    images.append(write_jpeg(layout.to(fdir, "finish/tail.jpg"), tail_img, fs["jpeg_quality"], history=_xmp.with_look("tail")))
    anti = (loc.get("sky") or {}).get("antisolar_deg")
    if ts["sun_right"] and anti is not None:
        images.append(write_jpeg(layout.to(fdir, "finish/tail_sun_right.jpg"), sun_right(tail_img, x, y, float(anti)),
                                 fs["jpeg_quality"], history=_xmp.with_look("tail_sun_right")))


def _known_objects(loc: dict, sky: dict, crop: tuple[int, int], shape: tuple[int, int], fs: dict, settings: dict,
                   out: Path, notes: list, rep) -> list[dict]:
    """What a plate-solved picture holds besides the comet (astrocore.fieldobjects): [] without a plate solve."""
    from astrocore import SHARED_CALIBRATION_DIR, fieldobjects as FO
    from astrocore.platesolve import WCS
    w = sky.get("wcs")
    most = int(fs.get("chart_max_labels", 40))
    if not w or most <= 0:
        return []
    kinds = [str(k).lower() for k in fs.get("chart_labels") or []]
    for k in sorted(set(kinds) - set(FO.KINDS)):
        rep.warning(f"finish.chart_labels: '{k}' isn't one of {', '.join(FO.KINDS)}")
    wcs = WCS.from_dict(w).scaled(1.0, -np.asarray(crop, float))
    when, why = None, "the time of the reference frame isn't known"
    if sky.get("utc_reference"):
        minutes = [f["time_min"] for f in loc["frame_list"]]
        at = next(f["time_min"] for f in loc["frame_list"] if f["path"] == loc["reference"])
        when = dt.datetime.fromisoformat(sky["utc_reference"]) + dt.timedelta(minutes=(min(minutes) + max(minutes)) / 2 - at)
    library = _library_of(out, settings)
    cache = (library / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR if library else
             out) / "sky_lists"
    extra, missing = FO.gather(wcs, shape, kinds, cache, when, why, settings["site"], float(fs.get("chart_moving_mag", 16.0)),
                               say=lambda text: rep.info(f"chart: {text}"))
    notes += [f"chart: {m}" for m in missing]
    return FO.in_field(wcs, shape, extra, most)


def _chart_and_sheet(fdir, fs, images, loc, looks, notes, object_name, valid, crop, settings, out, rep):
    """The chart and the compare sheet; also what the chart labels, for the report."""
    # chart
    sky = dict(loc.get("sky") or {})
    mo = loc.get("motion") or {}
    t0 = dt.datetime.fromisoformat(loc["track"]["t0"]) if loc.get("track") else None
    title = sky.get("target") or object_name
    lines = _chart_lines(loc, sky)
    known: list[dict] = []
    if fs["annotate"] and "composite" in looks:
        if mo:
            sky["_vx"], sky["_vy"] = mo.get("vx_px_min", 0), mo.get("vy_px_min", 0)
        try:
            known = _known_objects(loc, sky, crop, valid.shape, fs, settings, out, notes, rep)
        except Exception as e:  # noqa: BLE001 - the labels must not cost the chart
            notes.append(f"known objects not labelled ({type(e).__name__}: {e})")
        chart = draw_chart(np.where(valid[..., None], looks["composite"], 0), sky, title or "comet", lines, known)
        images.append(write_jpeg(layout.to(fdir, "finish/composite_chart.jpg"), chart, fs["jpeg_quality"]))
    _compare_sheet(fdir, looks, images, notes)
    from astrocore.fieldobjects import record
    return sky, t0, [record(o) for o in known]


def _chart_lines(loc: dict, sky: dict) -> list[str]:
    """The chart's lines under the title: when, how many frames and how long; the comet's distances; its
    magnitude, measured and as JPL Horizons predicts it, each when known; its motion and the image scale."""
    nfr = len(loc["frame_list"])
    texp = sum(f["exposure_s"] for f in loc["frame_list"])
    lines = [f"{loc['reference_time'][:16].replace('T', ' ')} (camera clock), {nfr} frames, "
             f"{texp / 60:.1f} min total"]
    if sky.get("delta_au"):
        lines.append(f"{sky['delta_au']:.3f} au from Earth, {sky['r_au']:.3f} au from the Sun")
    mags = []
    if sky.get("measured_magnitude") is not None:
        mags.append(f"measured V {sky['measured_magnitude']:.1f} in {sky['measured_aperture_arcsec']:.0f}\"")
    if sky.get("magnitude") is not None and math.isfinite(sky["magnitude"]):
        mags.append(f"predicted {sky['magnitude']:.1f} (JPL Horizons)")
    if mags:
        lines.append("magnitude: " + ", ".join(mags))
    scale = sky.get("solved_scale_arcsec_px") or sky.get("measured_scale_arcsec_px")
    if scale:
        moving = f"moving {sky['sky_motion_arcsec_min']:.2f}\"/min; " if sky.get("sky_motion_arcsec_min") else ""
        lines.append(f"{moving}scale {scale:.2f}\"/px" + (" (plate solved)" if sky.get("solved_scale_arcsec_px") else ""))
    return lines


def _compare_sheet(fdir, looks: dict, images: list, notes: list) -> None:
    """compare.jpg: the looks side by side (a note when it can't be made)."""
    try:
        images.append(_compare(layout.to(fdir, "finish/compare.jpg"), [looks.get(k) for k in ("composite", "comet", "hdr")
                                                       if k in looks]))
    except Exception as e:  # noqa: BLE001
        notes.append(f"compare.jpg not made ({e})")


def _animation(colour, fdir, fs, gains, images, noise, notes, r_coma, rep, rx, ry, sdir, t0, ts, x, y):
    """Step 6: the animation and the tail series."""
    # 6. animation
    anim = []
    adir = layout.at(sdir, "animation")

    def label(tm):
        if t0 is None:
            return f"{tm:.1f} min"
        return (t0 + dt.timedelta(minutes=tm)).strftime("%H:%M:%S") + " (camera clock)"
    if fs["animation"] and (adir / "frames.json").exists():
        try:
            anim = make_animation(adir, (ry, rx), colour, gains, fs, fdir, label, rep)
            images += anim
        except Exception as e:  # noqa: BLE001
            notes.append(f"animation not made ({type(e).__name__}: {e})")
            rep.warning(notes[-1])
    # tail series: comet-aligned windows over the night
    tdir = layout.at(sdir, "tail_series")
    if ts["enabled"] and (tdir / "frames.json").exists():
        try:
            from .tail import series
            images += series(tdir, (ry, rx), colour, gains, (x, y), r_coma, noise, ts, fs, fdir,
                             label, rep)
        except Exception as e:  # noqa: BLE001
            notes.append(f"tail series not made ({type(e).__name__}: {e})")
            rep.warning(notes[-1])
    return anim, images


def run_finish(out: Path, sdir: Path, settings: dict, reporter, object_name: str = "") -> dict:
    """The finish step. Its pictures carry the processing history as XMP (astrocore.xmp, #238)."""
    inputs = ["stack_float32.tif (comet)"] + (["stack_float32.tif (stars)"] if (sdir / "stars").is_dir() else [])
    hist = _xmp.history("cometproc", None, "finish", settings["finish"], inputs, object_name)
    with _xmp.processing(hist):
        return _run_finish(out, sdir, settings, reporter, object_name)


def _run_finish(out: Path, sdir: Path, settings: dict, reporter, object_name: str = "") -> dict:
    rep = reporter
    fs = settings["finish"]
    t_start = time.time()
    loc = json.loads(layout.at(out, "locate.json").read_text(encoding="utf-8"))
    st = json.loads(layout.at(sdir, "stacks.json").read_text(encoding="utf-8"))
    fdir = out                                          # its files are the finish stage's (astrocore.layout)
    ref = next(f for f in loc["frame_list"] if f["path"] == loc["reference"])
    cx, cy = ref["comet"]["x"], ref["comet"]["y"]
    r_coma = float(loc["comet"]["r_coma_px"])
    C = read_float(layout.at(sdir / "comet", "stack_float32.tif"))
    cm = load_npz(layout.at(sdir / "comet", "maps.npz"))
    c_hole = cm["hole"].astype(bool)
    c_cov = cm["coverage"].astype(np.float32)
    c_depth = cm["depth"].astype(np.float32)
    have_stars = bool(st.get("star_stack")) and layout.at(sdir / "stars", "stack_float32.tif").exists()
    if have_stars:
        S = read_float(layout.at(sdir / "stars", "stack_float32.tif"))
        smaps = load_npz(layout.at(sdir / "stars", "maps.npz"))
        s_cov = smaps["coverage"].astype(np.float32)
        s_hole = smaps["hole"].astype(bool)
        s_depth = _seen_share(smaps)
        smask = load_npz(layout.at(sdir, "star_mask.npz"))["mask"].astype(bool)
    else:
        S = s_cov = s_hole = s_depth = smask = None                  # no star stack
    notes = []

    (C, S, c_depth, c_hole, h, ox, oy, rx, ry, s_depth, s_hole, smask, valid, w, x, y) = _crop(
            C, S, c_cov, c_depth, c_hole, cx, cy, fs, have_stars, r_coma, rep, s_cov, s_depth, s_hole, smask)

    C, S, bgc, colour, gains, nstars = _background_and_colour(
            C, S, c_hole, fs, have_stars, notes, r_coma, ref, s_hole, loc.get("sky") or {}, valid, x, y)

    comet, composite, fill, noise, stars = _layers(C, S, c_depth, c_hole, fdir, fs, h, have_stars, r_coma, s_depth,
                                                   s_hole, smask, valid, w, x, y)
    del C, S, c_depth, s_depth, s_hole, smask       # the stacks and their maps: not needed again (#328)
    if fs["adjustable"]:
        _keep.write(fdir, {"comet": comet, **({"stars": stars} if stars is not None else {})}, valid, noise, None,
                    {"finish": fs, "object": object_name})

    images, looks, ts = _pictures(c_hole, comet, composite, fdir, fs, loc, noise, notes, r_coma, rep, settings,
                                  valid, x, y)
    dg = _diagnose(fdir, composite, looks, valid, fs, rep, object_name)

    tail_image = _science(out, sdir, loc, settings, rep, fdir, (ox, oy), looks, notes)
    sky, t0, known = _chart_and_sheet(fdir, fs, images, loc, looks, notes, object_name, valid, (ox, oy), settings, out,
                                      rep)

    anim, images = _animation(colour, fdir, fs, gains, images, noise, notes, r_coma, rep, rx, ry, sdir, t0, ts, x,
                              y)
    images += [tail_image] if tail_image else []

    report = {"status": "ok", "crop": {"x": [ox, ox + w], "y": [oy, oy + h]}, "comet_xy": [x, y],
              "coma_radius_px": r_coma, "background": {"comet_degree": bgc["degree"], "cells_kept": bgc["kept"], "fitted": bgc["fitted"]},
              "colour": {"matrix_from": colour.get("source"), "star_gains": gains.tolist(), "stars_used": nstars},
              "noise": noise, "stars_layer": stars is not None,
              "filled_px": int(fill.sum()), "notes": notes, "sky": sky, "objects": known,
              "images": images, "animation": anim, "seconds": round(time.time() - t_start, 1),
              "diagnosis": (dg.get("outputs") or {}).get("diagnosis")}
    write_json(layout.to(fdir, "finish/finish.json"), report)
    return clean({**report, "out": str(fdir / layout.FINISHED)})


def _diagnose(fdir: Path, composite, looks: dict, valid, fs: dict, rep, object_name: str) -> dict:
    """diagnosis.md/.json in the details folder (#1249): why the composite looks the way it does, and the finish
    setting to change. An older astrocore, without the module, writes none."""
    import importlib
    try:            # by name: cometproc still takes an astrocore without it (the minimum stays as it is)
        _dg = importlib.import_module("astrocore.diagnose")
    except ImportError:
        return {}
    return _dg.run(fdir, composite, looks, valid, fs, "cometproc", object_name, rep)


def _science(out: Path, sdir: Path, loc: dict, settings: dict, rep, fdir: Path, crop: tuple[int, int], looks: dict,
             notes: list) -> str | None:
    """Photometry, Afρ and the dust-tail model (science.py); returns the tail model's picture. Before the chart,
    which gives the measured magnitude: it is put into loc["sky"] beside Horizons' predicted one (#1390)."""
    try:
        from .science import run_science
        science = run_science(out, sdir, loc, settings, rep, fdir, crop, looks.get("composite"),
                              library=_library_of(out, settings))
        notes += science.get("notes", [])
        p = science.get("photometry")
        if p and p.get("m1_estimate") is not None:
            loc["sky"] = {**(loc.get("sky") or {}), "measured_magnitude": p["m1_estimate"],
                          "measured_aperture_arcsec": p["m1_aperture_arcsec"]}
            rep.info(f"comet magnitude measured: V {p['m1_estimate']:.2f} in {p['m1_aperture_arcsec']:.0f}\" "
                     f"(zero point from {p['stars']} Gaia stars, ±{p['zp_scatter']:.2f})")
        return (science.get("tail_model") or {}).get("image")
    except Exception as e:  # noqa: BLE001
        notes.append(f"science outputs not made ({type(e).__name__}: {e})")
        rep.warning(notes[-1])
        return None


def _library_of(out: Path, settings: dict) -> Path | None:
    """The photo library above an output folder (<library>/_processed/<comet>/<night>)."""
    name = settings["general"]["output_dirname"]
    for p in Path(out).parents:
        if p.name == name:
            return p.parent
    return None


def star_balance(rgb: np.ndarray, valid: np.ndarray, min_stars: int = 5) -> tuple[np.ndarray, int]:
    """Gains that make the median star white (deepskyproc's method, with a lower detection
    threshold: comet fields at long focal lengths hold few stars)."""
    lum = _frames.block_mean(rgb.mean(axis=2), 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=6, max_stars=400, valid=v2)
    if st["count"] < min_stars:
        return np.ones(3, np.float32), int(st["count"])
    fw = _stars.shape_stats(st)["fwhm"] * 2
    r = float(np.clip(1.5 * (fw if math.isfinite(fw) else 4.0), 4.0, 15.0))
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    flux = np.stack([_stars.aperture_flux(rgb[..., k], xs, ys, r) for k in range(3)], axis=1)
    ok = np.isfinite(flux).all(axis=1) & (flux > 0).all(axis=1) & ~st["sat"]
    if ok.sum() < min_stars:
        return np.ones(3, np.float32), int(ok.sum())
    med = np.median(flux[ok] / flux[ok][:, 1:2], axis=0)
    g = 1.0 / np.clip(med, 0.2, 5.0)
    return (g / g[1]).astype(np.float32), int(ok.sum())


def _comet_disc(shape, x, y, r):
    hh, ww = shape
    yy, xx = np.ogrid[0:hh, 0:ww]
    return (xx - x) ** 2 + (yy - y) ** 2 <= r * r


def _compare(path: Path, imgs: list) -> str:
    imgs = [i for i in imgs if i is not None]
    import cv2
    hgt = 500
    tiles = [cv2.resize(i, (int(i.shape[1] * hgt / i.shape[0]), hgt), interpolation=cv2.INTER_AREA) for i in imgs]
    sheet = np.concatenate(tiles, axis=1)
    return write_jpeg(path, sheet, 90)
