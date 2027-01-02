"""What a finished picture keeps so that its look can be changed at once: adjust.npz, in the result's details folder.

It holds the linear picture from just before the star colours and the stretch, at half size, with its stars as they
were measured. A look is drawn from it (looks.redraw) in well under a second, where a whole finish takes minutes. The
copy is made there and not from the stack, because noise and stars measure differently in a smaller stack.

What a stretch measures (the sky's level and noise, the brightest stars) is kept from the full picture (`levels`), so
the curves are the very ones that a new finish would use."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from . import finish as _finish
from . import frames as _frames
from . import layout
from .events import clean
from .render import load_npz

FILE = "adjust.npz"
LINES_FILE = "adjust_lines.npz"             # the same for the picture of a dual-band filter's two lines
FORMAT = 1
STAR_ARRAYS = ("x", "y", "flux", "radius", "bg", "peak", "sat", "starlike", "colour")
SPARE = 60000.0                             # the largest value written as a 16-bit float (they end at 65504)


def find(folder: str | Path) -> Path:
    """adjust.npz of a folder of finished pictures, as the finish stage names it, or of the result folder that it is in."""
    beside = Path(folder) / FILE                # a run from before AstroProc 2.0, or a folder that someone made
    return beside if beside.is_file() else layout.at(layout.result_of(folder), f"finish/{FILE}")


def _pack(a: np.ndarray, noise: float) -> tuple[np.ndarray, float]:
    """A linear picture as 16-bit floats and the scale to multiply them by: the noise is well above the smallest
    steps, and the brightest star below the largest number."""
    scale = max(noise / 16, float(np.nanmax(np.abs(a))) / SPARE, 1e-30)
    return (a / scale).astype(np.float16), scale


def half_stars(m: dict, by: float = 0.5) -> dict:
    """measure_stars()'s stars as they are in a copy of the picture `by` its size."""
    out = dict(m)
    if m.get("n"):
        out["x"], out["y"] = (m["x"] + 0.5) * by - 0.5, (m["y"] + 0.5) * by - 0.5
        out["radius"], out["fwhm"] = m["radius"] * by, m["fwhm"] * by
        out["flux"], out["colour"] = m["flux"] * by * by, m["colour"] * by * by
    return out


def write(folder: Path, pictures: dict, valid: np.ndarray, noise: float, stars: dict | None = None,
          meta: dict | None = None, file: str = FILE) -> Path:
    """Keep linear pictures ({name: H x W x 3}, all of one size) in the result folder's details/finish/adjust.npz (or `file`). stars: measure_stars()'s.
    meta: anything else to give back."""
    head = {"format": FORMAT, "noise": float(noise), "size": [int(valid.shape[1]), int(valid.shape[0])], "scale": {},
            "stars": None, "meta": meta or {}}
    arrays = {"valid": np.packbits(valid)}
    for name, x in pictures.items():
        half = np.stack([_frames.block_mean(x[..., k], 2) for k in range(3)], axis=-1)
        arrays[f"picture_{name}"], head["scale"][name] = _pack(half, noise)
        arrays[f"levels_{name}"] = _finish.some_levels(x.mean(axis=2), valid).astype(np.float32)
    if stars and stars.get("n"):
        head["stars"] = {"n": int(stars["n"]), "found": int(stars.get("found", stars["n"])), "fwhm": float(stars["fwhm"])}
        arrays |= {f"star_{k}": np.asarray(stars[k]) for k in STAR_ARRAYS}
    path = layout.to(folder, f"finish/{file}")
    np.savez(path, head=np.frombuffer(json.dumps(clean(head)).encode(), np.uint8), **arrays)
    return path


class Kept:
    """What write() kept: the pictures and their stars at half size, the full pictures' levels, the noise and meta."""

    def __init__(self, path: Path):
        z = load_npz(path)
        head = json.loads(bytes(z["head"]).decode())
        if head.get("format") != FORMAT:
            raise ValueError(f"{path}: kept by another version of AstroProc. Run the finish again")
        self.noise, self.meta, self.size = head["noise"], head["meta"], tuple(head["size"])
        w, h = self.size
        full = np.unpackbits(z["valid"], count=h * w).reshape(h, w).astype(bool)
        self.valid = _frames.block_mean(full.astype(np.float32), 2) > 0.99
        self.pictures = {k: z[f"picture_{k}"].astype(np.float32) * np.float32(v) for k, v in head["scale"].items()}
        self.levels = {k: z[f"levels_{k}"] for k in head["scale"]}
        at = _finish.some_levels(np.arange(h * w).reshape(h, w), full)
        self._at = (np.minimum(at // w // 2, h // 2 - 1), np.minimum(at % w // 2, w // 2 - 1))
        self.px = 0.5                                   # these pictures' size against the full one
        s = head["stars"]
        self.stars = half_stars({**{k: z[f"star_{k}"] for k in STAR_ARRAYS}, **s}) if s else {"n": 0}
        lines = Path(path).with_name(LINES_FILE)
        self.lines = Kept(lines) if Path(path).name == FILE and lines.is_file() else None
        self._from, self._by = self, 1                  # the largest copy, and how many times smaller this one is
        self._starless: dict = {}

    def smaller(self, f: int) -> Kept:
        """The same at 1/f of this size, for a small view: it draws about f x f times as fast."""
        out = copy.copy(self)
        out.valid = _frames.block_mean(self.valid.astype(np.float32), f) > 0.99
        out.pictures = {k: np.stack([_frames.block_mean(v[..., i], f) for i in range(3)], axis=-1)
                        for k, v in self.pictures.items()}
        out.px = self.px / f
        out.lines = self.lines and self.lines.smaller(f)
        out._from, out._by = self._from, self._by * f
        out.stars = half_stars(self.stars, 1 / f)
        h, w = out.valid.shape
        out._at = (np.minimum(self._at[0] // f, h - 1), np.minimum(self._at[1] // f, w - 1))
        return out

    def starless(self, name: str, fs: dict) -> np.ndarray:
        """A picture without its stars (starlayers.without_stars, with the finish settings fs): made once from the largest
        copy, for every size."""
        from .starlayers import without_stars
        top = self._from
        key = (name, fs.get("star_layers"), fs.get("starnet_path"))
        if key not in top._starless:
            top._starless = {key: {1: without_stars(top.pictures[name], top.valid, top.stars, fs)[0]}}
        sizes = top._starless[key]
        if self._by not in sizes:
            sizes[self._by] = np.stack([_frames.block_mean(sizes[1][..., i], self._by) for i in range(3)], axis=-1)
        return sizes[self._by]

    def after(self, levels: np.ndarray, before: np.ndarray, after: np.ndarray) -> np.ndarray:
        """The full picture's levels after what turned `before` into `after` (finish.hdr_compress) at half size: each
        level by what its place was multiplied by."""
        if after is before:
            return levels
        a, b = before.mean(axis=2), after.mean(axis=2)
        return levels * np.where(a > 0, b / np.maximum(a, 1e-12), 1.0)[self._at]

    def remixed(self, levels: np.ndarray, before: np.ndarray, after: np.ndarray) -> np.ndarray:
        """The full picture's levels after its colours were mixed anew (palettes.mixed), which made `after` of `before`
        at half size. Each is its place's light and the noise on it: the light becomes the new one, and the noise changes as
        much as the smaller copy's does, since weaker and stronger lines bring less and more of it."""
        import cv2
        a, b = before.mean(axis=2), after.mean(axis=2)

        def noise(z):
            return float(np.median(np.abs(z - cv2.GaussianBlur(z, (0, 0), 1.0))[self.valid]))
        return b[self._at] + (levels - a[self._at]) * noise(b) / max(noise(a), 1e-12)
