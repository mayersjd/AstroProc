"""dev/pass2_rows.py (#1200) times pass 2's outlier test for each number of rows, on small frames here."""
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "pass2_rows.py"


def test_it_prints_a_time_for_each_number_of_rows():
    out = subprocess.run([sys.executable, str(SCRIPT), "--rows", "8,32", "--at-once", "2", "--size", "small",
                          "--repeat", "1"], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr
    assert "stack.PASS2_ROWS is" in out.stdout
    lines = [line.split() for line in out.stdout.splitlines() if "rows" in line and line.startswith("  ")]
    assert [x[0] for x in lines] == ["8", "32"] and all(float(x[2]) >= 0 for x in lines), out.stdout
