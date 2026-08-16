"""Inspect the dedicated Operators Manuals page on cubcadet.ca."""
import asyncio

from playwright.async_api import async_playwright

MANUALS_URL = "https://www.cubcadet.ca/en/operatorsmanuals"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(MANUALS_URL, wait_until="networkidle", timeout=30_000)

        # Dismiss overlays
        for sel in ["button:has-text('Accept')", "button:has-text('Accept All')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

        print("=== ALL INPUTS / SELECTS / SEARCH ===")
        inputs = await page.eval_on_selector_all(
            "input, select",
            "els => els.map(e => ({tag: e.tagName, type: e.type, name: e.name, id: e.id, placeholder: e.placeholder, cls: e.className.slice(0,60)}))"
        )
        for i in inputs:
            print(f"  {i}")

        print("\n=== BUTTONS ===")
        btns = await page.eval_on_selector_all(
            "button",
            "els => els.map(e => ({text: e.innerText.trim().slice(0,60), id: e.id, cls: e.className.slice(0,60)}))"
        )
        for b in btns:
            if b.get("text"):
                print(f"  {b}")

        print("\n=== ALL PDF LINKS ===")
        links = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,80)}))"
        )
        pdf_links = [l for l in links if ".pdf" in l.get("href", "").lower()]
        print(f"  Total PDF links: {len(pdf_links)}")
        for l in pdf_links[:20]:
            print(f"  TEXT: {l.get('text','')!r:50}  HREF: {l.get('href','')[:120]}")

        print("\n=== ALL LINKS (first 30 non-nav) ===")
        for l in links[:60]:
            href = l.get("href", "")
            text = l.get("text", "")
            if "operatorsmanuals" in href or "manual" in href.lower() or "pdf" in href.lower():
                print(f"  TEXT: {text!r:50}  HREF: {href[:120]}")

        # Dump a section of the page HTML to understand structure
        print("\n=== PAGE HTML SNIPPET ===")
        content = await page.content()
        lines = content.split("\n")
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped and ("manual" in stripped.lower() or "pdf" in stripped.lower() or "model" in stripped.lower() or "search" in stripped.lower()):
                print(f"  line {i:4}: {stripped[:200]}")

        await browser.close()


asyncio.run(main())
