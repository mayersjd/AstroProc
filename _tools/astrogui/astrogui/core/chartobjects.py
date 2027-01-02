"""What a finished picture shows at a point: the known objects that the chart labels (#1291). Qt-free.

deepskyproc's finish lists them in its report.json (chart.objects), cometproc's in finish.json (objects),
each with its place in the finished picture, its type, size and magnitude (astrocore.fieldobjects). The
places fit every picture of that size in the folder, and chart.jpg, which can be smaller.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from . import outputs

NEAR_PX = 24.0                    # a click this near an object's middle on the screen finds it
CHART = "chart.jpg"
TURNED = ("tail_sun_right",)      # pictures of the same size that are turned
WHERE = {"stars": "", "sharpless": "Sharpless's list of glowing clouds", "barnard": "Barnard's list of dark clouds",
         "ldn": "Lynds's list of dark nebulae", "abell": "Abell's list of planetary nebulae"}


@dataclass
class Objects:
    """The objects of one picture. `scale`: this picture's pixels for each of the finished picture's."""

    items: list[dict]
    scale: float = 1.0
    arcmin_px: float | None = None        # arcminutes per pixel of this picture

    def radius(self, o: dict) -> float:
        """The object's radius in this picture (0 for a star, or when its size isn't known)."""
        size = o.get("size_arcmin")
        return 0.5 * size / self.arcmin_px if isinstance(size, (int, float)) and self.arcmin_px else 0.0

    def at(self, x: float, y: float, reach: float) -> dict | None:
        """The object meant by a click at (x, y): the nearest one within `reach` pixels, else the smallest whose
        outline holds the point; None for bare sky."""
        near = [(math.hypot(o["x"] * self.scale - x, o["y"] * self.scale - y), o) for o in self.items]
        close = [n for n in near if n[0] <= reach]
        if close:
            return min(close, key=lambda n: n[0])[1]
        inside = [(self.radius(o), o) for d, o in near if d <= self.radius(o)]
        return min(inside, key=lambda n: n[0])[1] if inside else None


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _found(folder: Path) -> tuple[list, tuple[float, float] | None, float | None]:
    """(the folder's objects, the finished picture's width and height, its arcseconds per pixel)."""
    rep = _read(outputs.find_finish(folder, "report.json"))
    chart, crop = rep.get("chart"), rep.get("crop")
    if isinstance(chart, dict) and isinstance(crop, dict):
        return chart.get("objects") or [], crop.get("size"), chart.get("scale_arcsec_px")
    rep = _read(outputs.find_finish(folder, "finish.json"))
    crop, sky = rep.get("crop"), rep.get("sky")
    if isinstance(rep.get("objects"), list) and isinstance(crop, dict):
        size = (crop["x"][1] - crop["x"][0], crop["y"][1] - crop["y"][0])
        return rep["objects"], size, sky.get("solved_scale_arcsec_px") if isinstance(sky, dict) else None
    return [], None, None


def load(picture: str | Path, width: int, height: int) -> Objects | None:
    """The objects of a picture that is shown `width` x `height` pixels, or None when none are known for it."""
    p = Path(picture)
    if p.stem in TURNED:
        return None
    try:
        items, size, arcsec = _found(p.parent)
        items = [o for o in items if all(isinstance(o.get(k), (int, float)) for k in ("x", "y")) and o.get("name")]
        w, h = float(size[0]), float(size[1])
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None
    if not items or not (w > 0 and h > 0 and width > 0):
        return None
    same = abs(width - w) <= 1 and abs(height - h) <= 1
    if not same and not (p.name == CHART and abs(width / w - height / h) * max(w, h) <= 2):
        return None
    scale = width / w
    return Objects(items, scale, arcsec / 60 / scale if isinstance(arcsec, (int, float)) and arcsec > 0 else None)


def _across(arcmin: float) -> str:
    if arcmin >= 90:
        return f"{arcmin / 60:.1f}°"
    return f"{arcmin:.0f}′" if arcmin >= 10 else f"{arcmin:.1f}′" if arcmin >= 1 else f"{arcmin * 60:.0f}″"


def _place(ra: float, dec: float) -> str:
    m = round(ra / 15 * 600) % 14400               # tenths of a minute of time
    d = round(abs(dec) * 60)
    return f"RA {m // 600:02d}h {m % 600 / 10:04.1f}m, Dec {'−' if dec < 0 and d else '+'}{d // 60:02d}° {d % 60:02d}′"


def text(o: dict) -> list[str]:
    """What to show for an object: its name, then what it is, then where."""
    label = str(o.get("label") or o["name"]).split("  mag ")[0]
    kind = str(o.get("type") or "")
    if kind == "star" and o.get("note"):
        kind += f" {o['note']}"
    bits = [kind[:1].upper() + kind[1:]] if kind else []
    if isinstance(o.get("size_arcmin"), (int, float)):
        bits.append(f"{_across(o['size_arcmin'])} across")
    if isinstance(o.get("magnitude"), (int, float)):
        bits.append(f"magnitude {o['magnitude']:.1f}")
    if isinstance(o.get("motion_arcsec_h"), (int, float)):
        bits.append(f"moving {o['motion_arcsec_h']:.0f}″ an hour")
    where = WHERE.get(str(o.get("list")), "")
    if where:
        bits.append(where + (f" ({o['note']})" if o.get("note") else ""))
    lines = [label, ", ".join(bits)] if bits else [label]
    if all(isinstance(o.get(k), (int, float)) for k in ("ra_deg", "dec_deg")):
        lines.append(_place(o["ra_deg"], o["dec_deg"]) + (", at the middle of the captures (approximate)" if o.get("approximate") else ""))
    return lines
