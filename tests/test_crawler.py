"""Tests for the Crawler Agent (Phase 1)."""

from __future__ import annotations

import pytest

from schemas.pydantic_models import ContentOrigin, ExtractedEntities, SourceArticle

# ---------------------------------------------------------------------------
# SLM relevance classification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_slm_classify_high_relevance():
    """Articles rich in NLP keywords should score above threshold."""
    from agents.crawler_agent import slm_classify_relevance

    score, entities = await slm_classify_relevance(
        title="Scaling Transformer Language Models with RLHF Alignment",
        content="This paper proposes a novel fine-tuning approach for LLMs "
        "using reinforcement learning from human feedback and "
        "benchmark evaluations on multilingual datasets.",
    )
    assert score >= 0.4, f"Expected high relevance, got {score}"
    assert isinstance(entities, ExtractedEntities)
    assert len(entities.keywords) > 0


@pytest.mark.asyncio
async def test_slm_classify_low_relevance():
    """Off-topic content should score below threshold."""
    from agents.crawler_agent import slm_classify_relevance

    score, _entities = await slm_classify_relevance(
        title="Best Pizza Recipes in Munich",
        content="Here are five amazing pizza places near Marienplatz.",
    )
    assert score < 0.4, f"Expected low relevance, got {score}"


@pytest.mark.asyncio
async def test_slm_extracts_arxiv_ids():
    """arXiv IDs embedded in content should be extracted."""
    from agents.crawler_agent import slm_classify_relevance

    _score, entities = await slm_classify_relevance(
        title="NLP Paper Roundup",
        content="Check out arxiv 2301.12345 and 2405.67890 for transformer details.",
    )
    assert "2301.12345" in entities.arxiv_ids
    assert "2405.67890" in entities.arxiv_ids


# ---------------------------------------------------------------------------
# SourceArticle model validation
# ---------------------------------------------------------------------------


def test_source_article_valid():
    """A well-formed SourceArticle should validate without errors."""
    article = SourceArticle(
        origin=ContentOrigin.substack,
        url="https://example.com/nlp-post",
        title="Modern NLP Techniques",
        content_raw="An overview of recent NLP advances.",
        relevance_score=0.85,
    )
    assert article.title == "Modern NLP Techniques"
    assert article.relevance_score == 0.85
    assert article.origin == ContentOrigin.substack


def test_source_article_relevance_bounds():
    """Relevance score must be clamped to [0, 1]."""
    with pytest.raises(Exception):
        SourceArticle(
            origin=ContentOrigin.blog,
            url="https://example.com/post",
            title="Test",
            content_raw="Body",
            relevance_score=1.5,
        )
