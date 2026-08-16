# Story 7.4: assemble_message Node and Graph Rewiring

**Status:** review
**Epic:** 7 — Accessory Recommendations in Chat
**Story ID:** 7.4
**Created:** 2026-06-25
**Depends on:** Stories 7.1, 7.2, 7.3 (all three prior Epic 7 stories must be complete)

---

## Story

As a developer completing the accessory recommender integration,
I want an `assemble_message` node that composes the final assistant message from `answer_text`, `recommended_accessories`, and `citation_index`, and a rewired graph that routes both response paths through it,
So that every assistant response shows the answer, then accessories, then citations.

---

## Acceptance Criteria

**Given** `src/cubcadet/agent/nodes.py`
**When** `assemble_message` is added as a new function
**Then** it builds the final message string by concatenating in order:
  1. `state["answer_text"]`
  2. If `state["recommended_accessories"]` is non-empty: the literal string `"\n\n---\n**Recommended Parts & Accessories**\n"` followed by one line per accessory in the exact format `f"- [{r['name']}]({r['product_url']}) — {r['category']}\n"` (if `category` is `None`, render `f"- [{r['name']}]({r['product_url']})\n"` — no trailing ` — None`)
  3. If `state["citation_index"]` is non-empty: the literal string `"\n---\n**References**"` followed by citation lines in the format `f"\n[{i+1}] [{src}, p.{page}]({url}#page={page})"` when url is non-empty, else `f"\n[{i+1}] {src}, p.{page}"`
**And** returns `{"messages": [{"role": "assistant", "content": <assembled_string>}]}`

**Given** `recommended_accessories` is `[]`
**When** `assemble_message` runs
**Then** the assembled string contains neither `"Recommended Parts & Accessories"` nor a `"---"` separator before references

**Given** `citation_index` is `[]` or `None`
**When** `assemble_message` runs
**Then** the assembled string contains neither `"References"` nor a trailing `"---"` separator

**Given** `src/cubcadet/agent/graph.py`
**When** it is updated
**Then** nodes `"find_accessories"` and `"assemble_message"` are registered
**And** `generate_response → END` edge is removed — verified via `compiled_graph.get_graph().edges`
**And** `troubleshooting_flow → END` edge is removed — verified via `compiled_graph.get_graph().edges`
**And** edges added: `generate_response → find_accessories`, `troubleshooting_flow → find_accessories`, `find_accessories → assemble_message`, `assemble_message → END`
**And** `handle_out_of_scope → END` and `ask_clarification → END` are unchanged

**Given** the SSE endpoint in `src/cubcadet/api/app.py`
**When** it is updated
**Then** `on_chat_model_stream` tokens where `langgraph_node == "generate_response"` continue streaming (UNCHANGED)
**And** `on_chain_end` for `langgraph_node == "assemble_message"` emits the accessories+citations block as `{"token": <block>, "done": True}`
**And** the prior `on_chain_end` handler for `generate_response`/`troubleshooting_flow` that emitted `done` is removed

**Given** `recommended_accessories` is `[]`
**When** `assemble_message` runs
**Then** the string `"Recommended Parts & Accessories"` does NOT appear anywhere in the assembled message

**Given** the feature is fully integrated end-to-end
**When** Sadra performs a manual walkthrough
**Then** Sadra signs off that the output is acceptable — this is the PoC definition of done for Epic 7

---

## Tasks / Subtasks

- [x] Add `assemble_message` function to `src/cubcadet/agent/nodes.py`
- [x] Update `src/cubcadet/agent/graph.py`: add new nodes, remove old terminal edges, add new edges
- [x] Update `src/cubcadet/api/app.py`: shift `done: true` signal from `generate_response` to `assemble_message`
- [x] Add tests for `assemble_message` in `tests/agent/test_nodes.py`
- [x] Add graph edge verification test in `tests/agent/test_graph.py`
- [ ] Manual end-to-end walkthrough with Sadra

---

## Dev Notes

### Three Files Change in This Story

1. **`nodes.py`** — add `assemble_message`
2. **`graph.py`** — rewire edges, register new nodes
3. **`app.py`** — update SSE consumer

All three must be committed together. The system is broken between any two of these changes — only all three together produce a working end-to-end flow.

---

### File 1: `nodes.py` — ADD `assemble_message`

```python
def assemble_message(state: AgentState) -> dict:
    parts = [state.get("answer_text") or ""]

    accessories = state.get("recommended_accessories") or []
    if accessories:
        parts.append("\n\n---\n**Recommended Parts & Accessories**\n")
        for r in accessories:
            if r.get("category"):
                parts.append(f"- [{r['name']}]({r['product_url']}) — {r['category']}\n")
            else:
                parts.append(f"- [{r['name']}]({r['product_url']})\n")

    citation_index = state.get("citation_index") or []
    if citation_index:
        parts.append("\n---\n**References**")
        for i, (src, page, url) in enumerate(citation_index):
            if url:
                parts.append(f"\n[{i + 1}] [{src}, p.{page}]({url}#page={page})")
            else:
                parts.append(f"\n[{i + 1}] {src}, p.{page}")

    full_text = "".join(parts)
    return {"messages": [{"role": "assistant", "content": full_text}]}
```

**Citation rendering moved here:** The citation block that was previously appended in `generate_response` and `troubleshooting_flow` (before those were refactored in 7.1/7.2) now lives exclusively here. The format is identical to the old code — `f"[{i+1}] [{src}, p.{page}]({url}#page={page})"` — moved, not changed.

**`state.get("answer_text") or ""`** — defensive: `answer_text` should always be set by 7.1/7.2, but `or ""` prevents a `None` being joined into the string.

**`state.get("citation_index") or []`** — handles both `None` (field absent from initial state) and `[]` (no citations). Same for `recommended_accessories`.

**No `structlog` call needed** — `assemble_message` is not a failure point; it's pure string concatenation.

---

### File 2: `graph.py` — REWIRE

**Current graph.py (full file):**

```python
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from cubcadet.agent.nodes import (
    ask_clarification,
    classify_query,
    generate_response,
    handle_out_of_scope,
    retrieve_context,
    troubleshooting_flow,
)
from cubcadet.agent.state import AgentState
...
_builder.add_edge("generate_response", END)       ← REMOVE
_builder.add_edge("troubleshooting_flow", END)    ← REMOVE
```

**After changes:**

```python
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from cubcadet.agent.nodes import (
    ask_clarification,
    assemble_message,       # ← ADD
    classify_query,
    find_accessories,       # ← ADD
    generate_response,
    handle_out_of_scope,
    retrieve_context,
    troubleshooting_flow,
)
from cubcadet.agent.state import AgentState


def _route_after_classify(state: AgentState) -> str:   # unchanged
    ...

_builder = StateGraph(AgentState)
_builder.add_node("classify_query", classify_query)
_builder.add_node("retrieve_context", retrieve_context)
_builder.add_node("generate_response", generate_response)
_builder.add_node("handle_out_of_scope", handle_out_of_scope)
_builder.add_node("ask_clarification", ask_clarification)
_builder.add_node("troubleshooting_flow", troubleshooting_flow)
_builder.add_node("find_accessories", find_accessories)    # ← ADD
_builder.add_node("assemble_message", assemble_message)   # ← ADD

_builder.add_edge(START, "classify_query")
_builder.add_conditional_edges(
    "classify_query",
    _route_after_classify,
    { ... },   # unchanged
)
_builder.add_edge("retrieve_context", "generate_response")

# OLD (remove these two):
# _builder.add_edge("generate_response", END)
# _builder.add_edge("troubleshooting_flow", END)

# NEW (add these four):
_builder.add_edge("generate_response", "find_accessories")
_builder.add_edge("troubleshooting_flow", "find_accessories")
_builder.add_edge("find_accessories", "assemble_message")
_builder.add_edge("assemble_message", END)

# Unchanged terminal edges:
_builder.add_edge("handle_out_of_scope", END)
_builder.add_edge("ask_clarification", END)

compiled_graph = _builder.compile(checkpointer=MemorySaver())
```

**Net change: 2 lines removed, 6 lines added** (2 node registrations + 4 edges).

---

### File 3: `app.py` — UPDATE SSE CONSUMER

**Current `event_stream()` in app.py — the section that changes (lines 62–103):**

```python
async def event_stream():
    streamed_len = 0

    async for event in compiled_graph.astream_events(input_, config=config, version="v2"):
        kind = event["event"]
        node = event.get("metadata", {}).get("langgraph_node", "")

        # TOKEN STREAMING — unchanged
        if kind == "on_chat_model_stream" and node in ("generate_response", "troubleshooting_flow"):
            chunk = event["data"]["chunk"]
            token = chunk.content if isinstance(chunk.content, str) else ""
            if token:
                streamed_len += len(token)
                yield f"data: {json.dumps({'token': token})}\n\n"

        # ↓↓↓ REMOVE THIS BLOCK (was: done signal from generate_response) ↓↓↓
        elif kind == "on_chain_end" and node in ("generate_response", "troubleshooting_flow"):
            output = event["data"].get("output", {})
            msgs = output.get("messages", [])
            if msgs:
                full_content = msgs[-1].get("content", "")
                ref_block = full_content[streamed_len:]
                if ref_block:
                    yield f"data: {json.dumps({'token': ref_block})}\n\n"
        # ↑↑↑ REMOVE THIS BLOCK ↑↑↑

        # ↓↓↓ ADD THIS BLOCK (new: done signal from assemble_message) ↓↓↓
        elif kind == "on_chain_end" and node == "assemble_message":
            output = event["data"].get("output", {})
            msgs = output.get("messages", [])
            if msgs:
                full_content = msgs[-1].get("content", "")
                # streamed_len tracks how many chars the LLM already streamed as tokens.
                # The suffix (accessories + citations) was NOT streamed — send it now with done=True.
                suffix = full_content[streamed_len:]
                yield f"data: {json.dumps({'token': suffix, 'done': True})}\n\n"
        # ↑↑↑ ADD THIS BLOCK ↑↑↑

        elif kind == "on_chain_end" and node in ("handle_out_of_scope", "ask_clarification"):
            # unchanged
            output = event["data"].get("output", {})
            msgs = output.get("messages", [])
            if msgs:
                content = msgs[-1].get("content", "")
                yield f"data: {json.dumps({'token': content, 'done': True})}\n\n"

        elif kind == "on_chain_stream" and not node:
            # interrupt handler — unchanged
            chunk = event["data"].get("chunk", {})
            interrupts = chunk.get("__interrupt__")
            if interrupts:
                question_text = interrupts[0].value
                if not isinstance(question_text, str):
                    question_text = str(question_text)
                yield f"data: {json.dumps({'token': question_text})}\n\n"
                yield f"data: {json.dumps({'thread_id': thread_id})}\n\n"

    yield "data: [DONE]\n\n"
```

**What changes in the SSE consumer:**
- **Remove:** `on_chain_end` handler for `generate_response`/`troubleshooting_flow` (the old done-signal block)
- **Add:** `on_chain_end` handler for `assemble_message` — emits the suffix (accessories + citations, which were not streamed as tokens) with `done: True`

**What does NOT change:**
- `on_chat_model_stream` handler (token streaming) — identical, still keys on `generate_response` and `troubleshooting_flow`
- `on_chain_end` for `handle_out_of_scope` / `ask_clarification` — identical
- `on_chain_stream` for interrupts — identical
- `streamed_len` tracking — still needed to compute the non-streamed suffix

**Why `suffix = full_content[streamed_len:]`:**
The LLM streams its answer token-by-token through `on_chat_model_stream` events (handled by the unchanged first branch). These tokens are counted in `streamed_len`. The accessories section and citations were assembled by `assemble_message` after the LLM finished — they were never streamed. So `full_content[streamed_len:]` extracts exactly the non-streamed tail (accessories + references), which gets sent to the client in a single `done: True` packet. The client renders it, and the stream is complete.

**`streamed_len` tracks tokens from `troubleshooting_flow` too**, because the `on_chat_model_stream` handler fires for both `generate_response` and `troubleshooting_flow`. This is correct — the resolve-phase LLM call in `troubleshooting_flow` also streams tokens.

---

### Graph Edge Verification Test

Add to `tests/agent/test_graph.py`:

```python
def test_graph_has_no_direct_generate_response_to_end_edge():
    """generate_response must route to find_accessories, not directly to END."""
    from cubcadet.agent.graph import compiled_graph
    edges = compiled_graph.get_graph().edges

    edge_pairs = [(e.source, e.target) for e in edges]
    assert ("generate_response", "__end__") not in edge_pairs, (
        "generate_response → END edge must be removed in Story 7.4"
    )
    assert ("troubleshooting_flow", "__end__") not in edge_pairs, (
        "troubleshooting_flow → END edge must be removed in Story 7.4"
    )
    assert ("generate_response", "find_accessories") in edge_pairs
    assert ("troubleshooting_flow", "find_accessories") in edge_pairs
    assert ("find_accessories", "assemble_message") in edge_pairs
    assert ("assemble_message", "__end__") in edge_pairs
```

Note: LangGraph represents `END` as `"__end__"` in the edges list. Verify this against the actual graph object if needed — call `print(compiled_graph.get_graph().edges)` in a scratch run.

---

### `assemble_message` Unit Tests

Add to `tests/agent/test_nodes.py`:

```python
# ── assemble_message ────────────────────────────────────────────────────────

def test_assemble_message_answer_only():
    """With no accessories and no citations, output is just the answer text."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Change the oil every 50 hours.",
        recommended_accessories=[],
        citation_index=[],
    )
    result = assemble_message(state)
    assert result == {
        "messages": [{"role": "assistant", "content": "Change the oil every 50 hours."}]
    }
    assert "Recommended" not in result["messages"][0]["content"]
    assert "References" not in result["messages"][0]["content"]


def test_assemble_message_with_accessories():
    """Accessories section appears between answer and references."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Change the oil.",
        recommended_accessories=[
            {"name": "Oil Filter", "product_url": "https://cubcadet.ca/oil-filter.html", "category": "Filters", "sku": None, "image_url": None},
        ],
        citation_index=[],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]
    assert "Recommended Parts & Accessories" in content
    assert "- [Oil Filter](https://cubcadet.ca/oil-filter.html) — Filters" in content
    assert "References" not in content


def test_assemble_message_with_citations():
    """References section appears at end when citation_index is non-empty."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Use SAE 10W-30.",
        recommended_accessories=[],
        citation_index=[("xt2_manual", 42, "https://cdn/xt2.pdf")],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]
    assert "References" in content
    assert "[1] [xt2_manual, p.42](https://cdn/xt2.pdf#page=42)" in content
    assert "Recommended" not in content


def test_assemble_message_full_order():
    """Full message order: answer → accessories → references."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Change the oil and filter.",
        recommended_accessories=[
            {"name": "Oil Filter", "product_url": "https://cubcadet.ca/filter.html", "category": "Filters", "sku": "F-001", "image_url": None},
        ],
        citation_index=[("xt2_manual", 10, "https://cdn/xt2.pdf")],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]

    answer_pos = content.find("Change the oil and filter.")
    accessories_pos = content.find("Recommended Parts & Accessories")
    references_pos = content.find("References")

    assert answer_pos < accessories_pos < references_pos


def test_assemble_message_no_accessories_section_when_empty():
    """'Recommended Parts & Accessories' must NOT appear when list is empty."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Clean the air filter.",
        recommended_accessories=[],
        citation_index=[("manual", 5, "")],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]
    assert "Recommended Parts & Accessories" not in content
    assert "---" in content  # citation separator still present
    assert "References" in content


def test_assemble_message_category_none_no_trailing_none():
    """When category is None, no ' — None' appears in the output."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Answer.",
        recommended_accessories=[
            {"name": "Mystery Part", "product_url": "https://cubcadet.ca/part.html", "category": None, "sku": None, "image_url": None},
        ],
        citation_index=[],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]
    assert "— None" not in content
    assert "Mystery Part" in content


def test_assemble_message_citation_no_url():
    """Citations with empty URL render as plain text, no hyperlink."""
    from cubcadet.agent.nodes import assemble_message
    state = _make_state(
        answer_text="Answer.",
        recommended_accessories=[],
        citation_index=[("manual_abc", 7, "")],
    )
    result = assemble_message(state)
    content = result["messages"][0]["content"]
    assert "[1] manual_abc, p.7" in content
    assert "]()" not in content  # no empty hyperlink
```

---

### SSE Streaming — End-to-End Flow After All 4 Stories

```
Client sends POST /chat
  ↓
Graph: classify_query → retrieve_context → generate_response
  ↓ LLM streams tokens
app.py: on_chat_model_stream (generate_response) → yield token SSE events
  ↓ LLM finishes
Graph: generate_response → find_accessories → assemble_message
  ↓ assemble_message on_chain_end fires with full assembled message
app.py: on_chain_end (assemble_message) → yield suffix + done=True SSE event
  ↓
yield "data: [DONE]\n\n"
```

For troubleshooting (phase 2 after interrupt resume):
```
Graph resumes: troubleshooting_flow (resolve phase) → find_accessories → assemble_message
  ↓ LLM streams resolve tokens
app.py: on_chat_model_stream (troubleshooting_flow) → yield token SSE events
  ↓
app.py: on_chain_end (assemble_message) → yield suffix + done=True
```

---

### What NOT to Do

- Do NOT leave the old `on_chain_end` handler for `generate_response`/`troubleshooting_flow` in `app.py` — it will emit a stale/empty done signal before `assemble_message` fires
- Do NOT add `done: True` to the `on_chat_model_stream` handler — tokens are not the final message
- Do NOT use `state["citation_index"]` directly without `.get()` or `or []` — the field may be absent from state in edge cases
- Do NOT render `" — None"` when `category` is `None` — the AC explicitly requires omitting the category suffix in that case
- Do NOT include `"text"` (the Qdrant payload field) in the `assemble_message` output — only `name`, `product_url`, `category` appear in the rendered section
- Do NOT forget to import `find_accessories` and `assemble_message` in `graph.py`'s import block

---

### PoC Definition of Done

The final AC for this story — and for Epic 7 — is Sadra's manual sign-off:

> **Given** the feature is fully integrated end-to-end  
> **When** Sadra performs a manual walkthrough (maintenance query → streamed answer → accessories section → citations)  
> **Then** Sadra signs off that the output is acceptable for stakeholder demo

Run the full stack (`uv run uvicorn cubcadet.api.app:app` + `uv run gradio src/cubcadet/ui/app.py`) and perform:
1. A maintenance query (e.g., "how do I change the oil on my XT2 LX46?") — should see LLM tokens stream, then accessories section, then citations
2. A troubleshooting query (e.g., "my mower won't start") — should see the interrupt question, respond, see the resolve answer stream, then accessories + citations
3. An out-of-scope query — accessories section should NOT appear
4. A query that produces no accessory matches — accessories section must be omitted entirely (no empty header)

---

### Definition of Done

- [ ] `assemble_message` function added to `nodes.py`
- [ ] `graph.py` updated: 2 nodes registered, 2 old edges removed, 4 new edges added
- [ ] `compiled_graph.get_graph().edges` contains no `generate_response → __end__` or `troubleshooting_flow → __end__` edges
- [ ] `app.py` SSE consumer updated: old `generate_response`/`troubleshooting_flow` done-signal block removed, new `assemble_message` block added
- [ ] 7 `assemble_message` unit tests pass
- [ ] Graph edge verification test passes
- [ ] Full system runs end-to-end: LLM tokens stream, accessories section appears, done signal fires correctly
- [ ] Sadra manual sign-off after walkthrough

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Added `assemble_message` (answer → accessories → citations ordering). Rewired graph: `generate_response → find_accessories → assemble_message → END` and `troubleshooting_flow → find_accessories`. Updated `app.py` SSE consumer: old `generate_response` done-signal block replaced with `assemble_message` block that emits suffix + `done: True`. 7 unit tests + edge verification test pass. Manual walkthrough pending.

### File List

- `src/cubcadet/agent/nodes.py` (modified — `assemble_message` function added)
- `src/cubcadet/agent/graph.py` (modified — new nodes + rewired edges)
- `src/cubcadet/api/app.py` (modified — SSE done-signal shifted to `assemble_message`)
- `tests/agent/test_nodes.py` (modified — 7 new `assemble_message` tests)
- `tests/agent/test_graph.py` (modified — edge verification test)
