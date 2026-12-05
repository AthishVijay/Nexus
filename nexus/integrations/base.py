"""Shared integration types."""
from __future__ import annotations

from enum import Enum


class ConnectionState(str, Enum):
    CONNECTED = "Connected"
    CONNECTING = "Connecting"
    AUTH_REQUIRED = "Authentication required"
    DISCONNECTED = "Disconnected"
    ERROR = "Error"


class IntegrationError(Exception):
    """Base error. Messages are safe to show in the UI (never contain secrets)."""


class AuthRequired(IntegrationError):
    pass


class RateLimited(IntegrationError):
    def __init__(self, msg: str, retry_after: float = 30.0):
        super().__init__(msg)
        self.retry_after = retry_after


class ToolNotAvailable(IntegrationError):
    """The connected Zapier MCP server does not expose the action we need."""


class ToolCallError(IntegrationError):
    pass


class ReadOnlyViolation(IntegrationError):
    """Raised when code tries to call a tool that could change remote data."""
