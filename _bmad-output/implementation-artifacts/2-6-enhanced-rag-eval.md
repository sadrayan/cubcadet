# Story 2.6: Enhanced RAG Evaluation

Status: ready-for-dev

## Story

As a developer closing Phase 2,
I want to extend the evaluation harness with MRR@5 retrieval scoring and an LLM-as-judge faithfulness script,
so that I have evidence the system finds the right chunks early in the ranking AND generates grounded answers — not just that required phrases appear somewhere in top-5.

## Acceptance Criteria

1. `tests/rag/eval_retrieval.py` reports **MRR@5** alongside the existing Recall@5 — printed on its own summary line: `MRR@5: X.XX`.
2. MRR@5 passes when ≥ 0.60 (i.e., the relevant chunk appears within the top 2 on average); script exits 1 if either Recall@5 < 0.80 OR MRR@5 < 0.60.
3. New script `tests/rag/eval_faithfulness.py` exists and runs end-to-end with `uv run python tests/rag/eval_faithfulness.py`.
4. Faithfulness script: for each query in `eval_queries.json`, retrieves top-5 chunks via `RAGRetriever`, calls Claude to generate an answer, then calls Claude again as a judge to score faithfulness (0–2 integer).
5. Faithfulness output: per-query table (id, score, query, verdict) + summary line `Faithfulness: mean=X.XX (N/20 scored ≥ 1)`.
6. Script exits 1 if mean faithfulness score < 1.5 (out of 2.0).
7. Faithfulness script requires only `CUBCADET_ANTHROPIC_API_KEY` — no other external dependencies beyond what already exists in the project.
8. Both scripts use `rich` for table output when available, plain `print` fallback (same pattern as existing `eval_retrieval.py`).

## Tasks / Subtasks

- [ ] **MRR@5 in eval_retrieval.py** (AC: 1, 2)
  - [ ] For each query, find the rank (1-indexed) of the first chunk where any `required_phrase` appears (case-insensitive substring); if none found → rank = ∞ → contribution = 0
  - [ ] `mrr = mean(1/rank for each query)`
  - [ ] Add MRR@5 summary line to output
  - [ ] Update exit condition: exit 1 if `recall < 0.80 OR mrr < 0.60`
- [ ] **Create `tests/rag/eval_faithfulness.py`** (AC: 3–7)
  - [ ] Instantiate `RAGRetriever`, iterate `eval_queries.json`
  - [ ] For each query: retrieve top-5 chunks, format context string (same `[N]\n{text}` pattern as `generate_response` in `nodes.py`)
  - [ ] Call Claude (generation step) with `SYNTHESIS_SYSTEM` prompt from `cubcadet.agent.prompts`
  - [ ] Call Claude (judge step) with faithfulness judge prompt (see Dev Notes), parse integer score 0/1/2
  - [ ] Collect per-query `{id, query, score, verdict}` records
  - [ ] Print rich table + summary, exit 0 or 1 per AC 6

## Dev Notes

### What already exists — do not break

| File | Role |
|------|------|
| `tests/rag/eval_retrieval.py` | Phrase-match Recall@5; **modify in place** to add MRR |
| `tests/rag/eval_queries.json` | 20 ground-truth queries — read-only for this story |
| `src/cubcadet/rag/retriever.py` | `RAGRetriever.search(query, top_k, model_filter)` → `list[SearchResult]`; `SearchResult.text` is the chunk text |
| `src/cubcadet/agent/prompts.py` | `SYNTHESIS_SYSTEM` — reuse this prompt in the faithfulness generation step |
| `src/cubcadet/config.py` | `settings.anthropic_api_key` — use for Claude calls |

### MRR@5 implementation

```python
def _mrr(eval_results: list[dict]) -> float:
    total = 0.0
    for r in eval_results:
        # r["rank"] set during scoring: 1-indexed position of first hit, or None
        rank = r.get("rank")
        if rank:
            total += 1.0 / rank
    return total / len(eval_results) if eval_results else 0.0
```

During scoring, capture rank:

```python
rank = None
for i, hit in enumerate(hits, start=1):
    if any(p.lower() in hit.text.lower() for p in q["required_phrases"]):
        rank = i
        break
```

Store `rank` on each result dict alongside `passed` and `missing`.

### Faithfulness judge prompt

Use this exact prompt as the judge system message — it is calibrated to return a single integer with no prose:

```
You are a strict faithfulness auditor for a RAG assistant about lawn mower maintenance.

Given a user query, the retrieved documentation context, and the generated answer:
- Score 2 if every factual claim in the answer is directly supported by the context.
- Score 1 if the answer is mostly grounded but contains one minor unsupported claim.
- Score 0 if the answer contains fabricated specifications, part numbers, or procedures not present in the context.

Respond with ONLY the integer 0, 1, or 2. No explanation.
```

User message structure for the judge:

```
Query: {query}

Context:
{context}  (same [N]\ntext format used in generate_response)

Answer:
{generated_answer}
```

Parse judge response: `int(response.content.strip())` — if parsing fails, default to 0 and log a warning.

### Claude API usage in eval_faithfulness.py

```python
from langchain_anthropic import ChatAnthropic
from cubcadet.config import settings

GENERATION_MODEL = "claude-haiku-4-5-20251001"   # cheap; generation quality not the target
JUDGE_MODEL      = "claude-sonnet-4-6"            # stronger judge = more reliable scores

def _generate(retriever, query: str) -> tuple[str, str]:
    """Returns (context_str, answer_str)."""
    hits = retriever.search(query, top_k=5)
    context_parts = [f"[{i+1}]\n{h.text}" for i, h in enumerate(hits)]
    context = "\n\n---\n\n".join(context_parts)
    llm = ChatAnthropic(model=GENERATION_MODEL, api_key=settings.anthropic_api_key, max_tokens=512)
    resp = llm.invoke([
        {"role": "system", "content": SYNTHESIS_SYSTEM},
        {"role": "user", "content": f"Documentation:\n{context}\n\nQuestion: {query}"},
    ])
    return context, resp.content

def _judge(query: str, context: str, answer: str) -> int:
    llm = ChatAnthropic(model=JUDGE_MODEL, api_key=settings.anthropic_api_key, max_tokens=8)
    resp = llm.invoke([
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": f"Query: {query}\n\nContext:\n{context}\n\nAnswer:\n{answer}"},
    ])
    try:
        return int(resp.content.strip())
    except (ValueError, TypeError):
        return 0
```

`JUDGE_SYSTEM` = the judge prompt in the section above.

### Cost estimate

40 API calls total (2 per query × 20 queries): ~$0.05–0.15 at current Haiku/Sonnet pricing. Acceptable for a CI eval gate.

### Output target

```
ID    Score  Query                                              Verdict
Q01   2      how do I change the engine oil                    grounded
Q02   1      what spark plug fits my XT2 LX46                 minor gap
Q03   0      what is the tire pressure for the rear wheels     fabricated
...
Faithfulness: mean=1.72 (18/20 scored ≥ 1)
```

### Project Structure Notes

- `eval_faithfulness.py` goes under `tests/rag/` alongside `eval_retrieval.py` — same runnable-script, not pytest convention
- No new files under `src/` — this is eval tooling only
- Working directory when running must be project root (Qdrant path resolves to `./qdrant_data`)
- Do not add `eval_faithfulness.py` to any pytest collection — no `test_` prefix, no fixtures

### References

- Existing eval: [`tests/rag/eval_retrieval.py`](tests/rag/eval_retrieval.py)
- Ground truth queries: [`tests/rag/eval_queries.json`](tests/rag/eval_queries.json)
- Retriever: [`src/cubcadet/rag/retriever.py`](src/cubcadet/rag/retriever.py)
- Prompts (reuse SYNTHESIS_SYSTEM): [`src/cubcadet/agent/prompts.py`](src/cubcadet/agent/prompts.py)
- Answer generation pattern: [`src/cubcadet/agent/nodes.py:generate_response`](src/cubcadet/agent/nodes.py) lines 89–141
- Config: [`src/cubcadet/config.py`](src/cubcadet/config.py)

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

### File List
