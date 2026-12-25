"""The row-banding offsets measured for a frame are kept for its next loads during a run's stacks (#1263): the frame
comes out the same, the second load doesn't measure again, another frame isn't given them, and nothing is kept
outside keep_deband()."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import stack as S  # noqa: E402


def _frame(seed=1, banded=True):
    rng = np.random.default_rng(seed)
    img = rng.normal(1000, 20, (256, 320)).astype(np.float32)
    if banded:
        img += rng.normal(0, 12, (256, 1)).astype(np.float32)
    mask = np.ones(img.shape, bool)
    mask[:10, :20] = False
    return img, mask


@pytest.mark.parametrize("banded", [True, False])
def test_kept_offsets_give_the_same_frame_without_measuring_again(tmp_path, monkeypatch, banded):
    img, mask = _frame(banded=banded)
    want, ratio = S.deband_rows(img.copy(), mask)
    measured = []
    real = S._deband_offsets
    monkeypatch.setattr(S, "_deband_offsets", lambda *a: measured.append(1) or real(*a))
    with S.keep_deband(tmp_path):
        folder = tmp_path / S.DEBAND_DIR
        a, ra = S.deband_rows(img.copy(), mask, cache_dir=folder)
        b, rb = S.deband_rows(img.copy(), mask, cache_dir=folder)
        assert len(list(folder.glob("*.npz"))) == 1 and not list(folder.glob("*.tmp.npz"))
    assert measured == [1], "the second load takes the kept offsets"
    assert a.tobytes() == b.tobytes() == want.tobytes() and ra == rb == ratio
    assert (ratio >= 1.5) == banded
    assert not (tmp_path / S.DEBAND_DIR).exists(), "removed at the end"


def test_another_frame_or_mask_is_measured_on_its_own(tmp_path):
    img, mask = _frame(1)
    other, _ = _frame(2)
    with S.keep_deband(tmp_path):
        folder = tmp_path / S.DEBAND_DIR
        S.deband_rows(img, mask, cache_dir=folder)
        b, _ = S.deband_rows(other, mask, cache_dir=folder)
        mask2 = mask.copy()
        mask2[100, 100] = False
        c, _ = S.deband_rows(img, mask2, cache_dir=folder)
        assert len(list(folder.glob("*.npz"))) == 3
    assert b.tobytes() == S.deband_rows(other, mask)[0].tobytes()
    assert c.tobytes() == S.deband_rows(img, mask2)[0].tobytes()


def test_nothing_is_kept_outside_a_run(tmp_path):
    img, mask = _frame()
    folder = tmp_path / S.DEBAND_DIR
    out, _ = S.deband_rows(img, mask, cache_dir=folder)
    assert not folder.exists() and out.tobytes() == S.deband_rows(img, mask)[0].tobytes()


def test_keep_deband_empties_what_a_stopped_run_left(tmp_path):
    (tmp_path / S.DEBAND_DIR).mkdir()
    (tmp_path / S.DEBAND_DIR / "old.npz").write_bytes(b"x")
    with pytest.raises(KeyboardInterrupt), S.keep_deband(tmp_path):
        assert not (tmp_path / S.DEBAND_DIR / "old.npz").exists()
        raise KeyboardInterrupt
    assert not (tmp_path / S.DEBAND_DIR).exists()
