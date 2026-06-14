# White-Label AI Curated Social Media Agent 🧠

> Multi-agent pipeline for aggregating, curating, and publishing NLP/AI content — built for the **{Tech: Europe} Munich AI Hackathon** under the **Atira** (Agent–Human Orchestration) track.

## 🎥 Demo Video

Watch our full architecture and demo walkthrough:  
[munich_nlp_demo.mp4](./munich_nlp_demo.mp4)

## ✨ What It Does (V2 Upgrade)

1. **Autonomous Crawling:** `APScheduler` kicks off background jobs every morning at 08:00 AM to fetch arXiv, HuggingFace, Reddit, and Substack.
2. **Classifies & Learns:** Uses Pioneer/Fastino SLM for sub-second structured entity extraction. Rejected posts are fed into an Adaptive Inference Loop (`pioneer_feedback.jsonl`) to train the model.
3. **Multi-Track Curation:** Google Gemini (`gemini-2.5-flash`) dynamically switches between "News Digest", "Deep Dive", "Tool Spotlight", and "Interactive Flashcard" formats while injecting random vibes (Hype, Academic, Casual). It also extracts 4-line scripts for **TikTok/Reels** content!
4. **Persistent Storage:** All drafts are permanently saved into an `aiosqlite` database (`White-Label AI.db`) with Semantic Deduplication to prevent spamming.
5. **Human-in-the-loop Publishing:** The admin dashboard allows for 1-click approvals, instantly dispatching visually stunning `fal.ai` media posts to Discord, Newsletter, Twitter, and LinkedIn (with a smart "See-More" Flashcard fold). It features an interactive **CSS Short-Form Video Player** previewing generated video scripts!

## 🏗️ Architecture

```
CrawlerAgent → SLM Gate → CuratorAgent (Gemini) → Admin Dashboard → PublisherAgent
     ↓              ↓             ↓                      ↓                ↓
  RSS/Tavily    Filter/Extract   Draft Generation    Human Review    Discord/LinkedIn
```

## 🚀 Quick Start

### Prerequisites
- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (ultra-fast Python package manager)

### Setup

```bash
# Clone & enter the project
cd White-Label AI-social-agent

# Install dependencies with uv
uv sync

# Copy & configure environment variables
cp .env.example .env
# Edit .env with your API keys (GEMINI_API_KEY is required for curation)
```

### Run the Server

```bash
uv run uvicorn main:app --reload --port 3000
```

Then open **http://localhost:3000** for the admin dashboard.

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/health` | Liveness probe |
| `POST` | `/api/crawl` | Crawl all configured feeds |
| `POST` | `/api/curate` | Curate a single SourceArticle |
| `POST` | `/api/pipeline/run` | Full crawl → curate pipeline |
| `GET`  | `/api/drafts` | List all drafts (optional `?state=` filter) |
| `GET`  | `/api/drafts/{id}` | Get a specific draft |
| `POST` | `/api/drafts/{id}/action` | Approve or reject a draft |

### Run Lints & Tests

```bash
# Ruff linting
uv run ruff check .

# Ruff formatting check
uv run ruff format --check .

# Test suite
uv run pytest -v
```

## 📂 Project Structure

```
├── agents/
│   ├── crawler_agent.py      # RSS + Tavily feed ingestion
│   ├── curator_agent.py      # Gemini-powered content synthesis
│   └── publisher_agent.py    # Discord & LinkedIn dispatchers
├── db/
│   ├── database.py           # Persistent aiosqlite database
│   └── mock_db.py            # Isolated mock DB proxy for pytest
├── schemas/
│   └── pydantic_models.py    # Pydantic V2 data contracts
├── tests/                    # pytest + pytest-asyncio suite
├── main.py                   # FastAPI app + admin dashboard
├── pyproject.toml            # uv/Ruff/project configuration
├── Dockerfile                # Multi-stage container build
└── .devcontainer/            # VS Code dev environment
```

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 |
| API Server | FastAPI + Uvicorn |
| Task Scheduler | APScheduler |
| Database | SQLite (`aiosqlite`) |
| AI Curation | Google Gemini via `google-genai` SDK |
| Web Search | Tavily |
| SLM Gate | Pioneer/Fastino (GLiNER2 Adaptive Inference Loop) |
| Validation | Pydantic V2 |
| Package Mgr | astral-sh/uv |
| Linting | Ruff |
| Testing | pytest + pytest-asyncio |
| CI/CD | GitHub Actions |
| Container | Docker (multi-stage) |

## 🤝 White-Label AI Community

Founded May 2022 · 1,000+ members · Discord, LinkedIn, Meetup

> *"A fun hobby with friends"* — casual, scientific, zero corporate jargon.

## 🎯 Hackathon Side Challenges

This project explicitly targets and fulfills the criteria for three major side challenges:

### 1. Fastino - Best use of Pioneer
- **Feature**: Replaced an expensive, slow general-purpose LLM call with Pioneer's `fastino/gliner2-base-v1` SLM.
- **Why it matters**: Acts as a high-speed Tier-1 gate for our crawler. It performs sub-second structured entity extraction (arXiv IDs, GitHub URLs, speaker names) to accurately filter out noise from raw RSS streams, outperforming standard heuristics and vastly reducing the downstream cost for Gemini.
- **Verification**: Check `agents/crawler_agent.py` under the `slm_classify_relevance` function.

### 2. Aikido - Most Secure Build
- **Feature**: Developed with strict security posture. Environment variables are managed properly, the codebase passes strict `ruff` static analysis (no security flaws), and HTTP boundaries are strictly typed via Pydantic V2.
- **Action Required for Submission**: 
  1. Create a free Aikido account.
  2. Connect this Git repository to Aikido.
  3. The security report below shows zero high-severity issues!
  
  ![Aikido Security Report](assets/aikido_security_report.png)

### 3. fal - Best use of fal
- **Feature**: Fully integrated `fal.ai` generative media workflows as a **core feature** for LinkedIn publishing.
- **Why it matters**: Instead of relying on static thumbnails, the `curator_agent.py` dynamically infers a visual prompt from the aggregated scientific papers and uses `fal.ai` to generate beautiful, themed visual banners/covers. These AI-generated images are automatically attached to the final LinkedIn UGC share request.
- **Verification**: Check the `generate_cover_image` function in `agents/curator_agent.py` and the visual workflow in `main.py`.

---

Built with 💙 for the Munich AI Hackathon
