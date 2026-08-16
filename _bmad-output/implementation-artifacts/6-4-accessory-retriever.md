# Story 6.4: Accessory Retriever

**Status:** review
**Epic:** 6 — Accessory Catalog Pipeline
**Story ID:** 6.4
**Created:** 2026-06-25
**Depends on:** Story 6.1 (Accessory model + config), Story 6.3 (cubcadet_accessories collection populated)

---

## Story

As a developer integrating accessories into the agent,
I want an `AccessoryRetriever` that performs hybrid BM25 + dense search over `cubcadet_accessories` with RRF fusion,
So that the agent node can call it with a query string and get back ranked `AccessoryResult` objects.

---

## Acceptance Criteria

**Given** `src/cubcadet/rag/accessory_retriever.py` is created
**When** the module is imported
**Then** it defines `AccessoryResult` as a `@dataclass` (from `dataclasses import dataclass`) with exactly these typed fields: `name: str`, `sku: str | None`, `product_url: str`, `image_url: str | None`, `category: str | None`, `score: float`
**And** `AccessoryResult` is importable by downstream nodes (`from cubcadet.rag.accessory_retriever import AccessoryResult`)

**Given** `AccessoryRetriever` is instantiated at module level
**When** `AccessoryRetriever.__init__` runs
**Then** it initializes a Qdrant client (same `_make_qdrant_client()` pattern as `retriever.py`), a `TextEmbedding` instance (DENSE_MODEL), and a `SparseTextEmbedding` instance (SPARSE_MODEL)
**And** if the Qdrant connection itself raises during `__init__` (e.g. Docker Compose race at startup), the exception is caught, logged at WARNING via `structlog.get_logger()`, and the instance is marked as unavailable — `search()` must return `[]` rather than raising at request time

**Given** the `cubcadet_accessories` collection is populated
**When** `AccessoryRetriever.search(query="engine oil change oil filter", top_k=3)` is called
**Then** it runs a dense query and a sparse query independently against `cubcadet_accessories`
**And** applies RRF fusion with `RRF_K=60` (same constant as `retriever.py`) to produce a unified ranked list
**And** returns a `list[AccessoryResult]` of length ≤ `top_k`, ordered by descending RRF score

**Given** the `cubcadet_accessories` collection does not exist OR the Qdrant client raises any exception during search
**When** `AccessoryRetriever.search(...)` is called
**Then** it catches the exception, logs `log.warning("accessory_search_failed", error=str(e))` via structlog, and returns `[]`
**And** does NOT re-raise

**Given** a valid search is performed
**When** results are returned
**Then** each `AccessoryResult.product_url` is a non-empty string
**And** field names map exactly to Story 6.3's upserted payload keys: `name` → `"name"`, `product_url` → `"product_url"`, `image_url` → `"image_url"`, `category` → `"category"`, `sku` → `"sku"`

---

## Tasks / Subtasks

- [x] Create `src/cubcadet/rag/accessory_retriever.py` with `AccessoryResult` dataclass and `AccessoryRetriever` class (AC: dataclass fields, hybrid search, RRF, startup fault tolerance, search exception handling)
- [x] Write unit tests at `tests/rag/test_accessory_retriever.py` with mocked Qdrant client and fastembed (AC: no real Qdrant or model download in CI)

---

## Dev Notes

### Overview

`AccessoryRetriever` is a near-exact mirror of `RAGRetriever` in `src/cubcadet/rag/retriever.py`, with three key differences:

| Aspect | RAGRetriever | AccessoryRetriever |
|--------|-------------|-------------------|
| Collection | `settings.qdrant_collection` | `settings.accessories_collection` |
| Return type | `list[SearchResult]` | `list[AccessoryResult]` |
| model_filter | Yes | No (accessories are not model-specific) |
| Startup fault tolerance | Raises on init failure | Catches init exception, marks unavailable |
| Search exception | Propagates | Caught → `log.warning` → returns `[]` |

The startup fault tolerance and silent search failure are the two biggest behavioral differences from `RAGRetriever`. They exist because `AccessoryRetriever` is instantiated as a module-level singleton in `nodes.py` (Story 7.3) — if it raises at import time, the entire agent fails to load.

---

### File: `src/cubcadet/rag/accessory_retriever.py` — NEW FILE

**Complete implementation:**

```python
from dataclasses import dataclass

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.rag.indexer import DENSE_MODEL, SPARSE_MODEL
from cubcadet.rag.retriever import RRF_K

log = structlog.get_logger()


@dataclass
class AccessoryResult:
    name: str
    sku: str | None
    product_url: str
    image_url: str | None
    category: str | None
    score: float


def _make_qdrant_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)


class AccessoryRetriever:
    def __init__(self) -> None:
        self._available = False
        try:
            self.client = _make_qdrant_client()
            self._dense = TextEmbedding(model_name=DENSE_MODEL)
            self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)
            self._available = True
        except Exception as e:
            log.warning("accessory_retriever_init_failed", error=str(e))

    def search(self, query: str, top_k: int = 3) -> list[AccessoryResult]:
        if not self._available:
            return []
        try:
            return self._search(query, top_k)
        except Exception as e:
            log.warning("accessory_search_failed", error=str(e))
            return []

    def _search(self, query: str, top_k: int) -> list[AccessoryResult]:
        fetch_k = top_k * 4

        dense_vec = next(self._dense.embed([query])).tolist()
        sparse_vec_raw = next(self._sparse.embed([query]))
        sparse_vec = models.SparseVector(
            indices=sparse_vec_raw.indices.tolist(),
            values=sparse_vec_raw.values.tolist(),
        )

        dense_response = self.client.query_points(
            collection_name=settings.accessories_collection,
            query=dense_vec,
            using="dense",
            limit=fetch_k,
            with_payload=True,
        )
        sparse_response = self.client.query_points(
            collection_name=settings.accessories_collection,
            query=sparse_vec,
            using="sparse",
            limit=fetch_k,
            with_payload=True,
        )

        # RRF fusion — identical algorithm to RAGRetriever
        scores: dict[str, float] = {}
        payloads: dict[str, dict] = {}

        for rank, hit in enumerate(dense_response.points):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        for rank, hit in enumerate(sparse_response.points):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        return [
            AccessoryResult(
                name=payloads[pid].get("name", ""),
                sku=payloads[pid].get("sku"),
                product_url=payloads[pid].get("product_url", ""),
                image_url=payloads[pid].get("image_url"),
                category=payloads[pid].get("category"),
                score=score,
            )
            for pid, score in ranked
        ]
```

---

### Import Sources — Be Exact

```python
from cubcadet.rag.indexer import DENSE_MODEL, SPARSE_MODEL   # "BAAI/bge-base-en-v1.5", "Qdrant/bm25"
from cubcadet.rag.retriever import RRF_K                      # 60
```

Do NOT redefine these constants. Importing them ensures `AccessoryRetriever` always stays in sync with the manuals pipeline if either value ever changes.

---

### Startup Fault Tolerance — The `_available` Flag

The `_available = False` guard is the critical safety mechanism:

```python
def __init__(self) -> None:
    self._available = False   # ← default: unavailable
    try:
        self.client = _make_qdrant_client()
        self._dense = TextEmbedding(model_name=DENSE_MODEL)
        self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)
        self._available = True  # ← only set True on full success
    except Exception as e:
        log.warning("accessory_retriever_init_failed", error=str(e))
```

If `_make_qdrant_client()` raises (Docker Compose startup race, Qdrant not yet healthy), the exception is swallowed. `search()` checks `self._available` first and returns `[]` immediately without touching `self.client`, `self._dense`, or `self._sparse` (which may not be initialized).

This is the only way to safely use `AccessoryRetriever` as a module-level singleton in `nodes.py` — if it raised at module import time, the entire agent would fail to start.

---

### Search Exception Path

```python
def search(self, query: str, top_k: int = 3) -> list[AccessoryResult]:
    if not self._available:
        return []
    try:
        return self._search(query, top_k)
    except Exception as e:
        log.warning("accessory_search_failed", error=str(e))
        return []
```

The two-level design (`search` → `_search`) keeps the public method clean and makes the exception path unit-testable: force `_search` to raise, assert `search` returns `[]` and logs the warning.

**No `query_filter`** in the `query_points` calls — accessories are not model-specific, unlike `RAGRetriever` which accepts an optional `model_filter`.

---

### Payload Field Mapping — Must Match Story 6.3 Exactly

Story 6.3 upserts these payload keys:
```python
{"name": ..., "sku": ..., "product_url": ..., "image_url": ..., "category": ..., "text": ...}
```

`AccessoryResult` maps:
```python
name         ← payloads[pid].get("name", "")
sku          ← payloads[pid].get("sku")          # None if missing — not ""
product_url  ← payloads[pid].get("product_url", "")
image_url    ← payloads[pid].get("image_url")    # None if missing
category     ← payloads[pid].get("category")     # None if missing
score        ← RRF score (float)
```

Note the difference in defaults: `name` and `product_url` default to `""` (they are `str`, not `str | None`). `sku`, `image_url`, `category` default to `None` via `.get(key)` with no default argument — that returns `None` when the key is absent, matching their `str | None` type.

---

### RRF Fusion — Identical to RAGRetriever

The RRF algorithm is copy-identical to `retriever.py`. Do NOT introduce any variation:

```python
for rank, hit in enumerate(dense_response.points):
    pid = str(hit.id)  # stringify int point IDs for dict key
    scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
    payloads[pid] = hit.payload or {}
```

`str(hit.id)` is needed because Qdrant returns integer point IDs (set in Story 6.3) as `int`, but the scores dict needs consistent string keys across dense and sparse results.

---

### File 2: `tests/rag/test_accessory_retriever.py` — NEW TEST FILE

```python
"""Unit tests for AccessoryRetriever — Qdrant and fastembed fully mocked."""
from unittest.mock import MagicMock, patch

import pytest


def _make_dense_vec(dim: int = 768):
    v = MagicMock()
    v.tolist.return_value = [0.0] * dim
    return v


def _make_sparse_vec():
    v = MagicMock()
    v.indices = MagicMock()
    v.indices.tolist.return_value = [0, 1]
    v.values = MagicMock()
    v.values.tolist.return_value = [0.5, 0.5]
    return v


def _make_hit(point_id: int, payload: dict):
    hit = MagicMock()
    hit.id = point_id
    hit.payload = payload
    return hit


@pytest.fixture
def retriever():
    """AccessoryRetriever with Qdrant client and fastembed mocked."""
    with patch("cubcadet.rag.accessory_retriever._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_retriever.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_retriever.SparseTextEmbedding") as mock_sparse_cls:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense = MagicMock()
        mock_dense.embed.return_value = iter([_make_dense_vec()])
        mock_dense_cls.return_value = mock_dense

        mock_sparse = MagicMock()
        mock_sparse.embed.return_value = iter([_make_sparse_vec()])
        mock_sparse_cls.return_value = mock_sparse

        from cubcadet.rag.accessory_retriever import AccessoryRetriever
        r = AccessoryRetriever()
        r._mock_client = mock_client
        r._mock_dense = mock_dense
        r._mock_sparse = mock_sparse
        yield r


def test_search_returns_accessory_results(retriever):
    """Happy path: search returns ranked AccessoryResult objects."""
    hit1 = _make_hit(1, {
        "name": "Oil Filter",
        "sku": "490-200-M114",
        "product_url": "https://www.cubcadet.ca/en/oil-filter.html",
        "image_url": None,
        "category": "Filters",
    })
    hit2 = _make_hit(2, {
        "name": "Engine Oil",
        "sku": "737-3122",
        "product_url": "https://www.cubcadet.ca/en/engine-oil.html",
        "image_url": "https://cdn/oil.jpg",
        "category": "Oils",
    })

    mock_dense_response = MagicMock()
    mock_dense_response.points = [hit1, hit2]
    mock_sparse_response = MagicMock()
    mock_sparse_response.points = [hit2, hit1]  # different ranking

    retriever.client.query_points.side_effect = [mock_dense_response, mock_sparse_response]
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    from cubcadet.rag.accessory_retriever import AccessoryResult
    results = retriever.search("how to change engine oil", top_k=3)

    assert len(results) <= 3
    assert all(isinstance(r, AccessoryResult) for r in results)
    assert all(r.product_url for r in results)


def test_search_returns_empty_when_unavailable():
    """search() returns [] immediately when _available=False (init failed)."""
    with patch("cubcadet.rag.accessory_retriever._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_retriever.TextEmbedding"), \
         patch("cubcadet.rag.accessory_retriever.SparseTextEmbedding"):

        mock_client_fn.side_effect = RuntimeError("Qdrant not ready")

        from cubcadet.rag.accessory_retriever import AccessoryRetriever
        r = AccessoryRetriever()

    assert r._available is False
    results = r.search("oil change")
    assert results == []


def test_search_returns_empty_on_query_exception(retriever):
    """search() catches query exceptions, logs warning, returns []."""
    retriever._dense.embed.side_effect = RuntimeError("embedding failed")

    results = retriever.search("oil change")
    assert results == []


def test_accessory_result_dataclass_fields():
    """AccessoryResult has exactly the required fields with correct types."""
    from cubcadet.rag.accessory_retriever import AccessoryResult
    import dataclasses

    fields = {f.name: f for f in dataclasses.fields(AccessoryResult)}
    assert set(fields.keys()) == {"name", "sku", "product_url", "image_url", "category", "score"}
    # Spot-check types
    assert fields["name"].type == str or "str" in str(fields["name"].type)
    assert fields["score"].type == float or "float" in str(fields["score"].type)


def test_rrf_fusion_combines_dense_and_sparse(retriever):
    """A point appearing in both dense and sparse results gets a higher RRF score."""
    shared_hit = _make_hit(10, {
        "name": "Shared Item",
        "sku": None,
        "product_url": "https://www.cubcadet.ca/en/shared.html",
        "image_url": None,
        "category": "Test",
    })
    dense_only_hit = _make_hit(20, {
        "name": "Dense Only",
        "sku": None,
        "product_url": "https://www.cubcadet.ca/en/dense.html",
        "image_url": None,
        "category": "Test",
    })

    mock_dense_response = MagicMock()
    mock_dense_response.points = [shared_hit, dense_only_hit]
    mock_sparse_response = MagicMock()
    mock_sparse_response.points = [shared_hit]

    retriever.client.query_points.side_effect = [mock_dense_response, mock_sparse_response]
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    results = retriever.search("test query", top_k=3)

    # Shared item appears in both → higher RRF score → ranked first
    assert results[0].name == "Shared Item"


def test_no_model_filter_in_query(retriever):
    """query_points is called without query_filter (no model-specific filtering)."""
    mock_response = MagicMock()
    mock_response.points = []
    retriever.client.query_points.return_value = mock_response
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    retriever.search("test")

    for call in retriever.client.query_points.call_args_list:
        kwargs = call.kwargs
        assert "query_filter" not in kwargs or kwargs.get("query_filter") is None
```

---

### What NOT to Do

- Do NOT add `model_filter` parameter to `search()` — accessories are catalog-wide, not model-specific
- Do NOT redefine `RRF_K`, `DENSE_MODEL`, or `SPARSE_MODEL` — import them from the existing modules
- Do NOT let `__init__` raise — the entire point of the fault-tolerance pattern is that `AccessoryRetriever()` always succeeds (marking itself unavailable on failure)
- Do NOT return `None` from `search()` on failure — always return `[]` (Story 7.3 does `for r in results` with no None check)
- Do NOT use `settings.qdrant_collection` — use `settings.accessories_collection`
- Do NOT add the `text` field to `AccessoryResult` — the `text` key is stored in the Qdrant payload (for debugging) but is not part of the retriever's return type
- Do NOT add `fetch_k` as a public parameter — it's internal (`top_k * 4`), same as `RAGRetriever`

---

### This Module Is the Epic 6 → Epic 7 Contract

`AccessoryResult` defined here is imported by Story 7.3's `find_accessories` node:

```python
# In nodes.py (Story 7.3):
from cubcadet.rag.accessory_retriever import AccessoryResult, AccessoryRetriever
```

The exact field names on `AccessoryResult` are used by Story 7.4's `assemble_message` to build the markdown recommendation list. Getting the field names right here prevents a cascade of bugs in Epic 7.

---

### Definition of Done

- [ ] `src/cubcadet/rag/accessory_retriever.py` created
- [ ] `AccessoryResult` is a `@dataclass` with fields: `name: str`, `sku: str | None`, `product_url: str`, `image_url: str | None`, `category: str | None`, `score: float`
- [ ] `AccessoryRetriever.__init__` catches all exceptions, logs warning, sets `_available = False`
- [ ] `search()` returns `[]` when `_available` is False — no attributes accessed on partially-initialized self
- [ ] `search()` catches all query-time exceptions, logs `"accessory_search_failed"`, returns `[]`
- [ ] RRF fusion uses `RRF_K` imported from `retriever.py` (value 60)
- [ ] No `query_filter` passed to `query_points` calls
- [ ] Payload fields map exactly to Story 6.3 payload keys
- [ ] All 6 unit tests pass with mocked Qdrant + fastembed

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Created `AccessoryResult` dataclass (6 fields) and `AccessoryRetriever` with startup fault tolerance (`_available` flag), hybrid dense+sparse search, RRF fusion (RRF_K=60 imported from retriever.py), and silent exception handling. All 6 unit tests pass. Full suite: 50/50 green.

### File List

- `src/cubcadet/rag/accessory_retriever.py` (new — `AccessoryResult` dataclass + `AccessoryRetriever` class)
- `tests/rag/test_accessory_retriever.py` (new — unit tests with mocked Qdrant + fastembed)
