# Story 1.1: Relational Database Schema

Status: done

## Story

As a developer building the data foundation,
I want a relational schema that persists all scraped product metadata, specs, manual links, and scrape state,
so that downstream pipeline steps can query and update records idempotently across incremental runs.

## Acceptance Criteria

1. SQLAlchemy ORM models exist for `products`, `product_specs`, `manuals`, and `scrape_log` tables.
2. All tables are created via a single `create_tables()` call and a `cubcadet db init` CLI command.
3. `Product` stores: model name, model number, category, URL, description, scraped_at; URL uniqueness enforced via SHA-256 hash column.
4. `ProductSpec` stores key/value spec pairs linked to a product; indexed on `(product_id, spec_key)`.
5. `Manual` stores: PDF URL, local path, English-extracted path, download status, preprocess status, timestamps; unique on `(pdf_url_hash, product_id)` to allow the same PDF across multiple products.
6. `ScrapeLog` tracks per-URL scrape state (pending / success / failed / skipped) with timestamps for last attempt and last success.
7. `get_session()` context manager commits on success and rolls back on exception.

## Tasks / Subtasks

- [x] Define `Base` with `DeclarativeBase` (AC: 1)
- [x] Implement `Product` model with all required columns and `make_url_hash()` classmethod (AC: 3)
- [x] Implement `ProductSpec` model with composite index on `(product_id, spec_key)` (AC: 4)
- [x] Implement `Manual` model with `UniqueConstraint("pdf_url_hash", "product_id")` and status flags (AC: 5)
- [x] Implement `ScrapeLog` model with status enum and timestamp columns (AC: 6)
- [x] Implement `database.py`: `get_engine()`, `create_tables()`, `get_session()` context manager (AC: 2, 7)
- [x] Wire `cubcadet db init` CLI command to `create_tables()` (AC: 2)

## Dev Notes

### Files Delivered

| File | Role |
|------|------|
| `src/cubcadet/ingestion/models.py` | ORM models: Product, ProductSpec, Manual, ScrapeLog |
| `src/cubcadet/ingestion/database.py` | Engine, session factory, `create_tables()`, `get_session()` |
| `src/cubcadet/cli.py` (db_app) | `cubcadet db init` command |

### Key Decisions

- URL uniqueness enforced via SHA-256 hash stored as a `String(64)` column rather than a unique constraint on the unbounded `Text` URL column (MySQL index length limit).
- `Manual` uses `(pdf_url_hash, product_id)` as the uniqueness key rather than `pdf_url_hash` alone — the same bilingual PDF is sometimes linked from multiple product pages.

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes List

Implemented as part of the initial data foundation build. Schema verified by running `cubcadet db init` against a local MySQL instance and spot-checking table structure.

### File List

- `src/cubcadet/ingestion/models.py`
- `src/cubcadet/ingestion/database.py`
