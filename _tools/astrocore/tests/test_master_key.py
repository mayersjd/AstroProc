"""A master's key (the end of its file name) says what it is made of, not where it lies (#1327): a flat over the
same bias gets the same key in two runs' folders, and a new one when the bias's frames change."""
import os

from astrocore import calibrate as C
from astrocore import layout

CS = {"clip_sigma": 3.0}


def _frames(folder, n, size=64):
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        p = folder / f"f{i}.fits"
        p.write_bytes(b"x" * size)
        os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
        out.append(str(p))
    return out


def test_under_key_is_the_masters_own_key():
    assert C.under_key(None) == "" and C.under_key("") == ""
    assert C.under_key("/run 1/calibration/bias_night_2026-01-15_bias_ISO100_1-100s_f8baeed7cc44.npy") == "f8baeed7cc44"
    assert C.under_key(r"C:\Runs\b\bias_x_0123456789ab.npy") == "0123456789ab"
    # a file not named by a key keeps its path, as before
    assert C.under_key("/elsewhere/my_bias.npy") == "/elsewhere/my_bias.npy"


def test_same_flat_over_the_same_bias_in_two_run_folders(tmp_path):
    bias = _frames(tmp_path / "lib" / "Bias", 5)
    flats = _frames(tmp_path / "lib" / "Flats", 5)
    bkey = C.master_key("bias", bias, CS)
    keys = []
    for run in ("2026-01-15_processed-20261226-1824", "2026-01-15_processed-20261226-1931"):
        under = layout.at(tmp_path / "_processed" / run, f"calibration/bias_night_2026-01-15_bias_ISO100_{bkey}.npy")
        keys.append(C.master_key("flat", flats, CS, C.under_key(str(under))))
    assert keys[0] == keys[1]
    # the old way, the path itself, gave two keys
    assert len({C.master_key("flat", flats, CS, str(tmp_path / r / "b.npy")) for r in ("a", "b")}) == 2


def test_a_new_key_when_the_bias_frames_change(tmp_path):
    bias = _frames(tmp_path / "Bias", 5)
    flats = _frames(tmp_path / "Flats", 5)
    k1 = C.master_key("flat", flats, CS, C.master_key("bias", bias, CS))
    bias2 = _frames(tmp_path / "Bias", 6)            # one more bias frame
    k2 = C.master_key("flat", flats, CS, C.master_key("bias", bias2, CS))
    os.utime(bias[0], (1_800_000_000, 1_800_000_000))  # a frame changed
    k3 = C.master_key("flat", flats, CS, C.master_key("bias", bias, CS))
    assert len({k1, k2, k3}) == 3
