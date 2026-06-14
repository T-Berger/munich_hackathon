# White-Label AI Social Agent - V3 Roadmap

This document outlines the architectural and feature leaps planned for Version 3.

## 1. Multi-modal Web Scraping (Visual AI)
Instead of relying purely on RSS feeds and HTML text parsing, V3 will integrate `playwright` with headless browsers to automatically capture screenshots of complex arXiv architecture diagrams, GitHub graphs, and mathematical formulas. These images will be passed directly to `gemini-1.5-pro` (or later) alongside the text, allowing the AI to "see" the charts and explain visual data in the blog post drafts.

## 2. Agentic RAG Memory (Long-Term Continuity)
Currently, the agent is stateless across runs (other than semantic deduplication). In V3, we will implement a vector database (e.g. `Qdrant` or `ChromaDB`). Before curating a new paper on "Transformers", the agent will query its memory: *"What did I say about Transformers last month?"*
This allows the agent to generate copy like: *"Building on the breakthrough we covered last month, here is the next evolution..."*, creating a persistent, long-term narrative for the White-Label AI community.

## 3. Webhook-based Event Triggers
Instead of relying entirely on a cron-based `APScheduler` at 08:00 AM, V3 will support live webhook listeners. If a highly-starred GitHub repository or a breaking ArXiv paper is published by specific whitelisted authors, the agent will instantly trigger a "Breaking News" pipeline run out-of-band, alerting the admin via Slack immediately.

## 4. Fully Automated Audio Interviews
Building on the V2 TTS generation, V3 will deploy a multi-agent dialogue simulation. Agent A will play the "Host" and Agent B will play the "Author" of the paper. They will dynamically generate an interview script and synthesize a 5-minute podcast episode via advanced TTS models, publishing directly to Spotify RSS feeds as the "White-Label AI Weekly AI Audio Digest".
