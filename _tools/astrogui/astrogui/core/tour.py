"""The first-run tour: its steps, when it is due, its links to the docs site, and the sample run it ends with.

No Qt here: the window draws the tour (ui/tour.py); this decides what it says and when.

- **When it is due.** AstroProc's settings keep `tour_seen`, the TOUR_VERSION of the last tour taken (or
  skipped). 0, the first start: every step. Lower than TOUR_VERSION, an update that added steps: a welcome
  that says so, the new steps (those with a higher `added`) and the last step. Equal: nothing.
- **Adding a step.** Raise TOUR_VERSION and give the new step `added=TOUR_VERSION`, so people who took the tour
  see just that step after the update. Rewording a step doesn't need a new version.
- **The docs.** Each step names a Markdown file and one of its headings; `docs_url` turns them into the
  docs site's address, the way `_tools/docs/build_site.py` names its pages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TOUR_VERSION = 3
SEEN_KEY = "tour_seen"                       # in AstroProc's settings
DOCS_SITE = "https://mayersjd.github.io/AstroProc/"

# what a step points at: None (the middle of the window), "tools" (the tool list), "progress" (the run panel),
# "run-buttons" (the Run tab's Run now and Add to queue), "guide-button" (its Guide me), "tab:<title>" (one of the main tabs, which the tour
# also switches to) or "menu:<title>" (one of the menu bar's menus)


@dataclass(frozen=True)
class Step:
    key: str
    target: str | None
    title: str
    text: str
    docs: tuple[str, str] | None = None      # (Markdown file from the top of the repository, heading or "")
    docs_label: str = ""                      # the link's words
    added: int = 1                            # the TOUR_VERSION that added it


GUIDE = "_tools/docs/USER-GUIDE.md"
WINDOW = "_tools/astrogui/README.md"

STEPS: tuple[Step, ...] = (
    Step("welcome", None, "Welcome to AstroProc",
         "AstroProc does the long work: it finds your astro photos, keeps the sharpest, corrects them for your camera and "
         "optics, and adds them together into one cleaner picture. How that picture looks is up to you: finish it here or "
         "in another program, or let AstroProc do it. This short tour shows you around the window; it takes about a minute.\n\nUse **Next** or the arrow keys. "
         "**Skip tour** (Esc) closes it, and **Take the tour** in the **Help** menu brings it back.",
         (GUIDE, ""), "The user guide"),
    Step("tools", "tools", "Pick a tool",
         "Each tool processes one kind of target: deep sky, planets, comets, eclipses, the Sun and the Moon, plus "
         "a planner. Pick one here and the tabs follow it. A tool shown in red needs attention: pick it to see "
         "why and what to do.",
         (WINDOW, "The tool list"), "The AstroProc window"),
    Step("run", "run-buttons", "Run a tool",
         "Say here what to process, then press this button: **Start** while the tab asks you a few questions, **Run now** once it "
         "shows all its options. **Add to queue** lines up several runs instead.\n\nThe tool finds its frames by itself, and your "
         "photos are never changed: everything it makes goes into a _processed folder in your photo library.",
         (GUIDE, "4. Run a tool"), "Run a tool"),
    Step("guide", "guide-button", "Guide me",
         "Not sure where to start? **Guide me** asks where your photos are, how you want to finish the picture (in AstroProc, in "
         "another program, or not at all: it can be done for you) and whether to check the frames first. Then it says what will happen, and "
         "**Start** starts it.\n\nThe questions show by themselves the first time you use a tool.",
         (GUIDE, "4. Run a tool"), "Run a tool", added=3),
    Step("settings", "tab:Settings", "Settings",
         "The selected tool's settings, each with its default. Most nights need no changes. When you do change "
         "something, save it as a profile to use again.",
         (WINDOW, "The Settings tab"), "The AstroProc window"),
    Step("queue", "tab:Queue", "Queue",
         "Runs waiting, running and finished. Start the queue and leave it: each run starts when the one before "
         "it is done. Click a run to see its log again.",
         (WINDOW, "The Queue tab"), "The AstroProc window"),
    Step("progress", "progress", "Watch a run",
         "A run shows here: its stages light up as it goes, with the log underneath. Some runs stop to let you "
         "check what they found, such as the frames they will use. Look, then press **Continue**.",
         (GUIDE, "4. Run a tool"), "Run a tool"),
    Step("results", "tab:Results", "Results",
         "Everything your runs made, by object and date: the finished pictures and each run's report. Every run "
         "gets a folder of its own, so earlier results are never overwritten.",
         (GUIDE, "6. Find and read the results"), "Find and read the results"),
    Step("by-hand", "tab:Finish", "Finish it yourself",
         "Change the look of a finished deep-sky or comet picture with sliders: its brightness, its colours, its "
         "contrast. Each change shows at once, **Undo** takes it back, and the pictures you have stay as they are.",
         (WINDOW, "The Finish tab"), "The AstroProc window", added=3),
    Step("planner", "tab:Planner", "Plan a night",
         "What to shoot and when: which targets are up tonight, how they fit your camera's frame, and the "
         "eclipses and comets to come. Pick the planner in the tool list to use this tab.",
         ("_tools/astroplan/README.md", ""), "The planner"),
    Step("gear", "tab:Gear", "Your gear",
         "Add your camera and your telescope or lens once, then put them together as setups. The tools use "
         "them to know the image scale, and check each night's frames against them.",
         (GUIDE, "3. Describe your gear and your site"), "Your gear and site"),
    Step("site", "tab:Site", "Your site",
         "Where you observe from. The tools and the planner use it for where things are in the sky and when. "
         "It is kept on this computer only.",
         (WINDOW, "The Site tab"), "The AstroProc window"),
    Step("help", "menu:Help", "Help (F1)",
         "The user guide and every tool's README, readable in AstroProc without the internet, from the **Help** "
         "menu. The same pages are on the docs website, with search. If something goes wrong, **Check setup** "
         "in the **Tools** menu finds the cause and says how to fix it.",
         (GUIDE, "7. If something goes wrong"), "If something goes wrong"),
    Step("updates", None, "New versions",
         "Once a day AstroProc asks GitHub whether a newer version is out. When one is, a line at the bottom of "
         "the window says so, with **What's new** and **Update…**, which says what it would do and asks first; "
         "**Skip this version** hides it until the next one. It is the only request to the internet that the window "
         "makes without a click: GitHub sees the address it comes from, and nothing about this computer or your photos is sent. **AstroProc settings…** in the "
         "**File** menu turns it off.",
         (WINDOW, "New versions"), "New versions", added=2),
    Step("finish", None, "Try it on sample photos",
         "**Try the sample** offers real photos to practise on, such as the Whirlpool Galaxy. It says how much each set "
         "downloads and starts nothing before you choose. Without a connection there is a synthetic sample, made on "
         "this computer. Your photo library, gear and site are not touched, and the Results tab opens when the run is "
         "done.\n\nFor your own photos, close the tour and answer the questions in the **Run** tab. **Take the tour** in the **Help** menu shows this tour again.",
         (GUIDE, "1. Try the sample photos"), "Try the sample photos"),
)

WELCOME_UPDATE = Step("welcome", None, "New in AstroProc",
                      "AstroProc has something new since you last took the tour. Here it is; **Take the tour** in "
                      "the **Help** menu shows the whole tour.\n\nUse **Next** or the arrow keys, or **Skip tour** (Esc).",
                      (GUIDE, ""), "The user guide")

# the tools the synthetic sample's run may use, best first: quick, and with a picture worth looking at
SAMPLE_TOOLS = ("deepskyproc", "planetproc", "lunarproc", "solarproc")


def seen(settings) -> int:
    """The TOUR_VERSION last taken or skipped (0: never)."""
    try:
        return max(0, int(settings.get(SEEN_KEY, 0) or 0))
    except (TypeError, ValueError):
        return 0


def due_steps(seen_version: int) -> list[Step]:
    """The steps to show by themselves at start: all of them the first time, what's new after an update that
    added steps, else none."""
    if seen_version >= TOUR_VERSION:
        return []
    if seen_version <= 0:
        return list(STEPS)
    new = [s for s in STEPS if s.added > seen_version and s.key not in ("welcome", "finish")]
    if not new:
        return []
    return [WELCOME_UPDATE, *new, STEPS[-1]]


def mark_seen(settings) -> None:
    """The tour was taken or skipped: don't show it by itself again until it has new steps."""
    settings.set(SEEN_KEY, TOUR_VERSION)
    settings.save()


def slug(heading: str) -> str:
    """A heading's anchor on the docs site ("4. Reading a run" -> "4-reading-a-run")."""
    s = re.sub(r"[^\w\s-]", "", heading.strip().lower())
    return re.sub(r"[\s]+", "-", s).strip("-")


def site_page(src: str) -> str:
    """A repository Markdown file's address on the docs site, as build_site.py names it: `_tools/` taken off,
    lower case with "-" for "_", a README its folder's index, and each page a folder ("docs/user-guide/")."""
    rel = src[len("_tools/"):] if src.startswith("_tools/") else src
    folder, _, name = rel.rpartition("/")
    stem = name[:-len(".md")].lower().replace("_", "-")
    name = "index.md" if stem == "readme" else f"{stem}.md"
    page = f"{folder}/{name}" if folder else name
    if page == "index.md":
        return ""
    if page.endswith("/index.md"):
        return page[:-len("index.md")]
    return page[:-len(".md")] + "/"


def docs_url(step: Step) -> str:
    """The docs site's page (and heading) for a step, or "" when it has none."""
    if not step.docs:
        return ""
    src, heading = step.docs
    return DOCS_SITE + site_page(src) + (f"#{slug(heading)}" if heading else "")


# ----------------------------------------------------------------------------- the synthetic sample's run (real photos: core/realsample.py)
def sample_dir(tools_dir: Path) -> Path:
    """The folder that holds the sample library and its gear and site files."""
    return Path(tools_dir) / "sample_data"


SAMPLE_LIBRARY = "synthetic-sample"    # the library's folder, in AstroProc's own (#1282)


def sample_env(tools_dir: Path) -> dict:
    """The sample run reads the sample's gear and site files, never the user's own."""
    d = sample_dir(tools_dir)
    return {"ASTRO_GEAR": str(d / "sample_gear.json"), "ASTRO_SITE": str(d / "sample_site.json")}


def sample_problem(tools_dir: Path) -> str:
    """Why the sample can't run from this tools folder, or "". The library itself is made when it is first
    needed (#336), by make_sample_data.py."""
    d = sample_dir(tools_dir)
    missing = [p.name for p in (d / MAKER, d / "sample_gear.json", d / "sample_site.json") if not p.exists()]
    if missing:
        return (f"The sample isn't in this tools folder ({', '.join(missing)} missing from {d}). A download or a "
                f"clone of AstroProc has it in _tools/sample_data.")
    return ""


MAKER = "make_sample_data.py"          # makes the sample library's frames, with fixed seeds (#336)


def sample_make_argv(tools_dir: Path, tool, dest: Path) -> list[str] | None:
    """The command that makes the frames the tool's sample run uses in `dest`, unless they are there already:
    with the tool's own Python, which has what the maker needs. None when the tool has no Python of its own."""
    py = getattr(getattr(tool, "launcher", None), "python", None)
    if not py:
        return None
    return [*py, str(sample_dir(tools_dir) / MAKER), "--out", str(dest), "--for", tool.name, "--if-missing"]


def sample_tool(tools: dict):
    """The tool the synthetic sample's run uses: the first of SAMPLE_TOOLS that is ready, else None."""
    for name in SAMPLE_TOOLS:
        t = tools.get(name)
        if t is not None and getattr(t, "ok", False):
            return t
    return None
