"""ASTAP's star databases: which are installed, which one ASTAP takes for a field, and which one a field needs (#1303).

The names, the fields each database is for, the sizes and ASTAP's own order of choice are in data/star_databases.json,
from ASTAP's page. A field here is the picture's height in degrees, as ASTAP counts it.

Only the standard library: Check setup (doctor.py) loads this file by itself.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

DATA = Path(__file__).resolve().parent / "data" / "star_databases.json"
SUFFIXES = (".1476", ".290", ".001")
# ASTAP's own places beside the program's folder, on macOS and on Linux
MACOS, LINUX = "/usr/local/opt/astap", "/opt/astap"
USUAL = (MACOS, LINUX, "/usr/share/astap/data")
WINDOWS = r"C:\Program Files\astap"                # where its Windows installers put the program and the databases
SMALLEST_DEG = 0.3          # below this a field is a planet's, the Moon's or the Sun's, which nothing here plate solves


def table() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def folders(astap: str | Path) -> list[Path]:
    return [Path(astap).parent, *(Path(p) for p in USUAL)]


def installed(astap: str | Path, places: list[Path] | None = None) -> list[str]:
    """The names of the databases (D50, G05 ...) beside the program or in ASTAP's usual places, sorted."""
    names = set()
    for d in folders(astap) if places is None else places:
        try:
            names |= {f.name.split("_")[0].upper() for f in d.iterdir() if f.suffix.lower() in SUFFIXES and "_" in f.name}
        except OSError:
            continue
    return sorted(names)


def suits(name: str, field_deg: float, data: dict | None = None) -> bool:
    """Whether a database is for a field this high. One that isn't in the table (an old or a new name) isn't judged."""
    row = next((d for d in (data or table())["databases"] if d["name"] == name.upper()), None)
    return row is None or row["min_deg"] <= field_deg <= row["max_deg"]


def chosen(have: list[str], field_deg: float, data: dict | None = None) -> str | None:
    """The database ASTAP takes by itself for a field, from those installed; None when it has none it knows."""
    names = {n.upper() for n in have}
    for rule in (data or table())["chosen"]:
        if field_deg > rule.get("above_deg", -1) and field_deg < rule.get("below_deg", 999):
            got = next((n for n in rule["names"] if n in names), None)
            if got:
                return got
    return None


def needed(field_deg: float, data: dict | None = None) -> dict:
    """The database to get for a field: its row of the table."""
    data = data or table()
    rows = {d["name"]: d for d in data["databases"]}
    best = [n for n in data["advise"] if suits(n, field_deg, data)]
    # D80 is for every field up to 6 degrees; where a smaller one does too, that is enough
    return rows[best[-1] if best else data["advise"][0]]


def install_folder(astap: str | Path | None, system: str = sys.platform) -> str:
    """Where a database goes on this system, in words. The path is read and written as `system` does it, whichever
    system this runs on (#1589)."""
    folder = str((PureWindowsPath if system == "win32" else PurePosixPath)(astap).parent) if astap else ""
    if system == "win32":
        return f"ASTAP's folder ({folder or WINDOWS})"
    usual = MACOS if system == "darwin" else LINUX
    if not folder or folder.startswith((usual, "/usr/", "/Applications")):
        return usual
    return f"{folder}, beside ASTAP"


def how_to_get(row: dict, astap: str | Path | None, system: str = sys.platform) -> str:
    """The steps to get a database, for this system."""
    page = table()["source"]
    installer = {"win32": "its Windows installer (.exe)", "darwin": "its macOS installer (.pkg)"}.get(
        system, "its .deb package, or the .zip")
    admin = " Windows asks for an administrator's approval." if system == "win32" else ""
    return (f"Get {row['name']} (about {row['size']}) from {page}: {installer}. It goes into {install_folder(astap, system)}."
            + admin)


def why_not(astap: str | Path, field_deg: float, database: str | None = None) -> str:
    """Why a solve of a field this high may have failed for want of a database; "" when the one in use suits it.
    `database`: the one the settings name (platesolve.database)."""
    data = table()
    have = installed(astap)
    if not have:
        return "no star database was found for ASTAP: Check setup says which one to get"
    use = database.upper() if database else chosen(have, field_deg, data)
    if database and use not in have:
        return f"the star database {use} (platesolve.database) wasn't found"
    if use is None or suits(use, field_deg, data):
        return ""
    return (f"the star database may be why: ASTAP takes {use} for a field {field_deg:.1f} degrees high, which needs "
            f"{needed(field_deg, data)['name']}")


def for_gear(fields: dict[str, float], have: list[str], database: str | None = None) -> dict:
    """Which setup has which database: {"suits": {setup: name}, "lacks": {setup: row to get}, "small": [setup]}.
    `fields`: each setup's field height in degrees."""
    data = table()
    out: dict = {"suits": {}, "lacks": {}, "small": []}
    for name, deg in fields.items():
        use = database.upper() if database else chosen(have, deg, data)
        if deg < SMALLEST_DEG:
            out["small"].append(name)
        elif use and use in [h.upper() for h in have] and suits(use, deg, data):
            out["suits"][name] = use
        else:
            out["lacks"][name] = needed(deg, data)
    return out

