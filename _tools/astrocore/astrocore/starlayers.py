"""Starless and stars-only layers of a finished picture (finish.star_layers), for editing elsewhere.

The two layers are made from one finished look (natural when it is made, else the first look), in
its stretched colours. Put back together with a screen blend, 1 - (1 - starless) x (1 - stars),
they give the look exactly, so the nebula can be worked on without the stars and the stars added
back on top.

Two engines make the starless layer:

- StarNet (a neural network, not bundled): used when finish.star_layers is "auto" or "starnet" and
  its command-line program is found (finish.starnet_path, else the usual places, else PATH), the
  way GraXpert is used for the gradient and noise. The picture goes in as a 16-bit TIFF and the
  starless picture comes back the same way; finish.starnet_args gives the program's arguments.
- The classic method (no machine learning): each star found by astrocore.starcolour.measure_stars
  is covered with a soft disc a little larger than its halo, and the picture under the disc is
  filled in from around it (OpenCV's inpainting), per colour. The starless layer never comes out
  brighter than the picture, so the stars layer is never negative.

StarNet that is not found, fails or gives back a picture of another size falls back to the
classic method; the report says which engine made the layers.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from . import layout

MODES = ("off", "auto", "classic", "starnet")
DEFAULT_ARGS = ["{input}", "{output}", "256"]       # StarNet v2's command line: input, output, stride
NAMES = ["starnet++.exe", "starnet++", "starnet2.exe", "starnet2", "starnet.exe", "starnet"]
DISC = 1.3              # the classic method's disc: this x each star's halo radius


def mode_of(value, warn=None) -> str:
    m = str(value if value is not None else "off").lower()
    if m in ("false", "no", "none"):
        m = "off"
    if m not in MODES:
        if warn:
            warn(f"unknown finish.star_layers '{value}' ({', '.join(MODES)}): off")
        m = "off"
    return m


def _starnet_places(library: Path | None) -> list[Path]:
    """The folders StarNet is usually unpacked to: the library's _tools (and its StarNet* folders),
    then Program Files and the user's programs."""
    places: list[Path] = []
    if library is not None:
        tools = library / "_tools"
        places += [tools / "StarNet", tools / "starnet", tools]
        if tools.is_dir():
            places += sorted(d for d in tools.iterdir() if d.is_dir() and d.name.lower().startswith("starnet"))
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(env):
            base = Path(os.environ[env])
            places += [base / "StarNet", base / "StarNetv2CLI", base / "Programs" / "StarNet"]
    return places


def find_starnet(fs: dict, library: Path | None) -> str | None:
    """StarNet's command-line program: finish.starnet_path, else the usual places, else PATH."""
    p = fs.get("starnet_path")
    if p:
        return p if Path(p).exists() else None
    for d in _starnet_places(library):
        for n in NAMES:
            if (d / n).is_file():
                return str(d / n)
    for n in NAMES:
        found = shutil.which(n)
        if found:
            return found
    return None


def _read_tiff(path: Path) -> np.ndarray:
    from . import cvfiles
    img = cvfiles.imread(path)
    if img is None:
        raise ValueError("not a picture OpenCV can read")
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, axis=2)
    img = img[..., :3][..., ::-1]                       # BGR -> RGB
    if img.dtype == np.uint16:
        return img.astype(np.float32) / 65535
    if img.dtype == np.uint8:
        return img.astype(np.float32) / 255
    return img.astype(np.float32)


def _starnet_command(exe: str, src: Path, out: Path, args: list[str] | None, timeout_s: int) -> str | None:
    """Run StarNet on `src`, in its own folder, writing `out`; what went wrong, or None."""
    cmd = [exe] + [str(a).replace("{input}", str(src)).replace("{output}", str(out))
                   for a in (args or DEFAULT_ARGS)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout_s, cwd=str(Path(exe).resolve().parent))
    except (OSError, subprocess.SubprocessError) as e:
        return f"StarNet could not run ({e})"
    if r.returncode != 0 or not out.is_file():
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        return f"StarNet failed (exit {r.returncode}: {' | '.join(tail)})"
    return None


def run_starnet(exe: str, y01: np.ndarray, args: list[str] | None = None, timeout_s: int = 3600,
                log=None) -> np.ndarray | None:
    """StarNet on a stretched picture (0..1); the starless picture, or None if anything goes wrong
    (the caller falls back). It runs in its own folder, where it keeps its weights."""
    from . import cvfiles
    with tempfile.TemporaryDirectory(prefix="astrocore_sn_") as td:
        src, out = Path(td) / "in.tif", Path(td) / "starless.tif"
        cvfiles.imwrite(src, (np.clip(y01, 0, 1)[..., ::-1] * 65535 + 0.5).astype(np.uint16))
        failed = _starnet_command(exe, src, out, args, timeout_s)
        if failed is None:
            try:
                img = _read_tiff(out)
            except ValueError as e:
                failed = f"StarNet: could not read its output ({e})"
        if failed is not None:
            if log:
                log(f"{failed}; using the classic method")
            return None
    if img.shape != y01.shape or not np.isfinite(img).all():
        if log:
            log(f"StarNet: unexpected output {img.shape}; using the classic method")
        return None
    return np.clip(img, 0, 1)


def classic(y01: np.ndarray, stars: dict) -> tuple[np.ndarray, int]:
    """The starless picture by the classic method: the stars' discs filled in from around them.
    Returns it and the number of stars taken out."""
    import cv2
    from .starcolour import star_mask
    n = int(np.sum(stars.get("starlike", []))) if stars.get("n") else 0
    if not n:
        return y01.copy(), 0
    soft = star_mask(y01.shape[:2], stars, DISC)
    hard = (soft > 0.02).astype(np.uint8)
    r = max(3, int(round(float(stars["fwhm"]))))
    # (in 16 bits: OpenCV's TELEA inpainting overshoots wildly on float pictures)
    u16 = (np.clip(y01, 0, 1) * 65535 + 0.5).astype(np.uint16)
    filled = np.stack([cv2.inpaint(np.ascontiguousarray(u16[..., c]), hard, r, cv2.INPAINT_TELEA)
                       for c in range(3)], axis=2).astype(np.float32) / 65535
    a = soft[..., None]
    out = y01 * (1 - a) + filled * a
    return np.minimum(out, y01).astype(np.float32), n


def fill(rgb: np.ndarray, mask: np.ndarray, radius: int = 6) -> np.ndarray:
    """Fill masked pixels from their surroundings (per colour, OpenCV Telea), linear data kept linear."""
    import cv2

    from .stars import robust_noise
    if not mask.any():
        return rgb.copy()
    out = rgb.copy()
    m8 = mask.astype(np.uint8)
    for c in range(3):
        ch = np.nan_to_num(rgb[..., c]).astype(np.float32)
        # Telea's method adds up to 1.4 of its own to what it fills, whatever the picture's scale (#1494): the scale
        # makes that a thousandth of the noise
        scale = np.float32(1000 / (robust_noise(np.where(mask, np.nan, ch)) or 1e-4 * float(np.abs(ch).max()) or 1))
        out[..., c] = ch
        out[mask, c] = cv2.inpaint(ch * scale, m8, radius, cv2.INPAINT_TELEA)[mask] / scale
    return out


def _starnet_linear(exe: str, x: np.ndarray, valid: np.ndarray, args, log) -> np.ndarray | None:
    """StarNet on a linear picture: it is stretched for it by a curve that is then undone. None when it failed."""
    v = x[valid]
    lo, hi = float(v.min()), float(v.max())
    if not hi > lo:
        return None
    sky = (float(np.median(v)) - lo) / (hi - lo)
    a = 1.0                                             # the sky at a fifth: where StarNet expects a stretched picture's
    while a < 1e9 and np.arcsinh(a * sky) / np.arcsinh(a) < 0.2:
        a *= 1.5
    out = run_starnet(exe, np.clip(np.arcsinh(a * np.clip((x - lo) / (hi - lo), 0, 1)) / np.arcsinh(a), 0, 1), args, log=log)
    return None if out is None else (np.sinh(out * np.arcsinh(a)) / a * (hi - lo) + lo).astype(np.float32)


def without_stars(x: np.ndarray, valid: np.ndarray, stars: dict | None, fs: dict, library: Path | None = None,
                  log=None) -> tuple[np.ndarray, str]:
    """The linear picture without its stars, for finish.apart, and the engine that took them out: StarNet when it is
    found and finish.star_layers doesn't say "classic", else the stars' discs filled in from around them."""
    from .starcolour import star_mask
    exe = find_starnet(fs, library) if mode_of(fs.get("star_layers")) != "classic" else None
    if exe:
        out = _starnet_linear(exe, x, valid, fs.get("starnet_args") or DEFAULT_ARGS, log)
        if out is not None:
            out[~valid] = 0
            return out, "starnet"
    if not stars or not stars.get("n"):
        return x.copy(), "classic"
    soft = star_mask(x.shape[:2], stars, DISC)
    filled = fill(x, soft > 0.02, max(3, int(round(float(stars["fwhm"])))))
    a = soft[..., None]
    out = (x * (1 - a) + filled * a).astype(np.float32)
    out[~valid] = 0
    return out, "classic"


def stars_only(y01: np.ndarray, starless: np.ndarray) -> np.ndarray:
    """The stars layer that a screen blend over the starless layer turns back into the picture."""
    with np.errstate(invalid="ignore", divide="ignore"):
        s = 1 - (1 - y01) / np.maximum(1 - starless, 1e-6)
    return np.clip(np.nan_to_num(s), 0, 1).astype(np.float32)


def screen(starless: np.ndarray, stars: np.ndarray) -> np.ndarray:
    return 1 - (1 - starless) * (1 - stars)


def make(y01: np.ndarray, valid: np.ndarray, look: str, stars: dict | None, fs: dict, library: Path | None,
         out_dir: Path, rep, quality: int = 95) -> tuple[dict, list[str]]:
    """Both layers of one look, written as starless.tif / stars.tif (16-bit) and JPEGs to look at.
    Returns the report's entry and the pictures written."""
    from . import render as _render
    mode = mode_of(fs.get("star_layers"))
    exe = find_starnet(fs, library) if mode in ("auto", "starnet") else None
    if mode == "starnet" and exe is None:
        rep.warning("finish.star_layers is 'starnet' but StarNet was not found (set finish.starnet_path); "
                    "using the classic method")
    starless, engine, n = None, "classic", None
    if exe:
        rep.info(f"starless layer with StarNet ({exe})")
        starless = run_starnet(exe, y01, fs.get("starnet_args") or DEFAULT_ARGS, log=rep.warning)
        if starless is not None:
            engine = "starnet"
    if starless is None:
        starless, n = classic(y01, stars or {})
    starless[~valid] = 0
    st = stars_only(y01, starless)
    st[~valid] = 0
    images = [_render.write_tiff16(layout.to(out_dir, "finish/starless.tif"), starless),
              _render.write_tiff16(layout.to(out_dir, "finish/stars.tif"), st),
              _render.write_jpeg(layout.to(out_dir, "finish/starless.jpg"), starless, quality),
              _render.write_jpeg(layout.to(out_dir, "finish/stars.jpg"), st, quality)]
    info = {"engine": engine, "look": look, "starnet": exe, "files": ["starless.tif", "stars.tif"],
            "recombine": "screen: 1 - (1 - starless) x (1 - stars)"}
    if n is not None:
        info["stars_removed"] = n
    rep.info(f"star layers from the {look} look with "
             + ("StarNet" if engine == "starnet" else f"the classic method ({n} stars)")
             + ": starless.tif and stars.tif (screen them together to get the look back)")
    return info, images
