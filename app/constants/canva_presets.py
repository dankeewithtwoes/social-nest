
from app.models.canva import CanvaPreset
from app.models.enums import Platform

CANVA_PRESETS: list[CanvaPreset] = [
    CanvaPreset(
        name="Instagram Post",
        platform=Platform.INSTAGRAM,
        width=1080,
        height=1080,
        aspect_ratio="1:1",
    ),
    CanvaPreset(
        name="Instagram Story",
        platform=Platform.INSTAGRAM,
        width=1080,
        height=1920,
        aspect_ratio="9:16",
    ),
    CanvaPreset(
        name="Facebook Post",
        platform=Platform.FACEBOOK,
        width=1200,
        height=630,
        aspect_ratio="1.91:1",
    ),
    CanvaPreset(
        name="Twitter Post",
        platform=Platform.TWITTER,
        width=1600,
        height=900,
        aspect_ratio="16:9",
    ),
    CanvaPreset(
        name="LinkedIn Post",
        platform=Platform.LINKEDIN,
        width=1200,
        height=627,
        aspect_ratio="1.91:1",
    ),
    CanvaPreset(
        name="Telegram Post",
        platform=Platform.TELEGRAM,
        width=1280,
        height=720,
        aspect_ratio="16:9",
    ),
    CanvaPreset(
        name="VK Post",
        platform=Platform.VK,
        width=1200,
        height=900,
        aspect_ratio="4:3",
    ),
    CanvaPreset(
        name="VK Story",
        platform=Platform.VK,
        width=1080,
        height=1920,
        aspect_ratio="9:16",
    ),
]
