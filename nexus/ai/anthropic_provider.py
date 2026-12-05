"""Anthropic Messages API provider. The API key lives only in the Secret Service keyring.

A Claude.ai subscription or a Claude Code session does not grant an API key; the user must create
one at https://platform.claude.com and paste it into Settings → AI.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import requests

from ..config import DEFAULT_AI_MODEL
from ..integrations import secrets
from .provider import AIError, AINotConfigured, AIProvider, ChatMessage

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"  # https://platform.claude.com/docs/en/api/versioning
MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


class AnthropicProvider(AIProvider):
    name, label = "anthropic", "Anthropic (Claude API)"

    def __init__(self, model: Optional[str] = None, timeout: float = 90):
        self.model = model or DEFAULT_AI_MODEL
        self.timeout = timeout

    @staticmethod
    def api_key() -> Optional[str]:
        return secrets.get(secrets.ANTHROPIC_KEY)

    @property
    def configured(self) -> bool:
        return bool(self.api_key())

    def complete(self, system: str, messages: list[ChatMessage], max_tokens: int = 1200) -> str:
        key = self.api_key()
        if not key:
            raise AINotConfigured("Add an Anthropic API key in Settings → AI to enable the assistant.")
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        headers = {"x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        for attempt in range(1, 4):
            try:
                r = requests.post(API_URL, json=body, headers=headers, timeout=self.timeout)
            except requests.Timeout:
                if attempt < 3:
                    continue
                raise AIError("The Claude API timed out.") from None
            except requests.ConnectionError:
                raise AIError("Could not reach the Claude API. Check your connection.") from None
            if r.status_code in (429, 529) or r.status_code >= 500:
                if attempt < 3:
                    time.sleep(float(r.headers.get("retry-after", 2 * attempt)))
                    continue
            if r.status_code == 401:
                raise AIError("The Anthropic API key was rejected. Check it in Settings → AI.")
            if r.status_code >= 400:
                try:
                    msg = r.json().get("error", {}).get("message", "")
                except ValueError:
                    msg = ""
                raise AIError(f"Claude API error {r.status_code}: {msg[:200]}")
            data = r.json()
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            return text.strip()
        raise AIError("The Claude API is busy. Try again in a moment.")
