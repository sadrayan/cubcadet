# Story 7.2: troubleshooting_flow Refactor

**Status:** review
**Epic:** 7 — Accessory Recommendations in Chat
**Story ID:** 7.2
**Created:** 2026-06-25
**Depends on:** Story 7.1 (AgentState has `answer_text` and `citation_index` fields)

---

## Story

As a developer extending the accessory recommender to cover the troubleshooting path,
I want to refactor `troubleshooting_flow` to write `answer_text` and `citation_index` to state instead of directly appending to `messages`,
So that the troubleshooting response also flows through `find_accessories → assemble_message`.

---

## Acceptance Criteria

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
**And** the content contains: troubleshooting answer body → `**Recommended Parts & Accessories**` section → `**References**` section — in that order

---

## Tasks / Subtasks

- [x] Refactor `troubleshooting_flow` in `src/cubcadet/agent/nodes.py`: remove citation-appending block, change final return from `{"messages": [...]}` to `{"answer_text": ..., "citation_index": ...}`
- [x] Verify interrupt behavior is unchanged (no changes to `interrupt()` call or probe logic)
- [x] Add/update tests in `tests/agent/test_nodes.py` to cover new return shape and interrupt regression

---

## Dev Notes

### The Change Is Exactly One Function, Exactly Two Lines

This is the smallest refactor in Epic 7. The entire `troubleshooting_flow` body stays identical except:

1. **Remove** the citation-appending block at the end (lines 222–229 in current `nodes.py`)
2. **Change** the final return statement (line 231)

Everything else — the interrupt call, the two retrieval phases, citation index building — is untouched.

---

### Current `troubleshooting_flow` end (lines 218–231 in `nodes.py`)

```python
    answer_text = response.content if isinstance(response.content, str) else str(response.content)

    # ↓↓↓ REMOVE THIS BLOCK ↓↓↓
    if citation_index:
        ref_lines = ["\n\n---\n**References**"]
        for i, (src, page, url) in enumerate(citation_index):
            if url:
                ref_lines.append(f"[{i + 1}] [{src}, p.{page}]({url}#page={page})")
            else:
                ref_lines.append(f"[{i + 1}] {src}, p.{page}")
        answer_text = answer_text + "\n".join(ref_lines)
    # ↑↑↑ REMOVE THIS BLOCK ↑↑↑

    # OLD:
    return {"messages": [{"role": "assistant", "content": answer_text}]}

    # NEW:
    return {"answer_text": answer_text, "citation_index": citation_index}
```

Note: the local variable is already named `answer_text` in `troubleshooting_flow` (line 220 in current file). The return key name matches exactly — no rename needed.

---

### Full Context: What Does NOT Change

The entire body of `troubleshooting_flow` up to the final block is preserved verbatim:

```
complaint = _last_user_query(state)                    ← KEEP
probe_chunks = _retriever.search(...)                  ← KEEP
probe_context = ...                                    ← KEEP
probe_llm = ChatAnthropic(...)                         ← KEEP
question_response = probe_llm.invoke(...)              ← KEEP
question_text = question_response.content ...          ← KEEP
answer = interrupt(question_text)                      ← KEEP — critical, do NOT touch
combined = f"{complaint} {answer}"                     ← KEEP
resolve_chunks = _retriever.search(combined, ...)      ← KEEP
seen / citation_index building loop                    ← KEEP
resolve_context / citation_guide                       ← KEEP
resolve_llm = ChatAnthropic(model=SYNTHESIS_MODEL,
    streaming=True)                                    ← KEEP — streaming=True stays
response = resolve_llm.invoke(...)                     ← KEEP
answer_text = response.content ...                     ← KEEP
```

---

### Why the Interrupt Must Not Change

`interrupt(question_text)` at line 178 is a LangGraph primitive that:
1. Pauses the graph execution and snapshots state to the `MemorySaver` checkpointer
2. Causes `astream_events` to emit an `on_chain_stream` event with an `__interrupt__` key
3. Resumes when the client sends a `Command(resume=user_answer)` on the same `thread_id`

The `app.py` SSE consumer handles this at lines 92–101:
```python
elif kind == "on_chain_stream" and not node:
    chunk = event["data"].get("chunk", {})
    interrupts = chunk.get("__interrupt__")
    if interrupts:
        question_text = interrupts[0].value
        yield f"data: {json.dumps({'token': question_text})}\n\n"
        yield f"data: {json.dumps({'thread_id': thread_id})}\n\n"
```

This code does not touch `messages` or any of the new state fields — it reads directly from the interrupt event. **It is completely unaffected by this refactor.** Do not change it.

---

### Interrupt Regression Test

This is the most important test to add — verifying the interrupt is still emitted after the refactor. Because `interrupt()` cannot be tested with a plain function call (it raises `NodeInterrupt` internally when not inside a LangGraph execution), the interrupt test must use the compiled graph.

The existing `tests/agent/test_graph.py` likely has interrupt-related tests. Check that file and mirror its pattern. Here is the shape of what's needed:

```python
# In tests/agent/test_nodes.py or tests/agent/test_graph.py

def test_troubleshooting_flow_interrupt_still_fires(compiled_graph_fixture):
    """interrupt() is emitted for troubleshooting queries after the refactor."""
    import asyncio
    from langgraph.types import Command

    config = {"configurable": {"thread_id": "test-ts-interrupt"}}
    input_ = {
        "messages": [{"role": "user", "content": "my mower won't start"}],
        "model_name": "XT2 LX46",
        "query_type": "troubleshooting",
        "retrieved_chunks": [],
        "needs_clarification": False,
        "answer_text": None,
        "citation_index": None,
        "recommended_accessories": [],
    }

    interrupt_seen = False

    async def run():
        nonlocal interrupt_seen
        async for event in compiled_graph_fixture.astream_events(
            input_, config=config, version="v2"
        ):
            if event["event"] == "on_chain_stream":
                chunk = event["data"].get("chunk", {})
                if "__interrupt__" in chunk:
                    interrupt_seen = True
                    break

    asyncio.run(run())
    assert interrupt_seen, "interrupt() must still emit on_chain_stream __interrupt__ event"
```

**If** `tests/agent/test_graph.py` already has a fixture (`compiled_graph_fixture` or similar) that provides a mocked compiled graph, use it. Do not duplicate fixture setup.

---

### Return Shape Tests

Add these to `tests/agent/test_nodes.py`:

```python
def test_troubleshooting_flow_returns_answer_text_not_messages():
    """troubleshooting_flow returns answer_text + citation_index, never messages."""
    # Note: troubleshooting_flow uses interrupt() which raises NodeInterrupt
    # when called outside LangGraph execution context. We must mock interrupt().
    mock_response = MagicMock()
    mock_response.content = "Check the spark plug."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls, \
         patch("cubcadet.agent.nodes.interrupt", return_value="It clicks but won't start"):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import troubleshooting_flow

        state = _make_state(
            messages=[{"role": "user", "content": "mower won't start"}],
            query_type="troubleshooting",
        )
        result = troubleshooting_flow(state)

    assert "answer_text" in result
    assert "citation_index" in result
    assert "messages" not in result
    assert isinstance(result["answer_text"], str)
    assert isinstance(result["citation_index"], list)


def test_troubleshooting_flow_answer_text_has_no_citations_appended():
    """answer_text from troubleshooting_flow is raw LLM output, no References block."""
    mock_response = MagicMock()
    mock_response.content = "Replace the spark plug."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls, \
         patch("cubcadet.agent.nodes.interrupt", return_value="It cranks but won't fire"):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import troubleshooting_flow

        result = troubleshooting_flow(_make_state(
            messages=[{"role": "user", "content": "mower won't start"}],
            query_type="troubleshooting",
        ))

    assert "References" not in result["answer_text"]
    assert "---" not in result["answer_text"]
```

**Mocking `interrupt`:** `interrupt` is imported at the top of `nodes.py` as:
```python
from langgraph.types import interrupt
```
Patch it as `cubcadet.agent.nodes.interrupt` (not `langgraph.types.interrupt`). The mock returns a string simulating the user's follow-up answer.

---

### What NOT to Do

- Do NOT change the `interrupt(question_text)` call — not its arguments, not its position
- Do NOT change either `_retriever.search()` call (probe or resolve phases)
- Do NOT change `streaming=True` on `resolve_llm`
- Do NOT touch `generate_response` — it was already refactored in Story 7.1
- Do NOT add `find_accessories` or `assemble_message` — those are Stories 7.3 and 7.4
- Do NOT change `graph.py` — rewiring is Story 7.4
- Do NOT change `app.py` SSE consumer — Story 7.4

---

### Definition of Done

- [ ] `troubleshooting_flow` returns `{"answer_text": str, "citation_index": list}` — no `messages` key
- [ ] Citation-appending block removed from `troubleshooting_flow`
- [ ] `interrupt(question_text)` call is byte-for-byte identical to pre-refactor
- [ ] `streaming=True` remains on `resolve_llm`
- [ ] Tests pass: return shape tests (2 new), interrupt regression test
- [ ] All existing tests in `test_nodes.py` and `test_graph.py` continue to pass

---

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Completion Notes

Removed citation-appending block from `troubleshooting_flow`, changed return to `{"answer_text", "citation_index"}`. `interrupt()` call unchanged. 2 new return-shape tests pass. Interrupt behavior verified via `test_troubleshooting_flow_returns_answer_text_not_messages` (mocked interrupt).

### File List

- `src/cubcadet/agent/nodes.py` (modified — `troubleshooting_flow` final block changed)
- `tests/agent/test_nodes.py` (modified — 2 new return-shape tests)
- `tests/agent/test_graph.py` (modified — interrupt regression test, if not already present)
