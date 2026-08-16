---
stepsCompleted: [1, 2, 3, 4]
inputDocuments:
  - _bmad-output/planning-artifacts/prds/prd-cubcadet-2026-06-19/prd.md
  - _bmad-output/planning-artifacts/prds/prd-cubcadet-2026-06-19/addendum.md
  - _bmad-output/planning-artifacts/architecture/accessory-recommender.md
---

# Cub Cadet AI Maintenance Assistant — Accessory Recommender Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for the Accessory Recommender feature, decomposing requirements from the PRD, addendum, and Architecture Specification into implementable stories. The scope is the **new Accessory Recommender capability** being added to the existing assistant.

## Requirements Inventory

### Functional Requirements

FR1: The system shall scrape and catalogue all accessories from `cubcadet.ca/en/lawn-mowers/riding-mower-accessories/`, including: name, SKU, description, product URL, image URL, and category.

FR2: The system shall persist each scraped accessory to a relational `accessories` table, tracking scrape status and index status.

FR3: The system shall embed accessory data (concatenated as `{name}. {category}. {description}`) using the same dense and sparse models as the manuals pipeline, and store them in a separate Qdrant collection (`cubcadet_accessories`) — one point per accessory, no chunking.

FR4: After generating an answer, the system shall perform a hybrid BM25 + dense search against the `cubcadet_accessories` Qdrant collection using the **synthesized answer text** as the search signal (not the raw user query).

FR5: The system shall return up to 3 accessory recommendations per response for all query types that produce an answer (maintenance, troubleshooting, specs).

FR6: Accessory recommendations shall appear in the response in this order: answer body → "Recommended Parts & Accessories" section → citations/references section.

FR7: Each recommendation entry shall include: accessory name (as a hyperlink to the product URL) and category label.

FR8: The `AgentState` TypedDict shall be extended with three new fields: `answer_text: str | None`, `citation_index: list[tuple] | None`, and `recommended_accessories: list[dict]`.

FR9: The `generate_response` node shall store the generated answer text and citation index in state fields instead of appending directly to `messages`.

FR10: The `troubleshooting_flow` node shall store the generated answer text and citation index in state fields instead of appending directly to `messages`.

FR11: A new `find_accessories` LangGraph node shall search the accessories collection using `state["answer_text"]` and store results in `state["recommended_accessories"]`.

FR12: A new `assemble_message` LangGraph node shall combine `answer_text`, `recommended_accessories`, and `citation_index` into the final assistant message and append it to `state["messages"]`.

FR13: The graph shall route: `generate_response → find_accessories → assemble_message → END` and `troubleshooting_flow → find_accessories → assemble_message → END`.

FR14: CLI commands `scrape-accessories` and `index-accessories` shall be available for pipeline execution.

FR15: The `cubcadet_accessories` Qdrant collection shall use the same dense (BAAI/bge-base-en-v1.5) and sparse (SPLADE) vector configuration as `cubcadet_manuals`.

FR16: A new `accessories_collection` config field shall be added to `Settings` with default value `"cubcadet_accessories"`.

### NonFunctional Requirements

NFR1: The accessory search call shall add no more than 500ms to total response latency under typical load (P90 target for the full pipeline remains <5s per PRD NFR-2).

NFR2: Accessory retrieval calls shall be logged (query text, top-k results, scores) consistent with existing observability patterns (PRD NFR-4).

NFR3: No user PII shall be used or stored as part of the accessory recommendation pipeline (PRD NFR-5).

NFR4: The `find_accessories` node shall gracefully return an empty list (no crash) if the accessories collection does not exist or the retriever fails, so the main answer is never blocked by accessory lookup failure.

NFR5: The `assemble_message` node shall omit the accessories section entirely when `recommended_accessories` is empty, and omit the references section when `citation_index` is empty.

### Additional Requirements

- Separate Qdrant collection (`cubcadet_accessories`) must be created before the agent integration stories (Epic A must precede Epic B).
- The `Accessory` SQLAlchemy model is independent of `Product`/`Manual` — no foreign key to the products table (accessories are catalog items, not per-product attachments).
- The `AccessoryRetriever` has no `model_filter` parameter — accessories are not model-specific.
- Text embedded per accessory: `f"{name}. {category}. {description}"` — the full concatenated string is also stored as the `text` payload field in Qdrant.
- The Qdrant point ID for accessories shall use the integer row ID from the `accessories` table (simple, avoids UUID generation overhead).
- Scraper must handle pagination on the listing page; product description requires visiting individual product pages.
- Scraper reuses the existing `httpx` session + `crawl_delay_seconds` pattern from `scraper.py`.
- The `AccessoryRetriever` module-level singleton follows the same pattern as `_retriever` in `nodes.py` (instantiated at module level to avoid repeated model loading).

### UX Design Requirements

UX-DR1: The recommendations section header shall be rendered as `**Recommended Parts & Accessories**` (bold markdown, consistent with the existing `**References**` header style).

UX-DR2: Each recommendation shall be a markdown list item: `- [Accessory Name](product_url) — Category`, providing a clickable link directly to the product page.

UX-DR3: A horizontal rule (`---`) shall separate each section: answer body / accessories / references — consistent with the existing citation separator already in the codebase.

UX-DR4: When `recommended_accessories` is empty, no section header or separator shall be rendered (clean output, no empty sections).

### FR Coverage Map

| FR | Epic | Story |
|----|------|-------|
| FR1 | 6 | 6.2 |
| FR2 | 6 | 6.1, 6.2 |
| FR3 | 6 | 6.3 |
| FR4 | 7 | 7.3 |
| FR5 | 7 | 7.3 |
| FR6 | 7 | 7.4 |
| FR7 | 7 | 7.4 |
| FR8 | 7 | 7.1 |
| FR9 | 7 | 7.1 |
| FR10 | 7 | 7.2 |
| FR11 | 7 | 7.3 |
| FR12 | 7 | 7.4 |
| FR13 | 7 | 7.4 |
| FR14 | 6 | 6.2, 6.3 |
| FR15 | 6 | 6.3 |
| FR16 | 6 | 6.1 |

## Epic List

- **Epic 6: Accessory Catalog Pipeline** — Scrape, store, embed, and retrieve accessories (no agent changes)
- **Epic 7: Accessory Recommendations in Chat** — Wire accessories into the LangGraph pipeline and response assembly

---

## Epic 6: Accessory Catalog Pipeline

**Epic Goal:** Build a fully operational data pipeline that scrapes all Cub Cadet riding mower accessories, stores them in the relational DB, embeds them into a dedicated Qdrant collection, and exposes a retriever and CLI commands — with zero changes to the existing agent or RAG pipeline.

### Story 6.1: Accessory DB Model and Config

As a developer setting up the accessory recommender data layer,
I want an `Accessory` SQLAlchemy model and a new `accessories_collection` config field,
So that subsequent scraper and indexer stories have a stable schema and configuration to write to.

**Acceptance Criteria:**

**Given** the `src/cubcadet/ingestion/models.py` file exists
**When** `Accessory` is added to the file
**Then** it defines columns: `id` (BigInteger PK autoincrement), `name` (String 255, not null), `sku` (String 100, nullable), `description` (Text, nullable), `product_url` (Text, not null), `url_hash` (String 64, unique, not null), `image_url` (Text, nullable), `category` (String 100, nullable), `scraped_at` (DateTime, nullable), `indexed` (Boolean, default False), `indexed_at` (DateTime, nullable), `created_at` (DateTime, server_default now)
**And** `Accessory` has a class method `make_url_hash(url: str) -> str` using the existing `_url_hash` helper
**And** `Accessory.__tablename__` is `"accessories"`

**Given** `src/cubcadet/config.py` exists
**When** the `Settings` class is updated
**Then** it contains `accessories_collection: str = "cubcadet_accessories"`

**Given** the database is initialized via `database.py`
**When** `Base.metadata.create_all(engine)` runs
**Then** the `accessories` table is created without error and all columns match the model definition

---

### Story 6.2: Accessory Scraper and CLI Command

As a developer running the data pipeline,
I want an `AccessoryScraper` that crawls the Cub Cadet accessories listing and individual product pages, persists accessories to the DB, and is accessible via a `scrape-accessories` CLI command,
So that the full accessories catalog is available in the database for indexing.

**Acceptance Criteria:**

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
**Then** it contains ≥10 rows (smoke-test floor; actual count depends on live site)

---

### Story 6.3: Accessory Indexer and CLI Command

As a developer building the accessory retrieval pipeline,
I want an `AccessoryIndexer` that creates the `cubcadet_accessories` Qdrant collection, embeds all scraped accessories, upserts them as points, and is accessible via an `index-accessories` CLI command,
So that the accessories are searchable via hybrid retrieval.

**Acceptance Criteria:**

**Given** `src/cubcadet/rag/accessory_indexer.py` is created
**When** `AccessoryIndexer.create_collection()` is called
**Then** a Qdrant collection named `settings.accessories_collection` is created with the same vector configuration as `cubcadet_manuals`: a `dense` named vector (768-dim, Cosine) and a `sparse` named vector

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

### Story 6.4: Accessory Retriever

As a developer integrating accessories into the agent,
I want an `AccessoryRetriever` that performs hybrid BM25 + dense search over `cubcadet_accessories` with RRF fusion,
So that the agent node can call it with a query string and get back ranked `AccessoryResult` objects.

**Acceptance Criteria:**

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
**And** does NOT re-raise — empty results are a valid degraded response, not a failure

**Given** a valid search is performed
**When** results are returned
**Then** each `AccessoryResult.product_url` is a non-empty string beginning with `https://`
**And** the `name` field maps to the Qdrant payload `"name"` key, `product_url` to `"product_url"`, `image_url` to `"image_url"`, `category` to `"category"`, `sku` to `"sku"` — exact key names must match Story 6.3's upserted payload

---

## Epic 7: Accessory Recommendations in Chat

**Epic Goal:** Integrate the `AccessoryRetriever` into the LangGraph pipeline by refactoring the response-generation nodes to use intermediate state fields, adding `find_accessories` and `assemble_message` nodes, and rewiring the graph — so every substantive assistant response automatically includes a recommendations section.

**Prerequisite:** Epic 6 Story 6.4 must be complete (AccessoryRetriever must exist and be testable).

### Story 7.1: AgentState Extensions and generate_response Refactor

As a developer integrating the accessory recommender into the agent pipeline,
I want to extend `AgentState` with intermediate state fields and refactor `generate_response` to write to those fields instead of `messages`,
So that downstream nodes (`find_accessories`, `assemble_message`) can consume the answer text and citation data.

**Acceptance Criteria:**

**Given** `src/cubcadet/agent/state.py`
**When** `AgentState` is updated
**Then** it contains three new typed fields:
  - `answer_text: str | None` — raw LLM answer text, no accessories or citations appended
  - `citation_index: list[tuple[str, int, str]] | None` — list of `(source_pdf: str, page_start: int, pdf_url: str)` tuples, one per unique cited source; `[]` (not `None`) when the answer has no citations
  - `recommended_accessories: list[dict]` — list of dicts with keys `name`, `sku`, `product_url`, `image_url`, `category`; `[]` when no accessories found
**And** all existing fields (`messages`, `model_name`, `query_type`, `retrieved_chunks`, `needs_clarification`) are unchanged with their original types

**Given** `src/cubcadet/agent/nodes.py` — `generate_response` function
**When** the node executes
**Then** it generates the answer string using the same LLM call, same citation-building logic, and same `_PDF_URL_MAP` lookup as before
**And** it returns `{"answer_text": <answer_string>, "citation_index": <list[tuple[str, int, str]]>}` — NOT a `messages` key
**And** it does NOT append to `state["messages"]`
**And** `on_chat_model_stream` events from the internal LangChain streaming call are still emitted by LangGraph (the LLM call is unchanged; streaming=True remains); the `app.py` SSE token-streaming consumer does NOT need to change for this story

**Given** the existing LangGraph graph with `retrieve_context → generate_response → END`
**When** `generate_response` completes (test state inspected directly, before graph rewiring in 7.4)
**Then** `state["answer_text"]` is a non-empty string
**And** `state["citation_index"]` is a `list[tuple[str, int, str]]` — empty list `[]` when no citations, never `None`
**And** `state["messages"]` is unchanged from before `generate_response` ran

---

### Story 7.2: troubleshooting_flow Refactor

As a developer extending the accessory recommender to cover the troubleshooting path,
I want to refactor `troubleshooting_flow` to write `answer_text` and `citation_index` to state instead of directly appending to `messages`,
So that the troubleshooting response also flows through `find_accessories → assemble_message`.

**Acceptance Criteria:**

**Given** `src/cubcadet/agent/nodes.py` — `troubleshooting_flow` function
**When** the node completes its resolve step
**Then** it returns `{"answer_text": <answer_string>, "citation_index": <list[tuple[str, int, str]]>}` — identical shape to the refactored `generate_response`
**And** it does NOT append to `state["messages"]`
**And** the interrupt-based probe/resolve logic — the `interrupt(question_text)` call, the two-phase retrieval (`probe_chunks` then `resolve_chunks`), and the `_PDF_URL_MAP` citation lookup — is completely unchanged; only the final `return` statement changes

**Given** a troubleshooting query triggers the interrupt
**When** `astream_events(version="v2")` is used to stream the graph
**Then** an `on_chain_stream` event with an `__interrupt__` key is still observable in the event stream (same as before the refactor)
**And** the interrupt value is the probe question string emitted by `interrupt(question_text)`
**And** NO `on_chain_stream` `__interrupt__` event is emitted for non-troubleshooting queries

**Given** a troubleshooting query is processed end-to-end (after graph is rewired in 7.4)
**When** the full graph run completes
**Then** `state["messages"][-1]["role"]` is `"assistant"`
**And** the content contains: troubleshooting answer body, then `**Recommended Parts & Accessories**` section, then `**References**` section — in that order

---

### Story 7.3: find_accessories Node

As a developer adding the accessory recommendation step to the pipeline,
I want a `find_accessories` LangGraph node that searches the accessories collection using the synthesized answer text and stores results in state,
So that `assemble_message` can include them in the final response.

**Acceptance Criteria:**

**Given** `src/cubcadet/agent/nodes.py`
**When** `find_accessories` is added as a new function
**Then** a module-level `_accessory_retriever = AccessoryRetriever()` singleton is instantiated at import time (same pattern as `_retriever`); if `AccessoryRetriever.__init__` raises, the singleton is set to `None` and `find_accessories` returns `{"recommended_accessories": []}` immediately without calling search

**Given** `state["answer_text"]` is a non-empty string
**When** `find_accessories(state)` is called
**Then** it calls `_accessory_retriever.search(query=state["answer_text"], top_k=3)`
**And** returns `{"recommended_accessories": [{"name": r.name, "sku": r.sku, "product_url": r.product_url, "image_url": r.image_url, "category": r.category} for r in results]}`

**Given** `state["answer_text"]` is `None` or `""` (empty string)
**When** `find_accessories(state)` is called
**Then** it falls back to `_last_user_query(state)` as the search query, where `_last_user_query` walks `state["messages"]` in reverse and returns `.get("content", "")` of the first entry where `entry.get("role") == "user"`
**And** still returns a valid `{"recommended_accessories": [...]}` (list may be empty)

**Given** `_accessory_retriever.search()` raises any exception at query time
**When** `find_accessories(state)` is called
**Then** it catches the exception, calls `log.warning("find_accessories_failed", error=str(e))` via the module-level structlog logger, and returns `{"recommended_accessories": []}`
**And** does NOT re-raise — `answer_text` must always reach `assemble_message`

---

### Story 7.4: assemble_message Node and Graph Rewiring

As a developer completing the accessory recommender integration,
I want an `assemble_message` node that composes the final assistant message from `answer_text`, `recommended_accessories`, and `citation_index`, and a rewired graph that routes both response paths through it,
So that every assistant response shows the answer, then accessories, then citations.

**Acceptance Criteria:**

**Given** `src/cubcadet/agent/nodes.py`
**When** `assemble_message` is added as a new function
**Then** it builds the final message string by concatenating in order:
  1. `state["answer_text"]`
  2. If `state["recommended_accessories"]` is non-empty: the literal string `"\n\n---\n**Recommended Parts & Accessories**\n"` followed by one line per accessory in the exact format `f"- [{r['name']}]({r['product_url']}) — {r['category']}\n"` (if `category` is `None`, render `f"- [{r['name']}]({r['product_url']})\n"` — no trailing ` — None`)
  3. If `state["citation_index"]` is non-empty: the literal string `"\n---\n**References**"` followed by citation lines in the same format already used by the pre-refactor `generate_response` (`f"\n[{i+1}] [{src}, p.{page}]({url}#page={page})"` when url is non-empty, else `f"\n[{i+1}] {src}, p.{page}"`)
**And** returns `{"messages": [{"role": "assistant", "content": <assembled_string>}]}`

**Given** `recommended_accessories` is `[]`
**When** `assemble_message` runs
**Then** the assembled string contains neither the text `"Recommended Parts & Accessories"` nor the separator `"---"` before the references block

**Given** `citation_index` is `[]` or `None`
**When** `assemble_message` runs
**Then** the assembled string contains neither the text `"References"` nor a trailing `"---"` separator

**Given** `src/cubcadet/agent/graph.py`
**When** it is updated
**Then** nodes `"find_accessories"` and `"assemble_message"` are registered in `_builder`
**And** `_builder.add_edge("generate_response", END)` is removed — the compiled graph must NOT contain a direct `generate_response → END` edge (verifiable via `compiled_graph.get_graph().edges`)
**And** `_builder.add_edge("troubleshooting_flow", END)` is removed — the compiled graph must NOT contain a direct `troubleshooting_flow → END` edge
**And** edges added: `generate_response → find_accessories`, `troubleshooting_flow → find_accessories`, `find_accessories → assemble_message`, `assemble_message → END`
**And** `handle_out_of_scope → END` and `ask_clarification → END` are unchanged

**Given** the SSE endpoint in `src/cubcadet/api/app.py`
**When** it is updated for this story
**Then** it continues to stream `on_chat_model_stream` tokens where `event["metadata"]["langgraph_node"] == "generate_response"` (UNCHANGED — LLM tokens still originate from that node)
**And** it adds handling for `on_chain_end` events where `event["metadata"]["langgraph_node"] == "assemble_message"`: extract the assembled content from the event output and emit it as `data: {"token": <accessories_and_citations_block>, "done": true}\n\n`
**And** the prior `on_chain_end` handler for `generate_response` that emitted the `done` signal is removed (that role now belongs to `assemble_message`)

**Given** the full rewired graph and a populated `cubcadet_accessories` collection
**When** `POST /chat` receives `{"messages": [{"role": "user", "content": "how do I change the engine oil on an XT2 LX46"}], "model_name": "XT2 LX46"}`
**Then** the SSE stream emits LLM answer tokens from `generate_response`, then a final `done: true` payload containing the accessories section and citations, then `data: [DONE]`
**And** the assembled `state["messages"][-1]["content"]` contains all three sections in order: answer body → `**Recommended Parts & Accessories**` with ≥1 link → `**References**` with ≥1 citation

**Given** `recommended_accessories` is `[]` (no results from the accessories search)
**When** `assemble_message` runs
**Then** the string `"Recommended Parts & Accessories"` does NOT appear anywhere in the assembled message — the section is omitted entirely, no empty header, no placeholder text

**Given** the feature is fully integrated end-to-end
**When** Sadra performs a manual walkthrough (maintenance query → streamed answer → accessories section → citations)
**Then** Sadra signs off that the output is acceptable for stakeholder demo — this manual check is the PoC definition of done for Epic 7
