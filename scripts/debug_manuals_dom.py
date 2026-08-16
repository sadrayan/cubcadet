"""
Deep inspect the Manuals accordion section — find what data attrs the
download links carry, and capture the PDF URL when the modal is accepted.
"""
import asyncio

from playwright.async_api import async_playwright

PRODUCT_URL = "https://www.cubcadet.ca/en/lawn-and-garden-tractors/xt2-lx42/13APA1TEA10.html"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        captured_pdfs: list[str] = []

        async def on_response(resp):
            url = resp.url
            if ".pdf" in url.lower():
                print(f"  [PDF NET] {resp.status} {url}")
                captured_pdfs.append(url)

        page.on("response", on_response)

        await page.goto(PRODUCT_URL, wait_until="domcontentloaded", timeout=30_000)

        # Dismiss overlay
        for sel in ["button:has-text('Accept All Cookies')", "button:has-text('Accept All')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=3000):
                    await btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

        # Click "Manuals" tab
        manuals_tab = page.locator("a.nav-link.icon.manuals, a[id*='heading-manuals']").first
        if await manuals_tab.is_visible(timeout=5000):
            await manuals_tab.click()
            print("Clicked Manuals tab")
            await asyncio.sleep(2)

        # Dump the manuals section HTML
        print("\n=== MANUALS SECTION HTML ===")
        manuals_html = await page.eval_on_selector(
            "#manualsCollapse-13APA1TEA10, [id*='manualsCollapse'], [id*='manuals-collapse']",
            "el => el ? el.outerHTML : 'NOT FOUND'"
        )
        print(manuals_html[:3000])

        # Dump data attributes of all download links
        print("\n=== DOWNLOAD LINK DATA ATTRIBUTES ===")
        dl_attrs = await page.eval_on_selector_all(
            "a.manual-download-link, [class*='manual-download']",
            """els => els.map(e => {
                const attrs = {};
                for (const a of e.attributes) { attrs[a.name] = a.value; }
                return { text: e.innerText.trim(), attrs, parentHTML: e.parentElement ? e.parentElement.outerHTML.slice(0,400) : '' };
            })"""
        )
        for item in dl_attrs:
            print(f"\n  text={item['text']!r}")
            print(f"  attrs={item['attrs']}")
            print(f"  parent: {item['parentHTML'][:300]}")

        # Click the first Download link and watch for popup/new page
        print("\n=== CLICK DOWNLOAD → WATCH FOR POPUP ===")
        first_dl = page.locator("a.manual-download-link").first
        if await first_dl.is_visible(timeout=3000):
            async with context.expect_page(timeout=8000) as new_page_info:
                await first_dl.click()
                print("  Clicked download link")

            try:
                new_page = await new_page_info.value
                await new_page.wait_for_load_state("domcontentloaded", timeout=8000)
                print(f"  New page URL: {new_page.url}")
                await new_page.close()
            except Exception as e:
                print(f"  No popup: {e}")

        # After click — check for modal
        await asyncio.sleep(2)
        print("\n=== MODAL / DIALOG AFTER CLICK ===")
        modal_html = await page.eval_on_selector_all(
            ".modal.show, .modal[style*='display: block'], [role='dialog'], .cc-modal, [id*='manualDisclaimerModal'], [class*='disclaimer']",
            "els => els.map(e => ({id: e.id, cls: e.className.slice(0,80), html: e.outerHTML.slice(0, 1000)}))"
        )
        for m in modal_html:
            print(f"\n  id={m.get('id')} cls={m.get('cls')}")
            print(f"  {m.get('html','')[:800]}")

        # Check all buttons currently visible
        print("\n=== ALL VISIBLE BUTTONS ===")
        btns = await page.eval_on_selector_all(
            "button, a[class*='btn']",
            "els => els.filter(e => e.offsetParent !== null).map(e => ({text: e.innerText.trim().slice(0,60), id: e.id, cls: e.className.slice(0,60), href: e.href || ''}))"
        )
        for b in btns:
            text = b.get("text", "").strip()
            if text:
                print(f"  {text!r:50} id={b.get('id',''):30} cls={b.get('cls','')[:50]}")

        print("\n=== FINAL CAPTURED PDF URLS ===")
        for u in captured_pdfs:
            print(f"  {u}")

        await browser.close()


asyncio.run(main())
