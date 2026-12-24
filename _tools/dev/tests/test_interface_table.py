"""The interface page's table of the tools (astro-pipeline-interface.md, *The tools*) says what each tool's `info`
says: its category, stages, review points and other commands (#1178)."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docs_audit as A  # noqa: E402

PAGE = (Path(__file__).resolve().parents[2] / "astro-pipeline-interface.md").read_text(encoding="utf-8")
ROWS = {}
for line in PAGE.split("\n## The tools\n")[1].splitlines():
    cells = [c.strip() for c in line.strip("|").split("|")]
    if len(cells) == 6 and re.fullmatch(r"[a-z]+", cells[0]):
        ROWS[cells[0]] = cells


def _names(cell: str) -> list[str]:
    return [] if cell == "none" else [c.strip(" `") for c in cell.split(",")]


def test_the_table_has_every_tool():
    tools = {p.parent.name for p in A.TOOLS_DIR.glob("*/pyproject.toml")} - {"astrocore", "astrogui"}
    assert set(ROWS) == tools


@pytest.mark.parametrize("tool", sorted(ROWS))
def test_the_table_agrees_with_info(tool):
    info = A.tool_info(tool)
    if info is None:
        pytest.skip(f"{tool} doesn't run here")
    _, category, stages, review, other, _unit = ROWS[tool]
    assert category.strip("`") == info["category"]
    assert _names(stages) == info["stages"]
    assert _names(review) == info["review_points"]
    usual = {"info", "init-config", "run", *info["stages"]}
    assert sorted(_names(other)) == sorted(c for c in info["commands"] if c not in usual)
    offered = {c["name"] for c in info.get("extra_commands", [])}
    assert offered <= set(info["commands"])
