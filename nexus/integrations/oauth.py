"""Independent OAuth 2.1 sign-in to Zapier MCP (dynamic client registration + PKCE + loopback redirect).

NEXUS gets its own authorization; it never reads or reuses Claude Code's session.
Endpoints come from the server's published metadata, not hard-coded guesses.
"""
from __future__ import annotations

import base64
import hashlib
import html
import logging
import secrets as pysecrets
import socket
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable, Optional

import requests

from ..config import ZAPIER_MCP_URL, ZAPIER_OAUTH_METADATA
from . import secrets
from .base import AuthRequired, IntegrationError

log = logging.getLogger(__name__)

SCOPES = "openid profile email"
TIMEOUT = 20

_SUCCESS_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>NEXUS</title>
<style>body{{background:#07111F;color:#EDF5FF;font-family:system-ui,sans-serif;display:flex;align-items:center;
justify-content:center;height:100vh;margin:0}}.c{{background:#10243A;border:1px solid #284663;border-radius:16px;
padding:40px 48px;text-align:center;max-width:420px}}h1{{font-weight:600;margin:0 0 8px}}p{{color:#91A8C3}}</style></head>
<body><div class="c"><h1>{title}</h1><p>{msg}</p></div></body></html>"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _metadata() -> dict:
    r = requests.get(ZAPIER_OAUTH_METADATA, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


class ZapierOAuth:
    def __init__(self):
        self._lock = threading.Lock()

    # ---- token storage -------------------------------------------------
    def stored(self) -> dict:
        return secrets.get_json(secrets.ZAPIER_OAUTH)

    def has_tokens(self) -> bool:
        return bool(self.stored().get("access_token"))

    def manual_token(self) -> Optional[str]:
        return secrets.get(secrets.ZAPIER_MANUAL)

    def set_manual_token(self, token: str) -> None:
        secrets.set(secrets.ZAPIER_MANUAL, token.strip())

    def access_token(self) -> str:
        """Return a valid bearer token, refreshing if needed. Raises AuthRequired."""
        manual = self.manual_token()
        if manual:
            return manual
        with self._lock:
            data = self.stored()
            if not data.get("access_token"):
                raise AuthRequired("Sign in to Zapier to connect NEXUS.")
            if data.get("expires_at", 0) - 60 < time.time() and data.get("refresh_token"):
                data = self._refresh(data)
            return data["access_token"]

    def force_refresh(self) -> str:
        if self.manual_token():
            raise AuthRequired("The saved Zapier token was rejected. Paste a new one or sign in again.")
        with self._lock:
            data = self.stored()
            if not data.get("refresh_token"):
                raise AuthRequired("Your Zapier session expired. Sign in again.")
            return self._refresh(data)["access_token"]

    def _refresh(self, data: dict) -> dict:
        meta = _metadata()
        r = requests.post(meta["token_endpoint"], data={
            "grant_type": "refresh_token", "refresh_token": data["refresh_token"],
            "client_id": data["client_id"], "resource": ZAPIER_MCP_URL,
        }, timeout=TIMEOUT)
        if r.status_code in (400, 401):
            raise AuthRequired("Your Zapier session expired. Sign in again.")
        r.raise_for_status()
        tok = r.json()
        data.update(access_token=tok["access_token"],
                    refresh_token=tok.get("refresh_token", data["refresh_token"]),
                    expires_at=time.time() + float(tok.get("expires_in", 3600)))
        secrets.set_json(secrets.ZAPIER_OAUTH, data)
        log.info("Refreshed Zapier access token")
        return data

    # ---- interactive sign-in ------------------------------------------
    def sign_in(self, open_url: Callable[[str], None] = webbrowser.open, timeout: float = 300,
                cancel: Optional[threading.Event] = None) -> None:
        meta = _metadata()
        if "S256" not in meta.get("code_challenge_methods_supported", []):
            raise IntegrationError("Zapier's OAuth server does not advertise PKCE S256.")
        port = _free_port()
        redirect = f"http://127.0.0.1:{port}/callback"

        reg = requests.post(meta["registration_endpoint"], json={
            "client_name": "NEXUS Personal Command Center",
            "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": SCOPES,
        }, timeout=TIMEOUT)
        if reg.status_code >= 400:
            raise IntegrationError(f"Zapier rejected client registration (HTTP {reg.status_code}).")
        client_id = reg.json()["client_id"]

        verifier = base64.urlsafe_b64encode(pysecrets.token_bytes(48)).rstrip(b"=").decode()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = pysecrets.token_urlsafe(24)
        result: dict = {}
        done = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep codes out of logs
                pass

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                q = dict(urllib.parse.parse_qsl(parsed.query))
                ok = q.get("state") == state and "code" in q
                if ok:
                    result["code"] = q["code"]
                    title, msg = "You're connected", "NEXUS is now signed in to Zapier. You can close this tab."
                else:
                    result["error"] = q.get("error_description") or q.get("error") or "State mismatch"
                    title, msg = "Sign-in failed", html.escape(result["error"])
                body = _SUCCESS_PAGE.format(title=title, msg=msg).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                done.set()

        server = HTTPServer(("127.0.0.1", port), Handler)
        server.timeout = 0.5
        auth_url = meta["authorization_endpoint"] + "?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": SCOPES,
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
            "resource": ZAPIER_MCP_URL,
        })
        open_url(auth_url)
        deadline = time.time() + timeout
        try:
            while not done.is_set():
                if cancel is not None and cancel.is_set():
                    raise IntegrationError("Sign-in cancelled.")
                if time.time() > deadline:
                    raise IntegrationError("Sign-in timed out. Try again.")
                server.handle_request()
        finally:
            server.server_close()

        if "error" in result:
            raise AuthRequired(f"Zapier sign-in failed: {result['error']}")

        r = requests.post(meta["token_endpoint"], data={
            "grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect,
            "client_id": client_id, "code_verifier": verifier, "resource": ZAPIER_MCP_URL,
        }, timeout=TIMEOUT)
        if r.status_code >= 400:
            raise AuthRequired(f"Zapier token exchange failed (HTTP {r.status_code}).")
        tok = r.json()
        secrets.set_json(secrets.ZAPIER_OAUTH, {
            "client_id": client_id,
            "access_token": tok["access_token"],
            "refresh_token": tok.get("refresh_token", ""),
            "expires_at": time.time() + float(tok.get("expires_in", 3600)),
        })
        secrets.delete(secrets.ZAPIER_MANUAL)
        log.info("Signed in to Zapier MCP")

    def sign_out(self) -> None:
        data = self.stored()
        if data.get("access_token"):
            try:
                meta = _metadata()
                if meta.get("revocation_endpoint"):
                    requests.post(meta["revocation_endpoint"], data={
                        "token": data.get("refresh_token") or data["access_token"],
                        "client_id": data.get("client_id", ""),
                    }, timeout=TIMEOUT)
            except Exception as e:  # best effort
                log.info("Token revocation skipped: %s", type(e).__name__)
        secrets.delete(secrets.ZAPIER_OAUTH)
        secrets.delete(secrets.ZAPIER_MANUAL)
