"""Light groups with too few frames to stack: one line that names them, no warnings of their own (#919)."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import calib_library as CL  # noqa: E402
from astrocore import inventory as INV  # noqa: E402
from astrocore.defaults import DEFAULTS  # noqa: E402

NIGHT = "2024-03-01"


class Rep:
    def progress(self, *a, **k):
        pass


def _lights(name, exposure, n):
    return [INV.Frame(path=f"/n/{name}_{i}.cr2", cls="light", auto_class="light", camera="Cam", iso=800,
                      exposure_s=exposure, optics="300mm", timestamp=f"{NIGHT}T21:00:{i:02d}") for i in range(n)]


def _plan(tmp_path, min_frames=5, **groups):
    """The plan and warnings of a night whose only calibration is an old flat: every group has something to say."""
    flat = CL.CalSet(id="old flat", kind="flat", camera="Cam", iso=800, exposure_s=0.01, files=["/c/f.cr2"] * 12,
                     date="2023-01-01", optics="300mm", source="library")
    s = copy.deepcopy(DEFAULTS)
    s["inventory"]["flat_exposure_check"] = False
    plan = INV.plan_calibration(groups, [flat], NIGHT, s, {}, tmp_path, Rep(), min_frames=min_frames)
    return plan, *INV.plan_warnings(plan, [flat], NIGHT, s["inventory"])


def test_only_the_real_group_warns(tmp_path):
    tests = {f"test{i:02d}": _lights(f"test{i:02d}", 1.0 + i, 1 + i % 2) for i in range(14)}
    plan, check, warnings = _plan(tmp_path, real=_lights("real", 60.0, 10), **tests)
    assert len(warnings) == 2 and all(w.startswith("real: ") for w in warnings), warnings   # no dark; the flat's age
    assert {f["group"] for f in check} == {"real"}
    line = INV.not_stacked_line(plan, 5)
    assert line.startswith("14 light groups with fewer than 5 frames are not stacked: test00 (1), test01 (2)")
    assert "and 2 more" in line and "real" not in line
    # calibration_plan.csv keeps every group with its notes
    INV.write_plan(plan, tmp_path / "plan.csv")
    rows = {r["group"]: r for r in INV.read_plan(tmp_path / "plan.csv")}
    assert len(rows) == 15 and "not stacked" in rows["test03"]["notes"] and "no dark" in rows["test03"]["notes"]
    assert set(rows["real"]) == set(INV.PLAN_FIELDS)


def test_when_the_small_groups_are_stacked_they_warn(tmp_path):
    # general.small_sets: a target with only a few frames is stacked anyway, with stack.min_frames 1
    plan, check, warnings = _plan(tmp_path, min_frames=1, a=_lights("a", 10.0, 2), b=_lights("b", 20.0, 1))
    assert len(warnings) == 4 and {f["group"] for f in check} == {"a", "b"}
    assert INV.not_stacked_line(plan, 1) is None


def test_a_typo_in_the_plan_is_named_for_any_group(tmp_path):
    plan, _c, _w = _plan(tmp_path, real=_lights("real", 60.0, 10), one=_lights("one", 5.0, 1))
    next(r for r in plan if r["group"] == "one")["flat"] = "old flta"
    _c, warnings = INV.plan_warnings(plan, [], NIGHT, {"flat_exposure_check": False})
    assert any(w.startswith("one: flat set 'old flta' not found") for w in warnings)
    assert INV.not_stacked_line(plan, 5).startswith("1 light group with fewer than 5 frames is not stacked: one (1)")
