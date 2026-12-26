"""Which values make sense for a setting and which settings it needs (astrocore.limits, #1288)."""
from astrocore import limits as L
from astrocore.settings import describe_settings


def test_conditions():
    v = {"a.mode": "ghs", "a.looks": ["natural", "hdr"], "a.n": 0, "a.on": True, "a.path": None, "a.none": []}
    assert L.holds(L.needs("a.mode", "ghs", "x"), v) and not L.holds(L.needs("a.mode", "natural"), v)
    assert L.holds(L.needs("a.looks", "hdr"), v) and not L.holds(L.needs("a.looks", "eye"), v)      # a list holds one
    assert L.holds(L.unless("a.looks", "eye"), v) and not L.holds(L.unless("a.looks", "eye", "hdr"), v)
    assert not L.holds(L.unless("a.n", 0), v) and not L.holds(L.unless("a.n", 0.0), v)
    assert L.holds(L.needs("a.on", True), v) and not L.holds(L.needs("a.on", 1), v)                 # 1 isn't true
    assert not L.holds(L.unless("a.path", None), v) and L.holds(L.unless("a.n", False), v)
    assert L.holds(L.needs("a.none", "comet", []), v) and not L.holds(L.needs("a.looks", "comet", []), v)
    assert L.holds(L.either(L.needs("a.mode", "x"), L.needs("a.n", 0)), v)
    assert not L.holds(L.either(L.needs("a.mode", "x"), L.needs("a.n", 1)), v)


def test_nothing_is_called_idle_on_a_guess():
    """A setting that isn't there, or a kind of condition from a later version, counts as fulfilled."""
    assert L.holds(L.needs("b.gone", 1), {}) and L.holds({"key": "a.n", "above": 3}, {"a.n": 1})
    assert L.idle(None, {}) is None and L.idle([], {}) is None


def test_the_first_reason_in_words():
    conds = [L.unless("finish.denoise", 0), L.either(L.unless("finish.denoise", None), L.needs("finish.mode", "a", "b"))]
    assert L.idle(conds, {"finish.denoise": 1.0, "finish.mode": "c"}) is None
    assert L.in_words(L.idle(conds, {"finish.denoise": 0})) == "finish.denoise is not 0"
    why = L.idle(conds, {"finish.denoise": None, "finish.mode": "c"})
    assert L.in_words(why) == "finish.denoise is not null, or finish.mode is a or b"
    assert L.in_words(L.needs("a.b", True, "x", []), str.upper, repr) == "A.B is True or 'x'"
    assert L.in_words(L.needs("a.looks", "hdr"), lists={"a.looks"}) == "a.looks has hdr"


def test_a_range_is_a_guide():
    s = {"key": "a.b", **L.span(0, 3, 0.05, "px")}
    assert L.outside(s, 0) is None and L.outside(s, 3) is None and L.outside(s, 3.1) == "usually 0 to 3 px"
    assert all(L.outside(s, v) is None for v in ("auto", None, True, [9]))
    assert L.outside({"key": "a.c"}, 1e9) is None
    assert L.outside({"min": 1}, 0) == "usually 1 or more" and L.outside({"max": 5}, 6) == "usually 5 or less"


def test_info_carries_them():
    need = {"a.b": [L.needs("a.c", True)]}
    got = describe_settings({"a": {"b": 1.0, "c": True}}, ranges={"a.b": L.span(0, 2, 0.1)}, needs=need)
    assert got[0] == {"key": "a.b", "default": 1.0, "type": "float", "min": 0, "max": 2, "step": 0.1,
                      "depends_on": [{"key": "a.c", "values": [True]}]}
    assert got[1] == {"key": "a.c", "default": True, "type": "bool"}
    got[0]["depends_on"].append("changed")
    assert len(need["a.b"]) == 1                                                                    # the table is safe
