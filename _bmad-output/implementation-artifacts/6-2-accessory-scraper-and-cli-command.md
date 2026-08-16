# Story 6.2: Accessory Scraper and CLI Command

**Status:** review
**Epic:** 6 — Accessory Catalog Pipeline
**Story ID:** 6.2
**Created:** 2026-06-25
**Depends on:** Story 6.1 (Accessory model + `accessories_collection` config must exist)

---

## Story

As a developer running the data pipeline,
I want an `AccessoryScraper` that crawls the Cub Cadet accessories listing and individual product pages, persists accessories to the DB, and is accessible via a `scrape-accessories` CLI command,
So that the full accessories catalog is available in the database for indexing.

---

## Acceptance Criteria

**Given** `src/cubcadet/ingestion/accessory_scraper.py` is created
**When** `AccessoryScraper` is instantiated
**Then** it accepts no required constructor arguments and sources `settings.base_url` and `settings.crawl_delay_seconds` from config (no hardcoded values)

**Given** the accessories listing page is reachable
**When** `AccessoryScraper.run()` is called
**Then** it paginates through all pages of `{settings.base_url}/en/lawn-mowers/riding-mower-accessories/` by following pagination controls until no next page exists
**And** for each product URL discovered, it visits the product page and extracts: `name`, `sku` (from product code/part number field if present, else `None`), `description` (full text block), `product_url` (absolute URL), `image_url` (hero image `src` if present, else `None`), `category` (sub-category label from the listing page breadcrumb or filter tag)
**And** it sleeps `settings.crawl_delay_seconds` between every HTTP request (both listing pages and product pages)

**Given** an accessory is scraped
**When** it is persisted to the DB
**Then** a new row is inserted into `accessories` with `scraped_at` set to current UTC time
**And** if a row with the same `url_hash` already exists, the existing row is updated in-place (upsert by `url_hash`)
**And** `indexed` and `indexed_at` fields are NOT modified on re-scrape (preserves prior index status)

**Given** unit tests for `AccessoryScraper`
**When** tests run in CI
**Then** all HTTP calls are intercepted with an `httpx` mock or a local HTML fixture — no live requests to cubcadet.ca are made during test execution

**Given** `src/cubcadet/cli.py` exists
**When** the `scrape-accessories` Typer command is added and run via `uv run cubcadet scrape-accessories`
**Then** it calls `AccessoryScraper().run()` and prints a summary: `"Scraped N accessories"` where N is the count of rows upserted
**And** the command exits with code 0 on success

**Given** the scraper completes a full run against the live site
**When** the `accessories` table is queried
**Then** it contains ≥10 rows (smoke-test floor; actual count depends on live site; this AC is manual-only, not automated in CI)

---

## Tasks / Subtasks

- [x] Create `src/cubcadet/ingestion/accessory_scraper.py` with `AccessoryScraper` class (AC: constructor, run, pagination, product extraction, upsert)
- [x] Add `scrape-accessories` command to `src/cubcadet/cli.py` (AC: CLI command, count output)
- [x] Write unit tests at `tests/ingestion/test_accessory_scraper.py` with httpx mocking (AC: no live requests in CI)

---

## Dev Notes

### Overview

`AccessoryScraper` is a synchronous httpx-based scraper (unlike `CubCadetScraper` which uses async Playwright). The accessories listing page does not require JavaScript-heavy interaction — a plain HTTP GET is sufficient. Using sync httpx keeps the CLI command simple (no `asyncio.run()`) and the test setup lightweight.

The scraper has two phases:
1. **Listing phase**: crawl paginated listing pages to collect product URLs
2. **Product phase**: visit each URL to extract full field set, then upsert to DB

---

### File 1: `src/cubcadet/ingestion/accessory_scraper.py` — NEW FILE

**Imports needed:**

```python
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
import structlog
from bs4 import BeautifulSoup

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Accessory
```

**Class skeleton:**

```python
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
        ...

    def _scrape_product(self, url: str) -> dict | None:
        """GET product page, extract fields. Returns dict or None on failure."""
        ...

    def _upsert(self, data: dict) -> None:
        """Insert or update Accessory row. Never touches indexed/indexed_at."""
        ...

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._client.close()
```

---

### Pagination Logic

The accessories listing URL is:
```
{settings.base_url}/en/lawn-mowers/riding-mower-accessories/
```

Pagination on cubcadet.ca typically uses one of these patterns — implement a fallback chain:

```python
def _collect_product_urls(self) -> list[str]:
    urls: set[str] = set()
    page_url = urljoin(self.base_url, LISTING_PATH)

    while page_url:
        time.sleep(self.delay)
        resp = self._client.get(page_url)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        # Collect product links from this page
        for a in soup.find_all("a", href=True):
            href: str = a["href"]
            if self._is_accessory_product_url(href):
                urls.add(urljoin(self.base_url, href))

        # Find next page link — try multiple pagination patterns
        next_url = self._find_next_page(soup)
        page_url = next_url  # None = stop

    return list(urls)

def _find_next_page(self, soup: BeautifulSoup) -> str | None:
    # Pattern 1: rel="next" link tag
    next_link = soup.find("link", rel="next") or soup.find("a", rel="next")
    if next_link and next_link.get("href"):
        return urljoin(self.base_url, next_link["href"])

    # Pattern 2: "Next" button/link
    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True).lower()
        if text in ("next", "next page", ">", "→"):
            return urljoin(self.base_url, a["href"])

    # Pattern 3: ?page=N query param (increment if current page has items)
    # Only use this as last resort — avoid infinite loops

    return None  # No next page found
```

---

### Product URL Detection

The `_is_accessory_product_url` check should accept URLs that look like accessory product pages while rejecting nav links, category links, external URLs, etc.:

```python
def _is_accessory_product_url(self, href: str) -> bool:
    if not href:
        return False
    # Ignore fragment-only or javascript: links
    if href.startswith("#") or href.startswith("javascript:"):
        return False
    parsed = urlparse(href)
    path = parsed.path.lower()
    # Must end in .html (product pages on cubcadet.ca always do)
    if not path.endswith(".html"):
        return False
    # Must be under the accessories or riding-mower-accessories path
    # OR be a general /en/<category>/<product>.html pattern
    # At minimum: /en/<something>/<product>.html = 3 path segments
    parts = [p for p in path.split("/") if p]
    return len(parts) >= 3 and parts[0] == "en"
```

Note: This may be broader than necessary; prefer over-collection to missing products. Duplicates are deduplicated by the `set`.

---

### Product Extraction

Each product page contains: name (h1), description, SKU/part number, image, category.

```python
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
        return None  # skip if we can't get the minimum required field

    return {
        "name": name,
        "sku": self._extract_sku(soup),
        "description": self._extract_description(soup),
        "product_url": url,
        "image_url": self._extract_image(soup),
        "category": self._extract_category(soup, url),
    }
```

**Extraction helpers — use CSS selectors with fallback chains (same pattern as `scraper.py`):**

```python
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
            # Strip label prefixes like "Part #: " or "SKU: "
            import re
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
    # Try breadcrumb first (most reliable)
    for sel in [
        "nav[aria-label*='breadcrumb'] a",
        ".breadcrumb a", ".breadcrumbs a",
        "[class*='breadcrumb'] a",
    ]:
        crumbs = soup.select(sel)
        if len(crumbs) >= 2:
            # Second-to-last breadcrumb is the category (last is product name)
            return crumbs[-2].get_text(strip=True) or None

    # Fallback: derive from URL path
    path = urlparse(url).path
    parts = [p for p in path.split("/") if p and p != "en"]
    if len(parts) >= 2:
        return parts[-2].replace("-", " ").title()
    return None
```

---

### Upsert Logic

**Critical:** `indexed` and `indexed_at` must NEVER be touched on re-scrape. Story 6.3 owns those fields.

```python
def _upsert(self, data: dict) -> None:
    url_hash = Accessory.make_url_hash(data["product_url"])
    with get_session() as session:
        row = session.query(Accessory).filter_by(url_hash=url_hash).first()
        if row is None:
            row = Accessory(url_hash=url_hash)
            session.add(row)
        # Update all scrape fields — never touch indexed/indexed_at
        row.name = data["name"]
        row.sku = data["sku"]
        row.description = data["description"]
        row.product_url = data["product_url"]
        row.image_url = data["image_url"]
        row.category = data["category"]
        row.scraped_at = datetime.now(timezone.utc).replace(tzinfo=None)  # MySQL naive datetime
```

**Note on datetime:** `datetime.utcnow()` is deprecated in Python 3.12+. Use `datetime.now(timezone.utc).replace(tzinfo=None)` to get a timezone-naive UTC datetime for MySQL storage (same approach should be verified against how `scraper.py` does it — it uses `datetime.utcnow()` which still works but is deprecated).

---

### File 2: `src/cubcadet/cli.py` — ADD `scrape-accessories` command

**Existing CLI structure to preserve:**
- `db_app` sub-typer for `db init`
- Top-level commands: `scrape`, `download`, `preprocess`, `index`, `search`, `pipeline`
- Pattern: lazy imports inside command body, `_configure_logging()` first, `console.print()` for output

**Add after the existing `scrape` command (or at the end before `pipeline`):**

```python
@app.command("scrape-accessories")
def scrape_accessories() -> None:
    """Scrape Cub Cadet accessories catalog and persist to database."""
    _configure_logging()
    from cubcadet.ingestion.accessory_scraper import AccessoryScraper
    console.print(Panel("Scraping accessories catalog...", style="bold yellow"))
    count = AccessoryScraper().run()
    console.print(f"[green]Scraped {count} accessories.[/green]")
```

**Important:** The command name uses a hyphen `"scrape-accessories"` (Typer will also accept `scrape_accessories` from CLI but register it as `scrape-accessories`). Pass the string explicitly to `@app.command()` to be unambiguous.

**Do NOT use `asyncio.run()`** — `AccessoryScraper.run()` is synchronous (httpx sync, time.sleep).

---

### File 3: `tests/ingestion/test_accessory_scraper.py` — NEW TEST FILE

The tests directory already has `tests/ingestion/__init__.py`. The `ingestion/` subdirectory exists but has no test files yet — create the test file there.

**No conftest needed** — this test doesn't touch LangGraph or Qdrant. Mock httpx only.

**Recommended test structure using `unittest.mock.patch`:**

```python
"""Tests for AccessoryScraper — all HTTP calls are mocked, no live requests."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

# Minimal HTML fixtures
LISTING_HTML_PAGE_1 = """
<html><body>
  <a href="/en/lawn-mowers/riding-mower-accessories/oil-filter/abc123.html">Oil Filter</a>
  <a href="/en/lawn-mowers/riding-mower-accessories/blade-kit/xyz456.html">Blade Kit</a>
  <a href="/en/other-page/">Not a product</a>
</body></html>
"""

PRODUCT_HTML = """
<html><body>
  <h1>Oil Filter for XT2</h1>
  <div class="product-sku">Part #: 490-200-M114</div>
  <div class="product-description">High-quality oil filter compatible with Kawasaki engines.</div>
  <img class="primary-image" src="/images/oil-filter.jpg" />
  <nav aria-label="breadcrumb">
    <a href="/">Home</a>
    <a href="/en/lawn-mowers/riding-mower-accessories/">Accessories</a>
    <a href="#">Oil Filter for XT2</a>
  </nav>
</body></html>
"""


def _make_response(html: str, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = html
    resp.raise_for_status = MagicMock()
    return resp


@pytest.fixture
def scraper():
    """Return AccessoryScraper with httpx client patched to prevent real requests."""
    from cubcadet.ingestion.accessory_scraper import AccessoryScraper
    s = AccessoryScraper()
    s._client = MagicMock()
    return s


def test_collect_product_urls_parses_listing(scraper):
    """Listing page links are extracted; non-product links are ignored."""
    scraper._client.get.return_value = _make_response(LISTING_HTML_PAGE_1)
    scraper._find_next_page = MagicMock(return_value=None)  # single page
    urls = scraper._collect_product_urls()
    assert len(urls) == 2
    assert all(u.endswith(".html") for u in urls)


def test_scrape_product_extracts_fields(scraper):
    """Product page extraction returns correct field dict."""
    scraper._client.get.return_value = _make_response(PRODUCT_HTML)
    data = scraper._scrape_product("https://www.cubcadet.ca/en/lawn-mowers/riding-mower-accessories/oil-filter/abc123.html")
    assert data is not None
    assert data["name"] == "Oil Filter for XT2"
    assert "490-200-M114" in (data["sku"] or "")
    assert data["description"] is not None
    assert data["image_url"] is not None
    assert data["category"] == "Accessories"


def test_scrape_product_returns_none_on_404(scraper):
    """404 responses return None without raising."""
    scraper._client.get.return_value = _make_response("", status_code=404)
    scraper._client.get.return_value.raise_for_status = MagicMock()
    data = scraper._scrape_product("https://www.cubcadet.ca/en/bad/url.html")
    assert data is None


def test_upsert_inserts_new_row():
    """New URL hash → new Accessory row inserted."""
    from cubcadet.ingestion.accessory_scraper import AccessoryScraper
    scraper = AccessoryScraper()
    scraper._client = MagicMock()

    data = {
        "name": "Test Filter",
        "sku": "TEST-001",
        "description": "A test filter",
        "product_url": "https://www.cubcadet.ca/en/test.html",
        "image_url": None,
        "category": "Test",
    }

    mock_session = MagicMock()
    mock_session.query.return_value.filter_by.return_value.first.return_value = None

    with patch("cubcadet.ingestion.accessory_scraper.get_session") as mock_ctx:
        mock_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_ctx.return_value.__exit__ = MagicMock(return_value=False)
        scraper._upsert(data)

    mock_session.add.assert_called_once()


def test_upsert_preserves_indexed_flag():
    """Re-scraping an already-indexed row must NOT reset indexed or indexed_at."""
    from cubcadet.ingestion.accessory_scraper import AccessoryScraper
    from cubcadet.ingestion.models import Accessory
    scraper = AccessoryScraper()
    scraper._client = MagicMock()

    existing = Accessory()
    existing.indexed = True
    existing.indexed_at = datetime(2026, 1, 1)

    data = {
        "name": "Updated Name",
        "sku": None,
        "description": "Updated",
        "product_url": "https://www.cubcadet.ca/en/test.html",
        "image_url": None,
        "category": "Test",
    }

    mock_session = MagicMock()
    mock_session.query.return_value.filter_by.return_value.first.return_value = existing

    with patch("cubcadet.ingestion.accessory_scraper.get_session") as mock_ctx:
        mock_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_ctx.return_value.__exit__ = MagicMock(return_value=False)
        scraper._upsert(data)

    # indexed and indexed_at must be unchanged
    assert existing.indexed is True
    assert existing.indexed_at == datetime(2026, 1, 1)
    assert existing.name == "Updated Name"


def test_delay_called_between_requests(scraper):
    """crawl_delay_seconds sleep is called for each request."""
    scraper._client.get.return_value = _make_response(LISTING_HTML_PAGE_1)
    scraper._find_next_page = MagicMock(return_value=None)

    with patch("cubcadet.ingestion.accessory_scraper.time") as mock_time:
        scraper._collect_product_urls()
        mock_time.sleep.assert_called()
        call_args = [c[0][0] for c in mock_time.sleep.call_args_list]
        assert all(a == scraper.delay for a in call_args)
```

**Note on `time.sleep` mock:** The test patches `cubcadet.ingestion.accessory_scraper.time` (the module-level import) not the builtin. This requires the scraper to `import time` (not `from time import sleep`) — ensure that in the implementation.

---

### httpx Sync vs Async Decision

Use **synchronous** `httpx.Client` for AccessoryScraper:
- No `async def` / `asyncio.run()` needed in CLI command
- Tests don't need `pytest-asyncio` markers
- The `time.sleep()` between requests is simpler in sync context
- The accessories listing has no JavaScript-gated content (unlike the Playwright-based CubCadetScraper)

Do NOT use Playwright — that's for JS-heavy catalog pages requiring click interactions.

---

### Crawl Delay — Two Places

Sleep must occur **before** every HTTP request, both in:
1. `_collect_product_urls()` — before each listing page GET
2. `_scrape_product()` — before the product page GET

The test `test_delay_called_between_requests` verifies this for the listing phase. Write a similar check for the product phase in your test to confirm.

---

### What NOT to Do

- Do NOT use `async def` or Playwright — httpx sync is correct for this scraper
- Do NOT hardcode the base URL (`"https://www.cubcadet.ca"`) — always use `settings.base_url`
- Do NOT touch `row.indexed` or `row.indexed_at` in `_upsert()` — Story 6.3 owns those fields
- Do NOT add `--force` flag to the CLI — no re-scrape flag needed for PoC (upsert handles it naturally)
- Do NOT write to `ScrapeLog` — that table is for the Playwright product catalog scraper (`CubCadetScraper`), not for the accessory scraper
- Do NOT make real HTTP requests in tests — always mock `httpx.Client.get` or use local HTML fixtures
- Do NOT catch exceptions silently in `_collect_product_urls` — listing page failures should propagate (the CLI's run will log them via the try/except in `run()`)

---

### Previous Story Context (6.1)

Story 6.1 delivers:
- `Accessory` model at `src/cubcadet/ingestion/models.py` with `make_url_hash()` class method
- `settings.accessories_collection = "cubcadet_accessories"` (not used in this story, but available)
- The `url_hash` field on `Accessory` is the upsert key (String 64, unique)

The `_upsert` method must import `Accessory` from `cubcadet.ingestion.models` (not define its own).

---

### Definition of Done

- [ ] `src/cubcadet/ingestion/accessory_scraper.py` created with `AccessoryScraper` class
- [ ] `AccessoryScraper.run()` returns int count of upserted rows
- [ ] Pagination follows next-page links until none found
- [ ] `crawl_delay_seconds` sleep applied before every GET (listing and product pages)
- [ ] Upsert never touches `indexed` / `indexed_at`
- [ ] `scrape-accessories` CLI command added to `src/cubcadet/cli.py`
- [ ] `uv run cubcadet scrape-accessories` prints `"Scraped N accessories."` and exits 0
- [ ] Unit tests pass with mocked httpx — no live requests in CI
- [ ] Manual smoke test: `uv run cubcadet scrape-accessories` against live site yields ≥10 rows in `accessories` table

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Created `AccessoryScraper` with sync httpx, pagination, product extraction (name/sku/description/image/category), upsert that preserves indexed/indexed_at. Added `scrape-accessories` CLI command. All 6 unit tests pass with mocked httpx.

### File List

- `src/cubcadet/ingestion/accessory_scraper.py` (new — `AccessoryScraper` class)
- `src/cubcadet/cli.py` (modified — `scrape-accessories` command added)
- `tests/ingestion/test_accessory_scraper.py` (new — unit tests with httpx mock)
