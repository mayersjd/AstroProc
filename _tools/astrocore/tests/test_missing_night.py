"""What is said about a night asked for that no target has (#1388)."""
from astrocore.sessions import _missing_nights

NIGHTS = [f"2099-01-{d:02d}" for d in range(1, 11)]


def test_nothing_to_say():
    assert _missing_nights(["2099-01-03"], [("M42", NIGHTS), ("M31", [])]) is None
    assert _missing_nights(["2099-01-03"], [("M42", [])]) is None         # no nights at all: another message's job


def test_the_nearest_nights_are_named():
    said = _missing_nights(["2099-01-03", "2099-01-14"], [("M31", ["2098-10-01"]), ("M42", NIGHTS)])
    assert said.startswith("no night 2099-01-14: M42 has 2099-01-06, 2099-01-07, 2099-01-08, 2099-01-09, 2099-01-10 "
                           "and 5 more; M31 has 2098-10-01 (")


def test_a_large_library_and_a_date_that_is_none():
    said = _missing_nights(["yesterday"], [(f"M{i}", ["2099-01-01"]) for i in range(1, 8)])
    assert said.startswith("no night yesterday: M1 has 2099-01-01;") and "and 3 other targets" in said
