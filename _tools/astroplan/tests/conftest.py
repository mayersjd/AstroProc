"""Tests use a gear file of their own, never a real shared gear file on this computer, and never the internet.

Every test starts with two setups, "Mak" (Canon EOS 4000D at 1250 mm) and "200 mm lens";
set_gear() replaces them."""
import os

import pytest

DEFAULT = [("Mak", "Canon EOS 4000D", 1250, 90), ("200 mm lens", "Canon EOS 4000D", 200, None)]


def set_gear(setups, path=None):
    """Write the test gear file: setups = [(name, camera, focal_mm, aperture_mm or None[, "fixed"]), ...]."""
    from astrocore import gear as G
    g = G.empty()
    cams = {}
    for row in setups:
        name, cam, focal, ap = row[:4]
        if cam not in cams:
            e = G.from_database("cameras", cam) or G.from_database("cameras", G.database_camera(cam)["name"])
            e["name"] = cam
            cams[cam] = e
        optic = {"name": f"{name} optic", "kind": "telescope" if ap else "lens", "focal_mm": focal}
        if ap:
            optic["aperture_mm"] = ap
        g["optics"].append(optic)
        s = {"name": name, "camera": cam, "optic": optic["name"]}
        if len(row) > 4 and row[4] == "fixed":
            if not g["mounts"]:
                g["mounts"].append({"name": "Tripod", "kind": "fixed", "tracking": False})
            s["mount"] = "Tripod"
        g["setups"].append(s)
    g["cameras"] = list(cams.values())
    return G.save(g, path or os.environ["ASTRO_GEAR"])


@pytest.fixture(autouse=True)
def _test_gear(tmp_path, monkeypatch):
    p = tmp_path / "test_astro_gear.json"
    monkeypatch.setenv("ASTRO_GEAR", str(p))
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_astro_site.json"))   # nor the shared site file
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")                       # nothing listens there: it fails at once (#1631)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "localhost,127.0.0.1")
    set_gear(DEFAULT, p)
