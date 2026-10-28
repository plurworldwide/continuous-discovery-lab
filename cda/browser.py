"""A separate Chrome window for the Analyzer.

It runs your installed Chrome with its own profile folder (data/browser-profile),
so the Analyzer never sees your everyday browsing or passwords. You log in to the
product there yourself; the profile remembers that login for the next analysis.
The Analyzer then attaches to this window through Chrome's debugging port.
"""

import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

CDP_PORT = 9222
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
PROFILE = Path("data/browser-profile")
PLAYWRIGHT_MCP = "@playwright/mcp@0.0.83"

CHROME_PATHS = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
]


def chrome_path() -> Path:
    for p in CHROME_PATHS:
        if p.exists():
            return p
    found = shutil.which("chrome") or shutil.which("google-chrome")
    if not found:
        raise RuntimeError("Google Chrome was not found")
    return Path(found)


def is_running() -> bool:
    try:
        with urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=1) as r:
            return "Browser" in json.loads(r.read())
    except OSError:
        return False


def open_window(url: str) -> None:
    """Open the product in the Analyzer's Chrome window (starting it if needed)."""
    PROFILE.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([str(chrome_path()), f"--remote-debugging-port={CDP_PORT}",
                      f"--user-data-dir={PROFILE.resolve()}", "--no-first-run",
                      "--no-default-browser-check", url])


def mcp_server() -> dict:
    """Playwright's MCP server, attached to the running window (not a new browser)."""
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx:
        raise RuntimeError("Node.js (npx) is needed for the browser tools")
    return {"type": "stdio", "command": npx, "args": ["-y", PLAYWRIGHT_MCP, "--cdp-endpoint", CDP_URL]}
