from __future__ import annotations

"""Business logic for posts."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from app.config import TELEGRAM_BOT_TOKEN, VK_SERVICE_KEY, settings

logger = logging.getLogger(__name__)
from app.models.enums import FBPostType, LIPostType, Platform, PostStatus, VKPostType, YTPostType
from app.models.post import HistoricalPostImportResponse, Post, PostAnalytics
from app.services import (
    dzen_service,
    facebook_service,
    linkedin_service,
    max_service,
    notification_service,
    ord_service,
    rutube_service,
    telegram_service,
    twitter_service,
    vk_service,
    youtube_service,
)
from app.store import store
from app.utils.vk_utils import extract_vk_token


async def _publish_to_vk(post: Post) -> tuple[bool, str | None]:
    """Publish post to VK. Returns (success, external_post_id)."""
    raw_token = store.vk_token or (VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else None)
    if not raw_token:
        logger.warning("VK publish skipped — no token configured")
        return False, None
    if settings.debug and not store.vk_token:
        return True, f"vk-mock-{post.id}"
    token = extract_vk_token(raw_token)

    try:
        pt = post.vk_post_type or VKPostType.WALL_OWN

        if pt == VKPostType.WALL_OWN:
            result = await vk_service.post_wall(token, post.content)

        elif pt == VKPostType.WALL_COMMUNITY:
            if not post.vk_community_id:
                logger.error("VK publish: community_id not set")
                return False, None
            result = await vk_service.post_wall(
                token, post.content, owner_id=-post.vk_community_id
            )

        elif pt == VKPostType.STORY:
            if not post.vk_photo_url:
                logger.error("VK publish: photo_url required for story")
                return False, None
            result = await vk_service.post_story_from_url(
                token,
                photo_url=post.vk_photo_url,
                group_id=post.vk_community_id,
            )

        elif pt == VKPostType.VIDEO:
            if not post.vk_video_link:
                logger.error("VK publish: video_link required for video")
                return False, None
            result = await vk_service.post_video_link(
                token,
                name=post.content[:100],
                description=post.content,
                link=post.vk_video_link,
                group_id=post.vk_community_id,
            )
        else:
            return False, None

        if "error" in result:
            err = result["error"]
            msg = err.get("error_msg", str(err)) if isinstance(err, dict) else str(err)
            logger.error("VK API error: %s", msg)
            return False, None

        # Extract post ID: VK returns {response: {post_id: 123}} for wall.post
        resp = result.get("response", result)
        post_id_ext = None
        if isinstance(resp, dict) and "post_id" in resp:
            owner = post.vk_community_id and -post.vk_community_id or store.vk_user_id
            post_id_ext = f"{owner}_{resp['post_id']}"
        logger.info("VK publish success: %s", resp)
        return True, post_id_ext

    except Exception as e:
        logger.error("VK publish exception: %s", e)
        return False, None


async def _publish_to_telegram(post: Post) -> tuple[bool, str | None]:
    """Publish post to Telegram. Returns (success, message_id)."""
    token = store.tg_bot_token or (TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else None)
    if not token:
        logger.warning("Telegram publish skipped — no bot token configured")
        return False, None

    chat_id = post.tg_chat_id
    if not chat_id:
        logger.error("Telegram publish: chat_id not set")
        return False, None

    try:
        if post.tg_photo_url:
            result = await telegram_service.send_photo(
                token, chat_id=chat_id, photo_url=post.tg_photo_url, caption=post.content,
            )
        else:
            result = await telegram_service.send_message(
                token, chat_id=chat_id, text=post.content,
            )

        if "error" in result:
            logger.error("Telegram API error: %s", result["error"])
            return False, None

        msg_id = str(result.get("message_id", ""))
        logger.info("Telegram publish success: message_id=%s", msg_id)
        return True, f"{chat_id}_{msg_id}" if msg_id else None

    except Exception as e:
        logger.error("Telegram publish exception: %s", e)
        return False, None


async def _publish_to_facebook(post: Post) -> tuple[bool, str | None]:
    """Publish post to Facebook. Returns (success, fb_post_id)."""
    if not store.fb_user_token:
        logger.warning("Facebook publish skipped — no token configured")
        return False, None

    page_id = post.fb_page_id
    if not page_id:
        logger.error("Facebook publish: page_id not set")
        return False, None

    page_token = None
    for p in store.fb_pages:
        if p["id"] == page_id:
            page_token = p.get("access_token")
            break
    if not page_token:
        logger.error("Facebook publish: page token not found for page %s", page_id)
        return False, None

    try:
        pt = post.fb_post_type or FBPostType.PAGE_POST

        if pt == FBPostType.PAGE_POST:
            if post.fb_photo_url:
                result = await facebook_service.publish_photo_post(
                    page_token, page_id, post.fb_photo_url, caption=post.content,
                )
            else:
                result = await facebook_service.publish_post(
                    page_token, page_id, post.content,
                )
        elif pt == FBPostType.PAGE_STORY:
            if not post.fb_photo_url:
                logger.error("Facebook publish: photo_url required for story")
                return False, None
            result = await facebook_service.publish_story(
                page_token, page_id, post.fb_photo_url,
            )
        else:
            return False, None

        if "error" in result:
            logger.error("Facebook API error: %s", result["error"])
            return False, None

        fb_post_id = result.get("id") or result.get("post_id")
        logger.info("Facebook publish success: %s", fb_post_id)
        return True, fb_post_id

    except Exception as e:
        logger.error("Facebook publish exception: %s", e)
        return False, None


async def _publish_to_twitter(post: Post) -> tuple[bool, str | None]:
    """Publish post to X (Twitter). Returns (success, tweet_id)."""
    token = store.twitter_access_token
    if not token:
        logger.warning("Twitter publish skipped — no token configured")
        return False, None

    try:
        text = post.content[:280]
        result = await twitter_service.post_tweet(token, text)

        # Auto-refresh if token expired
        if "error" in result and store.twitter_refresh_token:
            refreshed = await twitter_service.refresh_token(store.twitter_refresh_token)
            if "access_token" in refreshed:
                store.twitter_access_token = refreshed["access_token"]
                store.twitter_refresh_token = refreshed.get(
                    "refresh_token", store.twitter_refresh_token
                )
                await store.save_async()
                result = await twitter_service.post_tweet(refreshed["access_token"], text)

        if "error" in result:
            logger.error("X API error: %s", result["error"])
            return False, None

        tweet_id = result.get("id")
        logger.info("X publish success: tweet_id=%s", tweet_id)
        return True, tweet_id

    except Exception as e:
        logger.error("X publish exception: %s", e)
        return False, None


async def _publish_to_linkedin(post: Post) -> tuple[bool, str | None]:
    """Publish post to LinkedIn. Returns (success, li_post_urn)."""
    if not store.li_access_token:
        logger.warning("LinkedIn publish skipped — no token configured")
        return False, None

    if post.li_organization_id:
        author_urn = f"urn:li:organization:{post.li_organization_id}"
    else:
        if not store.li_person_id:
            logger.error("LinkedIn publish: person_id not set")
            return False, None
        author_urn = f"urn:li:person:{store.li_person_id}"

    try:
        pt = post.li_post_type or LIPostType.TEXT

        if pt == LIPostType.TEXT:
            result = await linkedin_service.publish_text_post(
                store.li_access_token, author_urn, post.content,
            )
        elif pt == LIPostType.ARTICLE:
            if not post.li_article_url:
                logger.error("LinkedIn publish: article_url required for article post")
                return False, None
            result = await linkedin_service.publish_article_post(
                store.li_access_token, author_urn, post.content,
                article_url=post.li_article_url,
                article_title=post.li_article_title or "",
            )
        elif pt == LIPostType.IMAGE:
            if not post.li_image_url:
                logger.error("LinkedIn publish: image_url required for image post")
                return False, None
            result = await linkedin_service.publish_image_post(
                store.li_access_token, author_urn, post.content,
                image_url=post.li_image_url,
            )
        else:
            return False, None

        if "error" in result:
            logger.error("LinkedIn API error: %s", result["error"])
            return False, None

        li_post_id = result.get("id") or result.get("X-RestLi-Id")
        logger.info("LinkedIn publish success: %s", li_post_id)
        return True, li_post_id

    except Exception as e:
        logger.error("LinkedIn publish exception: %s", e)
        return False, None


async def _publish_to_max(post: Post) -> tuple[bool, str | None]:
    """Publish post to MAX Messenger. Returns (success, message_id)."""
    token = store.max_bot_token
    if not token:
        logger.warning("MAX publish skipped — no bot token configured")
        return False, None

    channel_id = post.max_channel_id
    if not channel_id:
        logger.error("MAX publish: channel_id not set")
        return False, None

    try:
        if post.max_photo_url:
            result = await max_service.send_photo(
                token, chat_id=channel_id, photo_url=post.max_photo_url, caption=post.content,
            )
        else:
            result = await max_service.send_message(
                token, chat_id=channel_id, text=post.content,
            )

        if "error" in result:
            logger.error("MAX API error: %s", result["error"])
            return False, None

        msg_id = str(result.get("message_id", ""))
        logger.info("MAX publish success: %s", msg_id)
        return True, msg_id or None

    except Exception as e:
        logger.error("MAX publish exception: %s", e)
        return False, None


async def _publish_to_youtube(post: Post) -> tuple[bool, str | None]:
    """Publish video/short to YouTube. Returns (success, video_id)."""
    token = store.yt_access_token
    if not token:
        logger.warning("YouTube publish skipped — no token configured")
        return False, None

    try:
        title = post.yt_title or post.content[:100]
        description = post.yt_description or post.content
        tags = post.yt_tags.split(",") if post.yt_tags else []
        is_short = (post.yt_post_type or YTPostType.VIDEO) == YTPostType.SHORT

        result = await youtube_service.upload_video(
            token, title, description, tags=tags, is_short=is_short,
            video_url=post.yt_video_url,
        )

        # Auto-refresh if token expired
        if "error" in result and store.yt_refresh_token:
            refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
            if "access_token" in refreshed:
                store.yt_access_token = refreshed["access_token"]
                await store.save_async()
                result = await youtube_service.upload_video(
                    refreshed["access_token"], title, description,
                    tags=tags, is_short=is_short, video_url=post.yt_video_url,
                )

        if "error" in result:
            logger.error("YouTube API error: %s", result["error"])
            return False, None

        video_id = result.get("id")
        logger.info("YouTube publish success: %s", video_id)
        return True, video_id

    except Exception as e:
        logger.error("YouTube publish exception: %s", e)
        return False, None


async def _publish_to_dzen(post: Post) -> tuple[bool, str | None]:
    """Publish post to Dzen. Returns (success, external_id)."""
    if not store.dzen_token:
        logger.warning("Dzen publish skipped - no token configured")
        return False, None
    try:
        result = await dzen_service.publish_article(store.dzen_token, post.content)
    except Exception as e:
        logger.error("Dzen publish exception: %s", e)
        return False, None
    return True, str(result.get("id") or "")


async def _publish_to_rutube(post: Post) -> tuple[bool, str | None]:
    """Publish post to RuTube. Returns (success, external_id)."""
    if not store.rutube_token:
        logger.warning("RuTube publish skipped - no token configured")
        return False, None
    if not post.rutube_video_url:
        logger.error("RuTube publish: video_url is required")
        return False, None
    try:
        result = await rutube_service.publish_video(
            store.rutube_token,
            title=post.yt_title or post.content[:100],
            description=post.yt_description or post.content,
            video_url=post.rutube_video_url,
        )
    except Exception as e:
        logger.error("RuTube publish exception: %s", e)
        return False, None
    return True, str(result.get("id") or "")


async def _publish_single(post: Post, platform: Platform) -> tuple[Platform, bool, str | None]:
    """Publish to a single platform. Returns (platform, success, external_id)."""
    if platform == Platform.TWITTER and store.twitter_access_token:
        ok, ext_id = await _publish_to_twitter(post)
        return platform, ok, ext_id
    if platform == Platform.VK and (store.vk_token or VK_SERVICE_KEY):
        ok, ext_id = await _publish_to_vk(post)
        return platform, ok, ext_id
    if platform == Platform.TELEGRAM and (store.tg_bot_token or TELEGRAM_BOT_TOKEN):
        ok, ext_id = await _publish_to_telegram(post)
        return platform, ok, ext_id
    if platform == Platform.FACEBOOK and store.fb_user_token:
        ok, ext_id = await _publish_to_facebook(post)
        return platform, ok, ext_id
    if platform == Platform.LINKEDIN and store.li_access_token:
        ok, ext_id = await _publish_to_linkedin(post)
        return platform, ok, ext_id
    if platform == Platform.MAX and store.max_bot_token:
        ok, ext_id = await _publish_to_max(post)
        return platform, ok, ext_id
    if platform == Platform.YOUTUBE and store.yt_access_token:
        ok, ext_id = await _publish_to_youtube(post)
        return platform, ok, ext_id
    if platform == Platform.DZEN and store.dzen_token:
        ok, ext_id = await _publish_to_dzen(post)
        return platform, ok, ext_id
    if platform == Platform.RUTUBE and store.rutube_token:
        ok, ext_id = await _publish_to_rutube(post)
        return platform, ok, ext_id
    # No credentials — skip
    logger.warning("Platform %s skipped — no credentials configured", platform.value)
    return platform, False, None


async def simulate_publish(post: Post) -> Post:
    """Publish to social networks concurrently."""
    await ord_service.ensure_ad_marked(post)
    tasks = [_publish_single(post, p) for p in post.platforms]
    outcomes = await asyncio.gather(*tasks)

    published_platforms = []
    for platform, success, ext_id in outcomes:
        if success:
            published_platforms.append(platform)
            if ext_id:
                post.platform_post_ids[platform.value] = ext_id

    if published_platforms:
        post.status = PostStatus.PUBLISHED
        post.published_at = datetime.now()
        # Initialize empty analytics — real stats will be fetched by collector
        post.analytics = [
            PostAnalytics(platform=p, fetched_at=None)
            for p in published_platforms
        ]
        notification_service.send_publish_success(
            post.id, [p.value for p in published_platforms]
        )
    else:
        post.status = PostStatus.FAILED
        notification_service.send_publish_error(post.id, "All platforms failed")

    await store.save_async()
    return post


async def publish_now(post_id: str) -> Post | None:
    """Publish a post immediately (simulated)."""
    post = store.get_post(post_id)
    if not post:
        return None
    return await simulate_publish(post)


async def cancel_scheduled(post_id: str) -> Post | None:
    """Cancel a scheduled post."""
    post = store.get_post(post_id)
    if not post or post.status != PostStatus.SCHEDULED:
        return None
    post.status = PostStatus.DRAFT
    post.scheduled_at = None
    await store.save_async()
    return post


async def reschedule_post(post_id: str, new_time: datetime) -> Post | None:
    """Reschedule a post to a new time. new_time must be in the future."""
    post = store.get_post(post_id)
    if not post or new_time <= datetime.now():
        return None
    post.scheduled_at = new_time
    post.status = PostStatus.SCHEDULED
    await store.save_async()
    return post


def save_post_as_template(post_id: str) -> str | None:
    """Save a post as a user template. Returns template ID."""
    from app.models.enums import TemplateCategory
    from app.models.template import Template

    post = store.get_post(post_id)
    if not post:
        return None

    template = Template(
        id="",
        title=f"Из поста {post.id}",
        content=post.content,
        category=TemplateCategory.CUSTOM,
        platforms=post.platforms,
    )
    created = store.create_template(template)
    return created.id


async def import_historical_posts(
    req: Any,
    *,
    user: Any,
    team_id: str | None,
    project_id: str | None,
) -> HistoricalPostImportResponse:
    """Import published posts from connected social accounts."""
    from app.models.enums import Platform
    from app.models.post import (
        HistoricalImportConnectionRequirement,
        HistoricalPostImportResponse,
    )

    created = 0
    skipped = 0
    imported: list[Post] = []
    warnings: list[str] = []
    required_connections: list[HistoricalImportConnectionRequirement] = []

    for platform in req.platforms:
        if platform == Platform.YOUTUBE:
            if not store.yt_access_token or not store.yt_channel_id:
                required_connections.append(
                    HistoricalImportConnectionRequirement(
                        platform=platform,
                        message="Подключите YouTube-канал для импорта истории",
                        required=["youtube_channel"],
                    )
                )
                continue
            videos = await youtube_service.list_videos(store.yt_access_token, max_results=req.limit)
            for video in videos:
                snippet = video.get("snippet", {})
                post = store.create_post(
                    content=snippet.get("title", "") + "\n\n" + snippet.get("description", ""),
                    platforms=[platform],
                    team_id=team_id,
                    project_id=project_id,
                    created_by_user_id=user.id,
                )
                post.status = PostStatus.PUBLISHED
                post.published_at = datetime.fromisoformat(snippet.get("publishedAt", "").replace("Z", "+00:00")).replace(tzinfo=None)
                post.platform_post_ids = {"youtube": video.get("id", {}).get("videoId", "")}
                imported.append(post)
                created += 1
        elif platform == Platform.TELEGRAM:
            required_connections.append(
                HistoricalImportConnectionRequirement(
                    platform=platform,
                    message="Подключите Telegram-бота для импорта истории",
                    required=["telegram_bot"],
                )
            )
            warnings.append("Telegram не подключён — импорт невозможен")
        elif platform == Platform.INSTAGRAM:
            required_connections.append(
                HistoricalImportConnectionRequirement(
                    platform=platform,
                    message="Подключите Instagram Business аккаунт для импорта истории",
                    required=["instagram_business"],
                )
            )
            warnings.append("Instagram не подключён — импорт невозможен")
        else:
            warnings.append(f"Импорт для {platform.value} пока не поддерживается")

    await store.save_async()
    return HistoricalPostImportResponse(
        created=created,
        skipped=skipped,
        imported=imported,
        warnings=warnings,
        required_connections=required_connections,
    )
