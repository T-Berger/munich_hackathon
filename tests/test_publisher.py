"""Tests for the Publisher Agent (Phase 3) and DraftStore."""

from __future__ import annotations

import uuid

import pytest

from db.mock_db import DraftStore
from schemas.pydantic_models import (
    AdminApprovalAction,
    DraftState,
    PostDraft,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_draft(**overrides) -> PostDraft:
    """Create a minimal valid PostDraft for testing."""
    defaults = {
        "theme_title": "Test Digest",
        "summary_short": "A test summary.",
        "discord_copy": "**MunichNLP** test post",
        "linkedin_copy": "Test LinkedIn post.",
        "theme_tags": ["test"],
    }
    defaults.update(overrides)
    return PostDraft(**defaults)


# ---------------------------------------------------------------------------
# DraftStore CRUD
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_save_and_retrieve_draft():
    """Save a draft and retrieve it by ID."""
    store = DraftStore()
    draft = _make_draft()
    await store.save_draft(draft)
    fetched = await store.get_draft(draft.draft_id)
    assert fetched is not None
    assert fetched.draft_id == draft.draft_id
    assert fetched.theme_title == "Test Digest"


@pytest.mark.asyncio
async def test_list_drafts_filter_by_state():
    """Listing drafts should respect state filter."""
    store = DraftStore()
    pending = _make_draft(theme_title="Pending One")
    await store.save_draft(pending)

    approved = _make_draft(theme_title="Approved One", state=DraftState.approved)
    await store.save_draft(approved)

    pending_list = await store.list_drafts(state=DraftState.pending_review)
    assert len(pending_list) == 1
    assert pending_list[0].theme_title == "Pending One"


@pytest.mark.asyncio
async def test_apply_approval_action():
    """Approving a draft should update its state."""
    store = DraftStore()
    draft = _make_draft()
    await store.save_draft(draft)

    action = AdminApprovalAction(
        draft_id=draft.draft_id,
        approver_username="admin",
        approved=True,
    )
    updated = await store.apply_action(action)
    assert updated is not None
    assert updated.state == DraftState.approved


@pytest.mark.asyncio
async def test_apply_rejection_action():
    """Rejecting a draft should set state to rejected."""
    store = DraftStore()
    draft = _make_draft()
    await store.save_draft(draft)

    action = AdminApprovalAction(
        draft_id=draft.draft_id,
        approver_username="reviewer",
        approved=False,
        feedback_notes="Off-topic for MunichNLP.",
    )
    updated = await store.apply_action(action)
    assert updated is not None
    assert updated.state == DraftState.rejected


@pytest.mark.asyncio
async def test_apply_action_with_edits():
    """Admin can provide edited copy during approval."""
    store = DraftStore()
    draft = _make_draft()
    await store.save_draft(draft)

    new_discord = "**Edited** Discord copy"
    action = AdminApprovalAction(
        draft_id=draft.draft_id,
        approver_username="admin",
        approved=True,
        edited_discord_copy=new_discord,
    )
    updated = await store.apply_action(action)
    assert updated is not None
    assert updated.discord_copy == new_discord


@pytest.mark.asyncio
async def test_apply_action_nonexistent_draft():
    """Applying an action to a missing draft returns None."""
    store = DraftStore()
    action = AdminApprovalAction(
        draft_id=uuid.uuid4(),
        approver_username="admin",
        approved=True,
    )
    result = await store.apply_action(action)
    assert result is None


@pytest.mark.asyncio
async def test_mark_published():
    """mark_published should transition state."""
    store = DraftStore()
    draft = _make_draft()
    await store.save_draft(draft)
    updated = await store.mark_published(draft.draft_id)
    assert updated is not None
    assert updated.state == DraftState.published
