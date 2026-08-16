# Story 6.3: Accessory Indexer and CLI Command

**Status:** review
**Epic:** 6 — Accessory Catalog Pipeline
**Story ID:** 6.3
**Created:** 2026-06-25
**Depends on:** Story 6.1 (Accessory model + accessories_collection config), Story 6.2 (scraped rows in DB)

---

## Story

As a developer building the accessory retrieval pipeline,
I want an `AccessoryIndexer` that creates the `cubcadet_accessories` Qdrant collection, embeds all scraped accessories, upserts them as points, and is accessible via an `index-accessories` CLI command,
So that the accessories are searchable via hybrid retrieval.

---

## Acceptance Criteria

**Given** `src/cubcadet/rag/accessory_indexer.py` is created
**When** `AccessoryIndexer.create_collection()` is called
**Then** a Qdrant collection named `settings.accessories_collection` is created with the same vector configuration as `cubcadet_manuals`: a `dense` named vector (768-dim, Cosine) and a `sparse` named vector with IDF modifier
**And** if the collection already exists, `create_collection()` is a no-op (idempotent)

**Given** the collection exists and the `accessories` table has rows with `indexed=False`
**When** `AccessoryIndexer.index_all()` is called
**Then** for each unindexed accessory, the text `f"{name}. {category}. {description}"` is embedded using the same `TextEmbedding` (DENSE_MODEL) and `SparseTextEmbedding` (SPARSE_MODEL) instances as the manuals indexer
**And** a Qdrant point is upserted with `id=accessory.id` (integer row ID) and payload: `{"name": ..., "sku": ..., "product_url": ..., "image_url": ..., "category": ..., "text": <embedded text>}`
**And** after successful upsert, `accessory.indexed` is set to `True` and `accessory.indexed_at` is set to current UTC time in the DB
**And** if the collection already exists, `create_collection()` is a no-op (idempotent)

**Given** `src/cubcadet/cli.py` has both commands
**When** `uv run cubcadet index-accessories` is run
**Then** it calls `AccessoryIndexer().create_collection()` then `AccessoryIndexer().index_all()` and prints a count of accessories indexed
**And** exits with code 0 on success

**Given** indexing has completed
**When** the `cubcadet_accessories` Qdrant collection is queried for point count
**Then** the count equals the number of `accessories` rows where `indexed=True`

---

## Tasks / Subtasks

- [x] Create `src/cubcadet/rag/accessory_indexer.py` with `AccessoryIndexer` class (AC: create_collection, index_all, upsert, mark indexed)
- [x] Add `index-accessories` command to `src/cubcadet/cli.py` (AC: CLI command, count output)
- [x] Write unit tests at `tests/rag/test_accessory_indexer.py` with mocked Qdrant client and fastembed (AC: no real Qdrant or model download in CI)

---

## Dev Notes

### Overview

`AccessoryIndexer` mirrors `RAGIndexer` from `src/cubcadet/rag/indexer.py` but targets the `cubcadet_accessories` collection and embeds accessory text (not document chunks). Key differences from `RAGIndexer`:

| Aspect | RAGIndexer | AccessoryIndexer |
|--------|-----------|-----------------|
| Source data | `Manual` rows + Docling JSON | `Accessory` rows from DB |
| Unit of embedding | `Chunk` objects (many per manual) | One string per accessory |
| Point ID | `str(uuid.uuid4())` | `accessory.id` (integer row PK) |
| Collection name | `settings.qdrant_collection` | `settings.accessories_collection` |
| model_filter support | Yes (`model_names` payload field) | No (accessories are not model-specific) |
| force flag | Yes (delete + recreate) | No (not needed for PoC) |

**Important model name correction:** The architecture doc says "SPLADE (`prithivida/Splade_PP_en_v1`)" for the sparse model. This is **wrong** — the actual codebase uses `"Qdrant/bm25"` (see `indexer.py` line 26: `SPARSE_MODEL = "Qdrant/bm25"`). Use the constants from `indexer.py`, not the architecture doc string.

---

### File 1: `src/cubcadet/rag/accessory_indexer.py` — NEW FILE

**Imports — reuse the exact same imports as `indexer.py`:**

```python
from datetime import datetime, timezone

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Accessory
from cubcadet.rag.indexer import DENSE_DIM, DENSE_MODEL, SPARSE_MODEL
```

Import `DENSE_DIM`, `DENSE_MODEL`, and `SPARSE_MODEL` directly from `indexer.py` — do NOT redefine them. This ensures the accessory collection always stays in sync with the manuals collection's model choices.

**Client factory — copy `_make_qdrant_client` from `retriever.py`:**

```python
log = structlog.get_logger()

BATCH_SIZE = 64  # same as RAGIndexer


def _make_qdrant_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)
```

**Full class:**

```python
class AccessoryIndexer:
    def __init__(self) -> None:
        self.client = _make_qdrant_client()
        log.info("loading_embed_models")
        self._dense = TextEmbedding(model_name=DENSE_MODEL)
        self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)

    def create_collection(self) -> None:
        """Create cubcadet_accessories collection. No-op if it already exists."""
        if self.client.collection_exists(settings.accessories_collection):
            log.info("collection_already_exists", name=settings.accessories_collection)
            return
        self.client.create_collection(
            collection_name=settings.accessories_collection,
            vectors_config={
                "dense": models.VectorParams(
                    size=DENSE_DIM,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(
                    modifier=models.Modifier.IDF,
                )
            },
        )
        log.info("collection_created", name=settings.accessories_collection)

    def index_all(self) -> int:
        """Embed and upsert all unindexed accessories. Returns count indexed."""
        with get_session() as session:
            accessories = (
                session.query(Accessory)
                .filter(Accessory.indexed == False)  # noqa: E712
                .all()
            )
            # Detach from session before closing — we'll re-open per batch
            rows = [
                {
                    "id": a.id,
                    "name": a.name or "",
                    "sku": a.sku,
                    "description": a.description or "",
                    "product_url": a.product_url,
                    "image_url": a.image_url,
                    "category": a.category or "",
                }
                for a in accessories
            ]

        if not rows:
            log.info("no_unindexed_accessories")
            return 0

        log.info("indexing_accessories", count=len(rows))
        self._upsert_batch(rows)

        # Mark indexed in DB
        ids = [r["id"] for r in rows]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with get_session() as session:
            session.query(Accessory).filter(Accessory.id.in_(ids)).update(
                {"indexed": True, "indexed_at": now},
                synchronize_session=False,
            )

        log.info("accessories_indexed", count=len(rows))
        return len(rows)

    def _upsert_batch(self, rows: list[dict]) -> None:
        texts = [
            f"{r['name']}. {r['category']}. {r['description']}"
            for r in rows
        ]

        dense_vecs = list(self._dense.embed(texts, batch_size=BATCH_SIZE))
        sparse_vecs = list(self._sparse.embed(texts, batch_size=BATCH_SIZE))

        points = []
        for row, dv, sv in zip(rows, dense_vecs, sparse_vecs):
            sparse_qdrant = models.SparseVector(
                indices=sv.indices.tolist(),
                values=sv.values.tolist(),
            )
            points.append(
                models.PointStruct(
                    id=row["id"],  # integer row PK — NOT uuid like RAGIndexer
                    vector={"dense": dv.tolist(), "sparse": sparse_qdrant},
                    payload={
                        "name": row["name"],
                        "sku": row["sku"],
                        "product_url": row["product_url"],
                        "image_url": row["image_url"],
                        "category": row["category"],
                        "text": texts[rows.index(row)],
                    },
                )
            )

        self.client.upsert(
            collection_name=settings.accessories_collection,
            points=points,
        )
```

**Payload text field:** Store the exact embedded string (`f"{name}. {category}. {description}"`) as `payload["text"]`. Story 6.4's `AccessoryRetriever` doesn't use this field directly, but it's useful for debugging and is the convention established in `RAGIndexer`.

**Index tracking pattern:** After `upsert()` succeeds, use a bulk `session.query(...).filter(...in_(ids)).update(...)` — this is more efficient than opening one session per accessory.

---

### File 2: `src/cubcadet/cli.py` — ADD `index-accessories` command

The existing CLI (from Story 6.2's context) ends with `scrape-accessories`. Add `index-accessories` after it:

```python
@app.command("index-accessories")
def index_accessories() -> None:
    """Embed scraped accessories and upsert to Qdrant collection."""
    _configure_logging()
    from cubcadet.rag.accessory_indexer import AccessoryIndexer
    console.print(Panel("Indexing accessories into Qdrant...", style="bold yellow"))
    indexer = AccessoryIndexer()
    indexer.create_collection()
    count = indexer.index_all()
    console.print(f"[green]Indexed {count} accessories.[/green]")
```

**Pattern notes:**
- Lazy import inside command body (same as all existing commands — avoids loading fastembed at CLI startup)
- Call `create_collection()` first, then `index_all()` — always safe because `create_collection()` is idempotent
- `AccessoryIndexer()` is synchronous (no `asyncio.run()`)

---

### File 3: `tests/rag/test_accessory_indexer.py` — NEW TEST FILE

The `tests/rag/` directory already has `__init__.py`. Create the test file there.

**Critical:** `AccessoryIndexer.__init__` loads fastembed models (slow, downloads ~500MB) and opens a Qdrant client. Both must be mocked in tests.

```python
"""Unit tests for AccessoryIndexer — Qdrant client and fastembed models mocked."""
from unittest.mock import MagicMock, call, patch

import pytest


@pytest.fixture
def indexer():
    """Return AccessoryIndexer with all heavy dependencies mocked."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense = MagicMock()
        mock_dense_cls.return_value = mock_dense

        mock_sparse = MagicMock()
        mock_sparse_cls.return_value = mock_sparse

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        inst = AccessoryIndexer()
        # Expose mocks for test assertions
        inst._mock_client = mock_client
        inst._mock_dense = mock_dense
        inst._mock_sparse = mock_sparse
        yield inst


def test_create_collection_when_not_exists(indexer):
    """create_collection() calls client.create_collection when collection absent."""
    indexer.client.collection_exists.return_value = False
    indexer.create_collection()
    indexer.client.create_collection.assert_called_once()
    call_kwargs = indexer.client.create_collection.call_args.kwargs
    assert "dense" in call_kwargs["vectors_config"]
    assert "sparse" in call_kwargs["sparse_vectors_config"]


def test_create_collection_idempotent(indexer):
    """create_collection() is a no-op when collection already exists."""
    indexer.client.collection_exists.return_value = True
    indexer.create_collection()
    indexer.client.create_collection.assert_not_called()


def _make_vec(dim: int = 768):
    """Return a mock embedding vector."""
    vec = MagicMock()
    vec.tolist.return_value = [0.0] * dim
    return vec


def _make_sparse_vec():
    """Return a mock sparse embedding vector."""
    vec = MagicMock()
    vec.indices = MagicMock()
    vec.indices.tolist.return_value = [0, 1]
    vec.values = MagicMock()
    vec.values.tolist.return_value = [0.5, 0.5]
    return vec


def test_index_all_embeds_and_upserts():
    """index_all() embeds unindexed accessories and calls client.upsert."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls, \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense_inst = MagicMock()
        mock_dense_inst.embed.return_value = [_make_vec()]
        mock_dense_cls.return_value = mock_dense_inst

        mock_sparse_inst = MagicMock()
        mock_sparse_inst.embed.return_value = [_make_sparse_vec()]
        mock_sparse_cls.return_value = mock_sparse_inst

        # Mock DB session with one unindexed accessory
        from unittest.mock import MagicMock
        mock_acc = MagicMock()
        mock_acc.id = 42
        mock_acc.name = "Oil Filter"
        mock_acc.sku = "490-200-M114"
        mock_acc.description = "High-quality oil filter"
        mock_acc.product_url = "https://www.cubcadet.ca/en/test.html"
        mock_acc.image_url = None
        mock_acc.category = "Filters"

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [mock_acc]
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        count = indexer.index_all()

    assert count == 1
    mock_client.upsert.assert_called_once()
    upsert_kwargs = mock_client.upsert.call_args.kwargs
    assert len(upsert_kwargs["points"]) == 1
    point = upsert_kwargs["points"][0]
    assert point.id == 42  # integer row ID, not UUID


def test_index_all_returns_zero_when_nothing_to_index():
    """index_all() returns 0 and skips upsert when all accessories are indexed."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding"), \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding"), \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        count = indexer.index_all()

    assert count == 0
    mock_client.upsert.assert_not_called()


def test_embedded_text_format():
    """Embedded text string follows {name}. {category}. {description} format."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client"), \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls, \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_dense_inst = MagicMock()
        captured_texts = []

        def capture_embed(texts, batch_size=64):
            captured_texts.extend(texts)
            return [_make_vec() for _ in texts]

        mock_dense_inst.embed.side_effect = capture_embed
        mock_dense_cls.return_value = mock_dense_inst

        mock_sparse_inst = MagicMock()
        mock_sparse_inst.embed.return_value = [_make_sparse_vec()]
        mock_sparse_cls.return_value = mock_sparse_inst

        mock_acc = MagicMock()
        mock_acc.id = 1
        mock_acc.name = "Blade Kit"
        mock_acc.sku = None
        mock_acc.description = "Replacement blades"
        mock_acc.product_url = "https://www.cubcadet.ca/en/blade.html"
        mock_acc.image_url = None
        mock_acc.category = "Blades"

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [mock_acc]
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        indexer.index_all()

    assert len(captured_texts) == 1
    assert captured_texts[0] == "Blade Kit. Blades. Replacement blades"
```

---

### Batch Efficiency Note

All accessories are loaded and embedded in a single batch (not one at a time). This is intentional — the accessories catalog is small (tens to low hundreds of items), so a single batch call to `self._dense.embed(texts, batch_size=BATCH_SIZE)` and one `client.upsert()` call is appropriate. Do NOT loop one accessory at a time.

---

### Point ID: Integer, Not UUID

`RAGIndexer` uses `str(uuid.uuid4())` as the point ID. `AccessoryIndexer` uses `accessory.id` (the integer primary key from the `accessories` table). This is intentional:

- Accessories are uniquely identified by their DB row ID
- Integer IDs allow deterministic upsert (re-running `index-accessories` will overwrite the same point, not create duplicates)
- The architecture spec explicitly calls for integer row IDs for accessories

```python
models.PointStruct(
    id=row["id"],  # int — NOT str(uuid.uuid4())
    ...
)
```

Qdrant accepts both integer and string (UUID) point IDs.

---

### `payload["text"]` Field

Store the embedded string in the payload:

```python
"text": f"{row['name']}. {row['category']}. {row['description']}"
```

This is the same string passed to the embedding models. Story 6.4's `AccessoryRetriever` does **not** use this field for search (it embeds the query at search time), but it's stored for:
- Debugging / inspection
- Consistency with the manuals collection convention

---

### Idempotency of `index_all()`

Running `index-accessories` twice should be safe:
- First run: all accessories have `indexed=False` → all are embedded and upserted; `indexed` → `True`
- Second run: no accessories have `indexed=False` → `index_all()` returns 0, no Qdrant calls

If an operator wants to force re-index (e.g., after model changes), they can manually reset `indexed=False` in the DB and re-run. No `--force` flag is needed for PoC.

---

### What NOT to Do

- Do NOT redefine `DENSE_MODEL`, `SPARSE_MODEL`, or `DENSE_DIM` — import them from `indexer.py`
- Do NOT use `str(uuid.uuid4())` as the point ID — use the integer `accessory.id`
- Do NOT use `"prithivida/Splade_PP_en_v1"` or any SPLADE model — the codebase uses `"Qdrant/bm25"` (the architecture doc is wrong on this point)
- Do NOT add `model_filter` / `model_names` to the payload — accessories are not model-specific
- Do NOT use `settings.qdrant_collection` — use `settings.accessories_collection` (`"cubcadet_accessories"`)
- Do NOT open one DB session per accessory — load all unindexed rows in one query, upsert in one batch, mark all indexed in one bulk update
- Do NOT add a `--force` flag to the CLI command — out of scope for PoC
- Do NOT import `AccessoryIndexer` at module top of `cli.py` — keep the lazy import inside the command body (same as all other commands)

---

### Previous Story Context

**From 6.1:** `Accessory` model has `indexed: bool` (default False) and `indexed_at: DateTime | None`. The `id` field is a `BigInteger` PK — Qdrant accepts Python `int` for point IDs with no conversion needed.

**From 6.2:** `AccessoryScraper.run()` never modifies `indexed` or `indexed_at` — those fields start at `False`/`None` for all scraped rows and are exclusively managed by `AccessoryIndexer`.

---

### Definition of Done

- [ ] `src/cubcadet/rag/accessory_indexer.py` created with `AccessoryIndexer` class
- [ ] `create_collection()` creates collection with dense (768-dim, Cosine) + sparse (IDF) vectors named `"dense"` and `"sparse"`
- [ ] `create_collection()` is idempotent (no-op if collection exists)
- [ ] `index_all()` embeds using `f"{name}. {category}. {description}"` format
- [ ] Points upserted with integer `accessory.id` as point ID
- [ ] Payload keys: `name`, `sku`, `product_url`, `image_url`, `category`, `text`
- [ ] `accessory.indexed = True` and `accessory.indexed_at` set after successful upsert
- [ ] `index-accessories` CLI command added and calls `create_collection()` then `index_all()`
- [ ] Unit tests pass with mocked Qdrant client and fastembed — no downloads in CI
- [ ] Manual smoke test: `uv run cubcadet index-accessories` after scraping yields point count in Qdrant equal to `SELECT COUNT(*) FROM accessories WHERE indexed=TRUE`

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Created `AccessoryIndexer` with `create_collection()` (idempotent, dense 768-dim Cosine + sparse IDF) and `index_all()` (single-batch embed, integer point IDs, bulk `indexed` flag update). Added `index-accessories` CLI command. All 5 unit tests pass with mocked Qdrant + fastembed.

### File List

- `src/cubcadet/rag/accessory_indexer.py` (new — `AccessoryIndexer` class)
- `src/cubcadet/cli.py` (modified — `index-accessories` command added)
- `tests/rag/test_accessory_indexer.py` (new — unit tests with mocked Qdrant + fastembed)
