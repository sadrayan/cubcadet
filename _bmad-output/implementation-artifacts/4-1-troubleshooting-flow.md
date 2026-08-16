---
baseline_commit: NO_VCS
---

# Story 4.1: Conditional Troubleshooting Flow

Status: done

## Story

As a Cub Cadet equipment owner,
I want the assistant to ask me a targeted diagnostic question when I report a problem,
so that it can narrow down the cause before giving me a specific fix rather than a generic checklist.

## User Journey

1. User: "My mower won't start"
2. Assistant retrieves troubleshooting chunks, then asks ONE targeted question: *"Does the engine crank (turn over) when you try to start it, or is there complete silence / a single click?"*
3. User: "Just one click"
4. Assistant returns a focused diagnosis: battery / solenoid steps, grounded in the manual, with citations.

## Acceptance Criteria

1. `query_type == "troubleshooting"` routes to a new `troubleshooting_flow` node instead of `retrieve_context`.
2. `troubleshooting_flow` uses `langgraph.types.interrupt()` to implement a two-step flow within a single node:
   - **Step 1 (probe)**: retrieves top-5 chunks for the complaint, invokes Claude with `TROUBLESHOOT_PROBE_SYSTEM` to generate ONE diagnostic question informed by the manual content, then calls `interrupt(question_text)` — pausing the graph.
   - **Step 2 (resolve)**: on resume, receives the user's answer from `interrupt()`, re-queries Qdrant with `"{original_complaint} {answer}"` (top-6), invokes Claude with `TROUBLESHOOT_RESOLVE_SYSTEM` to produce the final grounded response.
3. The compiled graph uses `MemorySaver` as its checkpointer: `_builder.compile(checkpointer=MemorySaver())`.
4. `ChatRequest` in `api/app.py` gains an optional `thread_id: str | None` field. When absent the API generates `thread_id = str(uuid4())`.
5. On the first user turn the API calls `graph.astream_events(initial_state, config={"configurable": {"thread_id": thread_id}}, version="v2")`.
6. When the graph is interrupted the API detects the interrupt event, streams the diagnostic question as a normal token stream, and appends a final SSE event `data: {"thread_id": "<uuid>"}` so the client can persist the thread.
7. On subsequent turns the API receives the same `thread_id` and resumes the graph: `graph.astream_events(Command(resume=last_user_message), config={"configurable": {"thread_id": thread_id}}, version="v2")` — `last_user_message` is the most recent `role: user` entry in `request.messages`.
8. The Gradio UI stores `thread_id` in `gr.State`. `respond()` sends `thread_id` with every request and updates it from the `{"thread_id": ...}` SSE event. Clicking the "Clear" button resets `thread_id` to `None`.
9. Non-troubleshooting flows (maintenance, specs, out_of_scope) are unaffected — they never set a `thread_id` and always create a fresh graph invocation.
10. `MemorySaver` is in-process only; threads are lost on API restart — acceptable for demo.

## New Prompts (`agent/prompts.py`)

```python
TROUBLESHOOT_PROBE_SYSTEM = """You are a Cub Cadet diagnostic assistant.

The user has reported a problem. You have been given relevant excerpts from the service manual.

Your task: ask ONE short, specific diagnostic question that will help you pinpoint the cause.
The question must be directly informed by the troubleshooting steps in the provided manual excerpts.
Do not list steps yet. Do not ask multiple questions. Be concise and conversational."""

TROUBLESHOOT_RESOLVE_SYSTEM = """You are a Cub Cadet diagnostic assistant.

The user reported a problem and answered your diagnostic question. You have relevant manual excerpts.

Your task: provide the specific fix or next diagnostic steps that match the user's symptom and answer.
Rules:
- Cite all factual claims inline with [N] matching the chunk number.
- Reproduce full step-by-step procedures from the manual — do not redirect to the manual.
- If the answer doesn't narrow it down, list the top 2 most likely causes with their steps.
- Never fabricate part numbers, torque specs, or intervals."""
```

## Tasks / Subtasks

- [x] Add `TROUBLESHOOT_PROBE_SYSTEM` and `TROUBLESHOOT_RESOLVE_SYSTEM` to `agent/prompts.py`
- [x] Add `troubleshooting_flow` node to `agent/nodes.py` using `langgraph.types.interrupt()`
- [x] Update `_route_after_classify` in `agent/graph.py` to route `troubleshooting` → `troubleshooting_flow`
- [x] Add `troubleshooting_flow` node to `_builder` and connect edges to `END`
- [x] Compile graph with `MemorySaver`: `_builder.compile(checkpointer=MemorySaver())`
- [x] Update `ChatRequest` in `api/app.py` to include `thread_id: str | None`
- [x] Update `event_stream()` in `api/app.py` to detect interrupt, stream question tokens, emit `{"thread_id": ...}` event, and handle resume path
- [x] Update `respond()` in `ui/app.py` to send `thread_id`, parse `{"thread_id": ...}` SSE event, and update `gr.State`
- [x] Wire `thread_id` state reset into the Clear / New Conversation button in `ui/app.py`
- [x] Manual smoke test: "my mower won't start" → diagnostic question → answer → grounded response with citations

## Dev Notes

**Interrupt detection in `astream_events`:** LangGraph emits an event with `event == "on_chain_end"` and the interrupt value accessible via `event["data"]` when a node calls `interrupt()`. Alternatively, catch `GraphInterrupt` from `langgraph.errors`. Check LangGraph 0.2 docs for the exact event shape — it may be `on_interrupt`.

**Resume call signature:**
```python
from langgraph.types import Command
await graph.astream_events(
    Command(resume=user_answer),
    config={"configurable": {"thread_id": thread_id}},
    version="v2",
)
```

**Thread hygiene:** generate a fresh `thread_id` (`uuid4()`) on every new conversation, not per session. If the user sends a new first message without a `thread_id`, treat it as a new thread.

**`troubleshooting_flow` node sketch:**
```python
from langgraph.types import interrupt

def troubleshooting_flow(state: AgentState) -> dict:
    complaint = _last_user_query(state)
    chunks = _retriever.search(complaint, top_k=5, model_filter=state.get("model_name"))

    context = _format_chunks(chunks)
    llm = ChatAnthropic(model=CLASSIFY_MODEL, api_key=settings.anthropic_api_key, max_tokens=256)
    question = llm.invoke([
        {"role": "system", "content": TROUBLESHOOT_PROBE_SYSTEM},
        {"role": "user", "content": f"Problem: {complaint}\n\nManual excerpts:\n{context}"},
    ])
    question_text = question.content if isinstance(question.content, str) else str(question.content)

    # Pause — streams question_text to user, waits for their answer
    answer = interrupt(question_text)

    combined = f"{complaint} {answer}"
    targeted = _retriever.search(combined, top_k=6, model_filter=state.get("model_name"))
    # ... build citation index same as generate_response ...
    # ... invoke Claude with TROUBLESHOOT_RESOLVE_SYSTEM ...
    return {"messages": [{"role": "assistant", "content": final_response}]}
```
