"""The message at a review point (#1404)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc.cli import STAGES, _gear_pause_note, _review_pause_note  # noqa: E402


@pytest.mark.parametrize("stage", STAGES[:-1])
def test_every_stage_can_be_a_review_point(stage):
    """general.review_points takes any stage; the ones without a text of their own ended in a KeyError."""
    said = _review_pause_note(Path("photos"), {}, STAGES, stage)
    assert said.startswith("check ") and f"--from {STAGES[STAGES.index(stage) + 1]} --review" in said


def test_a_run_without_the_finish_goes_on_without_it():
    """Both commands that go on from a pause keep --no-finish (#1543)."""
    ctx = {"gear_setup": "auto", "no_finish": True}
    assert _review_pause_note(Path("photos"), ctx, STAGES[:-1], "locate").endswith("--from stack --review --no-finish")
    assert "--from calibrate --gear-confirmed --no-finish" in _gear_pause_note(Path("photos"), ctx, {"review": False}, [("a", "inventory", ["x"])])
