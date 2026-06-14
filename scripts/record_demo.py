import asyncio
import os
from playwright.async_api import async_playwright

async def record_demo():
    print("Starting Playwright to record demo_video.webm...")
    async with async_playwright() as p:
        # Launch browser with screen recording enabled
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            record_video_dir="demo_assets",
            record_video_size={"width": 1280, "height": 720}
        )
        page = await context.new_page()
        
        # 1. Architecture Showcase
        print("Navigating to Architecture Showcase...")
        arch_path = os.path.abspath("architecture_showcase.html")
        await page.goto(f"file:///{arch_path}")
        
        # Give UI time to load architecture and wait while intro voiceover plays
        # "Welcome... We have built a fully autonomous whitelabel solution... architecture... setup..."
        await asyncio.sleep(22)
        
        # 2. Login
        print("Navigating to Dashboard...")
        await page.goto("http://localhost:3000/")
        await asyncio.sleep(8)
        
        # 3. Brand Settings & Auto-Discover Feeds
        print("Opening Brand Settings...")
        await page.click("text=⚙️ Brand Settings")
        await asyncio.sleep(6)
        print("Clicking Auto-Discover...")
        await page.click("text=✨ Auto-Discover Feeds")
        
        # Wait for feeds to populate
        await page.wait_for_selector(".toast.success", timeout=60000)
        await asyncio.sleep(5)
        await page.click("text=Save Changes")
        await asyncio.sleep(8)
        
        # 4. Run Pipeline
        print("Running Pipeline...")
        await page.click("text=⚡ Run Full Pipeline")
        await page.wait_for_selector(".toast.success", timeout=300000)
        await asyncio.sleep(8)
        
        # 5. Refine Copy
        print("Refining Copy...")
        await page.click("text=🔥 More Hype", timeout=5000)
        await asyncio.sleep(1)
        await page.fill("input[placeholder*='e.g. make it brief']", "Make it highly technical")
        await page.click("button:has-text('Refine Copy')")
        
        # Wait for refinement to finish
        await asyncio.sleep(12)
        
        # 6. Generate Video
        print("Generating Video...")
        # Make sure video button is visible
        video_btn = page.locator("button:has-text('✨ Generate Video with Fal.ai')").first
        await video_btn.scroll_into_view_if_needed()
        await video_btn.click()
        
        # Wait for video to finish
        await page.wait_for_selector(".toast.success", timeout=60000)
        await asyncio.sleep(8)
        
        # 7. Approve & Publish (Discord & LinkedIn)
        print("Approving & Publishing...")
        approve_btn = page.locator("button:has-text('✅ Approve & Publish')").first
        await approve_btn.scroll_into_view_if_needed()
        await asyncio.sleep(1)
        await approve_btn.click()
        
        # Wait for publish success
        await page.wait_for_selector(".toast.success", timeout=60000)
        await asyncio.sleep(8)
        
        # 8. Reject (Pioneer)
        print("Rejecting to trigger Pioneer...")
        # Since the first card was approved and disappeared, we reject the next card
        reject_btn = page.locator("button:has-text('❌ Reject')").first
        await reject_btn.scroll_into_view_if_needed()
        await asyncio.sleep(1)
        await reject_btn.click()
        
        await page.wait_for_selector(".toast.info", timeout=10000)
        await asyncio.sleep(8)
        
        # Save video
        video_path = await page.video.path()
        await context.close()
        await browser.close()
        
        os.rename(video_path, "demo_assets/demo_video.webm")
        print(f"Video saved as demo_assets/demo_video.webm")

if __name__ == "__main__":
    asyncio.run(record_demo())
