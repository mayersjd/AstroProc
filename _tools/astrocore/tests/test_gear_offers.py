"""Gear seen in your files, offered to add (#234, astrocore.gear.gear_offers and apply_offer)."""
from __future__ import annotations

from astrocore import gear as G


def _seen(*rows):
    return [{"camera": c, "focal_mm": f, "count": n, "run": r} for c, f, n, r in rows]


def test_unknown_camera_and_lens_offered_most_frames_first():
    g = G.empty()
    offers = G.gear_offers(g, _seen(("Canon EOS 4000D", 50, 20, "a"), ("Canon EOS 4000D", 300, 200, "a"),
                                    ("Canon EOS 4000D", 300.04, 40, "b")))
    assert [o["key"] for o in offers] == ["canon eos 4000d|300", "canon eos 4000d|50"]
    o = offers[0]
    assert o["frames"] == 240 and o["runs"] == ["a", "b"] and o["known_camera"] and not o["needs"]
    assert o["add"]["cameras"][0]["name"] == "Canon EOS 4000D" and o["add"]["cameras"][0].get("pixel_um")
    assert o["add"]["optics"] == [{"name": "300 mm lens", "kind": "lens", "focal_mm": 300.0}]
    assert o["add"]["setups"] == [{"name": "Canon EOS 4000D + 300 mm lens", "camera": "Canon EOS 4000D",
                                   "optic": "300 mm lens"}]
    assert "240 frames in 2 runs" in o["text"] and "built-in list has it" in o["text"]
    assert g == G.empty()                                   # offering adds nothing


def test_apply_reuses_what_an_earlier_offer_added_and_validates():
    g = G.empty()
    offers = G.gear_offers(g, _seen(("Canon EOS 4000D", 300, 200, "a"), ("Canon EOS 4000D", 50, 20, "a")))
    a1 = G.apply_offer(g, offers[0])
    a2 = G.apply_offer(g, offers[1])
    assert a1["cameras"] == ["Canon EOS 4000D"] and a2["cameras"] == []          # the camera once
    assert [s["name"] for s in g["setups"]] == ["Canon EOS 4000D + 300 mm lens", "Canon EOS 4000D + 50 mm lens"]
    assert G.validate(g) == []
    assert G.gear_offers(g, _seen(("Canon EOS 4000D", 300, 200, "a"))) == []   # matched now
    assert G.apply_offer(g, offers[0]) == {"cameras": [], "optics": [], "setups": []}   # twice: nothing more


def test_known_camera_and_optic_need_only_a_setup():
    g = G.empty()
    g["cameras"].append({"name": "My 4000D", "exif": ["Canon EOS 4000D"], "pixel_um": 4.3, "sensor_mm": [22.3, 14.9]})
    g["optics"].append({"name": "Zoom", "kind": "lens", "focal_mm": 250, "focal_min_mm": 75, "focal_max_mm": 250})
    (o,) = G.gear_offers(g, _seen(("Canon EOS 4000D", 135, 10, "a")))
    assert o["add"]["cameras"] == [] and o["add"]["optics"] == [] and "no setup pairs them" in o["text"]
    assert o["add"]["setups"][0] == {"name": "My 4000D + Zoom", "camera": "My 4000D", "optic": "Zoom"}


def test_unknown_astro_camera_telescope_and_no_focal():
    g = G.empty()
    offers = {o["key"]: o for o in G.gear_offers(g, _seen(("Mystery Cam 9", None, 5, "a"),
                                                          ("Mystery ASI Thing", 800, 5, "a")))}
    m = offers["mystery cam 9"]
    assert not m["known_camera"] and m["needs"] and m["add"]["setups"] == [] and m["add"]["optics"] == []
    assert m["add"]["cameras"] == [{"name": "Mystery Cam 9", "kind": "dslr", "exif": ["Mystery Cam 9"], "colour": True}]
    t = offers["mystery asi thing|800"]
    assert t["add"]["optics"][0]["kind"] == "telescope" and "800 mm telescope" in t["text"]


def test_left_out():
    g = G.empty()
    g["cameras"].append({"name": "Old", "exif": ["Canon EOS 20D"], "pixel_um": 6.4, "sensor_mm": [22.5, 15],
                         "retired": True})
    g["cameras"].append({"name": "Mine", "exif": ["Canon EOS 6D"], "pixel_um": 6.5, "sensor_mm": [36, 24]})
    seen = _seen(("Canon EOS 20D", 50, 3, "a"),          # a retired camera
                 ("Canon EOS 6D", None, 3, "a"),          # yours, on a telescope the files don't name
                 ("", 50, 3, "a"),                        # no camera name
                 ("Canon EOS 4000D", 300, 3, "a"))
    assert [o["key"] for o in G.gear_offers(g, seen)] == ["canon eos 4000d|300"]
    assert G.gear_offers(g, seen, dismissed={"canon eos 4000d|300"}) == []
    assert G.gear_offers(g, [None, {"camera": "X", "focal_mm": "odd", "count": "?"}])[0]["key"] == "x"
