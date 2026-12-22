"""Read a tool's command-line options from its argparse `--help` text.

This is how the GUI learns tool-specific options (--target, --night, --site,
--planet ...) without knowing the tools: a new option added to a tool shows up
in the GUI the next time it starts.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

# Options the GUI sets itself (they get their own controls); never shown as tool options.
MANAGED = {"-h", "--help", "--version", "--root", "--config", "--json", "--review", "--from",
           "--overwrite", "--workers", "--set", "--gear-setup", "--gear-confirmed", "--site-name"}
DIR_METAVARS = {"ROOT", "DIR", "TARGET", "SESSION", "OUT", "OUTPUT_DIR", "FOLDER"}
FILE_METAVARS = {"FILE", "CONFIG", "IMAGE", "PATH"}
TEXT_METAVARS = {"NAME"}          # e.g. astroplan's --target NAME: a target's name, not a folder


# command-line shorthand in a flag, spelt out in its label
LABEL_WORDS = {"dir": "folder", "out": "output", "id": "ID", "utc": "UTC", "jpl": "JPL", "fwhm": "FWHM",
               "csv": "CSV", "json": "JSON", "tz": "time zone", "lat": "latitude", "lon": "longitude",
               "alt": "altitude", "min": "minimum", "max": "maximum", "num": "number", "iso": "ISO", "nd": "ND",
               "snr": "SNR", "hdr": "HDR", "ra": "RA", "dec": "Dec", "fits": "FITS", "exif": "EXIF"}


@dataclass
class OptionSpec:
    flag: str                         # the long flag, e.g. "--target"
    flags: list[str] = field(default_factory=list)
    metavar: str | None = None        # None: a switch (store_true)
    choices: list[str] | None = None
    help: str = ""
    required: bool = False
    repeatable: bool = False
    kind: str = "text"                # switch | choice | dir | file | text
    positional: bool = False          # a value with no flag (`file FILE [FILE ...]`): flag and flags hold its
    #                                   metavar, and the job passes it after the options (#159)

    @property
    def label(self) -> str:
        """The field's label in the window: the flag's words in sentence case, with the command line's
        shorthand spelt out ("--output-dir" -> "Output folder", "--skip-done" -> "Skip done")."""
        if self.positional:                # FILE -> "File", or "Files" when it takes several; STACK -> "Stack"
            text = self.flag.replace("_", " ").lower() + ("s" if self.repeatable and not self.flag.endswith("S") else "")
            return text[:1].upper() + text[1:]
        if self.flag == "--out":           # its own folder (or file) for the result: "Output" sat beside "Output folder"
            return "Result file" if self.kind == "file" else "Results folder"
        words = [LABEL_WORDS.get(w, w) for w in self.flag.lstrip("-").split("-") if w]
        text = " ".join(words).replace("f ratio", "f-ratio").replace("f number", "f-number") or self.flag
        return text[:1].upper() + text[1:]

    @property
    def hint(self) -> str:
        """The field's placeholder: a format the value must follow (YYYY-MM-DD, SECTION.KEY=VALUE) as it is,
        else what the option is for, from its help (a bare DIR, NAME or N says nothing)."""
        mv = self.metavar or ""
        # a format (YYYY-MM-DD, SECTION.KEY=VALUE, HH:MM) is shown as it is; a bare name in capitals (ID, LIMIT,
        # MIN_ALT) says nothing, so the help is used instead
        if mv and not mv.replace("_", "").isalpha():
            return mv
        # its first clause: up to "; ", " (" or the end of a sentence (not the full stop of "e.g." or "i.e.")
        first = re.split(r";|\s\(|(?<!e\.g)(?<!i\.e)\.\s", self.help or "", maxsplit=1)[0].strip().rstrip(".:,")
        if len(first) > 70:
            first = first[:68].rsplit(" ", 1)[0] + "…"
        return (first[:1].upper() + first[1:]) if first else ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "OptionSpec":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


_HEADER = re.compile(r"^\S.*:\s*$")
_OPT_LINE = re.compile(r"^ {1,4}(-\S.*)$")


def _usage_block(text: str) -> str:
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.lower().startswith("usage:"):
            out.append(ln[6:])
            for nxt in lines[i + 1:]:
                if not nxt.strip():
                    break
                out.append(nxt)
            break
    return " ".join(out)


def _required_flags(usage: str) -> set[str]:
    prev = None
    s = usage
    while prev != s:
        prev = s
        s = re.sub(r"\[[^\[\]]*\]", " ", s)
    return set(re.findall(r"(?<!\S)(--?[A-Za-z][\w-]*)", s))


def _parse_invocation(inv: str):
    flags, metavar, choices = [], None, None
    for variant in inv.split(", "):
        parts = variant.strip().split(" ", 1)
        if not parts or not parts[0].startswith("-"):
            continue
        flags.append(parts[0])
        if len(parts) > 1:
            mv = parts[1].strip()
            m = re.fullmatch(r"\{([^{}]*)\}", mv)
            if m:
                choices = [c for c in m.group(1).split(",") if c]
            metavar = mv
    return flags, metavar, choices


# a positional's help that names a file: `fit STACK RESULT` takes two images, whatever their metavars say
_FILE_WORDS = re.compile(r"\b(files?|images?|stacks?|pictures?|TIF|PNG|SER|AVI|MP4|MOV|FITS|JSON)\b", re.IGNORECASE)


def _positional(inv: str, help_text: str, usage: str) -> OptionSpec | None:
    """A positional argument (`FILE`, `STACK`): a file field when its metavar or help says it is a file. Several
    when the usage repeats it (`FILE [FILE ...]`); required unless the usage puts it in brackets."""
    mv = inv.strip()
    if not re.fullmatch(r"[A-Za-z][\w-]*", mv):
        return None
    bare = usage
    prev = None
    while prev != bare:
        prev = bare
        bare = re.sub(r"\[[^\[\]]*\]", " ", bare)
    kind = "file" if mv.upper() in FILE_METAVARS or _FILE_WORDS.search(help_text) else "text"
    return OptionSpec(flag=mv, flags=[mv], metavar=mv, help=help_text, positional=True, kind=kind,
                      required=re.search(rf"(?<![\w-]){re.escape(mv)}(?![\w-])", bare) is not None,
                      repeatable=re.search(rf"{re.escape(mv)}\s+\[{re.escape(mv)}\s+\.\.\.\]", usage) is not None)


def _option_kind(long: str, metavar, choices) -> str:
    """What an option's field is: a choice, a switch, a folder, a file or text."""
    mv = (metavar or "").upper()
    if choices:
        return "choice"
    if metavar is None:
        return "switch"
    if mv in DIR_METAVARS or (long in ("--target", "--session", "--root", "--out") and mv not in TEXT_METAVARS):
        return "dir"
    if mv in FILE_METAVARS:
        return "file"
    return "text"


def _close(cur: dict | None, usage: str, required: set, specs: list, positionals: list) -> None:
    """The finished entry `cur` as a spec, added to `specs` (an option) or `positionals`."""
    if cur is None:
        return
    help_text = " ".join(cur["help"]).strip()
    if cur.get("positional"):
        spec = _positional(cur["inv"], help_text, usage)
        if spec is not None:
            positionals.append(spec)
        return
    flags, metavar, choices = _parse_invocation(cur["inv"])
    if flags:
        long = next((f for f in flags if f.startswith("--")), flags[0])
        specs.append(OptionSpec(
            flag=long, flags=flags, metavar=metavar, choices=choices, help=help_text,
            required=any(f in required for f in flags),
            repeatable="repeatable" in help_text.lower(), kind=_option_kind(long, metavar, choices)))


def _start(line: str, section: str) -> dict | None:
    """The entry a line of the section starts (a positional argument or an option), or None when it
    goes on the one before."""
    if "positional" in section:
        m = re.match(r"^ {1,4}([A-Za-z]\S*)(?:\s{2,}(.*))?$", line)
        if m:
            return {"inv": m.group(1), "help": [m.group(2)] if m.group(2) else [], "positional": True}
        return None
    m = _OPT_LINE.match(line)
    if m:
        bits = re.split(r"\s{2,}", m.group(1), maxsplit=1)
        return {"inv": bits[0], "help": [bits[1]] if len(bits) > 1 else []}
    return None


def parse_help(text: str) -> list[OptionSpec]:
    """All the arguments in an argparse help text, in order: the options, then the positional arguments."""
    usage = _usage_block(text)
    required = _required_flags(usage)
    specs: list[OptionSpec] = []
    positionals: list[OptionSpec] = []
    section = ""
    cur: dict | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if _HEADER.match(line) and not line.lower().startswith("usage:"):
            _close(cur, usage, required, specs, positionals)
            cur, section = None, line.lower()
            continue
        if section == "":
            continue
        new = _start(line, section)
        if new is not None:
            _close(cur, usage, required, specs, positionals)
            cur = new
        elif cur is not None:
            cur["help"].append(line.strip())
    _close(cur, usage, required, specs, positionals)
    return specs + positionals


def subcommands(text: str) -> list[str]:
    """Subcommands listed in a top-level help text: '{scan,process,run}' in the usage."""
    m = re.search(r"\{([\w,-]+)\}", _usage_block(text))
    return m.group(1).split(",") if m else []
