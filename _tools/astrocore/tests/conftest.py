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


@pytest.fixture(autouse=True, scope="session")
def _no_internet():
    """A finish with a plate solve downloads what its chart labels: here every request but one to this computer fails at
    once, as with run_all_tests.py (#1631)."""
    with pytest.MonkeyPatch.context() as mp:
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            mp.setenv(name, "http://127.0.0.1:9")
        for name in ("NO_PROXY", "no_proxy"):
            mp.setenv(name, "localhost,127.0.0.1")
        yield
