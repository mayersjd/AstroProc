"""Throwaway (#1590): the check that hung, over and over, on the fixed code."""
import subprocess, sys, time
from pathlib import Path
end, n, stalled, slow = time.time() + 60 * float(sys.argv[1]), 0, 0, 0.0
while time.time() < end and stalled < 3:
    n += 1; t = time.time()
    with open("out.txt", "wb") as fh:
        p = subprocess.Popen([sys.executable, "-u", "tests/updatedialog_check.py"], cwd=Path("_tools/astrogui").resolve(), stdout=fh, stderr=subprocess.STDOUT)
        try:
            code = p.wait(90)
        except subprocess.TimeoutExpired:
            stalled += 1; subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True); print(n, "STALLED", flush=True); continue
    slow = max(slow, time.time() - t)
    if code: print(n, "exit", code, Path("out.txt").read_text(errors="replace")[-800:], flush=True)
print(f"{n} rounds, {stalled} stalled, the slowest {slow:.1f} s")
sys.exit(1 if stalled else 0)
