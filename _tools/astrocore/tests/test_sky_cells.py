"""The sky cells written beside a stack (stack._write_sky_cells)."""
from __future__ import annotations

import numpy as np

from astrocore import stack as S

CFA = [[0, 1], [3, 2]]


def _group(n: int):
    frames = [{"path": f"{i}", "m": [[1, 0, i], [0, 1, 2 * i]], "k": 1 + i / 100, "w": 1.0, "bg": [10, 20, 30]}
              for i in range(n)]
    meas = {f["path"]: {"sky_map": np.full((4, 6, 3), 20.0 + i, np.float32)} for i, f in enumerate(frames)}
    return frames, meas


def test_every_frames_place_and_some_frames_skies(tmp_path):
    frames, meas = _group(60)
    pattern = tmp_path / "pattern.npy"
    np.save(pattern, np.full((256, 384), 2.0, np.float16))            # what the stack took off every frame
    S._write_sky_cells(tmp_path / "sky_cells.npz", frames, meas, (256, 384), pattern, CFA, {})
    with np.load(tmp_path / "sky_cells.npz") as z:
        assert z["m"].shape == (60, 2, 3) and z["bg"].shape == (60, 3) and len(z["k"]) == len(z["w"]) == 60
        assert len(z["which"]) == len(z["maps"]) == S.SKY_CELL_FRAMES
        assert z["which"][0] == 0 and z["which"][-1] == 59
        assert np.allclose(z["maps"][-1], 20 + 59 - 2) and tuple(z["shape"]) == (256, 384)


def test_none_when_each_frame_got_the_references_sky(tmp_path):
    frames, meas = _group(3)
    path = tmp_path / "sky_cells.npz"
    S._write_sky_cells(path, frames, meas, (256, 384), None, CFA, {})
    assert path.exists()
    S._write_sky_cells(path, frames, meas, (256, 384), None, CFA, {"local_normalization": "smooth"})
    assert not path.exists()                                          # an earlier run's doesn't stay either
