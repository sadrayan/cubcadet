"""Verify the new catalog paths produce product URLs."""
import asyncio
import sys

sys.path.insert(0, "src")

from cubcadet.ingestion.scraper import CubCadetScraper, CATALOG_PATHS
from cubcadet.config import settings
from urllib.parse import urljoin

from playwright.async_api import async_playwright


async def main() -> None:
    scraper = CubCadetScraper(headless=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (compatible; CubCadetResearchBot/1.0)"
        )
        for path in CATALOG_PATHS:
            url = urljoin(settings.base_url, path)
            print(f"\n=== {url} ===")
            try:
                urls = await scraper._scrape_category(context, url)
                print(f"  Products found: {len(urls)}")
                for u in sorted(urls)[:5]:
                    print(f"  {u}")
                if len(urls) > 5:
                    print(f"  ... and {len(urls)-5} more")
            except Exception as e:
                print(f"  ERROR: {e}")
        await context.close()
        await browser.close()


asyncio.run(main())
