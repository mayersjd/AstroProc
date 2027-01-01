"""The live command behind a view that changes a finished picture's look (`adjust`, protocol "adjust/1").

A tool that keeps adjust.npz with its pictures (astrocore.keep) serves it with a Server: it says which edits there are,
with their ranges and values, and draws a look with other values, at half the picture's size or less. Nothing is written
to the library; save_preset writes the presets file. An edit is a finish setting, so a new finish with the same settings gives the picture that was chosen.

Requests (astrocore.live):
  open   folder                  a run's folder of finished pictures: "looks" ("name", "title", "made" by the run), "size"
                                 (the full picture's), "scale" (0.5), "object", "settings" (the run's own for the finish),
                                 and "groups", each with its "edits" (one that is "slow" takes more than a moment; an
                                 "unseen" one changes a new finish and not the drawing)
  draw   look, set, width,       the look with the settings in set ({"finish.saturation": 1.5}) on top of the run's, at
         format, draft           the smallest size that is at least width pixels wide (none: half size): "image" (a
                                 PNG, or with format "bmp" a BMP, which is larger and quicker), "width", "height", "scale",
                                 "seconds". draft: true while a slider moves, for a picture that may be a little off when
                                 that is quicker (a redraw's draft(look, finish settings, what
                                 drew the last one that wasn't a draft), where it has one)
  presets                        "presets": the tool's finish presets (astrocore.presets), each with its "name", whether it
                                 is "builtin", the edits that it sets on this picture ("set"), and the settings of
                                 it that aren't edits ("unseen")
  save_preset  name, set,        the look with these settings as a preset, under this name: what in it differs from the
               replace           tool's defaults. "exists" when there is one of that name and replace isn't true
"""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from . import keep, live, presets
from .looks import LINE_LOOKS

PROTOCOL = "adjust/1"
PACKED = {"png": [16, 1], "bmp": []}            # a drawing's format -> cv2's options (16: IMWRITE_PNG_COMPRESSION)


def group(name: str, title: str, *edits: tuple, text: str = "", looks: tuple[str, ...] = (),
          recipe: bool = False, unseen: bool = False) -> dict:
    """Edits that belong together: (setting, label, what it does), and for a setting with choices, what each is called
    ({"white": "White"}). looks: the only looks that they change (none: all). recipe: a way of working from a processing
    guide, which `text` explains. unseen: the half-size drawing doesn't show them, and a new finish does."""
    return {"name": name, "title": title, "text": text, "looks": list(looks), "recipe": recipe,
            "edits": [{"key": k, "label": label, "help": text_, **({"words": more[0]} if more else {}),
                       **({"unseen": True} if unseen else {})}
                      for k, label, text_, *more in edits]}


# Noise reduction works on the full picture's noise, and half size averages most of that away: over a drawn nebula, light and
# strong differ by 0.15 of 255 levels there. What a smaller copy's own noise reduction gives is further from the truth than that.
NOISE = group("noise", "Noise",
              ("finish.denoise", "Smoothing", "How far the grain is smoothed: 0 leaves it as it is, 1 is the usual"),
              ("finish.colour_denoise", "Colour smoothing", "How far coloured grain and blotches are smoothed"),
              text="The preview is too small to show noise, so it doesn't change with these. The picture that you save does.", unseen=True)


class Adjustable:
    """What a tool tells the server about its finish."""

    def __init__(self, looks: dict[str, str], groups: list[dict], settings: list[dict], redraw: Callable,
                 resolve: Callable[[dict], dict] = dict, defaults: dict | None = None,
                 slow: Callable[[dict], set[str]] = lambda fs: set(),
                 fits: Callable[[keep.Kept], tuple[dict, list[dict]]] | None = None,
                 presets_of: tuple[str, dict] | None = None):
        """looks: each look's name and its title. settings: the tool's describe_settings(). redraw(kept): an object whose draw(look, finish settings) gives the
        picture, or (picture, values). resolve: the finish settings with their presets filled in. defaults: the finish
        settings of today, for what an older run didn't have yet. slow(finish settings): the edits whose change takes
        more than a moment, for which a view waits until it is told to go on. fits(kept): the looks and
        the groups that a picture has, when that depends on the picture. presets_of: the tool's name and its CHOICES, when it has
        finish presets."""
        self.presets_of = presets_of
        self.fits = fits or (lambda kept: (self.looks, self.groups))
        self.slow = slow
        self.looks, self.groups, self.redraw, self.resolve = looks, groups, redraw, resolve
        self.settings = {d["key"]: d for d in settings}
        self.defaults = defaults or {}

    def described(self, fs: dict, groups: list[dict] | None = None) -> list[dict]:
        """The groups (all of them, or these), each edit with its setting's type, range, choices and needs, and its value in fs."""
        slow = self.slow(fs)
        out = []
        for g in self.groups if groups is None else groups:
            edits = []
            for e in g["edits"]:
                d, now = self.settings[e["key"]], fs[e["key"].partition(".")[2]]
                if d.get("names"):                      # a choice or a number: here always the number
                    d = {**{k: v for k, v in d.items() if k != "choices"}, "type": "float"}
                    now = d["names"].get(now, now)
                # (which looks a setting is for doesn't count here: the look that is shown is drawn)
                needs = [n for n in d.get("depends_on", []) if n.get("key") != "finish.looks"]
                edits.append({**{k: d[k] for k in ("type", "choices", "min", "max", "step", "unit") if k in d},
                              **({"depends_on": needs} if needs else {}), **({"slow": True} if e["key"] in slow else {}), **e, "value": now})
            out.append({**g, "edits": edits})
        return out


class Server(live.Server):
    PROTOCOL = PROTOCOL

    def __init__(self, tool: Adjustable, version: str, out=None):
        super().__init__(version, out, "astroproc-adjust-")
        self.tool = tool
        self.kept: keep.Kept | None = None
        self.looks, self.groups = tool.looks, tool.groups       # those of the picture that is open
        self.rest = None                                # what drew the last picture that isn't a draft
        self.sizes: dict[int, object] = {}              # how many times smaller than half size -> what draws it

    def finish_settings(self, changes: dict | None = None) -> dict:
        """The run's finish settings with changes ({"finish.saturation": 1.5}) on top, presets filled in."""
        unknown = sorted(set(changes or {}) - {e["key"] for g in self.groups for e in g["edits"]})
        if unknown:
            raise ValueError(f"not an edit: {', '.join(unknown)}")
        # (resolved before the changes too: a setting left to follow another is then at the value that open gave for it,
        # and stays there when the other one is changed)
        own = self.tool.resolve({**self.tool.defaults, **self.kept.meta["finish"]})
        return self.tool.resolve({**own, **{k.partition(".")[2]: v for k, v in (changes or {}).items()}})

    def op_open(self, req, rep) -> dict:
        path = Path(req["folder"]) / keep.FILE
        self.kept, self.sizes, self.rest = None, {}, None
        if not path.is_file():
            return {"_error": f"{keep.FILE} isn't there. Pictures finished before AstroProc 2.0, or with finish.adjustable "
                              "off, need a new finish first"}
        self.kept = keep.Kept(path)
        self.looks, self.groups = self.tool.fits(self.kept)
        self.sizes = {1: self.tool.redraw(self.kept)}
        fs = self.finish_settings()
        looks = [{"name": k, "title": title, "made": k in fs["looks"] or k in LINE_LOOKS}
                 for k, title in self.looks.items()]
        return {"looks": sorted(looks, key=lambda d: not d["made"]), "size": self.kept.size, "scale": self.kept.px,
                "object": self.kept.meta.get("object", ""), "groups": self.tool.described(fs, self.groups),
                "settings": {f"finish.{k}": v for k, v in fs.items()}, "presets": self.tool.presets_of is not None}

    def _edits(self) -> list[str]:
        """The finish settings (without their section) that the open picture's edits change."""
        return [e["key"].partition(".")[2] for g in self.groups for e in g["edits"]]

    def op_presets(self, req, rep) -> dict:
        if self.kept is None or self.tool.presets_of is None:
            return {"_error": "no presets here"}
        now, edits = self.finish_settings(), self._edits()
        items = []
        for p in presets.every(*self.tool.presets_of).values():
            mine = p["finish"]                  # on top of the run's, where a setting that follows another is at its value
            own = dict(now)
            says = set(mine)
            for name, table in presets.stands_for().items():
                if name in mine:                                # over the numbers that the run had in place of the name
                    numbers = {k for t in table.values() for k in t}
                    own.update(dict.fromkeys(numbers))
                    says |= numbers
            fs = self.tool.resolve({**own, **mine})
            items.append({"name": p["name"], "builtin": bool(p.get("builtin")),
                          "set": {f"finish.{k}": fs[k] for k in edits if k in says or fs[k] != now[k]},
                          "unseen": [f"finish.{k}" for k in mine if k not in edits and k not in presets.stands_for()]})
        return {"presets": items}

    def op_save_preset(self, req, rep) -> dict:
        if self.kept is None or self.tool.presets_of is None:
            return {"_error": "no presets here"}
        tool, choices = self.tool.presets_of
        name = str(req.get("name") or "")
        fs, usual = self.finish_settings(req.get("set")), self.tool.resolve(self.tool.defaults)
        look = {k: fs[k] for k in self._edits() if fs[k] != usual.get(k)}
        if not look:
            return {"_error": "this look has nothing but the tool's usual settings, so there is nothing to keep"}
        taken = name.strip().lower() in {p["name"].lower() for p in presets.saved(tool)}
        if taken and not req.get("replace"):
            return {"exists": True}
        try:
            p = presets.save(tool, name, look, self.tool.defaults, choices, replace=True)
        except ValueError as e:
            return {"_error": str(e)}
        return {"saved": p["name"], "set": {f"finish.{k}": v for k, v in look.items()}}

    def _at(self, width) -> tuple[int, object]:
        """How many times smaller than half size to draw for a view that is `width` wide, and what draws it."""
        f = 1
        while width and self.kept.valid.shape[1] // (2 * f) >= int(width):
            f *= 2
        if f not in self.sizes:
            others = [k for k in self.sizes if k != 1]          # (the last two: a view and its drafts while a slider moves)
            self.sizes = {1: self.sizes[1], **{k: self.sizes[k] for k in others[-1:]}, f: self.tool.redraw(self.kept.smaller(f))}
        return f, self.sizes[f]

    def op_draw(self, req, rep) -> dict:
        import cv2
        import numpy as np
        if self.kept is None:
            return {"_error": "open a picture first"}
        look = req.get("look")
        if look not in self.looks:
            return {"_error": f"no look '{look}': {', '.join(self.looks)}"}
        kind = req.get("format") or "png"
        if kind not in PACKED:
            return {"_error": f"no format '{kind}': {', '.join(PACKED)}"}
        start = time.perf_counter()
        fs = self.finish_settings(req.get("set"))
        f, redraw = self._at(req.get("width"))
        if req.get("draft") and hasattr(redraw, "draft"):
            y = redraw.draft(look, fs, self.rest)
        else:
            y, self.rest = redraw.draw(look, fs), redraw
        y = y[0] if isinstance(y, tuple) else y
        path = self.folder(req.get("id")) / f"{look}.{kind}"
        ok, data = cv2.imencode(f".{kind}", (np.clip(y[..., ::-1], 0, 1) * 255 + 0.5).astype(np.uint8), PACKED[kind])
        if not ok:
            return {"_error": "the picture couldn't be written"}
        path.write_bytes(data.tobytes())                # (cv2.imwrite can't open every folder name on Windows)
        return {"image": str(path), "width": y.shape[1], "height": y.shape[0], "scale": self.kept.px / f, "look": look,
                "seconds": round(time.perf_counter() - start, 3)}
