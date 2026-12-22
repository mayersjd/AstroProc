"""astrocore.lucky.teach: references from hand-processed pictures (the Sun and Moon tools' fit)."""
import numpy as np
import pytest

from astrocore.lucky import teach as T


def _teacher():
    """A made-up tool whose 'finish' is a gamma and a gain on the brightness."""
    def measure(lum):
        h, w = lum.shape
        return {"fit": {"ok": True, "cx": w / 2, "cy": h / 2, "r": min(h, w) / 3}}

    def finish_lum(stack, noise, fc, geo):
        return np.clip(fc["gain"] * stack, 0, 1) ** (1 / fc["gamma"])

    def region(geo, shape):
        return np.ones(shape, bool)
    return T.Teacher(tool="testproc", version="0", body="the test", lights=("white-light", "red"),
                     keys=("gain", "gamma"), bounds={"gain": (0.5, 3.0), "gamma": (0.6, 3.0)},
                     steps={"gain": 0.4, "gamma": 0.3}, ratio_keys=("gain",),
                     grid=(("gain", (1.0, 2.0)), ("gamma", (1.0, 2.0))),
                     measure=measure, finish_lum=finish_lum, region=region)


def test_the_search_finds_the_settings_of_a_made_picture(tmp_path):
    from astrocore.lucky import sources
    rng = np.random.default_rng(0)
    stack = (0.05 + 0.4 * cv_blur(rng.random((200, 220)).astype(np.float32))).astype(np.float32)
    t = _teacher()
    hand = t.finish_lum(stack, None, {"gain": 1.0, "gamma": 2.2}, None)
    sources.imwrite(tmp_path / "s.tif", stack)
    sources.imwrite(tmp_path / "h.tif", (hand[10:190, 5:210] * 65535).astype(np.uint16))
    pair = T.fit_pair(t, tmp_path / "s.tif", tmp_path / "h.tif", {"gain": 1.0, "gamma": 1.0}, "white-light",
                      log=lambda *a: None)
    assert pair["params"]["gamma"] == pytest.approx(2.2, abs=0.15) and pair["difference"] < 0.05, pair
    assert pair["offset_px"] == pytest.approx([5, 10], abs=0.3)


def cv_blur(x):
    """Smooth random structure, stretched to 0..1."""
    import cv2
    b = cv2.GaussianBlur(x, (0, 0), 3.0)
    return (b - b.min()) / (b.max() - b.min())


def test_pairs_averaged_and_the_reference_used(tmp_path):
    t = _teacher()
    pairs = [{"light": "white-light", "params": {"gain": 1.0, "gamma": 1.0}},
             {"light": "white-light", "params": {"gain": 4.0, "gamma": 2.0}}]
    ref = T.combine(t, pairs, "x")
    assert ref["lights"]["white-light"]["params"] == {"gain": 2.0, "gamma": 1.5} and "red" not in ref["lights"]
    T.save(ref, tmp_path / "r.json")
    defaults = {"gain": 1.0, "gamma": 1.0, "reference": ""}
    fc = dict(defaults, reference=str(tmp_path / "r.json"), gamma=1.2)
    result = {"warnings": []}
    got = T.with_reference(t, fc, defaults, "white-light", result)
    assert got["gain"] == 2.0 and got["gamma"] == 1.2 and result["reference"]["kept_as_set"] == ["gamma"]
    result = {"warnings": []}
    assert T.with_reference(t, fc, defaults, "red", result) == fc and result["warnings"]
    with pytest.raises(ValueError, match="lack gamma"):
        (tmp_path / "bad.json").write_text('{"lights": {"red": {"params": {"gain": 1}}}}')
        T.load(tmp_path / "bad.json", t.keys)
