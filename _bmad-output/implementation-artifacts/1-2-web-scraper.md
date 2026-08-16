# Story 1.2: Web Scraper

Status: done

## Story

As a developer building the data foundation,
I want a Playwright-based scraper that discovers every mower product on cubcadet.ca and extracts model metadata, specs, and owner manual PDF links,
so that the rest of the pipeline has a complete, structured catalog to work from.

## Acceptance Criteria

1. Scraper covers four catalog URL paths: `/en/lawn-mowers/lawn-and-garden-tractors/`, `/en/lawn-mowers/zero-turn-mowers/`, `/en/lawn-and-garden-tractors/`, `/en/zero-turn-mowers/`.
2. Category pages are fully loaded by clicking "Load More" until exhausted before extracting product URLs.
3. Product URLs are filtered to exclude accessories, attachments, cart, checkout, account, search, dealer, support, and blog pages.
4. Per product page: model name, model number, category, description, spec key/value pairs (from `<table>` and `<dl>` elements), and owner manual PDF URLs are extracted.
5. Manual PDF URLs are read from `data-href` on `a.manual-download-link` elements (not `href`, which is always `javascript:void(0)`).
6. Specs and Manuals accordion tabs are expanded via `_expand_spec_tabs()` before extraction; cookie/overlay banners are dismissed.
7. In incremental mode (default), URLs already logged as `success` in `scrape_log` are skipped.
8. Each scrape run upserts products, specs, and manuals in MySQL and logs success or failure per URL.
9. A configurable crawl delay is applied between product page requests.

## Tasks / Subtasks

- [x] Implement `CubCadetScraper` class with `run(incremental)` entry point (AC: 1, 7)
- [x] Implement `_scrape_category()`: Load More pagination + product URL extraction (AC: 2, 3)
- [x] Implement `_expand_spec_tabs()`: click Specs and Manuals tabs/accordions, scroll to trigger lazy content (AC: 6)
- [x] Implement `_dismiss_overlay()`: accept cookie banners before interacting with the page (AC: 6)
- [x] Implement `_extract_model_name()`, `_extract_model_number()`, `_extract_category()`, `_extract_description()` (AC: 4)
- [x] Implement `_extract_specs()`: parse both `<table>` rows and `<dl>/<dt>/<dd>` spec lists (AC: 4)
- [x] Implement `_extract_manual_urls()`: read `data-href` from `a.manual-download-link` elements (AC: 5)
- [x] Implement DB upsert helpers: `_upsert_product()`, `_upsert_specs()`, `_upsert_manuals()`, `_upsert_scrape_log()` (AC: 8)
- [x] Wire `cubcadet scrape [--full] [--visible]` CLI command (AC: 9)

## Dev Notes

### Files Delivered

| File | Role |
|------|------|
| `src/cubcadet/ingestion/scraper.py` | `CubCadetScraper` — full Playwright scraper |
| `src/cubcadet/cli.py` (`scrape` command) | CLI entry point with `--full` and `--visible` flags |

### Key Decisions

- `model_number` falls back to the URL slug (second-to-last path segment) when no explicit DOM element is found — reliable because cubcadet.ca URL structure is `/en/<category>/<model-slug>/<sku>.html`.
- `_expand_spec_tabs()` uses SFCC-specific selectors first (`a.nav-link.icon.manuals`, `a[id*='heading-manuals-']`) then generic text/role fallbacks — the site uses Salesforce Commerce Cloud and the accordion structure is not standard HTML.
- Manual PDF links use `data-href`, not `href` — discovered during initial scraping; `href` is always `"javascript:void(0)"` as the download is triggered by JS.
- Playwright `networkidle` timeout after Load More clicks limited to 10 s to avoid hangs on slow pages.

### Config Dependencies

- `settings.base_url` — `https://www.cubcadet.ca`
- `settings.crawl_delay_seconds` — pause between product page requests

### References

- PRD features: F1.1, F1.2, F1.3, F1.5
- Models: `src/cubcadet/ingestion/models.py`
- Config: `src/cubcadet/config.py`

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes List

Full catalog scraped on first run; incremental re-runs confirmed to skip already-scraped URLs. Manual PDF URLs successfully extracted via `data-href` pattern.

### File List

- `src/cubcadet/ingestion/scraper.py`
