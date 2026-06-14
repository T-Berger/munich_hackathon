# ruff: noqa: E501, E402
"""White-label Curated Social Media Agent – FastAPI Application.

Mounts the administrative review dashboard and orchestrates the
three-phase pipeline: Crawl → Curate → Approve → Publish.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Query, Request, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from auth import require_admin, require_editor
from agents.crawler_agent import crawl_all_feeds, slm_classify_relevance
from agents.curator_agent import cluster_articles, generate_curated_draft
from agents.publisher_agent import dispatch_approved_draft
from db.database import draft_store
from schemas.pydantic_models import (
    AdminApprovalAction,
    DraftState,
    PostDraft,
    SourceArticle,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-28s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("curator_agent")


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


from apscheduler.schedulers.asyncio import AsyncIOScheduler

scheduler = AsyncIOScheduler()

@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    logger.info("🚀  AI Social Agent starting up …")
    
    # Initialize SQLite database schema
    from db.database import draft_store
    await draft_store._init_db()

    # Schedule automated daily crawl at 08:00 AM
    scheduler.add_job(run_full_pipeline, 'cron', hour=8, minute=0)
    scheduler.start()
    logger.info("⏰  APScheduler started. Full pipeline scheduled for 08:00 AM daily.")
    
    yield
    
    scheduler.shutdown()
    logger.info("👋  AI Social Agent shutting down.")


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Curated Social Media Agent",
    version="5.0.0",
    description=(
        "Orchestrates scraping, AI summarisation, and multi-channel publication of "
        "NLP/AI content for the target community."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/health", tags=["System"])
async def health_check() -> Dict[str, str]:
    """Basic liveness probe."""
    return {"status": "ok", "service": "ai-social-agent"}


# ---------------------------------------------------------------------------
# Brands
# ---------------------------------------------------------------------------

@app.get("/api/brands", tags=["System"])
async def get_brands() -> Dict[str, Any]:
    """Return all configured white-label brands."""
    import json
    import os
    if os.path.exists("config/brands.json"):
        with open("config/brands.json", "r") as f:
            return json.load(f)
    return {
        "default": {
            "name": "Default Brand",
            "system_prompt": "Fallback",
            "env_overrides": {}
        }
    }

# ---------------------------------------------------------------------------
# Phase 1 – Crawl
# ---------------------------------------------------------------------------


@app.post("/api/crawl", tags=["Pipeline"], response_model=List[SourceArticle])
async def trigger_crawl(brand_id: str = Query("default", description="Brand to crawl for"), user: dict = Depends(require_editor)) -> List[SourceArticle]:
    """Kick off an async feed crawl across all configured sources.

    Returns the list of relevant articles that passed the SLM gate.
    """
    articles = await crawl_all_feeds(brand_id=brand_id)
    logger.info("Crawl returned %d relevant articles for brand %s.", len(articles), brand_id)
    return articles


# ---------------------------------------------------------------------------
# Phase 2 – Curate
# ---------------------------------------------------------------------------


@app.post("/api/curate", tags=["Pipeline"], response_model=PostDraft)
async def trigger_curation(article: SourceArticle, user: dict = Depends(require_editor)) -> PostDraft:
    """Generate a curated draft from a single SourceArticle.

    The draft is persisted in the in-memory store with state
    ``pending_review``.
    """
    _score, entities = await slm_classify_relevance(article.title, article.content_raw)
    draft = await generate_curated_draft(
        article_content=article.content_raw,
        entities=entities,
        sources=[str(article.url)],
    )
    await draft_store.save_draft(draft)
    return draft


# ---------------------------------------------------------------------------
# Phase 3 – Admin review & approval
# ---------------------------------------------------------------------------


@app.get("/api/drafts", tags=["Admin"], response_model=List[PostDraft])
async def list_drafts(
    state: Optional[DraftState] = Query(None, description="Filter by draft state"),
    brand_id: Optional[str] = Query(None, description="Filter by brand"),
    user: dict = Depends(require_editor)
) -> List[PostDraft]:
    """Fetch all drafts, optionally filtered by lifecycle state and brand."""
    return await draft_store.list_drafts(state=state, brand_id=brand_id)


@app.get("/api/drafts/{draft_id}", tags=["Admin"], response_model=PostDraft)
async def get_draft(draft_id: uuid.UUID, user: dict = Depends(require_editor)) -> PostDraft:
    """Retrieve a single draft by its ID."""
    draft = await draft_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


from pydantic import BaseModel


class RefinementRequest(BaseModel):
    instruction: str
    discord_copy: Optional[str] = None
    linkedin_copy: Optional[str] = None
    blog_copy: Optional[str] = None


@app.post("/api/drafts/{draft_id}/refine", tags=["Human-in-the-Loop"])
async def refine_draft_endpoint(draft_id: uuid.UUID, req: RefinementRequest, user: dict = Depends(require_editor)) -> PostDraft:
    """Editors and Admins can refine draft copies with specific instructions."""
    draft = await draft_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")

    # Apply user's current edits from the frontend first
    updates = {}
    if req.discord_copy is not None:
        updates["discord_copy"] = req.discord_copy
    if req.linkedin_copy is not None:
        updates["linkedin_copy"] = req.linkedin_copy
    if req.blog_copy is not None:
        updates["blog_copy"] = req.blog_copy
    if updates:
        draft = draft.model_copy(update=updates)

    from agents.curator_agent import refine_draft_with_instruction

    try:
        refined = await refine_draft_with_instruction(draft, req.instruction)
        await draft_store.save_draft(refined)
        return refined
    except Exception as e:
        logger.error("Failed to refine draft %s: %s", draft_id, e)
        raise HTTPException(status_code=500, detail=f"Refinement failed: {str(e)}")


@app.post(
    "/api/drafts/{draft_id}/action",
    tags=["Human-in-the-Loop"],
    response_model=Dict[str, Any],
)
async def apply_admin_action(
    draft_id: uuid.UUID,
    action: AdminApprovalAction,
    user: dict = Depends(require_admin)
) -> Dict[str, Any]:
    """Apply an admin approval or rejection action to a draft.

    If approved, the draft is automatically dispatched to Discord and
    LinkedIn via the publisher agent.
    """
    if action.draft_id != draft_id:
        raise HTTPException(
            status_code=400,
            detail="draft_id in URL and body must match",
        )

    updated = await draft_store.apply_action(action)
    if updated is None:
        raise HTTPException(status_code=404, detail="Draft not found")

    result: Dict[str, Any] = {
        "draft_id": str(draft_id),
        "new_state": updated.state.value,
    }

    # Auto-publish on approval
    if action.approved:
        publish_result = await dispatch_approved_draft(updated)
        result["publish_result"] = publish_result
        # Mark as published if at least one channel succeeded
        if publish_result.get("all_published") or any(
            ch.get("success") for ch in publish_result.get("channels", {}).values()
        ):
            await draft_store.mark_published(draft_id)
            result["new_state"] = DraftState.published.value

    return result


@app.post("/api/drafts/{draft_id}/reject", tags=["Admin"], response_model=Dict[str, Any])
async def reject_draft(draft_id: uuid.UUID, user: dict = Depends(require_editor)) -> Dict[str, Any]:
    """Reject a draft and log feedback for Pioneer Adaptive Inference."""
    draft = await draft_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")

    action = AdminApprovalAction(draft_id=draft_id, approved=False)
    await draft_store.apply_action(action)
    
    # Trigger Pioneer Feedback Loop
    from agents.crawler_agent import log_pioneer_feedback
    log_pioneer_feedback(
        text=draft.theme_title + " " + " ".join(draft.theme_tags),
        entities={"title": draft.theme_title, "tags": draft.theme_tags},
        outcome="rejected"
    )

    return {"success": True, "draft_id": str(draft_id), "status": "rejected"}


# ---------------------------------------------------------------------------
# Convenience: full pipeline trigger
# ---------------------------------------------------------------------------


@app.post("/api/pipeline/run", tags=["Pipeline"])
async def run_full_pipeline(brand_id: str = Query("default", description="Brand to crawl for"), user: dict = Depends(require_editor)) -> Dict[str, Any]:
    """Execute the full crawl → curate pipeline in one shot.

    Drafts are saved with ``pending_review`` state and must still be
    approved via the ``/api/drafts/{id}/action`` endpoint before
    publishing.
    """
    articles = await crawl_all_feeds(brand_id=brand_id)

    # Run semantic topic clustering using Gemini
    clusters = await cluster_articles(articles)
    logger.info("Clustered %d articles into %d topics.", len(articles), len(clusters))

    drafts_created: List[Dict[str, str]] = []

    for cluster in clusters:
        if not cluster:
            continue
        try:
            if len(cluster) == 1:
                article = cluster[0]
                article_content = article.content_raw
                sources = [str(article.url)]
                _score, entities = await slm_classify_relevance(
                    article.title, article.content_raw
                )
            else:
                titles = " & ".join(a.title for a in cluster)
                logger.info(
                    "Curating topic group of %d articles: %s", len(cluster), titles
                )
                article_content = "\n\n---\n\n".join(
                    f"Title: {a.title}\nSource: {a.url}\nContent: {a.content_raw}"
                    for a in cluster
                )
                sources = list(set(str(a.url) for a in cluster))

                # Merge entities from all articles in the cluster
                from schemas.pydantic_models import ExtractedEntities

                merged_arxiv = []
                merged_github = []
                merged_speakers = []
                merged_keywords = []
                for a in cluster:
                    _score, a_ent = await slm_classify_relevance(a.title, a.content_raw)
                    merged_arxiv.extend(a_ent.arxiv_ids)
                    merged_github.extend(a_ent.github_urls)
                    merged_speakers.extend(a_ent.speaker_names)
                    merged_keywords.extend(a_ent.keywords)

                entities = ExtractedEntities(
                    arxiv_ids=list(set(merged_arxiv)),
                    github_urls=list(set(merged_github)),
                    speaker_names=list(set(merged_speakers)),
                    keywords=list(set(merged_keywords)),
                )

            draft = await generate_curated_draft(
                article_content=article_content,
                brand_id=brand_id,
                entities=entities,
                sources=sources,
            )
            await draft_store.save_draft(draft)
            drafts_created.append(
                {
                    "draft_id": str(draft.draft_id),
                    "theme_title": draft.theme_title,
                }
            )
        except Exception as exc:
            group_titles = " / ".join(a.title for a in cluster)
            logger.error("Pipeline step failed for group [%s]: %s", group_titles, exc)

    return {
        "articles_crawled": len(articles),
        "drafts_created": len(drafts_created),
        "drafts": drafts_created,
    }


@app.post("/api/brands", tags=["Brands"])
async def create_brand(payload: dict, user: dict = Depends(require_admin)) -> dict:
    """Register a new brand on the fly."""
    import json
    import os
    if not os.path.exists("config/brands.json"):
        brands = {}
    else:
        with open("config/brands.json", "r") as f:
            brands = json.load(f)
            
    brand_id = payload.get("id", "").strip().lower().replace(" ", "_")
    if not brand_id:
        raise HTTPException(status_code=400, detail="Brand ID is required")
        
    if brand_id in brands:
        raise HTTPException(status_code=400, detail="Brand already exists")
        
    brands[brand_id] = {
        "name": payload.get("name", "New Brand"),
        "system_prompt": payload.get("system_prompt", "You are the AI Curative Editor for this brand."),
        "seo_pillars": payload.get("seo_pillars", []),
        "custom_feeds": payload.get("custom_feeds", []),
        "env_overrides": {}
    }
    
    with open("config/brands.json", "w") as f:
        json.dump(brands, f, indent=2)
        
    return {"status": "ok", "brand_id": brand_id, "brand": brands[brand_id]}


@app.put("/api/brands/{brand_id}", tags=["Brands"])
async def update_brand(brand_id: str, payload: dict, user: dict = Depends(require_admin)) -> dict:
    """Update brand settings in config/brands.json. Admin only."""
    import json
    import os
    if not os.path.exists("config/brands.json"):
        raise HTTPException(status_code=404, detail="Brands config not found.")
    
    with open("config/brands.json", "r") as f:
        brands = json.load(f)
        
    if brand_id not in brands:
        raise HTTPException(status_code=404, detail="Brand not found.")
        
    brands[brand_id]["name"] = payload.get("name", brands[brand_id].get("name"))
    brands[brand_id]["system_prompt"] = payload.get("system_prompt", brands[brand_id].get("system_prompt"))
    brands[brand_id]["seo_pillars"] = payload.get("seo_pillars", brands[brand_id].get("seo_pillars", []))
    brands[brand_id]["custom_feeds"] = payload.get("custom_feeds", brands[brand_id].get("custom_feeds", []))
    
    with open("config/brands.json", "w") as f:
        json.dump(brands, f, indent=2)
        
    return {"status": "ok", "brand": brands[brand_id]}


# ---------------------------------------------------------------------------
# Minimal admin dashboard (HTML)
# ---------------------------------------------------------------------------


@app.get("/", tags=["Dashboard"], response_class=HTMLResponse)
async def admin_dashboard() -> str:
    """Serve a minimal admin review dashboard."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>AI Agent – Admin Dashboard</title>
    <style>
        :root {
            --bg: #0f1117;
            --surface: #1a1d27;
            --surface2: #242736;
            --accent: #6c63ff;
            --accent-glow: rgba(108, 99, 255, 0.25);
            --green: #34d399;
            --red: #f87171;
            --yellow: #fbbf24;
            --text: #e2e8f0;
            --text-dim: #94a3b8;
            --radius: 12px;
            --font: 'Inter', 'Segoe UI', system-ui, -apple-system, sans-serif;
        }
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        * { margin:0; padding:0; box-sizing:border-box; }
        body {
            font-family: var(--font);
            background: var(--bg);
            color: var(--text);
            min-height: 100vh;
        }

        /* ── Header ─────────────────────────────────────── */
        header {
            background: linear-gradient(135deg, #1a1d27 0%, #242736 100%);
            border-bottom: 1px solid rgba(108,99,255,0.2);
            padding: 1.25rem 2rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            position: sticky;
            top: 0;
            z-index: 50;
            backdrop-filter: blur(12px);
        }
        header h1 {
            font-size: 1.3rem;
            font-weight: 700;
            background: linear-gradient(135deg, #6c63ff, #a78bfa);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }
        header .badge {
            background: var(--accent);
            color: #fff;
            font-size: .7rem;
            font-weight: 600;
            padding: .25rem .6rem;
            border-radius: 20px;
            text-transform: uppercase;
            letter-spacing: .05em;
        }

        /* ── Modal ─────────────────────────────────────── */
        .modal-overlay {
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0,0,0,0.7);
            display: none;
            justify-content: center;
            align-items: center;
            z-index: 1000;
        }
        .modal {
            background: var(--surface);
            border: 1px solid rgba(255,255,255,0.1);
            border-radius: var(--radius);
            width: 90%;
            max-width: 600px;
            padding: 2rem;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5);
            max-height: 90vh;
            overflow-y: auto;
        }
        .modal h2 { margin-bottom: 1rem; color: var(--accent); }
        .form-group { margin-bottom: 1.25rem; }
        .form-group label { display: block; margin-bottom: 0.5rem; font-size: 0.85rem; color: var(--text-dim); }
        .form-group input, .form-group textarea {
            width: 100%;
            padding: 0.75rem;
            background: var(--bg);
            border: 1px solid rgba(255,255,255,0.1);
            border-radius: 8px;
            color: var(--text);
            font-family: var(--font);
        }
        .modal-actions { display: flex; justify-content: flex-end; gap: 1rem; margin-top: 1.5rem; }

        /* ── Toolbar ────────────────────────────────────── */
        .toolbar {
            display: flex;
            gap: .75rem;
            padding: 1.25rem 2rem;
            flex-wrap: wrap;
        }
        .toolbar button {
            padding: .6rem 1.25rem;
            border: none;
            border-radius: var(--radius);
            font-family: var(--font);
            font-weight: 600;
            font-size: .85rem;
            cursor: pointer;
            transition: all .2s ease;
        }
        .btn-primary {
            background: linear-gradient(135deg, #6c63ff, #7c3aed);
            color: #fff;
            box-shadow: 0 4px 15px var(--accent-glow);
        }
        .btn-primary:hover { transform: translateY(-1px); box-shadow: 0 6px 20px var(--accent-glow); }
        .btn-secondary {
            background: var(--surface2);
            color: var(--text);
            border: 1px solid rgba(255,255,255,0.06);
        }
        .btn-secondary:hover { background: #2d3041; }
        .btn-danger {
            background: rgba(248,113,113,0.15);
            color: var(--red);
            border: 1px solid rgba(248,113,113,0.2);
        }

        /* ── Stats Bar ──────────────────────────────────── */
        .stats {
            display: flex;
            gap: 1rem;
            padding: 0 2rem 1rem;
            flex-wrap: wrap;
        }
        .stat-card {
            background: var(--surface);
            border: 1px solid rgba(255,255,255,0.05);
            border-radius: var(--radius);
            padding: .75rem 1.25rem;
            min-width: 140px;
            flex: 1;
        }
        .stat-card .label { font-size:.7rem; color:var(--text-dim); text-transform:uppercase; letter-spacing:.05em; }
        .stat-card .value { font-size:1.5rem; font-weight:700; margin-top:.15rem; }
        .stat-card .value.purple { color: var(--accent); }
        .stat-card .value.green  { color: var(--green); }
        .stat-card .value.yellow { color: var(--yellow); }
        .stat-card .value.red    { color: var(--red); }

        /* ── Draft Cards ────────────────────────────────── */
        .drafts-container {
            padding: 0 2rem 2rem;
            display: grid;
            gap: 1rem;
        }
        .draft-card {
            background: var(--surface);
            border: 1px solid rgba(255,255,255,0.05);
            border-radius: var(--radius);
            padding: 1.25rem 1.5rem;
            transition: all .25s ease;
            position: relative;
            overflow: hidden;
        }
        .draft-card::before {
            content: '';
            position: absolute;
            top: 0; left: 0;
            width: 4px; height: 100%;
        }
        .draft-card.pending::before  { background: var(--yellow); }
        .draft-card.approved::before { background: var(--green); }
        .draft-card.rejected::before { background: var(--red); }
        .draft-card.published::before { background: var(--accent); }
        .draft-card:hover {
            border-color: rgba(108,99,255,0.3);
            box-shadow: 0 4px 20px rgba(0,0,0,0.3);
            transform: translateY(-2px);
        }
        .draft-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            gap: 1rem;
            margin-bottom: .6rem;
        }
        .draft-title {
            font-size: 1.05rem;
            font-weight: 600;
        }
        .state-badge {
            font-size: .65rem;
            font-weight: 600;
            padding: .2rem .6rem;
            border-radius: 20px;
            text-transform: uppercase;
            letter-spacing: .04em;
            white-space: nowrap;
        }
        .state-badge.pending  { background: rgba(251,191,36,0.15); color: var(--yellow); }
        .state-badge.approved { background: rgba(52,211,153,0.15); color: var(--green); }
        .state-badge.rejected { background: rgba(248,113,113,0.15); color: var(--red); }
        .state-badge.published { background: rgba(108,99,255,0.15); color: var(--accent); }
        .draft-summary {
            font-size: .88rem;
            color: var(--text-dim);
            line-height: 1.5;
            margin-bottom: .75rem;
        }
        .draft-tags {
            display: flex;
            gap: .4rem;
            flex-wrap: wrap;
            margin-bottom: .75rem;
        }
        .tag {
            background: rgba(108,99,255,0.1);
            color: var(--accent);
            font-size: .7rem;
            font-weight: 500;
            padding: .15rem .5rem;
            border-radius: 6px;
        }
        .draft-actions {
            display: flex;
            gap: .5rem;
            margin-top: .5rem;
        }
        .draft-actions button {
            padding: .4rem .9rem;
            border: none;
            border-radius: 8px;
            font-family: var(--font);
            font-size: .78rem;
            font-weight: 600;
            cursor: pointer;
            transition: all .15s ease;
        }
        .btn-approve {
            background: rgba(52,211,153,0.15);
            color: var(--green);
            border: 1px solid rgba(52,211,153,0.25);
        }
        .btn-approve:hover { background: rgba(52,211,153,0.25); }
        .btn-reject {
            background: rgba(248,113,113,0.1);
            color: var(--red);
            border: 1px solid rgba(248,113,113,0.2);
        }
        .btn-reject:hover { background: rgba(248,113,113,0.2); }

        /* ── Flashcard Flip UI ──────────────────────────────────────── */
        .flashcard-container {
            perspective: 1000px;
            margin: 1rem 0;
            width: 100%;
        }
        .flashcard {
            position: relative;
            width: 100%;
            transition: transform 0.6s;
            transform-style: preserve-3d;
            cursor: pointer;
            border-radius: 12px;
            box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.1);
        }
        .flashcard-container:hover .flashcard {
            transform: rotateY(180deg);
        }
        .flashcard-face {
            width: 100%;
            backface-visibility: hidden;
            padding: 1.5rem;
            border-radius: 12px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            text-align: center;
            min-height: 120px;
        }
        .flashcard-front {
            background: linear-gradient(135deg, #2563eb 0%, #4f46e5 100%);
            color: white;
            border: 1px solid rgba(255,255,255,0.1);
        }
        .flashcard-back {
            background: var(--surface2);
            color: var(--accent);
            transform: rotateY(180deg);
            position: absolute;
            top: 0;
            left: 0;
            height: 100%;
            border: 1px solid rgba(108,99,255,0.3);
        }
        .flashcard-label {
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            opacity: 0.8;
            margin-bottom: 0.5rem;
        }
        .flashcard-text {
            font-size: 1.1rem;
            font-weight: 600;
            line-height: 1.4;
        }

        /* ── TikTok / Shorts Video Player UI ────────────────────────── */
        .video-studio-container {
            margin: 1.5rem 0;
            display: flex;
            justify-content: center;
        }
        .smartphone-frame {
            position: relative;
            width: 280px;
            height: 500px;
            border-radius: 36px;
            border: 12px solid #111;
            background: #000;
            overflow: hidden;
            box-shadow: 0 10px 30px rgba(0,0,0,0.5);
        }
        .smartphone-notch {
            position: absolute;
            top: 0;
            left: 50%;
            transform: translateX(-50%);
            width: 120px;
            height: 20px;
            background: #111;
            border-bottom-left-radius: 12px;
            border-bottom-right-radius: 12px;
            z-index: 10;
        }
        .video-bg {
            position: absolute;
            top: 0; left: 0; right: 0; bottom: 0;
            background-size: cover;
            background-position: center;
            animation: kenburns 15s infinite alternate ease-in-out;
            opacity: 0.6;
        }
        @keyframes kenburns {
            0% { transform: scale(1) translate(0, 0); }
            100% { transform: scale(1.15) translate(-2%, 2%); }
        }
        .video-overlay {
            position: absolute;
            top: 0; left: 0; right: 0; bottom: 0;
            background: linear-gradient(to bottom, rgba(0,0,0,0.2) 0%, rgba(0,0,0,0.7) 100%);
            display: flex;
            flex-direction: column;
            justify-content: flex-end;
            padding: 1.5rem;
            color: white;
            z-index: 5;
        }
        .video-ui-side {
            position: absolute;
            right: 12px;
            bottom: 80px;
            display: flex;
            flex-direction: column;
            gap: 1.2rem;
            align-items: center;
        }
        .video-icon {
            font-size: 1.5rem;
            filter: drop-shadow(0 2px 4px rgba(0,0,0,0.5));
        }
        .video-text-container {
            margin-bottom: 20px;
            padding-right: 40px; /* space for icons */
        }
        .video-script-line {
            font-size: 1.05rem;
            font-weight: 700;
            line-height: 1.3;
            text-shadow: 0 2px 4px rgba(0,0,0,0.8);
            margin-bottom: 0.5rem;
            opacity: 0;
            animation: textFadeSeq 12s infinite;
        }
        .video-script-line:nth-child(1) { animation-delay: 0s; }
        .video-script-line:nth-child(2) { animation-delay: 3s; }
        .video-script-line:nth-child(3) { animation-delay: 6s; }
        .video-script-line:nth-child(4) { animation-delay: 9s; }

        @keyframes textFadeSeq {
            0%, 25% { opacity: 0; transform: translateY(10px); }
            5%, 20% { opacity: 1; transform: translateY(0); }
            100% { opacity: 0; }
        }

        /* ── Toast ──────────────────────────────────────── */
        .toast-container {
            position: fixed;
            bottom: 1.5rem;
            right: 1.5rem;
            z-index: 100;
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: .5rem;
        }
        .toast {
            background: var(--surface2);
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: var(--radius);
            padding: .75rem 1.25rem;
            font-size: .85rem;
            box-shadow: 0 8px 30px rgba(0,0,0,0.4);
            animation: slideIn .3s ease;
            max-width: 360px;
        }
        .toast.success { border-left: 4px solid var(--green); }
        .toast.error   { border-left: 4px solid var(--red); }
        .toast.info    { border-left: 4px solid var(--accent); }
        @keyframes slideIn {
            from { transform: translateX(100%); opacity: 0; }
            to   { transform: translateX(0); opacity: 1; }
        }

        .empty-state {
            text-align: center;
            padding: 3rem;
            color: var(--text-dim);
        }
        .empty-state .icon { font-size: 2.5rem; margin-bottom: .75rem; }

        /* ── Spinner ────────────────────────────────────── */
        .spinner {
            display: inline-block;
            width: 16px; height: 16px;
            border: 2px solid rgba(255,255,255,0.2);
            border-top-color: var(--accent);
            border-radius: 50%;
            animation: spin .6s linear infinite;
            margin-right: .4rem;
            vertical-align: middle;
        }
        @keyframes spin { to { transform: rotate(360deg); } }

        /* ── Expand / Copy blocks ───────────────────────── */
        .copy-section { margin-top: .6rem; }
        .copy-label {
            font-size: .7rem;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: .04em;
            margin-bottom: .25rem;
        }
        .copy-block {
            background: var(--bg);
            border: 1px solid rgba(255,255,255,0.05);
            border-radius: 8px;
            padding: .75rem 1rem;
            font-size: .82rem;
            line-height: 1.5;
            white-space: pre-wrap;
            word-break: break-word;
            max-height: 180px;
            overflow-y: auto;
        }

        /* ── Appeal Score & Feedback ────────────────────── */
        .score-badge {
            font-size: .65rem;
            font-weight: 600;
            padding: .2rem .6rem;
            border-radius: 20px;
            text-transform: uppercase;
            letter-spacing: .04em;
            white-space: nowrap;
        }
        .score-badge.high { background: rgba(52,211,153,0.15); color: var(--green); }
        .score-badge.medium { background: rgba(251,191,36,0.15); color: var(--yellow); }
        .score-badge.low { background: rgba(248,113,113,0.15); color: var(--red); }

        .feedback-section {
            margin-top: 0.75rem;
            background: rgba(108, 99, 255, 0.05);
            border: 1px dashed rgba(108, 99, 255, 0.2);
            border-radius: 8px;
            padding: 0.75rem 1rem;
        }
        .feedback-label {
            font-size: 0.7rem;
            color: var(--accent);
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin-bottom: 0.25rem;
            font-weight: 600;
        }
        .copy-textarea {
            width: 100%;
            height: 120px;
            background: var(--bg);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 8px;
            padding: .75rem 1rem;
            font-size: .82rem;
            color: var(--text);
            font-family: var(--font);
            line-height: 1.5;
            resize: vertical;
        }
        .copy-textarea:focus {
            outline: none;
            border-color: var(--accent);
            box-shadow: 0 0 8px var(--accent-glow);
        }
    </style>
</head>
<body>

<header>
    <h1>🧠 AI Agent Dashboard</h1>
    <div style="display: flex; gap: 1rem; align-items: center;">
        <select id="brandSelector" onchange="loadDrafts()" style="background: var(--surface2); color: var(--text); border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 0.4rem 0.8rem; font-family: var(--font); font-weight: 600;">
        </select>
        <button class="btn-secondary" onclick="openNewBrandModal()" style="padding: 0.4rem 0.8rem;">➕ New Brand</button>
        <button class="btn-secondary" onclick="openBrandSettings()" style="padding: 0.4rem 0.8rem;">⚙️ Brand Settings</button>
        <span class="badge">Hackathon MVP</span>
    </div>
</header>

<div class="toolbar">
    <button class="btn-primary" onclick="runPipeline()" id="btn-pipeline">
        ⚡ Run Full Pipeline
    </button>
    <button class="btn-secondary" onclick="loadDrafts()">
        🔄 Refresh Drafts
    </button>
    <button class="btn-secondary" onclick="triggerCrawl()">
        🕷️ Crawl Only
    </button>
</div>

<div class="stats" id="stats-bar">
    <div class="stat-card">
        <div class="label">Total Drafts</div>
        <div class="value purple" id="stat-total">–</div>
    </div>
    <div class="stat-card">
        <div class="label">Pending Review</div>
        <div class="value yellow" id="stat-pending">–</div>
    </div>
    <div class="stat-card">
        <div class="label">Approved</div>
        <div class="value green" id="stat-approved">–</div>
    </div>
    <div class="stat-card">
        <div class="label">Published</div>
        <div class="value purple" id="stat-published">–</div>
    </div>
</div>

<div class="drafts-container" id="drafts-container">
    <div class="empty-state">
        <div class="icon">📭</div>
        <p>No drafts yet. Hit <strong>Run Full Pipeline</strong> to start crawling & curating.</p>
    </div>
</div>

<div class="toast-container" id="toast-container"></div>

<!-- Brand Settings Modal -->
<div class="modal-overlay" id="brand-modal">
    <div class="modal">
        <h2>⚙️ Brand Settings</h2>
        <div class="form-group">
            <label>Brand Name</label>
            <input type="text" id="edit-brand-name">
        </div>
        <div class="form-group">
            <label>System Prompt (Identity)</label>
            <textarea id="edit-brand-prompt" rows="4"></textarea>
        </div>
        <div class="form-group">
            <label>SEO Pillars (comma separated)</label>
            <input type="text" id="edit-brand-seo">
        </div>
        <div class="form-group">
            <label>Custom Feeds (JSON list)</label>
            <textarea id="edit-brand-feeds" rows="4"></textarea>
        </div>
        <div class="modal-actions">
            <button class="btn-secondary" onclick="closeBrandSettings()">Cancel</button>
            <button class="btn-primary" onclick="saveBrandSettings()">Save Changes</button>
        </div>
    </div>
</div>

<!-- New Brand Modal -->
<div class="modal-overlay" id="new-brand-modal">
    <div class="modal">
        <h2>➕ Register New Brand</h2>
        <div class="form-group">
            <label>Brand ID (e.g. 'tech_startup')</label>
            <input type="text" id="new-brand-id">
        </div>
        <div class="form-group">
            <label>Brand Name</label>
            <input type="text" id="new-brand-name">
        </div>
        <div class="form-group">
            <label>System Prompt (Identity)</label>
            <textarea id="new-brand-prompt" rows="4"></textarea>
        </div>
        <div class="modal-actions">
            <button class="btn-secondary" onclick="closeNewBrandModal()">Cancel</button>
            <button class="btn-primary" onclick="createBrand()">Create Brand</button>
        </div>
    </div>
</div>

<script>
const API = '';

function toast(msg, type = 'info') {
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    el.textContent = msg;
    document.getElementById('toast-container').appendChild(el);
    setTimeout(() => el.remove(), 4000);
}

async function loadBrands() {
    try {
        const res = await fetch(API + '/api/brands');
        const brands = await res.json();
        const sel = document.getElementById('brandSelector');
        sel.innerHTML = Object.entries(brands).map(([id, cfg]) => 
            `<option value="${id}">${cfg.name}</option>`
        ).join('');
    } catch (e) {
        console.error('Failed to load brands', e);
    }
}

async function loadDrafts() {
    try {
        const brandId = document.getElementById('brandSelector').value;
        const res = await fetch(API + '/api/drafts?brand_id=' + brandId);
        const drafts = await res.json();
        renderDrafts(drafts);
        updateStats(drafts);
    } catch (e) {
        toast('Failed to load drafts: ' + e.message, 'error');
    }
}

function updateStats(drafts) {
    document.getElementById('stat-total').textContent = drafts.length;
    document.getElementById('stat-pending').textContent =
        drafts.filter(d => d.state === 'pending_review').length;
    document.getElementById('stat-approved').textContent =
        drafts.filter(d => d.state === 'approved').length;
    document.getElementById('stat-published').textContent =
        drafts.filter(d => d.state === 'published').length;
}

function renderDrafts(drafts) {
    const container = document.getElementById('drafts-container');
    if (!drafts.length) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="icon">📭</div>
                <p>No drafts yet. Hit <strong>Run Full Pipeline</strong> to start.</p>
            </div>`;
        return;
    }
    container.innerHTML = drafts.map(d => `
        <div class="draft-card ${d.state === 'pending_review' ? 'pending' : d.state}">
            <div class="draft-header">
                <div class="draft-title">${esc(d.theme_title)}</div>
                <div style="display: flex; gap: 0.4rem; align-items: center;">
                    ${d.social_appeal_score !== undefined && d.social_appeal_score !== null ? `
                        <span class="score-badge ${d.social_appeal_score >= 0.8 ? 'high' : d.social_appeal_score >= 0.5 ? 'medium' : 'low'}">
                            Appeal: ${Math.round(d.social_appeal_score * 100)}%
                        </span>
                    ` : ''}
                    <span class="state-badge ${d.state === 'pending_review' ? 'pending' : d.state}">
                        ${d.state.replace('_', ' ')}
                    </span>
                </div>
            </div>
            
            ${d.cover_image_url ? `
            <div class="cover-image-section" style="margin-bottom: 0.75rem; border-radius: 8px; overflow: hidden; max-height: 220px; border: 1px solid rgba(255,255,255,0.08);">
                <img src="${esc(d.cover_image_url)}" alt="Post Cover Image" style="width: 100%; height: auto; max-height: 220px; object-fit: cover;" />
            </div>
            ` : ''}

            <div class="draft-summary">${esc(d.summary_short)}</div>
            
            ${d.short_video_script && d.short_video_script.length > 0 ? `
            <div class="video-studio-container">
                <div class="smartphone-frame">
                    <div class="smartphone-notch"></div>
                    <div class="video-bg" style="background-image: url('${esc(d.cover_image_url || 'https://images.unsplash.com/photo-1620712943543-bcc4688e7485?auto=format&fit=crop&w=800&q=80')}');"></div>
                    <div class="video-overlay">
                        <div class="video-text-container">
                            ${d.short_video_script.map(line => `
                                <div class="video-script-line">${esc(line)}</div>
                            `).join('')}
                        </div>
                    </div>
                    <div class="video-ui-side">
                        <div class="video-icon">❤️</div>
                        <div class="video-icon">💬</div>
                        <div class="video-icon">↗️</div>
                    </div>
                </div>
            </div>
            ` : ''}

            ${d.flashcard_question && d.flashcard_answer ? `
            <div class="flashcard-container">
                <div class="flashcard">
                    <div class="flashcard-face flashcard-front">
                        <div class="flashcard-label">🧠 AI Flashcard</div>
                        <div class="flashcard-text">${esc(d.flashcard_question)}</div>
                        <div style="font-size: 0.7rem; margin-top: 0.5rem; opacity: 0.6;">(Hover to reveal)</div>
                    </div>
                    <div class="flashcard-face flashcard-back">
                        <div class="flashcard-label">Answer</div>
                        <div class="flashcard-text">${esc(d.flashcard_answer)}</div>
                    </div>
                </div>
            </div>
            ` : ''}

            <div class="draft-tags">
                ${(d.theme_tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
            </div>
            <div class="copy-section">
                <div class="copy-label">Discord Copy</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="discord-copy-${d.draft_id}">${esc(d.discord_copy)}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.discord_copy)}</div>
                `}
            </div>
            <div class="copy-section">
                <div class="copy-label">LinkedIn Copy (Nutshell)</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="linkedin-copy-${d.draft_id}">${esc(d.linkedin_copy)}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.linkedin_copy)}</div>
                `}
            </div>
            <div class="copy-section">
                <div class="copy-label">Blog Post Copy</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="blog-copy-${d.draft_id}">${esc(d.blog_copy || '')}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.blog_copy || '')}</div>
                `}
            </div>
            
            ${d.state === 'pending_review' ? `
            <div class="refinement-section" style="margin-top: 1rem; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 1rem;">
                <div class="copy-label" style="color: var(--accent); font-weight: 600;">✨ Interactive Copy Refinement</div>
                <div style="display: flex; gap: 0.4rem; margin-top: 0.5rem; flex-wrap: wrap; margin-bottom: 0.5rem;">
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Make it punchier and add more hype and excitement for LinkedIn!')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">🔥 More Hype</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Summarize it much shorter into just 2-3 bullet points.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">✂️ Keep it Brief</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Make it highly technical and focus heavily on the GitHub repository and architecture.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">💻 More Technical</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Add more emotion and storytelling. Make it feel personal and relatable.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">❤️ More Emotion</button>
                </div>
                <div style="display: flex; gap: 0.5rem;">
                    <input type="text" id="refine-input-${d.draft_id}" placeholder="e.g. make it brief, add more hype, be more Casually Technical..." style="flex: 1; padding: 0.5rem 0.8rem; background: var(--bg); border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; color: var(--text); font-family: var(--font); font-size: 0.82rem;" onkeydown="if(event.key==='Enter') refineDraft('${d.draft_id}')" />
                    <button class="btn-primary" onclick="refineDraft('${d.draft_id}')" style="padding: 0.5rem 1rem; border-radius: 8px; font-size: 0.78rem;" id="btn-refine-${d.draft_id}">Refine Copy</button>
                </div>
            </div>
            ` : ''}

            ${d.appeal_feedback ? `
            <div class="feedback-section">
                <div class="feedback-label">💡 Curation Feedback & Suggestions</div>
                <div class="feedback-block">${esc(d.appeal_feedback)}</div>
            </div>
            ` : ''}
            ${d.state === 'pending_review' ? `
            <div class="draft-actions">
                <button class="btn-approve" onclick="approveReject('${d.draft_id}', true)">✅ Approve & Publish</button>
                <button class="btn-reject" onclick="approveReject('${d.draft_id}', false)">❌ Reject</button>
            </div>` : ''}
        </div>
    `).join('');
}

function esc(s) {
    if (!s) return '';
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

async function approveReject(draftId, approved) {
    if (!approved) {
        try {
            const res = await fetch(API + '/api/drafts/' + draftId + '/reject', { method: 'POST' });
            if (!res.ok) throw new Error(await res.text());
            toast('Draft rejected and logged for Pioneer Adaptive Inference feedback.', 'info');
            loadDrafts();
        } catch (e) {
            toast('Action failed: ' + e.message, 'error');
        }
        return;
    }

    const action = {
        draft_id: draftId,
        approver_username: 'admin',
        approved: true,
    };
    const discordEl = document.getElementById(`discord-copy-${draftId}`);
    const linkedinEl = document.getElementById(`linkedin-copy-${draftId}`);
    const blogEl = document.getElementById(`blog-copy-${draftId}`);
    if (discordEl) action.edited_discord_copy = discordEl.value;
    if (linkedinEl) action.edited_linkedin_copy = linkedinEl.value;
    if (blogEl) action.edited_blog_copy = blogEl.value;

    try {
        const res = await fetch(API + '/api/drafts/' + draftId + '/action', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(action),
        });
        const data = await res.json();
        
        if (data.publish_result) {
            const ch = data.publish_result.channels || {};
            const failed = Object.entries(ch)
                .filter(([_, r]) => !r.success)
                .map(([name, r]) => `${name} (${r.error || 'unknown error'})`);
            const succeeded = Object.entries(ch)
                .filter(([_, r]) => r.success)
                .map(([name, _]) => name);
                
            let msg = '';
            if (succeeded.length > 0) {
                msg += `✅ Published to: ${succeeded.join(', ')}. `;
            }
            if (failed.length > 0) {
                msg += `❌ Failed: ${failed.join(', ')}.`;
                toast(msg, 'error');
            } else {
                toast(msg, 'success');
            }
        } else {
            toast('Approved ' + (data.new_state || ''), approved ? 'success' : 'info');
        }
        loadDrafts();
    } catch (e) {
        toast('Action failed: ' + e.message, 'error');
    }
}

function setRefinePrompt(draftId, text) {
    const inputEl = document.getElementById(`refine-input-${draftId}`);
    if (inputEl) {
        inputEl.value = text;
        refineDraft(draftId);
    }
}

async function refineDraft(draftId) {
    const inputEl = document.getElementById(`refine-input-${draftId}`);
    const btnEl = document.getElementById(`btn-refine-${draftId}`);
    const instruction = inputEl.value.trim();
    if (!instruction) {
        toast('Please enter a refinement prompt!', 'info');
        return;
    }

    const discordCopy = document.getElementById(`discord-copy-${draftId}`)?.value || '';
    const linkedinCopy = document.getElementById(`linkedin-copy-${draftId}`)?.value || '';
    const blogCopy = document.getElementById(`blog-copy-${draftId}`)?.value || '';

    btnEl.innerHTML = '<span class="spinner" style="margin-right: 0; width: 12px; height: 12px;"></span>';
    btnEl.disabled = true;

    try {
        const payload = {
            instruction: instruction,
            discord_copy: discordCopy,
            linkedin_copy: linkedinCopy,
            blog_copy: blogCopy
        };

        const res = await fetch(API + `/api/drafts/${draftId}/refine`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            throw new Error(await res.text());
        }
        toast('Draft copies refined successfully!', 'success');
        loadDrafts();
    } catch (e) {
        toast('Refinement failed: ' + e.message, 'error');
    } finally {
        btnEl.textContent = 'Refine Copy';
        btnEl.disabled = false;
    }
}

async function runPipeline() {
    const brandId = document.getElementById('brandSelector').value;
    const btn = document.getElementById('btn-pipeline');
    btn.innerHTML = '<span class="spinner"></span> Running…';
    btn.disabled = true;
    try {
        const res = await fetch(API + '/api/pipeline/run?brand_id=' + brandId, { method: 'POST' });
        const data = await res.json();
        toast(`Pipeline done: ${data.articles_crawled} articles → ${data.drafts_created} drafts`, 'success');
        loadDrafts();
    } catch (e) {
        toast('Pipeline failed: ' + e.message, 'error');
    } finally {
        btn.innerHTML = '⚡ Run Full Pipeline';
        btn.disabled = false;
    }
}

async function triggerCrawl() {
    const brandId = document.getElementById('brandSelector').value;
    try {
        toast('Crawling feeds…', 'info');
        const res = await fetch(API + '/api/crawl?brand_id=' + brandId, { method: 'POST' });
        const articles = await res.json();
        toast(`Crawl complete: ${articles.length} relevant articles found.`, 'success');
    } catch (e) {
        toast('Crawl failed: ' + e.message, 'error');
    }
}

// Initial load
loadBrands().then(() => loadDrafts());

// --- Brand Settings UI ---
let currentBrandsConfig = {};

async function openBrandSettings() {
    const brandId = document.getElementById('brandSelector').value;
    try {
        const res = await fetch(API + '/api/brands');
        currentBrandsConfig = await res.json();
        const brand = currentBrandsConfig[brandId];
        
        document.getElementById('edit-brand-name').value = brand.name || '';
        document.getElementById('edit-brand-prompt').value = brand.system_prompt || '';
        document.getElementById('edit-brand-seo').value = (brand.seo_pillars || []).join(', ');
        document.getElementById('edit-brand-feeds').value = JSON.stringify(brand.custom_feeds || [], null, 2);
        
        document.getElementById('brand-modal').style.display = 'flex';
    } catch (e) {
        toast('Failed to load brand config: ' + e.message, 'error');
    }
}

function closeBrandSettings() {
    document.getElementById('brand-modal').style.display = 'none';
}

async function saveBrandSettings() {
    const brandId = document.getElementById('brandSelector').value;
    const name = document.getElementById('edit-brand-name').value;
    const prompt = document.getElementById('edit-brand-prompt').value;
    const seoText = document.getElementById('edit-brand-seo').value;
    const feedsText = document.getElementById('edit-brand-feeds').value;
    
    let seo = seoText.split(',').map(s => s.trim()).filter(s => s);
    let feeds = [];
    try {
        if (feedsText.trim()) feeds = JSON.parse(feedsText);
    } catch(e) {
        toast('Invalid JSON for custom feeds', 'error');
        return;
    }
    
    const payload = {
        name: name,
        system_prompt: prompt,
        seo_pillars: seo,
        custom_feeds: feeds
    };
    
    try {
        const res = await fetch(API + '/api/brands/' + brandId, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error('Failed to update');
        toast('Brand settings saved successfully!', 'success');
        closeBrandSettings();
        loadBrands();
    } catch (e) {
        toast('Failed to save settings: ' + e.message, 'error');
    }
}

function openNewBrandModal() {
    document.getElementById('new-brand-id').value = '';
    document.getElementById('new-brand-name').value = '';
    document.getElementById('new-brand-prompt').value = 'You are the AI Curative Editor for this brand.';
    document.getElementById('new-brand-modal').style.display = 'flex';
}

function closeNewBrandModal() {
    document.getElementById('new-brand-modal').style.display = 'none';
}

async function createBrand() {
    const id = document.getElementById('new-brand-id').value;
    const name = document.getElementById('new-brand-name').value;
    const prompt = document.getElementById('new-brand-prompt').value;
    
    const payload = {
        id: id,
        name: name,
        system_prompt: prompt
    };
    
    try {
        const res = await fetch(API + '/api/brands', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        if (!res.ok) {
            const errData = await res.json();
            throw new Error(errData.detail || 'Failed to create brand');
        }
        toast('Brand created successfully!', 'success');
        closeNewBrandModal();
        await loadBrands();
        document.getElementById('brandSelector').value = id;
        loadDrafts();
    } catch (e) {
        toast('Failed to create brand: ' + e.message, 'error');
    }
}
</script>
</body>
</html>"""
