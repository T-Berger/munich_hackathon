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

import os
import logging

logger = logging.getLogger(__name__)

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)
GLOBAL_DB = os.path.join(DATA_DIR, "global_routing.db")

class DraftStore:
    """Async-safe persistent store with strict Multi-Tenant DB isolation."""

    def __init__(self) -> None:
        pass

    async def _init_global(self):
        async with aiosqlite.connect(GLOBAL_DB) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS draft_routing (
                    draft_id TEXT PRIMARY KEY,
                    brand_id TEXT
                )
                """
            )
            await db.commit()

    async def _init_tenant(self, brand_id: str):
        db_path = os.path.join(DATA_DIR, f"tenant_{brand_id}.db")
        async with aiosqlite.connect(db_path) as db:
            # Only create table if not exists, do not DROP it!
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS drafts (
                    id TEXT PRIMARY KEY,
                    state TEXT,
                    created_at TEXT,
                    data TEXT
                )
                """
            )
            await db.commit()

    async def _get_brand_for_draft(self, draft_id: str) -> Optional[str]:
        await self._init_global()
        async with aiosqlite.connect(GLOBAL_DB) as db:
            async with db.execute("SELECT brand_id FROM draft_routing WHERE draft_id = ?", (draft_id,)) as cursor:
                row = await cursor.fetchone()
                return row[0] if row else None

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    async def save_draft(self, draft: PostDraft) -> PostDraft:
        """Persist a new draft in isolated tenant DB."""
        brand_id = draft.brand_id or "default"
        await self._init_global()
        await self._init_tenant(brand_id)
        
        # 1. Save routing info
        async with aiosqlite.connect(GLOBAL_DB) as db:
            await db.execute(
                "INSERT OR IGNORE INTO draft_routing (draft_id, brand_id) VALUES (?, ?)",
                (str(draft.draft_id), brand_id)
            )
            await db.commit()
            
        # 2. Save actual data in isolated tenant schema
        db_path = os.path.join(DATA_DIR, f"tenant_{brand_id}.db")
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO drafts (id, state, created_at, data) VALUES (?, ?, ?, ?)",
                (
                    str(draft.draft_id),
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

        new_state = DraftState.approved if action.approved else DraftState.rejected
        updates = {"state": new_state}
        if action.edited_discord_copy is not None:
            updates["discord_copy"] = action.edited_discord_copy
        if action.edited_linkedin_copy is not None:
            updates["linkedin_copy"] = action.edited_linkedin_copy
        if action.edited_blog_copy is not None:
            updates["blog_copy"] = action.edited_blog_copy
        if action.edited_cover_image_url is not None:
            updates["cover_image_url"] = action.edited_cover_image_url

        updated = draft.model_copy(update=updates)
        await self.save_draft(updated)
        return updated

    async def mark_published(self, draft_id: uuid.UUID, generated_video_url: Optional[str] = None) -> Optional[PostDraft]:
        """Transition a draft to the published state."""
        draft = await self.get_draft(draft_id)
        if draft is None:
            return None
        updates = {"state": DraftState.published}
        if generated_video_url:
            updates["generated_video_url"] = generated_video_url
        updated = draft.model_copy(update=updates)
        await self.save_draft(updated)
        return updated

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    async def get_draft(self, draft_id: uuid.UUID) -> Optional[PostDraft]:
        """Retrieve a single draft by ID by resolving its tenant."""
        brand_id = await self._get_brand_for_draft(str(draft_id))
        if not brand_id:
            return None
            
        db_path = os.path.join(DATA_DIR, f"tenant_{brand_id}.db")
        if not os.path.exists(db_path):
            return None
            
        await self._init_tenant(brand_id)
        async with aiosqlite.connect(db_path) as db:
            async with db.execute("SELECT data FROM drafts WHERE id = ?", (str(draft_id),)) as cursor:
                row = await cursor.fetchone()
                if row:
                    return PostDraft.model_validate_json(row[0])
        return None

    async def list_drafts(self, state: Optional[DraftState] = None, brand_id: Optional[str] = None) -> List[PostDraft]:
        """Return all drafts. Scans all tenant DBs if brand_id is not specified."""
        drafts = []
        
        # If specific brand, just read that DB
        target_brands = [brand_id] if brand_id else []
        
        # If no brand specified, scan global routing for active tenants
        if not brand_id:
            await self._init_global()
            async with aiosqlite.connect(GLOBAL_DB) as db:
                async with db.execute("SELECT DISTINCT brand_id FROM draft_routing") as cursor:
                    rows = await cursor.fetchall()
                    target_brands = [row[0] for row in rows]
                    
        for b_id in target_brands:
            db_path = os.path.join(DATA_DIR, f"tenant_{b_id}.db")
            if not os.path.exists(db_path):
                continue
                
            await self._init_tenant(b_id)
            async with aiosqlite.connect(db_path) as db:
                query = "SELECT data FROM drafts WHERE 1=1"
                params = []
                if state is not None:
                    query += " AND state = ?"
                    params.append(state.value)
                query += " ORDER BY created_at DESC"
                
                async with db.execute(query, params) as cursor:
                    async for row in cursor:
                        drafts.append(PostDraft.model_validate_json(row[0]))
        return drafts


# Singleton instance used across the application
draft_store = DraftStore()
