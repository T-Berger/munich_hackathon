# Munich NLP - Curated Social Media Agent Specification

Welcome to the official **White-Label AI Curated Social Media Agent Specification (HACKATHON_SPEC.md)**. This document serves as the ground-truth blueprint for our multi-agent pipeline as we build a production-ready, pure-Python orchestration harness.

---

## 🏆 Hackathon Context & Mission

- **Event**: {Tech: Europe} Munich AI Hackathon
- **Target Track**: Atira – Agent and Human Orchestration
- **Community Partner**: White-Label AI (Founded May 2022, 1,000+ members across Discord, LinkedIn, and Meetup)
- **High-Ownership Goal**: Assist the White-Label AI Orga Team by automating the "Social Media Content Curator" role. The agent aggregates top-quality, science-oriented news, papers, blogs, Substacks, Twitter/X, and Reddit posts, processes them using generative AI intelligence, and publishes summaries to Discord and LinkedIn *only after* a human admin reviews and approves the post.

### 📐 Pure Python Stack Mandates

1. **100% Python-based Core**: No JS/TS in the target codebase. Powered by FastAPI for async servers and service routers.
2. **Modern Dependency Engine**: Managed via `astral-sh/uv` to ensure ultra-fast, virtual-env syncs and precise lock stability.
3. **Pristine Workspace Linting**: Powered by Ruff (`ruff check` and `ruff format`) for instant check compliance.
4. **Asynchronous Type Safety**: Backed by Pydantic V2 models enforcing message payload validation and queue states.
5. **Portable Sandboxing**: Fully validated using a lightweight `Dockerfile` and a VS Code `.devcontainer/devcontainer.json` environment with Docker-in-Docker functionality.
6. **Continuous Integration**: GitHub Actions configuration (`.github/workflows/ci.yml`) runs lints and unit tests automatically on push.

---

## 🏗️ Multi-Agent System Architecture Blueprint

This asynchronous Python layout flows from multi-channel content scraping, to LLM-guided synthesis, to an interactive Telegram/JSON admin approval bridge:

```
                                  ┌────────────────────────────┐
                                  │      Human Operator        │
                                  │ (Admin Web Dashboard/Slack) │
                                  └─────────────▲──────────────┘
                                                │ (Pydantic Approval Payload)
                                                ▼
┌──────────────────┐  ┌────────────────────────────┐  ┌──────────────────┐
│   CrawlerAgent   │─►│     OrchestratorEngine     │◄─│   CuratorAgent   │
│ (Tavily/RSS/API) │  │  (FastAPI Async Queue)    │  │  (Gemini Brain)  │
└────────┬─────────┘  └─────────────┬──────────────┘  └────────┬─────────┘
         │                          │                          │
         ▼                          ▼                          ▼
   [Tavily Client]         [Pydantic Message Validation]   [google-genai SDK]
         │                          │                          │
         │                          │                          │
 [Playwright Fallback]      [brands.json Identity Router]      │
         │                          │                          │
         └──────────────────────────┼──────────────────────────┘
                                    ▼
                      ┌────────────────────────────┐
                      │    Outbound Dispatchers    │
                      │  (LinkedIn & Discord APIs) │
                      └────────────────────────────┘
```

---

## 📋 Pydantic Communication Schemas

We enforce absolute structural safety on agent dialogue, parsed sources, and admin approval states using Pydantic V2:

```python
from pydantic import BaseModel, Field, HttpUrl
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

class SourceArticle(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    origin: str = Field(..., description="E.g., Substack, Twitter, Youtube, Reddit, Blog")
    url: HttpUrl
    title: str
    author: Optional[str] = list
    scraped_at: datetime = Field(default_factory=datetime.utcnow)
    content_raw: str
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)

class PostDraft(BaseModel):
    draft_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    original_sources: List[HttpUrl] = []
    summary_short: str = Field(..., description="Abstract of the aggregated articles")
    discord_copy: str = Field(..., description="Formatted copy with discord markdown tags")
    linkedin_copy: str = Field(..., description="CONCISE LinkedIn nutshell post copy")
    blog_copy: Optional[str] = Field(default=None, description="Detailed, structured blog post/article copy")
    theme_tags: List[str] = []
    flashcard_question: Optional[str] = None
    flashcard_answer: Optional[str] = None
    short_video_script: Optional[List[str]] = None

class AdminApprovalAction(BaseModel):
    draft_id: uuid.UUID
    approver_username: str
    approved: bool
    edited_discord_copy: Optional[str] = None
    edited_linkedin_copy: Optional[str] = None
    edited_blog_copy: Optional[str] = None
    feedback_notes: Optional[str] = None
    decided_at: datetime = Field(default_factory=datetime.utcnow)
```

---

## 🤖 Detailed Agent Profiles

### Agent 1: Feed Crawler Agent (`crawler_agent`)
- **Role**: Continuously crawls designated White-Label AI sources (RSS feeds and trending reddit subreddits), and runs dynamic Tavily searches.
- **Required Tools**: `tavily-python` Search API, custom RSS parsers, Pioneer/Fastino structured SLM extraction, `Playwright` for headless browsing.
- **Workflow**: Retrieves raw inputs, runs sub-second structured entity extraction using Pioneer GLiNER2. If APIs or feeds block requests (403 Forbidden), it automatically falls back to mimicking human behavior via a Playwright Chromium headless browser to bypass basic anti-bot limits. Writes validated `SourceArticle` structures.
- **Human Handover Checkpoint**: Triggers error alerts to the system admin if target feeds are blocked or rate limits require credential rotating.

### Agent 2: AI Summarist & Copywriter Agent (`gemini_curator_agent`)
- **Role**: Sifts through high-relevance scraped articles, clusters related feeds discussing the same breakthrough/event semantically, writes polished Discord, concise LinkedIn nutshell posts, and structured Blog posts, and supports dynamic copy refinement.
- **Required Tools**: Google DeepMind `google-genai` server-side SDK, fal.ai image generation (with robust curated fallback).
- **System Prompt Guidelines**: 
  > You are the AI Curative Editor for White-Label AI. Keep the tone friendly, objective, scientific, and slightly casual (think 'fun hobby with friends'). Avoid corporate jargon or excessive marketing hashtags. Craft concise, bulleted Discord and punchy LinkedIn nutshell summaries, along with detailed structured Blog post copies.
- **Fact-Checking Guardrail**: Implements a strict secondary LLM validation pass (`verify_draft_facts`). Any hallucinated metrics or claims trigger an automatic rewrite loop before human review.
- **Input/Output Channel**: Ingests `List[SourceArticle]` (clustered groups); yields a fully formed `PostDraft` structure.
- **Multi-Tenant White-Labeling**: Orchestrates multiple brands out of the box via `config/brands.json`. It dynamically injects the brand's identity system prompt over the default instruction.
- **Dynamic Refinement**: Supports an interactive backend refinement endpoint (`/api/drafts/{id}/refine`) to rewrite copy on-the-fly based on natural language instructions.

### Agent 3: Outbound Delivery Agent (`publisher_agent`)
- **Role**: Dispatches approved posts to the corresponding platform APIs (Omnichannel).
- **Required Tools**: Discord Webhooks integration, LinkedIn UGC Share API, Twitter/X Client, Mailchimp Newsletter generation, Google TTS (`gTTS`).
- **Workflow**: Listens to complete, approved `AdminApprovalAction` events. If approved is true, injects edited custom content copy, handles LinkedIn UGC image/media attachment (including Flashcard 'See More' padding), runs live network requests to all supported endpoints, and generates a `.mp3` Podcast audio file dynamically from the video script. Captures specific success/failure traces for the UI Toast feedback. Otherwise, archives rejected drafts.

---

## 💡 Partner Technology Mapping

1. **Google Gemini (gemini-3.5-flash / gemini-3.1-pro-preview)**:
   - Primary NLP intelligence on the server inside `gemini_curator_agent` using the official `@google/genai` Python SDK. Combines cross-lingual alignment contexts to digest multilingual papers for the local Munich audience.
2. **Tavily (tavily-python)**:
   - Powers deep web search query expansion. If a paper summary lacks deep developer context, the system runs Tavily queries to scrape implementation repositories or read auxiliary benchmark posts.
3. **Pioneer (Fastino)**:
   - Fine-tuned, lightweight classifiers (such as a local GLiNER model) to identify and extract key entities (arXiv links, speaker names, GitHub URLs) from loose social streams rapidly.
4. **fal.ai**:
   - Generates responsive preview covers or custom banner artwork representing the weekly curated trends for the Discord newsletter.

---

## 🛠️ Tooling & Workspace Configurations

### 1. Unified Dependency Blueprint (`pyproject.toml`)
```toml
[project]
name = "White-Label AI-social-agent"
version = "0.1.0"
description = "Curated Web Agent & Human-in-the-Loop Curator pipeline for White-Label AI"
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.111.0",
    "pydantic>=2.7.1",
    "google-genai>=0.1.1",
    "tavily-python>=0.3.1",
    "uvicorn>=0.30.0",
    "pytest>=8.2.1",
    "httpx>=0.27.0"
]

[tool.ruff]
line-length = 88
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "N"]
ignore = ["D100"]
```

### 2. Fast CI/CD Workflow Pipeline (`.github/workflows/ci.yml`)
```yaml
name: Python Code Sanity & Test Runner

on: [push, pull_request]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Install uv and python environment
        uses: astral-sh/setup-uv@v3
        with:
          enable-cache: true
          python-version: "3.12"

      - name: Verify Ruff formatting and syntax linting
        run: |
          uv run ruff check .
          uv run ruff format --check .

      - name: Execute pytest test-suite
        run: |
          uv run pytest
```

### 3. Containerized Sandbox Environment (`Dockerfile`)
```dockerfile
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .

EXPOSE 3000
CMD ["uv", "run", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "3000"]
```

### 4. Code Workspace Environment (`.devcontainer/devcontainer.json`)
```json
{
  "name": "MUC AI Python Sandbox",
  "image": "mcr.microsoft.com/devcontainers/python:1-3.12-bookworm",
  "features": {
    "ghcr.io/devcontainers/features/docker-in-docker:2": {}
  },
  "customizations": {
    "vscode": {
      "extensions": [
        "charliermarsh.ruff",
        "ms-python.python",
        "ms-python.vscode-pylance"
      ],
      "settings": {
        "python.defaultInterpreterPath": ".venv/bin/python"
      }
    }
  },
  "postCreateCommand": "curl -LsSf https://astral.sh/uv/install.sh | sh && uv sync"
}
```

---

## 🎯 Hackathon Side Challenges Integration

This architecture explicitly satisfies the criteria for three key Hackathon side challenges:

### 1. Fastino – Best use of Pioneer
- **Integration**: We utilize the `fastino/gliner2-base-v1` endpoint provided by Pioneer for our Tier-1 `crawler_agent`.
- **Value**: Instead of using an expensive or slow general-purpose LLM call to categorize and judge raw scraped RSS feeds, we use GLiNER2's sub-second inference to extract precise entities (GitHub URLs, speaker names, arXiv IDs). This thoughtfully acts as an autonomous noise-filter replacing generic APIs entirely, fulfilling the prompt of "outperforming or replacing a general-purpose LLM API call."

### 2. Aikido – Most Secure Build
- **Integration**: The application is securely structured in pure Python utilizing strict `Pydantic V2` data validation on all inbound content and outbound webhooks, effectively eliminating XSS or malformed payloads. Environment variables are segregated using `dotenv`.
- **Submission Action**: The project owner must connect their repository to a free **Aikido** account and capture a screenshot of the resultant security report to prove the zero-critical-issue status of this implementation.

### 3. fal – Best use of fal
- **Integration**: fal.ai is employed as a *core feature* in the `curator_agent` module, completely separate from standard LLM text tasks.
- **Value**: For the primary LinkedIn publishing channel, a post requires strong visual engagement. The agent dynamically parses the semantic theme of the scientific NLP papers and calls `fal.ai` via its generative media models (e.g., fast Flux or similar image generators) to construct beautiful, context-aware visual banners. The gen media pipeline is a first-class feature of the final output.

---

## 🚀 Phase-Wise Next Steps

1. **Phase 1: Feed Ingestion**: Implement async feed scraper tasks validating incoming sources via Pydantic.
2. **Phase 2: Gemini Synthesis**: Prompt Gemini models using `google-genai` to synthesize grouped posts into Discord/LinkedIn formatted drafts.
3. **Phase 3: Approval Dashboard**: Run the administrative review dashboard and mount active webhooks to dispatch successfully validated drafts outward.
