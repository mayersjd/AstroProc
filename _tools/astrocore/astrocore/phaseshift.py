"""The shift between two pictures by phase correlation, without OpenCV's half-pixel error.

cv2.phaseCorrelate pads each side to a length the Fourier transform is fast for (cv2.getOptimalDFTSize).
Where that length is odd it takes the wrong pixel for zero shift, and its answer is half a pixel off along
that axis, even for a picture against itself (#1076; OpenCV 5.0 and 5.1). Here both pictures are padded to
an even length first.
"""
from __future__ import annotations

import cv2
import numpy as np


def even_dft_size(n: int) -> int:
    """The smallest even length of at least n that the Fourier transform is fast for."""
    n = cv2.getOptimalDFTSize(n)
    while n % 2:
        n = cv2.getOptimalDFTSize(n + 1)
    return n


def phase_correlate(ref: np.ndarray, img: np.ndarray, window: np.ndarray | None = None
                    ) -> tuple[tuple[float, float], float]:
    """cv2.phaseCorrelate(ref, img, window): ((dx, dy), response), with what is at (x, y) in `ref` found at
    (x + dx, y + dy) in `img`."""
    if ref.shape != img.shape:
        raise ValueError(f"the pictures differ in size: {ref.shape} and {img.shape}")
    a, b = np.ascontiguousarray(ref), np.ascontiguousarray(img)
    kind = np.float64 if np.float64 in (a.dtype, b.dtype) else np.float32
    a, b = a.astype(kind), b.astype(kind)
    if window is not None:
        a, b = a * window.astype(kind), b * window.astype(kind)
    h, w = a.shape
    down, right = even_dft_size(h) - h, even_dft_size(w) - w
    if down or right:
        a, b = (cv2.copyMakeBorder(x, 0, down, 0, right, cv2.BORDER_CONSTANT, value=0) for x in (a, b))
    (dx, dy), response = cv2.phaseCorrelate(a, b)
    return (float(dx), float(dy)), float(response)
