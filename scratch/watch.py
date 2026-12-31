"""Throwaway (#1590): the update checks in a loop; when one stalls, every process and its stack."""
import subprocess, sys, time, os
from pathlib import Path
A = Path("_tools/astrogui").resolve()
end = time.time() + 60 * float(sys.argv[1]); hung = 0; n = 0
mode = sys.argv[2]                       # file: the output in a file; pipe: as run_all_tests.py has it
def procs():
    ps = "Get-CimInstance Win32_Process | Where-Object {$_.Name -match 'py|git|cmd|conhost|Astro|WerFault'} | ForEach-Object { \"$($_.ProcessId) <- $($_.ParentProcessId) $($_.Name) $($_.CreationDate.ToString('HH:mm:ss')) $($_.CommandLine)\" }"
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
while time.time() < end and hung < 4:
    n += 1
    for c in ("updating_check.py", "releaseupdate_check.py", "updatedialog_check.py"):
        t = time.time(); log = Path(f"out_{c}.txt")
        fh = open(log, "wb")
        p = subprocess.Popen([sys.executable, "-u", f"tests/{c}"], cwd=A, stdout=subprocess.PIPE if mode == "pipe" else fh, stderr=subprocess.STDOUT)
        import threading
        if mode == "pipe":
            th = threading.Thread(target=lambda: fh.write(p.stdout.read()), daemon=True); th.start()
        done = False
        while time.time() - t < 60:
            if p.poll() is not None and (mode == "file" or not th.is_alive()): done = True; break
            time.sleep(0.2)
        if done:
            if p.returncode: print(n, c, "EXIT", p.returncode, log.read_text(errors="replace")[-600:], flush=True)
            fh.close(); continue
        hung += 1
        print(f"\n##### round {n}: {c} STALLED. ended: {p.poll()}\n{procs()}", flush=True)
        if p.poll() is None:
            r = subprocess.run([sys.executable, "-m", "py_spy", "dump", "--native", "--pid", str(p.pid)], capture_output=True, text=True)
            print(r.stdout[-5000:], r.stderr[-500:], flush=True)
        if mode == "file": fh.flush(); print("--- its output's end\n" + log.read_text(errors="replace")[-1200:], flush=True)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/FI", f"PID ne {os.getpid()}", "/FI", "PID gt 0", "/IM", "nothing.exe"], capture_output=True)
    print("round", n, "ok" if not hung else f"({hung} stalled so far)", flush=True)
