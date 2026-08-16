import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
import structlog
from bs4 import BeautifulSoup

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Accessory

log = structlog.get_logger()

LISTING_PATH = "/en/lawn-mowers/riding-mower-accessories/"


class AccessoryScraper:
    def __init__(self) -> None:
        self.base_url = settings.base_url
        self.delay = settings.crawl_delay_seconds
        self._client = httpx.Client(
            headers={"User-Agent": "Mozilla/5.0 (compatible; CubCadetResearchBot/1.0)"},
            follow_redirects=True,
            timeout=30.0,
        )

    def run(self) -> int:
        """Scrape all accessories. Returns count of upserted rows."""
        product_urls = self._collect_product_urls()
        log.info("accessory_urls_found", count=len(product_urls))
        count = 0
        for url in product_urls:
            try:
                data = self._scrape_product(url)
                if data:
                    self._upsert(data)
                    count += 1
            except Exception as e:
                log.warning("accessory_scrape_failed", url=url, error=str(e))
        log.info("accessories_scraped", count=count)
        return count

    def _collect_product_urls(self) -> list[str]:
        """Paginate listing page and return all product page URLs."""
        urls: set[str] = set()
        page_url = urljoin(self.base_url, LISTING_PATH)

        while page_url:
            time.sleep(self.delay)
            resp = self._client.get(page_url)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "lxml")

            for a in soup.find_all("a", href=True):
                href: str = a["href"]
                if self._is_accessory_product_url(href):
                    urls.add(urljoin(self.base_url, href))

            next_url = self._find_next_page(soup)
            page_url = next_url

        return list(urls)

    def _find_next_page(self, soup: BeautifulSoup) -> str | None:
        next_link = soup.find("link", rel="next") or soup.find("a", rel="next")
        if next_link and next_link.get("href"):
            return urljoin(self.base_url, next_link["href"])

        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True).lower()
            if text in ("next", "next page", ">", "→"):
                return urljoin(self.base_url, a["href"])

        return None

    def _is_accessory_product_url(self, href: str) -> bool:
        if not href:
            return False
        if href.startswith("#") or href.startswith("javascript:"):
            return False
        parsed = urlparse(href)
        path = parsed.path.lower()
        if not path.endswith(".html"):
            return False
        parts = [p for p in path.split("/") if p]
        return len(parts) >= 3 and parts[0] == "en"

    def _scrape_product(self, url: str) -> dict | None:
        time.sleep(self.delay)
        resp = self._client.get(url)
        if resp.status_code == 404:
            log.warning("accessory_404", url=url)
            return None
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        name = self._extract_name(soup)
        if not name:
            log.warning("accessory_no_name", url=url)
            return None

        return {
            "name": name,
            "sku": self._extract_sku(soup),
            "description": self._extract_description(soup),
            "product_url": url,
            "image_url": self._extract_image(soup),
            "category": self._extract_category(soup, url),
        }

    def _extract_name(self, soup: BeautifulSoup) -> str | None:
        for sel in ["h1.product-name", "h1.pdp-title", "h1[class*='product']", "h1"]:
            el = soup.select_one(sel)
            if el:
                return el.get_text(strip=True) or None
        return None

    def _extract_sku(self, soup: BeautifulSoup) -> str | None:
        for sel in [
            "[class*='product-sku']", "[class*='part-number']",
            "[class*='model-number']", "[data-sku]", "[data-part-number]",
            ".sku", ".part-number",
        ]:
            el = soup.select_one(sel)
            if el:
                text = el.get_text(strip=True)
                text = re.sub(r"^(part\s*#?|sku|item)\s*[:#]?\s*", "", text, flags=re.IGNORECASE).strip()
                if text:
                    return text
        return None

    def _extract_description(self, soup: BeautifulSoup) -> str | None:
        for sel in [
            ".product-description", ".pdp-description",
            "[class*='description']", "meta[name='description']",
        ]:
            el = soup.select_one(sel)
            if el:
                if el.name == "meta":
                    return el.get("content", "").strip() or None
                text = el.get_text(separator=" ", strip=True)
                if text:
                    return text[:4000]
        return None

    def _extract_image(self, soup: BeautifulSoup) -> str | None:
        for sel in [
            "img.primary-image", "img.pdp-image", "img[class*='hero']",
            ".product-image img", "img[class*='product']",
        ]:
            el = soup.select_one(sel)
            if el:
                src = el.get("src") or el.get("data-src")
                if src:
                    return urljoin(self.base_url, src)
        return None

    def _extract_category(self, soup: BeautifulSoup, url: str) -> str | None:
        for sel in [
            "nav[aria-label*='breadcrumb'] a",
            ".breadcrumb a", ".breadcrumbs a",
            "[class*='breadcrumb'] a",
        ]:
            crumbs = soup.select(sel)
            if len(crumbs) >= 2:
                return crumbs[-2].get_text(strip=True) or None

        path = urlparse(url).path
        parts = [p for p in path.split("/") if p and p != "en"]
        if len(parts) >= 2:
            return parts[-2].replace("-", " ").title()
        return None

    def _upsert(self, data: dict) -> None:
        url_hash = Accessory.make_url_hash(data["product_url"])
        with get_session() as session:
            row = session.query(Accessory).filter_by(url_hash=url_hash).first()
            if row is None:
                row = Accessory(url_hash=url_hash)
                session.add(row)
            row.name = data["name"]
            row.sku = data["sku"]
            row.description = data["description"]
            row.product_url = data["product_url"]
            row.image_url = data["image_url"]
            row.category = data["category"]
            row.scraped_at = datetime.now(timezone.utc).replace(tzinfo=None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._client.close()
