# ruff: noqa: E501
"""White-label AI Summarist & Copywriter Agent (Curator).

Phase 2 of the pipeline. Ingests scraped articles from the crawler,
generates a multi-platform PostDraft (Discord, LinkedIn, Blog),
and runs fact-checking guardrails. It applies dynamic branding to
ensure the tone conforms to the tenant's configured community tone.
"""

from __future__ import annotations

import json
import logging

import json
import os

with open(os.path.join("prompts", "curator_prompts.json"), "r", encoding="utf-8") as _f:
    _PROMPTS = json.load(_f)

import os
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import fal_client
import httpx
from google import genai
from pydantic import BaseModel, HttpUrl

from schemas.pydantic_models import (
    DraftState,
    ExtractedEntities,
    PostDraft,
    SourceArticle,
)
from tenacity import retry, wait_exponential, stop_after_attempt

# Optional ChromaDB for RAG memory
try:
    import chromadb
    chroma_client = chromadb.PersistentClient(path="./chroma_db")
except ImportError:
    chroma_client = None

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Brand system prompt – shapes the generative tone
SYSTEM_INSTRUCTION = _PROMPTS["SYSTEM_INSTRUCTION"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def initialize_gemini_client(brand_id: str = "default") -> Any:
    """Create and return a ``google.genai.Client`` configured for the API."""
    from agents.api_keys import get_brand_api_key
    api_key = get_brand_api_key(brand_id, "GEMINI_API_KEY") or GEMINI_API_KEY
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
    return genai.Client(api_key=api_key)


async def verify_links(urls: List[str]) -> List[str]:
    """Verify list of URLs, returning only those that return 200 OK."""
    verified = []
    async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
        for url in urls:
            try:
                resp = await client.head(url)
                if resp.status_code == 200:
                    verified.append(url)
            except Exception:
                continue
    return verified


async def generate_cover_image(
    theme_title: str, theme_tags: List[str], brand_id: str = "default"
) -> Optional[str]:
    """Generate a banner artwork using fal.ai, with a robust fallback."""
    fallback_images = [
        "https://images.unsplash.com/photo-1677442136019-21780efad99a?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1620712943543-bcc4688e7485?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1507146426996-ef05306b995a?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?auto=format&fit=crop&w=800&q=80",
        "https://images.unsplash.com/photo-1550751827-4bd374c3f58b?auto=format&fit=crop&w=800&q=80",
    ]
    import hashlib
    hash_val = int(hashlib.md5(theme_title.encode("utf-8")).hexdigest(), 16)
    fallback_image = fallback_images[hash_val % len(fallback_images)]

    from agents.api_keys import get_brand_api_key
    fal_key = get_brand_api_key(brand_id, "FAL_KEY") or os.getenv("FAL_KEY")
    if not fal_key:
        return fallback_image

    os.environ["FAL_KEY"] = fal_key
    prompt = (
        f"Abstract neural network visualization, artificial intelligence, "
        f"cyberpunk, high quality banner, neon purple and blue colors, "
        f"inspired by: {theme_title}. Tags: {', '.join(theme_tags)}"
    )

    try:
        result = await fal_client.subscribe_async(
            "fal-ai/flux/schnell",
            arguments={"prompt": prompt, "image_size": "landscape_16_9"},
        )
        if result and "images" in result and len(result["images"]) > 0:
            return result["images"][0]["url"]
    except Exception:
        pass
    return fallback_image

async def generate_video(
    theme_title: str, theme_tags: List[str], brand_id: str = "default", image_url: str = None
) -> Optional[str]:
    """Generate a short video using fal.ai (Kling or Minimax) for Reels/Shorts."""
    from demo_mocks import is_demo_mode
    if is_demo_mode():
        import asyncio
        await asyncio.sleep(2)
        return "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4"

    from agents.api_keys import get_brand_api_key
    import os
    import logging
    fal_key = get_brand_api_key(brand_id, "FAL_KEY") or os.getenv("FAL_KEY")
    if not fal_key:
        return None

    os.environ["FAL_KEY"] = fal_key
    prompt = (
        f"A cinematic, high quality 3D animation representing: {theme_title}. "
        f"Tags: {', '.join(theme_tags)}. Trending on ArtStation, 4k resolution, smooth motion."
    )

    try:
        # Use Kling Video via fal.ai
        arguments = {"prompt": prompt, "duration": "5", "aspect_ratio": "9:16"}
        if image_url and not image_url.startswith("http://localhost"):
            arguments["image_url"] = image_url
            
        result = await fal_client.subscribe_async(
            "fal-ai/kling-video/v1/standard/text-to-video",
            arguments=arguments,
        )
        if result and "video" in result and "url" in result["video"]:
            return result["video"]["url"]
    except Exception as e:
        logging.getLogger(__name__).warning("Video generation failed: %s", e)
    return None


# ---------------------------------------------------------------------------
# Draft generation
# ---------------------------------------------------------------------------


@retry(wait=wait_exponential(min=2, max=15), stop=stop_after_attempt(3))
async def generate_curated_draft(
    article_content: str,
    brand_id: str = "default",
    entities: Optional[ExtractedEntities] = None,
    *,
    sources: Optional[List[str]] = None,
    previous_feedback: str = "",
) -> PostDraft:
    """Generate a curated ``PostDraft`` from raw article content.
    
    Parameters
    ----------
    article_content:
        The pre-filtered, relevance-scored text body (may include
        Tavily-grounded context appended by the crawler).
    entities:
        Optional extracted entities from the SLM gate (arXiv IDs,
        GitHub URLs, keywords).
    sources:
        Optional list of original source URLs to embed in the draft.

    Returns
    -------
    PostDraft
        A validated Pydantic model ready for human review.
    """
    import random
    from demo_mocks import is_demo_mode
    if is_demo_mode():
        import uuid
        import asyncio
        await asyncio.sleep(1)
        return PostDraft(
            draft_id=uuid.uuid4(),
            brand_id=brand_id,
            state=DraftState.pending_review,
            theme_title="Demo Deep Dive: AlphaFold 3",
            theme_tags=["demo", "ai", "fast"],
            discord_copy="Hey folks! Check out this new AI tech! 🚀",
            linkedin_copy="I'm excited to share this new AI tech. #AI",
            devto_copy="# New AI Tech\n\nThis is a deep dive.",
            medium_copy="<h2>New AI Tech</h2><p>This is a deep dive.</p>",
            newsletter_copy="Hello subscribers! Check out this AI tech.",
            mastodon_copy="New AI tech is out! #AI",
            short_video_script=["This is the first scene.", "This is the second scene."],
            sources=["https://demo.com"]
        )
    
    TRACKS = [
        "News Digest",
        "Deep Dive",
        "Tool Spotlight",
        "Interactive Flashcard"
    ]
    VIBES = ["Academic", "Hype", "Casual"]
    
    selected_track = random.choice(TRACKS)
    selected_vibe = random.choice(VIBES)

    client = initialize_gemini_client(brand_id)

    entity_block = ""
    if entities:
        parts = []
        if entities.arxiv_ids:
            parts.append(f"arXiv IDs: {', '.join(entities.arxiv_ids)}")
        if entities.github_urls:
            parts.append(f"GitHub repos: {', '.join(str(u) for u in entities.github_urls)}")
        if entities.keywords:
            parts.append(f"Keywords: {', '.join(entities.keywords)}")
        if parts:
            entity_block = "\n\n**Extracted Entities:**\n" + "\n".join(parts)

    brand_name = "Default Brand"
    system_instruction = SYSTEM_INSTRUCTION
    try:
        if os.path.exists("config/brands.json"):
            with open("config/brands.json", "r", encoding="utf-8") as f:
                brands = json.load(f)
                if brand_id in brands:
                    brand_name = brands[brand_id].get("name", brand_name)
                    if "system_prompt" in brands[brand_id]:
                        system_instruction = brands[brand_id]["system_prompt"] + "\n\n" + SYSTEM_INSTRUCTION.split("## Tone Guidelines")[1]
    except Exception as e:
        logger.warning("Failed to load brand config for %s: %s", brand_id, e)

    user_prompt = (
        f"Summarise the following NLP/AI content for the {brand_name} community.\n\n"
        f"FORMAT TRACK: {selected_track}\n"
        f"WRITING VIBE: {selected_vibe}\n\n"
        f"---\n{article_content}\n---"
        f"{entity_block}"
    )

    if chroma_client:
        try:
            collection = chroma_client.get_or_create_collection(name=f"brand_memory_{brand_id}")
            results = collection.query(query_texts=[article_content[:500]], n_results=3)
            past_posts = results.get("documents", [[]])[0]
            if past_posts:
                user_prompt += "\n\n**PREVIOUS POSTS:**\n" + "\n".join(past_posts)
        except Exception as e:
            logger.warning("RAG Memory fetch failed: %s", e)

    # Generate Draft with Fact Check Rewrite Loop
    max_retries = 3
    for attempt in range(max_retries):
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=user_prompt,
            config=genai.types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.7,
                response_mime_type="application/json",
                response_schema=PostDraft,
            ),
        )
        draft: PostDraft = response.parsed
        
        # Secondary Verification Pass
        is_factual, reason = await verify_draft_facts(draft, article_content)
        if is_factual:
            break
            
        logger.warning("Fact check failed on attempt %d: %s", attempt + 1, reason)
        if attempt < max_retries - 1:
            user_prompt += f"\n\n**URGENT FACT CHECK FAILURE TO FIX IN REWRITE:**\n{reason}\nEnsure zero hallucinated metrics this time."
    
    verified_sources = await verify_links(draft.original_sources)
    draft.original_sources = verified_sources or (sources or [])
    draft.brand_id = brand_id

    if chroma_client:
        try:
            collection = chroma_client.get_or_create_collection(name=f"brand_memory_{brand_id}")
            collection.add(documents=[draft.summary_short], ids=[str(draft.draft_id)])
        except Exception as e:
            logger.warning("RAG Memory update failed: %s", e)

    cover_url = await generate_cover_image(draft.theme_title, draft.theme_tags, brand_id=brand_id)
    if cover_url:
        draft.cover_image_url = cover_url

    return draft

async def verify_draft_facts(draft: PostDraft, original_content: str) -> tuple[bool, str]:
    """Strict secondary LLM validation pass to catch hallucinated metrics or claims."""
    from demo_mocks import is_demo_mode
    if is_demo_mode():
        return True, "Demo Mode Fast Pass"
        
    client = initialize_gemini_client(draft.brand_id)
    fact_check_prompt = (
        f"Compare the following generated draft summary against the original source text.\n"
        f"If the draft contains ANY hallucinated facts, metrics, or claims not present in the source, reply with 'FAIL: <reason>'.\n"
        f"If the draft is entirely factual based on the source, reply with 'PASS'.\n\n"
        f"**Original Source:**\n{original_content}\n\n"
        f"**Draft Summary:**\n{draft.summary_short}\n"
    )
    fc_resp = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=fact_check_prompt,
        config={"temperature": 0.0, "max_output_tokens": 256}
    )
    if "FAIL" in fc_resp.text.upper():
        return False, fc_resp.text.strip()
    return True, "Passed."


# ---------------------------------------------------------------------------
# Batch curation helper
# ---------------------------------------------------------------------------


async def evaluate_draft_with_judges(draft: PostDraft, brand_id: str) -> PostDraft:
    """Run a multi-agent judge panel to critically score the draft on SEO, Tone, and Engagement."""
    client = initialize_gemini_client(brand_id)
    
    prompt = _PROMPTS["EVALUATE_DRAFT"].format(
        discord_copy=draft.discord_copy,
        linkedin_copy=draft.linkedin_copy,
        blog_copy=draft.blog_copy
    )

    class JudgeResult(BaseModel):
        social_appeal_score: float
        appeal_feedback: str

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=genai.types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=JudgeResult,
            ),
        )
        result: JudgeResult = response.parsed
        draft.social_appeal_score = result.social_appeal_score
        draft.appeal_feedback = result.appeal_feedback
    except Exception as e:
        logger.error("Multi-agent judge failed: %s", e)

    return draft

async def curate_articles(
    articles_content: List[Dict[str, Any]],
    brand_id: str = "default",
) -> List[PostDraft]:
    """Generate drafts for a batch of articles.

    Parameters
    ----------
    articles_content:
        List of dicts with keys ``content``, ``entities`` (optional),
        and ``sources`` (optional list of URL strings).

    Returns
    -------
    list[PostDraft]
        Successfully generated drafts.  Failures are logged and skipped.
    """
    drafts: List[PostDraft] = []
    for item in articles_content:
        try:
            draft = None
            feedback = ""
            max_retries = 3
            
            for attempt in range(max_retries):
                draft = await generate_curated_draft(
                    article_content=item["content"],
                    brand_id=brand_id,
                    entities=item.get("entities"),
                    sources=item.get("sources"),
                    previous_feedback=feedback
                )
                
                # 1. Strict Fact Check
                passed_facts, reason = await verify_draft_facts(draft, item["content"])
                if not passed_facts:
                    feedback = f"FACT CHECK FAILED: {reason}. Please rewrite completely to adhere strictly to the source text."
                    logger.warning(f"Draft failed facts on attempt {attempt+1}. Retrying...")
                    continue
                
                # 2. Multi-Agent Quality Check
                draft = await evaluate_draft_with_judges(draft, brand_id)
                if draft.social_appeal_score < 0.7:
                    feedback = f"QUALITY SCORE TOO LOW ({draft.social_appeal_score}). JUDGE FEEDBACK: {draft.appeal_feedback}. Rewrite to fix these issues."
                    logger.warning(f"Draft failed quality on attempt {attempt+1}. Retrying...")
                    continue
                
                # Passed both checks
                break
                
            if draft:
                if draft.social_appeal_score < 0.7 or not passed_facts:
                    logger.warning("Draft failed all retries. Saving anyway but requires heavy human review.")
                    draft.appeal_feedback = "WARNING: Failed automated quality/fact checks. " + draft.appeal_feedback
                drafts.append(draft)
        except Exception as exc:
            logger.error("Curation failed for an article: %s", exc)
    return drafts


async def cluster_articles(articles: List[SourceArticle], brand_id: str = "default") -> List[List[SourceArticle]]:
    """Cluster articles into semantic groups using Gemini."""
    if not articles:
        return []
    if len(articles) == 1:
        return [[articles[0]]]

    client = initialize_gemini_client(brand_id)

    # List articles with indices
    article_list_text = ""
    for idx, article in enumerate(articles):
        article_list_text += f"Index: {idx}\nTitle: {article.title}\nSummary: {article.content_raw[:300]}\n\n"

    cluster_instruction = _PROMPTS["CLUSTER_INSTRUCTION"]

    prompt = f"Cluster these articles:\n\n{article_list_text}"

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={
                "system_instruction": cluster_instruction,
                "temperature": 0.1,
                "response_mime_type": "application/json",
            },
        )
        raw_text = response.text.strip()
        if raw_text.startswith("```"):
            lines = raw_text.split("\n")
            raw_text = "\n".join(
                line for line in lines if not line.strip().startswith("```")
            )

        groups: List[List[int]] = json.loads(raw_text)

        # Build SourceArticle groups
        clustered: List[List[SourceArticle]] = []
        seen_indices = set()
        for group in groups:
            cluster = []
            for idx in group:
                if 0 <= idx < len(articles) and idx not in seen_indices:
                    cluster.append(articles[idx])
                    seen_indices.add(idx)
            if cluster:
                clustered.append(cluster)

        # Add any missed articles as single-item groups
        for idx, article in enumerate(articles):
            if idx not in seen_indices:
                clustered.append([article])

        return clustered
    except Exception as exc:
        logger.error(
            "Failed to cluster articles with Gemini: %s. Falling back to single-article groups.",
            exc,
        )
        return [[a] for a in articles]


async def refine_draft_with_instruction(
    draft: PostDraft,
    instruction: str,
) -> PostDraft:
    """Refine/rewrite draft copies using Gemini based on a user prompt/instruction."""
    client = initialize_gemini_client()

    refine_instruction = _PROMPTS["REFINE_INSTRUCTION"].format(
        instruction=instruction,
        theme_title=draft.theme_title,
        summary_short=draft.summary_short,
        discord_copy=draft.discord_copy,
        linkedin_copy=draft.linkedin_copy,
        blog_copy=draft.blog_copy
    )

    prompt = "Refine the draft copies based on the instruction."
    logger.info("Refining draft %s with instruction: %s", draft.draft_id, instruction)

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={
            "system_instruction": refine_instruction,
            "temperature": 0.5,
            "max_output_tokens": 8192,
            "response_mime_type": "application/json",
        },
    )

    raw_text = response.text.strip()
    if raw_text.startswith("```"):
        lines = raw_text.split("\n")
        raw_text = "\n".join(
            line for line in lines if not line.strip().startswith("```")
        )

    payload = json.loads(raw_text)

    # Return the updated draft object
    updated_draft = draft.model_copy(
        update={
            "theme_title": payload.get("theme_title", draft.theme_title),
            "summary_short": payload.get("summary_short", draft.summary_short),
            "discord_copy": payload.get("discord_copy", draft.discord_copy),
            "linkedin_copy": payload.get("linkedin_copy", draft.linkedin_copy),
            "blog_copy": payload.get("blog_copy", draft.blog_copy),
            "theme_tags": payload.get("theme_tags", draft.theme_tags),
            "social_appeal_score": payload.get(
                "social_appeal_score", draft.social_appeal_score
            ),
            "appeal_feedback": payload.get("appeal_feedback", draft.appeal_feedback),
        }
    )
    return updated_draft
