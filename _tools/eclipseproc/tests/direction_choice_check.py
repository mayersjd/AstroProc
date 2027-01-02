"""Which of two directions of the Moon over the Sun the HDR stage believes (#1750): the partial phases' or that of the detail
next to the limb, and the corona's own word when they differ. About a minute.

Synthetic raw frames of nine exposure runs through totality: a corona with fine structure that stands still on the Sun, a Moon
crossing it at a known speed and direction, a field that turns slowly, a mount that drifts, and noise. In a "misled" eclipse
the detail next to the Moon moves as if the Moon went 7 degrees another way, as glare can, so that the search there finds a
clear direction, and a wrong one. The partial phases' answer is given, right or as after the camera was turned.

Run from the tool's folder:  python tests/direction_choice_check.py
"""
from __future__ import annotations

import functools
import io
import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402
from eclipseproc import align, hdr  # noqa: E402
from eclipseproc import frames as F  # noqa: E402
from astrocore.events import Reporter  # noqa: E402

N, R = 800, 240.0                    # the half-resolution frame and the Moon's radius on it (px)
C = (N - 1) / 2
SPEED, ANGLE, TURN = 0.11, -146.0, 0.0015          # px/s, degrees (x right, y down) at mid-totality, degrees/s
MISLED = (-153.0, 0.0030)                          # what the detail next to the Moon says in a misled eclipse
TIMES = [0, 15, 30, 45, 60, 100, 120, 178, 188.0]  # the runs' middles (s); each has three frames, 2 s apart
MID = 90.0
CAL = (str(Path(__file__).resolve().parent / "no-masters"), False, 0.0, 0.15)
BLACK = 2048.0


@functools.lru_cache(maxsize=4)
def sun(seed: int, detail: bool) -> np.ndarray:
    """The corona on the Sun's own grid, which is larger than a frame."""
    n = N + 80
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n] - (n - 1) / 2
    r = np.hypot(xx, yy)
    img = 3000.0 * (np.maximum(r, 0.9 * R) / R) ** -5
    if detail:
        rough = cv2.GaussianBlur(rng.normal(0, 1, (n, n)), (0, 0), 3)
        img *= 1 + 0.05 * rough / rough.std()
    return img


def moon_at(t: float) -> tuple[float, float]:
    """The Moon's place in a frame: the mount drifts."""
    return C + 5.0 * math.sin(t / 40), C + 0.03 * (t - MID)


def frame_map(t: float, angle: float, turn: float) -> np.ndarray:
    """A frame's pixel -> the Sun's grid (the Moon's place at MID in its middle), if the Moon goes that way and the field turns so."""
    th, dt = math.radians(turn * (t - MID)), t - MID
    v = SPEED * dt * np.array([math.cos(math.radians(angle)), math.sin(math.radians(angle))])
    c, s = math.cos(th), math.sin(th)
    mx, my = moon_at(t)
    o = (N + 79) / 2
    return np.array([[c, s, v[0] + o - c * mx - s * my], [-s, c, v[1] + o + s * mx - c * my]])


def draw(path) -> tuple:
    """A raw frame. Its name says which eclipse and when: <misled|plain|smooth>_<ms>.CR2."""
    kind, ms = Path(path).stem.split("_")
    t = int(ms) / 1000
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    img = cv2.warpAffine(sun(914, kind != "smooth"), frame_map(t, ANGLE, TURN), (N, N), flags=flags)
    yy, xx = np.mgrid[0:N, 0:N]
    mx, my = moon_at(t)
    r = np.hypot(xx - mx, yy - my)
    if kind != "plain":
        other = cv2.warpAffine(sun(1750, True), frame_map(t, *MISLED), (N, N), flags=flags)
        img = np.where(r < 1.12 * R, other, img)
    img = cv2.GaussianBlur(np.where(r < R, 15.0, img), (0, 0), 1.0)
    raw = BLACK + np.repeat(np.repeat(img, 2, 0), 2, 1)
    raw += np.random.default_rng(_spawn.seed_of(Path(path).name)).normal(0, 25.0, raw.shape)
    return raw.astype(np.float32), {"black": [BLACK] * 4, "white": 16383.0, "cfa": [[0, 1], [3, 2]], "shape": raw.shape}


def frames(kind: str) -> tuple[list, dict]:
    """The frames as the HDR stage lists them, and what it knows of each once its Moon is fitted."""
    frames_in, prepared = [], {}
    blank = (np.random.default_rng(3).normal(0, 1, (200, 200)).astype(np.float32), np.ones((200, 200), np.uint8))   # nothing for ECC
    for i, mid in enumerate(TIMES):
        for t in (mid, mid + 2, mid + 4):
            name = f"{kind}_{round(t * 1000)}.CR2"
            frames_in.append({"id": name, "path": name, "iso": 100, "exp": 0.001 * 2 ** i, "t": t, "run": f"{i + 1:02d}"})
            cx, cy = moon_at(t)
            prepared[name] = {"moon": {"ok": True, "cx": cx, "cy": cy, "r": R}, "reg": blank}
    return frames_in, prepared


def phases(off: float = 0.0) -> dict:
    """What composite.moon_direction gives, 0.2 degrees off, and by `off` more where the camera was turned after them."""
    return {"clear": True, "angle_deg": ANGLE + 0.2 + off, "rot_deg_s": TURN - 0.00005, "t0": MID, "phases": 6, "rms_deg": 0.2}


def drift_of(sol: dict, frames_in: list) -> float:
    """How far (px) a place on the Sun by the limb moves on the solved grid, at most, from the first run to the last."""
    a = np.radians(range(0, 360, 30))
    pts = np.array([(N + 79) / 2 + 1.05 * R * np.cos(a), (N + 79) / 2 + 1.05 * R * np.sin(a), np.ones(len(a))])
    seen = []
    for f in (frames_in[0], frames_in[-1]):
        inframe = np.linalg.inv(np.vstack([frame_map(f["t"], ANGLE, TURN), [0, 0, 1]])) @ pts
        seen.append((np.linalg.inv(sol["maps"][f["id"]]) @ inframe)[:2])
    return float(np.hypot(*(seen[1] - seen[0])).max())


def placed(kind: str, from_phases) -> tuple[dict, str, dict, float]:
    """The direction's search and the frames' alignment, as the HDR stage runs them: (the direction, the log, the alignment's
    report, how far the corona then drifts)."""
    frames_in, prepared = frames(kind)
    log = io.StringIO()
    rep = Reporter("t", stream_human=log)
    got = hdr.find_direction(frames_in, prepared, CAL, 1, SPEED, from_phases, 2, rep)
    listed = [{**f, "t_eff": f["exp"], "reg": prepared[f["id"]]["reg"], "moon": prepared[f["id"]]["moon"]} for f in frames_in]
    sol = align.solve(listed, moon_speed=SPEED, limb=got, log=rep.info)
    print("  | " + log.getvalue().strip().replace("\n", "\n  | "))
    return got, log.getvalue(), sol["report"], drift_of(sol, frames_in)


def check_limb_misled() -> None:
    alone, _log, _rep, off = placed("misled", lambda: None)
    assert alone["clear"] and abs(alone["angle_deg"] - ANGLE) > 4, alone        # the eclipse does mislead the search
    got, log, rep, left = placed("misled", phases)
    chk = rep["moon_direction_check"]
    print(f"the corona by the limb drifts by {off:.1f} px from the first run to the last with the limb's direction, by {left:.2f} px "
          "with the one chosen")
    assert off > 3 and left < 1.0, (off, left)
    assert chk["used"] == "phases" and chk["left_px"]["phases"] < chk["left_px"]["limb"] and rep["moon_direction_from_phases"], chk
    assert rep["moon_direction_from_limb"] is None and "check" not in rep["moon_direction_from_phases"]
    assert abs(chk["left_px"]["limb"] / 2 - off) < 1.5, (chk, off)                # measured, against what it is
    assert "the partial phases' is used" in log and "6 partial phases" in log and "limb says" in log, log


def check_camera_turned() -> None:
    """Turned by 15 degrees between the partial phases and totality: the limb is right, and the corona says so."""
    got, log, rep, left = placed("plain", lambda: phases(15.0))
    print(f"a camera turned before totality: the corona drifts by {left:.2f} px")
    assert rep["moon_direction_check"]["used"] == "limb" and left < 1.0 and "the limb's is used" in log, (rep["moon_direction_check"], left)
    assert rep["moon_direction_from_limb"] and rep["moon_direction_from_phases"] is None


def check_they_agree() -> None:
    """Nothing to settle: the partial phases' direction, and no frames read again."""
    made = hdr._corona_run_one
    hdr._corona_run_one = None
    try:
        frames_in, prepared = frames("plain")
        limb = {"clear": True, "angle_deg": ANGLE - 0.3, "rot_deg_s": TURN, "t0": MID, "runs": 9, "score": 0.3, "rival": 0.1}
        log = io.StringIO()
        got = hdr.choose_direction(limb, phases(), frames_in, prepared, CAL, 1, SPEED, 2, Reporter("t", stream_human=log))
    finally:
        hdr._corona_run_one = made
    assert got["phases"] == 6 and got["check"]["used"] == "phases" and got["check"]["left_px"] is None and "They agree" in log.getvalue()
    print("the two agree: the partial phases' direction, without measuring")


def check_corona_without_detail() -> None:
    """A corona too smooth to tell: the partial phases', and the log warns."""
    got, log, rep, _left = placed("smooth", lambda: phases(15.0))
    assert got["phases"] and (got["check"]["used"], got["check"]["left_px"]) == ("phases", None), got
    assert "too little detail" in log and "hdr.moon_direction to fit" in log, log


def check_both_wrong() -> None:
    got, log, rep, _left = placed("misled", lambda: phases(25.0))
    print("both wrong: " + str({k: round(v, 1) for k, v in rep["moon_direction_check"]["left_px"].items()}))
    assert "with either direction" in log, log


def check_frames_compared() -> None:
    """Up to three frames of a run, of at most DIRECTION_RUNS runs, and those that show the most."""
    frames_in, prepared = [], {}
    for k in range(40):
        for i in range(10):
            f = {"id": f"{k}-{i}", "t": 10.0 * k + i, "run": f"{k:02d}"}
            frames_in.append(f)
            prepared[f["id"]] = {"moon": {"ok": i > 1}, "reg": (None, np.full((10, 10), int(k % 2)))}
    use = hdr._corona_frames(frames_in, prepared)
    assert len(use) == hdr.DIRECTION_RUNS and all(len(fs) == 3 and int(fs[0]["run"]) % 2 for fs in use), use
    assert [f["id"] for f in hdr._corona_frames(frames_in[:10], prepared)[0]] == ["0-3", "0-6", "0-8"]


def main() -> int:
    F.read_mosaic = draw
    _spawn.share()
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"direction choice checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
