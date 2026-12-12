"""For the tools' end-to-end tests: a run never changes the files it reads.

Every tool promises not to modify, move or delete its input files and to write only into its output
folder (_processed by default). snapshot() records each file of a library (size, modification time,
SHA-256) before a run, leaving out the output folders; changes() lists what differs afterwards: an
input changed or removed, or a new file outside the output folders.

    before = untouched.snapshot(lib)
    ... run the tool ...
    assert not untouched.changes(before, lib), untouched.changes(before, lib)
"""
from __future__ import annotations

import hashlib
from pathlib import Path

OUTPUT_FOLDERS = ("_processed",)


def _files(root: Path, skip: tuple[str, ...]):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] in skip:
            continue
        if p.is_file():
            yield rel.as_posix(), p


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot(root, skip: tuple[str, ...] = OUTPUT_FOLDERS) -> dict[str, tuple[int, int, str]]:
    """{path relative to root: (size, modification time in ns, SHA-256)} of every file under root,
    outside the top-level folders named in skip."""
    out = {}
    for rel, p in _files(Path(root), skip):
        st = p.stat()
        out[rel] = (st.st_size, st.st_mtime_ns, _sha256(p))
    return out


def changes(before: dict, root, skip: tuple[str, ...] = OUTPUT_FOLDERS) -> list[str]:
    """What differs from the snapshot `before`: "changed: <path>" (its size, time or contents),
    "removed: <path>" and "new: <path>" (a file written outside the output folders). [] when
    nothing did."""
    now = snapshot(root, skip)
    out = [f"changed: {k}" for k in sorted(before) if k in now and now[k] != before[k]]
    out += [f"removed: {k}" for k in sorted(before) if k not in now]
    out += [f"new: {k}" for k in sorted(now) if k not in before]
    return out
