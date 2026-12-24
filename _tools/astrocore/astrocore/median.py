"""The median of the 3 x 3 or 5 x 5 pixels around each pixel, fast.

scipy's median_filter and OpenCV's medianBlur give the same values for these sizes. OpenCV compares whole
rows of pixels at once and is tens of times as fast, but takes only a few types of numbers, wants every one of
them to be a number (no NaN), and repeats the edge pixels outside the picture. So it does the work where it can,
and scipy does the rest: the result never depends on which of them it was.
"""
from __future__ import annotations

import numpy as np

_CV_TYPES = (np.float32, np.uint8, np.uint16)
_SMALLEST = 8              # pixels across: scipy takes a smaller picture, where speed doesn't matter


def median_filter(img: np.ndarray, size: int) -> np.ndarray:
    """scipy.ndimage.median_filter(img, size, mode="nearest") for a 2-D picture and size 3 or 5, the same values
    and type. For size 3 that is also scipy's default mode, "reflect": one pixel outside the edge, both give the
    edge pixel again."""
    if (img.ndim == 2 and size in (3, 5) and img.dtype in _CV_TYPES and min(img.shape) >= _SMALLEST
            and (img.dtype != np.float32 or np.isfinite(img).all())):
        import cv2
        return cv2.medianBlur(np.ascontiguousarray(img), size)
    from scipy import ndimage
    return ndimage.median_filter(img, size=size, mode="nearest")
