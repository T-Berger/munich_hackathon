# Feature Bloat Archive

This file isolates code that has been removed from the main codebase because it relies on closed, restricted, or heavily monetized third-party APIs (like the Twitter API) that violate our open-source, fallback-first principles.

## Twitter API Integration (Removed)
The official Twitter API (`tweepy`) integration was removed because the free tier is extremely limited and requires a painful developer signup process that creates friction for self-hosting users. 

Instead of relying on this, the platform now gracefully falls back to using Playwright browser automation to publish content directly if no robust open alternative exists.

### Legacy Code (`agents/publisher_agent.py`)

```python
async def publish_to_twitter(draft: PostDraft) -> Dict[str, Any]:
    """Publish a Twitter/X thread using Tweepy."""
    import tweepy
    import os
    
    api_key = os.getenv("TWITTER_API_KEY")
    api_secret = os.getenv("TWITTER_API_SECRET")
    access_token = os.getenv("TWITTER_ACCESS_TOKEN")
    access_secret = os.getenv("TWITTER_ACCESS_SECRET")
    
    text = draft.discord_copy[:280]
    
    if not all([api_key, api_secret, access_token, access_secret]):
        logger.warning("Twitter API keys missing. Attempting Playwright fallback.")
        return await fallback_playwright_publish("twitter", text)
        
    try:
        client = tweepy.Client(
            consumer_key=api_key,
            consumer_secret=api_secret,
            access_token=access_token,
            access_token_secret=access_secret
        )
        # Limit to 280 characters for simple mock or use thread logic
        text = draft.discord_copy[:280]
        response = client.create_tweet(text=text)
        logger.info("Twitter/X publish succeeded for %s", draft.draft_id)
        return {"success": True, "tweet_id": response.data['id']}
    except Exception as e:
        return {"success": False, "error": str(e)}
```
