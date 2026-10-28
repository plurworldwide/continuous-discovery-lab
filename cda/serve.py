"""Keep the web app running, and reload it when the code changes.

  python -m cda.serve            run the supervisor (Windows starts it at login)
  python -m cda.serve --status   is it running?
  python -m cda.serve --stop     stop the supervisor and the web app

The supervisor starts `python -m cda.web` as a child process and checks the Python
files under cda/ every second. When one changes it restarts the child, but never
while an agent is running: it waits for the run to finish first. If the web app
crashes (e.g. a syntax error), it waits for the next code change before retrying.
Changes to the page (static/) and prompt files need no restart at all.

Output goes to data/logs/server.log (there is no console window).
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WATCH = ROOT / "cda"
LOGS = ROOT / "data" / "logs"
PIDFILE = ROOT / "data" / "server.pid"
STATE_URL = "http://127.0.0.1:8000/api/state"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(msg: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / "server.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} [supervisor] {msg}\n")


def app_state() -> dict | None:
    try:
        with urllib.request.urlopen(STATE_URL, timeout=2) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def agent_running() -> bool:
    s = app_state()
    return bool(s and s["job"]["running"])


def code_snapshot() -> dict:
    return {p: p.stat().st_mtime for p in WATCH.rglob("*.py")}


def start_app() -> subprocess.Popen:
    LOGS.mkdir(parents=True, exist_ok=True)
    out = open(LOGS / "server.log", "a", encoding="utf-8")
    # python.exe (not pythonw) so the app has a stdout; CREATE_NO_WINDOW hides it.
    python = Path(sys.executable).with_name("python.exe")
    child = subprocess.Popen([str(python if python.exists() else sys.executable), "-m", "cda.web"],
                             cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    log(f"web app started (pid {child.pid})")
    return child


def stop_app(child: subprocess.Popen) -> None:
    child.terminate()
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        child.kill()


def supervise() -> None:
    if app_state() is not None:
        log("the web app is already running on port 8000; not starting a second copy")
        return
    PIDFILE.write_text(str(os.getpid()), encoding="utf-8")
    log(f"supervisor started (pid {os.getpid()})")
    child, seen = start_app(), code_snapshot()
    try:
        while True:
            time.sleep(1)
            now = code_snapshot()
            changed = now != seen

            if child.poll() is not None:                 # crashed or exited
                if changed:
                    time.sleep(0.5)
                    seen = code_snapshot()
                    child = start_app()
                elif not getattr(child, "_reported", False):
                    log(f"web app exited with code {child.returncode}; waiting for a code change")
                    child._reported = True
                continue

            if changed:
                if agent_running():                      # never interrupt an agent run
                    continue
                time.sleep(0.5)                          # let multi-file saves finish
                seen = code_snapshot()
                log("code changed: restarting the web app")
                stop_app(child)
                child = start_app()
    finally:
        if child.poll() is None:
            stop_app(child)
        PIDFILE.unlink(missing_ok=True)


def supervisor_pid() -> int | None:
    try:
        pid = int(PIDFILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    alive = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
    return pid if str(pid) in alive.stdout else None


def main() -> None:
    if "--status" in sys.argv:
        pid, s = supervisor_pid(), app_state()
        print(f"supervisor: {'running (pid %d)' % pid if pid else 'not running'}")
        print(f"web app:    {'up at http://127.0.0.1:8000' if s else 'down'}")
        return
    if "--stop" in sys.argv:
        pid = supervisor_pid()
        if not pid:
            print("the supervisor is not running")
            return
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        PIDFILE.unlink(missing_ok=True)
        print("stopped")
        return
    supervise()


if __name__ == "__main__":
    main()
