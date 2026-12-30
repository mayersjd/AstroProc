"""Guide me, without Qt (#1543): the questions that the Run tab asks before a tool's first run, what each answer sets in the form, and the
summary in words.

The answers fill in the Run form and are kept in the tool's saved state beside the form's (`guide`), so a run is still described in one place.
A run that you want to finish yourself carries that wish (`Job.ending`): when it's done, AstroProc opens the Finish tab or the run's linear
pictures.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .adjusting import can_adjust
from .jobs import STATUS_DONE, Job

HERE, ELSEWHERE, AUTO = "here", "elsewhere", "auto"
NO_FINISH = "--no-finish"
NOT_PHOTOS = ("planning",)              # tools that process no photos: they have no guide

# (the answer, its words, what comes of it)
FINISHES = ((HERE, "I'll finish it in AstroProc", "It stacks your photos, then opens the picture in the Finish tab, with sliders for its look."),
            (ELSEWHERE, "I'll finish it in another program", "It stacks your photos, then shows you the linear file for Siril, PixInsight, GIMP "
                                                             "or the like."),
            (AUTO, "Do it for me", "You get a finished picture. You can still change it later."))

DOES = {"deep-space": "sort and grade {what}, stack them", "comet": "sort and grade {what}, line them up on the comet and on the stars, stack them",
        "planetary": "stack the sharpest frames of {what}", "solar": "stack the sharpest frames of {what}",
        "lunar": "stack the sharpest frames of {what}", "eclipse": "sort {what}, line them up and merge the exposures"}
PAUSES = {"inventory": "once the photos are sorted and graded", "scan": "once the captures are listed", "stack": "once each night is stacked",
          "locate": "once the comet is found in the photos"}


@dataclass
class Answers:
    finish: str = ""                    # HERE, ELSEWHERE, AUTO, "" while none is chosen
    check: bool = False                 # pause to check the frames

    def kept(self) -> dict:
        return {"finish": self.finish, "check": self.check}


def has_guide(tool) -> bool:
    """A tool that processes photos in one run."""
    return bool(tool is not None and tool.ok and "run" in tool.commands and (tool.info or {}).get("category") not in NOT_PHOTOS)


def offered(tool) -> list[str]:
    """The finishes that this tool can give, in the order asked."""
    can = {HERE: can_adjust(tool), ELSEWHERE: bool((tool.info or {}).get("linear_files")), AUTO: True}
    return [f for f, _words, _what in FINISHES if can[f]]


def can_check(tool) -> bool:
    return tool.supports("run", "--review") and bool(tool.review_points)


def of_state(d) -> Answers:
    """Answers kept earlier, as far as they can be read."""
    d = d if isinstance(d, dict) else {}
    finish = d.get("finish")
    return Answers(finish if finish in (HERE, ELSEWHERE, AUTO) else "", d.get("check") is True)


def start(tool, own, last) -> Answers:
    """What the questions open with: this tool's own answers, else the last tool's as far as this one offers them."""
    a = of_state(own if isinstance(own, dict) and own.get("finish") else last)
    return Answers(a.finish if a.finish in offered(tool) else "", a.check and can_check(tool))


def due(tool, state: dict, jobs: list[Job]) -> bool:
    """Show the questions by themselves: at the tool's first run, until they were answered or left."""
    return has_guide(tool) and not state.get("guide") and not any(j.tool == tool.name and j.command == "run" and j.started for j in jobs)


def sets(tool, a: Answers) -> dict:
    """What the answers set in the Run form: a whole run from the first stage, with its review and no-finish switches."""
    return {"start": tool.stages[0] if tool.stages else "", "review": a.check and can_check(tool),
            "no_finish": a.finish == ELSEWHERE and tool.supports("run", NO_FINISH)}


def ending(finish: str, tool, job: Job) -> str:
    """How a run described by the form ends: HERE or ELSEWHERE, "" for a run that isn't the guide's. A run without the finish leaves
    nothing for the Finish tab."""
    whole = job.command == "run" and tool is not None
    if not whole or finish not in (HERE, ELSEWHERE) or finish not in offered(tool):
        return ""
    return ELSEWHERE if job.options.get(NO_FINISH) else finish


def _listed(words: list[str], more: str = "") -> str:
    if more:
        return ", ".join(words) + f" and {more}"
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + f" and {words[-1]}"


def tops(items: list[dict]) -> list[dict]:
    """The list command's items that stand under no other, without what a run leaves out by itself."""
    known = {i["id"] for i in items}
    return [i for i in items if i.get("parent") not in known and not i.get("unticked")]


def found(items: list[dict], show: int = 3) -> str:
    """What the tool finds in the folder, in a line: "M42: 3 nights, 214 frames"."""
    each = [i.get("label") or i["id"] for i in tops(items)]
    if not each:
        return ""
    detail = [f"{name}: {i['detail']}" if i.get("detail") else name for name, i in zip(each, tops(items), strict=True)]
    if len(detail) <= show:
        return "; ".join(detail)
    return "; ".join(detail[:show]) + f"; and {len(detail) - show} more"


def pauses(tool, no_finish: bool = False) -> list[str]:
    """When a run that is checked pauses, in words."""
    stages = [s for s in tool.stages if not (no_finish and s == "finish")]
    return [PAUSES.get(p, f"after the {p} stage") for p in tool.review_points if p in stages[:-1]]


def summary(tool, a: Answers, items: list[dict] | None) -> list[str]:
    """What the run will do, in sentences."""
    names = [i.get("label") or i["id"] for i in tops(items or [])]
    what = f"your photos of {_listed(names[:3], f'{len(names) - 3} more' if len(names) > 3 else '')}" if names else "your photos"
    info = tool.info or {}
    does = DOES.get(info.get("category"), "process {what}").format(what=what)
    then = {HERE: "finish the picture, and open it in the Finish tab for you to change",
            ELSEWHERE: "show you the linear file to finish yourself" if tool.supports("run", NO_FINISH) else
            "show you the linear file to finish yourself, beside its own finished picture"}.get(a.finish, "finish the picture")
    said = [f"AstroProc will {does} and {then}." if a.finish != HERE else f"AstroProc will {does}, {then}."]
    if a.check and can_check(tool):
        said.append(f"It pauses for you to check, {_listed(pauses(tool, sets(tool, a)['no_finish']))}.")
    else:
        said.append("It decides by itself which frames to leave out.")
    if (info.get("gear") or {}).get("checks"):
        said.append("It also pauses when a gear setup doesn't fit the photos, because the scale would be wrong.")
    return said


def chosen(a: Answers) -> str:
    """The line above the form: "You finish it in AstroProc · frames checked first"."""
    head = {HERE: "You finish it in AstroProc", ELSEWHERE: "You finish it in another program", AUTO: "AstroProc finishes it"}.get(a.finish, "")
    return f"{head} · {'frames checked first' if a.check else 'frames not checked'}" if head else ""


READY = "Ready to finish"


def ready(job: Job) -> bool:
    """A run that ended for you to finish its picture."""
    return job.status == STATUS_DONE and job.ending in (HERE, ELSEWHERE)


def waits(job: Job) -> bool:
    """... and whose picture hasn't been opened yet."""
    return ready(job) and not job.ending_shown


def to_finish(job: Job) -> list[Path]:
    """The run folders whose pictures you finish: each target's combined one, or every one where the tool combines nothing."""
    outs = {name: Path(out) for name, out in job.sessions.items() if out and Path(out).is_dir()}
    together = [p for name, p in outs.items() if name.endswith("combined")]
    return list(dict.fromkeys(together or outs.values()))
