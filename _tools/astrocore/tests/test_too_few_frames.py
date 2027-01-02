"""A group with too few frames that line up isn't stacked, and the log says how many, how many it needs and why (#1663)."""
from astrocore import stack


class Rep:
    def __init__(self):
        self.said, self.points = [], []

    def warning(self, text, items=None):
        self.said.append(text)
        self.points += items or []

    def info(self, text, **kw):
        pass


def frames(n: int) -> tuple[list[dict], dict]:
    out = [{"path": f"/n/Light_{i:03d}.fits", "ok": True, "shape": (400, 400)} for i in range(n)]
    return out, {m["path"]: m for m in out}


def test_too_few_that_line_up(monkeypatch, tmp_path):
    ok, meas = frames(12)
    left = {}

    def register(left_out, *a):
        left_out.update({m["path"]: "not aligned: only 2 stars matched" for m in ok[1:]})
        return [ok[0]]
    monkeypatch.setattr(stack, "_measure_group", lambda *a: (left, meas, ok, {}))
    monkeypatch.setattr(stack, "_dark_report", lambda *a: None)
    monkeypatch.setattr(stack, "_reference_frame", lambda ok, ss: (ok[0], ""))
    monkeypatch.setattr(stack, "_report_reference", lambda *a: None)
    monkeypatch.setattr(stack, "_stack_plan", lambda *a: (1.0, (400, 400), 1, 1))
    monkeypatch.setattr(stack, "_register_group", register)
    rep = Rep()
    s = {"stack": {"min_frames": 5}, "general": {}, "inventory": {"star_sigma": 5}}
    r = stack.stack_group("300mm", [{"path": m["path"]} for m in ok], tmp_path, tmp_path, s, rep)
    assert r["status"] == "nothing" and r["reason"] == ("only 1 of 12 frames lined up on the same stars, and a stack needs 5 "
                                                        "(stack.min_frames)")
    assert rep.said == ["300mm: 11 of 12 frames left out of the stack, 11 of them for: not aligned: only 2 stars matched"]
    assert len(rep.points) == 11


def test_too_few_that_can_be_read(monkeypatch, tmp_path):
    ok, meas = frames(6)
    left = {m["path"]: "the file ends early" for m in ok[4:]}
    monkeypatch.setattr(stack, "_measure_group", lambda *a: (left, meas, ok[:4], {}))
    s = {"stack": {"min_frames": 5}, "general": {}, "inventory": {"star_sigma": 5}}
    rep = Rep()
    r = stack.stack_group("300mm", [{"path": m["path"]} for m in ok], tmp_path, tmp_path, s, rep)
    assert r["reason"].startswith("only 4 of 6 frames could be read and measured") and "2 of 6 frames left out" in rep.said[0]
