"""Test the manual search endpoint to understand the response format."""
import asyncio
from urllib.parse import urlparse

from playwright.async_api import async_playwright

# The SKU from the URL: /en/lawn-and-garden-tractors/xt2-lx46/13APA2ZN010.html
TEST_SKU = "13APA2ZN010"
TEST_MODEL = "XT2 LX46"
SEARCH_URL = "https://www.cubcadet.ca/en/manualsearchresults"


async def search(model_number: str) -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()

        # Go to the manuals page first to get any required session cookies
        await page.goto("https://www.cubcadet.ca/en/operatorsmanuals", wait_until="domcontentloaded")

        # Dismiss cookie banner
        for sel in ["button:has-text('Accept All Cookies')", "button:has-text('Accept All')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

        # Fill and submit the form
        await page.fill("#manuals-form-model-number", model_number)
        await page.click("button:has-text('Find Your Manual')")
        await page.wait_for_load_state("networkidle", timeout=15_000)

        print(f"=== Search for model: {model_number!r} ===")
        print(f"  URL after submit: {page.url}")

        # Find PDF links
        links = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,100)}))"
        )
        pdf_links = [l for l in links if ".pdf" in l.get("href", "").lower()]
        print(f"  PDF links found: {len(pdf_links)}")
        for l in pdf_links[:20]:
            print(f"    {l.get('text','')!r:50} → {l.get('href','')[:120]}")

        # Also print any "manual" related content
        content = await page.content()
        for i, line in enumerate(content.split("\n")):
            stripped = line.strip()
            if ".pdf" in stripped.lower() and len(stripped) < 500:
                print(f"  HTML line {i}: {stripped[:200]}")

        await browser.close()


asyncio.run(search(TEST_SKU))
print()
asyncio.run(search(TEST_MODEL))
