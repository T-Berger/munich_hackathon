import asyncio
import edge_tts
import sys

async def generate_audio():
    print("Generating demo_audio.mp3 with edge-tts...")
    
    script = (
        "Welcome to the Munich NLP Curated Agent. ... We've built an autonomous, whitelabel solution that manages "
        "multiple brands from a single deployment. ... "
        
        "As shown in our architecture, our Fast API backend orchestrates crawling, curation, and fact-checking using Gemini 2 point 5. ... "
        "Setup is instant. ... Just sync your environment and you're live. ... "
        
        "Let's dive into the dashboard. ... First, our AI Auto-Discovery analyzes your brand's SEO pillars and automatically "
        "sources high-quality R S S feeds, like Arxiv categories and tech blogs. ... "
        
        "When the pipeline runs, it scrapes hundreds of articles, clusters them semantically, and generates draft posts. ... "
        "Crucially, it runs a strict fact-checking loop against the raw text to guarantee zero hallucinations. ... "
        
        "As a curator, I can interactively refine the copy using custom prompts to perfectly align with our brand identity. ... "
        
        "For visuals, our Fal AI integration renders a stunning, animated background video directly in the dashboard! ... "
        
        "When we click Approve and Publish, the content is instantly fired across our channels, including "
        "an automated Discord webhook that posts the documents directly to our community servers. ... "
        
        "Finally, if a draft misses the mark, clicking Reject triggers the Pioneer Adaptive Feedback Loop. ... "
        "The agent logs the negative example, ensuring the model dynamically adapts and never makes the same mistake twice. ... "
        
        "This is the future of curated social media. ... Thank you!"
    )
    
    # Christopher is a very high quality neural voice
    voice = "en-US-ChristopherNeural"
    
    communicate = edge_tts.Communicate(script, voice, rate="-2%")
    await communicate.save("demo_audio.mp3")
    print("Saved as demo_audio.mp3")

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(generate_audio())
