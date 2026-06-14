# MunichNLP – API Keys Configuration Guide

To fully enable all the automated publishing features of the MunichNLP agent pipeline, you will need to acquire various API keys and place them in the `.env` file at the root of your project.

## Core Generative AI
- **`GEMINI_API_KEY`** (Required)
  - **Where to get it:** Google AI Studio (https://aistudio.google.com/app/apikey)
  - **Why:** Used for the core SLM curation, content parsing, and A/B variant generation.

## Publisher Platform Integrations

If any of the following keys are missing, the system will seamlessly fallback to using a locally launched **Playwright** browser to attempt publishing the post automatically.

### Twitter / X
- **Keys Needed:** `TWITTER_API_KEY`, `TWITTER_API_SECRET`, `TWITTER_ACCESS_TOKEN`, `TWITTER_ACCESS_SECRET`
- **Where to get it:** 
  1. Go to the [Twitter Developer Portal](https://developer.twitter.com/en/portal/dashboard).
  2. Create a new "Project" and "App".
  3. Under the "Keys and Tokens" tab, generate your Consumer Keys and Authentication Tokens. Make sure your app has "Read and Write" permissions.

### Mastodon
- **Keys Needed:** `MASTODON_ACCESS_TOKEN`, `MASTODON_API_BASE_URL` (e.g. `https://mastodon.social`)
- **Where to get it:**
  1. Log into your Mastodon instance (e.g., mastodon.social).
  2. Go to **Preferences** > **Development** > **New Application**.
  3. Give it a name, check the `write:statuses` scope, and submit. Copy the "Your access token".

### Dev.to
- **Keys Needed:** `DEVTO_API_KEY`
- **Where to get it:**
  1. Log into Dev.to.
  2. Go to **Settings** > **Extensions**.
  3. Under "DEV API Keys", click "Generate API Key".

### LinkedIn
- **Keys Needed:** `LINKEDIN_ACCESS_TOKEN`
- **Where to get it:**
  1. Go to the [LinkedIn Developer Portal](https://www.linkedin.com/developers/).
  2. Create an App, verify it to a Company Page.
  3. Request the "Share on LinkedIn" product, and generate an OAuth 2.0 access token via the Auth tab.

## Audio & Video Avatars

### ElevenLabs (Podcasts)
- **Keys Needed:** `ELEVENLABS_API_KEY`
- **Where to get it:**
  1. Log into [ElevenLabs](https://elevenlabs.io/).
  2. Click on your profile icon (bottom left) > **Profile + API key**.

### HeyGen (Video Avatar)
- **Keys Needed:** `HEYGEN_API_KEY`
- **Where to get it:**
  1. Log into [HeyGen](https://app.heygen.com/).
  2. Go to **Settings** > **API**.
  3. Generate a new API token.

## Search & Image Assets

### Tavily (Web Search Grounding)
- **Keys Needed:** `TAVILY_API_KEY`
- **Where to get it:** 
  1. Sign up at [Tavily](https://tavily.com/).
  2. Copy the API key from the dashboard.

### Fal.ai (Cover Image Generation)
- **Keys Needed:** `FAL_KEY`
- **Where to get it:**
  1. Sign up at [Fal.ai](https://fal.ai/).
  2. Go to your Dashboard > API Keys to generate one.
