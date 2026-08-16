"""
Downloads owner manual PDFs from cubcadet.ca.

The site gates downloads behind a safety-acknowledgment modal.
We handle this by loading the PDF URL in a Playwright page, accepting
any interstitial, then capturing the download event.
"""
import asyncio
import hashlib
from datetime import datetime
from pathlib import Path

import structlog
from playwright.async_api import async_playwright

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Manual

log = structlog.get_logger()


class PDFDownloader:
    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self.out_dir = settings.manuals_dir
        self.delay = settings.crawl_delay_seconds

    async def run(self, force: bool = False) -> None:
        """Download all manuals not yet downloaded (or all if force=True)."""
        with get_session() as session:
            query = session.query(Manual)
            if not force:
                query = query.filter(Manual.downloaded == False)  # noqa: E712
            manuals = query.all()
            manual_data = [(m.id, m.pdf_url) for m in manuals]

        log.info("manuals_to_download", count=len(manual_data))

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=self.headless)
            context = await browser.new_context(accept_downloads=True)
            try:
                for manual_id, pdf_url in manual_data:
                    await self._download(context, manual_id, pdf_url)
                    await asyncio.sleep(self.delay)
            finally:
                await context.close()
                await browser.close()

    async def _download(self, context, manual_id: int, pdf_url: str) -> None:
        log.info("downloading_pdf", url=pdf_url)
        dest_path = self._dest_path(pdf_url)
        if dest_path.exists():
            log.info("already_exists", path=str(dest_path))
            self._mark_downloaded(manual_id, dest_path)
            return

        # Try direct HTTP first — fast for un-gated CDN URLs (apps.mtdproducts.com).
        # Fall back to Playwright for modal-gated downloads.
        try:
            await self._direct_download(manual_id, pdf_url, dest_path)
            return
        except Exception as exc:
            log.debug("direct_download_failed", url=pdf_url, error=str(exc))

        page = await context.new_page()
        try:
            async with page.expect_download(timeout=30_000) as download_info:
                await page.goto(pdf_url, wait_until="domcontentloaded", timeout=20_000)
                await self._accept_safety_modal(page)
            download = await download_info.value
            await download.save_as(str(dest_path))
            log.info("pdf_saved", path=str(dest_path))
            self._mark_downloaded(manual_id, dest_path)
        except Exception as exc:
            log.warning("pdf_download_failed", url=pdf_url, error=str(exc))
        finally:
            await page.close()

    async def _direct_download(self, manual_id: int, pdf_url: str, dest_path: Path) -> None:
        """Download PDF bytes directly via httpx (no browser needed)."""
        import httpx

        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
            resp = await client.get(
                pdf_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; CubCadetResearchBot/1.0)",
                    "Referer": settings.base_url,
                },
            )
            resp.raise_for_status()
            dest_path.write_bytes(resp.content)
        log.info("pdf_saved_direct", path=str(dest_path))
        self._mark_downloaded(manual_id, dest_path)

    async def _accept_safety_modal(self, page) -> None:
        """Accept any safety/legal acknowledgment that gates PDF downloads."""
        selectors = [
            "button:has-text('I Agree')",
            "button:has-text('Accept')",
            "button:has-text('Continue')",
            "button:has-text('Download')",
            "input[type='submit']",
            "a:has-text('Download')",
            "[class*='safety'] button",
            "[class*='acknowledge'] button",
        ]
        for sel in selectors:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=3_000):
                    await btn.click()
                    await asyncio.sleep(0.5)
                    return
            except Exception:
                pass

    def _dest_path(self, pdf_url: str) -> Path:
        url_hash = hashlib.sha1(pdf_url.encode()).hexdigest()[:8]
        filename = pdf_url.rstrip("/").split("/")[-1]
        if not filename.lower().endswith(".pdf"):
            filename = f"{filename}_{url_hash}.pdf"
        else:
            stem = Path(filename).stem
            filename = f"{stem}_{url_hash}.pdf"
        return self.out_dir / filename

    def _mark_downloaded(self, manual_id: int, path: Path) -> None:
        with get_session() as session:
            manual = session.get(Manual, manual_id)
            if manual:
                manual.downloaded = True
                manual.local_path = str(path)
                manual.downloaded_at = datetime.utcnow()
