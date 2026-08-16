"""Try the US cubcadet.com manuals search and check MTD parent site."""
import asyncio
from playwright.async_api import async_playwright

TEST_MODELS = ["XT2 LX46", "XT1 LT42", "Ultima ZT1 54"]


async def search_us(model: str) -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()

        await page.goto("https://www.cubcadet.com/en_US/content/operators-manuals.html", wait_until="networkidle", timeout=30_000)

        for sel in ["button:has-text('Accept')", "button:has-text('Accept All')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

        content = await page.content()
        print(f"US manuals page title: {page.url}")

        # Look for the form
        inputs = await page.eval_on_selector_all(
            "input[type='text'], input[type='search']",
            "els => els.map(e => ({id: e.id, name: e.name, placeholder: e.placeholder}))"
        )
        print(f"  Inputs: {inputs}")

        # Try filling model number
        model_input = page.locator("input[id*='model'], input[name*='model']").first
        try:
            if await model_input.is_visible(timeout=3000):
                await model_input.fill(model)
                await page.keyboard.press("Enter")
                await page.wait_for_load_state("networkidle", timeout=10_000)
                print(f"  Searched for: {model!r} on US site")
                print(f"  URL: {page.url}")
                links = await page.eval_on_selector_all("a[href]", "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,80)}))")
                pdf_links = [l for l in links if ".pdf" in l.get("href", "").lower()]
                print(f"  PDF links: {len(pdf_links)}")
                for l in pdf_links[:5]:
                    print(f"    {l['text']!r:50} → {l['href'][:100]}")

                main_text = await page.inner_text("main") if await page.locator("main").count() > 0 else ""
                if "no manual" in main_text.lower() or "not found" in main_text.lower():
                    print(f"  Result: No manuals found")
                elif main_text:
                    print(f"  Result text snippet: {main_text[:300]}")
        except Exception as e:
            print(f"  Error: {e}")

        await browser.close()


async def check_mtd_site() -> None:
    """Check if there's an MTD product manuals site with direct PDF links."""
    urls_to_try = [
        "https://www.mtdproducts.com/en_US/content/operators-manuals.html",
        "https://www.cubcadet.com/en_US/content/operators-manuals.html",
    ]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        for url in urls_to_try:
            page = await browser.new_page()
            try:
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                print(f"\nURL: {url} → status: {resp.status}, final: {page.url}")
            except Exception as e:
                print(f"URL: {url} → Error: {e}")
            finally:
                await page.close()
        await browser.close()


asyncio.run(check_mtd_site())
asyncio.run(search_us("XT2 LX46"))
