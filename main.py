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
    await draft_store._init_global()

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
# Auth
# ---------------------------------------------------------------------------

from fastapi import Response
from fastapi.responses import RedirectResponse
from auth0_server_python.auth_types import StartInteractiveLoginOptions, LogoutOptions
from auth import auth0
import os

@app.get("/login", tags=["System"])
async def login(request: Request, response: Response):
    url = await auth0().start_interactive_login(
        options=StartInteractiveLoginOptions(authorization_params=dict(request.query_params)),
        store_options={"request": request, "response": response},
    )
    return RedirectResponse(url, headers=response.headers)

@app.get("/callback", tags=["System"])
async def callback(request: Request, response: Response):
    import logging
    logging.info(f"Callback hit. URL: {request.url}")
    logging.info(f"Cookies received: {request.cookies}")
    try:
        await auth0().complete_interactive_login(
            url=str(request.url), store_options={"request": request, "response": response},
        )
    except Exception as e:
        logging.error(f"Auth0 callback failed: {e}")
        return HTMLResponse(
            content=f"<h1>Login Error</h1><p>Failed to complete login: {e}</p><p>This is usually due to a blocked or expired session cookie. Make sure your browser allows cookies for localhost, and that you accessed the site exactly via <b>{os.getenv('APP_BASE_URL', 'http://localhost:3000')}</b>.</p><a href='/login'>Try Again</a>",
            status_code=400
        )
    return RedirectResponse("/", headers=response.headers)

@app.get("/logout", tags=["System"])
async def logout(request: Request, response: Response):
    url = await auth0().logout(
        options=LogoutOptions(return_to=os.getenv("APP_BASE_URL", "http://localhost:3000")),
        store_options={"request": request, "response": response},
    )
    return RedirectResponse(url, headers=response.headers)

# ---------------------------------------------------------------------------
# Brands
# ---------------------------------------------------------------------------

from auth import verify_token

@app.get("/api/brands", tags=["System"])
async def get_brands(user: dict = Depends(verify_token)) -> Dict[str, Any]:
    """Return configured white-label brands owned by the user."""
    import json
    import os
    username = user.get("sub", "")
    
    brands = {
        "default": {
            "name": "Default Brand",
            "system_prompt": "Fallback",
            "owners": [],
            "env_overrides": {}
        }
    }
    if os.path.exists("config/brands.json"):
        with open("config/brands.json", "r", encoding="utf-8") as f:
            brands = json.load(f)
            
    # Filter brands by owner, but always include 'munichnlp' if it exists in the config
    user_brands = {}
    for bid, bdata in brands.items():
        owners = bdata.get("owners", [])
        if bid == "munich_nlp" or bid == "munichnlp" or not owners or username in owners:
            user_brands[bid] = bdata
            
    # Hard fallback just in case munichnlp isn't even in the config file yet
    if "munichnlp" not in user_brands and "munich_nlp" not in user_brands:
        user_brands["munichnlp"] = {
            "name": "MunichNLP",
            "theme_color": "#7c3aed",
            "brand_icon": "🧠",
            "system_prompt": "You are the AI Curative Editor for MunichNLP.",
            "seo_pillars": ["Open Source AI"],
            "custom_feeds": [],
            "owners": ["admin"],
            "env_overrides": {}
        }
    return user_brands

@app.post("/api/brands/{brand_id}/recommend-feeds", tags=["System"])
async def recommend_feeds(brand_id: str, user: dict = Depends(verify_token)):
    """Use AI to recommend high-quality RSS feeds for the brand."""
    import json
    import os
    from google import genai
    from schemas.pydantic_models import FeedRecommendations
    
    # Get brand
    brands = await get_brands(user)
    if brand_id not in brands:
        raise HTTPException(status_code=404, detail="Brand not found")
        
    brand = brands[brand_id]
    name = brand.get("name", brand_id)
    system_prompt = brand.get("system_prompt", "")
    seo_pillars = brand.get("seo_pillars", [])
    
    prompt = f"""You are an expert AI content marketer and feed researcher.
    Based on the following brand profile, recommend 3 to 5 highly relevant, high-quality, real RSS feed URLs that would be perfect sources of news and articles.
    Examples of good sources: Arxiv categories, Reddit RSS feeds, official tech blogs (OpenAI, Hugging Face), Medium tags, or authoritative news sites.
    
    Brand Name: {name}
    Brand Theme/Tone: {system_prompt}
    SEO Pillars/Topics: {', '.join(seo_pillars)}
    
    Return the response as a JSON list of objects with 'label' and 'url'. Make sure the URLs are actual valid RSS or Atom feeds if possible.
    """
    
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        contents=prompt,
        config=genai.types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=FeedRecommendations,
            temperature=0.4
        )
    )
    
    try:
        data = json.loads(response.text)
        return data.get("feeds", [])
    except Exception as e:
        logger.error(f"Failed to parse recommendations: {e}")
        return []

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
@app.post("/api/drafts/{draft_id}/generate-video", tags=["Media"])
async def trigger_video_generation(draft_id: uuid.UUID, user: dict = Depends(require_editor)) -> PostDraft:
    """Generate a fal.ai video for the draft on-demand."""
    draft = await draft_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    from agents.curator_agent import generate_video
    try:
        video_url = await generate_video(draft.theme_title, draft.theme_tags, brand_id=draft.brand_id, image_url=str(draft.cover_image_url) if draft.cover_image_url else None)
        if video_url:
            draft = draft.model_copy(update={"generated_video_url": video_url})
            await draft_store.save_draft(draft)
        return draft
    except Exception as e:
        logger.error("Failed to generate video for draft %s: %s", draft_id, e)
        raise HTTPException(status_code=500, detail=f"Video generation failed: {str(e)}")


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
        if publish_result.get("all_published") or any(
            ch.get("success") for ch in publish_result.get("channels", {}).values()
        ):
            video_url = publish_result.get("channels", {}).get("video_avatar", {}).get("video_url")
            await draft_store.mark_published(draft_id, generated_video_url=video_url)
            result["new_state"] = DraftState.published.value

    return result


@app.post("/api/drafts/{draft_id}/reject", tags=["Admin"], response_model=Dict[str, Any])
async def reject_draft(draft_id: uuid.UUID, user: dict = Depends(require_editor)) -> Dict[str, Any]:
    """Reject a draft and log feedback for Pioneer Adaptive Inference."""
    draft = await draft_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")

    action = AdminApprovalAction(draft_id=draft_id, approved=False, approver_username=user.get("sub", "admin"))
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
    clusters = await cluster_articles(articles, brand_id=brand_id)
    logger.info("Clustered %d articles into %d topics.", len(articles), len(clusters))

    drafts_created: List[Dict[str, str]] = []

    async def process_cluster(cluster):
        if not cluster:
            return None
        try:
            if len(cluster) == 1:
                article = cluster[0]
                article_content = article.content_raw
                sources = [str(article.url)]
                _score, entities = await slm_classify_relevance(
                    article.title, article.content_raw, brand_id=brand_id
                )
            else:
                titles = " & ".join(a.title for a in cluster)
                logger.info("Curating topic group of %d articles: %s", len(cluster), titles)
                article_content = "\n\n---\n\n".join(
                    f"Title: {a.title}\nSource: {a.url}\nContent: {a.content_raw}"
                    for a in cluster
                )
                sources = list(set(str(a.url) for a in cluster))

                from schemas.pydantic_models import ExtractedEntities

                merged_arxiv = []
                merged_github = []
                merged_speakers = []
                merged_keywords = []
                
                import asyncio
                async def fetch_entities(a):
                    return await slm_classify_relevance(a.title, a.content_raw, brand_id=brand_id)
                
                entity_results = await asyncio.gather(*(fetch_entities(a) for a in cluster))
                for _s, a_ent in entity_results:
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
            return {
                "draft_id": str(draft.draft_id),
                "theme_title": draft.theme_title,
            }
        except Exception as exc:
            group_titles = " / ".join(a.title for a in cluster)
            logger.error("Pipeline step failed for group [%s]: %s", group_titles, exc)
            return None

    import asyncio
    results = await asyncio.gather(*(process_cluster(c) for c in clusters))
    for res in results:
        if res:
            drafts_created.append(res)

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
        with open("config/brands.json", "r", encoding="utf-8") as f:
            brands = json.load(f)
            
    brand_id = payload.get("id", "").strip().lower().replace(" ", "_")
    if not brand_id:
        raise HTTPException(status_code=400, detail="Brand ID is required")
        
    if brand_id in brands:
        raise HTTPException(status_code=400, detail="Brand already exists")
        
    brands[brand_id] = {
        "name": payload.get("name", "New Brand"),
        "theme_color": payload.get("theme_color", "#6c63ff"),
        "brand_icon": payload.get("brand_icon", "🧠"),
        "system_prompt": payload.get("system_prompt", "You are the AI Curative Editor for this brand."),
        "seo_pillars": payload.get("seo_pillars", []),
        "custom_feeds": payload.get("custom_feeds", []),
        "owners": payload.get("owners", [user.get("sub", "admin")]),
        "env_overrides": payload.get("env_overrides", {})
    }
    
    with open("config/brands.json", "w", encoding="utf-8") as f:
        json.dump(brands, f, indent=2, ensure_ascii=False)
        
    return {"status": "ok", "brand_id": brand_id, "brand": brands[brand_id]}


@app.put("/api/brands/{brand_id}", tags=["Brands"])
async def update_brand(brand_id: str, payload: dict, user: dict = Depends(require_admin)) -> dict:
    """Update brand settings in config/brands.json. Admin only."""
    import json
    import os
    if not os.path.exists("config/brands.json"):
        raise HTTPException(status_code=404, detail="Brands config not found.")
    
    with open("config/brands.json", "r", encoding="utf-8") as f:
        brands = json.load(f)
        
    if brand_id not in brands:
        raise HTTPException(status_code=404, detail="Brand not found.")
        
    brands[brand_id]["name"] = payload.get("name", brands[brand_id].get("name"))
    brands[brand_id]["theme_color"] = payload.get("theme_color", brands[brand_id].get("theme_color", "#6c63ff"))
    brands[brand_id]["brand_icon"] = payload.get("brand_icon", brands[brand_id].get("brand_icon", "🧠"))
    brands[brand_id]["system_prompt"] = payload.get("system_prompt", brands[brand_id].get("system_prompt"))
    brands[brand_id]["seo_pillars"] = payload.get("seo_pillars", brands[brand_id].get("seo_pillars", []))
    brands[brand_id]["custom_feeds"] = payload.get("custom_feeds", brands[brand_id].get("custom_feeds", []))
    if "owners" in payload:
        brands[brand_id]["owners"] = payload["owners"]
    if "env_overrides" in payload:
        brands[brand_id]["env_overrides"] = payload["env_overrides"]
    
    with open("config/brands.json", "w", encoding="utf-8") as f:
        json.dump(brands, f, indent=2, ensure_ascii=False)
        
    return {"status": "ok", "brand": brands[brand_id]}


# ---------------------------------------------------------------------------
# Minimal admin dashboard (HTML)
# ---------------------------------------------------------------------------


@app.get("/", tags=["Dashboard"], response_class=HTMLResponse)
async def admin_dashboard(request: Request, response: Response):
    """Serve a minimal admin review dashboard. Redirects to /login if not authenticated."""
    from demo_mocks import is_demo_mode
    if not is_demo_mode():
        user = await auth0().get_user({"request": request})
        if not user:
            return RedirectResponse("/login")
    
    with open("templates/admin_dashboard.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())

