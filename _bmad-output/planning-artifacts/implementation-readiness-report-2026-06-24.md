---
stepsCompleted: [1, 2, 3, 4, 5, 6]
inputDocuments:
  - planning-artifacts/prds/prd-cubcadet-2026-06-19/prd.md
  - planning-artifacts/prds/prd-cubcadet-2026-06-19/addendum.md
  - planning-artifacts/architecture/accessory-recommender.md
  - planning-artifacts/epics.md
---

# Implementation Readiness Assessment Report

**Date:** 2026-06-24
**Project:** Cub Cadet AI Maintenance Assistant — Accessory Recommender Feature

## Document Inventory

### PRD Documents
- `prds/prd-cubcadet-2026-06-19/prd.md` — main PRD (whole document)
- `prds/prd-cubcadet-2026-06-19/addendum.md` — tech stack and implementation detail addendum
- `prds/prd-cubcadet-2026-06-19/.decision-log.md` — decision log (reference only)

### Architecture Documents
- `architecture/accessory-recommender.md` — architecture specification (whole document)

### Epics & Stories Documents
- `epics.md` — complete epic and story breakdown (whole document, steps 1–4 complete)

### UX Design Documents
- None found — UX requirements are embedded within `epics.md` (UX-DR1 through UX-DR4)

---

## PRD Analysis

### Source PRD Features Relevant to This Feature

The PRD covers the full project (Phases 1–5). Features extending into the Accessory Recommender:

- **F1.1–F1.2**: Data discovery and cataloguing → extended to accessories catalog
- **F3.3, F3.5**: Hybrid retrieval (BM25 + dense, RRF) → reused for accessories collection
- **F4.2–F4.4**: Chat assistant answers with citations → accessories section added before citations
- **F6.1**: Conversational chat UI with scrollable history → recommendations render inline

### Functional Requirements (Feature-Scoped, from epics.md)

FR1: Scrape and catalogue all accessories from the Cub Cadet accessories listing page (name, SKU, description, product URL, image URL, category).
FR2: Persist each accessory to an `accessories` relational table with scrape and index status tracking.
FR3: Embed accessory data (`{name}. {category}. {description}`) using the same dense + sparse models as the manuals pipeline; store in a separate `cubcadet_accessories` Qdrant collection (one point per accessory).
FR4: After generating an answer, perform hybrid search against `cubcadet_accessories` using the synthesized answer text as the search signal.
FR5: Return up to 3 accessory recommendations per response for all query types that produce an answer.
FR6: Recommendations appear in order: answer body → accessories section → citations.
FR7: Each recommendation entry: accessory name as hyperlink to product URL, plus category label.
FR8: Extend `AgentState` with `answer_text: str | None`, `citation_index: list[tuple[str,int,str]] | None`, `recommended_accessories: list[dict]`.
FR9: Refactor `generate_response` to write to state fields instead of appending directly to `messages`.
FR10: Refactor `troubleshooting_flow` to write to state fields instead of appending directly to `messages`.
FR11: New `find_accessories` LangGraph node searches accessories collection using `state["answer_text"]`.
FR12: New `assemble_message` LangGraph node composes final message from answer + accessories + citations.
FR13: Graph rewired: both `generate_response` and `troubleshooting_flow` route through `find_accessories → assemble_message → END`.
FR14: CLI commands `scrape-accessories` and `index-accessories` available for pipeline execution.
FR15: `cubcadet_accessories` Qdrant collection uses same dense (BAAI/bge-base-en-v1.5) and sparse (SPLADE) vector config as `cubcadet_manuals`.
FR16: New `accessories_collection: str = "cubcadet_accessories"` config field added to `Settings`.

**Total FRs: 16**

### Non-Functional Requirements

NFR1: Accessory search adds ≤500ms to total response latency (full pipeline P90 target remains <5s per PRD NFR-2).
NFR2: Accessory retrieval calls logged via structlog (query, results, scores) — consistent with PRD NFR-4 observability.
NFR3: No user PII used or stored in the accessory recommendation pipeline (PRD NFR-5).
NFR4: `find_accessories` failure must never block the main answer — graceful empty return on any exception.
NFR5: Empty sections omitted from assembled message — no empty headers or separators rendered.

**Total NFRs: 5**

### Additional Requirements / Constraints

- Static one-time scrape acceptable for PoC (no scheduled re-scrape)
- All accessories from all categories catalogued (no filtering by maintenance relevance)
- Relevance threshold is loose — always show top 3 regardless of score
- `"Recommended Parts & Accessories"` is the approved section label
- Zero-results case: section omitted entirely (no placeholder text)
- PoC definition of done: Sadra's manual sign-off after walkthrough
- Accessories are NOT model-specific — no `model_filter` on `AccessoryRetriever`
- Scraper tests must use httpx mock/fixture — no live requests in CI

### PRD Completeness Assessment

PRD is solid for the project scope. The Accessory Recommender feature extends PRD features F1, F3, and F4 without contradicting any non-goals. The one PRD non-goal ("Ecommerce or purchasing integration") is respected — the feature links to product pages but does not add cart/purchase functionality. PRD is complete and internally consistent for this feature.

---

## Epic Coverage Validation

### Coverage Matrix

| FR | Requirement Summary | Epic | Story | Status |
|----|---------------------|------|-------|--------|
| FR1 | Scrape all accessories (name, SKU, description, URL, image, category) | 6 | 6.2 | ✅ Covered |
| FR2 | Persist to `accessories` table with scrape/index tracking | 6 | 6.1, 6.2 | ✅ Covered |
| FR3 | Embed into `cubcadet_accessories` Qdrant collection | 6 | 6.3 | ✅ Covered |
| FR4 | Search accessories using synthesized answer text | 7 | 7.3 | ✅ Covered |
| FR5 | Return top 3 recommendations on all substantive responses | 7 | 7.3 | ✅ Covered |
| FR6 | Section order: answer → accessories → citations | 7 | 7.4 | ✅ Covered |
| FR7 | Each entry: name hyperlink + category label | 7 | 7.4 | ✅ Covered |
| FR8 | Extend `AgentState` with 3 new fields | 7 | 7.1 | ✅ Covered |
| FR9 | `generate_response` writes to state not `messages` | 7 | 7.1 | ✅ Covered |
| FR10 | `troubleshooting_flow` writes to state not `messages` | 7 | 7.2 | ✅ Covered |
| FR11 | `find_accessories` node | 7 | 7.3 | ✅ Covered |
| FR12 | `assemble_message` node | 7 | 7.4 | ✅ Covered |
| FR13 | Graph rewired: both paths → find_accessories → assemble_message → END | 7 | 7.4 | ✅ Covered |
| FR14 | CLI commands `scrape-accessories` + `index-accessories` | 6 | 6.2, 6.3 | ✅ Covered |
| FR15 | Same dense+sparse vector config as `cubcadet_manuals` | 6 | 6.3 | ✅ Covered |
| FR16 | `accessories_collection` config field | 6 | 6.1 | ✅ Covered |

### Missing Requirements

None. All 16 FRs have traceable story coverage.

### Coverage Statistics

- Total PRD/Architecture FRs: **16**
- FRs covered in epics: **16**
- Coverage: **100%**
- NFRs addressed in story ACs: **5/5**
- UX-DRs addressed in story ACs: **4/4**

---

## UX Alignment Assessment

### UX Document Status

No standalone UX document. This is expected and appropriate — the Accessory Recommender feature is a **chat message formatting enhancement**, not a new UI component or screen. UX requirements are captured inline within `epics.md` as UX-DR1 through UX-DR4.

### UX-DR Coverage

| UX-DR | Requirement | Story | Architecture Support |
|-------|-------------|-------|---------------------|
| UX-DR1 | Section header: `**Recommended Parts & Accessories**` (approved label) | 7.4 | `assemble_message` builds markdown string — ✅ supported |
| UX-DR2 | Each item: `- [Name](url) — Category` markdown list format | 7.4 | Format template in AC — ✅ supported |
| UX-DR3 | Horizontal rule `---` separating sections | 7.4 | Format template in AC — ✅ supported |
| UX-DR4 | Zero-results: section omitted entirely | 7.4 | Explicit AC: no header rendered when list empty — ✅ supported |

### Alignment Issues

None. All UX requirements are:
- Grounded in the existing Gradio chat UI which renders markdown natively
- Consistent with the existing `**References**` section styling already in the codebase
- Fully supported by the `assemble_message` node architecture

### Warnings

ℹ️ The Gradio UI renders the assembled message as markdown. If the UI is ever replaced with a structured JSON frontend, the accessories section would need to be extracted from the markdown string rather than embedded in it. This is noted in architecture open question OQ-A4 — acceptable for PoC scope.

---

## Epic Quality Review

### Epic Structure Validation

#### Epic 6: Accessory Catalog Pipeline

| Check | Result |
|-------|--------|
| User-centric title? | ✅ "Catalog Pipeline" names the operator capability |
| Delivers standalone value? | ✅ Yes — operators can run `scrape-accessories` and `index-accessories` and verify the catalog independently via Qdrant, with zero agent changes |
| Requires future epic? | ✅ No — Epic 6 is fully self-contained |
| Technical milestone only? | ⚠️ Borderline — no direct end-user value until Epic 7. Accepted: this is a PoC where the primary user of Epic 6 is the developer/operator running the pipeline |

#### Epic 7: Accessory Recommendations in Chat

| Check | Result |
|-------|--------|
| User-centric title? | ✅ "Recommendations in Chat" names the end-user outcome |
| Delivers standalone value? | ✅ Yes — once complete, every maintenance answer includes recommendations |
| Requires Epic 6? | ✅ Expected and documented dependency (Story 6.4 must precede Story 7.3) |
| Requires future epic? | ✅ No forward dependencies outside the set |

### Story Dependency Analysis

#### Epic 6 — Within-Epic Dependencies
- **6.1** → no dependencies ✅
- **6.2** → depends on 6.1 (`Accessory` model must exist) ✅ backward only
- **6.3** → depends on 6.2 (scraped rows in DB) ✅ backward only
- **6.4** → depends on 6.3 (indexed Qdrant collection) ✅ backward only

#### Epic 7 — Within-Epic Dependencies
- **7.1** → depends on existing `AgentState` and `generate_response` (already shipped in Story 3.1) ✅
- **7.2** → depends on 7.1 (same state contract) ✅ backward only
- **7.3** → depends on 7.1 (answer_text in state) + 6.4 (AccessoryRetriever) — cross-epic dependency is documented and justified ✅
- **7.4** → depends on 7.1, 7.2, 7.3 ✅ backward only

No forward dependencies found. ✅

### Database/Entity Creation Timing

- `Accessory` table created in Story 6.1 — the first story that needs it ✅
- `cubcadet_accessories` Qdrant collection created in Story 6.3 — the first story that needs it ✅
- No upfront schema creation of unused tables ✅

### Brownfield Integration Check

This is a brownfield addition to an existing project. Stories correctly:
- Reference existing files by exact path (`src/cubcadet/agent/nodes.py`, etc.)
- Specify "do not break" contracts for `_retriever` singleton pattern, existing `RRF_K`, `DENSE_MODEL`, `SPARSE_MODEL` constants ✅
- Story 7.1 explicitly states `on_chat_model_stream` consumer in `app.py` does NOT change ✅

### Acceptance Criteria Quality

| Story | BDD Format | Testable | Error Cases | Verdict |
|-------|-----------|----------|-------------|---------|
| 6.1 | ✅ | ✅ | ✅ (DB create_all error path) | PASS |
| 6.2 | ✅ | ✅ | ✅ (CI mock, upsert, re-scrape) | PASS |
| 6.3 | ✅ | ✅ | ✅ (idempotent create_collection) | PASS |
| 6.4 | ✅ | ✅ | ✅ (init failure, search exception, collection missing) | PASS |
| 7.1 | ✅ | ✅ | ✅ (empty citation_index = [], not None) | PASS |
| 7.2 | ✅ | ✅ | ✅ (interrupt regression, non-troubleshooting path) | PASS |
| 7.3 | ✅ | ✅ | ✅ (None singleton, empty answer_text, exception) | PASS |
| 7.4 | ✅ | ✅ | ✅ (empty accessories, empty citations, edge removal, SSE) | PASS |

### Quality Findings

#### 🔴 Critical Violations
None.

#### 🟠 Major Issues
None.

#### 🟡 Minor Concerns
- Story 6.2 requires live site access for the smoke-test floor ("≥10 rows") — CI cannot automate this assertion. Acceptable for PoC; documented in AC that CI tests use mocks.
- Epic 6 delivers primarily developer/operator value rather than end-user value. Accepted given this is infrastructure work with no viable alternative decomposition.

---

## Summary and Recommendations

### Overall Readiness Status

# ✅ READY FOR IMPLEMENTATION

### Critical Issues Requiring Immediate Action

None. No blockers found.

### Issue Summary

| Severity | Count | Description |
|----------|-------|-------------|
| 🔴 Critical | 0 | — |
| 🟠 Major | 0 | — |
| 🟡 Minor | 2 | Smoke-test floor requires live site; Epic 6 is operator-value not end-user-value |

### Recommended Next Steps

1. **Run `bmad-sprint-planning`** — produce the ordered sprint plan that maps stories to dev sessions. Stories 6.1, 6.2, 7.1, and 7.2 can all start in the first sprint; story sequencing within Epic 6 (6.3 after 6.2, 6.4 after 6.3) and the cross-epic gate (7.3 after 6.4) are the only ordering constraints.

2. **Run `bmad-create-story` for Story 6.1 first** — it is the shortest story, unblocks 6.2, and establishes the `Accessory` DB model and config field that everything else depends on.

3. **Scrape and inspect before indexing** — after Story 6.2 ships, manually inspect 5–10 scraped accessory descriptions to verify quality before running the indexer. Thin descriptions (1 sentence) will produce weak embeddings; if quality is poor, consider augmenting with spec table text per architecture open question OQ-A1.

4. **Validate SSE streaming after Story 7.4** — the `done: true` payload source shifts from `generate_response` to `assemble_message`. Run the SSE smoke test from Story 3.1 after 7.4 merges to confirm the stream still terminates correctly.

### Final Note

Assessment covered 16 FRs, 5 NFRs, 4 UX-DRs, 2 epics, 8 stories. Zero critical or major issues found. The 2 minor concerns are acknowledged trade-offs for PoC scope. The planning artifacts are internally consistent, fully traced, and ready for the implementation phase.

**Report saved:** `planning-artifacts/implementation-readiness-report-2026-06-24.md`
**Assessed by:** Winston (System Architect) + Amelia (Senior Engineer) + John (PM) — BMad Party Mode review, 2026-06-24
