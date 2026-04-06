"""VK-related utility functions."""
from __future__ import annotations


def extract_vk_token(raw: str) -> str:
    """Extract clean access token from raw value (may be full URL with hash fragment)."""
    if "access_token=" in raw:
        raw = raw.split("access_token=", 1)[-1]
    if "&" in raw:
        raw = raw.split("&", 1)[0]
    if "#" in raw:
        raw = raw.split("#", 1)[0]
    return raw.strip()
