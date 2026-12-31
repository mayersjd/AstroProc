"""Reading and writing pictures with OpenCV on any path.

On Windows, ``cv2.imread`` and ``cv2.imwrite`` open the file through a narrow ``char*`` path, so a
path with a character outside the Windows code page (``Ästrofotos Über Ω``, or a user name with
such a letter) fails: ``imwrite`` returns False without raising and ``imread`` returns None (#463).
These do the encoding and decoding in memory and leave the file itself to Python, which takes any
path. A failed write raises, so a run can't end with its pictures silently missing.

Use these instead of ``cv2.imread`` and ``cv2.imwrite`` everywhere (``dev/tests/test_sources.py``
checks)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from . import zips


def imread(path, flags: int = cv2.IMREAD_UNCHANGED):
    """``cv2.imread`` for any path: the picture, or None when the file is missing, empty or can't be
    decoded (as ``cv2.imread``)."""
    try:
        data = np.fromfile(str(zips.local(path)), dtype=np.uint8)
    except OSError:
        return None
    if not data.size:
        return None
    return cv2.imdecode(data, flags)


def imwrite(path, img, params=()) -> None:
    """``cv2.imwrite`` for any path; the format comes from the suffix. Makes the folder, and raises
    OSError when the picture can't be encoded or written (``cv2.imwrite`` only returns False)."""
    path = Path(path)
    try:
        ok, buf = cv2.imencode(path.suffix, img, list(params))
    except cv2.error as e:              # no encoder for the suffix, or a type it can't take
        raise OSError(f"could not encode {path.name}: {str(e).strip().splitlines()[-1]}") from e
    if not ok:
        raise OSError(f"could not encode {path.name} as {path.suffix or 'a picture'}")
    path.parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))


def video_writer(path, fourcc: str, fps: float, size):
    """``cv2.VideoWriter`` that raises OSError when the file can't be opened for writing, instead of
    one that silently writes nothing."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), float(fps), tuple(int(s) for s in size))
    if not vw.isOpened():
        raise OSError(f"could not open {path.name} to write a video (folder: {path.parent})")
    return vw
