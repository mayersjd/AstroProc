"""A photo without a capture date goes through the inventory (#1045)."""
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc.inventory import measure_file  # noqa: E402  (first: cometproc finds astrocore)
from astrocore import readers  # noqa: E402
from astrocore.frames import Frame  # noqa: E402


def test_a_photo_without_a_date(tmp_path):
    """The reader marks its time as the file's date, which a frame has no field for: the run crashed on it."""
    from PIL import Image
    readers.install()
    p = tmp_path / "a.jpg"
    Image.fromarray(np.zeros((64, 96, 3), np.uint8)).save(p)
    os.utime(p, (1.768e9, 1.768e9))
    values, _small, _comet = measure_file(str(p), "", 5.0, 0.85, 12, "telescope")
    assert Frame(**values).timestamp.startswith("2026-01-")
