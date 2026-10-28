"""Analyzer: explores a live product in the PM's Chrome window and records observations.

Safety is enforced in code, not only in the prompt. Every browser action passes
`classify()` before it runs:
  allow  - looking around: navigate within the product, read, hover, open menus, type
  ask    - anything that could change data (save, send, delete, pay, submit, Enter,
           leaving the product's site): the PM approves or denies it in the app
  deny   - running scripts, uploading files, closing the browser
"""

import asyncio
import re
from datetime import date
from urllib.parse import urlparse

from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from cda import browser
from cda.agents.runner import GateError, run_agent
from cda.config import ANALYZER_BUDGET_USD
from cda.tools import analyzer_tools

RISKY = re.compile(
    r"\b(save|submit|send|delete|remove|archive|pay|buy|purchase|checkout|order|subscribe|"
    r"unsubscribe|upgrade|downgrade|invite|share|publish|post|confirm|apply|create|add|update|"
    r"sign ?out|log ?out|cancel|transfer|approve|reject|book|reserve|import|export|connect|"
    r"disconnect|deactivate|reset|accept|decline)\b", re.IGNORECASE)
RISKY_URL = re.compile(r"(log-?out|sign-?out|delete|remove|unsubscribe|cancel)", re.IGNORECASE)
SAFE = {"browser_navigate_back", "browser_snapshot", "browser_hover", "browser_wait_for",
        "browser_take_screenshot", "browser_tabs", "browser_console_messages", "browser_find",
        "browser_network_requests", "browser_network_request", "browser_resize",
        "browser_emulate_media", "browser_fill_form"}
BLOCKED = {"browser_evaluate", "browser_run_code", "browser_run_code_unsafe", "browser_file_upload",
           "browser_drop", "browser_install", "browser_close"}
# Actions on an element must say in words what the element is, or they cannot be judged.
NEEDS_DESCRIPTION = {"browser_click", "browser_type", "browser_select_option", "browser_drag"}
MISSING = "missing-description"


def classify(tool_name: str, args: dict, product_host: str) -> tuple[str, str]:
    """Return (decision, description) for one browser action.

    decision: "allow", "ask" (the PM decides), "deny", or MISSING (retry with a description).
    """
    name = tool_name.removeprefix("mcp__browser__")
    target = str(args.get("element") or args.get("startElement") or args.get("key") or args.get("url") or "")
    if name == "browser_drag":
        target = f"{args.get('startElement', '')} onto {args.get('endElement', '')}".strip()
    description = f"{name.removeprefix('browser_')}: {target}".strip(": ")
    if name == "browser_type":
        description = f"type \"{args.get('text', '')}\" into {target or 'an element'}" + \
                      (", then press Enter" if args.get("submit") else "")
    if name in BLOCKED:
        return "deny", description
    if name in SAFE:
        return "allow", description
    if name in NEEDS_DESCRIPTION and not (args.get("element") or args.get("startElement")):
        return MISSING, description
    if name == "browser_navigate":
        host = urlparse(args.get("url", "")).hostname or ""
        same_site = host == product_host or host.endswith("." + product_host)
        return ("allow" if same_site and not RISKY_URL.search(args.get("url", "")) else "ask"), description
    if name == "browser_press_key":
        return ("ask" if str(args.get("key", "")).lower() == "enter" else "allow"), description
    if name == "browser_type":
        return ("ask" if args.get("submit") or RISKY.search(target) else "allow"), description
    if name == "browser_handle_dialog":
        return ("ask" if args.get("accept") else "allow"), description
    if name in ("browser_click", "browser_select_option", "browser_drag"):
        return ("ask" if RISKY.search(target) else "allow"), description
    return "ask", description                      # an unknown tool: ask the PM


def gate(product_host: str, approver):
    async def can_use_tool(tool_name: str, tool_input: dict, _context):
        if not tool_name.startswith("mcp__browser__"):
            return PermissionResultDeny(message="only browser tools are available")
        decision, description = classify(tool_name, tool_input, product_host)
        if decision == "allow":
            return PermissionResultAllow()
        if decision == MISSING:
            return PermissionResultDeny(message="Add `element`: a human-readable description of the element "
                                                "(e.g. 'Save button'), so the action can be checked. Then retry.")
        if decision == "ask" and await approver(description):
            print(f"     PM approved: {description}")
            return PermissionResultAllow()
        print(f"     {'blocked' if decision == 'deny' else 'PM denied'}: {description}")
        return PermissionResultDeny(message=f"Not allowed: {description}. Continue exploring without it.")
    return can_use_tool


async def autopilot_denies(description: str) -> bool:
    """Autopilot has nobody to ask, so anything that could change data is refused."""
    print(f"     autopilot refused (could change data): {description}")
    return False


async def ensure_browser(url: str, wait_s: float = 20) -> None:
    """Open the Analyzer's Chrome window if it is not running, and wait until it answers."""
    if browser.is_running():
        return
    browser.open_window(url)
    for _ in range(int(wait_s * 2)):
        await asyncio.sleep(0.5)
        if browser.is_running():
            return
    raise GateError("the Analyzer's Chrome window did not start; open it with 'Open the browser'")


async def run(ws, approver, focus: str = "", autopilot: bool = False) -> None:
    """autopilot=True: open the browser itself, explore only public pages (nobody logs in),
    and refuse every action that could change data instead of asking the PM."""
    if ws.kind != "url":
        raise GateError("the Analyzer works on a live-product workspace")
    if autopilot:
        await ensure_browser(ws.url)
        approver = autopilot_denies
    elif not browser.is_running():
        raise GateError("open the browser first and log in to the product")
    host = urlparse(ws.url).hostname or ""
    tree = ws.tree()
    report: dict = {}
    if autopilot:
        task = (f"Product: {ws.url}\nNOBODY IS LOGGED IN and nobody will approve anything: this overrides "
                "the login note in your instructions. Navigate to the product URL first. Explore what a "
                "prospective customer can see without an account: landing page, features, pricing, "
                "signup and login screens (look, do not submit), docs or help, any public demo. Record "
                "what helps or hinders someone deciding to sign up and getting started. Never create an "
                "account or submit anything; such actions are refused automatically.")
    else:
        task = (f"Product: {ws.url}\nThe PM has opened it in the browser and logged in. Start from the "
                "current page.")
    if focus:
        task += f"\nFocus on: {focus}"
    await run_agent("analyzer", task, tree, analyzer_tools(tree, host, report), refusals=[],
                    extra_mcp={"browser": browser.mcp_server()}, can_use_tool=gate(host, approver),
                    budget_usd=ANALYZER_BUDGET_USD, max_turns=80, stage="walkthrough", inputs=[ws.url])

    if report:
        lines = [f"# Product analysis {date.today()}", "", f"Product: {ws.url}", "",
                 "## Summary", report["summary"], "", "## Potential opportunities"]
        for o in report["potential_opportunities"]:
            lines.append(f"- \"{o['phrasing']}\" ({', '.join(o['evidence_ids'])})  \n  {o['why']}")
        lines += ["", "## Not covered", report["not_covered"], "",
                  "These rest on an expert walkthrough, not on customers. Confirm them in interviews."]
        ws.reports.mkdir(parents=True, exist_ok=True)
        path = ws.reports / f"analysis-{date.today()}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nReport written to {path}")
