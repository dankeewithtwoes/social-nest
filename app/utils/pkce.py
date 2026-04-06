"""Shared PKCE (Proof Key for Code Exchange) utilities.

Used by VK, Twitter/X, and Canva OAuth flows.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from typing import Optional

# Max age for PKCE entries (10 minutes)
_PKCE_TTL_SEC = 600
# Max entries before forced cleanup
_PKCE_MAX_ENTRIES = 100


class PkceStore:
    """In-memory PKCE store with TTL-based expiration."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float]] = {}  # {state: (code_verifier, created_at)}

    def put(self, state: str, code_verifier: str) -> None:
        self._cleanup()
        self._store[state] = (code_verifier, time.monotonic())

    def pop(self, state: str) -> Optional[str]:
        entry = self._store.pop(state, None)
        if entry is None:
            return None
        code_verifier, created_at = entry
        if time.monotonic() - created_at > _PKCE_TTL_SEC:
            return None  # expired
        return code_verifier

    def _cleanup(self) -> None:
        now = time.monotonic()
        if len(self._store) < _PKCE_MAX_ENTRIES // 2:
            return
        self._store = {
            k: v for k, v in self._store.items()
            if now - v[1] <= _PKCE_TTL_SEC
        }


def generate_pkce() -> tuple[str, str, str]:
    """Generate PKCE code_verifier, code_challenge (S256), and state.

    Returns (code_verifier, code_challenge, state).
    """
    code_verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(32)
    return code_verifier, code_challenge, state
