"""Quick checks of individual pieces (no raw files, no worker processes). Run:
    python tests/unit_check.py
"""
from __future__ import annotations

import contextlib
import io
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402
# never the user's own gear file: no setups (EXIF + the built-in camera list), like a fresh install
_os.environ["ASTRO_GEAR"] = _os.path.join(_tempfile.mkdtemp(prefix="dsp_gear_"), "no_astro_gear.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from deepskyproc import frames  # noqa: E402
from fake_cr3 import fake_cr3, fake_raf  # noqa: E402
from astrocore import layout  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)


# LibRaw colour indices: 0 R, 1 G, 2 B (X-Trans uses 1 for every green)
XTRANS = ["GGRGGB", "GGBGGR", "BRGRBG", "GGBGGR", "GGRGGB", "RBGBRG"]
IDX = {"R": 0, "G": 1, "B": 2}


def xtrans_colors(h: int, w: int) -> np.ndarray:
    tile = np.array([[IDX[ch] for ch in row] for row in XTRANS], np.int8)
    return np.tile(tile, (h // 6 + 1, w // 6 + 1))[:h, :w]


def test_cfa() -> None:
    bayer = np.tile(np.array([[0, 1], [3, 2]], np.int8), (20, 20))
    check("is_bayer: RGGB layout", frames.is_bayer(bayer))
    check("is_bayer: X-Trans layout is not Bayer", not frames.is_bayer(xtrans_colors(36, 36)))

    h, w = 60, 90
    col = xtrans_colors(h, w)
    rng = np.random.default_rng(3)
    level = {0: 1200.0, 1: 2500.0, 2: 800.0}
    img = np.vectorize(level.get)(col).astype(np.float32) + rng.normal(0, 1, (h, w)).astype(np.float32)
    out, black, b = frames.bin_to_bayer(img, col, [512.0, 513.0, 514.0, 513.0])
    check("bin_to_bayer: 3x3 blocks", b == 3, f"b={b}")
    check("bin_to_bayer: 2/3 size", out.shape == (2 * h // 3, 2 * w // 3), str(out.shape))
    means = [out[0::2, 0::2].mean(), out[0::2, 1::2].mean(), out[1::2, 1::2].mean()]
    check("bin_to_bayer: colours land in R, G, B cells",
          abs(means[0] - 1200) < 2 and abs(means[1] - 2500) < 2 and abs(means[2] - 800) < 2,
          ", ".join(f"{m:.0f}" for m in means))
    check("bin_to_bayer: black levels per RGGB cell", black == [512.0, 513.0, 514.0, 513.0], str(black))
    # linear: binning (a - b) equals binning a minus binning b, so dark subtraction stays exact
    dark = rng.normal(600, 5, (h, w)).astype(np.float32)
    a1, _, _ = frames.bin_to_bayer(img - dark, col, [0.0])
    a2 = frames.bin_to_bayer(img, col, [0.0])[0] - frames.bin_to_bayer(dark, col, [0.0])[0]
    check("bin_to_bayer: linear", float(np.abs(a1 - a2).max()) < 1e-3)


def test_metadata() -> None:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "IMG_0001.CR3"
        p.write_bytes(fake_cr3("Canon EOS R6", (1, 30), 3200, "2025:03:14 23:41:07", (250, 1)))
        m = frames.read_exif_fallback(p)
        check("CR3 metadata", m.get("camera") == "Canon EOS R6" and m.get("iso") == 3200
              and abs(m.get("exposure_s", 0) - 1 / 30) < 1e-4 and m.get("focal_mm") == 250.0
              and str(m.get("timestamp", "")).startswith("2025-03-14T23:41:07"), str(m))
        p = Path(d) / "DSCF0001.RAF"
        p.write_bytes(fake_raf("X-T3", (30, 1), 800, "2024:11:02 21:05:33", (135, 1)))
        m = frames.read_exif_fallback(p)
        check("RAF metadata", m.get("camera") == "X-T3" and m.get("iso") == 800
              and m.get("exposure_s") == 30.0 and m.get("focal_mm") == 135.0
              and str(m.get("timestamp", "")).startswith("2024-11-02T21:05:33"), str(m))


def test_workers() -> None:
    from astrocore.resources import workers_for
    n = workers_for(1.2, 3)
    check("worker count in range", 1 <= n <= 3, str(n))


def test_reuse_note() -> None:
    from deepskyproc.cli import reuse_note as _reuse_note   # astrocore's, as the CLI uses it
    run = Path("night_processed-1")
    other = Path("night_processed-2")
    assert _reuse_note(run, run) == f"continuing in {run}; reusing its earlier stages"
    assert _reuse_note(other, run) == f"new run folder; reusing earlier stages from {run}"
    print("reuse note ok")


def test_folders() -> None:
    from deepskyproc import calib_library as CL
    from deepskyproc import sessions as S
    from deepskyproc.config import load_config
    gen = load_config()["general"]
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d) / "Photos"
        for rel in ["M42 - Orion/a.CR2", "Horsehead attempt/n1/a.CR2", "Backyard Milky Way/a.NEF",
                    "Moon/a.CR2", "Darks/iso800/a.CR2", "Calibration stuff/x/a.CR2", "Empty/readme.txt",
                    "Cameras/Test/Flats/a.CR2", "_processed/x.txt",
                    "Manual Processing/M42 - Orion/a.CR2", "Old/M42 - Orion/b.CR2"]:
            (lib / rel).parent.mkdir(parents=True, exist_ok=True)
            (lib / rel).write_bytes(b"x")
        cat = [str(p.relative_to(lib)) for p in S.find_targets(lib, gen)]
        check("catalogue mode: only catalogue-named targets, none in Manual Processing",
              sorted(cat) == sorted(["M42 - Orion", str(Path("Old/M42 - Orion"))]), str(cat))

        left = [str(p.relative_to(lib)) for p in S.passed_over(lib, gen, S.find_targets(lib, gen))]
        check("folders with photos and no target name are named; the Moon's, darks and Manual Processing aren't",
              left == ["Backyard Milky Way", "Horsehead attempt"], str(left))

        class _Cache:
            def get_many(self, files, progress=None):
                return {str(f): {} for f in files}
        said = []
        _, _, comb = S.resolve_sessions(lib, {"general": dict(gen, small_sets=True)}, _Cache(), warn=said.append)
        check("two target folders with one name: the top-level one is used, with a warning",
              [c.target for c in comb] == [lib / "M42 - Orion"] and len(said) == 1, f"{[str(c.target) for c in comb]} {said}")
        said.clear()
        from deepskyproc.cli import main as cli
        with contextlib.redirect_stdout(io.StringIO()) as shown, contextlib.redirect_stderr(shown):
            code = cli(["inventory", "--root", str(lib), "--night", "1999-01-01"])
        check("a night that no target has: said as such, not as a library without targets",
              code == 1 and "the target folders have no night 1999-01-01" in shown.getvalue()
              and "no targets with raw files" not in shown.getvalue(), shown.getvalue()[-300:])
        anyg = dict(gen, target_mode="any")
        got = [p.name for p in S.find_targets(lib, anyg)]
        check("any mode: every top-level folder with raw files", got == ["Backyard Milky Way", "Horsehead attempt",
                                                                         "M42 - Orion", "Old"], str(got))
        t = lib / "Horsehead attempt"
        check("any mode: a target folder given as root", S.is_target_root(t, anyg) and S.library_root(t, anyg) == lib)
        check("any mode: the library given as root", not S.is_target_root(lib, anyg) and S.library_root(lib, anyg) == lib)

        # calibration folders whose names don't say the kind: decided from the frames
        real = frames.read_mosaic
        levels = {"lit": 2000.0, "dim": 130.0}

        def fake(path):
            v = levels["lit" if "flatty" in str(path) else "dim"]
            return np.full((20, 20), v, np.float32), {"black": [128.0] * 4, "clip": 4095.0}
        frames.read_mosaic = fake
        try:
            ex = {"a": {"exposure_s": 1 / 50}, "b": {"exposure_s": 1 / 8000}, "c": {"exposure_s": 60.0}}
            k = [CL.kind_from_pixels([Path(n)], {str(Path(n)): ex[x]}) for n, x in
                 (("flatty/1", "a"), ("q/1", "b"), ("q/2", "c"))]
            check("calibration kind from pixels: flat, bias, dark", k == ["flat", "bias", "dark"], str(k))
        finally:
            frames.read_mosaic = real


def test_astrocore():
    """The building blocks live in astrocore; deepskyproc's old module names are the same modules."""
    import astrocore
    import deepskyproc
    from deepskyproc import config
    from deepskyproc import stack as old_stack
    from astrocore import stack as new_stack
    check("deepskyproc.stack is astrocore.stack", old_stack is new_stack)
    check("deepskyproc.frames is astrocore.frames", frames is __import__("astrocore.frames").frames)
    check("settings unchanged", config.DEFAULTS == astrocore.defaults.DEFAULTS
          and config.DEFAULTS is not astrocore.defaults.DEFAULTS)
    d = config.describe_settings()
    check("every setting has help (the Settings tab's About column, #120)", all(x.get("help") for x in d),
          f"without: {[x['key'] for x in d if not x.get('help')]}")
    check("choices for fixed values", any(x["key"] == "general.target_mode" and x.get("choices") for x in d))
    config.RETIRED_SEEN.clear()                 # #148: outputs.jpeg was never read; older files still load
    cfg = config.load_config(None, {"stack": {"outputs": {"jpeg": False, "fits": False}},
                                    "integrate": {"outputs": {"jpeg": True}}})
    check("retired outputs.jpeg dropped with a note, the rest kept",
          "jpeg" not in cfg["stack"]["outputs"] and cfg["stack"]["outputs"]["fits"] is False
          and sorted(config.RETIRED_SEEN) == ["integrate.outputs.jpeg", "stack.outputs.jpeg"], str(config.RETIRED_SEEN))
    # #198: a preset gives the same settings as its options typed out; --set still wins over a preset
    from deepskyproc import cli as dcli
    from astrocore import presets as _presets
    pfile = Path(tempfile.mkdtemp(prefix="dsp_presets_")) / "astro_presets.json"
    _os.environ["ASTRO_PRESETS"] = str(pfile)
    _presets.save("deepskyproc", "soft", {"stretch": "gentle", "saturation": 1.2}, config.DEFAULTS["finish"],
                  config.CHOICES)
    common = ["finish", "--root", str(HERE)]
    by_preset = dcli._settings(dcli.build_parser().parse_args(common + ["--preset", "soft", "--preset", "noise-strong"]))
    typed = dcli._settings(dcli.build_parser().parse_args(
        common + ["--set", "finish.stretch=gentle", "--set", "finish.saturation=1.2",
                  "--set", "finish.noise_reduction=strong"]))
    check("a preset gives the same settings as its options typed out", by_preset == typed)
    over = dcli._settings(dcli.build_parser().parse_args(common + ["--preset", "soft", "--set", "finish.stretch=strong"]))
    check("--set wins over a preset", over["finish"]["stretch"] == "strong" and over["finish"]["saturation"] == 1.2)
    try:
        dcli._settings(dcli.build_parser().parse_args(common + ["--preset", "nope"]))
        check("an unknown preset is refused", False)
    except ValueError as e:
        check("an unknown preset is refused, naming the ones there are", "stretch-gentle" in str(e))
    _os.environ.pop("ASTRO_PRESETS")
    import re
    need = re.search(r'"astrocore>=([\d.]+)"', (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    have = tuple(int(x) for x in astrocore.__version__.split("."))
    check("versions: astrocore new enough", bool(re.fullmatch(r"\d+\.\d+\.\d+", deepskyproc.__version__))
          and need is not None and have >= tuple(int(x) for x in need.group(1).split(".")),
          f"deepskyproc {deepskyproc.__version__}, astrocore {astrocore.__version__}")


def _star_field(h, w, n, rng, flux=400.0, sigma=1.4):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w), np.float32)
    pos = np.column_stack([rng.uniform(20, w - 20, n), rng.uniform(20, h - 20, n)])
    for (x, y), f in zip(pos, rng.uniform(0.3, 1.0, n) * flux, strict=True):
        img += f * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sigma ** 2))
    return img, pos


def test_integrate_helpers():
    from deepskyproc import integrate
    rng = np.random.default_rng(3)
    h, w = 400, 600
    # colour vignetting: a sky that turns 2% redder towards the corners comes back even; green untouched
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / ((w / 2) ** 2 + (h / 2) ** 2)
    sky = np.stack([50 * (1 + 0.02 * r2), np.full((h, w), 100.0), np.full((h, w), 70.0)], -1).astype(np.float32)
    img = sky + rng.normal(0, 0.5, sky.shape).astype(np.float32)
    stars, _ = _star_field(h, w, 60, rng)
    img += stars[..., None]
    cover = np.ones((h, w), np.float32)
    out, info = integrate.colour_vignetting(img.copy(), cover)      # in place: a copy, to compare with
    corner = (r2 > 0.8)
    centre = (r2 < 0.1)
    rg_c = float(np.median((out[..., 0] / out[..., 1])[corner])) / float(np.median((out[..., 0] / out[..., 1])[centre]))
    check("colour vignetting: corner tint removed", info["applied"] and abs(rg_c - 1) < 0.004,
          f"corner/centre red/green {rg_c:.4f}, {info}")
    check("colour vignetting: green untouched", np.array_equal(out[..., 1], img[..., 1]))
    flat = sky.copy()
    flat[..., 0] = 50
    out2, info2 = integrate.colour_vignetting(flat + rng.normal(0, 0.5, sky.shape).astype(np.float32), cover)
    check("colour vignetting: an even sky is left alone", not info2["applied"], str(info2))
    # a short exposure: a sky of 0.5 ADU and 0.3 ADU left of the dark, divided by a flat that falls to 0.4
    fall = 1 - 0.6 * r2
    faint = np.stack([0.4 + 0.3 / fall, np.full((h, w), 0.5), 0.5 - 0.1 / fall], -1).astype(np.float32)
    faint += rng.normal(0, 0.05, faint.shape).astype(np.float32)
    out3, info3 = integrate.colour_vignetting(faint.copy(), cover)
    check("colour vignetting: a sky too faint to show its colour is left alone",
          not info3["applied"] and "faint" in info3.get("skipped", "") and np.array_equal(out3, faint), str(info3))
    # a change within its own error: blotchy rings, no steady change toward the corners
    blotch = sky.copy()
    blotch[..., 0] = 50 * (1 + 0.02 * np.sin(18 * r2))
    _, info4 = integrate.colour_vignetting(blotch + rng.normal(0, 0.5, sky.shape).astype(np.float32), cover)
    check("colour vignetting: a change under 3 times its error is left alone", not info4["applied"], str(info4))
    # a stack usable over only a third of its field still finds its stars
    lum, pos = _star_field(h, w, 40, rng)
    cov = np.zeros((h, w), np.float32)
    cov[:, : w // 3] = 1
    img3 = np.repeat((lum + 20 + rng.normal(0, 1.0, (h, w)).astype(np.float32))[..., None] * cov[..., None], 3, -1)
    st, _ = integrate._detect(np.repeat(np.repeat(img3, 2, 0), 2, 1), np.zeros((2 * h, 2 * w), bool),
                              np.repeat(np.repeat(cov, 2, 0), 2, 1) > 0.5)
    inside = int((pos[:, 0] < w / 3 - 25).sum())
    check("star detection on a partly covered stack", st["count"] >= 0.6 * inside, f"{st['count']} of ~{inside}")
    # same-night confirmation: 5 matches accepted only when a stack of that night agrees
    ref = {"x": pos[:, 0], "y": pos[:, 1], "count": len(pos), "flux": np.ones(len(pos))}
    th = np.radians(12.0)
    # 7 stars in common (one corner of the reference field: too few for the usual 8), the rest
    # of the stack's stars lie outside the reference field
    near = np.argsort(np.hypot(pos[:, 0] - 100, pos[:, 1] - 100))[:7]
    sel = pos[near]
    inv = np.linalg.inv(np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]))
    src_xy = (inv @ (sel - np.array([30, -10])).T).T          # src -> ref: rotate 12 deg, shift
    src_xy = np.vstack([src_xy, np.column_stack([rng.uniform(900, 1300, 10), rng.uniform(900, 1200, 10)])])
    src = {"x": src_xy[:, 0], "y": src_xy[:, 1], "count": len(src_xy), "flux": np.ones(len(src_xy))}
    from astrocore import stars as _st
    check("(the usual match fails on 7 stars)", not _st.match(src, ref, tol_px=1.5, min_matches=8,
                                                               scale_range=(0.2, 5.0))["ok"])
    e = {"night": "2022-02-10"}
    good = integrate._same_night_match(src, ref, e, [{"night": "2022-02-10", "group": "g", "rotation_deg": 12.1,
                                                      "scale": 1.0}])
    bad = integrate._same_night_match(src, ref, e, [{"night": "2022-02-10", "group": "g", "rotation_deg": 40.0,
                                                     "scale": 1.0}])
    other = integrate._same_night_match(src, ref, e, [{"night": "2022-02-11", "group": "g", "rotation_deg": 12.0,
                                                       "scale": 1.0}])
    check("short stack aligned when its night agrees", good["ok"] and abs(good["rotation"] - 12.0) < 0.2,
          f"{good.get('note') or good.get('reason')}")
    check("...and not when it doesn't", not bad["ok"] and not other["ok"])


def _integration_stack(d: Path, h: int, w: int, stars, dx: float, dy: float, k: float, seed: int,
                       part: bool = False, core: bool = False, tint=(1.0, 1.0, 1.0)) -> None:
    """A night's stack for the integration: a sky, the same stars shifted and scaled (their colours by `tint`, and a
    column per colour in stars[2] gives each its own), its maps."""
    from astrocore import render
    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), 0.02, np.float32) + rng.normal(0, 0.002, (h, w, 3)).astype(np.float32)
    yy, xx = np.mgrid[-4:5, -4:5]
    for y, x, f in zip(stars[0] + dy, stars[1] + dx, stars[2], strict=True):
        iy, ix = int(y), int(x)
        if 5 <= iy < h - 5 and 5 <= ix < w - 5:
            g = np.exp(-((yy - (y - iy)) ** 2 + (xx - (x - ix)) ** 2) / (2 * 1.5 ** 2)) * k
            img[iy - 4:iy + 5, ix - 4:ix + 5] += (g[..., None] * f * np.array(tint)).astype(np.float32)
    cov, sat = np.ones((h, w), np.float32), np.zeros((h, w), np.float32)
    if part:                                  # this night covers part of the field only
        cov[:, int(0.7 * w):] = 0
        img[:, int(0.7 * w):] = 0
    if core:                                  # and this one has a saturated core
        sat[h // 3:h // 3 + 40, w // 3:w // 3 + 40] = 1.0
        img[h // 3:h // 3 + 40, w // 3:w // 3 + 40] = 1.5
    render.write_float(d / "stack_float32.tif", img)
    np.savez_compressed(d / "maps.npz", coverage=cov.astype(np.float16), saturated=sat.astype(np.float16),
                        throughput=np.ones((h, w), np.float16))


def test_integration_memory():
    """Integrating three nights holds about 190 bytes a pixel at its peak (#328), from about 310: each
    stack's own arrays are let go before the next is read, the sums and the brightest value are added to
    in place, the colour vignetting is taken out in place, a polynomial sky is drawn in bands of rows, and
    the sums are let go before the files are written. Measured with tracemalloc (numpy reports its arrays
    to it), on a frame under 2400 px wide, where the sky matching works at full size."""
    import copy
    import tracemalloc
    from deepskyproc import integrate
    from deepskyproc.config import DEFAULTS

    class Quiet:
        def info(self, *a, **k):
            pass
        warning = progress = info

    h, w = 1200, 1800                  # (smaller frames carry fixed costs: their colour map is full size)
    rng = np.random.default_rng(1)
    stars = (rng.uniform(20, h - 20, 600), rng.uniform(20, w - 20, 600), rng.uniform(0.02, 0.6, 600))
    with tempfile.TemporaryDirectory() as td:
        entries = []
        for i, (dx, dy, k) in enumerate([(0, 0, 1.0), (3.2, -2.1, 0.8), (-5.5, 4.0, 1.2)]):
            d = Path(td) / f"n{i}" / "g"
            _integration_stack(d, h, w, stars, dx, dy, k, 10 + i, part=i == 1, core=i == 2)
            entries.append({"night": f"n{i}", "group": "g", "dir": str(d), "iso": 800, "exposure_s": 60.0,
                            "total_exposure_s": 3600.0 - i * 100, "frames": 60, "fwhm_px": 3.0})
        tracemalloc.start()
        try:
            r = integrate.integrate_optics("lens", entries, Path(td) / "out", copy.deepcopy(DEFAULTS), Quiet())
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    check("integration: three nights in", r["status"] == "ok" and r["stacks"] == 3, str(r.get("stacks")))
    check("integration: peak memory under 210 bytes a pixel", peak / (h * w) < 210, f"{peak / (h * w):.0f}")


def test_nights_by_colour():
    """#1286: nights whose stars are redder or bluer than the reference's are matched in each colour apart, only when it
    is clear and looks like air or haze; the combined stars have the reference's colours."""
    import copy
    import json
    from astrocore import render, stars as S
    from deepskyproc import integrate, nightcolour as N
    from deepskyproc.config import DEFAULTS
    rng = np.random.default_rng(3)
    own = np.exp(rng.normal(0, 0.25, (80, 3)))                    # each star's own colour
    base = rng.uniform(0.5, 20, 80)[:, None] * own

    def look(tint, noise=0.02, n=80):
        fa = base[:n] * np.array(tint) * np.exp(rng.normal(0, noise, (n, 3)))
        m = N.compare(fa, base[:n] * np.exp(rng.normal(0, noise, (n, 3))))
        return m, N.judge(m)
    air = np.array([0.93, 0.89, 0.82])                            # about one more air mass
    m, j = look(air)
    want = (1 / air) / (1 / air).mean()
    got = np.array(j["factors"] or [0, 0, 0])
    check("nights by colour: more air is found, each colour within 1 %",
          j["verdict"] == "air" and np.abs(got / got.mean() / want - 1).max() < 0.01, f"{m} {j}")
    check("nights by colour: the same colours, however noisy, change nothing",
          all(look((k, k, k), sd)[1] == {"verdict": "same", "factors": None} for k in (0.5, 1, 3) for sd in (0.003, 0.02, 0.1)))
    seen = {name: look(t)[1]["verdict"] for name, t in (("L-Pro", (0.39, 0.60, 0.70)), ("CLS", (0.19, 0.39, 0.51)),
                                                        ("dual band", (0.06, 0.17, 0.18)), ("green up", (0.9, 1.1, 0.9)))}
    check("nights by colour: a filter on one night isn't taken for air", set(seen.values()) == {"other"}, str(seen))
    check("nights by colour: too few stars say nothing", look(air, n=9)[1]["verdict"] == "few stars")
    told = {N.in_words(*look(t), "n1 g")[0] for t in ((0.93, 0.85, 0.72), (0.39, 0.60, 0.70))}
    check("nights by colour: far off is told, a filter as a warning", told == {"info", "warning"}
          and N.in_words(*look(air * 0 + 1), "n1 g") is None, str(told))

    class Log:
        def __init__(self):
            self.warned = []

        def info(self, *a, **k):
            pass
        progress = info

        def warning(self, text, *a, **k):
            self.warned.append(text)

    h, w = 700, 1000
    xy = rng.uniform(20, h - 20, 220), rng.uniform(20, w - 20, 220)
    bright = rng.uniform(0.05, 0.5, 220)[:, None] * np.exp(rng.normal(0, 0.15, (220, 3)))
    nights = [((0, 0), 1.0, (1, 1, 1)), ((3.2, -2.1), 0.8, tuple(air)), ((-5.5, 4.0), 1.2, (1, 1, 1))]
    with tempfile.TemporaryDirectory() as td:
        entries = []
        for i, ((dx, dy), k, tint) in enumerate(nights):
            d = Path(td) / f"n{i}" / "g"
            _integration_stack(d, h, w, (*xy, bright), dx, dy, k, 20 + i, tint=tint)
            entries.append({"night": f"n{i}", "group": "g", "dir": str(d), "iso": 800, "exposure_s": 60.0,
                            "total_exposure_s": 3600.0 - i * 100, "frames": 60, "fwhm_px": 3.0})

        def run(name, on, which):
            cfg, log = copy.deepcopy(DEFAULTS), Log()
            cfg["integrate"]["brightness_by_colour"] = on
            out = Path(td) / name
            integrate.integrate_optics("lens", copy.deepcopy(which), out, cfg, log)
            return render.read_float(layout.at(out, "combined_float32.tif")), json.loads(layout.at(out, "report.json").read_text()), log
        both = {on: run(f"all_{on}", on, entries) for on in (True, False)}
        plain = {on: run(f"plain_{on}", on, [entries[0], entries[2]])[0] for on in (True, False)}
    inside = (xy[0] > 40) & (xy[0] < h - 40) & (xy[1] > 40) & (xy[1] < w - 40)
    off = {}
    for on, (img, _rep, _log) in both.items():
        flux = np.stack([S.aperture_flux(img[..., c], xy[1][inside], xy[0][inside], 6.0) for c in range(3)], 1)
        c = np.log(flux / flux.mean(1)[:, None]) - np.log(bright[inside] / bright[inside].mean(1)[:, None])
        off[on] = float(np.ptp(np.median(c, axis=0)))
    check("nights by colour: the combined stars keep their colours within 0.2 %, against 1.5 % or more with one factor",
          off[True] < 0.002 and off[False] > 0.015, str(off))
    rows = {r["night"]: r for r in both[True][1]["stacks"]}
    check("nights by colour: the report has the factors of the night that needed them only",
          "brightness_factor_rgb" in rows["n1"] and "brightness_factor_rgb" not in rows["n2"]
          and rows["n2"]["star_colour"]["verdict"] == "same" and rows["n1"]["brightness_factor"] > 1.3, str(rows["n1"]))
    old = {r["night"]: r for r in both[False][1]["stacks"]}
    check("nights by colour: a night raised in blue counts for its noise",
          rows["n1"]["noise"] > old["n1"]["noise"] * 0.999 and "star_colour" not in old["n1"])
    check("nights by colour: nights without a change combine as before, to the last bit",
          np.array_equal(plain[True], plain[False]))


def test_integration_lens():
    """Two nights framed 40 px and 3 degrees apart through a lens that distorts by 4 % at the corners: the combined
    stars are single and round to the edges, and with stack.distortion off they are not (#906)."""
    import copy
    import math

    from astrocore import stars as _st
    from deepskyproc import integrate
    from deepskyproc.config import DEFAULTS

    class Log:
        def __init__(self):
            self.warned, self.said = [], []

        def __getattr__(self, name):
            keep = {"warning": self.warned, "info": self.said}.get(name)
            return lambda *a, **k: keep.append(str(a[0])) if keep is not None else None

    h, w = 700, 1000
    c = np.array([(w - 1) / 2, (h - 1) / 2])
    rng = np.random.default_rng(3)
    sky = rng.uniform([-100, -100], [w + 100, h + 100], (420, 2))
    flux = rng.uniform(0.1, 0.6, len(sky))

    def seen(turn, dx, dy):
        a = math.radians(turn)
        d = (sky - c) @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]]) + [dx, dy]
        return c + d * (1 - 0.04 * (d ** 2).sum(axis=1, keepdims=True) / (c ** 2).sum())
    with tempfile.TemporaryDirectory() as td:
        entries = []
        for i, mv in enumerate([(0, 0, 0), (3.0, 40.0, -25.0)]):
            p = seen(*mv)
            k = (p > 12).all(axis=1) & (p < [w - 13, h - 13]).all(axis=1)
            d = Path(td) / f"n{i}" / "g"
            _integration_stack(d, h, w, (p[k, 1], p[k, 0], flux[k]), 0, 0, 1.0, 20 + i)
            entries.append({"night": f"n{i}", "group": "g", "dir": str(d), "iso": 800, "exposure_s": 60.0,
                            "total_exposure_s": 3600.0 - i, "frames": 60, "fwhm_px": 3.0})
        worst = {}
        for mode in ("auto", "off"):
            cfg = copy.deepcopy(DEFAULTS)
            cfg["stack"]["distortion"] = mode
            log = Log()
            out = Path(td) / mode
            r = integrate.integrate_optics("lens", copy.deepcopy(entries), out, cfg, log)
            from astrocore import render
            img = render.read_float(layout.at(out, "combined_float32.tif"))
            st = _st.detect(img.mean(axis=2), sigma=8, max_stars=400)
            p = np.column_stack([st["x"], st["y"]])
            edge = (np.hypot(*(p - c).T) > 0.6 * np.hypot(*c)) & (p > 60).all(axis=1) & (p < [w - 60, h - 60]).all(axis=1)
            worst[mode] = float(np.percentile(st["elong"][edge], 80)), int(edge.sum())
            row = r["report"]["stacks"][1] if "report" in r else __import__("json").loads(
                layout.at(out, "report.json").read_text(encoding="utf-8"))["stacks"][1]
            if mode == "auto":
                check("integration: a lens's distortion followed between two framings",
                      row["distortion_px"] > 1 and row["rms_px"] < 0.4 and row["worst_zone_px"] < 0.5 and not log.warned,
                      f"{row['distortion_px']} px, rms {row['rms_px']}, {log.warned}")
    check("integration: stars round to the edges", worst["auto"][0] < 1.05 and worst["off"][0] > 1.1, str(worst))


def test_integration_sky():
    """#1226: the integration keeps the reference stack's pixels, so its sky coordinates are the reference's."""
    import json
    from deepskyproc import integrate
    from astrocore.chart import sky_record
    from astrocore.platesolve import WCS
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        w = WCS(150.0, 2.0, 400.0, 300.0, [[-1e-3, 0.0], [0.0, -1e-3]])
        (d / "report.json").write_text(json.dumps({"sky": sky_record(w, (600, 800), "test")}), encoding="utf-8")
        keys = integrate._reference_sky(d)
        (d / "plain").mkdir()
        (d / "plain" / "report.json").write_text("{}", encoding="utf-8")
        check("integration: the reference stack's sky coordinates",
              keys.get("CRVAL1") == 150.0 and keys.get("CRPIX2") == 300.0 and keys.get("CTYPE1") == "RA---TAN"
              and integrate._reference_sky(d / "plain") == {} and integrate._reference_sky(None) == {}, str(keys))


def _two_optics(d: Path, mirrored: bool = False, solved: bool = False, tint=(1.0, 1.0, 1.0),
                tel_noise: float = 0.01, tel_sky: float = 0.02, bend: float = 0.0, n: int = 1600,
                light: tuple = (1.5, 3.6)) -> dict:
    """One patch of sky through a short lens (4"/px, wide) and a telescope (1"/px, turned 7 deg, half as bright
    per star, mirrored when asked, its colours tinted by a filter, its corners drawn `bend` px further out), written as two integrations as integrate leaves them: combined_float32.tif,
    report.json and their reference stack's report.json (gear scale, and the plate solve when solved)."""
    import json
    from astrocore import render
    from astrocore.chart import sky_record
    from astrocore.platesolve import WCS
    rng = np.random.default_rng(5)
    xi, eta = rng.uniform(-1700, 1700, n), rng.uniform(-1300, 1300, n)       # arcsec from the field's centre
    flux = 10 ** rng.uniform(*light, n)
    colour = np.array([0.8, 1.0, 1.1])
    th = math.radians(7.0)
    tel_c, base_c = np.array([300.0, -150.0]), (np.array([800, 600]) - 1) / 2

    def draw(shape, xy, fl, fwhm, scale):
        h, w = shape
        img = np.zeros((h, w), np.float32)
        s = fwhm / 2.355
        r = int(4 * s) + 1
        for (x, y), f in zip(xy, fl, strict=True):
            ix, iy = int(round(x)), int(round(y))
            if not (r <= ix < w - r and r <= iy < h - r):
                continue
            yy, xx = np.mgrid[iy - r:iy + r + 1, ix - r:ix + r + 1]
            img[iy - r:iy + r + 1, ix - r:ix + r + 1] += f / (2 * math.pi * s * s) * np.exp(
                -((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))
        tel = scale == 1.0
        rgb = img[..., None] * (colour * (tint if tel else 1.0))[None, None, :] + (tel_sky if tel else 0.02)
        if tel:              # another sky: a gradient across the telescope's field
            rgb += (np.linspace(0, 0.004, w, dtype=np.float32)[None, :, None])
        return (rgb + rng.normal(0, tel_noise if tel else 0.01, rgb.shape)).astype(np.float32)

    def base_px(xi_, eta_):
        return np.column_stack([xi_ / 4.0 + base_c[0], eta_ / 4.0 + base_c[1]])

    def tel_px(xi_, eta_):
        u, v = xi_ - tel_c[0], eta_ - tel_c[1]
        x, y = math.cos(th) * u - math.sin(th) * v, math.sin(th) * u + math.cos(th) * v
        far = 1 + bend * np.hypot(x, y) ** 2 / math.hypot(499.5, 349.5) ** 3
        return np.column_stack([(-x if mirrored else x) * far + 499.5, y * far + 349.5])

    fields = {"lens": ((600, 800), base_px(xi, eta), flux, 3.5, 4.0),
              "telescope": ((700, 1000), tel_px(xi, eta), flux * 0.5, 2.6, 1.0)}
    for name, (shape, xy, fl, fwhm, scale) in fields.items():
        out, stk = d / "combined" / name, d / "stacks" / name
        out.mkdir(parents=True)
        stk.mkdir(parents=True)
        render.write_float(out / "combined_float32.tif", draw(shape, xy, fl, fwhm, scale))
        (out / "report.json").write_text(json.dumps({"reference": {"night": "n", "group": "g"},
                                                     "stacks": [{"night": "n", "group": "g", "dir": str(stk)}]}))
        srep = {"stack_scale_arcsec_px": scale * 1.02}          # the gear's scale is a little off
        if solved:
            # a solve put through the truth: three sky points and their pixels give the CD matrix
            sx = np.array([0.0, 100.0, 0.0])
            sy = np.array([0.0, 0.0, 100.0])
            p = (base_px if name == "lens" else tel_px)(sx, sy)
            cd = np.linalg.solve(np.column_stack([p[1] - p[0], p[2] - p[0]]).T,
                                 np.array([[-100 / 3600, 0], [0, 100 / 3600]])).T
            cx, cy = (base_px if name == "lens" else tel_px)(np.array([0.0]), np.array([0.0]))[0]
            srep["sky"] = sky_record(WCS(150.0, 0.0, cx, cy, cd), shape, "test")
        (stk / "report.json").write_text(json.dumps(srep))
    return {"tel_px": tel_px, "base_px": base_px, "xi": xi, "eta": eta, "flux": flux}


def test_across_optics():
    """#1227: two optics groups' integrations lined up and matched: the telescope's stars land within a pixel
    of where the lens shows them, by the stars alone, mirrored, and by the plate solves."""
    import json
    import tempfile
    from deepskyproc import across
    from astrocore.events import Reporter
    for mirrored, solved, tint in ((False, False, (1, 1, 1)), (True, False, (1, 1, 1)), (False, True, (1, 1, 1)),
                                   (False, False, (1.3, 1.0, 0.8))):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sky = _two_optics(d, mirrored, solved, np.array(tint))
            res = [{"status": "ok", "optics": o, "out": str(d / "combined" / o), "reference_dir": str(d / "stacks" / o)}
                   for o in ("lens", "telescope")]
            rep = across.run(res, d / "combined", {"integrate": {"min_star_matches": 8}}, Reporter("deepskyproc"))
            on_disk = json.loads(layout.at(d / "combined" / "all_optics", "report.json").read_text())
            (row,) = rep["others"]
            label = f"mirrored={mirrored}, solved={solved}, tint={tint}"
            tinted = tint != (1, 1, 1)
            if not row.get("aligned"):
                check(f"across optics ({label}): lined up", False, str(row))
                continue
            m = np.array(row["matrix_to_base"])
            sel = (np.abs(sky["xi"] - 300) < 450) & (np.abs(sky["eta"] + 150) < 300)
            got = (m[:, :2] @ sky["tel_px"](sky["xi"][sel], sky["eta"][sel]).T).T + m[:, 2]
            err = np.hypot(*(got - sky["base_px"](sky["xi"][sel], sky["eta"][sel])).T)
            br = row["brightness"]
            check(f"across optics ({label}): the telescope on the lens's field within a pixel",
                  rep["base"] == "lens" and on_disk["base"] == "lens" and float(err.max()) < 1.0
                  and abs(row["scale_to_base"] - 0.25) < 0.002 and row["mirrored"] == mirrored
                  and abs(abs(row["rotation_deg"]) - 7.0) < 0.1
                  and ("sky coordinates" in row["how"]) == solved,
                  f"worst {err.max():.3f} px, {row['how']}, scale {row['scale_to_base']}, "
                  f"rotation {row['rotation_deg']}, mirrored {row['mirrored']}")
            check(f"across optics ({label}): brightness matched on whole stars",
                  abs(br["star_light_ratio"] - 2.0) < 0.1
                  and (abs(br["colour_difference"] - 0.25) < 0.02 if tinted else br["colour_difference"] < 0.05)
                  and abs(br["pixel_factor"] - 32.0) < 2 and 0.08 < row["overlap"]["of_base_covered"] < 0.10
                  and row["overlap"]["of_other_on_base"] > 0.99, json.dumps(br) + json.dumps(row["overlap"]))


def test_across_lens():
    """#1308: a telescope whose optics draw its corners 14 px (3.5 of the lens's) further out: its stars land
    where the lens shows them, out to its corners, also mirrored. Without the distortion nothing is bent."""
    import copy
    import tempfile
    from scipy.spatial import cKDTree
    from deepskyproc import across
    from deepskyproc.config import DEFAULTS
    from astrocore import render
    from astrocore import stars as _st
    from astrocore.events import Reporter
    for bend, mirrored in ((14.0, False), (14.0, True), (0.0, False)):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sky = _two_optics(d, mirrored, solved=True, tel_noise=0.0008, bend=bend, n=2500, light=(0.3, 1.8))
            res = [{"status": "ok", "optics": o, "out": str(d / "combined" / o), "reference_dir": str(d / "stacks" / o)}
                   for o in ("lens", "telescope")]
            cfg = copy.deepcopy(DEFAULTS)
            cfg["integrate"].update({"across_optics": "inset", "inset_scale": "finest",
                                     "outputs": {"tiff16": False, "float32": True, "fits": False}})
            rep = across.run(res, d / "combined", cfg, Reporter("deepskyproc"))
            (row,) = rep["others"]
            label = f"bend={bend}, mirrored={mirrored}"
            if not row.get("aligned") or not rep["picture"].get("shape"):
                check(f"across a bent field ({label}): a picture", False, str(row))
                continue
            pic = render.read_float(layout.at(d / "combined" / "all_optics", "combined_float32.tif"))
            k = pic.shape[1] / 800
            t = sky["tel_px"](sky["xi"], sky["eta"])
            inside = (t[:, 0] > 25) & (t[:, 0] < 975) & (t[:, 1] > 25) & (t[:, 1] < 675) 
            want = k * (sky["base_px"](sky["xi"][inside], sky["eta"][inside]) + 0.5) - 0.5
            st = _st.detect(pic.mean(axis=2), sigma=8, max_stars=4000)
            dist, _j = cKDTree(np.column_stack([st["x"], st["y"]])).query(want)
            check(f"across a bent field ({label}): the telescope's stars at their places, corners too",
                  (row.get("distortion_px") or 0) > (2 if bend else -1) and ("distortion_px" in row) == bool(bend)
                  and float((dist < 1.0).mean()) > 0.85,          # (the rest are too close to a brighter star)
                  f"{100 * (dist < 1.0).mean():.0f}% of {inside.sum()} stars within 1 px, {row.get('distortion_px')}")


def test_across_rich_field():
    """#1481: two optics lined up by their stars' patterns in a field with 6000 stars, where a star's rank by brightness
    differs between them (blends, another colour response). Every star's pattern at once often finds a wrong mapping
    there; the brighter half's doesn't."""
    from deepskyproc import across
    f, (h, w), count = 0.476, (1600, 2400), 6000               # the lens's pixels per telescope pixel, both pictures' size
    got = []
    for seed in range(4):
        rng = np.random.default_rng(seed)
        xy = np.column_stack([rng.uniform(0, w, count), rng.uniform(0, h, count)])
        flux = 10 ** (0.4 * rng.exponential(1 / (0.33 * np.log(10)), count))

        def seen(at, keep, rng=rng, flux=flux):
            at, fl = at[keep] + rng.normal(0, 0.4, (int(keep.sum()), 2)), (flux * np.exp(rng.normal(0, 1.2, count)))[keep]
            i = np.argsort(-fl)[:1500]
            return {"x": at[i, 0], "y": at[i, 1], "flux": fl[i], "count": len(i)}
        th = rng.uniform(0, 2 * np.pi)
        turn = f * np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
        middle = np.array([rng.uniform(700, 1700), rng.uniform(500, 1100)])
        tel = (xy - middle) @ np.linalg.inv(turn).T + [w / 2, h / 2]
        inside = (tel > 0).all(axis=1) & (tel < [w, h]).all(axis=1)
        m = across._by_pattern(seen(tel, inside), seen(xy, np.ones(count, bool)), {"shape": (h, w), "scale": f},
                               {"shape": (h, w), "scale": 1.0}, f, 2 * across.TOL_PX, 8)
        truth = np.column_stack([turn, middle - turn @ [w / 2, h / 2]])
        corners = np.array([[0, 0], [w, 0], [0, h], [w, h]], float)
        got.append(np.inf if m is None else float(np.hypot(*((corners @ (m - truth)[:, :2].T) + (m - truth)[:, 2]).T).max()))
    check("across optics, a rich field: the mapping found within a pixel, at the corners too", max(got) < 1.0,
          ", ".join(f"{g:.2f}" for g in got) + " px")


def test_across_optics_after_integrate():
    """#1481: what integrate hands on is enough to line up two optics. The reports that this test's fields have are
    integrate's own, not made up here: across optics once looked for a stack's folder where integrate doesn't write it."""
    import copy
    import tempfile
    from astrocore import render
    from astrocore.events import Reporter
    from deepskyproc import across, integrate
    from deepskyproc.config import DEFAULTS
    rep = Reporter("deepskyproc")
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        _two_optics(d, False, False, np.array((1, 1, 1)))
        results = []
        for optics in ("lens", "telescope"):
            stk = d / "stacks" / optics                       # with its report.json, which has the image scale
            img = render.read_float(layout.at(d / "combined" / optics, "combined_float32.tif"))
            render.write_float(stk / "stack_float32.tif", img)
            np.savez(stk / "maps.npz", coverage=np.ones(img.shape[:2], np.float32),
                     saturated=np.zeros(img.shape[:2], np.float32))
            entry = {"night": "2024-01-10", "group": f"{optics}_ISO800_60s", "dir": str(stk), "iso": 800, "exposure_s": 60.0,
                     "total_exposure_s": 600.0, "frames": 10, "fwhm_px": 3.0}
            results.append(integrate.integrate_optics(optics, [entry], d / "out" / optics, copy.deepcopy(DEFAULTS), rep))
        got = across.run(results, d / "out", copy.deepcopy(DEFAULTS), rep)
    (row,) = got["others"]
    check("across optics after integrate: lined up, with both image scales",
          row.get("aligned") is True and got["base"] == "lens" and got["base_image_scale_arcsec_px"] == 4.08
          and row["image_scale_arcsec_px"] == 1.02, str(row)[:300])


def _quiet_noise(img: np.ndarray, mask: np.ndarray) -> float:
    """The noise of a picture's sky: the light's spread around a 5 px median, stars clipped."""
    import cv2
    lum = img.mean(axis=2).astype(np.float32)
    r = lum - cv2.medianBlur(lum, 5)
    v = r[mask]
    v = v[np.abs(v - np.median(v)) < 5 * 1.4826 * np.median(np.abs(v - np.median(v)))]
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def test_across_one_scale():
    """#1227: integrate.across_optics = "one_scale": one picture from the lens and the telescope at the lens's
    image scale. The telescope's stars land where the lens shows them, its brightness and its other sky match the
    lens's, no step shows at its edge, and the overlap is no noisier than the better of the two."""
    import copy
    import json
    import tempfile
    import cv2
    from deepskyproc import across
    from deepskyproc.config import DEFAULTS
    from astrocore import render
    from astrocore.events import Reporter
    for tel_noise, label in ((0.01, "a shallow telescope"), (0.0008, "a deep telescope")):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _two_optics(d, tel_noise=tel_noise, tel_sky=0.05)
            res = [{"status": "ok", "optics": o, "out": str(d / "combined" / o), "reference_dir": str(d / "stacks" / o)}
                   for o in ("lens", "telescope")]
            cfg = copy.deepcopy(DEFAULTS)
            cfg["integrate"].update({"across_optics": "one_scale",
                                     "outputs": {"tiff16": False, "float32": True, "fits": True}})
            rep = across.run(res, d / "combined", cfg, Reporter("deepskyproc"))
            pic_info = rep.get("picture", {})
            if not pic_info.get("shape"):
                check(f"one scale ({label}): a picture", False, json.dumps(pic_info))
                continue
            pic = render.read_float(layout.at(d / "combined" / "all_optics", "combined_float32.tif"))
            lens = render.read_float(layout.at(d / "combined" / "lens", "combined_float32.tif"))
            h, w = lens.shape[:2]
            on_disk = json.loads(layout.at(d / "combined" / "all_optics", "report.json").read_text())
            # the lens covers the whole picture here: the grid is the lens's own
            check(f"one scale ({label}): the lens's grid and image scale",
                  tuple(pic.shape[:2]) == (h, w) and pic_info["pixels_per_base_pixel"] == 1.0
                  and on_disk["picture"]["mode"] == "one_scale" and layout.at(d / "combined" / "all_optics", "maps.npz").exists()
                  and layout.at(d / "combined" / "all_optics", "combined.fits").exists(), f"{pic.shape} {pic_info}")
            # the telescope's footprint on the lens: its stars where the lens shows them, as bright
            m = np.array(on_disk["others"][0]["matrix_to_base"])
            tel_cov = cv2.warpAffine(np.ones((700, 1000), np.float32), m, (w, h)) > 0.999
            inner = cv2.erode(tel_cov.astype(np.uint8), None, iterations=40) > 0
            outer = cv2.dilate(tel_cov.astype(np.uint8), None, iterations=40) > 0
            from astrocore import stars as _st
            sp = _st.detect(pic.mean(axis=2), sigma=8, max_stars=500)
            sl = _st.detect(lens.mean(axis=2), sigma=8, max_stars=500)
            from scipy.spatial import cKDTree
            pp = np.column_stack([sp["x"], sp["y"]])
            ll = np.column_stack([sl["x"], sl["y"]])
            dist, j = cKDTree(ll).query(pp, distance_upper_bound=2.0)
            ins = inner[np.clip(pp[:, 1].round().astype(int), 0, h - 1), np.clip(pp[:, 0].round().astype(int), 0, w - 1)]
            good = np.isfinite(dist) & ins
            r_b = 7.0
            fp = _st.aperture_flux(pic.mean(axis=2), pp[good, 0], pp[good, 1], r_b)
            fl = _st.aperture_flux(lens.mean(axis=2), ll[j[good], 0], ll[j[good], 1], r_b)
            ratio = float(np.median(fp / fl)) if good.sum() >= 10 else float("nan")
            check(f"one scale ({label}): the telescope's stars where the lens shows them, as bright",
                  good.sum() >= 10 and float(np.median(dist[good])) < 0.5 and abs(ratio - 1) < 0.05,
                  f"{int(good.sum())} stars, median {float(np.median(dist[good])):.3f} px, light ratio {ratio:.4f}")
            # no step at the telescope's edge: the sky just inside its field and just outside agree
            ring_in = tel_cov & ~inner
            ring_out = outer & ~tel_cov
            lum = cv2.medianBlur(pic.mean(axis=2).astype(np.float32), 5)
            step = float(np.median(lum[ring_in]) - np.median(lum[ring_out]))
            n_lens = _quiet_noise(lens, inner)
            check(f"one scale ({label}): no step at the telescope's edge, its other sky taken out",
                  abs(step) < 0.5 * n_lens and abs(float(np.median(lum[inner])) - 0.02) < 0.5 * n_lens,
                  f"step {step:.5f}, sky inside {float(np.median(lum[inner])):.5f}, lens noise {n_lens:.5f}")
            n_pic = _quiet_noise(pic, inner)
            tel_on = cv2.warpAffine(render.read_float(layout.at(d / "combined" / "telescope", "combined_float32.tif")).mean(axis=2),
                                    m, (w, h), flags=cv2.INTER_AREA) * 32
            n_tel = _quiet_noise(np.repeat(tel_on[..., None], 3, axis=2), inner)
            check(f"one scale ({label}): the overlap no noisier than the better field",
                  n_pic <= 1.05 * min(n_lens, n_tel), f"picture {n_pic:.5f}, lens {n_lens:.5f}, telescope {n_tel:.5f}")


def test_across_inset():
    """#1227: integrate.across_optics = "inset": the lens's field with the telescope blended in where it covers
    it. At the lens's image scale, and with integrate.inset_scale = "finest" at the telescope's: there the
    telescope's stars keep their own sharpness, the lens's light and sky are kept around it, and no step shows
    at its edge."""
    import copy
    import json
    import tempfile
    import cv2
    from scipy.spatial import cKDTree
    from deepskyproc import across
    from deepskyproc.config import DEFAULTS
    from astrocore import render
    from astrocore import stars as _st
    from astrocore.events import Reporter
    for scale in ("base", "finest"):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _two_optics(d, tel_noise=0.0008, tel_sky=0.05)
            res = [{"status": "ok", "optics": o, "out": str(d / "combined" / o), "reference_dir": str(d / "stacks" / o)}
                   for o in ("lens", "telescope")]
            cfg = copy.deepcopy(DEFAULTS)
            cfg["integrate"].update({"across_optics": "inset", "inset_scale": scale,
                                     "outputs": {"tiff16": False, "float32": True, "fits": True}})
            rep = across.run(res, d / "combined", cfg, Reporter("deepskyproc"))
            info = rep.get("picture", {})
            if not info.get("shape"):
                check(f"inset ({scale}): a picture", False, json.dumps(info))
                continue
            k = info["pixels_per_base_pixel"]
            pic = render.read_float(layout.at(d / "combined" / "all_optics", "combined_float32.tif"))
            lens = render.read_float(layout.at(d / "combined" / "lens", "combined_float32.tif"))
            h, w = lens.shape[:2]
            check(f"inset ({scale}): the lens's field, at {'the lens' if scale == 'base' else 'the telescope'}'s image scale",
                  tuple(pic.shape[:2]) == (round(h * k), round(w * k)) and abs(k - (1.0 if scale == "base" else 4.0)) < 0.01
                  and info["mode"] == "inset", f"{pic.shape}, {k}")
            m = np.array(rep["others"][0]["matrix_to_base"])
            t = np.array([[k, 0, (k - 1) / 2], [0, k, (k - 1) / 2]])
            mt = across._compose(t, m)
            W, H = pic.shape[1], pic.shape[0]
            tel_cov = cv2.warpAffine(np.ones((700, 1000), np.float32), mt, (W, H)) > 0.999
            it = int(40 * k)
            inner = cv2.erode(tel_cov.astype(np.uint8), None, iterations=it) > 0
            outer = cv2.dilate(tel_cov.astype(np.uint8), None, iterations=it) > 0
            # the stars: where the lens shows them, as bright, and inside the telescope's field as sharp as it draws them
            sp = _st.detect(pic.mean(axis=2), sigma=8, max_stars=800)
            sl = _st.detect(lens.mean(axis=2), sigma=8, max_stars=500)
            pp = np.column_stack([sp["x"], sp["y"]])
            ll = _st.apply(t, np.column_stack([sl["x"], sl["y"]]))
            dist, j = cKDTree(ll).query(pp, distance_upper_bound=2.0 * k)
            ins = inner[np.clip(pp[:, 1].round().astype(int), 0, H - 1), np.clip(pp[:, 0].round().astype(int), 0, W - 1)]
            good = np.isfinite(dist) & ins
            fp = _st.aperture_flux(pic.mean(axis=2), pp[good, 0], pp[good, 1], 7.0 * k) / (k * k)
            fl = _st.aperture_flux(lens.mean(axis=2), np.asarray(sl["x"])[j[good]], np.asarray(sl["y"])[j[good]], 7.0)
            ratio = float(np.median(fp / fl)) if good.sum() >= 8 else float("nan")
            fw_in = float(np.median(np.asarray(sp["fwhm"])[good])) / k if good.sum() else float("nan")
            check(f"inset ({scale}): the telescope's stars where the lens shows them, as bright",
                  good.sum() >= 8 and float(np.median(dist[good])) / k < 0.5 and abs(ratio - 1) < 0.05,
                  f"{int(good.sum())} stars, {float(np.median(dist[good])) / k:.3f} base px, light ratio {ratio:.4f}")
            if scale == "finest":
                check("inset (finest): the telescope's stars keep their own sharpness",
                      fw_in < 1.0, f"star width {fw_in:.2f} base px inside (the lens draws 3.5)")
            lum = cv2.medianBlur(pic.mean(axis=2).astype(np.float32), 5)
            step = float(np.median(lum[tel_cov & ~inner]) - np.median(lum[outer & ~tel_cov]))
            n_lens = _quiet_noise(lens, cv2.erode(np.ones((h, w), np.uint8), None, iterations=20) > 0)
            check(f"inset ({scale}): no step at the telescope's edge",
                  abs(step) < 0.5 * n_lens, f"step {step:.5f}, lens noise {n_lens:.5f}")
            outside = cv2.erode((~outer).astype(np.uint8), None, iterations=it) > 0
            lens_up = cv2.warpAffine(lens, t, (W, H), flags=cv2.INTER_CUBIC)
            diff = float(np.median(np.abs(cv2.GaussianBlur(pic - lens_up, (0, 0), 2 * k).mean(axis=2)[outside])))
            check(f"inset ({scale}): the lens's picture kept away from the telescope's field",
                  diff < 0.2 * n_lens, f"{diff:.6f}")


def test_review_resume():
    """With --review, the command a pause prints goes on pausing while a review point is left (#1258)."""
    from deepskyproc import cli
    stages, points = list(cli.STAGES), ["inventory", "stack"]
    check("review: after the inventory, the stack is still to come", cli.review_left(stages, "calibrate", points))
    check("review: after the stack, none is left", not cli.review_left(stages, "integrate", points))
    check("review: resumed at the stack itself, it pauses there", cli.review_left(stages, "stack", points))
    check("review: a review point at the last stage doesn't count", not cli.review_left(stages, stages[-1], [stages[-1]]))


if __name__ == "__main__":
    test_review_resume()
    test_across_optics()
    test_across_rich_field()
    test_across_optics_after_integrate()
    test_across_one_scale()
    test_across_inset()
    test_across_lens()
    test_integration_sky()
    test_integration_memory()
    test_nights_by_colour()
    test_integration_lens()
    test_integrate_helpers()
    test_astrocore()
    test_folders()
    test_reuse_note()
    test_cfa()
    test_metadata()
    test_workers()
    print(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)
