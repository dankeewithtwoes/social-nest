from typing import Any

from app.models.enums import Platform

PLATFORM_CHAR_LIMITS: dict[Platform, int] = {
    Platform.TWITTER: 280,
    Platform.INSTAGRAM: 2200,
    Platform.LINKEDIN: 3000,
    Platform.TELEGRAM: 4096,
    Platform.FACEBOOK: 63206,
    Platform.VK: 20000,
    Platform.MAX: 4096,
    Platform.YOUTUBE: 5000,
    Platform.DZEN: 7000,
    Platform.RUTUBE: 5000,
}

PLATFORM_DISPLAY_NAMES: dict[Platform, str] = {
    Platform.TWITTER: "Twitter / X",
    Platform.INSTAGRAM: "Instagram",
    Platform.LINKEDIN: "LinkedIn",
    Platform.TELEGRAM: "Telegram",
    Platform.FACEBOOK: "Facebook",
    Platform.VK: "ВКонтакте",
    Platform.MAX: "MAX",
    Platform.YOUTUBE: "YouTube",
    Platform.DZEN: "Dzen",
    Platform.RUTUBE: "RuTube",
}

PLATFORM_ICONS: dict[Platform, str] = {
    Platform.TWITTER: "bird",
    Platform.INSTAGRAM: "camera",
    Platform.LINKEDIN: "briefcase",
    Platform.TELEGRAM: "send",
    Platform.FACEBOOK: "thumbs-up",
    Platform.VK: "vk",
    Platform.MAX: "message-circle",
    Platform.YOUTUBE: "youtube",
    Platform.DZEN: "newspaper",
    Platform.RUTUBE: "play",
}


def check_content_length(content: str, platform: Platform) -> dict[str, Any]:
    limit = PLATFORM_CHAR_LIMITS[platform]
    length = len(content)
    return {
        "platform": platform.value,
        "length": length,
        "limit": limit,
        "remaining": limit - length,
        "is_valid": length <= limit,
        "percentage": round(length / limit * 100, 1),
    }


def check_all_platforms(content: str, platforms: list[Platform]) -> list[dict[str, Any]]:
    return [check_content_length(content, p) for p in platforms]
