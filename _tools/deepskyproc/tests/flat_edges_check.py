"""The light that a flat leaves along an edge, told from faint nebula there (deepskyproc.flatedges): made-up nights
with a known answer. No raw files, no worker processes; about a minute. Run:
    python tests/flat_edges_check.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import deepskyproc  # noqa: E402, F401  (finds astrocore)
from astrocore import localnorm  # noqa: E402
from deepskyproc import flatedges  # noqa: E402
from astrocore import layout  # noqa: E402

FAILS: list[str] = []
H, W = 2348, 3522
SKY = (30.0, 60.0, 42.0)
STRIP, NEBULA = 0.01, 0.6       # 1 % of the sky, and 0.6 counts (1 % of the green sky): as bright as each other


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)


def strip(x):
    """The flat's error at x on the sensor: a share of the sky, along the left edge."""
    return STRIP * np.clip(1 - x / 450, 0, 1)


def nebula(u, v):
    """Faint nebula all along the left edge of the reference frame, in counts."""
    return NEBULA * np.clip(1 - u / 550, 0, 1) * (1 + 0.3 * np.sin(v / 300))


def night(seed: int, move: tuple, flat_off: bool, neb: bool, n: int = 30) -> dict:
    """A group's sky_cells: frames drifting by move over the night, under a sky that brightens and a gradient that
    changes its shape."""
    rng = np.random.default_rng(seed)
    x, y = localnorm.centres((-(-H // 64), -(-W // 64)))
    maps, ms = [], []
    for t in np.linspace(-0.5, 0.5, n):
        dx, dy = move[0] * t + rng.normal(0, 4), move[1] * t + rng.normal(0, 4)
        sky = np.array(SKY) * (1 + 0.1 * t)
        z = np.zeros((*x.shape, 3))
        z += sky * (1 + (strip(x) if flat_off else 0 * x))[..., None]
        z += ((nebula(x + dx, y + dy) if neb else 0) + 0.8 * t * ((x / W) ** 2 - y / H))[..., None]
        maps.append((z + rng.normal(0, 0.3, z.shape)).astype(np.float32))
        ms.append([[1, 0, dx], [0, 1, dy]])
    return {"maps": np.stack(maps), "which": np.arange(n), "shape": np.array([H, W]), "m": np.array(ms, float),
            "k": np.ones(n), "w": np.ones(n), "bg": np.array([np.median(m, axis=(0, 1)) for m in maps])}


def stack_of(cells: dict, flat_off: bool, neb: bool) -> tuple[np.ndarray, np.ndarray]:
    """(The stack of such a night, without noise; the same without the flat's error.)"""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    clean = np.empty((H, W, 3), np.float32)
    clean[:] = np.array(SKY, np.float32)
    if neb:
        clean += nebula(x, y)[..., None]
    left = np.zeros((H, W), np.float32)
    if flat_off:
        for m in cells["m"]:
            left += strip(np.maximum(x - m[0, 2], 0)) / len(cells["m"])
    return clean + left[..., None] * np.array(SKY, np.float32), clean


def edge(a: np.ndarray) -> float:
    """The left edge's green level, in counts above the inside."""
    return float(a[300:-300, :100, 1].mean() - a[300:-300, 1500:2000, 1].mean())


def put(root: Path, name: str, cells: dict, flat: str = "flat_Flats_0123456789ab") -> Path:
    """A night's stack folder as the stack stage leaves it, measured (measure_night)."""
    folder = root / name / "stacks" / "g"
    folder.mkdir(parents=True)
    np.savez_compressed(folder / "sky_cells.npz", **cells)
    cal = layout.to(root / name, "calibration")
    cal.mkdir()
    (cal / "calibration.json").write_text(json.dumps(
        {"groups": {"g": {"sets": {"flat": "F"}}}, "masters": {"F": {"file": "D:\\masters\\" + flat + ".npy"}}}),
        encoding="utf-8")
    flatedges.measure_night(folder.parent, ["g"], cal, root / "shared", name, Quiet())
    return folder


class Quiet:
    def info(self, *_a, **_k) -> None:
        pass


def test_strip_or_nebula() -> None:
    kinds = {"strip": (True, False), "nebula": (False, True), "both": (True, True)}
    for k, (kind, (flat_off, neb)) in enumerate(kinds.items()):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            nights = [night(10 * k + i, move, flat_off, neb) for i, move in enumerate(((450, 300), (-350, 400)))]
            folders = [put(root, f"night {i}", c) for i, c in enumerate(nights)]
            stack, clean = stack_of(nights[0], flat_off, neb)
            before = stack.copy()
            info = flatedges.correct(stack, folders[0], root / "shared")
            done = [s for s, v in info["edges"].items() if v["corrected"]]
            if flat_off:
                check(f"{kind}: only the flat's strip goes, along its own edge",
                      done == ["left"] and abs(edge(stack) - edge(clean)) < 0.35 * abs(edge(before) - edge(clean)),
                      f"{done}, left edge {edge(before):.2f} -> {edge(stack):.2f}, should be {edge(clean):.2f}")
                check(f"{kind}: the inside of the stack isn't touched",
                      np.array_equal(stack[600:-600, 900:-900], before[600:-600, 900:-900]))
            else:
                check(f"{kind}: faint nebula along an edge stays, to the last bit",
                      not done and np.array_equal(stack, before), str(info["edges"]["left"]))


def test_no_movement() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        folders = [put(root, f"night {i}", night(40 + i, (0, 0), True, False)) for i in range(2)]
        stack, _ = stack_of({"m": np.array([[[1, 0, 0], [0, 1, 0]]], float)}, True, False)
        before = stack.copy()
        info = flatedges.correct(stack, folders[0], root / "shared")
        check("frames that never moved can't tell: the strip is left alone",
              np.array_equal(stack, before), str(info["edges"]["left"]))


def test_nights_that_see_nothing_dont_count() -> None:
    """A flat shared by nights that moved and nights that hardly did (#1730): the ones that can't see the edge find
    no strip, all sure of it, and that isn't evidence against one."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        nights = [night(60 + i, move, True, False, n) for i, (move, n) in enumerate(
            (((450, 300), 24), ((-350, 400), 24), ((20, 300), 12), ((-15, 250), 12), ((10, -20), 12)))]
        folders = [put(root, f"night {i}", c) for i, c in enumerate(nights)]
        seen = [json.loads(layout.at(f, "flat_edges.json").read_text(encoding="utf-8"))["seen"][0] for f in folders]
        check("each night says what it can see of the left edge", min(seen[:2]) > 0.7 and max(seen[2:]) < 0.3, str(seen))
        stack, clean = stack_of(nights[0], True, False)
        before = stack.copy()
        left = flatedges.correct(stack, folders[0], root / "shared")["edges"]["left"]
        check("the strip is corrected, though three of the five nights don't see it",
              left["corrected"] and left["groups"] == 2 and abs(edge(stack) - edge(clean)) < 0.25 * abs(edge(before) - edge(clean)),
              f"{left}, left edge {edge(before):.2f} -> {edge(stack):.2f}, should be {edge(clean):.2f}")


def test_what_a_group_says_it_sees() -> None:
    """The share is the one that a strip put into the frames comes out with."""
    cells = night(70, (90, 60), False, True, 16)
    with_strip = dict(cells, maps=cells["maps"] * (1 + strip(localnorm.centres(cells["maps"].shape[1:3])[0]))[None, ..., None])
    a, b = flatedges.measure(cells), flatedges.measure(with_strip)
    size = [flatedges._size(np.moveaxis(np.array(m["values"]), -1, 0))[1, 0] for m in (a, b)]
    full = float(strip(64 * flatedges.KNOT * np.arange(flatedges.REACH // flatedges.KNOT // 2)).mean())
    check("a group sees as much of a strip as it says", 0.3 < a["seen"][0] < 0.8 and abs((size[1] - size[0]) / full - a["seen"][0]) < 0.15,
          f"says {a['seen'][0]:.2f}, found {(size[1] - size[0]) / full:.2f}")


def test_together() -> None:
    """How groups of frames count together, on measurements written by hand."""
    def says(left: float, error: float, of: str, seen: float = 1.0) -> dict:
        values = np.zeros((4, flatedges.REACH // flatedges.KNOT, 2, 3))
        values[0, :, 0] = left
        n = flatedges.PARTS
        parts = np.zeros((n, 4, 3))
        parts[:, 0] = left + error * np.sqrt(n / (n - 1)) * np.resize([1, -1], n)[:, None] / np.sqrt(n)
        return {"used": True, "of": of, "flat": "f_1", "sky": list(SKY), "seen": [seen] * 4, "values": values.tolist(), "parts": parts.tolist()}

    def corrected(*e) -> bool:
        return flatedges.decide(list(e))[1]["edges"].get("left", {}).get("corrected", False)
    a, b = says(0.010, 0.002, "a"), says(0.009, 0.002, "b")
    check("one group of frames has to be surer than several", not corrected(a) and corrected(a, b)
          and corrected(says(0.010, 0.001, "a")))
    check("groups that disagree don't count as sure", not corrected(a, says(0.0, 0.001, "c")))
    blind = [says(0.0005, 0.0001, f"blind {i}", 0.1) for i in range(5)]
    check("groups that can't see the edge don't count, however sure", corrected(a, b, *blind) and not corrected(*blind))
    half = flatedges.decide([says(0.005, 0.0005, "a", 0.5), says(0.005, 0.0005, "b", 0.5)])[1]["edges"]["left"]
    check("one that sees half of a strip stands for twice what it finds, and is half as sure",
          half["percent"] == 1.0 and half["error"] == round(100 * 0.002 / np.sqrt(2), 2), str(half))
    old = {k: v for k, v in a.items() if k != "seen"}
    check("a measurement from an earlier version, which doesn't say, doesn't count", not corrected(old, old, old))
    values, _ = flatedges.decide([a, b])
    check("the amount is the groups' mean", abs(values[0, 0, 0, 1] - 0.0095) < 0.0006, f"{values[0, 0, 0, 1]:.4f}")


def test_files() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        small = {k: (v[:9] if k in ("maps", "which", "m", "k", "w", "bg") else v)
                 for k, v in night(50, (300, 300), True, False).items()}
        a = put(root, "Target A/2024-01-02", small)
        put(root, "Target B/2024-01-03", small, "flat_Flats_ffffffffffff")
        found = sorted(p.relative_to(root / "shared").as_posix() for p in (root / "shared").rglob("*.json"))
        check("each measurement is kept with its flat", found == [
            "0123456789ab/Target_A_2024-01-02_g.json", "ffffffffffff/Target_B_2024-01-03_g.json"], str(found))
        cal = layout.at(root / "Target A" / "2024-01-02", "calibration")
        flatedges.measure_night(a.parent, ["g"], cal, root / "shared", "Target A/2024-01-02", Quiet())
        check("a new run replaces the night's measurement", len(list((root / "shared").rglob("*"))) == 4)
        info = flatedges.correct(np.zeros((H, W, 3), np.float32), a, root / "shared")
        check("only measurements of the same flat count", info["measured_in"] == ["Target A/2024-01-02 g"],
              str(info["measured_in"]))
        own = layout.at(a, "flat_edges.json")
        kept = root / "shared" / "0123456789ab" / "Target_A_2024-01-02_g.json"
        old = json.loads(own.read_text(encoding="utf-8"))
        del old["seen"]
        for p in (own, kept):
            p.write_text(json.dumps(old), encoding="utf-8")
        again = flatedges.correct(np.zeros((H, W, 3), np.float32), a, root / "shared")
        check("an earlier version's measurement is made again, and the run's own file stays as it was",
              again == info and "seen" in json.loads(kept.read_text(encoding="utf-8"))
              and "seen" not in json.loads(own.read_text(encoding="utf-8")))
        own.unlink()
        check("a stack from an earlier version is used as it is",
              flatedges.correct(np.zeros((H, W, 3), np.float32), a, root / "shared") == {})
        check("too few frames: nothing measured",
              not flatedges.measure({**small, "maps": small["maps"][:5], "which": small["which"][:5]})["used"])


if __name__ == "__main__":
    test_together()
    test_files()
    test_strip_or_nebula()
    test_no_movement()
    test_what_a_group_says_it_sees()
    test_nights_that_see_nothing_dont_count()
    print(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)
