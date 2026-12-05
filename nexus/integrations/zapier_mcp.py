"""Minimal, read-only MCP client for Zapier MCP over the Streamable HTTP transport.

Protocol: JSON-RPC 2.0 POSTed to the server URL; responses arrive as JSON or as an SSE stream.
Session id (Mcp-Session-Id) and protocol version headers are carried after initialize.

Safety: only tools on READ_TOOLS may be called, and execute_zapier_read_action may only run
(app, action) pairs on READ_ACTIONS. The single exception is creating a Google Calendar event
(WRITE_ACTIONS), which goes through write_action() and requires user_confirmed=True — the UI only
sets it after the user reviews the event and presses the confirm button. Nothing in NEXUS can send,
delete, archive or modify email, or edit/delete existing events.
"""
from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from typing import Any, Optional

import requests

from ..config import (CALENDAR_API, CALENDAR_CREATE_EVENT, CALENDAR_FIND_EVENTS, CALENDAR_INFO, GMAIL_API,
                      GMAIL_FIND_EMAILS, ZAPIER_MCP_URL)
from .base import (AuthRequired, ConnectionState, IntegrationError, RateLimited, ReadOnlyViolation,
                   ToolCallError, ToolNotAvailable)
from .oauth import ZapierOAuth

log = logging.getLogger(__name__)

PROTOCOL_VERSION = "2025-06-18"

READ_TOOLS = {
    "inspect_zapier_actions",
    "list_enabled_zapier_actions",
    "discover_zapier_actions",
    "execute_zapier_read_action",
    # Changes which actions this MCP server exposes (configuration only, no mailbox/calendar data changes).
    # Called only when the user presses "Enable Gmail & Calendar access".
    "enable_zapier_action",
}
READ_ACTIONS = {
    (GMAIL_API, GMAIL_FIND_EMAILS),
    (CALENDAR_API, CALENDAR_FIND_EVENTS),
    (CALENDAR_API, CALENDAR_INFO),
}
# The only write NEXUS can perform, and only via write_action(..., user_confirmed=True).
WRITE_ACTIONS = {(CALENDAR_API, CALENDAR_CREATE_EVENT)}
# Read actions NEXUS asks Zapier to enable up front. The write action is enabled on first use, with consent.
REQUIRED_ACTIONS = [
    (GMAIL_API, GMAIL_FIND_EMAILS, "Gmail"),
    (CALENDAR_API, CALENDAR_FIND_EVENTS, "Google Calendar"),
    (CALENDAR_API, CALENDAR_INFO, "Google Calendar"),
]


class ZapierMCPClient:
    def __init__(self, oauth: Optional[ZapierOAuth] = None, url: str = ZAPIER_MCP_URL,
                 timeout: float = 60.0, max_retries: int = 3):
        self.oauth = oauth or ZapierOAuth()
        self.url = url
        self.timeout = timeout
        self.max_retries = max_retries
        self._ids = itertools.count(1)
        self._session_id: Optional[str] = None
        self._initialized = False
        self._lock = threading.RLock()
        self._http = requests.Session()
        self.server_info: dict = {}
        self.tools: dict[str, dict] = {}
        self.state = ConnectionState.DISCONNECTED
        self.last_error = ""

    # ---- transport ------------------------------------------------------
    def _headers(self, token: str) -> dict:
        h = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": "NEXUS-Desktop/1.0",
        }
        if self._initialized:
            h["MCP-Protocol-Version"] = PROTOCOL_VERSION
        if self._session_id:
            h["Mcp-Session-Id"] = self._session_id
        return h

    @staticmethod
    def _parse_sse(text: str, want_id: Any) -> Optional[dict]:
        found = None
        data_lines: list[str] = []
        for line in text.splitlines() + [""]:
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif line == "" and data_lines:
                try:
                    msg = json.loads("\n".join(data_lines))
                except ValueError:
                    msg = None
                data_lines = []
                if isinstance(msg, dict) and msg.get("id") == want_id:
                    found = msg
        return found

    def _post(self, payload: dict, notification: bool = False) -> Optional[dict]:
        attempt, refreshed = 0, False
        while True:
            attempt += 1
            try:
                token = self.oauth.access_token()
                r = self._http.post(self.url, json=payload, headers=self._headers(token), timeout=self.timeout)
            except AuthRequired:
                raise
            except (requests.Timeout, requests.ConnectionError) as e:
                if attempt <= self.max_retries:
                    time.sleep(min(2 ** attempt, 10))
                    continue
                raise IntegrationError(
                    "Could not reach Zapier (timed out)." if isinstance(e, requests.Timeout)
                    else "Could not reach Zapier. Check your internet connection.") from None

            if r.status_code == 401:
                if not refreshed:
                    refreshed = True
                    try:
                        self.oauth.force_refresh()
                        continue
                    except AuthRequired:
                        pass
                raise AuthRequired("Zapier needs you to sign in again.")
            if r.status_code == 404 and self._session_id:
                # session expired server-side: re-initialize once
                self._session_id, self._initialized = None, False
                if payload.get("method") != "initialize" and attempt <= self.max_retries:
                    self._initialize()
                    continue
            if r.status_code == 429:
                retry_after = float(r.headers.get("Retry-After", "0") or 0) or min(5 * attempt, 30)
                if attempt <= self.max_retries and retry_after <= 30:
                    time.sleep(retry_after)
                    continue
                raise RateLimited("Zapier is rate-limiting requests. Try again shortly.", retry_after)
            if r.status_code >= 500:
                if attempt <= self.max_retries:
                    time.sleep(min(2 ** attempt, 10))
                    continue
                raise IntegrationError(f"Zapier server error (HTTP {r.status_code}).")
            if r.status_code >= 400:
                raise IntegrationError(f"Zapier rejected the request (HTTP {r.status_code}).")

            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                self._session_id = sid
            if notification:
                return None
            ctype = r.headers.get("Content-Type", "")
            msg = self._parse_sse(r.text, payload["id"]) if "text/event-stream" in ctype else r.json()
            if not msg:
                raise IntegrationError("Zapier returned an empty response.")
            if "error" in msg:
                err = msg["error"]
                raise ToolCallError(f"Zapier error: {err.get('message', 'unknown error')}")
            return msg.get("result", {})

    def _rpc(self, method: str, params: Optional[dict] = None) -> dict:
        return self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}}) or {}

    def _initialize(self) -> None:
        res = self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "nexus-desktop", "version": "1.0.0"},
        })
        self.server_info = res.get("serverInfo", {})
        self._initialized = True
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, notification=True)

    # ---- public API -----------------------------------------------------
    def connect(self) -> dict:
        """Initialize and discover tools. Returns a status dict for the UI."""
        with self._lock:
            self.state = ConnectionState.CONNECTING
            try:
                self._initialize()
                self.refresh_tools()
                self.state = ConnectionState.CONNECTED
                self.last_error = ""
            except AuthRequired as e:
                self.state, self.last_error = ConnectionState.AUTH_REQUIRED, str(e)
                raise
            except IntegrationError as e:
                self.state, self.last_error = ConnectionState.ERROR, str(e)
                raise
            return {"server": self.server_info, "tools": sorted(self.tools)}

    def refresh_tools(self) -> list[str]:
        tools, cursor = {}, None
        while True:
            res = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            for t in res.get("tools", []):
                tools[t["name"]] = t
            cursor = res.get("nextCursor")
            if not cursor:
                break
        self.tools = tools
        log.info("Zapier MCP exposes %d tools", len(tools))
        return sorted(tools)

    def call_tool(self, name: str, arguments: dict, _confirmed_write: bool = False) -> Any:
        if name == "execute_zapier_write_action":
            pair = (arguments.get("selected_api"), arguments.get("action"))
            if not _confirmed_write or pair not in WRITE_ACTIONS:
                raise ReadOnlyViolation(f"Refusing write {pair[1]!r} on {pair[0]!r}: not approved by the user.")
        elif name not in READ_TOOLS:
            raise ReadOnlyViolation(f"NEXUS is read-only; refusing to call '{name}'.")
        if name == "execute_zapier_read_action":
            pair = (arguments.get("selected_api"), arguments.get("action"))
            if pair not in READ_ACTIONS:
                raise ReadOnlyViolation(f"Action {pair[1]!r} on {pair[0]!r} is not on NEXUS's read-only allowlist.")
        with self._lock:
            if not self._initialized:
                self.connect()
            if self.tools and name not in self.tools:
                raise ToolNotAvailable(f"The connected Zapier MCP server does not offer '{name}'.")
            res = self._rpc("tools/call", {"name": name, "arguments": arguments})
        return self._decode_result(res)

    @staticmethod
    def _decode_result(res: dict) -> Any:
        texts = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
        if res.get("isError"):
            raise ToolCallError((texts[0] if texts else "Zapier reported an error.")[:400])
        if "structuredContent" in res and res["structuredContent"]:
            return res["structuredContent"]
        for t in texts:
            try:
                return json.loads(t)
            except ValueError:
                continue
        return {"text": "\n".join(texts)}

    def read_action(self, selected_api: str, action: str, params: dict) -> Any:
        out = self.call_tool("execute_zapier_read_action",
                             {"selected_api": selected_api, "action": action, "params": params})
        if isinstance(out, dict) and "error" in out and not out.get("results"):
            raise ToolCallError(str(out["error"])[:400])
        return out

    def write_action(self, selected_api: str, action: str, params: dict, *, user_confirmed: bool) -> Any:
        """Run an allow-listed write action. user_confirmed must come from an explicit UI confirmation."""
        if not user_confirmed:
            raise ReadOnlyViolation("This change needs your confirmation first.")
        out = self.call_tool("execute_zapier_write_action",
                             {"selected_api": selected_api, "action": action, "params": params},
                             _confirmed_write=True)
        if isinstance(out, dict) and out.get("error") and not out.get("results"):
            raise ToolCallError(str(out["error"])[:400])
        return out

    def ensure_action(self, selected_api: str, action: str, label: str) -> list[str]:
        """Enable one action on this MCP server if it isn't yet. Returns any sign-in URLs Zapier asks for."""
        detail = self.call_tool("inspect_zapier_actions", {"selected_api": selected_api})
        entries = detail if isinstance(detail, list) else [detail]
        keys = {a.get("key") for e in entries if isinstance(e, dict) for a in e.get("actions", [])}
        if action in keys:
            return []
        out = self.call_tool("enable_zapier_action",
                             {"selected_api": selected_api, "action": action, "app_display_name": label})
        if isinstance(out, dict) and out.get("needs_auth") and out.get("auth_url"):
            return [out["auth_url"]]
        return []

    # ---- action enablement ---------------------------------------------
    def enabled_apps(self) -> dict[str, dict]:
        out = self.call_tool("inspect_zapier_actions", {})
        apps = out.get("apps", []) if isinstance(out, dict) else []
        return {a.get("selected_api"): a for a in apps if a.get("selected_api")}

    def missing_actions(self) -> list[tuple[str, str, str]]:
        """Which required read actions are not enabled on this MCP server."""
        apps = self.enabled_apps()
        missing = []
        for api, action, label in REQUIRED_ACTIONS:
            if api not in apps:
                missing.append((api, action, label))
                continue
            detail = self.call_tool("inspect_zapier_actions", {"selected_api": api})
            entries = detail if isinstance(detail, list) else [detail]
            keys = {a.get("key") for e in entries if isinstance(e, dict) for a in e.get("actions", [])}
            if keys and action not in keys:
                missing.append((api, action, label))
        return missing

    def connected_account(self, selected_api: str) -> str:
        detail = self.call_tool("inspect_zapier_actions", {"selected_api": selected_api})
        entries = detail if isinstance(detail, list) else [detail]
        for e in entries:
            if isinstance(e, dict):
                default = (e.get("connections") or {}).get("default") or {}
                if default.get("title"):
                    return default["title"]
        return ""

    def enable_required(self) -> list[str]:
        """Enable only the read actions NEXUS uses. Returns sign-in URLs Zapier asks the user to visit."""
        auth_urls = []
        for api, action, label in self.missing_actions():
            out = self.call_tool("enable_zapier_action",
                                 {"selected_api": api, "action": action, "app_display_name": label})
            if isinstance(out, dict) and out.get("needs_auth") and out.get("auth_url"):
                auth_urls.append(out["auth_url"])
        return sorted(set(auth_urls))

    def reset(self) -> None:
        with self._lock:
            self._session_id, self._initialized = None, False
            self.tools, self.server_info = {}, {}
            self.state = ConnectionState.DISCONNECTED
