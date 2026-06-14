# ruff: noqa: E501
"""MunichNLP Social Agent – Shared Pydantic V2 Schemas.

These schemas enforce absolute structural safety on agent dialogue,
parsed sources, and admin approval states.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class DraftState(str, Enum):
    """Lifecycle states for a curated post draft."""

    pending_review = "pending_review"
    approved = "approved"
    rejected = "rejected"
    published = "published"


class ContentOrigin(str, Enum):
    """Recognised content origin categories."""

    substack = "Substack"
    twitter = "Twitter"
    reddit = "Reddit"
    arxiv = "arXiv"
    blog = "Blog"
    youtube = "YouTube"
    github = "GitHub"
    other = "Other"


# ---------------------------------------------------------------------------
# Core Data Models
# ---------------------------------------------------------------------------


class SourceArticle(BaseModel):
    """A single scraped content item from any feed source."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    brand_id: str = Field(default="default", description="The tenant/brand this article belongs to")
    origin: ContentOrigin = Field(
        ..., description="E.g., Substack, Twitter, YouTube, Reddit, Blog"
    )
    url: HttpUrl
    title: str = Field(..., min_length=1, max_length=500)
    author: Optional[str] = None
    image_url: Optional[HttpUrl] = None
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    content_raw: str = Field(
        ..., description="Full raw text body of the scraped article"
    )
    relevance_score: float = Field(
        default=0.0, ge=0.0, le=1.0, description="SLM-assigned relevance [0-1]"
    )


class ExtractedEntities(BaseModel):
    """Lightweight entity extraction result from the Tier-1 SLM gate."""

    arxiv_ids: List[str] = Field(default_factory=list)
    github_urls: List[HttpUrl] = Field(default_factory=list)
    speaker_names: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)


class PostDraft(BaseModel):
    """A curated post draft ready for human review."""

    draft_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    brand_id: str = Field(default="default", description="The tenant/brand this draft belongs to")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    state: DraftState = Field(default=DraftState.pending_review)
    theme_title: str = Field(..., description="Headline summarising the grouped topic")
    original_sources: List[HttpUrl] = Field(default_factory=list)
    summary_short: str = Field(..., description="Abstract of the aggregated articles")
    discord_copy: str = Field(
        ..., description="Formatted copy with Discord markdown tags (Variant A)"
    )
    discord_copy_b: Optional[str] = Field(
        default=None, description="Formatted copy with Discord markdown tags (Variant B)"
    )
    linkedin_copy: str = Field(
        ..., description="Polished, casual-professional LinkedIn copy (Variant A)"
    )
    linkedin_copy_b: Optional[str] = Field(
        default=None, description="Polished, casual-professional LinkedIn copy (Variant B)"
    )
    blog_copy: Optional[str] = Field(
        default=None, description="Longer, structured blog post or article copy"
    )
    theme_tags: List[str] = Field(default_factory=list)
    cover_image_url: Optional[HttpUrl] = None
    social_appeal_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Evaluated score for social media engagement appeal",
    )
    appeal_feedback: Optional[str] = Field(
        default=None,
        description="Suggestions for improving social appeal or explanation of the score",
    )
    flashcard_question: Optional[str] = Field(
        default=None,
        description="Optional AI trivia question extracted for interactive flashcard posts"
    )
    flashcard_answer: Optional[str] = Field(
        default=None,
        description="Optional AI trivia answer for interactive flashcard posts"
    )
    short_video_script: Optional[List[str]] = Field(
        default=None,
        description="Optional 4-line script for a Short-Form Video (TikTok/Reels)"
    )
    generated_video_url: Optional[HttpUrl] = Field(
        default=None,
        description="The actual generated video URL from the publisher agent"
    )


class AdminApprovalAction(BaseModel):
    """Payload sent by a human admin to approve or reject a draft."""

    draft_id: uuid.UUID
    brand_id: str = Field(default="default", description="The tenant/brand performing the approval")
    approver_username: str
    approved: bool
    edited_discord_copy: Optional[str] = None
    edited_linkedin_copy: Optional[str] = None
    edited_blog_copy: Optional[str] = None
    edited_cover_image_url: Optional[HttpUrl] = None
    feedback_notes: Optional[str] = None
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class FeedRecommendation(BaseModel):
    label: str
    url: str

class FeedRecommendations(BaseModel):
    feeds: List[FeedRecommendation]
