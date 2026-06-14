"""White-label – Persistent SQLite drafts database.

Provides an asyncio-compatible persistence layer for storing and querying
PostDraft objects using aiosqlite. Replaces the in-memory mock_db.
"""

import json
import logging
import uuid
from typing import List, Optional

import aiosqlite
from schemas.pydantic_models import AdminApprovalAction, DraftState, PostDraft

logger = logging.getLogger(__name__)

DB_PATH = "ai_agent.db"


class DraftStore:
    """Async-safe persistent store for curated PostDraft objects."""

    def __init__(self) -> None:
        pass

    async def _init_db(self):
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("DROP TABLE IF EXISTS drafts")
            await db.execute(
                """
                CREATE TABLE drafts (
                    id TEXT PRIMARY KEY,
                    brand_id TEXT,
                    state TEXT,
                    created_at TEXT,
                    data TEXT
                )
                """
            )
            await db.commit()

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    async def save_draft(self, draft: PostDraft) -> PostDraft:
        """Persist a new draft."""
        await self._init_db()
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT OR REPLACE INTO drafts (id, brand_id, state, created_at, data) VALUES (?, ?, ?, ?, ?)",
                (
                    str(draft.draft_id),
                    draft.brand_id,
                    draft.state.value,
                    draft.created_at.isoformat(),
                    draft.model_dump_json(),
                ),
            )
            await db.commit()
        return draft

    async def apply_action(self, action: AdminApprovalAction) -> Optional[PostDraft]:
        """Apply an admin approval/rejection action."""
        draft = await self.get_draft(action.draft_id)
        if draft is None:
            return None

        # Update state
        new_state = DraftState.approved if action.approved else DraftState.rejected
        updates = {"state": new_state}
        if action.edited_discord_copy is not None:
            updates["discord_copy"] = action.edited_discord_copy
        if action.edited_linkedin_copy is not None:
            updates["linkedin_copy"] = action.edited_linkedin_copy
        if action.edited_blog_copy is not None:
            updates["blog_copy"] = action.edited_blog_copy

        updated = draft.model_copy(update=updates)
        await self.save_draft(updated)
        return updated

    async def mark_published(self, draft_id: uuid.UUID) -> Optional[PostDraft]:
        """Transition a draft to the published state."""
        draft = await self.get_draft(draft_id)
        if draft is None:
            return None
        updated = draft.model_copy(update={"state": DraftState.published})
        await self.save_draft(updated)
        return updated

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    async def get_draft(self, draft_id: uuid.UUID) -> Optional[PostDraft]:
        """Retrieve a single draft by ID."""
        await self._init_db()
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT data FROM drafts WHERE id = ?", (str(draft_id),)) as cursor:
                row = await cursor.fetchone()
                if row:
                    return PostDraft.model_validate_json(row[0])
        return None

    async def list_drafts(self, state: Optional[DraftState] = None, brand_id: Optional[str] = None) -> List[PostDraft]:
        """Return all drafts, optionally filtered by state and brand_id."""
        await self._init_db()
        drafts = []
        async with aiosqlite.connect(DB_PATH) as db:
            query = "SELECT data FROM drafts WHERE 1=1"
            params = []
            if state is not None:
                query += " AND state = ?"
                params.append(state.value)
            if brand_id is not None:
                query += " AND brand_id = ?"
                params.append(brand_id)
            query += " ORDER BY created_at DESC"
            
            async with db.execute(query, params) as cursor:
                async for row in cursor:
                    drafts.append(PostDraft.model_validate_json(row[0]))
        return drafts


# Singleton instance used across the application
draft_store = DraftStore()
