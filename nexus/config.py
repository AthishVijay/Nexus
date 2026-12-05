"""Paths, constants and privacy-preserving logging for NEXUS."""
from __future__ import annotations

import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_ID = "nexus"
KEYRING_SERVICE = "nexus-command-center"

_xdg_data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
_xdg_state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))

DATA_DIR = Path(os.environ.get("NEXUS_DATA_DIR", _xdg_data / APP_ID))
STATE_DIR = Path(os.environ.get("NEXUS_STATE_DIR", _xdg_state / APP_ID))
DB_PATH = DATA_DIR / "nexus.db"
LOG_PATH = STATE_DIR / "nexus.log"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

# Zapier MCP (verified against https://mcp.zapier.com/.well-known/oauth-authorization-server)
ZAPIER_MCP_URL = "https://mcp.zapier.com/api/v1/connect"
ZAPIER_OAUTH_METADATA = "https://mcp.zapier.com/.well-known/oauth-authorization-server"

# Zapier app identifiers and read-action keys, verified through inspect_zapier_actions.
GMAIL_API = "GoogleMailV2CLIAPI"
GMAIL_FIND_EMAILS = "message"          # read/search action: params {query}
CALENDAR_API = "GoogleCalendarCLIAPI"
CALENDAR_FIND_EVENTS = "event_v2"      # search action: params {calendarid, start_time, end_time, ...}
CALENDAR_INFO = "get_calendar_info"    # read action: params {calendar_id}
CALENDAR_CREATE_EVENT = "detailed_event"  # WRITE action (Create Detailed Event); only after explicit user approval

DEFAULT_AI_MODEL = "claude-sonnet-5-5"

EMAIL_CACHE_TTL_MIN = 15
EVENT_CACHE_TTL_MIN = 30
EMAIL_CACHE_MAX_DAYS = 14
AI_SUMMARY_MIN_INTERVAL_MIN = 30  # automatic AI summaries: only when data changed, at most this often


def ensure_dirs() -> None:
    for d in (DATA_DIR, STATE_DIR):
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass


class _RedactFilter(logging.Filter):
    """Strip anything that looks like a credential before it reaches disk."""

    _patterns = [
        (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/=]+"), r"\1<redacted>"),
        (re.compile(r"sk-ant-[A-Za-z0-9_\-]+"), "<redacted-key>"),
        (re.compile(r"(?i)((?:access|refresh)_token|token|api[_-]?key|code_verifier|code)=([^&\s]+)"), r"\1=<redacted>"),
        (re.compile(r'(?i)"((?:access|refresh)_token|client_secret)"\s*:\s*"[^"]+"'), r'"\1":"<redacted>"'),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat, repl in self._patterns:
            msg = pat.sub(repl, msg)
        record.msg, record.args = msg, ()
        return True


def setup_logging(level: int = logging.INFO) -> None:
    ensure_dirs()
    root = logging.getLogger()
    if any(getattr(h, "_nexus", False) for h in root.handlers):
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.addFilter(_RedactFilter())
    fh._nexus = True  # type: ignore[attr-defined]
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.addFilter(_RedactFilter())
    sh._nexus = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    root.addHandler(sh)
    root.setLevel(level)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
