"""The flat's own error along the edges of the frame, told apart from faint nebula by how it moves.

A master flat is often off by a percent towards the edges of the field: the light source wasn't even, or stray light
reached the sensor differently than at night. Divided by such a flat, every frame keeps a strip of
the sky's own light along an edge. In one picture that looks just like faint nebula. Over many frames the two part
ways, because the framing drifts, is dithered or is set anew: nebula, galaxies and stars move with the sky, while
the flat's error stays put on the sensor and is a fixed share of the sky's brightness.

**Measured** after stacking (measure), from each frame's sky in cells of 64 pixels (sky_cells.npz, written with
each stack). Every frame of the group is described at once, per colour, as

    sky of a frame = S(place in the sky) / k  +  a gradient of its own  +  its sky level x E(place on the sensor)

S is free (whatever is in the sky, down to about two cells). The gradient is a quadratic surface, for what
changes in the night. E is whatever stays put on the sensor, smooth over GRID cells. This is a sparse linear
least-squares problem, solved with weights that leave out cells the model can't describe (a bright star's halo).
What E shows along each edge, up to REACH cells in, beyond the smooth surface through the inside, is a strip: a
brightness for each distance from the edge, which may change evenly along it.

**What the frames can't tell apart counts as sky.** E is held towards zero (PRIOR), S isn't. When the framing
hardly moved, both would explain a strip equally well, and then it goes to S. So each measurement also says, for every
edge, what share of a strip it would have found ("seen"): the same system is solved for a strip of known size.

**Decided** when nights are combined (decide). An error of the flat is the same on every night and target that used
the flat, so each measurement is also kept with the shared masters, and all of a flat's count together: each
divided by the share of a strip that it sees at that edge, and none that sees less than SEES, whose "nothing there"
says nothing (#1730). A strip is corrected only when it is CLEAR times as large as its uncertainty, or ALONE times when one group of
frames is all there is: what else changed in one night can look like a strip.

**Corrected** in each stack before it is combined (correct): the strip, placed as each frame lay in the stack and
times that frame's sky. The inside of the frame and the stack's own file are never changed.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np
from astrocore import SHARED_CALIBRATION_DIR, layout, localnorm
from astrocore.events import write_json

SIDES = ("left", "right", "top", "bottom")
STEP = 4 * localnorm.CELL   # S is a grid with a node every STEP full-resolution pixels (two cells)
GRID = 4                    # E is a grid with a node every GRID cells (256 px)
REACH = 8                   # a strip reaches this many cells (512 px) in from an edge
KNOT = 2                    # ... with a value every KNOT cells, straight lines between
MIN_FRAMES = 8              # fewer frames: not tried
PRIOR = 0.01                # how far off a flat is expected to be (a share of the sky)
DEGREE = 3                  # the smooth surface through the inside, as the finish takes away (finish.background_degree)
CAUTION = 10.0              # the cells' scatter counts this many times when E is held towards zero: errors of
                            # neighbouring cells aren't independent
MATCHED = 0.02              # how well the frames' brightness is matched: bright nebula counts less by it
PARTS = 8                   # solutions that each leave out one part of the night, for the uncertainty
CLEAR = 4.0                 # a strip is corrected when it is this many times its uncertainty
ALONE = 8.0                 # ... or this many, when only one group of frames speaks for it
LEAST = 0.002               # ... and at least this share of the sky
SURE = 0.001                # one group's uncertainty counts as at least this much
SEES = 0.5                  # a group that finds less than this share of a strip at an edge doesn't count there
SHARED = "flat_edges"       # the folder of every night's measurements, beside the shared masters


def _bilinear(x: np.ndarray, y: np.ndarray, nx: int, ny: int):
    """For points x, y on a grid of nx x ny nodes: the four nodes round each and their weights."""
    a = np.clip(np.floor(x).astype(int), 0, nx - 2)
    b = np.clip(np.floor(y).astype(int), 0, ny - 2)
    fx, fy = x - a, y - b
    for da, wa in ((0, 1 - fx), (1, fx)):
        for db, wb in ((0, 1 - fy), (1, fy)):
            yield (b + db) * nx + a + da, wa * wb


def _nodes(n: int) -> int:
    return -(-(n - 1) // GRID) + 1


def strips(shape: tuple[int, int]) -> np.ndarray:
    """The strips' building blocks as maps of the cells, (sides, values from the edge inwards, 2, gh, gw): the strip at
    each distance from each edge, once even along the edge and once rising along it from -1 to 1."""
    gh, gw = shape
    yy, xx = np.mgrid[0:gh, 0:gw].astype(float)
    away = (xx, gw - 1 - xx, yy, gh - 1 - yy)
    along = (yy / max(gh - 1, 1) * 2 - 1, xx / max(gw - 1, 1) * 2 - 1)
    out = np.zeros((4, REACH // KNOT, 2, gh, gw))
    for s in range(4):
        for j in range(REACH // KNOT):
            hat = np.clip(1 - np.abs(away[s] / KNOT - j), 0, 1)
            out[s, j] = hat, hat * along[s // 2]
    return out


def _system(maps: list, where: list, k: list, levels: list):
    """The least-squares system for one colour: matrix, values, each row's frame, and how many columns
    are S's and how many come before E's."""
    from scipy import sparse
    shape = maps[0].shape
    gh, gw = shape
    yy, xx = np.mgrid[0:gh, 0:gw]
    x0, y0 = min(w[0].min() for w in where), min(w[1].min() for w in where)
    nx = int((max(w[0].max() for w in where) - x0) / STEP) + 2
    ny = int((max(w[1].max() for w in where) - y0) / STEP) + 2
    u, v = xx / max(gw - 1, 1) * 2 - 1, yy / max(gh - 1, 1) * 2 - 1
    slopes = (np.ones(shape), u, v, u * u, u * v, v * v)
    n_sky, n = nx * ny, len(maps)
    first = n_sky + len(slopes) * n
    rows, cols, vals, data, frame = [], [], [], [], []
    at = 0
    for i, z in enumerate(maps):
        ok = np.isfinite(z)
        r = at + np.arange(int(ok.sum()))
        for c, w in _bilinear((where[i][0][ok] - x0) / STEP, (where[i][1][ok] - y0) / STEP, nx, ny):
            rows.append(r), cols.append(c), vals.append(w / k[i])
        for t, plane in enumerate(slopes):
            rows.append(r), cols.append(np.full(len(r), n_sky + len(slopes) * i + t)), vals.append(plane[ok])
        for c, w in _bilinear(xx[ok] / GRID, yy[ok] / GRID, _nodes(gw), _nodes(gh)):
            rows.append(r), cols.append(first + c), vals.append(w * levels[i])
        data.append(z[ok].astype(np.float64)), frame.append(np.full(len(r), i))
        at += len(r)
    a = sparse.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                          shape=(at, first + _nodes(gw) * _nodes(gh)))
    return a, np.concatenate(data), np.concatenate(frame), n_sky, first


def _normal(a, b, w) -> tuple:
    aw = a.multiply(w[:, None]).tocsr()
    return aw.T @ aw, aw.T @ (b * w)


def _solve(normal, right, first: int, scatter: float) -> np.ndarray:
    """The solution for a right-hand side, or for several (one a column)."""
    from scipy import sparse
    from scipy.sparse.linalg import splu
    hold = np.full(len(right), 1e-6)
    hold[first:] = CAUTION * (scatter / PRIOR) ** 2
    return splu((normal + sparse.diags(hold)).tocsc()).solve(right)


def _strip_values(nodes: np.ndarray, blocks: np.ndarray) -> np.ndarray:
    """The strips in a solution's E, as values for the blocks (sides, distances, 2): what stands out along each
    edge from the smooth surface through the inside of the frame."""
    shape = gh, gw = blocks.shape[-2:]
    yy, xx = np.mgrid[0:gh, 0:gw]
    e = np.zeros(shape)
    for c, w in _bilinear(xx / GRID, yy / GRID, _nodes(gw), _nodes(gh)):
        e += nodes[c] * w
    u, v = xx / gw * 2 - 1, yy / gh * 2 - 1
    t = np.stack([u ** i * v ** j for i in range(DEGREE + 1) for j in range(DEGREE + 1 - i)], -1)
    band = blocks[:, :, 0].sum(axis=1) > 0
    out = np.zeros(blocks.shape[:3])
    for pair in ((0, 1), (2, 3)):
        inside = ~band[pair[0]] & ~band[pair[1]]
        left = e - t @ np.linalg.lstsq(t[inside], e[inside], rcond=None)[0]
        for s in pair:
            out[s] = np.linalg.lstsq(blocks[s][..., band[s]].reshape(-1, int(band[s].sum())).T, left[band[s]],
                                     rcond=None)[0].reshape(out.shape[1:])
    return out


def _known(blocks: np.ndarray) -> np.ndarray:
    """A strip at each edge, of size 1 and fading to nothing over REACH, as maps (sides, gh, gw)."""
    fade = 1 - np.arange(blocks.shape[1]) * KNOT / REACH
    fade /= fade[:len(fade) // 2].mean()
    return np.einsum("j,sjyx->syx", fade, blocks[:, :, 0])


def _colour(maps: list, where: list, k: list, blocks: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The strips' values for one colour, the same from the solutions that leave out a part of the night, and the
    share of a known strip that is found at each edge."""
    levels = [float(np.nanmedian(z)) for z in maps]
    a, b, frame, n_sky, first = _system(maps, where, k, levels)
    w = np.ones(len(b))
    scatter = 1.4826 * float(np.nanmedian([np.nanmedian(np.abs(np.diff(z, axis=1))) for z in maps])) / np.sqrt(2)
    for _ in range(4):
        s = _solve(*_normal(a, b, w), first, max(scatter, 1e-9))
        r = b - a @ s
        scatter = max(1.4826 * float(np.median(np.abs(r))), 1e-9)
        bright = a[:, :n_sky] @ s[:n_sky]                  # matching the frames' brightness errs with the light there is
        noise = np.hypot(scatter, MATCHED * np.abs(bright - np.median(bright)))
        w = scatter / noise / np.sqrt(1 + (r / (2.5 * noise)) ** 2)
    part = frame * PARTS // (frame.max() + 1)
    sums = [_normal(a[part == p], b[part == p], w[part == p]) for p in range(PARTS)]
    whole, right = sum(n for n, _ in sums), sum(q for _, q in sums)
    others = [_solve(whole - n, right - q, first, scatter)[first:] for n, q in sums]
    put_in = np.stack([np.concatenate([lv * p[np.isfinite(z)] for z, lv in zip(maps, levels, strict=True)])
                       for p in _known(blocks)], -1)
    found = _solve(whole, a.T @ (put_in * w[:, None] ** 2), first, scatter)[first:]
    seen = np.array([_size(_strip_values(found[:, i], blocks))[i] for i in range(4)])
    return _strip_values(s[first:], blocks), np.array([_strip_values(o, blocks) for o in others]), seen


def _where(cells: dict, i: int, shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    x, y = localnorm.centres(shape)
    m = cells["m"][i]
    return m[0, 0] * x + m[0, 1] * y + m[0, 2], m[1, 0] * x + m[1, 1] * y + m[1, 2]


def measure(cells: dict) -> dict:
    """The strips along the edges in one group's frames (sky_cells.npz): {"used": True, "values" (sides,
    distances, 2, colours) and "parts" (the same strips' sizes from the solutions that leave out a part of the night) as
    shares of the sky, "seen": the share of a strip that these frames would show at each edge, "sky": the colours' levels}, or {"used": False, "reason"}."""
    maps, which = cells["maps"], cells["which"]
    shape = maps.shape[1:3]
    if len(maps) < MIN_FRAMES:
        return {"used": False, "reason": f"only {len(maps)} frames (needs {MIN_FRAMES})"}
    if min(shape) < 3 * REACH:
        return {"used": False, "reason": "the frames are too small"}
    sky = np.nanmedian(maps, axis=(1, 2))
    if not (sky > 0).all():
        return {"used": False, "reason": "the sky is too dark"}
    where = [_where(cells, i, shape) for i in which]
    blocks = strips(shape)
    got = [_colour(list(maps[..., c]), where, [float(cells["k"][i]) for i in which], blocks) for c in range(3)]
    level = sky.mean(axis=0)
    return {"used": True, "frames": len(maps), "sky": level.tolist(),
            "seen": np.round(np.stack([g[2] for g in got], -1) @ level / level.sum(), 3).tolist(),
            "moved_px": [round(float(np.ptp([w[a].mean() for w in where]))) for a in (0, 1)],
            "values": np.stack([g[0] for g in got], -1).tolist(),
            "parts": np.stack([_size(g[1]) for g in got], -1).tolist()}


def _size(values: np.ndarray) -> np.ndarray:
    """A strip's size (..., sides): its mean over the outer half."""
    return values[..., :REACH // KNOT // 2, 0].mean(axis=-1)


def _error(parts: np.ndarray) -> np.ndarray:
    """The uncertainty of what `parts` (parts first) are the leave-one-out solutions of."""
    return np.maximum(np.sqrt((PARTS - 1) / PARTS * ((parts - parts.mean(axis=0)) ** 2).sum(axis=0)), SURE)


def _together(sizes: np.ndarray, errors: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Several groups' sizes as one (groups first): the weighted mean, its uncertainty (larger when the
    groups differ by more than their own uncertainties) and each group's weight."""
    w = 1 / errors ** 2
    total = w.sum(axis=0)
    mean = (w * sizes).sum(axis=0) / total
    off = ((sizes - mean) ** 2 * w).sum(axis=0) / max(len(sizes) - 1, 1)
    return mean, np.sqrt(np.maximum(off, 1.0) / total), w / total


def decide(evidence: list[dict]) -> tuple[np.ndarray, dict]:
    """What a flat's measurements say together: the values to correct (sides, distances, 2, colours), zero where
    nothing is, and the report's entry for each edge. A measurement without "seen" (an earlier version's) doesn't count."""
    evidence = [e for e in evidence if e.get("used") and "seen" in e]
    out = np.zeros((4, REACH // KNOT, 2, 3))
    info = {"groups": len(evidence), "edges": {}}
    if evidence:
        for s, side in enumerate(SIDES):
            out[s], info["edges"][side] = _decide_edge([e for e in evidence if e["seen"][s] >= SEES], s)
    return out, info


def _decide_edge(evidence: list[dict], s: int) -> tuple[np.ndarray, dict]:
    """decide for one edge, from the groups that can see it."""
    nothing = np.zeros((REACH // KNOT, 2, 3))
    if not evidence:
        return nothing, {"percent": 0.0, "error": None, "percent_rgb": [0.0] * 3, "groups": 0, "corrected": False}
    seen = np.array([e["seen"][s] for e in evidence])
    values = np.array([e["values"][s] for e in evidence]) / seen[:, None, None, None]       # groups, distances, 2, colours
    parts = np.array([[p[s] for p in e["parts"]] for e in evidence])                        # groups, parts, colours
    sizes = _size(np.moveaxis(values, -1, 1))                                               # groups, colours
    # judged in brightness, all colours together; then each colour's own amount
    sky = np.array([np.array(e["sky"]) / sum(e["sky"]) for e in evidence])
    bright, error, _ = _together((sizes * sky).sum(axis=1), np.array([_error(p @ c) for p, c in zip(parts, sky, strict=True)]) / seen)
    mean, doubt, w = _together(sizes, np.array([_error(p) for p in parts]) / seen[:, None])
    use = bool(abs(bright) >= max((CLEAR if len(evidence) > 1 else ALONE) * error, LEAST))
    info = {"percent": round(100 * float(bright), 2), "error": round(100 * float(error), 2),
            "percent_rgb": [round(100 * float(v), 2) for v in mean], "groups": len(evidence), "corrected": use}
    return (np.einsum("gdac,gc->dac", values, w) * mean ** 2 / (mean ** 2 + doubt ** 2) if use else nothing), info


def correction(cells: dict, values: np.ndarray) -> np.ndarray:
    """What the strips added to a stack, in cells of its reference frame (gh, gw, 3): each frame's, where it lay in
    the stack and times its sky, weighted as the frames were."""
    shape = cells["maps"].shape[1:3]
    gh, gw = shape
    step = 2 * localnorm.CELL
    h, w = (int(v) for v in cells["shape"])
    x, y = localnorm.centres(shape)
    flat = np.tensordot(values, strips(shape), axes=((0, 1, 2), (0, 1, 2)))         # colours, gh, gw
    total, weight = np.zeros((*shape, 3)), np.zeros(shape)
    for m, k, wgt, bg in zip(cells["m"], cells["k"], cells["w"], cells["bg"], strict=True):
        inv = np.linalg.inv(np.vstack([m, [0, 0, 1]]))
        u, v = (inv[a, 0] * x + inv[a, 1] * y + inv[a, 2] for a in (0, 1))
        inside = (u > -step / 2) & (v > -step / 2) & (u < w + step / 2) & (v < h + step / 2)
        gx, gy = np.clip((u + 0.5) / step - 0.5, 0, gw - 1), np.clip((v + 0.5) / step - 0.5, 0, gh - 1)
        for c in range(3):
            here = sum(flat[c].ravel()[at] * part for at, part in _bilinear(gx, gy, gw, gh))
            total[..., c] += np.where(inside, here, 0) * wgt * k * bg[c]
        weight += inside * wgt
    return (total / np.maximum(weight, 1e-9)[..., None]).astype(np.float32)


def _cells(folder: Path) -> dict:
    with np.load(layout.at(folder, "sky_cells.npz")) as z:                         # closed again: Windows can't replace an open file
        return {k: z[k] for k in z.files}


def shared_folder(library: Path, settings: dict) -> Path:
    return Path(library) / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / SHARED


def _flat_of(calibration: Path, group: str) -> str | None:
    """The name of the flat master a group used (its settings' and files' hash is in it), or None: no flat, or
    one made from the lights themselves."""
    try:
        found = json.loads((Path(calibration) / "calibration.json").read_text(encoding="utf-8"))
        master = found["masters"][found["groups"][group]["sets"]["flat"]]["file"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return re.split(r"[\\/]", master)[-1].removesuffix(".npy")


def measure_night(stacks: Path, groups: list[str], calibration: Path, shared: Path, name: str, rep) -> None:
    """Every stacked group's strips (measure), written beside its stack and to its flat's folder in `shared`, as
    <name>_<group>.json. name: the target's and night's, so that a new run replaces its earlier measurement."""
    for group in groups:
        try:
            cells = _cells(Path(stacks) / group)
        except (OSError, ValueError):
            continue
        flat = _flat_of(calibration, group)
        if flat is None:
            continue
        rep.info(f"{group}: looking for light the flat leaves along the edges")
        found = {"flat": flat, "of": f"{name} {group}", **measure(cells)}
        write_json(layout.to(Path(stacks) / group, "flat_edges.json"), found)
        if found["used"]:
            _keep(found, shared)


def _keep(found: dict, shared: Path) -> None:
    """A measurement in its flat's folder, in place of the same night's and group's from before."""
    to = _of_flat(shared, found["flat"]) / (re.sub(r"[^\w.-]+", "_", found["of"]) + ".json")
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    write_json(part, found)
    os.replace(part, to)


def _of_flat(shared: Path, flat: str) -> Path:
    """A flat's folder, by the hash at the end of its master's name (short: Windows limits a path's length)."""
    return Path(shared) / flat.rsplit("_", 1)[-1]


def _evidence(own: dict, shared: Path | None) -> list[dict]:
    """The measurements of the flat a stack used, by name: every one in the shared folder, and its own."""
    found = {own["of"]: own}
    for p in sorted(_of_flat(shared, own["flat"]).glob("*.json")) if shared else []:
        try:
            e = json.loads(p.read_text(encoding="utf-8"))
            found.setdefault(e["of"], e)
        except (OSError, ValueError, KeyError):
            continue
    return [found[k] for k in sorted(found)]


def correct(stack: np.ndarray, folder: Path, shared: Path | None) -> dict:
    """Takes the flat's strips off a stack, in place. Returns the report's entry ({} when the stack has no
    measurement: an earlier version's, or without a flat)."""
    import cv2
    try:
        own = json.loads(layout.at(folder, "flat_edges.json").read_text(encoding="utf-8"))
        cells = _cells(Path(folder))
        if own.get("used") and "seen" not in own:         # an earlier version's: measured again, its own file left alone
            own = {"flat": own["flat"], "of": own["of"], **measure(cells)}
            if own["used"] and shared:
                _keep(own, shared)
        evidence = _evidence(own, shared)
    except (OSError, ValueError, KeyError):
        return {}
    values, info = decide(evidence)
    info["measured_in"] = [e["of"] for e in evidence if e.get("used") and "seen" in e]
    if not values.any():
        return info
    off = correction(cells, values)
    h, w = stack.shape[:2]
    scale = w / float(cells["shape"][1])                                 # above 1 for a drizzled stack
    step = 2 * localnorm.CELL * scale
    big = (int(round(off.shape[1] * step)), int(round(off.shape[0] * step)))
    for c in range(3):
        stack[..., c] -= cv2.resize(off[..., c], big, interpolation=cv2.INTER_LINEAR)[:h, :w]
    return info
