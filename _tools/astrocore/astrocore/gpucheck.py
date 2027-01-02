"""The tools' `graphics` command: is there a graphics card that stacking can use, does it give the right answer, and
how fast is it (#1266).

    python -m deepskyproc graphics --install     add the wgpu package to the tool's own Python, then look
    python -m deepskyproc graphics               look: the card's name, a small stack checked against the processor's, its speed

The check makes frames of its own (a sky with noise, a trail in one of them), stacks them on the card with
astrocore.gpustack, and runs the processor's own two passes (astrocore.stack) on a strip of the same frames. Standard
library only until it runs: `info` and `--help` load it.

It also looks after the package: setup adds it to the tools that can use it (`setup_all.py`), and a run with
stack.graphics_card = auto adds it when it's missing, or another version than AstroProc's (provide(), #1719).
"""
from __future__ import annotations

import importlib
import importlib.metadata
import subprocess
import sys
import time
from pathlib import Path

PIP_SECONDS = 180          # a download of a few MB: longer than this, and a run goes on without it
_ONCE: dict = {}           # what this run has done already: looked for the package, warned that no card is used
REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements-gpu.txt"
COMMAND = {"name": "graphics", "title": "Graphics card",
           "description": "Looks for a graphics card that can stack photos (the setting stack.graphics_card), checks its answer "
                          "against the processor's and times it. --install first adds the package that this needs.",
           "root": "none", "outputs": "printed only (--install adds a package to the tool's own Python)"}
FRAMES = 8
SIZES = ((4000, 6000), (2000, 3000), (600, 900))          # the made-up frames: the largest that the card holds
CLOSE = 0.01               # of one frame's noise: how far the two stacks may differ ...
SHARE = 1e-4               # ... but for this share of the pixels, where a value at the very edge of the outlier test may
                           # fall on the other side of it
SKY, NOISE = 2000.0, 30.0


def add_parser(sub):
    sp = sub.add_parser("graphics", help="look for a graphics card that can stack photos, check it and time it")
    sp.add_argument("--install", action="store_true", help="first add the package that this needs (wgpu) to the tool's own Python")
    sp.add_argument("--json", action="store_true", help="JSON-lines events on stdout")
    return sp


def install(rep) -> bool:
    """wgpu in this Python (the tool's .venv)."""
    rep.info(f"adding {package()} to {sys.prefix}")
    why = _pip()
    if why:
        rep.error(f"couldn't add it: {why}")
    return why is None


def _pip() -> str | None:
    """Put the package in this Python with pip. Why it couldn't, None when it did."""
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--retries", "1",
                            "-r", str(REQUIREMENTS)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=PIP_SECONDS, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return f"it took longer than {PIP_SECONDS} s"
    except OSError as e:
        return str(e)
    if r.returncode != 0:
        said = r.stderr or r.stdout
        if "connection broken" in said.lower() or "connection error" in said.lower():     # pip ends with "No matching distribution"
            return "the Python Package Index couldn't be reached"
        last = [ln.strip() for ln in said.splitlines() if ln.strip()][-3:]
        return " ".join(last) or f"pip ended with code {r.returncode}"
    importlib.invalidate_caches()
    return None


def have() -> str | None:
    """The package's version in this Python, None without it."""
    try:
        return importlib.metadata.version("wgpu")
    except importlib.metadata.PackageNotFoundError:
        return None


def up_to_date() -> bool:
    return f"wgpu=={have()}" == package()


def provide(rep) -> str | None:
    """Before the first stack with stack.graphics_card = auto, and before wgpu is imported (Windows can't replace a
    library in use): the package at AstroProc's version in the tool's own Python, added when it isn't there (#1719).
    Tried once a run. Returns why there is none, None when there is."""
    if "why" not in _ONCE:
        _ONCE["why"] = _provide(rep)
    return _ONCE["why"]


def _provide(rep) -> str | None:
    if up_to_date() or "wgpu" in sys.modules:
        return None
    had = have()
    if sys.prefix == sys.base_prefix:                 # not a .venv: a Python that other programs use too
        why = "this Python isn't the tool's own, so nothing is added to it"
    else:
        rep.info(f"adding {package()}, which the graphics card needs, from the Python Package Index to {sys.prefix}")
        why = _pip()
    if why and had:
        rep.info(f"wgpu stays at {had}: {why}")
        return None
    return why


def warn_unused(rep, why: str, missing: bool) -> None:
    """Once a run: the card was asked for (stack.graphics_card = auto), and can't be used. missing: for want of the package."""
    if _ONCE.get("warned"):
        return
    _ONCE["warned"] = True
    from .clitools import command
    todo = f"To add it by hand: {command(rep.tool)} graphics --install" if missing else \
        "An update of the graphics driver may help; to leave the card alone, set stack.graphics_card to off"
    rep.warning(f"the graphics card isn't used, and the processor makes the stacks: {why}. {todo}")


def package() -> str:
    return next(ln.strip() for ln in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#"))


def run(args, tool: str) -> int:
    """0: a card works. 1: none can be used, with the reason. 4: the install or the card failed, or its answer is wrong."""
    from . import gpu
    from .clitools import command
    from .events import Reporter
    rep = Reporter(tool, json_mode=args.json)
    if args.install and not up_to_date() and not install(rep):
        rep.run_done("error", {})
        return 4
    gpu.forget()
    try:
        card = gpu.card()
    except gpu.Unavailable as e:
        rep.warning(f"stacking stays on the processor: {e}")
        if not gpu.installed():
            rep.info(f"{command(tool)} graphics --install adds it ({package()}, from the Python Package Index), and so does "
                     f"a run with stack.graphics_card = auto")
        rep.run_done("nothing", {})
        return 1
    rep.info(f"found {card.name}")
    try:
        got = check(card, rep)
    except Exception as e:  # noqa: BLE001 - whatever the driver raises
        rep.error(f"the card couldn't finish a test stack ({type(e).__name__}: {gpu._short(e)}): stacking stays on the processor")
        rep.run_done("error", {})
        return 4
    h, w = got["shape"]
    rep.info(f"{FRAMES} made-up frames of {h * w / 1e6:.0f} megapixels: {got['ms']:.0f} ms a frame for each of the two passes, "
             f"reading and calibrating not included")
    if got["off"] > CLOSE:
        rep.error(f"its stack isn't the processor's: up to {got['off']:.2g} of a frame's noise apart. Leave stack.graphics_card off")
        rep.run_done("error", {})
        return 4
    rep.info(f"its stack is the processor's, to {got['off']:.1g} of a frame's noise. Turn it on with stack.graphics_card = auto")
    rep.run_done("ok", {"card": card.info["name"], "driver": card.info["driver"], "ms_per_frame": round(got["ms"], 1)})
    return 0


def check(card, rep) -> dict:
    """The made-up stack on the card, for the largest size it holds: {"shape", "ms" a frame and pass, "off" how far it is
    from the processor's in one frame's noise, but for SHARE of the pixels}."""
    from . import gpu
    for shape in SIZES:
        try:
            return _check(card, shape, rep)
        except gpu.TooBig:
            if shape == SIZES[-1]:
                raise
    raise AssertionError("no size")


def _check(card, shape: tuple[int, int], rep) -> dict:
    import numpy as np

    from . import gpustack
    from . import stack as S
    h, w = shape
    rng = np.random.default_rng(1)
    noise = rng.normal(0, NOISE, (h + 64, w + 64)).astype(np.float32)     # each frame a different part of it
    flags = np.full(shape, 3, np.uint8)
    frames, data = [], {}
    for i in range(FRAMES):
        img = SKY + noise[7 * i:7 * i + h, 5 * i:5 * i + w]
        if i == 3:
            img[h // 2:h // 2 + 4] += 50 * NOISE                          # a trail
        path = f"frame {i + 1}"
        data[path] = {"img": img, "flags": flags, "cfa": [[0, 0], [0, 0]]}
        frames.append({"path": path, "m": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], "k": 1.0, "bg": [SKY] * 3, "w": 1.0 - 0.05 * i,
                       "noise_norm": NOISE})
    job = {"group": "", "cal_dir": "", "shape": [h, w], "ref_bg": [SKY] * 3, "clip_sigma": 3.0, "min_clip_frames": 5}
    gpustack.two_pass(card, frames[:2], job, shape, rep, "warming up", 1, lambda fr, _job: data[fr["path"]])
    t = time.perf_counter()
    got = gpustack.two_pass(card, frames, job, shape, rep, "test", 1, lambda fr, _job: data[fr["path"]])
    ms = 1000 * (time.perf_counter() - t) / (2 * FRAMES)
    y0 = h // 2 - 64
    b = slice(y0, y0 + 128)
    want = _processor(S, np, frames, {k: v["img"][b] for k, v in data.items()}, job)
    return {"shape": shape, "ms": ms, "off": float(np.quantile(np.abs(got["stack"][b] - want).max(axis=2), 1 - SHARE)) / NOISE}


def _processor(S, np, frames: list, rows: dict, job: dict):
    """The same rows stacked with the processor's two passes. The frames aren't moved, so no warp is needed."""
    shape = next(iter(rows.values())).shape
    job = {**job, "shape": list(shape)}
    seen = np.ones(shape, bool)
    fs = [{"rgb": np.repeat(rows[fr["path"]][..., None], 3, axis=2), "good": seen, "cov": seen, "unsat": seen, "exw": None,
           "tw": None} for fr in frames]
    one, two = S._sums(shape, False, {**job, "small_maps": False}, shape), S._sums(shape, True, job, shape)
    for fr, f in zip(frames, fs, strict=True):
        S._pass1_add(one, f, np.float32(fr["w"]))
    p = (one["sw"], one["swx"], one["swx2"], one["ncount"])
    for fr, f in zip(frames, fs, strict=True):
        S._pass2_add(two, f, fr, np.float32(fr["w"]), job, p, S._t_thresholds(job["clip_sigma"]))
    return two["swx"] / np.maximum(two["sw"], 1e-9)[..., None]
