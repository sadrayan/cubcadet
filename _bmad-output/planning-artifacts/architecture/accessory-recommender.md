---
title: Accessory Recommender — Architecture Specification
status: approved
created: 2026-06-24
feature: Accessory Recommendations
---

# Accessory Recommender — Architecture Specification

## Summary

When a user asks a maintenance or troubleshooting question, the assistant surfaces 1–3 relevant riding mower accessories from the Cub Cadet catalog, inserted between the answer body and the citation section. Recommendations are derived from the **synthesized response text** (not the raw user query) so that the LLM's own elaboration — e.g. mentioning "oil filter" in an oil-change answer — drives accessory discovery.

---

## Design Decisions

| # | Decision | Choice | Rationale |
|---|----------|--------|-----------|
| D1 | Accessory storage | Separate Qdrant collection (`cubcadet_accessories`) | Prevents accessories from competing with manual chunks in the main RRF ranking pool |
| D2 | Trigger | Always (all query types that generate a response) | Simpler; relevance threshold is loose for PoC — tune later |
| D3 | Search signal | Synthesized response text (not raw user query) | LLM elaboration surfaces related parts the user query doesn't name (e.g. "oil filter" → oil filter accessory) |
| D4 | Message layout | Answer → Accessories → Citations | Keeps citations at bottom; accessories appear while answer is fresh in user's mind |
| D5 | Accessory scope | All categories on `/en/lawn-mowers/riding-mower-accessories/` | Full catalog; no filtering for PoC |
| D6 | Freshness | Static one-time scrape | Acceptable for demo PoC |
| D7 | Relevance threshold | Loose — always show top 3 results | Fine-tune cutoff in a future story if results are poor |

---

## Architecture Overview

### Graph Shape (updated)

```
START
  │
  ▼
classify_query ──┬── out_of_scope    → handle_out_of_scope → END
                 ├── clarification   → ask_clarification   → END
                 ├── troubleshooting → troubleshooting_flow ─┐
                 └── (else)          → retrieve_context      │
                                           │                  │
                                           ▼                  │
                                     generate_response        │
                                           │                  │
                                           ▼                  │
                                     find_accessories  ◄──────┘
                                           │
                                           ▼
                                     assemble_message
                                           │
                                           ▼
                                          END
```

**Key change from current graph**: `generate_response` no longer appends to `messages` directly. It stores `answer_text` and `citation_index` in state. `find_accessories` searches using `answer_text`. `assemble_message` combines all three sections into the final message and appends to `messages`.

`troubleshooting_flow` follows the same pattern: store answer + citation index in state, then route through `find_accessories → assemble_message`.

---

## Data Layer

### New: `Accessory` SQLAlchemy Model

File: `src/cubcadet/ingestion/models.py` (extend existing file)

```python
class Accessory(Base):
    __tablename__ = "accessories"

    id: Mapped[int]                  # PK
    name: Mapped[str]                # product display name
    sku: Mapped[str | None]          # part number / SKU
    description: Mapped[str | None]  # full product description text
    product_url: Mapped[str]         # canonical product page URL
    url_hash: Mapped[str]            # SHA-256 of product_url (unique key)
    image_url: Mapped[str | None]    # hero image URL
    category: Mapped[str | None]     # sub-category label from listing page
    scraped_at: Mapped[datetime | None]
    indexed: Mapped[bool]            # True once upserted into Qdrant
    indexed_at: Mapped[datetime | None]
```

### New: `cubcadet_accessories` Qdrant Collection

Same vector configuration as `cubcadet_manuals`:
- `dense` vector: 768-dim (BAAI/bge-base-en-v1.5)
- `sparse` vector: SPLADE (`prithivida/Splade_PP_en_v1`)

**Text to embed per accessory** (concatenated into one document):
```
{name}. {category}. {description}
```

**Qdrant payload per point**:
```json
{
  "name": "...",
  "sku": "...",
  "product_url": "...",
  "image_url": "...",
  "category": "...",
  "text": "<embedded text>"
}
```

One point per accessory (no chunking — descriptions are short).

---

## New Config Field

File: `src/cubcadet/config.py`

```python
accessories_collection: str = "cubcadet_accessories"
```

---

## New Files

### `src/cubcadet/ingestion/accessory_scraper.py`

Responsibility: crawl the accessory listing, paginate, visit each product page, extract fields, upsert into `accessories` table.

```
AccessoryScraper
  .scrape_listing(base_url)     → paginate /en/lawn-mowers/riding-mower-accessories/
  .scrape_product(url)          → extract name, sku, description, image_url, category
  .run()                        → scrape_listing → for each url: scrape_product → upsert DB
```

Reuses existing HTTP session patterns from `scraper.py` (httpx + crawl_delay_seconds).

### `src/cubcadet/rag/accessory_indexer.py`

Responsibility: load unindexed `Accessory` rows from DB → embed → upsert into Qdrant.

```
AccessoryIndexer
  .create_collection()          → create cubcadet_accessories with dense+sparse vectors
  .index_all()                  → query DB where indexed=False, embed, upsert, mark indexed
```

Mirrors existing `Indexer` in `indexer.py`.

### `src/cubcadet/rag/accessory_retriever.py`

Responsibility: hybrid BM25 + dense search over `cubcadet_accessories`, RRF fusion, return top 3.

```python
@dataclass
class AccessoryResult:
    name: str
    sku: str | None
    product_url: str
    image_url: str | None
    category: str | None
    score: float

class AccessoryRetriever:
    def search(self, query: str, top_k: int = 3) -> list[AccessoryResult]: ...
```

Mirrors `RAGRetriever.search()` but targets the accessories collection. No `model_filter` — accessories are not model-specific.

---

## Agent State Changes

File: `src/cubcadet/agent/state.py`

Add three fields to `AgentState`:

```python
answer_text: str | None               # raw answer from LLM, before assembly
citation_index: list[tuple] | None    # [(source_pdf, page, url), ...]
recommended_accessories: list[dict]   # [{name, sku, product_url, image_url, category}, ...]
```

---

## Agent Node Changes

File: `src/cubcadet/agent/nodes.py`

### `generate_response` (refactored)

- Generates answer text (same LLM call, same citation logic)
- **Instead of appending to `messages`**, stores:
  - `state["answer_text"]` = generated answer string
  - `state["citation_index"]` = `[(source_pdf, page, url), ...]`
- Returns `{"answer_text": ..., "citation_index": ...}` — no `messages` key

### `troubleshooting_flow` (refactored)

Same pattern: interrupt-based probe/resolve stays intact. At the end, instead of appending to `messages`, stores `answer_text` and `citation_index` in state.

### `find_accessories` (new node)

```python
def find_accessories(state: AgentState) -> dict:
    query = state.get("answer_text") or _last_user_query(state)
    results = _accessory_retriever.search(query, top_k=3)
    return {
        "recommended_accessories": [
            {"name": r.name, "sku": r.sku, "product_url": r.product_url,
             "image_url": r.image_url, "category": r.category}
            for r in results
        ]
    }
```

Module-level singleton `_accessory_retriever = AccessoryRetriever()` (same pattern as `_retriever`).

### `assemble_message` (new node)

Builds final message in order: answer → accessories section → citations.

```
{answer_text}

---
**Recommended Parts & Accessories**
- [Name](product_url) — Category
- ...

---
**References**
[1] [src, p.N](url#page=N)
...
```

Returns `{"messages": [{"role": "assistant", "content": full_text}]}`.
If `recommended_accessories` is empty, the accessories section is omitted.
If `citation_index` is empty, the references section is omitted.

---

## Graph Changes

File: `src/cubcadet/agent/graph.py`

```python
# New nodes
_builder.add_node("find_accessories", find_accessories)
_builder.add_node("assemble_message", assemble_message)

# Updated edges
_builder.add_edge("generate_response", "find_accessories")      # was → END
_builder.add_edge("troubleshooting_flow", "find_accessories")   # was → END
_builder.add_edge("find_accessories", "assemble_message")
_builder.add_edge("assemble_message", END)

# Terminal nodes unchanged
_builder.add_edge("handle_out_of_scope", END)
_builder.add_edge("ask_clarification", END)
```

---

## CLI Commands

File: `src/cubcadet/cli.py` — add two new Typer commands:

```
uv run cubcadet scrape-accessories      # run AccessoryScraper.run()
uv run cubcadet index-accessories       # run AccessoryIndexer.index_all()
```

---

## File Change Summary

| File | Change Type | Description |
|------|-------------|-------------|
| `src/cubcadet/ingestion/models.py` | Extend | Add `Accessory` table |
| `src/cubcadet/ingestion/accessory_scraper.py` | New | Crawl + extract accessory pages |
| `src/cubcadet/rag/accessory_indexer.py` | New | Embed + upsert to Qdrant |
| `src/cubcadet/rag/accessory_retriever.py` | New | Hybrid search over accessories |
| `src/cubcadet/config.py` | Extend | Add `accessories_collection` |
| `src/cubcadet/agent/state.py` | Extend | Add 3 new state fields |
| `src/cubcadet/agent/nodes.py` | Refactor + Extend | Refactor `generate_response` + `troubleshooting_flow`; add `find_accessories`, `assemble_message` |
| `src/cubcadet/agent/graph.py` | Extend | Wire new nodes and edges |
| `src/cubcadet/cli.py` | Extend | Add `scrape-accessories`, `index-accessories` commands |

---

## Sequencing (Implementation Order)

```
Epic A — Data Layer
  A1  Add Accessory model + DB migration
  A2  Accessory scraper (listing + product pages)
  A3  Accessory indexer (embed + Qdrant collection)
  A4  Accessory retriever

Epic B — Agent Integration
  B1  AgentState new fields
  B2  Refactor generate_response + troubleshooting_flow (store in state, no messages append)
  B3  find_accessories node
  B4  assemble_message node
  B5  Graph wiring

Epic C — CLI
  C1  scrape-accessories command
  C2  index-accessories command
```

A and C can be developed independently. B depends on A4 (retriever must exist before `find_accessories`). B2 is a **refactor with a contract change** — write it with tests before wiring B3/B4.

---

## Open Questions (Deferred)

| ID | Question | Impact |
|----|----------|--------|
| OQ-A1 | Accessory description quality on cubcadet.ca — some may be thin (1 sentence). Consider augmenting with spec table text scraped from product page. | Retrieval quality |
| OQ-A2 | Qdrant point ID strategy for accessories — use integer row ID from DB or UUID? | Minor; row ID is simpler |
| OQ-A3 | When `find_accessories` returns results with very low scores, should we still show them? | Loose threshold is fine for PoC; add score floor in v2 |
| OQ-A4 | Gradio UI — does the accessories section need special rendering (images, cards) or is markdown list sufficient? | UX polish; markdown is fine for demo |
