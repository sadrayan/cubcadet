# Story 7.1: AgentState Extensions and generate_response Refactor

**Status:** review
**Epic:** 7 — Accessory Recommendations in Chat
**Story ID:** 7.1
**Created:** 2026-06-25
**Depends on:** Epic 6 complete (specifically Story 6.4 — `AccessoryRetriever` exists, though not wired yet)

---

## Story

As a developer integrating the accessory recommender into the agent pipeline,
I want to extend `AgentState` with intermediate state fields and refactor `generate_response` to write to those fields instead of `messages`,
So that downstream nodes (`find_accessories`, `assemble_message`) can consume the answer text and citation data.

---

## Acceptance Criteria

**Given** `src/cubcadet/agent/state.py`
**When** `AgentState` is updated
**Then** it contains three new typed fields:
- `answer_text: str | None` — raw LLM answer text, no accessories or citations appended
- `citation_index: list[tuple[str, int, str]] | None` — list of `(source_pdf: str, page_start: int, pdf_url: str)` tuples; `[]` (not `None`) when the answer has no citations
- `recommended_accessories: list[dict]` — list of dicts with keys `name`, `sku`, `product_url`, `image_url`, `category`; `[]` when no accessories found
**And** all existing fields (`messages`, `model_name`, `query_type`, `retrieved_chunks`, `needs_clarification`) are unchanged with their original types

**Given** `src/cubcadet/agent/nodes.py` — `generate_response` function
**When** the node executes
**Then** it generates the answer string using the same LLM call, same citation-building logic, and same `_PDF_URL_MAP` lookup as before
**And** it returns `{"answer_text": <answer_string>, "citation_index": <list[tuple[str, int, str]]>}` — NOT a `messages` key
**And** it does NOT append to `state["messages"]`
**And** `on_chat_model_stream` events from the internal LangChain streaming call are still emitted by LangGraph (the LLM call is unchanged; `streaming=True` remains); the `app.py` SSE token-streaming consumer does NOT need to change for this story

**Given** `generate_response` is called with a state containing retrieved chunks
**When** the node completes
**Then** `state["answer_text"]` (from return value) is a non-empty string
**And** `state["citation_index"]` is a `list[tuple[str, int, str]]` — empty list `[]` when no citations, never `None`
**And** `state["messages"]` is unchanged from before `generate_response` ran

---

## Tasks / Subtasks

- [x] Add three new fields to `AgentState` in `src/cubcadet/agent/state.py`
- [x] Refactor `generate_response` in `src/cubcadet/agent/nodes.py`: remove citation appending, change return value from `{"messages": [...]}` to `{"answer_text": ..., "citation_index": ...}`
- [x] Update `tests/agent/test_nodes.py`: update or add tests for the new `generate_response` return shape; ensure existing non-`generate_response` tests still pass

---

## Dev Notes

### The Core Change in One Sentence

`generate_response` stops being the message assembler and becomes a pure LLM caller — it writes its two outputs (`answer_text`, `citation_index`) into state fields so the new `assemble_message` node (Story 7.4) can combine them with accessory results into the final message.

---

### File 1: `src/cubcadet/agent/state.py` — ADD three fields

**Current `AgentState` (full file, 33 lines):**

```python
class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]
    model_name: str | None
    query_type: QueryType | None
    retrieved_chunks: list[dict]
    needs_clarification: bool
```

**After — add the three new fields at the bottom:**

```python
class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]
    model_name: str | None
    query_type: QueryType | None
    retrieved_chunks: list[dict]
    needs_clarification: bool
    # Accessory recommender intermediate state (Stories 7.1–7.4)
    answer_text: str | None
    citation_index: list[tuple[str, int, str]] | None
    recommended_accessories: list[dict]
```

**No new imports needed** — `str`, `list`, `tuple`, `dict` are all builtins already available.

**Why `citation_index` is `| None` in state but never `None` in practice:**
The state field is typed `| None` to allow the initial graph state to not include this key at all (LangGraph doesn't require all TypedDict keys to be present in the initial input dict). However, `generate_response` always returns `citation_index` as a `list` (possibly empty `[]`), and `assemble_message` (Story 7.4) uses `state.get("citation_index") or []` defensively. The field is never `None` after `generate_response` or `troubleshooting_flow` runs.

**`recommended_accessories` has no `| None`** because `find_accessories` (Story 7.3) always returns a list (possibly empty). `assemble_message` uses `state.get("recommended_accessories", [])` as its access pattern.

---

### File 2: `src/cubcadet/agent/nodes.py` — REFACTOR `generate_response`

**Current `generate_response` (lines 92–144):**

```python
def generate_response(state: AgentState) -> dict:
    # Build citation index  ← KEEP THIS EXACTLY
    seen: dict[tuple[str, int], int] = {}
    citation_index: list[tuple[str, int, str]] = []
    context_parts = []

    for chunk in state["retrieved_chunks"]:
        key = (chunk["source_pdf"], chunk["page_start"])
        if key not in seen:
            seen[key] = len(citation_index) + 1
            url = _PDF_URL_MAP.get(chunk["source_pdf"], "")
            citation_index.append((chunk["source_pdf"], chunk["page_start"], url))
        num = seen[key]
        context_parts.append(f"[{num}]\n{chunk['text']}")

    context = "\n\n---\n\n".join(context_parts)
    citation_guide = "\n".join(
        f"[{i + 1}] {src}, p.{page}"
        for i, (src, page, _) in enumerate(citation_index)
    )

    query = _last_user_query(state)
    llm = ChatAnthropic(...)          ← KEEP EXACTLY
    response = llm.invoke([...])      ← KEEP EXACTLY
    answer = response.content ...     ← KEEP EXACTLY

    # ↓↓↓ REMOVE THIS BLOCK ↓↓↓
    if citation_index:
        ref_lines = ["\n\n---\n**References**"]
        for i, (src, page, url) in enumerate(citation_index):
            if url:
                ref_lines.append(f"[{i + 1}] [{src}, p.{page}]({url}#page={page})")
            else:
                ref_lines.append(f"[{i + 1}] {src}, p.{page}")
        answer = answer + "\n".join(ref_lines)
    # ↑↑↑ REMOVE THIS BLOCK ↑↑↑

    # ↓↓↓ CHANGE THIS ↓↓↓
    # OLD: return {"messages": [{"role": "assistant", "content": answer}]}
    # NEW:
    return {"answer_text": answer, "citation_index": citation_index}
```

**What changes (minimal diff):**
1. Remove the citation-appending block (lines 135–142 in current file)
2. Change the `return` statement (line 144)

**What does NOT change:**
- Citation index building (lines 94–111) — identical
- `context` and `citation_guide` construction — identical
- `_last_user_query(state)` call — identical
- `ChatAnthropic(model=SYNTHESIS_MODEL, ..., streaming=True)` — identical
- `llm.invoke([...])` call — identical
- `answer = response.content ...` — identical

The LLM call uses `streaming=True` even though we call `llm.invoke()` (not `llm.stream()`). This is intentional and unchanged from the current implementation — LangGraph's `astream_events` intercepts the streaming internally to emit `on_chat_model_stream` events, which the SSE consumer uses for token-by-token streaming in the UI.

---

### SSE Streaming Behavior After This Story

After Story 7.1 and before Story 7.4, the system is in a **temporarily broken intermediate state** for production use. This is expected and by design — the stories must be completed in sequence within Epic 7.

| SSE event | Before 7.1 | After 7.1 | After 7.4 (final) |
|-----------|-----------|-----------|-------------------|
| `on_chat_model_stream` tokens | ✅ generate_response | ✅ generate_response (UNCHANGED) | ✅ generate_response |
| `on_chain_end` → `done: true` | ✅ generate_response | ❌ broken (no messages in output) | ✅ assemble_message |
| Full assembled message | ✅ in messages | ❌ not assembled yet | ✅ in messages |

The `app.py` SSE consumer currently looks for `messages` in the `on_chain_end` output of `generate_response` (line 77–83 in app.py). After this refactor, `generate_response`'s `on_chain_end` output will contain `{"answer_text": ..., "citation_index": ...}` — no `messages` key — so the `ref_block` and `done: true` signal won't emit. This is **acceptable during development** because Story 7.4 fixes it.

**Do NOT attempt to work around this by partially updating `app.py` in this story.** Scope is strictly `state.py` + `generate_response` only.

---

### app.py Input Dict — One Small Touch Needed

`app.py` initializes the graph state dict when starting a new conversation (line 54–60):

```python
input_ = {
    "messages": [m.model_dump() for m in request.messages],
    "model_name": request.model_name,
    "query_type": None,
    "retrieved_chunks": [],
    "needs_clarification": False,
}
```

After this story, `AgentState` has three new fields. LangGraph does not strictly require all TypedDict keys to be present in the initial dict — missing keys behave as absent/None in `state.get()` calls. However, to be explicit and safe, add the new fields to the initial dict:

```python
input_ = {
    "messages": [m.model_dump() for m in request.messages],
    "model_name": request.model_name,
    "query_type": None,
    "retrieved_chunks": [],
    "needs_clarification": False,
    "answer_text": None,
    "citation_index": None,
    "recommended_accessories": [],
}
```

This is a 3-line addition to the `else` branch in `app.py` — not a change to the SSE consumer. The AC's "does NOT need to change" refers to the `event_stream()` function body. Do include this initialization update.

---

### File 3: `tests/agent/test_nodes.py` — UPDATE for new return shape

The existing test file already has a `_make_state()` helper and uses `from cubcadet.agent.nodes import ...` with lazy imports inside test functions. The conftest patches `RAGRetriever` at the class level.

**Add to `_make_state()` helper** — the new fields should have defaults so existing tests don't break:

```python
def _make_state(**overrides) -> AgentState:
    base: AgentState = {
        "messages": [{"role": "user", "content": "how do I change the oil"}],
        "model_name": "XT2 LX46",
        "query_type": None,
        "retrieved_chunks": [],
        "needs_clarification": False,
        "answer_text": None,           # ← new
        "citation_index": None,        # ← new
        "recommended_accessories": [], # ← new
    }
    base.update(overrides)
    return base
```

**New tests to add for `generate_response`:**

```python
def test_generate_response_returns_answer_text_not_messages():
    """generate_response returns answer_text + citation_index, never messages."""
    mock_response = MagicMock()
    mock_response.content = "Change the oil every 50 hours."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(
            retrieved_chunks=[{
                "text": "Oil change interval is 50 hours.",
                "section": "Maintenance",
                "source_pdf": "xt2_manual",
                "page_start": 42,
                "model_names": ["XT2 LX46"],
            }]
        )
        result = generate_response(state)

    assert "answer_text" in result
    assert "citation_index" in result
    assert "messages" not in result
    assert isinstance(result["answer_text"], str)
    assert len(result["answer_text"]) > 0


def test_generate_response_citation_index_is_list_never_none():
    """citation_index is always a list — [] when no chunks, never None."""
    mock_response = MagicMock()
    mock_response.content = "No specific info found."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        result = generate_response(_make_state(retrieved_chunks=[]))

    assert result["citation_index"] == []
    assert result["citation_index"] is not None


def test_generate_response_does_not_modify_messages():
    """Messages list is untouched — generate_response no longer appends to it."""
    mock_response = MagicMock()
    mock_response.content = "Oil change answer."

    original_messages = [{"role": "user", "content": "how do I change the oil"}]

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(messages=list(original_messages))
        result = generate_response(state)

    # The return dict must not contain a messages key
    assert "messages" not in result
    # The state's messages list must be unchanged
    assert state["messages"] == original_messages


def test_generate_response_answer_text_has_no_citations_appended():
    """answer_text is the raw LLM output — citations are NOT appended to it."""
    mock_response = MagicMock()
    mock_response.content = "Use SAE 10W-30 oil."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(
            retrieved_chunks=[{
                "text": "Oil spec: SAE 10W-30",
                "section": "Specs",
                "source_pdf": "xt2_manual",
                "page_start": 10,
                "model_names": ["XT2 LX46"],
            }]
        )
        result = generate_response(state)

    # Raw LLM content — no References block appended
    assert result["answer_text"] == "Use SAE 10W-30 oil."
    assert "References" not in result["answer_text"]
    assert "---" not in result["answer_text"]
```

**Existing tests to verify still pass:** `test_handle_out_of_scope_returns_static_message`, `test_handle_out_of_scope_no_llm_call`, `test_ask_clarification_returns_static_message` — these don't touch `generate_response`, so they're unaffected. Run the full test suite to confirm no regressions.

---

### What NOT to Do

- Do NOT change `troubleshooting_flow` in this story — that refactor is Story 7.2
- Do NOT add `find_accessories` or `assemble_message` nodes — those are Stories 7.3 and 7.4
- Do NOT rewire the graph — `generate_response → END` stays until Story 7.4
- Do NOT update `app.py`'s `event_stream()` function — the SSE consumer change is Story 7.4
- Do NOT append citations to `answer_text` — the citation block (`\n\n---\n**References**`) moves entirely to `assemble_message` (Story 7.4)
- Do NOT type `citation_index` return value as `None` — always return a `list`, using `[]` when no citations
- Do NOT remove `streaming=True` from the `ChatAnthropic` call — it is required for `on_chat_model_stream` SSE events even with `llm.invoke()`

---

### Citation Index Tuple Format (Contract for Story 7.4)

The `citation_index` built in `generate_response` has this exact structure:

```python
list[tuple[str, int, str]]
# Each tuple: (source_pdf: str, page_start: int, pdf_url: str)
# pdf_url is "" (empty string) when not found in _PDF_URL_MAP
```

Story 7.4's `assemble_message` renders these as:
```python
# When url is non-empty:
f"[{i+1}] [{src}, p.{page}]({url}#page={page})"
# When url is empty:
f"[{i+1}] {src}, p.{page}"
```

This rendering logic currently lives in `generate_response` (lines 136–142) and will be **moved** to `assemble_message` in Story 7.4. Do NOT duplicate it in 7.1 — just delete it from `generate_response` and leave `assemble_message` to handle it.

---

### Definition of Done

- [ ] `AgentState` in `state.py` has three new fields: `answer_text`, `citation_index`, `recommended_accessories`
- [ ] `generate_response` returns `{"answer_text": str, "citation_index": list[tuple[str,int,str]]}` — no `messages` key
- [ ] `generate_response` does NOT append citation block to the answer string
- [ ] `citation_index` is always a `list` in the return value (`[]` when no chunks, never `None`)
- [ ] `streaming=True` remains in the `ChatAnthropic` instantiation
- [ ] `app.py` input dict updated to initialize new fields (`answer_text: None`, `citation_index: None`, `recommended_accessories: []`)
- [ ] All 4 new `generate_response` tests pass
- [ ] All pre-existing tests in `test_nodes.py` continue to pass

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Added `answer_text`, `citation_index`, `recommended_accessories` to `AgentState`. Refactored `generate_response` to return `{"answer_text", "citation_index"}` — citation-appending block removed. Updated `app.py` initial state dict. 4 new tests + updated existing test. All pass.

### File List

- `src/cubcadet/agent/state.py` (modified — 3 new fields added to `AgentState`)
- `src/cubcadet/agent/nodes.py` (modified — `generate_response` refactored)
- `src/cubcadet/api/app.py` (modified — new fields added to initial input dict)
- `tests/agent/test_nodes.py` (modified — `_make_state` updated + 4 new tests)
