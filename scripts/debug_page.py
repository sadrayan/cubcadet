"""Debug script: inspect a single product page to find manual link patterns."""
import asyncio
import sys
from urllib.parse import urljoin

from playwright.async_api import async_playwright

TEST_URL = "https://www.cubcadet.ca/en/lawn-and-garden-tractors/xt2-lx46/13APA2ZN010.html"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(TEST_URL, wait_until="domcontentloaded", timeout=30_000)

        # Try to dismiss overlays
        for sel in ["button:has-text('Accept')", "button:has-text('Accept All')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

        print("=== ALL LINKS ===")
        links = await page.eval_on_selector_all("a[href]", "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,80)}))")
        for l in links:
            text = l.get("text", "")
            href = l.get("href", "")
            if "pdf" in href.lower() or "manual" in text.lower() or "download" in text.lower():
                print(f"  TEXT: {text!r:60}  HREF: {href}")

        print("\n=== ALL TABS / BUTTONS ===")
        tabs = await page.eval_on_selector_all(
            "button, [role='tab'], [data-toggle='tab']",
            "els => els.map(e => ({tag: e.tagName, text: e.innerText.trim().slice(0,60), id: e.id, cls: e.className}))"
        )
        for t in tabs:
            print(f"  {t.get('tag'):8} id={t.get('id'):30} text={t.get('text')!r:50} cls={t.get('cls','')[:40]}")

        print("\n=== Clicking all tabs... ===")
        for tab in tabs:
            text = tab.get("text", "")
            if any(k in text.lower() for k in ["spec", "manual", "document", "support", "download"]):
                print(f"  Clicking: {text!r}")
                try:
                    btn = page.locator(f"button:has-text('{text}')").first
                    await btn.click()
                    await asyncio.sleep(1.5)
                except Exception as e:
                    print(f"    Error: {e}")

        print("\n=== POST-CLICK PDF LINKS ===")
        links2 = await page.eval_on_selector_all("a[href]", "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,80)}))")
        pdf_links = [l for l in links2 if ".pdf" in l.get("href", "").lower()]
        for l in pdf_links:
            print(f"  TEXT: {l.get('text','')!r:60}  HREF: {l.get('href','')}")

        if not pdf_links:
            print("  (none found - dumping page source snippet)")
            content = await page.content()
            for i, line in enumerate(content.split("\n")):
                if "pdf" in line.lower() or "manual" in line.lower():
                    print(f"  line {i}: {line.strip()[:150]}")

        await browser.close()


asyncio.run(main())
