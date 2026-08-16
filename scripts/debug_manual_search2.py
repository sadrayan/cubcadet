"""Deep debug: intercept network requests after form submit to find manual API."""
import asyncio
import json

from playwright.async_api import async_playwright

TEST_SKU = "13APA2ZN010"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()

        captured = []

        async def on_response(response):
            url = response.url
            if any(k in url for k in ["manual", "pdf", "document", "search", "sfcc", "demandware"]):
                try:
                    body = await response.text()
                    captured.append({"url": url, "status": response.status, "body_len": len(body), "body_snippet": body[:300]})
                except Exception:
                    captured.append({"url": url, "status": response.status})

        page.on("response", on_response)

        await page.goto("https://www.cubcadet.ca/en/operatorsmanuals", wait_until="networkidle")

        # Dismiss cookie banner
        for sel in ["button:has-text('Accept All Cookies')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=3000):
                    await btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

        # Fill and submit
        await page.fill("#manuals-form-model-number", TEST_SKU)

        print(f"Submitting search for SKU: {TEST_SKU}")
        async with page.expect_navigation(wait_until="networkidle", timeout=15_000):
            await page.click("button:has-text('Find Your Manual')")

        print(f"Final URL: {page.url}")

        # Look at the full page content
        content = await page.content()
        print(f"Page length: {len(content)}")

        # Search for anything that looks like a manual result
        result_indicators = ["manual-result", "no-result", "manuals-results", "search-result", "pdf", "download"]
        for indicator in result_indicators:
            if indicator.lower() in content.lower():
                # Find and print context around this
                idx = content.lower().find(indicator.lower())
                print(f"\n  Found '{indicator}' at {idx}:")
                print(f"  Context: ...{content[max(0,idx-100):idx+200]}...")

        print("\n=== Captured network requests ===")
        for r in captured:
            print(f"  {r['status']} {r['url'][:120]}")
            if r.get("body_snippet"):
                print(f"    body: {r['body_snippet'][:200]}")

        # Try to find any links or elements that look like manuals
        print("\n=== Links with 'manual' in href or text ===")
        links = await page.eval_on_selector_all(
            "a",
            "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,100)}))"
        )
        for l in links:
            if "manual" in l.get("text", "").lower() or "manual" in l.get("href", "").lower():
                print(f"  {l}")

        # Print all text content of the main area
        main_text = await page.eval_on_selector_all(
            "#main, .container, main",
            "els => els.slice(0,3).map(e => e.innerText.trim().slice(0,500))"
        )
        print("\n=== Main content text ===")
        for t in main_text:
            print(f"  {t[:500]}")

        await browser.close()


asyncio.run(main())
