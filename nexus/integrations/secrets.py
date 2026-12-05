"""Credential storage via the Linux Secret Service (keyring). Nothing secret touches SQLite or config files."""
from __future__ import annotations

import json
import logging
from typing import Optional

from ..config import KEYRING_SERVICE

log = logging.getLogger(__name__)

try:
    import keyring
    from keyring.errors import KeyringError, PasswordDeleteError
except Exception:  # pragma: no cover - keyring missing entirely
    keyring = None
    KeyringError = PasswordDeleteError = Exception


ZAPIER_OAUTH = "zapier-oauth"      # JSON: client registration + tokens
ZAPIER_MANUAL = "zapier-token"     # a bearer token the user pasted
ANTHROPIC_KEY = "anthropic-api-key"


def available() -> bool:
    if keyring is None:
        return False
    try:
        kr = keyring.get_keyring()
        return kr.priority > 0 and "fail" not in type(kr).__module__
    except Exception:
        return False


def backend_name() -> str:
    if keyring is None:
        return "unavailable"
    try:
        return type(keyring.get_keyring()).__name__
    except Exception:
        return "unavailable"


def get(name: str) -> Optional[str]:
    if keyring is None:
        return None
    try:
        return keyring.get_password(KEYRING_SERVICE, name)
    except KeyringError as e:
        log.warning("Keyring read failed for %s: %s", name, type(e).__name__)
        return None


def set(name: str, value: str) -> None:  # noqa: A001 - mirrors keyring API
    if keyring is None or not available():
        raise RuntimeError("No Secret Service keyring is available. Install and unlock gnome-keyring or KeePassXC.")
    keyring.set_password(KEYRING_SERVICE, name, value)


def delete(name: str) -> None:
    if keyring is None:
        return
    try:
        keyring.delete_password(KEYRING_SERVICE, name)
    except (PasswordDeleteError, KeyringError):
        pass


def get_json(name: str) -> dict:
    raw = get(name)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        return {}


def set_json(name: str, value: dict) -> None:
    set(name, json.dumps(value))
