# White-Label AI Curated Social Media Agent – Phase-Wise Implementation Plan

This document outlines the directory structure of our target pure-Python codebase, a structured phase-wise roadmap, and draft unit testing templates to ensure standard Quality Assurance loops in CI/CD.

---

## 📂 1. Target Repository Layout

To maintain high ownership, maintainability, and clean separation of concerns, the Python codebase is organized into modular directories:

```
White-Label AI-social-agent/
├── .devcontainer/
│   └── devcontainer.json       # Configured interpreter scopes with docker-in-docker
├── .github/
│   └── workflows/
│       └── ci.yml               # Automated Ruff checks and Pytest suite
├── agents/                      # Modules representing our high-ownership agents
│   ├── __init__.py
│   ├── crawler_agent.py         # Tavily crawling, RSS parsers & feed ingestion
│   ├── curator_agent.py         # Google Gemini-3.5-flash content synthesizer
│   └── publisher_agent.py       # Discord Webhook & LinkedIn API publishers
├── db/                          # Simple persistence layer containing drafts queue
│   ├── __init__.py
│   └── mock_db.py               # Thread-safe in-memory or SQLite drafts database
├── schemas/                     # Shared Pydantic data schemas for serialization
│   ├── __init__.py
│   └── pydantic_models.py       # SourceArticle, PostDraft, AdminApprovalAction
├── tests/                       # Complete pytest suite verifying agent sub-components
│   ├── __init__.py
│   ├── test_crawler.py
│   ├── test_curator.py
│   └── test_publisher.py
├── Dockerfile                   # Optimized multi-stage container build
├── pyproject.toml               # Unified workspace configuration (uv dependency tree, Ruff)
├── README.md                    # Structured setup, execution guide, and hackathon values
└── main.py                      # FastAPI micro-service routing and administrative endpoints
```

---

## 🚀 2. Phase-Wise Roadmap

The pipeline is implemented sequentially across three core engineering phases:

### Phase 1: Feed Ingestion & SLM pre-filtering (Crawler + Tavily + Fastino)
1. **Config Ingestion**: Define list of target feeds (AI/NLP blogs, Substacks, arXiv paper alerts, Subreddits).
2. **Scraper Service**: Code asynchronous, timeout-safe HTTP fetching tasks inside `crawler_agent.py`.
3. **Pioneer SLM Guard**: Connect crawled posts to Fastino's lightweight extractor. Filter posts lacking genuine scientific NLP/AI value.
4. **Context Grounding**: If the text contains unknown technical vocabulary, trigger a rapid Tavily search query request to gather GitHub README reference context and add it to the scraper payload.

### Phase 2: Gemini Synthesis & Structured Draft Generation (Gemini)
1. **Prompt Design**: Compose strict system instructions emphasizing White-Label AI's community values (casual, scientifically accurate, high clarity, peer-to-peer hobby tone, zero business fluff).
2. **Schema Binding**: Enforce structured outputs by supplying the Pydantic `PostDraft` schema directly to Gemini using the `google-genai` Python SDK.
3. **Draft Storage**: Queue validated draft models inside `db/mock_db.py` with an initial `state` of `pending_review`.

### Phase 3: Administrative Approval & Outbound Delivery (FastAPI Router)
1. **FastAPI Endpoints**: Provision a secure REST interface inside `main.py` allowing human curators to:
   - `GET /api/drafts` - Fetch all drafts pending review.
   - `POST /api/drafts/{id}/action` - Send `AdminApprovalAction` bodies containing explicit approval or custom manual copy edits.
2. **Outbound Dispatcher**: On receiving `approved=True` from an Admin, the `publisher_agent` triggers:
   - Rich embedded webhook payloads targeting target Discord developer rooms.
   - Formatted LinkedIn REST post requests carrying our curated paragraphs and tags.

---

## 🧪 3. Quality Assurance & Offline Testing (Pytest)

To guarantee that code revisions do not break message schemas or parser behaviors, we utilize `pytest` paired with `pytest-asyncio` for asynchronous pipeline evaluation.

### Testing Template: `tests/test_curator.py`
This test validates that our curator agent returns correct models, handles API exceptions gracefully, and maps schemas flawlessly:

```python
import pytest
from unittest.mock import MagicMock, patch
from schemas.pydantic_models import SourceArticle, PostDraft
from agents.curator_agent import generate_curated_draft
from pydantic import HttpUrl

@pytest.mark.asyncio
async def test_generate_curated_draft_success():
    """
    Verifies that the Gemini curation pipeline consumes SourceArticle models
    and yields structurally validated PostDraft shapes.
    """
    # 1. Arrange: Instantiate a mock source article
    test_article = SourceArticle(
        origin="Substack",
        url="https://example.com/nlp-breakthrough",
        title="Modern Cross-lingual Alignment in LLMs",
        content_raw="We propose a new model scaling multilingual translation efficiency without parameters decay.",
        relevance_score=0.95
    )
    
    # Mock entities extracted by the Tier-1 Pioneer SLM
    mock_entities = MagicMock()
    mock_entities.arxiv_ids = ["2301.12345"]
    mock_entities.github_urls = ["https://github.com/example/multilingual-llm"]
    
    # Mock return values for google-genai Client models
    mock_gemini_response = MagicMock()
    # Emulate validated JSON payload representing the curated output
    mock_gemini_response.text = """{
        "theme_title": "Cross-lingual Alignment Speedups",
        "original_sources": ["https://example.com/nlp-breakthrough"],
        "summary_short": "A breakthrough model optimizing multilingual alignment metrics.",
        "discord_copy": "**White-Label AI Digest**\\n\\nNew alignment scaling paradigm! Check out repository: https://github.com/example/multilingual-llm",
        "linkedin_copy": "Fascinating new approach to multilingual scaling. Real-world benchmarks included.",
        "theme_tags": ["NLP", "Multilingual", "LLM"]
    }"""

    # 2. Act: Execute function with mock client
    with patch("agents.curator_agent.initialize_gemini_client") as mock_init:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_gemini_response
        mock_init.return_value = mock_client
        
        result_draft = await generate_curated_draft(test_article.content_raw, mock_entities)
        
        # 3. Assert: Verify structural boundaries
        assert isinstance(result_draft, PostDraft)
        assert result_draft.theme_title == "Cross-lingual Alignment Speedups"
        assert len(result_draft.theme_tags) == 3
        assert "White-Label AI" in result_draft.discord_copy
```

To run lints and execution test suites locally inside the Docker toolbox or through VS Code, execute:
```bash
# Force fast virtual environment synchronization
uv sync

# Run Ruff style checks
uv run ruff check .

# Execute the test runner
uv run pytest
```


## Phase 6: V6 Strict Rewrite Loop & Brand Registration
1. Introduced erify_draft_facts as a strict secondary LLM validation pass.
2. Configured a 3x rewrite loop if facts fail or if Multi-Agent quality judges score < 0.7.
3. Added dynamic Brand Sign-up via POST /api/brands and front-end modals.
4. Restored munichnlp as explicitly the first default user tenant in rands.json.
