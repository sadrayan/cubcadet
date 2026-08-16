# Story 7.3: find_accessories Node

**Status:** review
**Epic:** 7 — Accessory Recommendations in Chat
**Story ID:** 7.3
**Created:** 2026-06-25
**Depends on:** Story 7.1 (`answer_text` in AgentState), Story 6.4 (`AccessoryRetriever` exists at `src/cubcadet/rag/accessory_retriever.py`)

---

## Story

As a developer adding the accessory recommendation step to the pipeline,
I want a `find_accessories` LangGraph node that searches the accessories collection using the synthesized answer text and stores results in state,
So that `assemble_message` can include them in the final response.

---

## Acceptance Criteria

**Given** `src/cubcadet/agent/nodes.py`
**When** `find_accessories` is added as a new function
**Then** a module-level `_accessory_retriever = AccessoryRetriever()` singleton is instantiated at import time (same pattern as `_retriever`); if `AccessoryRetriever.__init__` raises, the singleton is set to `None` and `find_accessories` returns `{"recommended_accessories": []}` immediately without calling search

**Given** `state["answer_text"]` is a non-empty string
**When** `find_accessories(state)` is called
**Then** it calls `_accessory_retriever.search(query=state["answer_text"], top_k=3)`
**And** returns `{"recommended_accessories": [{"name": r.name, "sku": r.sku, "product_url": r.product_url, "image_url": r.image_url, "category": r.category} for r in results]}`

**Given** `state["answer_text"]` is `None` or `""` (empty string)
**When** `find_accessories(state)` is called
**Then** it falls back to `_last_user_query(state)` as the search query
**And** still returns a valid `{"recommended_accessories": [...]}` (list may be empty)

**Given** `_accessory_retriever.search()` raises any exception at query time
**When** `find_accessories(state)` is called
**Then** it catches the exception, calls `log.warning("find_accessories_failed", error=str(e))` via the module-level structlog logger, and returns `{"recommended_accessories": []}`
**And** does NOT re-raise

---

## Tasks / Subtasks

- [x] Add `_accessory_retriever` module-level singleton to `src/cubcadet/agent/nodes.py` (with init-failure guard)
- [x] Add `find_accessories` function to `src/cubcadet/agent/nodes.py`
- [x] Add `AccessoryRetriever` and `AccessoryResult` imports to `nodes.py`
- [x] Write tests in `tests/agent/test_nodes.py` covering: happy path, None answer_text fallback, exception handling, None singleton guard

---

## Dev Notes

### Module-Level Singleton Pattern

`nodes.py` already uses this pattern for `_retriever`:

```python
# Current line 24 in nodes.py:
_retriever = RAGRetriever()
```

Add `_accessory_retriever` immediately after, with an init-failure guard that `_retriever` does NOT have (because `AccessoryRetriever` may fail at Docker Compose startup, whereas `RAGRetriever` is assumed to always succeed):

```python
# After existing _retriever line:
try:
    _accessory_retriever = AccessoryRetriever()
except Exception as _e:
    import structlog as _structlog
    _structlog.get_logger().warning("accessory_retriever_init_failed", error=str(_e))
    _accessory_retriever = None
```

**Why the guard here AND in `AccessoryRetriever.__init__`?**
Story 6.4 made `AccessoryRetriever.__init__` catch its own exceptions internally and set `_available = False`. That means `AccessoryRetriever()` should never raise. The try/except here is a belt-and-suspenders guard in case Story 6.4 is not yet complete or behaves unexpectedly. If `AccessoryRetriever.__init__` never raises (as designed), this guard is a no-op.

**Simpler alternative** if Story 6.4 is confirmed complete first:
```python
_accessory_retriever = AccessoryRetriever()  # never raises per Story 6.4
```
Either form is acceptable. The try/except form is safer during development when stories may be incomplete.

---

### New Import in `nodes.py`

Add to the existing imports block at the top of `nodes.py`:

```python
from cubcadet.rag.accessory_retriever import AccessoryRetriever
```

`AccessoryResult` does NOT need to be imported in `nodes.py` — `find_accessories` accesses fields via attribute access on the returned objects (`.name`, `.sku`, etc.), which works without the type being imported. However, importing it for type-checking clarity is acceptable.

---

### `find_accessories` Function

```python
def find_accessories(state: AgentState) -> dict:
    if _accessory_retriever is None:
        return {"recommended_accessories": []}

    query = state.get("answer_text") or _last_user_query(state)
    if not query:
        return {"recommended_accessories": []}

    try:
        results = _accessory_retriever.search(query=query, top_k=3)
        return {
            "recommended_accessories": [
                {
                    "name": r.name,
                    "sku": r.sku,
                    "product_url": r.product_url,
                    "image_url": r.image_url,
                    "category": r.category,
                }
                for r in results
            ]
        }
    except Exception as e:
        log.warning("find_accessories_failed", error=str(e))
        return {"recommended_accessories": []}
```

**Note:** `log` already exists at module level in `nodes.py`? Check — actually `nodes.py` does NOT currently have a `log = structlog.get_logger()` line. Looking at the current file: it imports `structlog` indirectly via other modules but does not define a module-level `log`. You need to add:

```python
import structlog
log = structlog.get_logger()
```

Add this near the top of `nodes.py`, after the existing imports. Check the current import block to confirm structlog isn't already imported — if it is, just add `log = structlog.get_logger()`.

---

### `_last_user_query` Already Exists

`_last_user_query` is already defined in `nodes.py` at line 48:

```python
def _last_user_query(state: AgentState) -> str:
    for msg in reversed(state["messages"]):
        if msg.get("role") == "user":
            return msg.get("content", "")
    return ""
```

`find_accessories` calls it directly — no changes needed to this function.

---

### Fallback Logic Explanation

```python
query = state.get("answer_text") or _last_user_query(state)
```

`state.get("answer_text")` returns `None` if the key is absent (initial state) or `None` if explicitly set to `None`. The `or` short-circuits to `_last_user_query(state)` in both cases and also when `answer_text` is `""` (falsy empty string).

This fallback exists for an edge case that shouldn't happen in normal flow (after 7.1 and 7.2, `answer_text` is always set before `find_accessories` runs), but provides safety during the development window before graph rewiring (Story 7.4) is complete.

---

### Dict Payload — Keys Must Match Story 7.4's Format Template

Story 7.4's `assemble_message` will access each recommendation dict with these exact keys:
```python
r['name'], r['product_url'], r['category']
```

And optionally `r['sku']`, `r['image_url']`. The dict keys in `find_accessories`'s return value must exactly match:

```python
{"name": r.name, "sku": r.sku, "product_url": r.product_url, "image_url": r.image_url, "category": r.category}
```

No extra keys, no missing keys. This is the contract between Story 7.3 and Story 7.4.

---

### conftest.py Update — Patch `AccessoryRetriever` at Import Time

The existing `tests/agent/conftest.py` patches `RAGRetriever` before any test imports `nodes.py`:

```python
# Current conftest.py:
_retriever_patch = patch(
    "cubcadet.rag.retriever.RAGRetriever",
    return_value=MagicMock(),
)
_retriever_patch.start()
```

After this story, `nodes.py` also instantiates `AccessoryRetriever()` at module level. Add a second patch to `conftest.py` so tests don't trigger a real Qdrant connection:

```python
# Add to tests/agent/conftest.py:
_accessory_retriever_patch = patch(
    "cubcadet.rag.accessory_retriever.AccessoryRetriever",
    return_value=MagicMock(),
)
_accessory_retriever_patch.start()
```

**This is the most important thing in this story.** If `conftest.py` is not updated, every test in `tests/agent/` will fail with a Qdrant connection error at import time, because `nodes.py`'s module-level `_accessory_retriever = AccessoryRetriever()` runs when the module is first imported.

---

### Tests for `find_accessories`

Add to `tests/agent/test_nodes.py`:

```python
# ── find_accessories ────────────────────────────────────────────────────────

def test_find_accessories_uses_answer_text_as_query():
    """find_accessories uses state['answer_text'] as the search query."""
    mock_retriever = MagicMock()
    mock_retriever.search.return_value = []

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(answer_text="change the engine oil and oil filter every 50 hours")
        find_accessories(state)

    mock_retriever.search.assert_called_once_with(
        query="change the engine oil and oil filter every 50 hours", top_k=3
    )


def test_find_accessories_returns_formatted_dicts():
    """Results are serialized to dicts with the correct keys."""
    from unittest.mock import MagicMock
    mock_result = MagicMock()
    mock_result.name = "Oil Filter"
    mock_result.sku = "490-200-M114"
    mock_result.product_url = "https://www.cubcadet.ca/en/oil-filter.html"
    mock_result.image_url = None
    mock_result.category = "Filters"

    mock_retriever = MagicMock()
    mock_retriever.search.return_value = [mock_result]

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(answer_text="oil change procedure")
        result = find_accessories(state)

    assert result == {
        "recommended_accessories": [{
            "name": "Oil Filter",
            "sku": "490-200-M114",
            "product_url": "https://www.cubcadet.ca/en/oil-filter.html",
            "image_url": None,
            "category": "Filters",
        }]
    }


def test_find_accessories_falls_back_to_last_user_query_when_answer_text_none():
    """Falls back to last user message when answer_text is None."""
    mock_retriever = MagicMock()
    mock_retriever.search.return_value = []

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(
            answer_text=None,
            messages=[{"role": "user", "content": "how do I change the blade"}],
        )
        find_accessories(state)

    mock_retriever.search.assert_called_once_with(
        query="how do I change the blade", top_k=3
    )


def test_find_accessories_returns_empty_when_singleton_is_none():
    """Returns empty list immediately when _accessory_retriever is None (init failed)."""
    with patch("cubcadet.agent.nodes._accessory_retriever", None):
        from cubcadet.agent.nodes import find_accessories
        result = find_accessories(_make_state(answer_text="oil change"))

    assert result == {"recommended_accessories": []}


def test_find_accessories_returns_empty_on_search_exception():
    """Catches search exceptions, logs warning, returns empty list."""
    mock_retriever = MagicMock()
    mock_retriever.search.side_effect = RuntimeError("Qdrant unavailable")

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        result = find_accessories(_make_state(answer_text="oil change"))

    assert result == {"recommended_accessories": []}
```

---

### What NOT to Do

- Do NOT add `find_accessories` to `graph.py` in this story — graph rewiring is Story 7.4
- Do NOT change `_retriever` or any existing node functions
- Do NOT import `AccessoryResult` as required (it's optional — attribute access on results is sufficient)
- Do NOT call `_last_user_query` when `answer_text` is a non-empty string — only use it as fallback
- Do NOT let `find_accessories` raise — all paths must return `{"recommended_accessories": [...]}`
- Do NOT forget to update `tests/agent/conftest.py` — this is the single most impactful change for test stability

---

### Definition of Done

- [ ] `import structlog` + `log = structlog.get_logger()` added to `nodes.py` (if not already present)
- [ ] `from cubcadet.rag.accessory_retriever import AccessoryRetriever` added to `nodes.py` imports
- [ ] `_accessory_retriever` module-level singleton added (with init-failure guard)
- [ ] `find_accessories(state)` function added, matching the exact dict return shape
- [ ] `tests/agent/conftest.py` updated to patch `AccessoryRetriever` at import time
- [ ] All 5 new `find_accessories` tests pass
- [ ] All pre-existing tests in `tests/agent/` continue to pass

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Added `structlog`/`log`, `AccessoryRetriever` import, `_accessory_retriever` singleton (try/except guard), and `find_accessories` to `nodes.py`. Updated `conftest.py` to patch at `cubcadet.agent.nodes.AccessoryRetriever` (not source module) to avoid breaking `tests/rag/` tests. All 5 new tests pass.

### File List

- `src/cubcadet/agent/nodes.py` (modified — import, `log`, `_accessory_retriever` singleton, `find_accessories` function)
- `tests/agent/conftest.py` (modified — `AccessoryRetriever` patch added)
- `tests/agent/test_nodes.py` (modified — 5 new `find_accessories` tests)
