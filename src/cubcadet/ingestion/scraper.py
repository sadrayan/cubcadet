"""
Playwright-based scraper for the cubcadet.ca mower catalog.

Discovers product URLs from category pages, extracts model metadata,
specs, and owner manual PDF links, and persists everything to MySQL.
"""
import asyncio
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse

import structlog
from bs4 import BeautifulSoup
from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from sqlalchemy.orm import Session

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Manual, Product, ProductSpec, ScrapeLog

log = structlog.get_logger()

CATALOG_PATHS = [
    "/en/lawn-mowers/lawn-and-garden-tractors/",
    "/en/lawn-mowers/zero-turn-mowers/",
    # Some products live directly under /en/<category>/ without the /lawn-mowers/ prefix
    "/en/lawn-and-garden-tractors/",
    "/en/zero-turn-mowers/",
]

MANUAL_LINK_PATTERN = re.compile(r"\.pdf", re.IGNORECASE)


class CubCadetScraper:
    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self.delay = settings.crawl_delay_seconds

    async def run(self, incremental: bool = True) -> None:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=self.headless)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (compatible; CubCadetResearchBot/1.0; "
                    "+https://github.com/sadra/cubcadet)"
                )
            )
            try:
                await self._run(context, incremental=incremental)
            finally:
                await context.close()
                await browser.close()

    async def _run(self, context: BrowserContext, incremental: bool) -> None:
        product_urls: set[str] = set()

        for path in CATALOG_PATHS:
            category_url = urljoin(settings.base_url, path)
            log.info("scraping_category", url=category_url)
            urls = await self._scrape_category(context, category_url)
            log.info("found_products", category=path, count=len(urls))
            product_urls.update(urls)

        log.info("total_product_urls", count=len(product_urls))

        with get_session() as session:
            if incremental:
                already_scraped = {
                    r.url
                    for r in session.query(ScrapeLog)
                    .filter(ScrapeLog.status == "success")
                    .all()
                }
                product_urls -= already_scraped
                log.info("urls_after_incremental_filter", count=len(product_urls))

        for url in sorted(product_urls):
            await self._scrape_product(context, url)
            await asyncio.sleep(self.delay)

    async def _scrape_category(self, context: BrowserContext, url: str) -> set[str]:
        """Load a category page, click 'Load More' until exhausted, collect product URLs."""
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            await self._dismiss_overlay(page)

            while True:
                load_more = page.locator(
                    "button:has-text('Load More'), a:has-text('Load More'), "
                    "[data-load-more], .load-more-btn"
                ).first
                if await load_more.is_visible():
                    await load_more.click()
                    await page.wait_for_load_state("networkidle", timeout=10_000)
                    await asyncio.sleep(0.8)
                else:
                    break

            html = await page.content()
            soup = BeautifulSoup(html, "lxml")
            product_links: set[str] = set()

            for a in soup.find_all("a", href=True):
                href: str = a["href"]
                if self._is_product_url(href):
                    full = urljoin(settings.base_url, href)
                    product_links.add(full)

            return product_links
        finally:
            await page.close()

    async def _scrape_product(self, context: BrowserContext, url: str) -> None:
        log.info("scraping_product", url=url)
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            await self._dismiss_overlay(page)
            await self._expand_spec_tabs(page)
            html = await page.content()
        except Exception as exc:
            log.warning("product_scrape_failed", url=url, error=str(exc))
            self._upsert_scrape_log(url, "failed", error=str(exc))
            return
        finally:
            await page.close()

        soup = BeautifulSoup(html, "lxml")

        model_name = self._extract_model_name(soup)
        model_number = self._extract_model_number(soup, url)
        category = self._extract_category(url)
        description = self._extract_description(soup)
        specs = self._extract_specs(soup)
        manual_urls = self._extract_manual_urls(soup, url)

        with get_session() as session:
            product = self._upsert_product(
                session, url, model_name, model_number, category, description
            )
            self._upsert_specs(session, product, specs)
            self._upsert_manuals(session, product, manual_urls)
            self._upsert_scrape_log(url, "success", session=session)

        log.info(
            "product_scraped",
            model=model_name,
            model_number=model_number,
            manuals=len(manual_urls),
            specs=len(specs),
        )

    # ── Extraction helpers ──────────────────────────────────────────────────

    def _extract_model_name(self, soup: BeautifulSoup) -> str:
        for sel in ["h1.product-name", "h1.pdp-title", "h1[class*='product']", "h1"]:
            el = soup.select_one(sel)
            if el:
                return el.get_text(strip=True)
        return "Unknown"

    def _extract_model_number(self, soup: BeautifulSoup, url: str) -> str | None:
        # Prefer explicit model-number / sku elements
        for sel in ["[class*='model-number']", "[data-model]", ".product-sku", "[class*='sku']"]:
            el = soup.select_one(sel)
            if el:
                text = el.get_text(strip=True)
                m = re.search(r"[\w][\w\-]{3,}", text)
                if m:
                    return m.group()

        # Derive from URL: /en/<category>/<model-slug>/<sku>.html
        # The model slug (second-to-last segment if URL ends in .html, else last) is most useful
        path = urlparse(url).path.rstrip("/")
        parts = [p for p in path.split("/") if p and p != "en"]
        # parts = [category, model-slug, sku-code]
        if len(parts) >= 2:
            return parts[-2].upper()  # e.g. "xt2-lx46" → "XT2-LX46"
        if parts:
            return parts[-1].split(".")[0].upper()
        return None

    def _extract_category(self, url: str) -> str | None:
        path = urlparse(url).path
        parts = [p for p in path.split("/") if p and p != "en"]
        return parts[0].replace("-", " ").title() if parts else None

    def _extract_description(self, soup: BeautifulSoup) -> str | None:
        for sel in [
            ".product-description",
            ".pdp-description",
            "[class*='description']",
            "meta[name='description']",
        ]:
            el = soup.select_one(sel)
            if el:
                if el.name == "meta":
                    return el.get("content", "").strip() or None
                text = el.get_text(separator=" ", strip=True)
                if text:
                    return text[:4000]
        return None

    def _extract_specs(self, soup: BeautifulSoup) -> dict[str, str]:
        specs: dict[str, str] = {}
        for table in soup.find_all("table"):
            for row in table.find_all("tr"):
                cells = row.find_all(["th", "td"])
                if len(cells) >= 2:
                    key = cells[0].get_text(strip=True)
                    val = cells[1].get_text(strip=True)
                    if key and val:
                        specs[key] = val

        # Also try dl/dt/dd spec lists
        for dl in soup.find_all("dl"):
            keys = [dt.get_text(strip=True) for dt in dl.find_all("dt")]
            vals = [dd.get_text(strip=True) for dd in dl.find_all("dd")]
            for k, v in zip(keys, vals):
                if k and v:
                    specs[k] = v

        return specs

    def _extract_manual_urls(self, soup: BeautifulSoup, page_url: str) -> list[str]:
        """
        PDF URLs live in data-href on a.manual-download-link elements inside the
        Manuals accordion — not in href (which is always "javascript:void(0)").
        """
        urls: set[str] = set()
        for a in soup.find_all("a", class_="manual-download-link"):
            data_href = a.get("data-href", "").strip()
            if data_href and MANUAL_LINK_PATTERN.search(data_href):
                urls.add(data_href)
        return list(urls)

    # ── DB helpers ──────────────────────────────────────────────────────────

    def _upsert_product(
        self,
        session: Session,
        url: str,
        model_name: str,
        model_number: str | None,
        category: str | None,
        description: str | None,
    ) -> Product:
        url_hash = Product.make_url_hash(url)
        product = session.query(Product).filter_by(url_hash=url_hash).first()
        if product is None:
            product = Product(url=url, url_hash=url_hash)
            session.add(product)
        product.model_name = model_name
        product.model_number = model_number
        product.category = category
        product.description = description
        product.scraped_at = datetime.utcnow()
        session.flush()
        return product

    def _upsert_specs(self, session: Session, product: Product, specs: dict[str, str]) -> None:
        existing = {s.spec_key: s for s in product.specs}
        for key, val in specs.items():
            if key in existing:
                existing[key].spec_value = val
            else:
                session.add(ProductSpec(product_id=product.id, spec_key=key, spec_value=val))

    def _upsert_manuals(self, session: Session, product: Product, urls: list[str]) -> None:
        for url in urls:
            h = Manual.make_url_hash(url)
            # Unique on (pdf_url_hash, product_id) — same PDF can appear for multiple products
            existing = (
                session.query(Manual)
                .filter_by(pdf_url_hash=h, product_id=product.id)
                .first()
            )
            if existing is None:
                session.add(Manual(product_id=product.id, pdf_url=url, pdf_url_hash=h))

    def _upsert_scrape_log(
        self,
        url: str,
        status: str,
        *,
        error: str | None = None,
        session: Session | None = None,
    ) -> None:
        def _write(s: Session) -> None:
            url_hash = ScrapeLog.make_url_hash(url)
            row = s.query(ScrapeLog).filter_by(url_hash=url_hash).first()
            if row is None:
                row = ScrapeLog(url=url, url_hash=url_hash)
                s.add(row)
            row.status = status
            row.last_attempted_at = datetime.utcnow()
            row.error_message = error
            if status == "success":
                row.last_succeeded_at = datetime.utcnow()

        if session is not None:
            _write(session)
        else:
            with get_session() as s:
                _write(s)

    # ── Page utility ────────────────────────────────────────────────────────

    async def _expand_spec_tabs(self, page: Page) -> None:
        """Click any Specs / Manuals / Documents tabs, wait for AJAX content."""
        tab_selectors = [
            # SFCC-specific selectors for cubcadet.ca accordion tabs
            "a.nav-link.icon.manuals",
            "a[id*='heading-manuals-']",
            "a.nav-link.icon.specs",
            "a[id*='heading-specs-']",
            # Text-based fallbacks
            "button:has-text('Specs')",
            "button:has-text('Specifications')",
            "button:has-text('Manuals')",
            "button:has-text('Documents')",
            "button:has-text('Support')",
            "button:has-text('Downloads')",
            "a:has-text('Specs')",
            "a:has-text('Specifications')",
            "a:has-text('Manuals')",
            "a:has-text('Documents')",
            "a:has-text('Downloads')",
            # Attribute / class patterns common on Demandware/SFCC stores
            "[data-toggle='tab']:has-text('Spec')",
            "[data-toggle='tab']:has-text('Manual')",
            "[role='tab']:has-text('Spec')",
            "[role='tab']:has-text('Manual')",
            "[role='tab']:has-text('Document')",
            "[class*='spec-tab']",
            "[class*='manual-tab']",
            "[class*='document-tab']",
            "[id*='spec-tab']",
            "[id*='manual-tab']",
            # Accordion expanders
            "[data-accordion]:has-text('Spec')",
            "[data-accordion]:has-text('Manual')",
        ]
        clicked = False
        for sel in tab_selectors:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=1_500):
                    await btn.click()
                    # Wait for any resulting AJAX/network activity to settle
                    try:
                        await page.wait_for_load_state("networkidle", timeout=5_000)
                    except Exception:
                        await asyncio.sleep(1.5)
                    clicked = True
            except Exception:
                pass

        # Scroll to bottom to trigger any lazy-loaded content
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await asyncio.sleep(0.5)

    async def _dismiss_overlay(self, page: Page) -> None:
        """Close cookie banners or overlays that might block interaction."""
        for sel in [
            "button:has-text('Accept')",
            "button:has-text('Accept All')",
            "[id*='cookie'] button",
            ".modal-close",
            ".overlay-close",
        ]:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

    def _is_product_url(self, href: str) -> bool:
        """Return True if the href looks like a product detail page."""
        parsed = urlparse(href)
        path = parsed.path.lower()
        if not path.endswith(".html"):
            return False
        parts = [p for p in path.split("/") if p]
        if len(parts) < 3:
            return False
        excluded = {"cart", "checkout", "account", "search", "dealer", "support", "blog", "lawn-mowers"}
        if "accessories" in parts[1] or "attachment" in parts[1]:
            return False
        return parts[0] == "en" and parts[1] not in excluded
