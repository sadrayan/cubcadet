"""Tests for AccessoryScraper — all HTTP calls are mocked, no live requests."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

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
    scraper._find_next_page = MagicMock(return_value=None)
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
