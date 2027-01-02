"""The stack on the graphics card (astrocore.gpustack, #1266) against the processor's, on made-up frames.

The tests that need a card run on a software driver (Mesa's lavapipe) as well as on a real one; without wgpu or any
driver they are skipped with a line that says so."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import gpu, gpucheck, gpustack  # noqa: E402
from astrocore import localnorm, lensmap  # noqa: E402, F401
from astrocore import stack as S  # noqa: E402

H, W = 210, 330
SKY = np.array([900.0, 1500.0, 1200.0])
NOISE = 25.0
BAYER = [[0, 1], [3, 2]]
MONO = [[0, 0], [0, 0]]


def _matrix(i, turn=0.004):
    a = turn * i + (np.pi if i == 5 else 0)                  # frame 5 from the other side of the meridian
    m = np.array([[np.cos(a), -np.sin(a), 1.31 * i + 0.4], [np.sin(a), np.cos(a), -0.83 * i + 0.2]])
    if i == 5:
        m[:, 2] += [W - 1, H - 1]
    return m


def _scene(i, cfa):
    """Frame i: sky per colour with its own noise, stars that stay on the sky (some saturated), a satellite trail in
    frame 2 and a cosmic ray in frame 4."""
    yy, xx = np.mgrid[0:H, 0:W]
    inv = np.linalg.inv(np.vstack([_matrix(i), [0, 0, 1]]))
    img = np.random.default_rng(i).normal(0, NOISE, (H, W))
    masks = S.channel_masks((H, W), cfa) if cfa != MONO else [np.ones((H, W), bool)]
    for c, m in enumerate(masks):
        img += SKY[c] * m
    for x, y, a in zip(*np.random.default_rng(99).uniform([[0], [0], [300]], [[W], [H], [30000]], (3, 30)), strict=True):
        px, py = (inv @ [x, y, 1])[:2]
        img += a * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * 1.6 ** 2))
    if i == 2:
        img[np.abs(yy - 0.4 * xx - 30) < 1.5] += 2500
    if i == 4:
        img[90:93, 140:142] += 8000
    return np.clip(img, 0, 16000)


def _load(cfa):
    def load(path, group, cal_dir, pattern=None, deband=False):
        img = _scene(int(Path(path).stem.split("_")[1]), cfa).astype(np.float32)
        mask = np.ones((H, W), bool)
        mask[:14, :40] = False
        mask[100, 200] = False
        return img, {"black": [0], "clip": 16000, "cfa": cfa}, np.where(mask, img, 0), mask
    return load


class _Threads(ThreadPoolExecutor):
    def __init__(self, max_workers, threads=None):
        super().__init__(max_workers)


class _Rep:
    tool = "deepskyproc"

    def __init__(self):
        self.said, self.steps, self.warned = [], [], []

    def progress(self, done, total, *a, **k):
        self.steps.append((done, total))

    def info(self, text):
        self.said.append(text)

    def warning(self, text):
        self.said.append(text)
        self.warned.append(text)


def _frames(n=9, **more):
    return [{"path": f"/x/f_{i}.fit", "m": _matrix(i), "k": 1.0 + 0.02 * i, "bg": SKY + 3 * i, "w": 1.0 - 0.04 * i,
             "noise_norm": NOISE, **{k: v(i) for k, v in more.items()}} for i in range(n)]


def _job(**more):
    return {"group": "g", "cal_dir": "/x", "shape": [H, W], "ref_bg": SKY.tolist(), "sat_level": 0.9,
            "interp": "lanczos", "clip_sigma": 3.0, "min_clip_frames": 5, "pattern": None, "deband": False,
            "trail_mask": True, "rejection": "sigma", **more}


TRAIL = {"x0": 0, "y0": 30, "x1": W - 1, "y1": 30 + 0.4 * (W - 1), "reach_px": 3.0}
KEEP = ("sw", "swcov", "swsat", "ncount", "ntrail")


def _both(monkeypatch, tmp_path, card, frames, cfa, **more):
    monkeypatch.setattr(S, "_load_calibrated", _load(cfa))
    tp = np.clip(np.random.default_rng(5).random((H // 8, W // 8)) + 0.5, 0, 1).astype(np.float32)
    monkeypatch.setattr(S, "_throughput_small", lambda cal_dir, group, f: tp)
    monkeypatch.setattr(S._workers, "pool", _Threads)
    job = _job(**more)
    cpu = S.two_pass(S.accumulate, S.split_frames(frames), {**job, "small_maps": False}, (H, W), 1, tmp_path, _Rep(),
                     "g", keep=KEEP, first_band={"small_maps": True}, first_keys=("swtp",), workers=2)
    return cpu, gpustack.two_pass(card, frames, job, (H, W), _Rep(), "g", 2)


def _agree(cpu, got, n, share=1.0):
    """Within a hundredth of the stack's noise wherever both kept the same frames (or in `share` of those pixels), and
    hardly any pixel where they didn't."""
    assert set(got) == set(cpu)
    for k in KEEP + ("nrej", "stack", "swtp"):
        assert got[k].shape == cpu[k].shape and got[k].dtype == cpu[k].dtype, k
    for k in ("ncount", "ntrail"):
        assert (got[k] != cpu[k]).mean() < 1e-4, k
    for k in ("sw", "swcov", "swsat", "swtp"):
        assert (np.abs(got[k] - cpu[k]) > 1e-4).mean() < 1e-4, k
    same = (got["nrej"] == cpu["nrej"]) & (got["ncount"] == cpu["ncount"])
    assert same.mean() > 0.9995
    off = np.abs(got["stack"] - cpu["stack"])[same]
    assert np.quantile(off, share) < 0.01 * NOISE / np.sqrt(n) + 2e-6 * got["stack"].max(), off.max()


@pytest.mark.parametrize("cfa", [BAYER, [[1, 0], [2, 3]], MONO], ids=["RGGB", "GRBG", "mono"])
def test_the_card_makes_the_processors_stack(monkeypatch, tmp_path, card, cfa):
    frames = _frames(trails=lambda i: [TRAIL] if i == 2 else [])
    cpu, got = _both(monkeypatch, tmp_path, card, frames, cfa)
    assert cpu["nrej"][:].sum() > 0 and cpu["ntrail"].sum() > 0 and (cpu["swsat"] > 0).any()
    _agree(cpu, got, len(frames))


def _lens():
    """A lens model that bends the corners by a few pixels."""
    n = len(lensmap._powers(3))
    rng = np.random.default_rng(3)
    return {"degree": 3, "centre": [W / 2, H / 2], "scale": W / 2, "x": rng.uniform(-1.5, 1.5, n).tolist(),
            "y": rng.uniform(-1.5, 1.5, n).tolist()}


def _surface(i):
    gh, gw = -(-(H // 2) // localnorm.CELL), -(-(W // 2) // localnorm.CELL)
    slope = np.linspace(-20, 20, gw)[None, :, None] * (i % 3) + np.linspace(0, 9, gh)[:, None, None]
    return (SKY * (1 - (1.0 + 0.02 * i)) - 3 * i + slope).astype(np.float32)


def test_a_bending_lens_and_local_normalization(monkeypatch, tmp_path, card):
    frames = _frames(lens=lambda i: _lens() if i % 2 else None, ln=lambda i: _surface(i) if i % 3 else None)
    cpu, got = _both(monkeypatch, tmp_path, card, frames, BAYER)
    # OpenCV rounds a bent position to 1/32 pixel; where it lies on the edge between two, the card may take the other
    # one, and beside a bright star that shows: in at most 2 pixels of 1000, by under 0.2 % of the star
    _agree(cpu, got, len(frames), 0.998)
    assert np.abs(got["stack"] - cpu["stack"]).max() < 0.002 * cpu["stack"].max()


def test_in_bands_when_the_card_has_little_memory(monkeypatch, tmp_path, card):
    frames = _frames(7)
    whole = _both(monkeypatch, tmp_path, card, frames, BAYER)[1]
    real, room = card.buffer, {"left": 0}

    def buffer(nbytes):                                          # a card whose memory is full after room["left"] bytes
        room["left"] -= nbytes
        if room["left"] < 0:
            raise gpu.TooBig("its memory is full")
        return real(nbytes)
    monkeypatch.setattr(card, "buffer", buffer)
    monkeypatch.setattr(gpustack, "_tables", lambda *a, _t=gpustack._tables: (room.update(left=1 << 20), _t(*a))[1])
    made = []
    monkeypatch.setattr(gpustack, "_OnCard", lambda *a, _c=gpustack._OnCard: (
        room.update(left=17 * H * W + 64 * W * (H // 3 + 2)), made.append(a[3]), _c(*a))[2])
    banded = gpustack.two_pass(card, frames, _job(), (H, W), rep := _Rep(), "g", 2)
    assert made[:2] == [H, H // 2] and rep.steps[-1][0] == rep.steps[-1][1]
    for k in whole:
        assert np.array_equal(whole[k], banded[k]), k                     # the bands change nothing
    monkeypatch.setattr(card, "largest", 12 * W * H - 16)                 # not even one frame fits
    with pytest.raises(gpu.TooBig):
        gpustack.two_pass(card, frames, _job(), (H, W), _Rep(), "g", 2)


def test_what_the_card_leaves_to_the_processor():
    ok = ("sigma", None, "lanczos", BAYER, (4000, 6000))
    assert gpustack.can_do(*ok) is None and gpustack.can_do("sigma", None, "lanczos", MONO, (4000, 6000)) is None
    assert "drizzle" in gpustack.can_do("sigma", 2, *ok[2:])
    assert "Winsorized" in gpustack.can_do("winsorized", *ok[1:]) and "ESD" in gpustack.can_do("esd", *ok[1:])
    assert "cubic" in gpustack.can_do(*ok[:2], "cubic", *ok[3:])
    assert "colour pattern" in gpustack.can_do(*ok[:3], [[0, 0], [1, 2]], ok[4])
    assert "size" in gpustack.can_do(*ok[:4], (20000, 20000))


def test_lanczos_weights_are_opencvs():
    import cv2
    rng = np.random.default_rng(1)
    img = rng.normal(2000, 30, (24, 24)).astype(np.float32)
    t = gpustack.lanczos_table()
    for i, j in ((0, 0), (5, 9), (31, 16)):
        got = cv2.warpAffine(img, np.array([[1.0, 0, -i / 32], [0, 1.0, -j / 32]]), (24, 24), flags=cv2.INTER_LANCZOS4)
        want = t[j] @ img[9:17, 9:17] @ t[i]
        assert abs(got[12, 12] - want) < 2e-3


SS = {"graphics_card": "auto", "interpolation": "lanczos"}


def test_the_setting_and_what_the_report_says(monkeypatch):
    rep = _Rep()
    assert S._engine({"interpolation": "lanczos"}, "g", "sigma", None, BAYER, (H, W), rep) == (None, None) and not rep.said
    with pytest.raises(ValueError, match="graphics_card"):
        S._engine({**SS, "graphics_card": "fast"}, "g", "sigma", None, BAYER, (H, W), rep)
    asked = []
    monkeypatch.setattr(gpucheck, "_ONCE", {})
    monkeypatch.setattr(gpucheck, "_provide", lambda rep: asked.append(1) or "no connection")
    monkeypatch.setattr(gpu, "installed", lambda: False)
    gpu.forget()
    # work that the card can't do: nothing is added for it, and no warning
    card, says = S._engine(SS, "g", "esd", None, BAYER, (H, W), rep)
    assert card is None and "ESD" in says["why"] and not asked and not rep.warned
    for group in ("g", "h"):
        card, says = S._engine(SS, group, "sigma", None, BAYER, (H, W), rep)
        assert card is None and says["used"] == "processor" and "wgpu" in says["why"] and "no connection" in says["why"]
        assert rep.said[-1].startswith(f"{group}: stacked on the processor") and "wgpu" in rep.said[-1]
    assert asked == [1] and len(rep.warned) == 1 and "graphics --install" in rep.warned[0]
    gpu.forget()


def test_a_package_that_was_added_is_used(monkeypatch):
    """The card is looked for after the package is added, not before (#1719)."""
    there = []
    monkeypatch.setattr(gpucheck, "_ONCE", {})
    monkeypatch.setattr(gpucheck, "_provide", lambda rep: there.append(1))
    monkeypatch.setattr(gpu, "_adapter", lambda: there or pytest.fail("looked for before it was added"))
    monkeypatch.setattr(gpu, "Card", lambda _adapter: SimpleNamespace(name="A card", info={"name": "A card", "driver": "1"}))
    gpu.forget()
    card, says = S._engine(SS, "g", "sigma", None, BAYER, (H, W), rep := _Rep())
    assert card.name == "A card" and says["used"] == "graphics card" and not rep.warned
    gpu.forget()


def test_a_software_driver_is_not_a_card(monkeypatch, card):
    if card.info["kind"].upper() != "CPU":
        pytest.skip("platform: a real graphics card is here")
    monkeypatch.delenv(gpu.SOFTWARE_ENV)
    gpu.forget()
    with pytest.raises(gpu.Unavailable, match="software"):
        gpu.card()


def test_a_card_that_fails_leaves_the_stack_to_the_processor(monkeypatch):
    class Broken:
        largest = 1 << 30

    def fail(*a, **k):
        raise RuntimeError("device lost")
    monkeypatch.setattr(gpustack, "_ready", fail)
    rep, says = _Rep(), {"asked": "auto", "used": "graphics card"}
    assert S._on_card(Broken(), says, _frames(5), _job(), (H, W), rep, "g", 2) is None
    assert says["used"] == "processor" and "device lost" in says["why"] and "processor makes it" in rep.said[-1]


def test_a_missing_package_is_no_card(monkeypatch):
    monkeypatch.setattr(gpu, "installed", lambda: False)
    gpu.forget()
    with pytest.raises(gpu.Unavailable, match="wgpu"):
        gpu.card()
    gpu.forget()
