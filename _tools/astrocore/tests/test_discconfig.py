"""astrocore.lucky.discconfig: the settings code solarproc and lunarproc share."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.lucky import discconfig as dc  # noqa: E402

DEFAULTS = {
    "general": {"root": None, "targets": ["Sun", "Solar"], "site_lat": None, "site_lon": None, "site_h": 0.0,
                "site_name": None},
    "stack": {"drizzle": "auto"},
    "finish": {"contrast": 1.0, "flatten_limb": 0.0, "colour": "neutral"},
}
CHOICES = {"finish.colour": ["neutral", "as-shot"], "stack.drizzle": ["auto", 1.0, 1.5]}


def _check(cfg, more=None):
    dc.check(cfg, CHOICES, non_negative=("contrast", "flatten_limb"), unit=("flatten_limb",), more=more)


def _cfg(**finish):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["finish"].update(finish)
    return cfg


def test_check_passes_defaults_and_any_drizzle_number():
    _check(_cfg())
    cfg = _cfg()
    cfg["stack"]["drizzle"] = 1.25
    _check(cfg)


@pytest.mark.parametrize("finish, msg", [
    ({"colour": "pink"}, "finish.colour must be one of neutral, as-shot, got 'pink'"),
    ({"contrast": -1}, "finish.contrast must be a number 0 or more, got -1"),
    ({"flatten_limb": 1.5}, "finish.flatten_limb must be between 0 and 1"),
])
def test_check_messages(finish, msg):
    with pytest.raises(ValueError) as e:
        _check(_cfg(**finish))
    assert str(e.value) == msg


def test_check_runs_the_tools_own_checks_before_the_site():
    cfg = _cfg()
    cfg["general"]["site_lat"] = 10.0

    def more(c):
        raise ValueError("own")
    with pytest.raises(ValueError, match="own"):
        _check(cfg, more)
    with pytest.raises(ValueError, match="go together"):
        _check(cfg)


def test_load_config_overrides_and_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRO_SITE", str(tmp_path / "no_site.json"))      # no shared site
    f = tmp_path / "c.json"
    f.write_text('{"finish": {"contrast": 0.5}}', encoding="utf-8")
    cfg = dc.load_config(DEFAULTS, _check, f, {"finish": {"colour": "as-shot"}})
    assert cfg["finish"]["contrast"] == 0.5 and cfg["finish"]["colour"] == "as-shot"
    assert DEFAULTS["finish"]["contrast"] == 1.0            # the defaults aren't touched
    with pytest.raises(ValueError):
        dc.load_config(DEFAULTS, _check, None, {"finish": {"contrast": -2}})


def test_non_defaults_site_and_targets():
    cfg = _cfg(contrast=2.0)
    cfg["general"].update(root="/lib", site_lat=1.0, site_lon=2.0, site_h=None)
    assert dc.non_defaults(DEFAULTS, cfg) == {"finish": {"contrast": 2.0},
                                              "general": {"site_lat": 1.0, "site_lon": 2.0, "site_h": None}}
    assert dc.site_of(cfg) == {"lat": 1.0, "lon": 2.0, "h": 0.0}
    assert dc.site_of(_cfg()) is None
    assert dc.targets_of(cfg, "Sun") == {"Sun": ["Solar"]}


def test_the_shared_sections_have_help_and_their_choices():
    from astrocore.settings import comments
    helps = comments(Path(dc.__file__))
    for sec, items in dc.SHARED.items():
        for key in items:
            assert helps.get((sec, key)), f"{sec}.{key} has no comment"
    for key in dc.SHARED_CHOICES:
        sec, name = key.split(".")
        assert sec in ("general", "finish") or name in dc.SHARED[sec], key
    d = {s["key"]: s for s in dc.describe_settings({"mosaic": copy.deepcopy(dc.SHARED["mosaic"])},
                                                   __file__, dc.SHARED_CHOICES)}
    assert d["mosaic.blend"]["choices"] == ["multiband", "feather"] and "multiband" in d["mosaic.blend"]["help"]
