# Story 2.5: RAG Evaluation Harness

Status: ready-for-dev

## Story

As a developer closing Phase 2,
I want a repeatable evaluation harness that scores the hybrid retriever against 20 hand-crafted queries,
so that I can prove Recall@5 ≥ 80% and formally close the Phase 2 exit criteria.

## Acceptance Criteria

1. `tests/rag/eval_queries.json` exists with exactly 20 queries, each having `id`, `query`, `category`, and `required_phrases` fields.
2. `tests/rag/eval_retrieval.py` runs end-to-end with `uv run python tests/rag/eval_retrieval.py` and exits 0 when Recall@5 ≥ 80%.
3. Output prints a per-query pass/fail table (id, status, query, matched/missing phrases) plus a summary line: `Recall@5: N/20 = X%`.
4. Script exits with code 1 and prints a clear failure message when Recall@5 < 80%.
5. Queries cover all 5 categories: maintenance (7), safety (3), specs (4), troubleshooting (4), model-specific/storage (2).
6. A query "passes" if every required phrase appears (case-insensitive substring match) anywhere in the combined text of the top-5 results.
7. No mock — harness runs against the live Qdrant index at `./qdrant_data`.

## Tasks / Subtasks

- [ ] Create `tests/rag/__init__.py` (AC: 2)
- [ ] Write `tests/rag/eval_queries.json` — 20 queries with phrases derived from real chunk text (AC: 1, 5)
  - [ ] 7 maintenance queries (oil change, air filter, spark plug, blade sharpening, drive belt, battery, fuel filter)
  - [ ] 3 safety queries (pre-service steps, PTO disengage, hot surfaces / burn warning)
  - [ ] 4 spec queries (oil type/capacity, blade bolt torque, tire pressure, deck belt routing)
  - [ ] 4 troubleshooting queries (won't start, uneven cut, excessive vibration, engine overheating)
  - [ ] 2 model-specific/storage queries (XT2 LX42 oil change, winter storage prep)
- [ ] Write `tests/rag/eval_retrieval.py` (AC: 2, 3, 4, 6, 7)
  - [ ] Instantiate `RAGRetriever`, run each query with `top_k=5`
  - [ ] Score: all required_phrases present in concatenated top-5 text → pass
  - [ ] Print rich per-query table + summary
  - [ ] Exit 0 if recall ≥ 0.80, exit 1 otherwise
- [ ] Run harness and confirm Recall@5 ≥ 80% against live index (AC: 2, 3)

## Dev Notes

### What already exists (do not break)

| File | Role |
|------|------|
| `src/cubcadet/rag/retriever.py` | `RAGRetriever.search(query, top_k, model_filter)` → `list[SearchResult]` |
| `src/cubcadet/config.py` | `settings.qdrant_path` = `"./qdrant_data"`, `settings.qdrant_collection` = `"cubcadet_manuals"` |
| `src/cubcadet/rag/indexer.py` | `DENSE_MODEL = "BAAI/bge-base-en-v1.5"`, `SPARSE_MODEL = "Qdrant/bm25"` |

`SearchResult` dataclass fields (from `retriever.py`):
```python
text: str
section: str
model_names: list[str]
page_start: int
score: float
source_pdf: str
```

### Live index facts (verified 2026-06-20)

- `points_count`: 1,612 chunks from 25 source PDFs
- Collection has both `dense` (768-dim cosine) and `sparse` (BM25 IDF) vectors
- RRF_K = 60; default `top_k = 6`; harness should use `top_k=5`

### Phrase derivation — confirmed chunk samples

Use these phrases (verified to appear in actual indexed chunks):

| Query intent | Required phrases to use |
|---|---|
| Engine oil change | `"oil change"`, `"oil filter"` |
| Air filter | `"air filter"` |
| Spark plug | `"spark plug"` |
| Blade sharpening | `"blade"`, `"sharpen"` or `"cutting edge"` |
| Pre-service safety | `"parking brake"`, `"remove key"` |
| PTO disengage | `"PTO"`, `"disengage"` |
| Hot surfaces | `"engine cool"` or `"burns"` |
| Winter storage | `"storage"` |
| Won't start | `"start"` |

> Derive remaining phrases by running `uv run python -c "from cubcadet.rag.retriever import RAGRetriever; r=RAGRetriever(); [print(x.text[:200]) for x in r.search('<query>', top_k=3)]"` before writing the JSON. Phrases must be substrings of real chunk text.

### eval_queries.json schema

```json
[
  {
    "id": "Q01",
    "category": "maintenance",
    "query": "how do I change the engine oil",
    "required_phrases": ["oil change", "oil filter"]
  }
]
```

### eval_retrieval.py structure

```python
import json, sys
from pathlib import Path
from cubcadet.rag.retriever import RAGRetriever

QUERIES_FILE = Path(__file__).parent / "eval_queries.json"
TOP_K = 5
PASS_THRESHOLD = 0.80

def run_eval():
    queries = json.loads(QUERIES_FILE.read_text())
    retriever = RAGRetriever()
    results = []

    for q in queries:
        hits = retriever.search(q["query"], top_k=TOP_K)
        combined = " ".join(h.text for h in hits).lower()
        missing = [p for p in q["required_phrases"] if p.lower() not in combined]
        passed = len(missing) == 0
        results.append({"id": q["id"], "passed": passed, "query": q["query"],
                         "missing": missing, "required": q["required_phrases"]})

    # print table + summary, exit 0 or 1
    ...

if __name__ == "__main__":
    run_eval()
```

Use `rich` for the table (already available via `structlog` transitive deps — check with `uv run python -c "import rich"`). Fall back to plain `print` if not available.

### Project Structure Notes

- New files go under `tests/rag/` — parallel to existing `tests/ingestion/` and `tests/preprocessing/`
- `eval_retrieval.py` is a runnable script, not a pytest file — no `test_` prefix, no fixtures
- `eval_queries.json` is the "oracle" / ground truth — keep it separate from code so phrases can be updated without touching the harness logic
- Working directory when running must be the project root (so `./qdrant_data` resolves correctly)

### References

- Retriever: [src/cubcadet/rag/retriever.py](src/cubcadet/rag/retriever.py)
- Config: [src/cubcadet/config.py](src/cubcadet/config.py)
- PRD Phase 2 exit criteria: `_bmad-output/planning-artifacts/prds/prd-cubcadet-2026-06-19/prd.md` → "Phase 2 — RAG Core"

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

### File List
