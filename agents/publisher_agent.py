"""MunichNLP – Outbound Delivery Agent (Publisher).

Phase 3 of the pipeline.  Dispatches approved ``PostDraft`` objects to
Discord (via webhook) and LinkedIn (via REST API).  Only fires when an
``AdminApprovalAction`` with ``approved=True`` has been applied.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from schemas.pydantic_models import PostDraft

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "")
LINKEDIN_ACCESS_TOKEN: str = os.getenv("LINKEDIN_ACCESS_TOKEN", "")
LINKEDIN_ORG_URN: str = os.getenv("LINKEDIN_ORG_URN", "urn:li:organization:000000")
DEVTO_API_KEY: str = os.getenv("DEVTO_API_KEY", "")
MEDIUM_INTEGRATION_TOKEN: str = os.getenv("MEDIUM_INTEGRATION_TOKEN", "")


# ---------------------------------------------------------------------------
# Discord Webhook publisher
# ---------------------------------------------------------------------------


async def publish_to_discord(draft: PostDraft) -> Dict[str, Any]:
    """Send a rich embed to the MunichNLP Discord channel.

    Returns a dict with ``success`` bool and optional ``error`` message.
    """
    if not DISCORD_WEBHOOK_URL:
        logger.warning("DISCORD_WEBHOOK_URL not set – skipping Discord publish.")
        return {"success": False, "error": "Webhook URL not configured"}

    embed: Dict[str, Any] = {
        "title": f"📰 {draft.theme_title}",
        "description": draft.discord_copy,
        "color": 0x5865F2,  # Discord blurple
        "fields": [
            {
                "name": "🏷️ Tags",
                "value": ", ".join(draft.theme_tags) if draft.theme_tags else "–",
                "inline": True,
            },
            {
                "name": "🔗 Sources",
                "value": (
                    "\n".join(str(s) for s in draft.original_sources[:5])
                    if draft.original_sources
                    else "–"
                ),
                "inline": False,
            },
        ],
        "footer": {
            "text": "MunichNLP Curated Agent • Automated with 💙",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if draft.cover_image_url:
        embed["image"] = {"url": str(draft.cover_image_url)}

    payload = {
        "username": "MunichNLP Bot",
        "embeds": [embed],
    }

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                DISCORD_WEBHOOK_URL,
                json=payload,
                timeout=10.0,
            )
            resp.raise_for_status()
            logger.info("Discord publish succeeded for draft %s", draft.draft_id)
            return {"success": True}
    except httpx.HTTPError as exc:
        logger.error("Discord publish failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# LinkedIn REST publisher
# ---------------------------------------------------------------------------


async def publish_to_linkedin(
    draft: PostDraft,
    *,
    access_token: Optional[str] = None,
    org_urn: Optional[str] = None,
) -> Dict[str, Any]:
    """Publish a curated post to LinkedIn via the REST API.

    Returns a dict with ``success`` bool and optional ``error`` message.
    """
    token = access_token or LINKEDIN_ACCESS_TOKEN
    urn = org_urn or LINKEDIN_ORG_URN

    if not token:
        logger.warning("LINKEDIN_ACCESS_TOKEN not set – skipping LinkedIn publish.")
        return {"success": False, "error": "Access token not configured"}

    # Build LinkedIn UGC post payload
    share_content: Dict[str, Any] = {
        "shareCommentary": {
            "text": draft.linkedin_copy,
        },
        "shareMediaCategory": "NONE",
    }

    if draft.cover_image_url:
        share_content["shareMediaCategory"] = "IMAGE"
        share_content["media"] = [
            {
                "status": "READY",
                "originalUrl": str(draft.cover_image_url),
                "title": {"text": draft.theme_title},
            }
        ]

    ugc_payload: Dict[str, Any] = {
        "author": urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {"com.linkedin.ugc.ShareContent": share_content},
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
        },
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://api.linkedin.com/v2/ugcPosts",
                json=ugc_payload,
                headers=headers,
                timeout=15.0,
            )
            resp.raise_for_status()
            logger.info("LinkedIn publish succeeded for draft %s", draft.draft_id)
            return {"success": True, "linkedin_id": resp.json().get("id")}
    except httpx.HTTPStatusError as exc:
        err_text = exc.response.text
        logger.error("LinkedIn publish failed with status %s: %s", exc.response.status_code, err_text)
        return {"success": False, "error": f"HTTP {exc.response.status_code}: {err_text}"}
    except httpx.RequestError as exc:
        logger.error("LinkedIn request failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Dev.to publisher
# ---------------------------------------------------------------------------


async def publish_to_devto(draft: PostDraft) -> Dict[str, Any]:
    """Publish the long-form blog copy to Dev.to."""
    if not DEVTO_API_KEY:
        logger.info("DEVTO_API_KEY not set – skipping Dev.to publish.")
        return {"success": False, "error": "API key not configured"}
    if not draft.blog_copy:
        return {"success": False, "error": "No blog copy generated"}

    # Include cover image in markdown if available
    content_md = draft.blog_copy
    if draft.cover_image_url:
        content_md = f"![Cover Image]({draft.cover_image_url})\n\n" + content_md

    payload = {
        "article": {
            "title": draft.theme_title,
            "body_markdown": content_md,
            "published": True,
            "tags": [t.replace(" ", "").lower() for t in draft.theme_tags[:4]],
        }
    }
    
    headers = {
        "api-key": DEVTO_API_KEY,
        "Content-Type": "application/json",
    }
    
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://dev.to/api/articles", json=payload, headers=headers, timeout=15.0)
            resp.raise_for_status()
            logger.info("Dev.to publish succeeded for draft %s", draft.draft_id)
            return {"success": True, "url": resp.json().get("url")}
    except httpx.HTTPError as exc:
        logger.error("Dev.to publish failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Medium publisher
# ---------------------------------------------------------------------------


async def publish_to_medium(draft: PostDraft) -> Dict[str, Any]:
    """Publish the long-form blog copy to Medium."""
    if not MEDIUM_INTEGRATION_TOKEN:
        logger.info("MEDIUM_INTEGRATION_TOKEN not set – skipping Medium publish.")
        return {"success": False, "error": "Token not configured"}
    if not draft.blog_copy:
        return {"success": False, "error": "No blog copy generated"}

    headers = {
        "Authorization": f"Bearer {MEDIUM_INTEGRATION_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    
    try:
        async with httpx.AsyncClient() as client:
            # First, fetch the user ID
            me_resp = await client.get("https://api.medium.com/v1/me", headers=headers, timeout=10.0)
            me_resp.raise_for_status()
            author_id = me_resp.json().get("data", {}).get("id")
            
            if not author_id:
                return {"success": False, "error": "Could not fetch Medium Author ID"}

            # Prepare content
            content_md = draft.blog_copy
            if draft.cover_image_url:
                content_md = f"![Cover Image]({draft.cover_image_url})\n\n" + content_md

            payload = {
                "title": draft.theme_title,
                "contentFormat": "markdown",
                "content": content_md,
                "tags": [t.replace(" ", "") for t in draft.theme_tags[:5]],
                "publishStatus": "public",
            }

            resp = await client.post(f"https://api.medium.com/v1/users/{author_id}/posts", json=payload, headers=headers, timeout=15.0)
            resp.raise_for_status()
            logger.info("Medium publish succeeded for draft %s", draft.draft_id)
            return {"success": True, "url": resp.json().get("data", {}).get("url")}
    except httpx.HTTPError as exc:
        logger.error("Medium publish failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Unified dispatch
# ---------------------------------------------------------------------------


async def dispatch_approved_draft(draft: PostDraft) -> Dict[str, Any]:
    """Publish an approved draft to all configured channels.

    Returns a report dict with per-channel results.
    """
    results: Dict[str, Any] = {
        "draft_id": str(draft.draft_id),
        "theme_title": draft.theme_title,
        "channels": {},
    }

    discord_result = await publish_to_discord(draft)
    results["channels"]["discord"] = discord_result

    linkedin_result = await publish_to_linkedin(draft)
    results["channels"]["linkedin"] = linkedin_result

    devto_result = await publish_to_devto(draft)
    if devto_result.get("success") or DEVTO_API_KEY:
        results["channels"]["devto"] = devto_result

    medium_result = await publish_to_medium(draft)
    if medium_result.get("success") or MEDIUM_INTEGRATION_TOKEN:
        results["channels"]["medium"] = medium_result

    all_ok = all(ch.get("success") for ch in results["channels"].values())
    results["all_published"] = all_ok

    if all_ok:
        logger.info("All channels published for draft %s", draft.draft_id)
    else:
        logger.warning(
            "Partial publish for draft %s: %s",
            draft.draft_id,
            results["channels"],
        )

    return results
