"""What several of astrocore's tests share."""
import os

import pytest


@pytest.fixture
def card(monkeypatch):
    """The graphics card, or Mesa's software driver in its place (slow, but it gives a card's answers)."""
    from astrocore import gpu
    monkeypatch.setenv(gpu.SOFTWARE_ENV, "1")
    gpu.forget()
    try:
        yield gpu.card()
    except gpu.Unavailable as e:
        if os.environ.get("ASTROPROC_GPU_REQUIRED") == "1":
            raise
        pytest.skip(f"platform: no graphics driver here ({e})")
    finally:
        gpu.forget()
