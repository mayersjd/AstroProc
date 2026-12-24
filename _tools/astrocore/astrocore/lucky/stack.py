"""Lucky-imaging stacker.

Stage A  extract : the tool's own: one pass over the capture finding the target in every frame and
                   writing a fixed-size crop (native dtype, Bayer phase preserved) to a disk memmap,
                   graded, as a FrameSet (planetproc.stack.extract for planets).
Stage B1 measure : register preselected frames to a reference (global + per alignment point).
Stage B2 stack   : per-alignment-point frame ranking -> smooth weight maps; dense shift field ->
                   remap (debayered path) or Bayer-drizzle splatting; weighted accumulation.

stack() takes the stack settings (planetproc's `stack` section) and, optionally, a time window: a
function choosing the frames close enough in time (planetproc's rotation limit).

A FrameSet with surface=True is a close-up of the Sun's or Moon's surface with no whole disc in it
(extract_surface; imgutil.frame_kind tells which): the frames are registered on their texture
(high-passed, align.Registrar(highpass=)), the reference isn't centred on a disc, and alignment
points cover the whole frame wherever the texture shows above the noise. Without it, nothing changes.

FrameSet.flat (flats.attach, 0.21): prepare divides each frame by its crop of the master flat, after
the dark (or, with no dark, the pedestal). Without a flat, nothing changes.
"""
from __future__ import annotations

import contextlib
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .align import Registrar, highpass, signal_weight, translate
from .imgutil import (CFA_CHANNELS, debayer, disc_mask, even, fix_hot_pixels, gradient_energy,
                      robust_bg_noise, superpixel_lum, to_lum)


# ============================================================================ Stage A
@dataclass
class FrameSet:
    path: str
    n: int
    size: int                      # crop is size x size
    bayer: str | None
    channels: int
    max_value: int
    crops: np.memmap               # (n, S, S[,3]) native dtype
    x0: np.ndarray                 # crop origin in full frame
    y0: np.ndarray
    ok: np.ndarray                 # detection ok & crop usable
    quality: np.ndarray
    level: np.ndarray              # planet brightness above background (raw units)
    saturated: np.ndarray
    diam_frames: np.ndarray
    diameter: float
    extent: float
    times: np.ndarray | None
    frame_shape: tuple
    master: np.ndarray | None = None
    hot: np.ndarray | None = None
    fpn: np.ndarray | None = None          # the sensor's fixed pattern (raw units, whole frame; fixed_pattern)
    info: dict = field(default_factory=dict)
    surface: bool = False                  # a close-up with no whole disc in it (see the module's notes)
    flat: np.ndarray | None = None         # the master flat (about 1, whole frame; flats.master_flat)
    pedestal: float = 0.0                  # the black level, taken off before the flat when there is no dark
    disc_radius: float | None = None       # a large disc (the Sun, the Moon: extract_disc), radius in crop px:
    #                                        centred and masked by its limb, not by a planet's threshold


FPN_MIN_SHARE = 0.5        # a pixel is measured when the sky covered it in at least this share of them


def surface_quality(lum):
    """A close-up's sharpness: the gradient energy of its texture (high-passed), over its level
    squared, so a brighter or dimmer frame (thin cloud) doesn't grade sharper or softer."""
    lum = np.asarray(lum, np.float32)
    lvl = float(np.median(lum))
    if lvl <= 0:
        return 0.0
    return gradient_energy(highpass(lum, SURFACE_HIGHPASS_PX) / lvl, None, sigma=1.0)


def extract_surface(frames, n, workdir, bayer=None, max_value=65535, frame_shape=None, size=None,
                    times=None, path="", progress=None):
    """Stage A for a close-up of the Sun's or Moon's surface (no whole disc in it: imgutil.frame_kind):
    nothing to find, so every frame gives the same crop, the frame's central square (or `size`),
    kept in its native dtype with its Bayer phase, graded on its texture (surface_quality).
    `frames`: (index, frame) pairs, raw single-plane CFA when `bayer`, else mono or BGR. Returns a
    FrameSet with surface=True; its crops are a memmap in `workdir`."""
    t0 = time.time()
    it = iter(frames)
    try:
        i0, f0 = next(it)
    except StopIteration:
        raise ValueError("no frames") from None
    f0 = np.asarray(f0)
    fh, fw = f0.shape[:2]
    S = int(size) if size else min(fh, fw)
    S = min(S, fh, fw) & ~1
    oy, ox = ((fh - S) // 2) & ~1, ((fw - S) // 2) & ~1
    channels = 3 if f0.ndim == 3 else 1
    shape = (n, S, S) if channels == 1 else (n, S, S, 3)
    dtype = np.uint8 if max_value <= 255 else np.uint16
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    crops = np.memmap(workdir / ("crops.u8" if dtype == np.uint8 else "crops.u16"), dtype=dtype,
                      mode="w+", shape=shape)
    ok = np.zeros(n, bool)
    q = np.zeros(n, np.float32)
    lvl = np.zeros(n, np.float32)
    sat = np.zeros(n, np.float32)
    seen = 0

    def one(i, fr):
        fr = np.asarray(fr)
        if fr.shape[:2] != (fh, fw):
            return
        crop = fr[oy:oy + S, ox:ox + S]
        crops[i] = np.clip(crop, 0, max_value).astype(dtype, copy=False)
        lum = superpixel_lum(crop) if bayer else to_lum(crop.astype(np.float32))
        ok[i] = True
        lvl[i] = float(np.median(lum))
        sat[i] = float(np.mean(crop >= max_value * 0.98))
        q[i] = surface_quality(lum)

    one(i0, f0)
    seen = 1
    for i, fr in it:
        if i >= n:
            break
        one(i, fr)
        seen += 1
        if progress and i % 50 == 0:
            progress(i, n)
    crops.flush()
    z = np.zeros(n, np.int32)
    fs = FrameSet(path=str(path), n=n, size=S, bayer=bayer, channels=channels, max_value=int(max_value),
                  crops=crops, x0=z + ox, y0=z + oy, ok=ok, quality=q, level=lvl, saturated=sat,
                  diam_frames=np.zeros(n, np.float32), diameter=0.0, extent=float(S),
                  times=None if times is None else np.asarray(times[:n], np.float64),
                  frame_shape=frame_shape or (fh, fw), surface=True)
    fs.info = {"extract_s": round(time.time() - t0, 1), "frames_read": seen, "frames_usable": int(ok.sum()),
               "crop_size": S, "crop_origin": [int(ox), int(oy)], "surface": True}
    return fs


DISC_MARGIN = 0.10         # extract_disc: the crop is the disc's diameter and this share more
DISC_PROBES = 12           # frames spread through a capture the disc is first measured on


def _lum_of(fr, bayer):
    """Luminance at half resolution on a Bayer mosaic (2x2 superpixels), else full."""
    if bayer and fr.ndim == 2:
        return superpixel_lum(fr), 2.0
    return to_lum(np.asarray(fr, np.float32)), 1.0


def extract_disc(src, workdir, size=None, margin=DISC_MARGIN, progress=None, mask_fn=None):
    """Stage A for a whole disc of the Sun or the Moon (imgutil.frame_kind "disc"; any phase): the
    disc is measured on a few frames spread through the capture (disks.fit_limb: its radius and how
    far its centre sits from the lit part's centroid, which a crescent moves), then followed frame by
    frame by the lit part's centroid, and a square crop around it (the disc's diameter plus `margin`,
    or `size`) is kept in its native dtype with its Bayer phase; frames are graded on the disc's
    texture inside the limb (gradient energy over its level). `mask_fn(i, lum) -> mask or None`
    (lum at the scale returned by _lum_of): pixels set to the sky in that frame's crop before it is
    kept, e.g. the Moon's disc over the Sun in an eclipse (disks.moon_mask). Returns (FrameSet or
    None, {"status", "reason"}); the FrameSet's info has the disc's radius ("disc_radius_px") and
    centre in each frame (x0 + size / 2, ...)."""
    t0 = time.time()
    n_total = src.n_frames
    bayer = src.bayer
    fits = _probe_disc(src, n_total, bayer)
    if not fits:
        return None, {"status": "no_target", "reason": "no disc found in the frames"}
    disc = _disc_model(fits)
    r = disc["r"]
    S = int(size) if size else even(2 * r * (1 + margin))
    S = max(64, S) & ~1
    crops = _disc_crop_store(src, workdir, n_total, S)
    a = _disc_frame_arrays(n_total)
    inner = None
    n_seen = 0
    masked = 0
    for i, fr in src.iter_frames():
        if i >= n_total:
            break
        n_seen = i + 1
        lum, _k = _lum_of(fr, bayer)
        centre = _disc_centre(lum, disc)
        if centre is None:
            continue
        cx, cy = centre
        ox, oy = int(round(cx - S / 2.0)) & ~1, int(round(cy - S / 2.0)) & ~1
        crop, rows, cols, outside = _disc_crop(fr, ox, oy, S)
        masked += _mask_disc_crop(crop, mask_fn, i, lum, fr, rows, cols)
        crops[i] = crop
        inner = _record_disc_frame(a, i, crop, inner, disc, src, (ox, oy, cx, cy, outside))
        if progress and i % 50 == 0:
            progress(i, n_total)
    if n_seen < n_total:
        n_total = n_seen
        a = {key: v[:n_total] for key, v in a.items()}
        crops = crops[:n_total]
    crops.flush()
    times = _disc_times(src, n_total)
    if not a["ok"].any():
        return None, {"status": "no_target", "reason": "the disc was not found in any frame"}
    fs = FrameSet(path=str(getattr(src, "path", "")), n=n_total, size=S, bayer=bayer, channels=src.channels,
                  max_value=src.max_value, crops=crops, x0=a["x0"], y0=a["y0"], ok=a["ok"], quality=a["q"],
                  level=a["lvl"], saturated=a["sat"], diam_frames=a["dia"], diameter=2 * r, extent=2 * r,
                  times=times, frame_shape=(src.height, src.width), disc_radius=r)
    fs.info = _disc_info(t0, n_seen, a, S, r, fits, masked)
    fs.centres = (a["cx"], a["cy"])
    return fs, {"status": "ok"}


def _probe_disc(src, n_total: int, bayer) -> list[dict]:
    """Fit the limb on a few frames spread through the capture, each with how far the disc's centre
    sits from the lit part's centroid (dx, dy) and the luminance scale k."""
    from .. import disks
    probe_idx = sorted(set(np.linspace(0, max(n_total - 1, 0), min(DISC_PROBES, n_total)).astype(int).tolist()))
    fits = []
    for _i, fr in src.iter_frames(probe_idx):
        lum, k = _lum_of(fr, bayer)
        f = disks.fit_limb(lum)
        if f.get("ok"):
            m = (cv2.GaussianBlur(lum, (0, 0), 2.0) > f["sky"] + 0.3 * (f["level"] - f["sky"])).astype(np.uint8)
            mo = cv2.moments(m, binaryImage=True)
            if mo["m00"] > 0:
                f["dx"], f["dy"] = f["cx"] - mo["m10"] / mo["m00"], f["cy"] - mo["m01"] / mo["m00"]
                f["k"] = k
                fits.append(f)
    return fits


def _disc_model(fits: list[dict]) -> dict:
    """The disc from the probe fits: radius r (full-frame pixels), scale k, centre offset, sky, level
    and the lit threshold, with ri the radius in the luminance's pixels."""
    r = float(np.median([f["r"] for f in fits])) * fits[0]["k"]
    k = fits[0]["k"]
    dx, dy = float(np.median([f["dx"] for f in fits])), float(np.median([f["dy"] for f in fits]))
    sky = float(np.median([f["sky"] for f in fits]))
    level = float(np.median([f["level"] for f in fits]))
    thr = sky + 0.3 * (level - sky)
    return {"r": r, "k": k, "dx": dx, "dy": dy, "sky": sky, "thr": thr, "ri": r / k}


def _disc_crop_store(src, workdir, n_total: int, S: int) -> np.memmap:
    """The memory-mapped crops file in workdir, in the capture's native dtype."""
    shape = (n_total, S, S) if src.channels == 1 else (n_total, S, S, 3)
    dtype = np.uint8 if src.max_value <= 255 else np.uint16
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    return np.memmap(workdir / ("crops.u8" if dtype == np.uint8 else "crops.u16"), dtype=dtype, mode="w+",
                     shape=shape)


def _disc_frame_arrays(n_total: int) -> dict:
    """Per-frame results: crop corner, found, quality, level, saturated fraction, diameter, centre."""
    return {"x0": np.zeros(n_total, np.int32), "y0": np.zeros(n_total, np.int32), "ok": np.zeros(n_total, bool),
            "q": np.zeros(n_total, np.float32), "lvl": np.zeros(n_total, np.float32),
            "sat": np.zeros(n_total, np.float32), "dia": np.zeros(n_total, np.float32),
            "cx": np.full(n_total, np.nan), "cy": np.full(n_total, np.nan)}


def _disc_centre(lum: np.ndarray, disc: dict):
    """The disc's centre in full-frame pixels from the lit part's centroid, or None when too little is lit."""
    ri, k = disc["ri"], disc["k"]
    m = (cv2.GaussianBlur(lum, (0, 0), 2.0) > disc["thr"]).astype(np.uint8)
    mo = cv2.moments(m, binaryImage=True)
    if mo["m00"] < 0.05 * math.pi * ri * ri:
        return None
    return (mo["m10"] / mo["m00"] + disc["dx"]) * k, (mo["m01"] / mo["m00"] + disc["dy"]) * k


def _disc_crop(fr: np.ndarray, ox: int, oy: int, S: int):
    """The S x S crop at (ox, oy), edge pixels repeated past the frame, its rows and columns, and how
    much of it lies outside the frame."""
    rows = np.clip(np.arange(oy, oy + S), 0, fr.shape[0] - 1)
    cols = np.clip(np.arange(ox, ox + S), 0, fr.shape[1] - 1)
    crop = np.array(fr[np.ix_(rows, cols)])
    outside = float(np.mean((np.arange(oy, oy + S) < 0) | (np.arange(oy, oy + S) >= fr.shape[0]))
                    + np.mean((np.arange(ox, ox + S) < 0) | (np.arange(ox, ox + S) >= fr.shape[1])))
    return crop, rows, cols, outside


def _mask_disc_crop(crop, mask_fn, i: int, lum, fr, rows, cols) -> int:
    """Set the pixels mask_fn gives for this frame to the sky in its crop; 1 if a mask was applied."""
    if mask_fn is None:
        return 0
    mm = mask_fn(i, lum)
    if mm is None:
        return 0
    mk = cv2.resize(mm.astype(np.uint8), (fr.shape[1], fr.shape[0]), interpolation=cv2.INTER_NEAREST) \
        if mm.shape[:2] != fr.shape[:2] else mm.astype(np.uint8)
    mk = mk[np.ix_(rows, cols)].astype(bool)
    crop[mk] = 0
    return 1


def _record_disc_frame(a: dict, i: int, crop, inner, disc: dict, src, place) -> np.ndarray:
    """Grade frame i's crop on the disc's texture inside the limb and record its results; returns the
    inner-disc mask, kept for the next frame of the same size."""
    ox, oy, cx, cy, outside = place
    r, k, ri, thr = disc["r"], disc["k"], disc["ri"], disc["thr"]
    a["x0"][i], a["y0"][i] = ox, oy
    cl, kk = _lum_of(crop, src.bayer)
    if inner is None or inner.shape != cl.shape:
        hh, ww = cl.shape
        yy, xx = np.mgrid[0:hh, 0:ww]
        c0 = (hh - 1) / 2.0
        inner = ((xx - c0) ** 2 + (yy - c0) ** 2 < (0.85 * ri * k / kk) ** 2).astype(np.uint8)
    lit = inner & (cl > thr)
    lv = float(np.median(cl[lit > 0])) - disc["sky"] if lit.any() else 0.0
    a["q"][i] = gradient_energy(highpass(cl, SURFACE_HIGHPASS_PX) / max(lv, 1e-6), lit, sigma=1.0) if lv > 0 else 0.0
    a["lvl"][i] = lv
    a["sat"][i] = float(np.mean(crop >= src.max_value * 0.98))
    a["dia"][i] = 2 * r
    a["cx"][i], a["cy"][i] = cx, cy
    a["ok"][i] = outside < 0.15
    return inner


def _disc_times(src, n_total: int):
    """Each kept frame's time from the capture, or None when it has none or they can't be read."""
    times = None
    try:
        times = src.timestamps()
        if times is not None:
            times = np.asarray(times[:n_total], np.float64)
    except Exception:  # noqa: BLE001
        times = None
    return times


def _disc_info(t0: float, n_seen: int, a: dict, S: int, r: float, fits: list[dict], masked: int) -> dict:
    """The FrameSet's info for a disc capture."""
    ok = a["ok"]
    return {"extract_s": round(time.time() - t0, 1), "frames_read": n_seen, "frames_detected": int(ok.sum()),
            "crop_size": S, "disc_radius_px": round(r, 2), "disc_whole": bool(all(f.get("whole_disc") for f in fits)),
            "lit_fraction": round(float(np.median([f["lit_fraction"] for f in fits])), 4),
            "median_saturated_fraction": round(float(np.median(a["sat"][ok])), 4), "frames_masked": masked}


def fixed_pattern(sky_sum, sky_cnt, bayer):
    """The sensor's fixed pattern (a dark's job, from the light frames themselves): each pixel's mean
    over the frames in which it was sky, less its neighbourhood's (per colour of the Bayer pattern, so
    the colours' levels stay). Frames are aligned on the planet, so the pattern moves with each
    frame's position on the sensor; where the planet sat in every frame it can't be measured, and
    those pixels get values drawn from the measured ones (the same statistics, a stand-in), since what
    is needed there is how much it adds to the noise, not the pattern itself.
    Returns (pattern as float32 raw units, report) or (None, None) with too little sky."""
    n = float(sky_cnt.max())
    if n < 8:
        return None, None
    ok = sky_cnt >= FPN_MIN_SHARE * n
    if ok.mean() < 0.1:
        return None, None
    mean = np.where(ok, sky_sum / np.maximum(sky_cnt, 1), 0.0).astype(np.float32)
    out = np.zeros_like(mean)
    rng = np.random.default_rng(12345)
    phases = [(0, 0), (0, 1), (1, 0), (1, 1)] if bayer else [(0, 0)]
    step = 2 if bayer else 1
    for py, px in phases:
        m, o = mean[py::step, px::step], ok[py::step, px::step].astype(np.float32)
        local = cv2.blur(m * o, (9, 9)) / np.maximum(cv2.blur(o, (9, 9)), 1e-6)
        hp = np.where(o > 0, m - local, 0.0)
        known = hp[o > 0]
        if known.size:
            fill = rng.choice(known, size=int((o == 0).sum()))
            hp[o == 0] = fill
        out[py::step, px::step] = hp
    rms = float(np.std(out[ok]))
    out = np.clip(out, -5 * rms, 5 * rms)      # hot pixels are repaired in the frames (prepare), not noise
    rms = float(np.std(out[ok]))
    return out, {"measured_share": round(float(ok.mean()), 3), "rms_raw": round(rms, 3),
                 "frames": int(n)}


def fpn_frame(fs, i, as_cfa=False):
    """The fixed pattern under frame i's crop, as prepare() makes the frame (0..1 units, debayered;
    as_cfa: the mosaic itself), or None. Its stack, aligned like the frames, is the noise both
    half-stacks share."""
    if isinstance(fs, Pool):
        m, j = fs.locate(i)
        p = fpn_frame(fs.members[m], j, as_cfa)
        return None if p is None else fs.pad(m, p) * np.float32(fs.scale[m])
    f = getattr(fs, "fpn", None)
    if f is None:
        return None
    rows = np.clip(np.arange(fs.y0[i], fs.y0[i] + fs.size), 0, fs.frame_shape[0] - 1)
    cols = np.clip(np.arange(fs.x0[i], fs.x0[i] + fs.size), 0, fs.frame_shape[1] - 1)
    raw = f[np.ix_(rows, cols)].astype(np.float32) / fs.max_value
    if fs.bayer and not as_cfa:
        # debayered as the frames are (cv2 wants integers): offset and scaled into 16 bits and back
        k = 30000.0 / max(float(np.abs(raw).max()), 1e-9)
        u = np.clip(np.rint(raw * k + 32768.0), 0, 65535).astype(np.uint16)
        return (debayer(u, fs.bayer).astype(np.float32) - 32768.0) / k
    return raw


# ============================================================================ several captures pooled
_ARRAYS = ("x0", "y0", "ok", "quality", "level", "saturated", "diam_frames")


def save_frameset(fs, workdir, times=None):
    """Keep a capture's extracted frames for combining: its crops stay in `workdir` (the memmap
    extract wrote), the rest goes to frameset.npz. `times` (seconds, one per frame) replaces the
    capture's own when it has none (a raw AVI: from its start time and frame rate)."""
    workdir = Path(workdir)
    t = fs.times if fs.times is not None else times
    np.savez(workdir / "frameset.npz", **{k: getattr(fs, k) for k in _ARRAYS},
             times=np.zeros(0) if t is None else np.asarray(t, np.float64),
             master=np.zeros(0) if fs.master is None else fs.master,
             hot=np.zeros(0) if fs.hot is None else fs.hot,
             fpn=np.zeros(0) if getattr(fs, "fpn", None) is None else fs.fpn,
             surface=np.array(bool(getattr(fs, "surface", False))),
             flat=np.zeros(0) if getattr(fs, "flat", None) is None else fs.flat,
             pedestal=np.array(float(getattr(fs, "pedestal", 0.0))),
             meta=np.array([str(fs.path), fs.n, fs.size, fs.bayer or "", fs.channels, fs.max_value,
                            fs.diameter, fs.extent, fs.frame_shape[0], fs.frame_shape[1],
                            Path(fs.crops.filename).name, str(fs.crops.dtype)], dtype=object))
    return workdir / "frameset.npz"


def load_frameset(workdir):
    """A FrameSet saved by save_frameset, its crops opened read-only."""
    workdir = Path(workdir)
    with np.load(workdir / "frameset.npz", allow_pickle=True) as z:
        a = {k: z[k] for k in _ARRAYS}
        meta = list(z["meta"])
        times, master, hot = z["times"], z["master"], z["hot"]
        fpn = z["fpn"] if "fpn" in z.files else np.zeros(0)
        surface = bool(z["surface"]) if "surface" in z.files else False
        flat = z["flat"] if "flat" in z.files else np.zeros(0)
        pedestal = float(z["pedestal"]) if "pedestal" in z.files else 0.0
    path, n, size, bayer, ch, maxv, diam, ext, fh, fw, name, dt = meta
    n, size, ch = int(n), int(size), int(ch)
    shape = (n, size, size) if ch == 1 else (n, size, size, 3)
    crops = np.memmap(workdir / name, dtype=np.dtype(dt), mode="r", shape=shape)
    return FrameSet(path=path, n=n, size=size, bayer=bayer or None, channels=ch, max_value=int(maxv),
                    crops=crops, diameter=float(diam), extent=float(ext), frame_shape=(int(fh), int(fw)),
                    times=times if times.size else None, master=master if master.size else None,
                    hot=hot if hot.size else None, fpn=fpn if fpn.size else None, surface=surface,
                    flat=flat if flat.size else None, pedestal=pedestal, **a)


class _PooledCrops:
    """fs.crops of a Pool: member frames padded to the common size (raw, Bayer phase kept)."""

    def __init__(self, pool):
        self.pool = pool

    def __getitem__(self, i):
        m, j = self.pool.locate(i)
        return self.pool.pad(m, np.asarray(self.pool.members[m].crops[j]))

    def __len__(self):
        return self.pool.n


class Pool:
    """Several captures' frames as one FrameSet, for stack(): the frames of a night's captures of
    one planet at one image scale, chosen and aligned together. Each frame is calibrated with its
    own capture's dark (prepare) and padded to the largest crop. Members must share the colour
    pattern, channels and bit depth.

    Each capture's frame grades are divided by its own median: the grade (gradient energy) also
    rises with a capture's noise and falls with its brightness and image scale, so raw grades would
    favour the noisier capture, not the sharper frames. Divided, a frame is chosen for standing out
    in its own capture (a moment of good seeing), whichever capture it is in.

    The captures' exposures and gains may differ: each one's frames (and levels) are scaled to the
    brightest capture's median brightness (`scale`), so a short exposure isn't taken for a cloud. Scaled
    up, a short exposure's frames are noisier, so the stack weighs each capture's frames by the inverse
    square of their noise (`weight`, 1 for the least noisy one)."""

    def __init__(self, members):
        self.members = list(members)
        f0 = self.members[0]
        self.surface = _poolable(self.members)
        self.path = ";".join(f.path for f in self.members)
        self.size = max(f.size for f in self.members)
        self.bayer, self.channels, self.max_value = f0.bayer, f0.channels, f0.max_value
        self.offsets = np.cumsum([0] + [f.n for f in self.members])
        self.n = int(self.offsets[-1])
        for k in _ARRAYS:
            setattr(self, k, np.concatenate([np.asarray(getattr(f, k)) for f in self.members]))
        self.quality = np.concatenate([_relative_quality(f) for f in self.members])
        levels = np.array([_usual_level(f) for f in self.members])
        self.scale = np.where(levels > 0, levels.max() / np.maximum(levels, 1e-6), 1.0)
        self.level = np.concatenate([np.asarray(f.level, np.float32) * np.float32(k)
                                     for f, k in zip(self.members, self.scale, strict=True)])
        self.weight = _noise_weights(self.members)
        self.member_of = np.repeat(np.arange(len(self.members)), [f.n for f in self.members])
        self.times = (np.concatenate([f.times for f in self.members])
                      if all(f.times is not None for f in self.members) else None)
        w = np.array([max(int(f.ok.sum()), 1) for f in self.members], float)
        self.diameter = float(np.average([f.diameter for f in self.members], weights=w))
        self.extent = float(max(f.extent for f in self.members))
        self.frame_shape = f0.frame_shape
        self.master = self.hot = self.flat = None
        self.pedestal = 0.0
        self.crops = _PooledCrops(self)
        self.info = {}

    def locate(self, i):
        m = int(self.member_of[i])
        return m, int(i - self.offsets[m])

    def pad(self, m, img):
        d = self.size - self.members[m].size
        if d <= 0:
            return img
        top = (d // 2) & ~1                   # even: the Bayer phase is kept
        p = [(top, d - top), (top, d - top)] + [(0, 0)] * (img.ndim - 2)
        return np.pad(img, p, mode="reflect")


def _poolable(members: list) -> bool:
    """Whether these captures are close-ups (surface) rather than whole discs; a ValueError when they can't be
    pooled."""
    if len({(f.bayer, f.channels, f.max_value) for f in members}) > 1:
        raise ValueError("captures with different colour pattern or bit depth can't be pooled")
    surface = {bool(getattr(f, "surface", False)) for f in members}
    if len(surface) > 1:
        raise ValueError("close-ups (surface) and whole discs can't be pooled")
    return surface.pop()


def _usable(fs):
    return np.nonzero(np.asarray(fs.ok) & (np.asarray(fs.quality) > 0))[0]


def _relative_quality(fs) -> np.ndarray:
    """A capture's frame grades divided by their median over its usable frames (Pool says why)."""
    good = np.asarray(fs.quality)[_usable(fs)]
    return np.asarray(fs.quality, np.float32) / (float(np.median(good)) if len(good) else 1.0)


def _usual_level(fs) -> float:
    """A capture's median brightness (raw units above the background); 0 with no usable frame."""
    idx = _usable(fs)
    return float(np.median(np.asarray(fs.level)[idx])) if len(idx) else 0.0


NOISE_KERNEL = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)


def _relative_noise(fs, n=15) -> float | None:
    """The noise of a capture's single frames on the target, as a share of its brightness: the median over
    `n` frames spread through it. Measured with the difference of two Laplacians, which takes out brightness,
    slopes and curves, so the target's own detail hardly counts. None when it can't be measured."""
    idx = _usable(fs)
    level = _usual_level(fs) / fs.max_value
    if not len(idx) or level <= 0 or fs.crops is None:
        return None
    out = []
    for i in idx[np.linspace(0, len(idx) - 1, min(n, len(idx))).astype(int)]:
        lu = to_lum(prepare(fs, int(i)))
        on = disc_mask(lu, dilate=0) > 0
        if on.sum() >= 50:
            fine = cv2.filter2D(lu, cv2.CV_32F, NOISE_KERNEL)[on]
            out.append(1.4826 / 6.0 * float(np.median(np.abs(fine))) / level)
    return float(np.median(out)) if out else None


POOL_MIN_SHARE = 0.05         # a pooled capture whose frames would add less of the pool's weight is left out
POOL_REFERENCE_WEIGHT = 0.5   # the reference comes from captures with at least this share of the best weight


def _noise_weights(members) -> np.ndarray:
    """Each capture's weight in a pooled stack, (least noise / its noise) squared, which gives the least
    noise in the mean; all 1 when a capture's noise can't be measured."""
    noise = [_relative_noise(f) for f in members]
    if any(x is None or x <= 0 for x in noise):
        return np.ones(len(members))
    a = np.array(noise)
    return (a.min() / a) ** 2


# ============================================================================ frame preparation
def prepare(fs, i, as_cfa=False):
    """Calibrated float32 frame (0..1). Debayered BGR unless as_cfa (then CFA float, single plane)."""
    if isinstance(fs, Pool):
        m, j = fs.locate(i)
        return fs.pad(m, prepare(fs.members[m], j, as_cfa)) * np.float32(fs.scale[m])
    raw = np.asarray(fs.crops[i])
    flat = getattr(fs, "flat", None)
    if flat is not None:
        return _prepare_flat(fs, i, raw, flat, as_cfa)
    if fs.master is not None or fs.hot is not None:
        rows = np.clip(np.arange(fs.y0[i], fs.y0[i] + fs.size), 0, fs.frame_shape[0] - 1)
        cols = np.clip(np.arange(fs.x0[i], fs.x0[i] + fs.size), 0, fs.frame_shape[1] - 1)
        if fs.hot is not None:
            raw = fix_hot_pixels(raw, fs.hot[np.ix_(rows, cols)], fs.bayer)
        if fs.master is not None:
            raw = np.clip(raw.astype(np.float32) - fs.master[np.ix_(rows, cols)], 0, None)
    scale = 1.0 / fs.max_value
    if fs.bayer and not as_cfa:
        if raw.dtype not in (np.uint8, np.uint16):
            raw = np.clip(raw, 0, fs.max_value).astype(np.uint16 if fs.max_value > 255 else np.uint8)
        return debayer(raw, fs.bayer).astype(np.float32) * scale
    return raw.astype(np.float32) * scale


# a flat-fielded frame is float; debayering wants integers: 16 bits, as the frames without a flat
# (truncated alike, so a flat of ones changes nothing), 8-bit frames scaled up 256 times first so
# the division's fractions aren't lost. Clipped at 16 bits, not the full scale: a corner the flat
# brightens may pass it.


def _prepare_flat(fs, i, raw, flat, as_cfa):
    rows = np.clip(np.arange(fs.y0[i], fs.y0[i] + fs.size), 0, fs.frame_shape[0] - 1)
    cols = np.clip(np.arange(fs.x0[i], fs.x0[i] + fs.size), 0, fs.frame_shape[1] - 1)
    at = np.ix_(rows, cols)
    if fs.hot is not None:
        raw = fix_hot_pixels(raw, fs.hot[at], fs.bayer)
    raw = raw.astype(np.float32)
    if fs.master is not None:
        raw = raw - fs.master[at]
    elif getattr(fs, "pedestal", 0.0):
        raw = raw - np.float32(fs.pedestal)
    f = flat[at]
    raw = np.clip(raw, 0, None) / (f[..., None] if raw.ndim == 3 and f.ndim == 2 else f)
    scale = 1.0 / fs.max_value
    if fs.bayer and not as_cfa:
        k = 256.0 if fs.max_value <= 255 else 1.0
        u = np.clip(raw * k, 0, 65535).astype(np.uint16)
        return debayer(u, fs.bayer).astype(np.float32) * (scale / k)
    return raw * scale


# ============================================================================ helpers
# stack.keep_fraction "auto": the share of frames each point keeps. By the frame count, and raised to
# EVEN_KEEP when the seeing was even through the capture: the frames' grades (sharpness) spread little,
# measured as the 90th over the 10th percentile. On real raw videos that spread is 1.06-1.12
# (1.14-1.16 on AVIs); in the truth test calibrated to them, any share from 25 to 80 %
# held the planet equally well (within +-0.01, less than seed to seed), 10 % and 100 % worse, and more
# frames make a smoother stack. Between EVEN_SPREAD and UNEVEN_SPREAD the share goes over linearly.
EVEN_KEEP = 0.5
EVEN_SPREAD = 1.12
UNEVEN_SPREAD = 1.16


def keep_share(value):
    """stack.keep_fraction as a share 0-1, or None for "auto": 0.5, 50 and "50%" are all half."""
    if value in (None, "auto"):
        return None
    v = str(value).strip()
    pct = v.endswith("%")
    try:
        f = float(v.rstrip("%").strip())
    except ValueError:
        raise ValueError(f"stack.keep_fraction must be 'auto', a share 0-1 or a percentage, got {value!r}") from None
    if pct or f > 1:
        f /= 100.0
    if not 0 < f <= 1:
        raise ValueError(f"stack.keep_fraction must be above 0 and at most 1 (100 %), got {value!r}")
    return f


BEST_SER = "best_frames.ser"


def best_frame_indices(fs, setting) -> tuple[np.ndarray, int]:
    """The frames stack.best_frames asks for (see discconfig.best_frames): the best graded of the
    usable frames, in time order; and how many were usable."""
    from .discconfig import best_frames
    want = best_frames(setting)
    valid = np.nonzero(np.asarray(fs.ok) & (np.asarray(fs.quality) > 0))[0]
    if want is None or valid.size == 0:
        return np.zeros(0, int), int(valid.size)
    kind, v = want
    n = int(round(valid.size * v)) if kind == "share" else int(v)
    n = min(max(n, 1), valid.size)
    best = valid[np.argsort(-np.asarray(fs.quality)[valid], kind="stable")[:n]]
    return np.sort(best), int(valid.size)


def write_best_ser(fs, path, setting, instrument="", times=None, tool="astrocore") -> dict | None:
    """stack.best_frames: the best frames, cropped and centred on the disc as Stage A followed it,
    calibrated (dark, hot pixels, flat) but not debayered, in time order, with each frame's timestamp
    when the capture has them (fs.times, else `times`), written as a SER for other stackers (AutoStakkert,
    RegiStax) and WinJUPOS. None when the setting is off; else {"file", "frames", "of", "timestamps"}."""
    idx, usable = best_frame_indices(fs, setting)
    if idx.size == 0:
        return None
    t = fs.times if fs.times is not None else times
    t = None if t is None or len(t) < fs.n else np.asarray(t, np.float64)[idx]
    dtype = np.uint16 if fs.max_value > 255 else np.uint8

    def frames():
        for i in idx:
            a = prepare(fs, int(i), as_cfa=True)
            yield np.clip(np.rint(a * fs.max_value), 0, fs.max_value).astype(dtype)

    from .sources import write_ser
    p, n = write_ser(path, frames(), bayer=fs.bayer, instrument=instrument or "", times=t, observer=tool)
    return {"file": Path(p).name, "frames": int(n), "of": usable, "timestamps": t is not None}


def grade_spread(q):
    """How unevenly the frames' grades spread: their 90th percentile over their 10th (1: all alike)."""
    q = np.asarray(q, np.float64)
    q = q[np.isfinite(q) & (q > 0)]
    if len(q) < 10:
        return None
    lo = float(np.percentile(q, 10))
    return float(np.percentile(q, 90)) / lo if lo > 0 else None


def _auto_keep(n, spread=None):
    """The automatic share: by the frame count, raised towards EVEN_KEEP when the seeing was even."""
    f = 0.5 if n < 300 else (0.35 if n < 1000 else 0.25)
    if spread is None or f >= EVEN_KEEP:
        return f
    w = float(np.clip((UNEVEN_SPREAD - spread) / (UNEVEN_SPREAD - EVEN_SPREAD), 0.0, 1.0))
    return f + w * (EVEN_KEEP - f)


def _ap_grid_surface(ref_hp, mask, ap):
    """A close-up's alignment-point centres: over the region in mask, where the high-passed
    reference's texture is at least SURFACE_AP_CONTRAST of the median patch's (a featureless mare,
    a terminator's shadow, the sky past an arc of the limb are left out). Relative, as a close-up
    has no sky to measure the noise on, and two frames' difference holds the seeing's warp too."""
    h, w = ref_hp.shape
    half = ap // 2
    er = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, half // 2) | 1,) * 2))
    step = max(4, ap // 2)
    cand = [(cx, cy, float(ref_hp[cy - half:cy + half, cx - half:cx + half].std()))
            for cy in range(half, h - half + 1, step) for cx in range(half, w - half + 1, step) if er[cy, cx]]
    if not cand:
        return []
    med = float(np.median([c[2] for c in cand]))
    return [(cx, cy) for cx, cy, sd in cand if sd >= SURFACE_AP_CONTRAST * med]


def _ap_grid(ref_lum, mask, ap):
    """Alignment-point centres on the planet with enough local contrast."""
    h, w = ref_lum.shape
    half = ap // 2
    er = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, half // 2) | 1,) * 2))
    pts = []
    step = max(4, ap // 2)
    _, noise = robust_bg_noise(ref_lum[mask == 0]) if (mask == 0).any() else (0, 1e-3)
    for cy in range(half, h - half + 1, step):
        for cx in range(half, w - half + 1, step):
            if not er[cy, cx]:
                continue
            patch = ref_lum[cy - half:cy + half, cx - half:cx + half]
            if patch.std() < 3 * noise:
                continue
            pts.append((cx, cy))
    return pts


class _PointMaps:
    """The alignment points' weights over the crop: at each point a Gaussian, 1 at the point. spread(values) is
    the picture of all of them, each times its point's value, added up.

    A Gaussian is a factor for the column times a factor for the row, and the points lie on a grid (with gaps),
    so the sum is two small matrix products. No map is kept for a point: they would take 21 GB for the 1,100
    points of a disc 1,900 px across (#977)."""

    def __init__(self, shape, pts, sigma: float):
        h, w = shape
        x, y = np.asarray(pts, np.float64).T
        cols, self.ix = np.unique(x, return_inverse=True)
        rows, self.iy = np.unique(y, return_inverse=True)
        self.across = np.exp(-(np.arange(w) - cols[:, None]) ** 2 / (2 * sigma * sigma))        # grid column, x
        self.down = np.exp(-(np.arange(h) - rows[:, None]) ** 2 / (2 * sigma * sigma)).T        # y, grid row

    def spread(self, values) -> np.ndarray:
        grid = np.zeros((self.down.shape[1], self.across.shape[0]))
        grid[self.iy, self.ix] = values
        return (self.down @ (grid @ self.across)).astype(np.float32)


def typical_frames(fs, idx):
    """Which of the frames `idx` (a mask over them) look like the rest of the capture: the target's size
    within 20 % of the median, and its brightness 0.4 to 2.5 times the median. A blob taken for a planet
    that had left the frame, or half a planet at its edge, can have a far higher grade than any whole
    frame, so this comes before choosing frames by their grade. On a close-up only the brightness counts
    (there is no disc to measure)."""
    idx = np.asarray(idx, int)
    if len(idx) == 0:
        return np.zeros(0, bool)
    lv = fs.level[idx]
    ml = float(np.median(lv))
    good = (lv > 0.4 * ml) & (lv < 2.5 * ml)
    if not getattr(fs, "surface", False):
        d = fs.diam_frames[idx]
        good &= np.abs(d / max(float(np.median(d)), 1e-6) - 1) < 0.2
    return good


def _sanity(fs, valid, log):
    """Reject corrupted / partial / mis-detected frames that would otherwise grade as 'sharp'.

    * planet size more than 20% off the median
    * brightness outside 0.4x..2.5x the median
    * low correlation with a robust template (median of frames spread through the capture)
    """
    keep = valid.copy()
    good = typical_frames(fs, valid)
    if getattr(fs, "surface", False):
        # a close-up: no disc to measure, and its texture moves with the seeing, so a template of
        # the frames is no test; only the brightness (a cloud, a frame cut short)
        rej = int((~good).sum())
        if rej:
            log(f"    rejected {rej} abnormal frames (brightness outliers)")
        return keep[good], rej

    def small(i):
        raw = np.asarray(fs.crops[i])
        lu = superpixel_lum(raw) if fs.bayer else to_lum(raw)
        lu = cv2.GaussianBlur(lu, (0, 0), 2.0)
        lu = lu - lu.mean()
        return lu / (np.linalg.norm(lu) + 1e-9)

    cand = valid[good]
    if len(cand) >= 5:
        pick = cand[np.linspace(0, len(cand) - 1, min(31, len(cand))).astype(int)]
        tmpl = np.median(np.stack([small(i) for i in pick]), 0)
        tmpl = tmpl - tmpl.mean()
        tmpl /= np.linalg.norm(tmpl) + 1e-9
        ncc = np.array([float((small(i) * tmpl).sum()) for i in valid], np.float32)
        med = float(np.median(ncc))
        mad = float(np.median(np.abs(ncc - med))) * 1.4826 + 1e-3
        good &= ncc > max(0.3, med - 6 * mad)
    rej = int((~good).sum())
    if rej:
        log(f"    rejected {rej} abnormal frames (size/brightness/shape outliers)")
    return keep[good], rej


# ============================================================================ Stage B
# alignment points (each part of the disc aligned on its own) from this disc size up; below it the
# whole disc is aligned as one. Was 90 px; on real 60-80 px Jupiter captures they lowered the stack's
# fine-scale noise 1.3-2.4x and raised its detail about 10 %
LOCAL_ALIGN_MIN_PX = 60
NOISE_FLOOR = True          # alignment points: the noise image at least the whole-aligned frames' (stack())
# alignment points on Bayer frames, with stack.split_alignment: the frame's 2x2 Bayer blocks split like a
# chessboard, and each half stacked with the shifts (the whole disc's and each point's) and the choice of
# frames measured on the other half, so no frame's noise moves itself (stack()). Off by default: in the
# truth test it made the noise image honest (the stack's true noise matched it at every scale) but the
# stack slightly softer (shifts measured on half the light), 0.01-0.03 more error than the noise floor
SPLIT_ALIGN = None          # None: stack.split_alignment decides; True / False override it (tests)
SPLIT_SIGMA = 0.8           # the halves' gaps filled by a Gaussian of this many blocks
SPLIT_REF_BLUR = 1.7        # px: the reference blurred alike (2x2 binning, the fill, the upsampling)
# split: each shift is measured twice, on independent halves of the light, so how much of its
# frame-to-frame spread is the seeing and how much the measurement's noise is known for this capture
# (stack.split_shrink in the report). SPLIT_SHRINK: the shifts taken towards their mean by the Wiener
# factor (seeing / (seeing + noise)), point by point. Off: in the truth test it made every capture
# slightly worse (0.002-0.014 more error), and on a real capture at 19 frames/s the seeing's shifts
# hardly carry from one frame to the next (whole disc +0.12, points +0.24 at one frame), so neither a
# model across the frames nor one across the disc wins the split's precision back
SPLIT_SHRINK = False
# surface (a close-up, no whole disc): the frames are registered with the scales above this removed
# (vignetting, limb darkening, an uneven solar filter stay put on the sensor while the texture moves)
SURFACE_HIGHPASS_PX = 5.0
SURFACE_AP_DIV = 8          # alignment points: the crop's size over this (32 to 96 px), "auto"
SURFACE_BORDER = 0.06       # of the crop, kept clear of alignment points: the seeing uncovers it
SURFACE_AP_CONTRAST = 0.3   # an alignment point's texture against the median patch's, at least


def _shrink(a, b, ok=None):
    """Two independent measurements a, b (frames, ..., 2) of the same shifts: each pulled towards its
    mean over the frames by the Wiener factor, per entry of `...`. Returns (a, b, factor, seeing rms,
    noise rms of one measurement)."""
    w = np.ones(a.shape[:-1], bool) if ok is None else ok
    n = np.maximum(w.sum(0), 1)[..., None]
    wa = np.where(w[..., None], a, 0.0)
    wb = np.where(w[..., None], b, 0.0)
    ma, mb = wa.sum(0) / n, wb.sum(0) / n
    da, db = np.where(w[..., None], a - ma, 0.0), np.where(w[..., None], b - mb, 0.0)
    seeing = np.maximum((da * db).sum(0).sum(-1) / (2 * n[..., 0]), 0.0)           # per entry, per axis
    noise = ((da - db) ** 2).sum(0).sum(-1) / (4 * n[..., 0])
    f = seeing / np.maximum(seeing + noise, 1e-12)
    a = ma + f[..., None] * (a - ma)
    b = mb + f[..., None] * (b - mb)
    return a, b, f, np.sqrt(seeing), np.sqrt(noise)


def _split_lums(cfa):
    """The brightness of a Bayer frame (CFA plane) from each half of its 2x2 blocks, chessboard-wise:
    (from the blocks whose column + row is even, from the odd), each the frame's size, the other
    half's blocks filled from their neighbours. Their noise is independent of each other's."""
    S0, S1 = cfa.shape
    sp = superpixel_lum(cfa)
    hb, wb = sp.shape
    par = ((np.arange(hb)[:, None] + np.arange(wb)[None, :]) & 1) == 0
    out = []
    for m in (par, ~par):
        w = m.astype(np.float32)
        num = cv2.GaussianBlur(sp * w, (0, 0), SPLIT_SIGMA)
        den = cv2.GaussianBlur(w, (0, 0), SPLIT_SIGMA)
        img = cv2.resize(num / np.maximum(den, 1e-6), (2 * wb, 2 * hb), interpolation=cv2.INTER_LINEAR)
        if img.shape != (S0, S1):
            img = cv2.copyMakeBorder(img, 0, S0 - img.shape[0], 0, S1 - img.shape[1], cv2.BORDER_REPLICATE)
        out.append(img.astype(np.float32))
    return out


def _split_parity(S):
    """True where a pixel's 2x2 Bayer block is in the even half of the chessboard (_split_lums)."""
    b = np.arange(S) // 2
    return ((b[:, None] + b[None, :]) & 1) == 0


def _drizzle_plan(as_cfa, fs, sc):
    """Drizzle and local-alignment decisions."""
    # ---- drizzle / local alignment decisions
    dz = sc["drizzle"]
    if dz in (None, "auto"):
        # the camera's own resolution: at 1.5x the finish's sharpening, fitted to stacks at the
        # camera's resolution, reaches finer scales than the detail there and brings out mottling
        # (seen on real Jupiter captures); drizzle stays available as a setting
        dz = 1.0
    dz = float(dz)
    use_bayer_drizzle = as_cfa and dz > 1.0
    la = sc["local_align"]
    surface = bool(getattr(fs, "surface", False))
    hp = SURFACE_HIGHPASS_PX if surface else None
    local = (surface or fs.diameter >= LOCAL_ALIGN_MIN_PX) if la in (None, "auto", True) and la != "force" else False
    if la == "force":
        local = True
    if la is False:
        local = False
    split = bool(local and as_cfa and (sc.get("split_alignment", False) if SPLIT_ALIGN is None else SPLIT_ALIGN))
    splat = use_bayer_drizzle or split          # each Bayer sample placed on its own (drizzle at x1 when split)
    return dz, hp, local, splat, split, surface, use_bayer_drizzle


SIGNAL_FRAMES, SIGNAL_SIDE = 12, 512     # at most this many frames, and px of their middle, tell signal from noise


def _frame_signal(aligned, hp, surface):
    """align.signal_weight of the reference's frames, registered on each other: which scales of one frame are
    signal, on the target (a close-up: the whole crop)."""
    h, w = aligned[0].shape
    y, x = max(0, (h - SIGNAL_SIDE) // 2), max(0, (w - SIGNAL_SIDE) // 2)
    part = [a[y:h - y, x:w - x] for a in aligned[:SIGNAL_FRAMES]]
    if hp:
        part = [highpass(a, hp) for a in part]
    return signal_weight(part, None if surface else disc_mask(sum(part) / len(part), rel=0.12, dilate=0))


def _pool_shares(fs, idx, log):
    """A pool's frames without the captures that would add under POOL_MIN_SHARE of its weight (their frames'
    noise weights against all of them): so much noisier than the others that they'd bring more noise into
    the choosing and aligning than signal into the stack. (frames, the captures left out)"""
    if not isinstance(fs, Pool) or len(idx) == 0:
        return idx, []
    m = fs.member_of[idx]
    w = np.bincount(m, weights=fs.weight[m], minlength=len(fs.members))
    share = w / max(float(w.sum()), 1e-12)
    out = [k for k in range(len(fs.members)) if 0 < share[k] < POOL_MIN_SHARE]
    if not out or len(out) == int((share > 0).sum()):
        return idx, []
    for k in out:
        log(f"    {Path(fs.members[k].path).name}: left out, its frames would add {share[k]:.0%} of the pooled "
            f"weight (they are {1 / max(fs.weight[k], 1e-9) ** 0.5:.1f} times as noisy as the cleanest capture's)")
    return idx[~np.isin(m, out)], out


def _reference_order(fs, order):
    """The frames the reference may come from: in a pool, those of the captures with at least half the best
    one's weight, so a scaled-up capture's noise isn't in what every frame is aligned to (#1054)."""
    if not isinstance(fs, Pool) or len(order) == 0:
        return order
    w = fs.weight[fs.member_of[order]]
    keep = order[w >= POOL_REFERENCE_WEIGHT * float(w.max())]
    return keep if len(keep) >= 3 else order


def _reference(fs, hp, keep_n, order, sc, surface):
    """The reference from the best frames, the region for the alignment points, and how much each scale of
    a frame counts when its shifts are measured (_frame_signal)."""
    # ---- reference from the best frames (in a pool, of its cleaner captures)
    order = _reference_order(fs, order)
    nref = int(min(sc["reference_frames"], max(3, keep_n // 4), len(order)))
    best = order[:nref]
    imgs = [prepare(fs, i) for i in best]
    lums = [to_lum(im) for im in imgs]
    ref_l = lums[0]
    weight = None
    for _it in range(2):
        reg = Registrar(ref_l, highpass=hp, weight=weight)
        acc = np.zeros_like(imgs[0])
        aligned = []
        for im, lu in zip(imgs, lums, strict=True):
            dx, dy, _ = reg.shift(lu)
            acc += translate(im, dx, dy)
            aligned.append(translate(lu, dx, dy))
        ref_img = acc / len(imgs)
        ref_l = sum(aligned) / len(imgs)
        weight = _frame_signal(aligned, hp, surface)
    ap = sc["ap_size"]
    if ap in (None, "auto"):
        ap = even(np.clip(fs.size / SURFACE_AP_DIV, 32, 96)) if surface else even(np.clip(fs.diameter / 5.0, 24, 96))
    ap = int(ap)
    if surface:
        # a close-up: no disc to centre; the alignment points' region is the frame, a border aside
        b = max(2, int(round(SURFACE_BORDER * fs.size)))
        mask = np.zeros(ref_l.shape, np.uint8)
        mask[b:-b, b:-b] = 1
    elif getattr(fs, "disc_radius", None):
        # a large disc (extract_disc): centred on its limb, the alignment points inside the limb
        from .. import disks as _disks
        r0 = float(fs.disc_radius)
        lf = _disks.fit_limb(ref_l, r_range=(0.8 * r0, 1.2 * r0))
        if lf.get("ok"):
            cdx, cdy = lf["cx"] - (fs.size - 1) / 2, lf["cy"] - (fs.size - 1) / 2
            ref_l = translate(ref_l, cdx, cdy)
            ref_img = translate(ref_img, cdx, cdy)
            r0 = lf["r"]
        yy, xx = np.mgrid[0:fs.size, 0:fs.size]
        c0 = (fs.size - 1) / 2
        mask = (((xx - c0) ** 2 + (yy - c0) ** 2) < (0.97 * r0) ** 2).astype(np.uint8)
        lit = ref_l > np.percentile(ref_l, 1.0) + 0.3 * (np.percentile(ref_l, 99.5) - np.percentile(ref_l, 1.0))
        mask &= lit.astype(np.uint8)                   # a crescent: the lit part only
    else:
        # centre the planet in the reference
        m0 = disc_mask(ref_l, rel=0.15, dilate=0)
        ys, xs = np.nonzero(m0)
        if len(xs):
            w8 = np.clip(ref_l[ys, xs], 0, None)
            cdx = float((xs * w8).sum() / w8.sum()) - (fs.size - 1) / 2
            cdy = float((ys * w8).sum() / w8.sum()) - (fs.size - 1) / 2
            ref_l = translate(ref_l, cdx, cdy)
            ref_img = translate(ref_img, cdx, cdy)
        mask = disc_mask(ref_l, rel=0.12, dilate=2)
    ref_level = float(np.median(ref_l[mask > 0])) if mask.any() else float(ref_l.max())
    best_single = imgs[0]
    del imgs, lums, aligned
    return ap, best_single, mask, ref_img, ref_l, ref_level, weight


def _alignment_points(ap, dz, hp, keep_n, local, log, mask, n, pre_n, ref_l, splat, split, surface,
                      use_bayer_drizzle, weight=None):
    """The alignment points and their registrars."""
    # ---- alignment points
    if local:
        pts = _ap_grid_surface(highpass(ref_l, hp), mask, ap) if surface else _ap_grid(ref_l, mask, ap)
    else:
        pts = []
    if local and len(pts) < 4:
        local, pts = False, []
        split = False
        splat = use_bayer_drizzle
    regs = []
    if local:
        half = ap // 2
        ref_m = cv2.GaussianBlur(ref_l, (0, 0), SPLIT_REF_BLUR) if split else ref_l
        for (cx, cy) in pts:
            regs.append(Registrar(ref_m[cy - half:cy + half, cx - half:cx + half], highpass=hp, weight=weight))
    log(f"    {n} candidate frames -> preselect {pre_n}, keep {keep_n} per point; "
        f"{'surface detail, ' if surface else ''}"
        f"{'%d alignment points (%dpx)' % (len(pts), ap) if local else 'global alignment'}; "
        f"{'Bayer drizzle' if use_bayer_drizzle else 'resample'} x{dz:g}")
    return local, pts, regs, splat, split


class _MemmapRef:
    """A FrameSet's crops (a memmap on disk) by file name, for a worker process: opened there,
    read-only, so the frames are never copied into the worker."""

    def __init__(self, mm):
        self.filename, self.dtype, self.shape, self.offset = mm.filename, mm.dtype, mm.shape, mm.offset
        self._mm = None

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_mm"} | {"_mm": None}

    def __getitem__(self, i):
        if self._mm is None:
            self._mm = np.memmap(self.filename, dtype=self.dtype, mode="r", shape=self.shape, offset=self.offset)
        return self._mm[i]

    def __len__(self):
        return self.shape[0]


def _portable(fs):
    """`fs` (a FrameSet or a Pool) as it can be sent to a worker process without its frames: the
    crops by their file. None when a crop array isn't a file on disk (it would be copied)."""
    import copy
    import dataclasses
    if isinstance(fs, Pool):
        members = [_portable(m) for m in fs.members]
        if any(m is None for m in members):
            return None
        out = copy.copy(fs)
        out.members = members
        out.crops = _PooledCrops(out)
        return out
    if not isinstance(fs.crops, np.memmap) or not fs.crops.filename:
        return None
    return dataclasses.replace(fs, crops=_MemmapRef(fs.crops), info={})


MEASURE_SHARE: int | None = None    # in a process that works on one of several captures (lucky.sidebyside): how
                                    # many processes this capture may measure its frames with
MEASURE_BYTES_PER_PX = 60           # a measuring process's memory above Python's own, bytes per pixel of the crop
MEASURE_MIN_FRAMES = 200   # fewer preselected frames than this: measured in this process (starting workers costs more)


def measure_bytes(side: int) -> float:
    """The memory of a process that measures frames whose crop is `side` pixels wide."""
    from .. import resources
    return resources.OVERHEAD + MEASURE_BYTES_PER_PX * side * side


def measure_workers(setting, n_frames: int, side: int = 0) -> int:
    """How many processes measure a capture's frames (stack.measure_workers, #133): a number, or
    "auto": as many as the processor and the free memory allow, leaving some of both (astrocore.resources), but
    one for a short capture. Captures processed side by side each get their share (MEASURE_SHARE); any other
    worker process measures on its own."""
    import multiprocessing

    from .. import resources
    if setting not in (None, "", "auto"):
        return max(1, int(float(setting)))
    if n_frames < MEASURE_MIN_FRAMES:
        return 1
    if MEASURE_SHARE is not None:
        return MEASURE_SHARE
    if multiprocessing.parent_process() is not None:
        return 1
    return resources.plan("measure", 0, cap=math.ceil(n_frames / MEASURE_CHUNK), worker_bytes=measure_bytes(side))


MEASURE_CHUNK = 25         # frames a worker measures at a time
_MS: dict = {}             # a measuring worker's state (_measure_init)


def _measure_frame(st, k):
    """Frame k of the preselected ones (st["pre"][k]): its whole-disc shift and quality, then at each
    alignment point its shift, whether that held, and its sharpness (and each half's, split).
    Returns (gshift, gq, gsplit, lshift, lshift2, lq, lq2, lok); the split ones None without split."""
    fs, pts, ap, local, split = st["fs"], st["pts"], st["ap"], st["local"], st["split"]
    gref, gref_m, regs = st["gref"], st["gref_m"], st["regs"]
    i = st["pre"][k]
    m = len(pts)
    gsplit = np.zeros((2, 2), np.float32) if split else None
    lshift = np.zeros((m, 2), np.float32)
    lshift2 = np.zeros((m, 2), np.float32) if split else None
    lq = np.zeros(m, np.float32)
    lq2 = np.zeros(m, np.float32) if split else None
    lok = np.zeros(m, bool)
    lu = to_lum(prepare(fs, i))
    dx, dy, qq = gref.shift(lu)
    ddx, ddy, qq = gref.shift(translate(lu, dx, dy))
    gshift = np.array((dx + ddx, dy + ddy), np.float32)
    if local:
        al = translate(lu, *gshift)
        lvl = max(float(fs.level[i]) / fs.max_value, 1e-6)
        half = ap // 2
        if split:
            als = []
            for h_, x in enumerate(_split_lums(prepare(fs, i, as_cfa=True))):
                dx, dy, _ = gref_m.shift(x)
                ddx, ddy, _ = gref_m.shift(translate(x, dx, dy))
                gsplit[h_] = (dx + ddx, dy + ddy)
                als.append(translate(x, *gsplit[h_]))
        for j, (cx, cy) in enumerate(pts):
            patch = al[cy - half:cy + half, cx - half:cx + half]
            if split:
                sx, sy, r = regs[j].shift(als[0][cy - half:cy + half, cx - half:cx + half])
                sx2, sy2, r2 = regs[j].shift(als[1][cy - half:cy + half, cx - half:cx + half])
                lshift2[j] = (sx2, sy2)
                ok2 = (abs(sx2) < ap / 4) and (abs(sy2) < ap / 4) and r2 > 4.0
            else:
                sx, sy, r = regs[j].shift(patch)
                ok2 = True
            lshift[j] = (sx, sy)
            lok[j] = (abs(sx) < ap / 4) and (abs(sy) < ap / 4) and r > 4.0 and ok2
            if split:      # each half's sharpness too, to choose the other half's frames by
                lq[j] = gradient_energy(als[0][cy - half:cy + half, cx - half:cx + half] / lvl, None, sigma=1.0)
                lq2[j] = gradient_energy(als[1][cy - half:cy + half, cx - half:cx + half] / lvl, None, sigma=1.0)
            else:
                lq[j] = gradient_energy(patch / lvl, None, sigma=1.0)
    return gshift, np.float32(qq), gsplit, lshift, lshift2, lq, lq2, lok


_ONE_THREAD = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
               "NUMEXPR_NUM_THREADS")


@contextlib.contextmanager
def _one_thread_each():
    """Worker processes started inside this block run their maths libraries on one thread each: the
    workers already share the cores, and the libraries' own threads (OpenBLAS's, for the small matrix
    products of the shift measurement) then only wait on each other. A started process reads these
    when it loads numpy, so they are set here, for the processes the block starts, and put back."""
    old = {k: os.environ.get(k) for k in _ONE_THREAD}
    os.environ.update({k: "1" for k in _ONE_THREAD})
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _measure_init(st):
    cv2.setNumThreads(1)        # the worker processes share the cores: OpenCV's own threads would crowd them
    _MS.clear()
    _MS.update(st)


def _measure_chunk(ks):
    return [(k, _measure_frame(_MS, k)) for k in ks]


def _measure_all(st, n, workers, progress):
    """(k, result) for every frame k < n: in this process, or `workers` processes (astrocore.workers),
    MEASURE_CHUNK frames at a time. The same code measures each frame either way, so the results are
    the same."""
    if workers > 1 and n > MEASURE_CHUNK:
        portable = _portable(st["fs"])
        if portable is not None:
            from .. import workers as _workers
            chunks = [range(a, min(a + MEASURE_CHUNK, n)) for a in range(0, n, MEASURE_CHUNK)]
            done = 0
            with _one_thread_each(), _workers.pool(max_workers=min(workers, len(chunks)),
                                                    initializer=_measure_init, initargs=({**st, "fs": portable},),
                                                    start="spawn") as ex:
                for res in ex.map(_measure_chunk, chunks):
                    yield from res
                    if progress:
                        progress(done, n)
                    done += len(res)
            return
    for k in range(n):
        yield k, _measure_frame(st, k)
        if progress and k % MEASURE_CHUNK == 0:
            progress(k, n)


def _measure_shifts(ap, fs, hp, local, pre, progress, pts, ref_l, regs, split, workers=1, weight=None):
    """Stage B1: each frame's whole-disc and local shifts and qualities. Each frame is measured on its
    own, so `workers` processes can measure them (#133); the results are the same."""
    # ---- Stage B1: measure shifts
    gref = Registrar(ref_l, highpass=hp, weight=weight)
    # split: each half's whole-disc shift too (gsplit[k] = (from the even blocks, from the odd))
    gref_m = Registrar(cv2.GaussianBlur(ref_l, (0, 0), SPLIT_REF_BLUR), highpass=hp, weight=weight) if split else None
    gsplit = np.zeros((len(pre), 2, 2), np.float32) if split else None
    gshift = np.zeros((len(pre), 2), np.float32)
    gq = np.zeros(len(pre), np.float32)
    lshift = np.zeros((len(pre), len(pts), 2), np.float32)
    lshift2 = np.zeros((len(pre), len(pts), 2), np.float32) if split else None   # split: the odd half's
    lq = np.zeros((len(pre), len(pts)), np.float32)
    lq2 = np.zeros((len(pre), len(pts)), np.float32) if split else None
    lok = np.zeros((len(pre), len(pts)), bool)
    st = {"fs": fs, "pre": np.asarray(pre), "pts": [tuple(map(int, p)) for p in pts], "ap": ap,
          "local": local, "split": split, "gref": gref, "gref_m": gref_m, "regs": list(regs)}
    for k, (g, q_, gs, ls, ls2, l_q, l_q2, ok) in _measure_all(st, len(pre), workers, progress):
        gshift[k], gq[k], lok[k] = g, q_, ok
        if local:
            lshift[k], lq[k] = ls, l_q
        if split:
            gsplit[k], lshift2[k], lq2[k] = gs, ls2, l_q2
    # reject global outliers (failed registrations)
    gbad = gq < max(3.0, 0.25 * float(np.median(gq)))
    return gbad, gshift, gsplit, lok, lq, lq2, lshift, lshift2


def _frame_weights(ap, gbad, gsplit, keep_n, local, lok, lq, lq2, lshift, lshift2, pre, pts, q, ref_l, split):
    """Which frames are stacked, globally and at each alignment point."""
    # ---- frame weights per alignment point
    rank_q = q[pre].copy()
    rank_q[gbad] = -1
    glob_sel = np.zeros(len(pre), bool)
    glob_sel[np.argsort(-rank_q)[:keep_n]] = True
    glob_sel &= ~gbad
    wsel = wsel2 = shrink = gmaps = gsum = eps_bg = None          # local alignment only
    if local:
        def choose(quality):
            q_eff = np.where(lok, quality, -1.0)
            q_eff[gbad] = -1
            sel = np.zeros_like(lok)
            for j in range(len(pts)):
                top = np.argsort(-q_eff[:, j])[:keep_n]
                sel[top, j] = q_eff[top, j] > 0
            return sel
        # split: the frames at a point are also chosen on the other half (a frame whose own noise
        # happens to sharpen a patch is no more likely to have that noise stacked there)
        wsel = choose(lq)
        wsel2 = choose(lq2) if split else None
        shrink = None
        if split:
            okf = ~gbad
            ge, go, fg, sg, ng = _shrink(gsplit[:, 0][okf], gsplit[:, 1][okf])
            lok_ = lok & okf[:, None]
            le, lo, fp_, sp_, np_ = _shrink(lshift, lshift2, lok_)
            if SPLIT_SHRINK:
                gsplit[okf, 0], gsplit[okf, 1] = ge, go
                lshift, lshift2 = le, lo
            shrink = {"applied": bool(SPLIT_SHRINK), "disc": round(float(fg), 3), "disc_seeing_px": round(float(sg), 3),
                      "disc_noise_px": round(float(ng), 3), "points": round(float(np.median(fp_)), 3),
                      "points_seeing_px": round(float(np.median(sp_)), 3),
                      "points_noise_px": round(float(np.median(np_)), 3)}
        lshift = np.where(lok[..., None], lshift, 0.0)
        if split:
            lshift2 = np.where(lok[..., None], lshift2, 0.0)
        sigma = ap * 0.5
        gmaps = _PointMaps(ref_l.shape, pts, sigma)
        gsum = gmaps.spread(np.ones(len(pts)))
        eps_bg = 0.05
    frames_used = np.nonzero(glob_sel | (wsel.any(1) if local else False) | (wsel2.any(1) if split else False))[0]
    return eps_bg, frames_used, glob_sel, gmaps, gsum, lshift, lshift2, shrink, wsel, wsel2


@dataclass
class _Acc:
    """What stage B2 accumulates into, and the grids it maps frames with."""
    S: int
    So: int
    dz: float
    Xn: np.ndarray                    # native coords of the output pixels
    Yn: np.ndarray
    nums: list                        # two independent half-stacks (alternate frames)
    dens: list
    dshape: tuple
    splat: bool
    cfa_ch: np.ndarray | None = None
    rxf: np.ndarray | None = None
    ryf: np.ndarray | None = None
    fnum: np.ndarray | None = None    # the fixed pattern, as the stack holds it
    floor_on: bool = False
    par_even: np.ndarray | None = None
    gnums: list | None = None         # the frames whole-aligned, for the noise floor
    gdens: list | None = None
    gk: int = 0


def _accumulators(fs, dz, as_cfa, splat, local, split) -> _Acc:
    """Stage B2's grids and empty half-stacks."""
    S = fs.size
    So = int(round(S * dz))
    yy, xx = np.mgrid[0:So, 0:So].astype(np.float32)
    Xn = (xx + 0.5) / dz - 0.5   # native coords of output pixels
    Yn = (yy + 0.5) / dz - 0.5
    # two independent half-stacks (alternate frames): their difference measures the stack noise
    nshape = (So, So, 3) if (fs.channels == 3 or as_cfa) else (So, So)
    dshape = (So, So, 3) if splat else (So, So)
    acc = _Acc(S, So, dz, Xn, Yn, [np.zeros(nshape, np.float64), np.zeros(nshape, np.float64)],
               [np.zeros(dshape, np.float64), np.zeros(dshape, np.float64)], dshape, splat)
    if splat:
        chan = CFA_CHANNELS[fs.bayer]
        ry, rx = np.mgrid[0:S, 0:S]
        cfa_ch = np.empty((S, S), np.int8)
        cfa_ch[0::2, 0::2], cfa_ch[0::2, 1::2] = chan[0], chan[1]
        cfa_ch[1::2, 0::2], cfa_ch[1::2, 1::2] = chan[2], chan[3]
        acc.cfa_ch = cfa_ch.ravel()
        acc.rxf, acc.ryf = rx.ravel().astype(np.float32), ry.ravel().astype(np.float32)
    fpn_on = (getattr(fs, "fpn", None) is not None or isinstance(fs, Pool) and
                                        any(getattr(m, "fpn", None) is not None for m in fs.members))
    acc.fnum = np.zeros(nshape, np.float64) if fpn_on else None
    # alignment points: the frames whole-aligned too, two half-stacks of them, for the noise floor
    acc.floor_on = local and NOISE_FLOOR and not split     # the split's noise image needs no floor
    acc.par_even = _split_parity(S) if split else None
    if acc.floor_on:
        acc.gnums = [np.zeros(nshape, np.float64), np.zeros(nshape, np.float64)]
        acc.gdens = [np.zeros(dshape, np.float64), np.zeros(dshape, np.float64)]
    return acc


def _local_maps(k, acc: _Acc, eps_bg, glob_sel, gmaps, gshift, gsplit, gsum, lshift, lshift2, split, wsel, wsel2,
                w1=1.0):
    """Frame k's weight and shift maps at the alignment points (the whole-disc shift added). w1: its
    capture's weight in a pooled stack."""
    wnum = gmaps.spread(wsel[k])
    wmap = w1 * (wnum + eps_bg * float(glob_sel[k])) / (gsum + eps_bg)
    fx = gmaps.spread(lshift[k, :, 0]) / (gsum + 1e-3)
    fy = gmaps.spread(lshift[k, :, 1]) / (gsum + 1e-3)
    if split:      # whole-disc shifts from the other half too
        fx += gsplit[k, 0, 0]
        fy += gsplit[k, 0, 1]
    else:
        fx += gshift[k, 0]
        fy += gshift[k, 1]
    if split:      # the even blocks' samples take the odd half's shifts and choice, the odd the even's
        par_even = acc.par_even
        wnum2 = gmaps.spread(wsel2[k])
        wmap = np.where(par_even, w1 * (wnum2 + eps_bg * float(glob_sel[k])) / (gsum + eps_bg), wmap)
        fx = np.where(par_even, gmaps.spread(lshift2[k, :, 0]) / (gsum + 1e-3)
                      + gsplit[k, 1, 0], fx)
        fy = np.where(par_even, gmaps.spread(lshift2[k, :, 1]) / (gsum + 1e-3)
                      + gsplit[k, 1, 1], fy)
    return wmap, fx, fy


def _splat_frame(acc: _Acc, fs, i, k, kk, gain, w1, local, wmap, fx, fy, gshift, glob_sel) -> None:
    """One frame's raw samples dropped onto the output grid (drizzle)."""
    dz, So = acc.dz, acc.So
    num, den = acc.nums[kk & 1], acc.dens[kk & 1]
    cfa = prepare(fs, i, as_cfa=True).ravel() * gain
    if local:
        dxs, dys = fx.ravel(), fy.ravel()
        wv = wmap.ravel()
    else:
        dxs, dys = gshift[k, 0], gshift[k, 1]
        wv = w1
    ux = (acc.rxf - dxs + 0.5) * dz - 0.5
    uy = (acc.ryf - dys + 0.5) * dz - 0.5
    _splat(num, den, ux, uy, cfa, acc.cfa_ch, wv, So)
    fp = fpn_frame(fs, i, as_cfa=True) if acc.fnum is not None else None
    if fp is not None:
        _splat(acc.fnum, np.zeros(acc.dshape, np.float64), ux, uy, fp.ravel() * gain, acc.cfa_ch, wv, So)
    if acc.floor_on and glob_sel[k]:
        _splat(acc.gnums[acc.gk & 1], acc.gdens[acc.gk & 1], (acc.rxf - gshift[k, 0] + 0.5) * dz - 0.5,
               (acc.ryf - gshift[k, 1] + 0.5) * dz - 0.5, cfa, acc.cfa_ch, w1, So)
        acc.gk += 1


def _warp_frame(acc: _Acc, fs, i, k, kk, gain, w1, local, wmap, fx, fy, gshift, glob_sel) -> None:
    """One frame demosaiced, warped onto the output grid and added with its weights."""
    dz, So, Xn, Yn = acc.dz, acc.So, acc.Xn, acc.Yn
    num, den = acc.nums[kk & 1], acc.dens[kk & 1]
    img = prepare(fs, i)
    if local:
        fxo = cv2.resize(fx, (So, So), interpolation=cv2.INTER_LINEAR) if dz != 1 else fx
        fyo = cv2.resize(fy, (So, So), interpolation=cv2.INTER_LINEAR) if dz != 1 else fy
        wo = cv2.resize(wmap, (So, So), interpolation=cv2.INTER_LINEAR) if dz != 1 else wmap
        mx, my = Xn + fxo, Yn + fyo
    else:
        mx, my = Xn + gshift[k, 0], Yn + gshift[k, 1]
        wo = w1
    mxf, myf = mx.astype(np.float32), my.astype(np.float32)
    warped = cv2.remap(img, mxf, myf, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if acc.floor_on and glob_sel[k]:
        acc.gnums[acc.gk & 1] += cv2.remap(img, (Xn + gshift[k, 0]).astype(np.float32),
                                           (Yn + gshift[k, 1]).astype(np.float32), cv2.INTER_CUBIC,
                                           borderMode=cv2.BORDER_REPLICATE) * (gain * w1)
        acc.gdens[acc.gk & 1] += w1
        acc.gk += 1
    fp = fpn_frame(fs, i) if acc.fnum is not None else None
    if fp is not None:
        fp = cv2.remap(fp, mxf, myf, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        if fp.ndim != warped.ndim:
            fp = to_lum(fp) if warped.ndim == 2 else np.dstack([fp] * 3)
    if isinstance(wo, np.ndarray):
        wv = wo[..., None] if warped.ndim == 3 else wo
        num += (warped * gain) * wv
        den += wo
        if fp is not None:
            acc.fnum += (fp * gain) * wv
    else:
        num += warped * (gain * w1)
        den += w1
        if fp is not None:
            acc.fnum += fp * (gain * w1)


def _finish_half(acc: _Acc, num, den):
    if acc.splat:
        return _fill_drizzle(num, den, acc.dz)
    d = den[..., None] if num.ndim == 3 else den
    return (num / np.maximum(d, 1e-9)).astype(np.float32)


def _at_size(mask, shape):
    """The crop's mask at the stack's size (drizzled stacks are larger): nearest neighbour, same dtype."""
    if mask is None or mask.shape[:2] == tuple(shape[:2]):
        return None if mask is None else mask.copy()
    return cv2.resize(mask.astype(np.uint8), (shape[1], shape[0]), interpolation=cv2.INTER_NEAREST).astype(mask.dtype)


def _stack_noise(acc: _Acc, out, n_used, fs, mask, surface):
    """The stack's noise image from its two half-stacks (None for fewer than 6 frames), raised to the
    whole-aligned half-stacks' floor where the alignment points were used, and the fixed pattern added:
    (noise, the fixed pattern as the stack holds it, the floor's gain)."""
    noise = shared = floor_gain = None
    if n_used < 6:
        return noise, shared, floor_gain
    noise = 0.5 * (_finish_half(acc, acc.nums[0], acc.dens[0]) - _finish_half(acc, acc.nums[1], acc.dens[1]))
    if acc.floor_on and acc.gk >= 6:
        # each frame's shift at a point is measured on its own noisy patch, so the noise that
        # happens to look like the reference's detail is shifted onto it: the same in every frame,
        # so in both half-stacks alike, and missing from their difference (on simulated captures
        # the stack's true noise at 3-6 px was up to 2.6x the half-stacks' estimate). The same
        # frames aligned whole carry none of it: their half-stacks' difference is a floor
        gnoise = 0.5 * (_finish_half(acc, acc.gnums[0], acc.gdens[0]) - _finish_half(acc, acc.gnums[1], acc.gdens[1]))
        lw = to_lum(out) if out.ndim == 3 else out
        disc = _at_size(mask, lw.shape) if (surface or getattr(fs, "disc_radius", None)) \
            else disc_mask(lw, rel=0.12, dilate=0)
        disc = cv2.erode(disc, np.ones((5, 5), np.uint8)) if disc is not None else None
        wgt = cv2.GaussianBlur(disc.astype(np.float32), (0, 0), 3.0) if disc is not None and disc.any() else None
        noise, floor_gain = noise_floor(noise, gnoise, wgt)
    if acc.fnum is not None and np.any(acc.fnum):
        # the fixed pattern as the stack holds it: in both half-stacks alike, so missing from their
        # difference; added to it, the noise image holds both kinds of noise
        shared = _finish_half(acc, acc.fnum, acc.dens[0] + acc.dens[1])
        noise = (noise + shared).astype(np.float32)
    return noise, shared, floor_gain


def _accumulate(as_cfa, dz, eps_bg, frames_used, fs, glob_sel, gmaps, gshift, gsplit, gsum, local, lshift, lshift2,
                mask, pre, progress, ref_level, splat, split, surface, wsel, wsel2):
    """Stage B2: the frames accumulated (whole and at the alignment points), with two half-stacks for the noise."""
    acc = _accumulators(fs, dz, as_cfa, splat, local, split)
    add = _splat_frame if splat else _warp_frame
    for kk, k in enumerate(frames_used):
        i = pre[k]
        w1 = float(fs.weight[fs.member_of[i]]) if isinstance(fs, Pool) else 1.0      # its capture's weight
        gain = ref_level / max(float(fs.level[i]) / fs.max_value, 1e-6) if fs.level[i] > 0 else 1.0
        gain = float(np.clip(gain, 0.25, 4.0))
        wmap = fx = fy = None
        if local:
            wmap, fx, fy = _local_maps(k, acc, eps_bg, glob_sel, gmaps, gshift, gsplit, gsum, lshift, lshift2,
                                       split, wsel, wsel2, w1)
        add(acc, fs, i, k, kk, gain, w1, local, wmap, fx, fy, gshift, glob_sel)
        if progress and kk % 25 == 0:
            progress(kk, len(frames_used))
    out = _finish_half(acc, acc.nums[0] + acc.nums[1], acc.dens[0] + acc.dens[1])
    noise, shared, floor_gain = _stack_noise(acc, out, len(frames_used), fs, mask, surface)
    return acc.So, floor_gain, noise, out, shared


def stack(fs, sc, window=None, log=print, progress=None):
    """Stack a FrameSet (or Pool). `sc`: the stack settings (keep_fraction, min_frames, max_frames,
    preselect_fraction, drizzle, local_align, split_alignment, reference_frames, ap_size).
    `window(fs, frames, log) -> (frames, report or None)`: the frames close enough in time (the
    report goes under "rotation"). Returns ({image, noise, best_frame, reference, scale, quality,
    valid, used}, report) or (None, {status, reason})."""
    t0 = time.time()
    valid = np.nonzero(fs.ok & (fs.quality > 0))[0]
    if len(valid) < 3:
        return None, {"status": "failed", "reason": "too few usable frames"}
    valid, n_rejected = _sanity(fs, valid, log)
    if len(valid) < 3:
        return None, {"status": "failed", "reason": "too few usable frames after sanity checks"}
    # penalise frames more saturated than typical (clipped discs look artificially 'sharp')
    q = fs.quality.copy()
    med_sat = float(np.median(fs.saturated[valid]))
    q[valid] *= np.clip(1.0 - 4.0 * np.maximum(fs.saturated[valid] - med_sat, 0), 0.05, 1.0)
    fs.quality = q

    idx, rot_info = window(fs, valid, log) if window is not None else (valid, None)
    idx, left_out = _pool_shares(fs, idx, log)
    n = len(idx)
    kf = keep_share(sc["keep_fraction"])
    spread = grade_spread(fs.quality[idx])
    keep_how = "set" if kf is not None else "auto"
    if kf is None:
        kf = _auto_keep(n, spread)
    keep_n = int(np.clip(round(n * kf), min(sc["min_frames"], n), sc["max_frames"]))
    pre_n = int(np.clip(round(n * sc["preselect_fraction"]), keep_n, max(keep_n, sc["max_frames"] * 2)))
    pre_n = min(pre_n, n)
    order = idx[np.argsort(-q[idx])]
    pre = np.sort(order[:pre_n])

    as_cfa = fs.bayer is not None
    dz, hp, local, splat, split, surface, use_bayer_drizzle = _drizzle_plan(as_cfa, fs, sc)

    ap, best_single, mask, ref_img, ref_l, ref_level, weight = _reference(fs, hp, keep_n, order, sc, surface)

    local, pts, regs, splat, split = _alignment_points(ap, dz, hp, keep_n, local, log, mask, n, pre_n, ref_l,
                                                       splat, split, surface, use_bayer_drizzle, weight)

    gbad, gshift, gsplit, lok, lq, lq2, lshift, lshift2 = _measure_shifts(
            ap, fs, hp, local, pre, progress, pts, ref_l, regs, split,
            workers=measure_workers(sc.get("measure_workers", "auto"), len(pre), fs.size), weight=weight)

    (eps_bg, frames_used, glob_sel, gmaps, gsum, lshift, lshift2, shrink, wsel, wsel2) = _frame_weights(
            ap, gbad, gsplit, keep_n, local, lok, lq, lq2, lshift, lshift2, pre, pts, q, ref_l, split)

    So, floor_gain, noise, out, shared = _accumulate(as_cfa, dz, eps_bg, frames_used, fs, glob_sel, gmaps, gshift,
                                                     gsplit, gsum, local, lshift, lshift2, mask, pre, progress,
                                                     ref_level, splat, split, surface, wsel, wsel2)
    # matching upscaled reference/best frame for previews
    if dz != 1:
        best_single = cv2.resize(best_single, (So, So), interpolation=cv2.INTER_CUBIC)
    info = {
        "frames_total": int(fs.n), "frames_valid": int(len(valid)), "frames_candidates": int(n),
        "frames_preselected": int(pre_n), "frames_kept_per_point": int(keep_n),
        "frames_contributing": int(len(frames_used)), "keep_fraction": round(kf, 3), "keep_how": keep_how,
        "grade_spread": None if spread is None else round(spread, 3),
        "alignment_points": len(pts), "ap_size": ap if local else None, "drizzle": dz,
        "bayer_drizzle": bool(use_bayer_drizzle), "split_alignment": split,
        "split_shrink": shrink if local else None, "rotation": rot_info,
        "registration_rejects": int(gbad.sum()), "abnormal_frames_rejected": n_rejected,
        "jitter_rms_px": round(float(np.sqrt((gshift[frames_used] ** 2).sum(1).mean())), 2) if len(frames_used) else None,
        "noise_floor_gain": None if floor_gain is None else round(floor_gain, 2),
        "fixed_pattern_in_noise": None if shared is None else round(
            float(np.std(shared) / max(np.std(noise - shared), 1e-12)), 3),
        "surface": surface,
        # a close-up: how far in from the crop's edge the stack can hold what was outside some
        # frames (their shifts, the whole frame's and the points', at most)
        "uncovered_border_px": (int(np.ceil(float(np.abs(gshift[frames_used]).max()) +
                                            (float(np.abs(lshift[frames_used]).max()) if local and len(pts) else 0.0))))
        if surface and len(frames_used) else None,
        "stack_s": round(time.time() - t0, 1),
    }
    if left_out:
        info["pool_left_out"] = left_out
    return {"image": out, "noise": noise, "best_frame": best_single, "reference": ref_img, "scale": dz,
            "quality": q, "valid": valid, "used": pre[frames_used]}, info


def noise_floor(noise, floor, weight=None):
    """`noise` raised, scale by scale (rings of spatial frequency), to at least the power of `floor`;
    per colour. For alignment points: their half-stacks share noise the shifts aligned (below), so
    their difference misses it; the half-stacks of the same frames aligned whole (`floor`) don't.
    `weight`: where to compare them (the disc: the shared noise is where the points are), else the
    whole image. Returns (the raised noise image, the mean amplitude gain at 0.15-0.35 cycles/px)."""
    h, w = noise.shape[:2]
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32) if weight is None else weight.astype(np.float32)
    f = np.hypot(np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :])
    edges = np.arange(0.0, 0.73, 0.02)
    nb = len(edges) - 1
    ring = np.clip(np.digitize(f, edges) - 1, 0, nb - 1).ravel()
    count = np.maximum(np.bincount(ring, minlength=nb), 1)

    def power(x):
        p = np.abs(np.fft.fft2((x - (x * win).sum() / max(float(win.sum()), 1e-12)) * win)) ** 2
        return np.bincount(ring, p.ravel(), nb) / count

    mid = 0.5 * (edges[:-1] + edges[1:])
    band = (mid > 0.15) & (mid < 0.35)
    out = np.empty_like(noise)
    gains = []
    for c in (range(noise.shape[2]) if noise.ndim == 3 else [None]):
        n = noise if c is None else noise[..., c]
        g = floor if c is None else floor[..., c]
        r = np.sqrt(np.maximum(1.0, power(g) / np.maximum(power(n), 1e-30)))
        gains.append(float(r[band].mean()))
        # applied to the image mirrored at its edges (an edge's jump is no fine-scale noise to raise)
        py, px = h // 2, w // 2
        big = cv2.copyMakeBorder(np.ascontiguousarray(n, np.float32), py, py, px, px, cv2.BORDER_REFLECT)
        fb = np.hypot(np.fft.fftfreq(big.shape[0])[:, None], np.fft.fftfreq(big.shape[1])[None, :])
        o = np.real(np.fft.ifft2(np.fft.fft2(big) * np.interp(fb, mid, r)))[py:py + h, px:px + w]
        o = o.astype(np.float32)
        if c is None:
            out = o
        else:
            out[..., c] = o
    return out, float(np.mean(gains))


def _splat(num, den, ux, uy, val, ch, w, So):
    """Bilinear splat of CFA samples into per-channel accumulators."""
    x0 = np.floor(ux).astype(np.int64)
    y0 = np.floor(uy).astype(np.int64)
    fx = (ux - x0).astype(np.float32)
    fy = (uy - y0).astype(np.float32)
    for oy, ox, wt in ((0, 0, (1 - fx) * (1 - fy)), (0, 1, fx * (1 - fy)),
                       (1, 0, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + ox, y0 + oy
        ok = (xi >= 0) & (xi < So) & (yi >= 0) & (yi < So)
        ww = (wt * w)[ok] if isinstance(w, np.ndarray) else wt[ok] * w
        flat = (yi[ok] * So + xi[ok]) * 3 + ch[ok]
        num.reshape(-1)[:] += np.bincount(flat, weights=ww * val[ok], minlength=So * So * 3)
        den.reshape(-1)[:] += np.bincount(flat, weights=ww, minlength=So * So * 3)


def _fill_drizzle(num, den, dz):
    """Normalised-convolution fill of the drizzle grid (smooths sparse sample coverage)."""
    out = np.empty(num.shape, np.float32)
    sig = 0.5 * dz
    for c in range(3):
        n_ = cv2.GaussianBlur(num[..., c].astype(np.float32), (0, 0), sig)
        d_ = cv2.GaussianBlur(den[..., c].astype(np.float32), (0, 0), sig)
        out[..., c] = n_ / np.maximum(d_, 1e-6 * max(float(d_.max()), 1e-12))
    return out
