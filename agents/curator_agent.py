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
import os
from typing import Any, Dict, List, Optional

import fal_client

from schemas.pydantic_models import (
    DraftState,
    ExtractedEntities,
    PostDraft,
    SourceArticle,
)
from tenacity import retry, wait_exponential, stop_after_attempt

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Brand system prompt – shapes the generative tone
SYSTEM_INSTRUCTION = """\
You are an expert AI Curative Editor and Social Appeal Evaluator.
Your goal is to aggregate dense technical news, papers, and blogs into highly engaging,
insightful, and digestible posts for your specific target community and judge their engagement appeal.

## Tone Guidelines
- Friendly, objective, scientific, and slightly casual ("fun hobby with friends").
- Avoid corporate jargon, excessive marketing hashtags, or clickbait.
- Keep summaries technically precise but accessible.

## LinkedIn Optimization Guidelines
- Keep the LinkedIn post CONCISE and in a NUTSHELL. It should be short, brief, and punchy, suitable for a standard quick read on a feed.
- Start with a compelling hook (e.g. an interesting question, a counter-intuitive fact, or a bold assertion).
- Use clear line breaks and bullet points for readability. Avoid thick blocks of text.
- Always end with an engaging open-ended question to generate community discussion (call to action).
- Include exactly 3-5 relevant, curated hashtags at the very bottom.

## Blog Post Guidelines
- The blog post copy (`blog_copy`) should be a longer, structured, and detailed blog post or article.
- Present the background context, technical details of the breakthrough/methodology, key performance metrics, and implications.
- Use clear headings and structured paragraphs to format this comprehensive overview.

## Social Appeal Evaluation
Assess the draft's appeal for social media (especially LinkedIn and Discord) based on hooks, formatting, and technical value. 
Provide a score between 0.0 and 1.0, and constructive feedback or optimization suggestions.

## Output Requirements
Return a single JSON object with exactly these keys:
{
  "theme_title": "short headline",
  "original_sources": ["url1", "url2"],
  "summary_short": "2-3 sentence abstract",
  "discord_copy": "Discord-formatted post using **bold** and bullet points",
  "linkedin_copy": "CONCISE LinkedIn nutshell post following the guidelines",
  "blog_copy": "Detailed, structured blog post/article copy",
  "theme_tags": ["tag1", "tag2"],
  "social_appeal_score": 0.85,
  "appeal_feedback": "A sentence explaining the score and any small optimization tips",
  "flashcard_question": "Optional trivia question if Flashcard track is selected",
  "flashcard_answer": "Optional trivia answer if Flashcard track is selected",
  "short_video_script": ["Hook line", "Context line", "Value line", "Call to action line"]
}

Only return valid JSON. No markdown fences, no commentary outside the JSON.
"""


# ---------------------------------------------------------------------------
# Gemini client initialisation
# ---------------------------------------------------------------------------


def initialize_gemini_client() -> Any:
    """Create and return a ``google.genai.Client`` configured for the API.

    Raises ``RuntimeError`` when the API key is missing.
    """
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY environment variable is not set. "
            "Please set it before running the curator agent."
        )

    from google import genai  # type: ignore[import-untyped]

    client = genai.Client(api_key=GEMINI_API_KEY)
    return client


async def generate_cover_image(
    theme_title: str, theme_tags: List[str]
) -> Optional[str]:
    """Generate a banner artwork using fal.ai, with a robust fallback."""
    # Curated high-quality abstract tech/AI images from Unsplash
    fallback_images = [
        "https://images.unsplash.com/photo-1677442136019-21780efad99a?auto=format&fit=crop&w=800&q=80",  # AI abstract
        "https://images.unsplash.com/photo-1620712943543-bcc4688e7485?auto=format&fit=crop&w=800&q=80",  # Neural net visualization
        "https://images.unsplash.com/photo-1507146426996-ef05306b995a?auto=format&fit=crop&w=800&q=80",  # Node networking
        "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?auto=format&fit=crop&w=800&q=80",  # Neon fluid wave shape
        "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?auto=format&fit=crop&w=800&q=80",  # Matrix green digital code
        "https://images.unsplash.com/photo-1550751827-4bd374c3f58b?auto=format&fit=crop&w=800&q=80",  # Futuristic circuit board
    ]
    # Deterministically pick a fallback image based on the theme title hash
    import hashlib

    hash_val = int(hashlib.md5(theme_title.encode("utf-8")).hexdigest(), 16)
    fallback_image = fallback_images[hash_val % len(fallback_images)]

    fal_key = os.getenv("FAL_KEY")
    if not fal_key:
        logger.debug("FAL_KEY not set - using curated fallback image.")
        return fallback_image

    os.environ["FAL_KEY"] = fal_key
    prompt = (
        f"Abstract neural network visualization, artificial intelligence, "
        f"cyberpunk, high quality banner, neon purple and blue colors, "
        f"inspired by: {theme_title}. Tags: {', '.join(theme_tags)}"
    )
    logger.info("Generating fal.ai cover image for: %s", theme_title)

    try:
        result = await fal_client.subscribe_async(
            "fal-ai/flux/schnell",
            arguments={"prompt": prompt, "image_size": "landscape_16_9"},
        )
        if result and "images" in result and len(result["images"]) > 0:
            return result["images"][0]["url"]
    except Exception as exc:
        logger.warning(
            "Failed to generate fal.ai cover image (Reason: %s) - using curated fallback image.",
            exc,
        )

    return fallback_image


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
    
    # Select random track and vibe for V2 Multi-Track Curation
    TRACKS = [
        "News Digest (standard round-up of all provided topics)",
        "Deep Dive (focus 80% of the text on the most technical or complex article, ignoring minor ones)",
        "Tool Spotlight (focus heavily on any GitHub repos or practical tools mentioned, explaining how to use them)",
        "Interactive Flashcard (extract a fascinating technical fact from the articles and formulate it as an engaging trivia question and answer for social media)"
    ]
    VIBES = [
        "Academic & Scholarly (professional, precise, analytical)",
        "Hype & Visionary (exciting, futuristic, bold claims, engaging)",
        "Casual & Friendly (accessible, 'fun hobby with friends' tone)"
    ]
    
    selected_track = random.choice(TRACKS)
    selected_vibe = random.choice(VIBES)

    client = initialize_gemini_client()

    # Build the user prompt with entity context
    entity_block = ""
    if entities:
        parts = []
        if entities.arxiv_ids:
            parts.append(f"arXiv IDs: {', '.join(entities.arxiv_ids)}")
        if entities.github_urls:
            parts.append(
                f"GitHub repos: {', '.join(str(u) for u in entities.github_urls)}"
            )
        if entities.keywords:
            parts.append(f"Keywords: {', '.join(entities.keywords)}")
        if parts:
            entity_block = "\n\n**Extracted Entities:**\n" + "\n".join(parts)

    # Load dynamic brand config
    brand_name = "Default Brand"
    system_instruction = SYSTEM_INSTRUCTION
    try:
        if os.path.exists("config/brands.json"):
            with open("config/brands.json", "r") as f:
                brands = json.load(f)
                if brand_id in brands:
                    brand_name = brands[brand_id].get("name", brand_name)
                    # Override the default prompt with the brand's identity prompt
                    if "system_prompt" in brands[brand_id]:
                        system_instruction = brands[brand_id]["system_prompt"] + "\n\n" + SYSTEM_INSTRUCTION.split("## Tone Guidelines")[1]
    except Exception as e:
        logger.warning("Failed to load brand config for %s: %s", brand_id, e)

    user_prompt = (
        f"Summarise the following NLP/AI content for the {brand_name} community.\n\n"
        f"**CRITICAL INSTRUCTION - DYNAMIC CURATION TRACK & VIBE**\n"
        f"You must strictly adopt the following format track and writing vibe for this specific post:\n"
        f"- FORMAT TRACK: {selected_track}\n"
        f"- WRITING VIBE: {selected_vibe}\n\n"
        f"Ensure you append a tag representing the vibe (e.g. 'Vibe: Hype') and the track (e.g. 'Track: Deep Dive') to the `theme_tags` array so the Admin can see it.\n\n"
        f"---\n{article_content}\n---"
        f"{entity_block}"
    )
    if previous_feedback:
        user_prompt += f"\n\n**IMPORTANT PREVIOUS FEEDBACK TO FIX:**\n{previous_feedback}"

    logger.info("Sending curation request to %s for brand %s …", GEMINI_MODEL, brand_id)

    # Call Gemini
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=user_prompt,
        config={
            "system_instruction": system_instruction,
            "temperature": 0.7,
            "max_output_tokens": 8192,
            "response_mime_type": "application/json",
            "response_schema": PostDraft,
        },
    )

    raw_text = response.text.strip()

    # Strip markdown code fences if the model wraps them despite instructions
    if raw_text.startswith("```"):
        lines = raw_text.split("\n")
        raw_text = "\n".join(
            line for line in lines if not line.strip().startswith("```")
        )

    try:
        payload: Dict[str, Any] = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        logger.error("Failed to parse Gemini output: %s\nRaw:\n%s", exc, raw_text)
        raise

    # Merge explicit source URLs if provided
    draft_sources = payload.get("original_sources", [])
    if sources:
        draft_sources = list(set(draft_sources + sources))

    draft = PostDraft(
        brand_id=brand_id,
        state=DraftState.pending_review,
        theme_title=payload.get("theme_title", "Untitled Digest"),
        original_sources=draft_sources,
        summary_short=payload.get("summary_short", ""),
        discord_copy=payload.get("discord_copy", ""),
        linkedin_copy=payload.get("linkedin_copy", ""),
        blog_copy=payload.get("blog_copy", ""),
        theme_tags=payload.get("theme_tags", []),
        social_appeal_score=payload.get("social_appeal_score", 0.0),
        appeal_feedback=payload.get("appeal_feedback"),
        flashcard_question=payload.get("flashcard_question"),
        flashcard_answer=payload.get("flashcard_answer"),
        short_video_script=payload.get("short_video_script"),
    )

    # Attempt to generate a cover image
    cover_url = await generate_cover_image(draft.theme_title, draft.theme_tags)
    if cover_url:
        draft.cover_image_url = cover_url

    logger.info("Draft generated: %s [%s]", draft.theme_title, draft.draft_id)
    return draft

async def verify_draft_facts(draft: PostDraft, original_content: str) -> tuple[bool, str]:
    """Strict secondary LLM validation pass to catch hallucinated metrics or claims."""
    client = initialize_gemini_client()
    fact_check_prompt = (
        f"You are a strict AI Fact-Checker.\n"
        f"Compare the following generated draft summary against the original source text.\n"
        f"If the draft contains ANY hallucinated facts, metrics, or claims not present in the source, reply with 'FAIL: <reason>'.\n"
        f"If the draft is entirely factual based on the source, reply with 'PASS'.\n\n"
        f"**Original Source:**\n{original_content}\n\n"
        f"**Draft Summary:**\n{draft.summary_short}\n"
        f"**Draft Copies:**\n{draft.discord_copy}\n{draft.linkedin_copy}"
    )
    fc_resp = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=fact_check_prompt,
        config={"temperature": 0.0, "max_output_tokens": 256}
    )
    if "FAIL" in fc_resp.text.upper():
        reason = fc_resp.text.strip()
        logger.warning(f"Fact-check failed! Reason: {reason}")
        return False, reason
    return True, "Passed."


# ---------------------------------------------------------------------------
# Batch curation helper
# ---------------------------------------------------------------------------


async def evaluate_draft_with_judges(draft: PostDraft, brand_id: str) -> PostDraft:
    """Run a multi-agent judge panel to critically score the draft on SEO, Tone, and Engagement."""
    client = initialize_gemini_client()
    
    # Load brand config
    seo_pillars = []
    brand_name = "Default Brand"
    try:
        if os.path.exists("config/brands.json"):
            with open("config/brands.json", "r") as f:
                brands = json.load(f)
                if brand_id in brands:
                    brand_name = brands[brand_id].get("name", brand_name)
                    seo_pillars = brands[brand_id].get("seo_pillars", [])
    except Exception:
        pass

    prompt = f"""
You are a panel of 3 Expert AI Judges:
1. SEO Expert: Evaluates alignment with {brand_name}'s SEO Pillars ({', '.join(seo_pillars) if seo_pillars else 'General AI/Tech SEO'}).
2. Brand & Tone Officer: Evaluates if the tone matches the brand's identity and is free of errors.
3. Engagement Strategist: Evaluates the hook, visual appeal, and virality of the content.

Evaluate the following draft:
Headline: {draft.theme_title}
Summary: {draft.summary_short}
Discord Copy: {draft.discord_copy}
LinkedIn Copy: {draft.linkedin_copy}

Provide a combined `social_appeal_score` (0.0 to 1.0) and `appeal_feedback` combining insights from all 3 judges.
"""

    class JudgeResult(BaseModel):
        social_appeal_score: float
        appeal_feedback: str

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={
                "temperature": 0.2,
                "response_mime_type": "application/json",
                "response_schema": JudgeResult,
            },
        )
        result = json.loads(response.text)
        draft.social_appeal_score = result.get("social_appeal_score", draft.social_appeal_score)
        draft.appeal_feedback = result.get("appeal_feedback", draft.appeal_feedback)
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


async def cluster_articles(articles: List[SourceArticle]) -> List[List[SourceArticle]]:
    """Cluster articles into semantic groups using Gemini."""
    if not articles:
        return []
    if len(articles) == 1:
        return [[articles[0]]]

    client = initialize_gemini_client()

    # List articles with indices
    article_list_text = ""
    for idx, article in enumerate(articles):
        article_list_text += f"Index: {idx}\nTitle: {article.title}\nSummary: {article.content_raw[:300]}\n\n"

    cluster_instruction = """\
You are an expert NLP organizer. Your job is to cluster a list of articles by their semantic topic.
Articles discussing the same breakthrough, model release, library, event, or trend must be grouped together.
Articles on completely distinct topics must be in their own separate groups.

Return a JSON array of arrays containing the indices of the grouped articles.
Example:
If articles at index 0 and 2 are about the same new model release, and index 1 is about a completely different event, return:
[[0, 2], [1]]

Only return valid JSON. Do not include markdown fences or any commentary outside the JSON.
"""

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

    refine_instruction = f"""\
You are an expert AI Curative Editor and Social Appeal Evaluator.
The user wants to refine/rewrite the current copies of a curated post draft based on their instruction.

## User's Refinement Instruction
"{instruction}"

## Current Draft State
- Theme Title: {draft.theme_title}
- Short Summary: {draft.summary_short}
- Discord Copy: {draft.discord_copy}
- LinkedIn Copy: {draft.linkedin_copy}
- Blog Copy: {draft.blog_copy or "None"}

Apply the user's refinement instruction (e.g. "make it more hype", "briefly summarize it", "make it more casual", "add more emotion", etc.) carefully and selectively to update the theme_title, summary_short, discord_copy, linkedin_copy, and blog_copy. Maintain the structural guidelines for each format:
- Discord: bold text, bullet points.
- LinkedIn: concise nutshell post.
- Blog post: longer, detailed, structured article.

Re-evaluate the social_appeal_score (0.0 to 1.0) and provide appeal_feedback for the updated draft.

## Output Requirements
Return a single JSON object with exactly these keys:
{{
  "theme_title": "updated short headline",
  "summary_short": "updated 2-3 sentence abstract",
  "discord_copy": "updated Discord copy",
  "linkedin_copy": "updated concise LinkedIn nutshell copy",
  "blog_copy": "updated detailed structured blog post copy",
  "theme_tags": ["tag1", "tag2"],
  "social_appeal_score": 0.85,
  "appeal_feedback": "updated feedback explaining the appeal score"
}}

Only return valid JSON. No markdown fences, no commentary outside the JSON.
"""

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
