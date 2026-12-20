"""The command line under the log (#214): tool commands typed as on a terminal, turned into the same
`Job` the Run tab builds, and a few commands of AstroProc's own.

It understands the tools and their options only, never a general shell: the first word is a tool
(or one of AstroProc's commands), the second the tool's command (`run` when it is left out), and the
rest that command's options, checked against the tool's own `--help` (the options the Run tab
shows). Anything else is refused with the reason, before anything is queued:

    cometproc run --root "D:\\Astro" --target "C2020 F3 NEOWISE" --from stack
    deepskyproc finish --root D:\\Astro --review           (refused: --review belongs to run)

Every typed run goes through the queue: Enter adds it, Shift+Enter puts it first and starts it.
The window's own commands:

    queue              what is running and waiting
    continue           continue the last run that paused for review
    cancel             stop the run that is going
    tools              the tools and their commands
    help [TOOL [CMD]]  this help, or a tool's own --help

This module has no Qt: it parses and completes; the window does what the result says.
"""
from __future__ import annotations

import difflib
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from .discovery import Tool, split_command
from .helpparse import OptionSpec
from .jobs import Job

HELPERS = {"queue": "what is running and waiting", "continue": "continue the last run that paused for review",
           "cancel": "stop the run that is going", "tools": "the tools and their commands",
           "help": "this help; help TOOL [COMMAND] shows a tool's own help"}
# options the window sets from what is typed, onto the Job's own fields (as the Run tab's controls do)
JOB_FLAGS = {"--root", "--from", "--review", "--overwrite", "--workers", "--gear-setup", "--gear-confirmed",
             "--site-name"}
# options the window always sets itself: typing them is refused
OWN_FLAGS = {"--config": "AstroProc passes the settings from its Settings tab",
             "--json": "AstroProc always reads the tool's events",
             "-h": "type help TOOL to see a tool's help", "--help": "type help TOOL to see a tool's help",
             "--version": "the Tools list shows each tool's version"}
HISTORY_MAX = 100


@dataclass
class Result:
    """What a typed line means. kind: "job" (job is set), "helper" (helper and args are set) or
    "error" (message says why nothing happens)."""
    kind: str
    job: Job | None = None
    helper: str = ""
    args: list[str] = field(default_factory=list)
    message: str = ""


def _error(msg: str) -> Result:
    return Result("error", message=msg)


def _split(text: str) -> list[str]:
    try:
        return split_command(text)
    except ValueError as e:                   # an unclosed quote
        raise ValueError(f"the line can't be read ({e}): close the quotes") from e


def _near(word: str, names) -> str:
    m = difflib.get_close_matches(word, list(names), n=1, cutoff=0.6)
    return f" Did you mean {m[0]}?" if m else ""


def usable_tools(tools: dict[str, Tool]) -> dict[str, Tool]:
    return {n: t for n, t in tools.items() if t.ok}


def runnable_commands(tool: Tool) -> list[str]:
    """The commands a typed line may run: the pipeline (run and its stages) and the extra commands."""
    plain = {"info", "init-config", "setup", "help"}
    return [c for c in tool.commands if c not in plain]


def _spec(tool: Tool, command: str, flag: str) -> OptionSpec | None:
    return next((o for o in tool.options.get(command, []) if flag in o.flags and not o.positional), None)


def parse(text: str, tools: dict[str, Tool], default_root: str = "") -> Result:
    """A typed line as a job, one of AstroProc's own commands, or the reason it can't run. A command that needs
    a folder and has no --root takes `default_root` (the folder chosen on the Run tab), as the issue's example
    `cometproc run --target "C/2020 F3" --from stack` expects."""
    try:
        words = _split(text.strip())
    except ValueError as e:
        return _error(str(e)[:1].upper() + str(e)[1:] + ".")
    if not words:
        return _error("Type a tool and its command, or help.")
    first = words[0]
    usable = usable_tools(tools)
    if first.lower() in HELPERS:
        return Result("helper", helper=first.lower(), args=words[1:])
    if first not in tools:
        return _error(f"{first} is not a tool here. The tools: {', '.join(sorted(usable)) or 'none found'}."
                      + _near(first, list(usable) + list(HELPERS)))
    tool = tools[first]
    if not tool.ok:
        return _error(f"{first} can't run yet: {tool.error or 'it needs attention in the Tools list'}.")
    rest = words[1:]
    commands = runnable_commands(tool)
    if rest and not rest[0].startswith("-"):
        command = rest.pop(0)
        if command not in commands:
            return _error(f"{first} has no command {command}. Its commands: {', '.join(commands)}."
                          + _near(command, commands))
    else:
        command = "run"
        if command not in commands:
            return _error(f"{first} has no run command: name one of {', '.join(commands)}.")
    return _options(tool, command, rest, default_root)


class _OptionError(Exception):
    """A typed command's options can't be used; the message says why."""


def _new_job(tool: Tool, command: str) -> Job:
    job = Job(tool=tool.name, command=command)
    ex = tool.extra(command)
    if ex:
        job.title_of_command = ex.get("title") or ""
    if tool.supports(command, "--gear-setup"):
        job.gear_setup = "auto"
    if tool.supports(command, "--site-name"):
        job.site_name = "auto"
    return job


def _takes_next(words: list[str], i: int) -> bool:
    """Whether words[i] is a value and not the next option."""
    return i < len(words) and not (words[i].startswith("--") or (words[i].startswith("-") and len(words[i]) == 2
                                                                  and words[i][1].isalpha()))


def _option_value(spec: OptionSpec, inline: str, words: list[str], i: int):
    """(the option's value, the index after it)."""
    long = spec.flag
    if spec.metavar is None:
        if inline:
            raise _OptionError(f"{long} is a switch: it takes no value.")
        return True, i
    if inline:
        val = inline
    elif _takes_next(words, i):
        val = words[i]
        i += 1
    else:
        raise _OptionError(f"{long} needs a value ({spec.metavar or 'a value'}) after it.")
    if spec.choices and val not in spec.choices:
        raise _OptionError(f"{long} takes one of {', '.join(spec.choices)}, not {val}.")
    return val, i


def _set_value(inline: str, words: list[str], i: int):
    """(--set's SECTION.KEY=VALUE, the index after it)."""
    val = inline or (words[i] if i < len(words) else "")
    if not val or (not inline and val.startswith("-")):
        raise _OptionError("--set needs SECTION.KEY=VALUE after it.")
    return val, i + (0 if inline else 1)


def _unknown_option(tool: Tool, command: str, name: str, flag: str) -> str:
    known = [f for o in tool.options.get(command, []) if not o.positional for f in o.flags]
    return f"{name} has no option {flag}." + (_near(flag, known) or
                                               " Type help " + tool.name + " " + command + " for its options.")


def _parse_words(job: Job, tool: Tool, command: str, name: str, words: list[str]):
    """Set the job's options from the typed words; returns (bare values, --set arguments)."""
    extra: list[str] = []
    values: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        i += 1
        if not w.startswith("-") or w == "-":
            values.append(w)
            continue
        flag, _, inline = w.partition("=")
        if flag in OWN_FLAGS:
            raise _OptionError(f"Leave out {flag}: {OWN_FLAGS[flag]}.")
        if flag == "--set" and tool.supports(command, "--set"):
            val, i = _set_value(inline, words, i)
            extra += ["--set", val]
            continue
        spec = _spec(tool, command, flag)
        if spec is None:
            raise _OptionError(_unknown_option(tool, command, name, flag))
        val, i = _option_value(spec, inline, words, i)
        problem = _set(job, tool, command, spec.flag, val, spec)
        if problem:
            raise _OptionError(problem)
    return values, extra


def _place_values(job: Job, positionals: list[OptionSpec], values: list[str], help_cmd: str, name: str) -> str:
    """The values given without an option, put on the command's positional option; the reason
    when it has none."""
    if not values:
        return ""
    if not positionals:
        return (f"{name} takes no {'value' if len(values) == 1 else 'values'} without an option: "
                f"{' '.join(values)}. Put the option's name before it ({help_cmd}).")
    spec = positionals[0]
    job.options[spec.flag] = values if spec.repeatable or len(values) > 1 else values[0]
    return ""


def _options(tool: Tool, command: str, words: list[str], default_root: str = "") -> Result:
    name = f"{tool.name} {command}"
    job = _new_job(tool, command)
    positionals = [o for o in tool.options.get(command, []) if o.positional]
    try:
        values, extra = _parse_words(job, tool, command, name, words)
    except _OptionError as e:
        return _error(str(e))
    problem = _place_values(job, positionals, values, f"help {tool.name} {command}", name)
    if problem:
        return _error(problem)
    if extra:
        job.extra = " ".join(shlex.quote(x) if " " in x else x for x in extra)
    if not job.root and default_root and tool.supports(command, "--root"):
        job.root = default_root
    return _check(job, tool, command)


_JOB_SETTERS = {                     # the options that are job fields, with no check to make
    "--root": lambda job, val: setattr(job, "root", str(val)),
    "--review": lambda job, val: setattr(job, "review", True),
    "--overwrite": lambda job, val: setattr(job, "overwrite", True),
    "--gear-confirmed": lambda job, val: setattr(job, "gear_confirmed", True),
    "--gear-setup": lambda job, val: setattr(job, "gear_setup", str(val)),
    "--site-name": lambda job, val: setattr(job, "site_name", str(val)),
}


def _set(job: Job, tool: Tool, command: str, flag: str, val, spec: OptionSpec) -> str:
    """Put one option on the job; the reason when it can't be."""
    if flag in _JOB_SETTERS:
        _JOB_SETTERS[flag](job, val)
        return ""
    if flag == "--from":
        return _set_from(job, tool, val)
    if flag == "--workers":
        try:
            job.workers = int(val)
        except ValueError:
            return f"--workers takes a whole number, not {val}."
        return ""
    return _set_option(job, flag, val, spec)


def _set_from(job: Job, tool: Tool, val) -> str:
    """--from: the stage to start at (none for the first)."""
    if tool.stages and val not in tool.stages:
        return f"--from takes a stage: {', '.join(tool.stages)}."
    job.start_stage = None if tool.stages and val == tool.stages[0] else val
    return ""


def _set_option(job: Job, flag: str, val, spec: OptionSpec) -> str:
    """A tool's own option: added to a repeatable one's list, else set once."""
    if spec.repeatable:
        job.options.setdefault(flag, []).append(val)
    elif flag in job.options:
        return f"{flag} is given twice; it takes one value."
    else:
        job.options[flag] = val
    return ""


def _check(job: Job, tool: Tool, command: str) -> Result:
    name = f"{tool.name} {command}"
    if job.root and not Path(job.root).exists():
        return _error(f"The folder doesn't exist: {job.root}")
    if not job.root and tool.root_required(command):
        return _error(f"{name} needs the folder to process: add --root FOLDER, or choose one on the Run tab.")
    missing = [o.flag for o in tool.options.get(command, [])
               if o.required and o.flag not in JOB_FLAGS and job.options.get(o.flag) in (None, "", [])]
    if missing:
        return _error(f"{name} needs {', '.join(missing)}.")
    return Result("job", job=job)


# ============================================================================ completion
def complete(text: str, tools: dict[str, Tool]) -> tuple[str, list[str]]:
    """Completion of the last word of `text` (the line up to the cursor): (the text with the common start
    of the matches filled in, the matches). No matches: the text as it is and []."""
    ends_in_space = text.endswith(" ")
    try:
        words = shlex.split(text, posix=False)
    except ValueError:
        return text, []
    if ends_in_space or not words:
        words.append("")
    cur = words[-1]
    before = words[:-1]
    matches = [p for p in _completion_pool(before, cur, usable_tools(tools)) if p.startswith(cur)]
    if not matches:
        return text, []
    head = text[:len(text) - len(cur)] if cur else text
    filled = _common_start(matches) + (" " if len(matches) == 1 else "")
    return head + filled, matches


def _common_start(matches: list[str]) -> str:
    """The longest start all of `matches` share (at least one match)."""
    common = matches[0]
    for m in matches[1:]:
        while not m.startswith(common):
            common = common[:-1]
    return common


def _completion_pool(before: list[str], cur: str, usable: dict[str, Tool]) -> list[str]:
    """What the word being typed could be, given the words before it: a tool or helper first, a tool after
    help (then its commands), and a tool's commands, option values or options after the tool."""
    if not before:
        return sorted(usable) + sorted(HELPERS)
    if before[0].lower() == "help":
        if len(before) == 1:
            return sorted(usable)
        if len(before) == 2 and before[1] in usable:
            return runnable_commands(usable[before[1]])
        return []
    if before[0] in usable:
        return _tool_pool(usable[before[0]], before, cur)
    return []


def _tool_pool(tool: Tool, before: list[str], cur: str) -> list[str]:
    """After a tool's name: its commands, the values of the option just typed (the stages after --from), or
    the options of the command not yet given (repeatable ones always)."""
    commands = runnable_commands(tool)
    command = before[1] if len(before) > 1 and before[1] in commands else "run"
    prev = before[-1]
    spec = _spec(tool, command, prev) if prev.startswith("-") else None
    if len(before) == 1 and not cur.startswith("-"):
        return commands
    if spec is not None and spec.metavar is not None:
        if prev == "--from":
            return list(tool.stages)
        return list(spec.choices or [])
    return _open_flags(tool, command, set(before))


def _open_flags(tool: Tool, command: str, taken: set[str]) -> list[str]:
    """The command's flags the user can still give: not positional, not one AstroProc passes itself, and not
    already among `taken` unless it may repeat."""
    return [o.flag for o in tool.options.get(command, []) if not o.positional
            and o.flag not in OWN_FLAGS and (o.repeatable or o.flag not in taken)]


# ============================================================================ the window's own commands
def tools_text(tools: dict[str, Tool]) -> str:
    lines = []
    for name, t in sorted(tools.items()):
        if t.ok:
            lines.append(f"{name} {t.version}: {', '.join(runnable_commands(t))}")
        else:
            lines.append(f"{name}: can't run yet ({t.error or 'needs attention'})")
    return "\n".join(lines) or "No tools found."


def help_text(args: list[str], tools: dict[str, Tool]) -> str:
    if not args:
        return _general_help()
    tool = tools.get(args[0])
    if tool is None:
        return f"{args[0]} is not a tool here." + _near(args[0], tools)
    command = args[1] if len(args) > 1 else ""
    if command and command not in tool.commands:
        return f"{tool.name} has no command {command}. Its commands: {', '.join(runnable_commands(tool))}."
    return _command_help(tool, command)


def _general_help() -> str:
    """help with nothing after it: how the console works, and AstroProc's own commands."""
    own = "\n".join(f"  {k:<9} {v}" for k, v in HELPERS.items())
    return ("Type a tool command as on a terminal, for example\n"
            "  deepskyproc run --root D:\\Astro --from stack\n"
            "Enter adds it to the queue; Shift+Enter starts it now. Tab completes tools, commands and options; "
            "Up and Down go through what you typed before.\n\nAstroProc's own commands:\n" + own)


def _command_help(tool: Tool, command: str) -> str:
    """A tool's help for one command ("" for the tool): its own text, else its options listed."""
    text = tool.help_text.get(command) or tool.help_text.get("") or tool.help_text.get("run") or ""
    if not text:
        opts = tool.options.get(command or "run", [])
        text = "\n".join(f"  {o.flag:<18} {o.help}" for o in opts) or "No help from this tool."
    return text.strip()


class History:
    """What was typed, newest last, walked with Up and Down like a terminal's."""

    def __init__(self, items=None):
        self.items: list[str] = [str(x) for x in (items or []) if str(x).strip()][-HISTORY_MAX:]
        self.pos = len(self.items)
        self.draft = ""

    def add(self, text: str) -> None:
        text = text.strip()
        if text and (not self.items or self.items[-1] != text):
            self.items.append(text)
            del self.items[:-HISTORY_MAX]
        self.pos = len(self.items)
        self.draft = ""

    def up(self, current: str) -> str:
        if self.pos == len(self.items):
            self.draft = current
        if self.pos > 0:
            self.pos -= 1
        return self.items[self.pos] if self.items else current

    def down(self, current: str) -> str:
        if self.pos < len(self.items):
            self.pos += 1
        return self.draft if self.pos == len(self.items) else self.items[self.pos]
