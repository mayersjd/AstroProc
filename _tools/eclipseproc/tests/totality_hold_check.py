"""What the stepping and smooth videos show round totality (#1013): timelapse._segment and _totality_seq.

A contact photograph (diamond ring, beads) is shown only within 2 s of its own time. Totality's own photographs, whose
corona stands still, may be held longer. Checked with contact photographs on both sides, only before second contact,
minutes apart from the first totality frame, and none; and with the HDR still at hand or not.

Run from the eclipseproc folder:  python tests/totality_hold_check.py
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import timelapse as tl  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

C2 = dt.datetime(2024, 4, 8, 18, 40, 0, tzinfo=dt.timezone.utc)
CON = {"C2": C2, "C3": C2 + dt.timedelta(seconds=200)}
STEPS = [{"t": C2 + dt.timedelta(seconds=s), "tile": None} for s in (-600, -300, 500, 800)]


def photos(contact, totality) -> list[dict]:
    out = [{"key": f"c{s}", "t": C2 + dt.timedelta(seconds=s), "kind": "contact"} for s in contact]
    out += [{"key": f"t{s}", "t": C2 + dt.timedelta(seconds=s), "kind": "totality"} for s in totality]
    return sorted(out, key=lambda x: x["t"])


def main() -> int:
    ts = load_config()["timelapse"]
    inside = list(range(6, 196, 5))
    cases = {"both contacts": ([-9, -7.5, -6, -4.5, -3, -1.5, 0.5, 199, 200.5, 202], inside),
             "second contact only": ([-9, -7.5, -6, -4.5, -3, -1.5], inside),
             "the first totality photograph 15 s in": ([-4, -2.5, -1], [s for s in inside if s >= 15]),
             "contact photographs 7 s apart": ([-15, -8, -1, 201, 208], inside),
             "no contact photograph": ([], inside)}
    for name, (contact, totality) in cases.items():
        for still in ("still", None):
            for seconds in (6, 40):
                seq = photos(contact, totality)
                cfg = {**ts, "totality_seconds": seconds}
                t0, t1 = tl._segment([], CON, C2, seq, cfg)
                out = tl._totality_seq([], CON, 24, t0, t1, STEPS, still, seq, cfg)
                worst, shown, last = 0.0, set(), None
                for t, kind, p in out:
                    if kind != "real_tot":
                        continue
                    for item, w in ((p["a"], 1 - p["w"]), (p["b"], p["w"])):
                        if w > 1e-9 and item["kind"] == "contact":
                            worst = max(worst, abs((item["t"] - t).total_seconds()))
                            shown.add(item["key"])
                    assert last is None or t >= last, name
                    last = t
                label = f"{name}, {'with' if still else 'no'} HDR, {seconds} s"
                assert worst <= 2.0 + 1e-6, f"{label}: a contact photograph shown {worst:.1f} s from its time"
                if seconds == 40:
                    assert len(shown) == len(contact), f"{label}: {len(shown)} of {len(contact)} contact photographs shown"
                assert t0 >= min([CON["C2"], *(x["t"] for x in seq)]), label
        print(f"{name}: contact photographs within 2 s of their times")
    print("totality hold check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
