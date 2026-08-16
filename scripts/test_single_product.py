"""Quick smoke test: scrape a single product and verify manuals are extracted."""
import asyncio
import sys

sys.path.insert(0, "src")

from cubcadet.ingestion.scraper import CubCadetScraper
from cubcadet.ingestion.database import create_tables, get_session
from cubcadet.ingestion.models import Manual, Product

PRODUCT_URL = "https://www.cubcadet.ca/en/lawn-and-garden-tractors/xt2-lx42/13APA1TEA10.html"


async def main() -> None:
    create_tables()
    scraper = CubCadetScraper(headless=True)
    async with __import__("playwright.async_api", fromlist=["async_playwright"]).async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (compatible; CubCadetResearchBot/1.0; +https://github.com/sadra/cubcadet)"
        )
        await scraper._scrape_product(context, PRODUCT_URL)
        await context.close()
        await browser.close()

    with get_session() as session:
        product = session.query(Product).filter(Product.url == PRODUCT_URL).first()
        if product:
            print(f"Product: {product.model_name} ({product.model_number})")
            manuals = session.query(Manual).filter(Manual.product_id == product.id).all()
            print(f"Manuals found: {len(manuals)}")
            for m in manuals:
                print(f"  {m.pdf_url}")
        else:
            print("ERROR: product not found in DB")


asyncio.run(main())
