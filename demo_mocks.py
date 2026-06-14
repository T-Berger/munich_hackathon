import os
from typing import Dict, Any

def is_demo_mode() -> bool:
    return os.environ.get("DEMO_MODE") == "1"

def get_mock_user_payload() -> Dict[str, Any]:
    return {"sub": "admin", "name": "Demo User", "roles": ["Admin", "Editor"]}

async def mock_fallback_playwright_publish_linkedin(draft: Any) -> Dict[str, Any]:
    import asyncio
    print(f"[DEMO_MODE] Mocking Playwright LinkedIn publish for draft {draft.draft_id}")
    await asyncio.sleep(2)
    return {"linkedin_url": "https://linkedin.com/mock-post"}

async def mock_publish_to_discord(draft: Any) -> Dict[str, Any]:
    import asyncio
    print(f"[DEMO_MODE] Mocking Discord Webhook publish for draft {draft.draft_id}")
    await asyncio.sleep(1)
    return {"success": True}
