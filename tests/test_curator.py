# ruff: noqa: E501
"""Tests for the Curator Agent (Phase 2)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from schemas.pydantic_models import ExtractedEntities, PostDraft

# ---------------------------------------------------------------------------
# Gemini curation – happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_curated_draft_success():
    """Verifies the Gemini pipeline produces a valid PostDraft."""
    from agents.curator_agent import generate_curated_draft

    mock_entities = ExtractedEntities(
        arxiv_ids=["2301.12345"],
        github_urls=["https://github.com/example/multilingual-llm"],
        keywords=["transformer", "multilingual"],
    )

    gemini_payload = {
        "theme_title": "Cross-lingual Alignment Speedups",
        "original_sources": ["https://example.com/nlp-breakthrough"],
        "summary_short": "A breakthrough model optimizing multilingual alignment.",
        "discord_copy": (
            "**Weekly Digest**\n\nNew alignment scaling paradigm! "
            "Check out: https://github.com/example/multilingual-llm"
        ),
        "linkedin_copy": (
            "Fascinating new approach to multilingual scaling. "
            "Real-world benchmarks included."
        ),
        "blog_copy": "This is a detailed blog post about multilingual scaling.",
        "theme_tags": ["NLP", "Multilingual", "LLM"],
        "social_appeal_score": 0.85,
        "appeal_feedback": "Great hooks and formatting.",
        "flashcard_question": "What is the primary advantage of RoPE?",
        "flashcard_answer": "Rotary Position Embedding preserves relative distances.",
        "short_video_script": ["Hook: Alignment is slow", "Context: New scaling", "Value: 10x speed", "CTA: Read more"]
    }

    mock_response = MagicMock()
    mock_response.text = json.dumps(gemini_payload)
    mock_response.parsed = PostDraft(**gemini_payload)

    with patch("agents.curator_agent.initialize_gemini_client") as mock_init:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_init.return_value = mock_client

        draft = await generate_curated_draft(
            article_content="We propose a new model scaling multilingual "
            "translation efficiency without parameter decay.",
            entities=mock_entities,
            sources=["https://example.com/nlp-breakthrough"],
        )

        assert isinstance(draft, PostDraft)
        assert draft.theme_title == "Cross-lingual Alignment Speedups"
        assert len(draft.theme_tags) == 3
        assert "Digest" in draft.discord_copy
        assert draft.social_appeal_score == 0.85
        assert draft.appeal_feedback == "Great hooks and formatting."
        assert draft.flashcard_question == "What is the primary advantage of RoPE?"
        assert draft.flashcard_answer == "Rotary Position Embedding preserves relative distances."
        assert len(draft.short_video_script) == 4
        assert draft.short_video_script[0] == "Hook: Alignment is slow"


# ---------------------------------------------------------------------------
# Gemini curation – JSON wrapped in code fences
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_curated_draft_strips_code_fences():
    """Gemini sometimes wraps JSON in ```json fences; we must handle it."""
    from agents.curator_agent import generate_curated_draft

    payload = {
        "theme_title": "Test Title",
        "original_sources": [],
        "summary_short": "Summary.",
        "discord_copy": "Discord text",
        "linkedin_copy": "LinkedIn text",
        "blog_copy": "Blog text",
        "theme_tags": ["AI"],
        "social_appeal_score": 0.9,
        "appeal_feedback": "Perfect hook.",
    }

    fenced = f"```json\n{json.dumps(payload)}\n```"
    mock_response = MagicMock()
    mock_response.text = fenced
    mock_response.parsed = PostDraft(**payload)

    with patch("agents.curator_agent.initialize_gemini_client") as mock_init:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_init.return_value = mock_client

        draft = await generate_curated_draft("Some content")
        assert draft.theme_title == "Test Title"


# ---------------------------------------------------------------------------
# Missing API key
# ---------------------------------------------------------------------------


def test_initialize_gemini_client_no_key():
    """Should raise RuntimeError when GEMINI_API_KEY is empty."""
    from agents.curator_agent import initialize_gemini_client

    with patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
        # Force module-level constant to empty
        import agents.curator_agent as mod

        original = mod.GEMINI_API_KEY
        mod.GEMINI_API_KEY = ""
        try:
            with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
                initialize_gemini_client()
        finally:
            mod.GEMINI_API_KEY = original


@pytest.mark.asyncio
async def test_cluster_articles_success():
    """Verify that cluster_articles groups related articles based on indices returned by Gemini."""
    from agents.curator_agent import cluster_articles
    from schemas.pydantic_models import ContentOrigin, SourceArticle

    articles = [
        SourceArticle(
            origin=ContentOrigin.blog,
            url="https://example.com/art1",
            title="Topic 1 - Part 1",
            content_raw="Content on first model scaling",
            relevance_score=0.8,
        ),
        SourceArticle(
            origin=ContentOrigin.reddit,
            url="https://example.com/art2",
            title="Topic 2 - Part 1",
            content_raw="Content on something completely different",
            relevance_score=0.8,
        ),
        SourceArticle(
            origin=ContentOrigin.substack,
            url="https://example.com/art3",
            title="Topic 1 - Part 2",
            content_raw="More content on model scaling translation",
            relevance_score=0.8,
        ),
    ]

    # Emulate Gemini returning clusters of indices: [[0, 2], [1]]
    mock_response = MagicMock()
    mock_response.text = "[[0, 2], [1]]"

    with patch("agents.curator_agent.initialize_gemini_client") as mock_init:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_init.return_value = mock_client

        clusters = await cluster_articles(articles)
        assert len(clusters) == 2
        # Verify cluster 0 contains article 0 and 2
        assert len(clusters[0]) == 2
        assert clusters[0][0].title == "Topic 1 - Part 1"
        assert clusters[0][1].title == "Topic 1 - Part 2"
        # Verify cluster 1 contains article 1
        assert len(clusters[1]) == 1
        assert clusters[1][0].title == "Topic 2 - Part 1"


@pytest.mark.asyncio
async def test_refine_draft_success():
    """Verify that refine_draft_with_instruction calls Gemini and updates the draft successfully."""
    from agents.curator_agent import refine_draft_with_instruction
    from schemas.pydantic_models import PostDraft

    original_draft = PostDraft(
        theme_title="Original Title",
        summary_short="Original Summary",
        discord_copy="Original Discord",
        linkedin_copy="Original LinkedIn",
        blog_copy="Original Blog",
        theme_tags=["OriginalTag"],
        social_appeal_score=0.5,
        appeal_feedback="Initial feedback.",
    )

    refined_payload = {
        "theme_title": "Refined Title",
        "summary_short": "Refined Summary",
        "discord_copy": "Refined Discord Copy",
        "linkedin_copy": "Refined LinkedIn Copy",
        "blog_copy": "Refined Blog Copy",
        "theme_tags": ["RefinedTag"],
        "social_appeal_score": 0.9,
        "appeal_feedback": "Much improved!",
    }

    mock_response = MagicMock()
    mock_response.text = json.dumps(refined_payload)
    mock_response.parsed = PostDraft(**refined_payload)

    with patch("agents.curator_agent.initialize_gemini_client") as mock_init:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_init.return_value = mock_client

        updated = await refine_draft_with_instruction(original_draft, "make it better")

        assert isinstance(updated, PostDraft)
        assert updated.theme_title == "Refined Title"
        assert updated.summary_short == "Refined Summary"
        assert updated.discord_copy == "Refined Discord Copy"
        assert updated.linkedin_copy == "Refined LinkedIn Copy"
        assert updated.blog_copy == "Refined Blog Copy"
        assert updated.social_appeal_score == 0.9
        assert updated.appeal_feedback == "Much improved!"
