"""
Inspect the Specs & Maintenance section of a product page.

Goals:
1. Find the exact selector for the "Specs & Maintenance" tab/accordion
2. Reveal the manual download buttons
3. Click Download → capture the safety modal structure
4. Capture the final PDF URL (via network intercept or href after modal)
"""
import asyncio

from playwright.async_api import async_playwright

PRODUCT_URL = "https://www.cubcadet.ca/en/lawn-and-garden-tractors/xt2-lx42/13APA1TEA10.html"


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)  # visible so we can see what happens
        page = await browser.new_page()

        captured_pdfs: list[str] = []

        async def on_response(resp):
            url = resp.url
            if ".pdf" in url.lower() or "manual" in url.lower() or "download" in url.lower():
                print(f"  [NET] {resp.status} {url[:140]}")
                captured_pdfs.append(url)

        page.on("response", on_response)

        print(f"Loading: {PRODUCT_URL}")
        await page.goto(PRODUCT_URL, wait_until="domcontentloaded", timeout=30_000)

        # Dismiss cookie overlay
        for sel in ["button:has-text('Accept All Cookies')", "button:has-text('Accept All')", "button:has-text('Accept')"]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=3000):
                    await btn.click()
                    await asyncio.sleep(0.5)
                    print(f"  Dismissed overlay: {sel}")
                    break
            except Exception:
                pass

        # ── Dump all tabs / accordion headers ─────────────────────────────
        print("\n=== ALL BUTTONS & TABS ===")
        items = await page.eval_on_selector_all(
            "button, [role='tab'], [data-toggle], summary",
            "els => els.map(e => ({tag: e.tagName, text: e.innerText.trim().slice(0,80), id: e.id, cls: e.className.slice(0,80), role: e.getAttribute('role'), aria: e.getAttribute('aria-expanded')}))"
        )
        for it in items:
            text = it.get("text", "").strip()
            if text:
                role = it.get("role") or ""
            aria = it.get("aria") or ""
            print(f"  {it['tag']:10} | role={role:8} | aria-exp={aria:5} | id={it.get('id',''):30} | text={text!r:.60}")

        # ── Find & click "Specs" or "Specs & Maintenance" ─────────────────
        print("\n=== CLICKING SPECS / MAINTENANCE ===")
        clicked_spec = False
        for text_frag in ["Specs & Maintenance", "Specs", "Specifications", "Maintenance"]:
            for tag in ["button", "[role='tab']", "a", "summary"]:
                sel = f"{tag}:has-text('{text_frag}')"
                try:
                    loc = page.locator(sel).first
                    if await loc.is_visible(timeout=1500):
                        await loc.click()
                        print(f"  Clicked: {sel}")
                        clicked_spec = True
                        await asyncio.sleep(2)
                        break
                except Exception:
                    pass
            if clicked_spec:
                break

        if not clicked_spec:
            print("  WARNING: could not find Specs & Maintenance tab")

        # Scroll to bottom to trigger lazy load
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await asyncio.sleep(1.5)

        # ── Look for Download buttons ──────────────────────────────────────
        print("\n=== DOWNLOAD BUTTONS ===")
        download_buttons = await page.eval_on_selector_all(
            "button:has-text('Download'), a:has-text('Download'), [class*='download'], [data-download]",
            "els => els.map(e => ({tag: e.tagName, text: e.innerText.trim().slice(0,80), id: e.id, cls: e.className.slice(0,80), href: e.href || ''}))"
        )
        for btn in download_buttons:
            print(f"  {btn['tag']:8} text={btn['text']!r:40} href={btn.get('href','')[:80]} cls={btn.get('cls','')[:60]}")

        # ── Look for PDF links already in DOM ─────────────────────────────
        print("\n=== ALL PDF LINKS IN DOM ===")
        links = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.href, text: e.innerText.trim().slice(0,80)}))"
        )
        pdf_links = [l for l in links if ".pdf" in l.get("href", "").lower()]
        print(f"  Total PDF links: {len(pdf_links)}")
        for l in pdf_links[:20]:
            print(f"    {l.get('text',''):50} → {l.get('href','')[:120]}")

        # ── Dump the specs/manuals section HTML ───────────────────────────
        print("\n=== SPECS/MANUALS SECTION HTML ===")
        html_snippets = await page.eval_on_selector_all(
            "[class*='spec'], [class*='manual'], [class*='maintenance'], [id*='spec'], [id*='manual']",
            "els => els.slice(0,10).map(e => ({cls: e.className.slice(0,80), id: e.id, html: e.outerHTML.slice(0,600)}))"
        )
        for snip in html_snippets:
            print(f"\n  cls={snip.get('cls','')} id={snip.get('id','')}")
            print(f"  {snip.get('html','')[:400]}")

        # ── Click first Download button and capture modal ──────────────────
        print("\n=== CLICKING FIRST DOWNLOAD BUTTON ===")
        try:
            first_dl = page.locator("button:has-text('Download'), a:has-text('Download')").first
            if await first_dl.is_visible(timeout=3000):
                await first_dl.click()
                print("  Clicked Download button")
                await asyncio.sleep(2)

                # Dump any modal that appeared
                modals = await page.eval_on_selector_all(
                    "[class*='modal'], [role='dialog'], [class*='overlay'], [class*='popup']",
                    "els => els.map(e => ({cls: e.className.slice(0,80), id: e.id, visible: e.offsetParent !== null, html: e.outerHTML.slice(0,800)}))"
                )
                print(f"\n  Modals found: {len(modals)}")
                for m in modals:
                    if m.get("visible") or True:  # show all
                        print(f"\n    cls={m.get('cls','')} id={m.get('id','')}")
                        print(f"    html: {m.get('html','')[:600]}")

                # Look for agree/accept buttons in modal
                print("\n=== MODAL BUTTONS ===")
                modal_btns = await page.eval_on_selector_all(
                    "[class*='modal'] button, [role='dialog'] button, [class*='overlay'] button",
                    "els => els.map(e => ({text: e.innerText.trim().slice(0,80), id: e.id, cls: e.className.slice(0,80)}))"
                )
                for b in modal_btns:
                    print(f"  btn text={b.get('text','')!r:50} id={b.get('id',''):30} cls={b.get('cls','')[:50]}")

                # Try clicking agree/accept
                for agree_text in ["I Agree", "Agree", "Accept", "Continue", "Download", "OK"]:
                    try:
                        agree_btn = page.locator(f"button:has-text('{agree_text}')").first
                        if await agree_btn.is_visible(timeout=2000):
                            print(f"  Clicking: {agree_text!r}")
                            async with page.expect_download(timeout=10_000) as dl_info:
                                await agree_btn.click()
                            download = await dl_info.value
                            print(f"  DOWNLOAD: filename={download.suggested_filename}")
                            print(f"  DOWNLOAD URL: {download.url}")
                            captured_pdfs.append(download.url)
                            break
                    except Exception as e:
                        print(f"  {agree_text!r}: {e}")

        except Exception as e:
            print(f"  Error clicking Download: {e}")

        print("\n=== CAPTURED PDF URLS ===")
        for u in captured_pdfs:
            print(f"  {u}")

        await asyncio.sleep(3)
        await browser.close()


asyncio.run(main())
