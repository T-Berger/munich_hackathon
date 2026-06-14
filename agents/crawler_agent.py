# ruff: noqa: E501, E402
"""White-label Feed Crawler Agent.

Phase 1 of the pipeline.  Asynchronously scrapes RSS feeds, runs Tavily
web-search expansions for context grounding, and yields validated
``SourceArticle`` models for the downstream curator.
"""

from __future__ import annotations

import logging
import os
import json
import datetime
from typing import Any, Dict, List, Optional
from xml.etree.ElementTree import ParseError as XMLParseError

import httpx
from tenacity import retry, wait_exponential, stop_after_attempt

from schemas.pydantic_models import ContentOrigin, ExtractedEntities, SourceArticle

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration – feeds & API keys
# ---------------------------------------------------------------------------

# Default curated RSS feeds (extend via env or config file)
DEFAULT_FEEDS: List[Dict[str, str]] = [
    {
        "url": "https://arxiv.org/rss/cs.CL",
        "origin": "arXiv",
        "label": "arXiv Computation & Language",
    },
    {
        "url": "https://arxiv.org/rss/cs.AI",
        "origin": "arXiv",
        "label": "arXiv Artificial Intelligence",
    },
    {
        "url": "https://arxiv.org/rss/cs.NE",
        "origin": "arXiv",
        "label": "arXiv Neural and Evolutionary Computing",
    },
    {
        "url": "https://arxiv.org/rss/cs.LG",
        "origin": "arXiv",
        "label": "arXiv Machine Learning",
    },
    {
        "url": "https://raw.githubusercontent.com/huangboming/huggingface-daily-paper-feed/refs/heads/main/feed.xml",
        "origin": "arXiv",
        "label": "Hugging Face Daily Papers",
    },
    {
        "url": "https://reddit.com/r/MachineLearning/.rss",
        "origin": "Reddit",
        "label": "r/MachineLearning",
    },
    {
        "url": "https://reddit.com/r/LocalLLaMA/.rss",
        "origin": "Reddit",
        "label": "r/LocalLLaMA",
    },
    {
        "url": "https://reddit.com/r/ArtificialInteligence/.rss",
        "origin": "Reddit",
        "label": "r/ArtificialInteligence",
    },
    {
        "url": "https://reddit.com/r/singularity/.rss",
        "origin": "Reddit",
        "label": "r/singularity",
    },
    {
        "url": "https://reddit.com/r/artificial/.rss",
        "origin": "Reddit",
        "label": "r/artificial",
    },
    {
        "url": "https://reddit.com/r/OpenAI/.rss",
        "origin": "Reddit",
        "label": "r/OpenAI",
    },
    {
        "url": "https://reddit.com/r/ClaudeAI/.rss",
        "origin": "Reddit",
        "label": "r/ClaudeAI",
    },
    {
        "url": "https://huggingface.co/blog/feed.xml",
        "origin": "Blog",
        "label": "Hugging Face Blog",
    },
    {
        "url": "https://openai.com/feed.xml",
        "origin": "Blog",
        "label": "OpenAI Blog",
    },
    {
        "url": "https://deepmind.google/blog/feed/basic/",
        "origin": "Blog",
        "label": "Google DeepMind Blog",
    },
    {
        "url": "https://blog.langchain.dev/rss/",
        "origin": "Blog",
        "label": "LangChain Blog",
    },
    {
        "url": "https://rsshub.bestblogs.dev/anthropic/news",
        "origin": "Blog",
        "label": "Anthropic News (Community)",
    },
    {
        "url": "https://research.facebook.com/feed/",
        "origin": "Blog",
        "label": "Meta Research Blog",
    },
    {
        "url": "https://pytorch.org/feed.xml",
        "origin": "Blog",
        "label": "PyTorch Blog",
    },
    {
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "origin": "Blog",
        "label": "TechCrunch AI",
    },
    {
        "url": "https://venturebeat.com/category/ai/feed/",
        "origin": "Blog",
        "label": "VentureBeat AI",
    },
    {
        "url": "https://www.technologyreview.com/feed/topic/ai/",
        "origin": "Blog",
        "label": "MIT Tech Review AI",
    },
    {
        "url": "https://aws.amazon.com/blogs/machine-learning/feed/",
        "origin": "Blog",
        "label": "AWS Machine Learning Blog",
    },
    {
        "url": "https://thegradient.pub/rss/",
        "origin": "Blog",
        "label": "The Gradient",
    },
    {
        "url": "https://www.marktechpost.com/feed/",
        "origin": "Blog",
        "label": "MarkTechPost",
    },
    {
        "url": "https://hnrss.org/newest?q=machine+learning+OR+LLM+OR+transformer+OR+generative+AI",
        "origin": "Other",
        "label": "Hacker News AI/ML",
    },
]

TAVILY_API_KEY: str = os.getenv("TAVILY_API_KEY", "")
PIONEER_API_KEY: str = os.getenv("PIONEER_API_KEY", os.getenv("FASTINO_API_KEY", ""))

# Minimum SLM relevance score to keep an article
RELEVANCE_THRESHOLD: float = float(os.getenv("RELEVANCE_THRESHOLD", "0.40"))

def log_pioneer_feedback(text: str, entities: dict, outcome: str = "rejected"):
    """Log Pioneer GLiNER2 extractions for human-in-the-loop adaptive inference."""
    try:
        feedback = {
            "text": text,
            "extracted_entities": entities,
            "human_outcome": outcome,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()
        }
        with open("pioneer_feedback.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(feedback) + "\n")
    except Exception as e:
        logger.error(f"Failed to log Pioneer feedback: {e}")


# ---------------------------------------------------------------------------
# RSS feed parsing
# ---------------------------------------------------------------------------


async def fetch_with_playwright(url: str) -> str:
    """Fallback fetch method using a headless Chromium browser with stealth.

    This is invoked if httpx receives a 403 or similar anti-bot block.
    """
    from playwright.async_api import async_playwright
    from playwright_stealth import stealth_async

    logger.info("Spawning Playwright (Stealth) to bypass anti-bot for: %s", url)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Set a convincing user agent and viewport
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080},
            has_touch=False,
            is_mobile=False,
        )
        page = await context.new_page()
        # Apply stealth scripts to evade WebDriver detection
        await stealth_async(page)
        
        try:
            # Add some slight variation to timeout to mimic human behavior
            import random
            await page.goto(url, timeout=30000 + random.randint(1000, 5000), wait_until="domcontentloaded")
            content = await page.content()
            return content
        except Exception as e:
            logger.error("Playwright stealth fallback failed for %s: %s", url, e)
            return ""
        finally:
            await browser.close()

async def fetch_rss_feed(
    client: httpx.AsyncClient,
    feed_url: str,
    origin: str,
) -> List[Dict[str, Any]]:
    """Fetch and parse an RSS/Atom feed into raw dicts.

    Uses ``feedparser`` for robust XML handling. If httpx gets a 403/block,
    it falls back to a Playwright headless browser to mimic a human.
    """
    try:
        import feedparser  # lazy import keeps module importable without it

        try:
            resp = await client.get(feed_url, timeout=15.0)
            resp.raise_for_status()
            raw_xml = resp.text
        except (httpx.HTTPStatusError, httpx.RequestError) as fetch_exc:
            # If 403 Forbidden or timeout, trigger Playwright fallback
            logger.warning("HTTP fetch failed (%s), attempting Playwright fallback...", fetch_exc)
            raw_xml = await fetch_with_playwright(feed_url)
            if not raw_xml:
                raise fetch_exc

        parsed = feedparser.parse(raw_xml)
        
        def _extract_image(entry):
            # Check for media content
            if hasattr(entry, 'media_content'):
                for m in entry.media_content:
                    if m.get('url') and m.get('medium') == 'image':
                        return m['url']
            # Check for enclosures
            if hasattr(entry, 'enclosures'):
                for enc in entry.enclosures:
                    if enc.get('type', '').startswith('image/') and enc.get('href'):
                        return enc['href']
            # Check for image inside content/summary
            import re
            content = getattr(entry, "content", [{"value": ""}])[0].get("value", "")
            summary = getattr(entry, "summary", getattr(entry, "description", ""))
            match = re.search(r'<img[^>]+src=["\'](http[^"\']+)["\']', content + summary, re.IGNORECASE)
            if match:
                return match.group(1)
            return None

        entries: List[Dict[str, Any]] = []
        for entry in parsed.entries[:25]:  # cap per-feed volume
            entries.append(
                {
                    "title": getattr(entry, "title", "Untitled"),
                    "url": getattr(entry, "link", ""),
                    "image_url": _extract_image(entry),
                    "content_raw": getattr(
                        entry, "summary", getattr(entry, "description", "")
                    ),
                    "author": getattr(entry, "author", None),
                    "origin": origin,
                }
            )
        logger.info("Parsed %d entries from %s", len(entries), feed_url)
        return entries
    except (XMLParseError, Exception) as exc:
        logger.warning("Feed fetch completely failed for %s: %s", feed_url, exc)
        return []


# ---------------------------------------------------------------------------
# YouTube Transcript Ingestion
# ---------------------------------------------------------------------------

async def fetch_youtube_transcript(video_url: str) -> str:
    """Fetch the transcript of a YouTube video using youtube-transcript-api."""
    from youtube_transcript_api import YouTubeTranscriptApi
    import re
    import urllib.parse
    
    # Extract video ID
    parsed = urllib.parse.urlparse(video_url)
    video_id = None
    if "youtube.com" in parsed.netloc:
        qs = urllib.parse.parse_qs(parsed.query)
        video_id = qs.get("v", [None])[0]
    elif "youtu.be" in parsed.netloc:
        video_id = parsed.path.lstrip("/")
        
    if not video_id:
        return ""
        
    try:
        transcript = YouTubeTranscriptApi.get_transcript(video_id)
        # Format as paragraphs
        text = " ".join([t['text'] for t in transcript])
        return text
    except Exception as e:
        logger.warning("Failed to fetch YouTube transcript for %s: %s", video_id, e)
        return ""


# ---------------------------------------------------------------------------
# Tavily Context Grounding
# ---------------------------------------------------------------------------

@retry(wait=wait_exponential(min=2, max=15), stop=stop_after_attempt(3))
async def tavily_search(
    query: str, max_results: int = 3
) -> tuple[str, List[Dict[str, str]]]:
    """Run an advanced Tavily web search to enrich article context.

    Returns concatenated search result snippets (raw content truncated to 1500 chars)
    and a list of dicts representing the newly found pages.
    """
    if not TAVILY_API_KEY:
        logger.debug("TAVILY_API_KEY not set – skipping context grounding.")
        return "", []

    try:
        from tavily import AsyncTavilyClient  # type: ignore[import-untyped]

        tavily_client = AsyncTavilyClient(api_key=TAVILY_API_KEY)
        results = await tavily_client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced",
            include_raw_content=True,
        )
        snippets = []
        found_pages = []
        for r in results.get("results", []):
            content = r.get("raw_content")
            if not content:
                content = r.get("content", "")
            if len(content) > 1500:
                content = content[:1500] + "... [truncated]"
            snippets.append(f"Source: {r.get('url')}\nContent: {content}")
            found_pages.append(
                {
                    "url": r.get('url', ""),
                    "title": r.get('title', "Tavily Deep Context"),
                    "content": content,
                }
            )
        return "\n---\n".join(snippets), found_pages
    except Exception as exc:
        logger.warning("Tavily search failed: %s", exc)
        return "", []


# ---------------------------------------------------------------------------
# Fastino / Pioneer SLM gate
# ---------------------------------------------------------------------------

@retry(wait=wait_exponential(min=1, max=10), stop=stop_after_attempt(3))
async def slm_classify_relevance(
    title: str, content: str, brand_id: str = "default",
) -> tuple[float, ExtractedEntities]:
    """Tier-1 SLM gate – classifies relevance and extracts entities.

    Uses Pioneer (Fastino) GLiNER2 API for sub-second, fine-grained, structured
    entity extraction when configured. If PIONEER_API_KEY is not set, it falls back
    to our high-performance keyword and regex heuristics.
    """
    import re
    from agents.api_keys import get_brand_api_key

    # --- Real Pioneer/Fastino structured entity extraction if configured ───
    api_key = get_brand_api_key(brand_id, "PIONEER_API_KEY") or PIONEER_API_KEY
    if api_key:
        try:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            # Pioneer OpenAI-compatible endpoint
            payload = {
                "model": "fastino/gliner2-base-v1",
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a structured entity extractor. Identify: 'arxiv_ids', 'github_urls', 'speaker_names', and 'keywords' from the given text.",
                    },
                    {"role": "user", "content": f"Title: {title}\nContent: {content}"},
                ],
                "response_format": {"type": "json_object"},
            }
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    "https://api.pioneer.ai/v1/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=5.0,
                )
                if resp.status_code == 200:
                    res_data = resp.json()
                    content_text = res_data["choices"][0]["message"]["content"]
                    extracted = json.loads(content_text)

                    arxiv_ids = extracted.get("arxiv_ids", [])
                    github_urls = extracted.get("github_urls", [])
                    speaker_names = extracted.get("speaker_names", [])
                    keywords = extracted.get("keywords", [])

                    text_lower = f"{title} {content}".lower()
                    hits = sum(1 for kw in keywords if kw.lower() in text_lower)
                    score = min(hits / 5.0, 1.0)

                    entities = ExtractedEntities(
                        arxiv_ids=arxiv_ids,
                        github_urls=github_urls,
                        speaker_names=speaker_names,
                        keywords=keywords,
                    )
                    logger.info(
                        "Successfully extracted entities using Pioneer SLM: %s",
                        entities,
                    )
                    return score, entities
        except Exception as e:
            logger.warning(
                "Pioneer API call failed (falling back to heuristics): %s", e
            )

    # --- Heuristics Fallback ───────────────────────────────────────────────
    text = f"{title} {content}".lower()

    # --- Keyword scoring (cheap heuristic approximating SLM output) --------
    nlp_keywords = [
        "nlp",
        "language model",
        "transformer",
        "llm",
        "bert",
        "gpt",
        "attention",
        "tokenizer",
        "embedding",
        "fine-tun",
        "rlhf",
        "rag",
        "retrieval",
        "alignment",
        "multilingual",
        "translation",
        "benchmark",
        "dataset",
        "diffusion",
        "generative",
        "neural",
        "deep learning",
        "machine learning",
        "reinforcement",
        "agent",
        "multimodal",
        "vision-language",
        "speech",
        "arxiv",
        "deepseek",
        "claude",
        "gemini",
        "gpt-4",
        "gpt-4o",
        "reasoning model",
        "agentic",
        "open-source",
        "mixture of experts",
        "moe",
        "vllm",
        "ollama",
        "sota",
        "qwen",
        "llama",
        "prompt",
    ]
    hits = sum(1 for kw in nlp_keywords if kw in text)
    score = min(hits / 5.0, 1.0)  # normalise to [0, 1]

    # --- Entity extraction --------------------------------------------------
    arxiv_ids = re.findall(r"\d{4}\.\d{4,5}", text)
    github_urls_raw = re.findall(
        r"https?://github\.com/[^\s\"'<>\)]+", f"{title} {content}"
    )
    entities = ExtractedEntities(
        arxiv_ids=arxiv_ids,
        github_urls=github_urls_raw,  # type: ignore[arg-type]
        keywords=[kw for kw in nlp_keywords if kw in text],
    )
    return score, entities


# ---------------------------------------------------------------------------
# Public crawl orchestrator
# ---------------------------------------------------------------------------


async def crawl_all_feeds(brand_id: str = "default") -> List[SourceArticle]:
    """Crawl all configured feeds asynchronously and filter out low relevance items."""
    from demo_mocks import is_demo_mode
    if is_demo_mode():
        logger.info("[DEMO_MODE] Returning mock articles for instant pipeline execution.")
        import asyncio
        from datetime import datetime
        await asyncio.sleep(2)
        import uuid
        return [
            SourceArticle(
                brand_id=brand_id,
                origin=ContentOrigin.other,
                url=f"https://deepmind.google/discover/blog/alphafold-{uuid.uuid4()}/",
                title="Google DeepMind unveils AlphaFold 3",
                content_raw="AlphaFold 3 predicts the structure of all life's molecules with unprecedented accuracy.",
                relevance_score=1.0,
                discovered_at=datetime.utcnow()
            ),
            SourceArticle(
                brand_id=brand_id,
                origin=ContentOrigin.other,
                url=f"https://www.anthropic.com/news/claude-3-5-sonnet-{uuid.uuid4()}",
                title="Claude 3.5 Sonnet",
                content_raw="Claude 3.5 Sonnet sets new industry benchmarks for reasoning, coding, and vision.",
                relevance_score=1.0,
                discovered_at=datetime.utcnow()
            )
        ]
    
    # Load brand specific feeds
    feeds_to_crawl = DEFAULT_FEEDS
    try:
        if os.path.exists("config/brands.json"):
            with open("config/brands.json", "r") as f:
                brands = json.load(f)
                if brand_id in brands and "custom_feeds" in brands[brand_id]:
                    feeds_to_crawl = brands[brand_id]["custom_feeds"]
    except Exception as e:
        logger.warning("Failed to load custom feeds for %s: %s", brand_id, e)

    logger.info("Starting crawler engine for brand '%s' with %d feeds...", brand_id, len(feeds_to_crawl))
    articles: List[SourceArticle] = []

    # Semantic Deduplication: Fetch recent drafts to prevent spamming
    from db.database import draft_store
    recent_drafts = await draft_store.list_drafts(brand_id=brand_id)
    recent_titles_and_tags = " ".join([d.theme_title + " " + " ".join(d.theme_tags) for d in recent_drafts[:20]]).lower()

    async with httpx.AsyncClient(
        headers={"User-Agent": "AI-Curator-Agent/1.0"},
        follow_redirects=True,
    ) as client:
        for feed_cfg in feeds_to_crawl:
            raw_entries = await fetch_rss_feed(
                client,
                feed_cfg["url"],
                feed_cfg.get("origin", "Other"),
            )

            for entry in raw_entries:
                if not entry.get("url"):
                    continue

                # --- Semantic Deduplication Guardrail ---------------------
                # If the title or primary keywords are already well-covered in recent drafts, skip it
                article_text = (entry.get("title", "") + " " + entry.get("content_raw", "")).lower()
                # A very simple heuristic: if the title words are highly present in recent posts
                words = set(w for w in entry.get("title", "").lower().split() if len(w) > 4)
                if words and len(words.intersection(set(recent_titles_and_tags.split()))) > 3:
                    logger.info("Dropped article due to Stateful Semantic Deduplication: %s", entry.get("title"))
                    continue

                # --- SLM classification -----------------------------------
                score, entities = await slm_classify_relevance(
                    entry.get("title", ""),
                    entry.get("content_raw", ""),
                )

                if score < RELEVANCE_THRESHOLD:
                    logger.debug(
                        "Skipping low-relevance (%.2f): %s",
                        score,
                        entry.get("title"),
                    )
                    continue

                # --- Optional Tavily grounding ----------------------------
                grounded_context = ""
                found_pages = []
                if entities.github_urls or entities.arxiv_ids:
                    query_parts = [entry.get("title", "")]
                    if entities.github_urls:
                        query_parts.append(str(entities.github_urls[0]))
                    if entities.arxiv_ids:
                        query_parts.append(str(entities.arxiv_ids[0]))
                    query = " ".join(query_parts)
                    grounded_context, found_pages = await tavily_search(
                        query, max_results=2
                    )

                content = entry.get("content_raw", "")
                if grounded_context:
                    content += f"\n\n[Tavily Deep Context]\n{grounded_context}"

                origin_str = entry.get("origin", "Other")
                try:
                    origin = ContentOrigin(origin_str)
                except ValueError:
                    origin = ContentOrigin.other

                article = SourceArticle(
                    brand_id=brand_id,
                    origin=origin,
                    url=entry["url"],  # type: ignore[arg-type]
                    title=entry.get("title", "Untitled"),
                    author=entry.get("author"),
                    image_url=entry.get("image_url"),
                    content_raw=content,
                    relevance_score=score,
                )
                articles.append(article)

                # Add the new Tavily pages as source truth
                for page in found_pages:
                    if not page.get("url"):
                        continue
                    if not any(str(a.url) == str(page["url"]) for a in articles):
                        tavily_article = SourceArticle(
                            brand_id=brand_id,
                            origin=ContentOrigin.other,
                            url=page["url"],  # type: ignore[arg-type]
                            title=page["title"],
                            content_raw=page["content"],
                            relevance_score=max(score, 0.8),  # inherit high relevance
                        )
                        articles.append(tavily_article)

        # --- Dynamic Tavily trending topic search ---
        if TAVILY_API_KEY:
            logger.info("Fetching trending AI & NLP topics using Tavily search...")
            trending_queries = [
                "latest machine learning NLP breakthroughs github models this week",
                "trending open source LLM model releases huggingface cs.CL",
                "significant artificial intelligence scientific paper releases",
                "trending deep learning AI github repository repository of the week",
                "latest LLM reasoning models agents open source releases",
                "sota NLP AI tool releases and neural networking advances",
            ]
            for query in trending_queries:
                try:
                    from tavily import AsyncTavilyClient

                    tavily_client = AsyncTavilyClient(api_key=TAVILY_API_KEY)
                    search_results = await tavily_client.search(
                        query=query,
                        max_results=5,
                        search_depth="advanced",
                        include_raw_content=True,
                    )
                    for res in search_results.get("results", []):
                        title = res.get("title", "Trending Topic")
                        url = res.get("url")
                        content = res.get("raw_content") or res.get("content", "")
                        if len(content) > 1500:
                            content = content[:1500] + "... [truncated]"
                        if not url or not content:
                            continue

                        # Score it using the SLM gate
                        score, entities = await slm_classify_relevance(title, content)
                        if score < RELEVANCE_THRESHOLD:
                            continue

                        article = SourceArticle(
                            brand_id=brand_id,
                            origin=ContentOrigin.other,
                            url=url,  # type: ignore[arg-type]
                            title=title,
                            content_raw=content,
                            relevance_score=score,
                        )
                        # Deduplicate by URL
                        if not any(str(a.url) == str(article.url) for a in articles):
                            articles.append(article)
                except Exception as e:
                    logger.warning("Failed to fetch trending topic from Tavily: %s", e)

    logger.info(
        "Crawl complete: %d relevant articles from %d feeds.",
        len(articles),
        len(feeds_to_crawl),
    )
    return articles
