# Story 6.1: Accessory DB Model and Config

**Status:** review
**Epic:** 6 — Accessory Catalog Pipeline
**Story ID:** 6.1
**Created:** 2026-06-25

---

## Story

As a developer setting up the accessory recommender data layer,
I want an `Accessory` SQLAlchemy model and a new `accessories_collection` config field,
So that subsequent scraper and indexer stories have a stable schema and configuration to write to.

---

## Acceptance Criteria

**Given** the `src/cubcadet/ingestion/models.py` file exists
**When** `Accessory` is added to the file
**Then** it defines columns:
- `id` (BigInteger PK autoincrement)
- `name` (String 255, not null)
- `sku` (String 100, nullable)
- `description` (Text, nullable)
- `product_url` (Text, not null)
- `url_hash` (String 64, unique, not null)
- `image_url` (Text, nullable)
- `category` (String 100, nullable)
- `scraped_at` (DateTime, nullable)
- `indexed` (Boolean, default False)
- `indexed_at` (DateTime, nullable)
- `created_at` (DateTime, server_default now)

**And** `Accessory` has a class method `make_url_hash(url: str) -> str` using the existing `_url_hash` helper
**And** `Accessory.__tablename__` is `"accessories"`

**Given** `src/cubcadet/config.py` exists
**When** the `Settings` class is updated
**Then** it contains `accessories_collection: str = "cubcadet_accessories"`

**Given** the database is initialized via `database.py`
**When** `Base.metadata.create_all(engine)` runs
**Then** the `accessories` table is created without error and all columns match the model definition

---

## Tasks / Subtasks

- [x] Add `Accessory` model to `src/cubcadet/ingestion/models.py` (AC: model columns, tablename, make_url_hash)
- [x] Add `accessories_collection` field to `Settings` in `src/cubcadet/config.py` (AC: config)
- [x] Write a unit test that creates an in-memory SQLite DB, calls `Base.metadata.create_all`, and asserts the `accessories` table exists with expected columns (AC: DB create_all integration)

---

## Dev Notes

### Overview

This is a pure schema + config story. Two files are modified, nothing is created from scratch. The `Accessory` model is standalone — no FK relationship to `Product` or `Manual`. Its purpose is to be the persistence layer for scraped accessory data (Story 6.2 will populate it, Story 6.3 will embed it).

---

### File 1: `src/cubcadet/ingestion/models.py` — ADD `Accessory` class

**Current state of the file** (all 4 existing models, DO NOT MODIFY THEM):

```
Base (DeclarativeBase)
_url_hash(url) -> str   ← module-level SHA-256 helper
Product                 ← __tablename__ = "products"
ProductSpec             ← __tablename__ = "product_specs"
Manual                  ← __tablename__ = "manuals"
ScrapeLog               ← __tablename__ = "scrape_log"
```

**What to add:** Append `Accessory` after `ScrapeLog` at the bottom of the file.

**Exact model to implement:**

```python
class Accessory(Base):
    __tablename__ = "accessories"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    product_url: Mapped[Text] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    image_url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(100))
    scraped_at: Mapped[datetime | None] = mapped_column(DateTime)
    indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @classmethod
    def make_url_hash(cls, url: str) -> str:
        return _url_hash(url)
```

**Key constraints to get right:**
- `url_hash` is `unique=True` — this is the upsert key for Story 6.2's `insert-or-update` pattern
- `indexed` defaults to `False` — Story 6.3 flips it to `True` after Qdrant upsert
- `indexed_at` is nullable — set only after first index operation
- NO `__table_args__` needed (no composite unique constraints, no extra indexes)
- NO relationships to `Product`, `Manual`, or any other table — accessories are catalog items independent of the product catalog
- `_url_hash` helper is already defined at module level (line 14) — `make_url_hash` just delegates to it, same pattern as `Product`, `Manual`, `ScrapeLog`

**Imports already in file (do NOT re-add):**
```python
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
```

All types used by `Accessory` (`BigInteger`, `Boolean`, `DateTime`, `String`, `Text`, `func`, `Mapped`, `mapped_column`) are already imported. No new imports needed.

---

### File 2: `src/cubcadet/config.py` — ADD `accessories_collection` field

**Current `Settings` RAG section (lines 26–31):**
```python
# RAG
qdrant_path: str = "./qdrant_data"
qdrant_url: str = ""  # when set, HTTP mode (used in Docker); overrides qdrant_path
qdrant_collection: str = "cubcadet_manuals"
embed_model: str = "BAAI/bge-base-en-v1.5"
chunk_size: int = 512
chunk_overlap: int = 64
```

**What to add:** One line immediately after `qdrant_collection`:
```python
accessories_collection: str = "cubcadet_accessories"
```

**Result should look like:**
```python
# RAG
qdrant_path: str = "./qdrant_data"
qdrant_url: str = ""  # when set, HTTP mode (used in Docker); overrides qdrant_path
qdrant_collection: str = "cubcadet_manuals"
accessories_collection: str = "cubcadet_accessories"
embed_model: str = "BAAI/bge-base-en-v1.5"
chunk_size: int = 512
chunk_overlap: int = 64
```

No env var override is needed for PoC — the default `"cubcadet_accessories"` is the only value used. (If an operator wanted to override it via env, `CUBCADET_ACCESSORIES_COLLECTION` would work automatically via pydantic-settings, but no tests or code need to exercise that.)

---

### File 3: How `database.py` picks up the new model automatically

`src/cubcadet/ingestion/database.py` already imports `Base` from `cubcadet.ingestion.models`:

```python
from cubcadet.ingestion.models import Base

def create_tables() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
```

Because `Accessory(Base)` is defined in `models.py`, SQLAlchemy automatically registers it with `Base.metadata` at class-definition time. **No changes to `database.py` are needed** — calling `create_tables()` (or `cubcadet db init`) after this story ships will create the `accessories` table.

---

### Testing

Write a unit test at `tests/ingestion/test_accessory_model.py` (create the file if it doesn't exist — check for existing test patterns under `tests/`).

**Recommended test approach** — SQLite in-memory (no real DB needed):

```python
import pytest
from sqlalchemy import create_engine, inspect
from cubcadet.ingestion.models import Base, Accessory

@pytest.fixture
def engine():
    eng = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()

def test_accessories_table_created(engine):
    inspector = inspect(engine)
    assert "accessories" in inspector.get_table_names()

def test_accessories_columns(engine):
    inspector = inspect(engine)
    cols = {c["name"] for c in inspector.get_columns("accessories")}
    expected = {
        "id", "name", "sku", "description", "product_url", "url_hash",
        "image_url", "category", "scraped_at", "indexed", "indexed_at", "created_at"
    }
    assert expected == cols

def test_make_url_hash():
    h = Accessory.make_url_hash("https://www.cubcadet.ca/en/product/123")
    assert len(h) == 64  # SHA-256 hex
    assert h == Accessory.make_url_hash("https://www.cubcadet.ca/en/product/123")  # deterministic
```

**Important:** Check `tests/` directory structure before creating the test file — existing tests may use a different folder layout or fixtures. Mirror whatever pattern is already there (e.g., if `conftest.py` has a shared `engine` fixture, use that instead of defining your own).

---

### What NOT to do

- Do NOT add a `product_id` foreign key to `Accessory` — accessories are catalog items, not per-product attachments. The architecture explicitly requires no FK to `products`.
- Do NOT run `alembic` or create a migration file — this project uses `Base.metadata.create_all` for schema management (see `database.py`), not Alembic. No migration tooling exists in the repo.
- Do NOT add `indexed=True` to the default — scraped accessories start as unindexed; Story 6.3 sets this flag after Qdrant upsert.
- Do NOT import `relationship` for `Accessory` — no relationships needed.
- Do NOT add `updated_at` — `Product` has it but `Accessory` does not need it; the AC does not specify it.

---

### Definition of Done

- [ ] `src/cubcadet/ingestion/models.py` has `Accessory` class with all 12 columns + `make_url_hash`
- [ ] `src/cubcadet/config.py` `Settings` has `accessories_collection: str = "cubcadet_accessories"`
- [ ] `uv run cubcadet db init` creates the `accessories` table without error
- [ ] Unit test passes: `accessories` table exists with correct columns in an in-memory SQLite DB
- [ ] `settings.accessories_collection` evaluates to `"cubcadet_accessories"` in a test or REPL import

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Implemented `Accessory` SQLAlchemy model with all 12 columns and `make_url_hash()` class method. Added `accessories_collection: str = "cubcadet_accessories"` to `Settings`. All 3 unit tests pass (table creation, column verification, hash determinism).

### File List

- `src/cubcadet/ingestion/models.py` (modified — `Accessory` class added)
- `src/cubcadet/config.py` (modified — `accessories_collection` field added)
- `tests/ingestion/test_accessory_model.py` (new — unit tests for model and table creation)
