"""White-label – Thread-safe in-memory drafts database.

Provides a lightweight, asyncio-compatible persistence layer for storing
and querying PostDraft objects.  Designed for hackathon speed; swap the
backend for SQLite/Postgres in production by implementing the same
DraftStore protocol.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import List, Optional

from schemas.pydantic_models import AdminApprovalAction, DraftState, PostDraft


class DraftStore:
    """Async-safe in-memory store for curated PostDraft objects."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._drafts: dict[uuid.UUID, PostDraft] = {}

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    async def save_draft(self, draft: PostDraft) -> PostDraft:
        """Persist a new draft. Returns the saved draft."""
        async with self._lock:
            self._drafts[draft.draft_id] = draft
        return draft

    async def apply_action(self, action: AdminApprovalAction) -> Optional[PostDraft]:
        """Apply an admin approval/rejection action to an existing draft.

        Returns the updated draft, or ``None`` if the draft_id was not found.
        """
        async with self._lock:
            draft = self._drafts.get(action.draft_id)
            if draft is None:
                return None

            # Update state
            new_state = DraftState.approved if action.approved else DraftState.rejected

            # Build update dict – only override copy fields when edits are
            # explicitly provided by the admin.
            updates: dict = {"state": new_state}
            if action.edited_discord_copy is not None:
                updates["discord_copy"] = action.edited_discord_copy
            if action.edited_linkedin_copy is not None:
                updates["linkedin_copy"] = action.edited_linkedin_copy
            if action.edited_blog_copy is not None:
                updates["blog_copy"] = action.edited_blog_copy
            if action.edited_cover_image_url is not None:
                updates["cover_image_url"] = action.edited_cover_image_url

            updated = draft.model_copy(update=updates)
            self._drafts[action.draft_id] = updated
            return updated

    async def mark_published(self, draft_id: uuid.UUID, generated_video_url: Optional[str] = None) -> Optional[PostDraft]:
        """Transition a draft to the ``published`` state."""
        async with self._lock:
            if draft_id in self._drafts:
                updates = {"state": DraftState.published}
                if generated_video_url:
                    updates["generated_video_url"] = generated_video_url
                draft = self._drafts[draft_id].model_copy(update=updates)
                self._drafts[draft_id] = draft
                return draft
            return None

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    async def get_draft(self, draft_id: uuid.UUID) -> Optional[PostDraft]:
        """Retrieve a single draft by ID."""
        async with self._lock:
            return self._drafts.get(draft_id)

    async def list_drafts(self, state: Optional[DraftState] = None) -> List[PostDraft]:
        """Return all drafts, optionally filtered by state."""
        async with self._lock:
            drafts = list(self._drafts.values())
        if state is not None:
            drafts = [d for d in drafts if d.state == state]
        # Most recent first
        drafts.sort(key=lambda d: d.created_at, reverse=True)
        return drafts


# Singleton instance used across the application
draft_store = DraftStore()
