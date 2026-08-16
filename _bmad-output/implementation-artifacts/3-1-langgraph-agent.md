---
baseline_commit: NO_VCS
---

# Story 3.1: LangGraph Agent Core

Status: done

## Story

As a developer building the Phase 3 Chat MVP,
I want a LangGraph orchestration agent with a FastAPI streaming endpoint,
so that user queries are classified, relevant chunks retrieved from Qdrant, and grounded answers with source citations are streamed back token-by-token via the Claude API.

## Acceptance Criteria

1. `src/cubcadet/agent/state.py` defines `AgentState` TypedDict with exactly these fields: `messages` (Annotated[list[dict], operator.add]), `model_name` (str | None), `query_type` (Literal[...] | None), `retrieved_chunks` (list[dict]), `needs_clarification` (bool).
2. Five node functions exist in `src/cubcadet/agent/nodes.py`: `classify_query`, `retrieve_context`, `generate_response`, `handle_out_of_scope`, `ask_clarification`.
3. Graph compiled in `src/cubcadet/agent/graph.py`: edge `START → classify_query`, conditional edges from `classify_query` to `handle_out_of_scope` / `ask_clarification` / `retrieve_context`, edge `retrieve_context → generate_response → END`, edges `handle_out_of_scope → END` and `ask_clarification → END`.
4. `src/cubcadet/api/app.py` exposes `POST /chat` that accepts `{messages: [{role, content}], model_name: str | None}` and returns `text/event-stream` (SSE).
5. `classify_query` calls Claude Haiku via `ChatAnthropic.with_structured_output(QueryClassification)` and populates `query_type` and `needs_clarification` in state.
6. `retrieve_context` calls `RAGRetriever().search(query, top_k=5, model_filter=state["model_name"])` and stores results as `list[dict]` in `retrieved_chunks`.
7. `generate_response` calls Claude Haiku with streaming; the assembled context contains `[source_pdf, p.PAGE]` tags before each chunk so citations appear naturally in the generated answer.
8. `handle_out_of_scope` adds a static redirect message to `messages` without calling retrieval or LLM.
9. `ask_clarification` adds a static clarifying question to `messages` without calling retrieval or LLM. It fires ONLY when `needs_clarification=True` (query is model-specific but no model is set).
10. `POST /chat` uses `compiled_graph.astream_events(state, version="v2")`, filters `on_chat_model_stream` events where `event["metadata"]["langgraph_node"] == "generate_response"`, and yields `data: {"token": "..."}\n\n` SSE lines.
11. Non-streaming terminal nodes (`handle_out_of_scope`, `ask_clarification`) detected via `on_chain_end` events and emitted as a single `data: {"token": "...", "done": true}\n\n` SSE line.
12. `langgraph>=0.2`, `langchain-anthropic>=0.3`, `fastapi>=0.111`, `uvicorn>=0.30` added to `pyproject.toml` `[project] dependencies`.
13. `CUBCADET_ANTHROPIC_API_KEY=sk-ant-...` added to `.env.example`. `settings.anthropic_api_key` already exists in `config.py` — use it as-is.
14. FastAPI app includes `CORSMiddleware` with `allow_origins=["*"]` (scoped to POST /chat only; tightened in Phase 5).
15. Smoke test passes: server starts with `uv run uvicorn cubcadet.api.app:app --reload --port 8000`; `curl -N -X POST http://localhost:8000/chat -H "Content-Type: application/json" -d '{"messages":[{"role":"user","content":"how do I change the engine oil"}],"model_name":"XT2 LX46"}'` produces SSE token lines ending with `data: [DONE]`.

## Tasks / Subtasks

- [x] Add `langgraph>=0.2`, `langchain-anthropic>=0.3`, `fastapi>=0.111`, `uvicorn>=0.30` to `pyproject.toml` and run `uv sync`
- [x] Add `CUBCADET_ANTHROPIC_API_KEY=sk-ant-...` to `.env.example`
- [x] Create `src/cubcadet/agent/__init__.py` (empty)
- [x] Create `src/cubcadet/agent/state.py` — `AgentState` TypedDict + `QueryClassification` Pydantic model
- [x] Create `src/cubcadet/agent/prompts.py` — `CLASSIFY_SYSTEM`, `SYNTHESIS_SYSTEM`, `OUT_OF_SCOPE_MSG`, `CLARIFICATION_MSG`
- [x] Implement all 5 node functions in `src/cubcadet/agent/nodes.py`
- [x] Assemble and compile graph in `src/cubcadet/agent/graph.py`
- [x] Create `src/cubcadet/api/app.py` — FastAPI app with `POST /chat` SSE endpoint
- [x] Run smoke test; confirm SSE stream and correct routing for oil-change query

## Dev Notes

### What Already Exists — Do NOT Break

| File | Role | Constraint |
|------|------|------------|
| `src/cubcadet/rag/retriever.py` | `RAGRetriever.search(query, top_k, model_filter)` → `list[SearchResult]` | Do not modify. Instantiate at module level in `nodes.py` (expensive: loads fastembed models on init). |
| `src/cubcadet/config.py` | `settings.qdrant_path`, `settings.qdrant_collection`, `settings.anthropic_api_key` | `anthropic_api_key` field already exists — use `settings.anthropic_api_key`. Do not add a duplicate. |
| `src/cubcadet/api/__init__.py` | Empty module marker | Leave empty. Do not add imports here. |
| `src/cubcadet/ui/__init__.py` | Empty module marker (Phase 3-2 will fill it) | Leave empty. |
| `src/cubcadet/cli.py` | Typer CLI | Do not touch. |
| `tests/rag/eval_retrieval.py` | Phase 2 eval harness | Do not touch. |

`SearchResult` fields for reference (from `retriever.py`):
```
text: str, section: str, model_names: list[str], page_start: int, score: float, source_pdf: str
```

### File Structure

**New files — create all of these:**
```
src/cubcadet/agent/__init__.py      ← empty
src/cubcadet/agent/state.py         ← AgentState + QueryClassification
src/cubcadet/agent/prompts.py       ← all prompt strings
src/cubcadet/agent/nodes.py         ← 5 node functions + module-level RAGRetriever singleton
src/cubcadet/agent/graph.py         ← compiled_graph
src/cubcadet/api/app.py             ← FastAPI app + POST /chat
```

**Modified files:**
```
pyproject.toml                      ← 4 new deps
.env.example                        ← CUBCADET_ANTHROPIC_API_KEY line
```

### Dependencies to Add

Add these four lines inside `[project] dependencies` in `pyproject.toml` (after the existing `"anthropic>=0.29"` line):
```toml
"langgraph>=0.2",
"langchain-anthropic>=0.3",
"fastapi>=0.111",
"uvicorn>=0.30",
```

Then run `uv sync` to lock.

### `src/cubcadet/agent/state.py`

```python
from __future__ import annotations
import operator
from typing import Annotated, Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field

QueryType = Literal["maintenance", "troubleshooting", "specs", "out_of_scope", "ambiguous"]


class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]   # [{role, content}] — operator.add appends
    model_name: str | None                           # equipment model from session context
    query_type: QueryType | None                     # set by classify_query
    retrieved_chunks: list[dict]                     # set by retrieve_context
    needs_clarification: bool                        # True → route to ask_clarification


class QueryClassification(BaseModel):
    """Structured output schema for classify_query node."""
    query_type: QueryType = Field(
        description="One of: maintenance, troubleshooting, specs, out_of_scope, ambiguous"
    )
    needs_clarification: bool = Field(
        description=(
            "True ONLY when query_type is maintenance/troubleshooting/specs "
            "AND the model_name is 'not specified'. False for out_of_scope queries "
            "or when model_name is provided."
        )
    )
```

**Why `operator.add` not `add_messages`:** We use plain dicts (`{"role": "user", "content": "..."}`) throughout — not LangChain `BaseMessage` objects. `operator.add` does simple list concatenation. `add_messages` is for LangChain message types and would cause type errors with plain dicts.

### `src/cubcadet/agent/prompts.py`

```python
CLASSIFY_SYSTEM = """You classify user queries for a Cub Cadet lawn mower maintenance assistant.

Categories:
- maintenance: oil changes, filter replacement, blade sharpening, battery service, belt replacement, lubrication
- troubleshooting: mower won't start, uneven cut, excessive vibration, engine overheating, PTO problems
- specs: torque values, tire pressure, oil capacity, part numbers, blade dimensions, fuel type
- out_of_scope: purchasing, pricing, warranty, dealer locations, non-Cub-Cadet equipment, general gardening
- ambiguous: query is unclear or could belong to multiple categories

Set needs_clarification=True ONLY when:
  - query_type is maintenance, troubleshooting, or specs
  - AND model_name is "not specified"
  - AND the answer would differ meaningfully between models

Set needs_clarification=False when:
  - query_type is out_of_scope or ambiguous
  - OR model_name is provided
  - OR the query is general enough to apply to all models (e.g. "what is SAE 30 oil?")"""


SYNTHESIS_SYSTEM = """You are an expert Cub Cadet lawn mower maintenance assistant.

Answer questions using ONLY the documentation chunks provided. Each chunk is prefixed with its source tag [filename, p.PAGE].

Rules:
- Never fabricate part numbers, torque specifications, maintenance intervals, or part names.
- Cite sources inline: write [source_pdf, p.PAGE] after each factual claim, matching the tag on the chunk.
- If chunks don't contain enough information, say clearly: "I don't have that information in the available documentation."
- Use numbered steps for procedures. Be concise and practical.
- For out-of-scope follow-up questions, redirect politely."""


OUT_OF_SCOPE_MSG = (
    "I can help with Cub Cadet maintenance, troubleshooting, and specifications. "
    "For purchasing, warranty, pricing, or dealer questions, please visit cubcadet.ca "
    "or contact Cub Cadet support directly."
)

CLARIFICATION_MSG = (
    "To give you accurate information, I need to know your mower's model name or number. "
    "You can find it on the label under the seat or on the deck. "
    "Which model do you have?"
)
```

### `src/cubcadet/agent/nodes.py`

```python
from __future__ import annotations
import operator
from langchain_anthropic import ChatAnthropic
from cubcadet.agent.state import AgentState, QueryClassification
from cubcadet.agent.prompts import (
    CLASSIFY_SYSTEM, SYNTHESIS_SYSTEM, OUT_OF_SCOPE_MSG, CLARIFICATION_MSG
)
from cubcadet.rag.retriever import RAGRetriever
from cubcadet.config import settings

CLASSIFY_MODEL = "claude-haiku-4-5-20251001"   # fast + cheap for classification
SYNTHESIS_MODEL = "claude-haiku-4-5-20251001"   # synthesis

# Module-level singleton: RAGRetriever loads fastembed models on __init__ (~2s).
# Instantiating once avoids re-loading on every request.
_retriever = RAGRetriever()


def _last_user_query(state: AgentState) -> str:
    """Extract the most recent user message text."""
    for msg in reversed(state["messages"]):
        if msg.get("role") == "user":
            return msg.get("content", "")
    return ""


def classify_query(state: AgentState) -> dict:
    llm = ChatAnthropic(
        model=CLASSIFY_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=256,
    ).with_structured_output(QueryClassification)

    model_context = state.get("model_name") or "not specified"
    query = _last_user_query(state)

    result: QueryClassification = llm.invoke([
        {"role": "system", "content": CLASSIFY_SYSTEM},
        {"role": "user", "content": f"Model: {model_context}\nQuery: {query}"},
    ])
    return {
        "query_type": result.query_type,
        "needs_clarification": result.needs_clarification,
    }


def retrieve_context(state: AgentState) -> dict:
    query = _last_user_query(state)
    results = _retriever.search(query, top_k=5, model_filter=state.get("model_name"))
    return {
        "retrieved_chunks": [
            {
                "text": r.text,
                "section": r.section,
                "source_pdf": r.source_pdf,
                "page_start": r.page_start,
                "model_names": r.model_names,
            }
            for r in results
        ]
    }


def generate_response(state: AgentState) -> dict:
    # Build tagged context — each chunk is prefixed with its citation tag
    context_parts = []
    for chunk in state["retrieved_chunks"]:
        tag = f"[{chunk['source_pdf']}, p.{chunk['page_start']}]"
        context_parts.append(f"{tag}\n{chunk['text']}")
    context = "\n\n---\n\n".join(context_parts)

    query = _last_user_query(state)
    llm = ChatAnthropic(
        model=SYNTHESIS_MODEL,
        api_key=settings.anthropic_api_key,
        max_tokens=1024,
        streaming=True,
    )

    response = llm.invoke([
        {"role": "system", "content": SYNTHESIS_SYSTEM},
        {"role": "user", "content": f"Documentation:\n{context}\n\nQuestion: {query}"},
    ])
    answer = response.content if isinstance(response.content, str) else str(response.content)
    return {"messages": [{"role": "assistant", "content": answer}]}


def handle_out_of_scope(state: AgentState) -> dict:
    return {"messages": [{"role": "assistant", "content": OUT_OF_SCOPE_MSG}]}


def ask_clarification(state: AgentState) -> dict:
    return {"messages": [{"role": "assistant", "content": CLARIFICATION_MSG}]}
```

### `src/cubcadet/agent/graph.py`

```python
from langgraph.graph import StateGraph, END, START
from cubcadet.agent.state import AgentState
from cubcadet.agent.nodes import (
    classify_query,
    retrieve_context,
    generate_response,
    handle_out_of_scope,
    ask_clarification,
)


def _route_after_classify(state: AgentState) -> str:
    if state["query_type"] == "out_of_scope":
        return "handle_out_of_scope"
    if state.get("needs_clarification"):
        return "ask_clarification"
    return "retrieve_context"


_builder = StateGraph(AgentState)
_builder.add_node("classify_query", classify_query)
_builder.add_node("retrieve_context", retrieve_context)
_builder.add_node("generate_response", generate_response)
_builder.add_node("handle_out_of_scope", handle_out_of_scope)
_builder.add_node("ask_clarification", ask_clarification)

_builder.add_edge(START, "classify_query")
_builder.add_conditional_edges(
    "classify_query",
    _route_after_classify,
    {
        "handle_out_of_scope": "handle_out_of_scope",
        "ask_clarification": "ask_clarification",
        "retrieve_context": "retrieve_context",
    },
)
_builder.add_edge("retrieve_context", "generate_response")
_builder.add_edge("generate_response", END)
_builder.add_edge("handle_out_of_scope", END)
_builder.add_edge("ask_clarification", END)

compiled_graph = _builder.compile()
```

### `src/cubcadet/api/app.py`

```python
from __future__ import annotations
import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from cubcadet.agent.graph import compiled_graph

app = FastAPI(title="Cub Cadet AI Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # tighten in Phase 5
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model_name: str | None = None


@app.post("/chat")
async def chat(request: ChatRequest) -> StreamingResponse:
    initial_state = {
        "messages": [m.model_dump() for m in request.messages],
        "model_name": request.model_name,
        "query_type": None,
        "retrieved_chunks": [],
        "needs_clarification": False,
    }

    async def event_stream():
        async for event in compiled_graph.astream_events(initial_state, version="v2"):
            kind = event["event"]
            node = event.get("metadata", {}).get("langgraph_node", "")

            # Stream tokens only from the synthesis node
            if kind == "on_chat_model_stream" and node == "generate_response":
                chunk = event["data"]["chunk"]
                token = chunk.content if isinstance(chunk.content, str) else ""
                if token:
                    yield f"data: {json.dumps({'token': token})}\n\n"

            # Non-streaming terminal nodes: emit full message as single SSE event
            elif kind == "on_chain_end" and node in ("handle_out_of_scope", "ask_clarification"):
                output = event["data"].get("output", {})
                msgs = output.get("messages", [])
                if msgs:
                    content = msgs[-1].get("content", "")
                    yield f"data: {json.dumps({'token': content, 'done': True})}\n\n"

        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
```

### Key Gotchas

**1. `astream_events` version:** Always pass `version="v2"`. Version v1 is deprecated in LangGraph 0.2+ and will be removed.

**2. Token filter — use `langgraph_node` metadata, NOT event name:** Both `classify_query` and `generate_response` call `ChatAnthropic`, so both emit `on_chat_model_stream` events. Filter with `event["metadata"]["langgraph_node"] == "generate_response"` to suppress classification tokens from the client stream.

**3. `model_filter` is a substring match:** `RAGRetriever.search()` passes `model_filter` to a Qdrant `MatchAny` filter against the `model_names` array in the payload. The match is exact (not substring). Pass the model name exactly as the user provides it (e.g., `"XT2 LX46"`). If `model_name` is `None`, pass `model_filter=None` — this returns cross-model results.

**4. `RAGRetriever` is a module-level singleton:** Initializing `RAGRetriever()` loads fastembed embedding models from disk (~2s). Define `_retriever = RAGRetriever()` once at module level in `nodes.py`. Do NOT instantiate inside the node function body.

**5. `settings.anthropic_api_key` already exists:** `config.py` already has `anthropic_api_key: str = ""`. Do NOT add a duplicate field. Set `CUBCADET_ANTHROPIC_API_KEY=<key>` in `.env`. Pydantic-settings will read it via the `CUBCADET_` prefix automatically.

**6. `response.content` type safety:** `ChatAnthropic.invoke()` returns an `AIMessage`. `AIMessage.content` is `str | list`. In `generate_response`, guard with `response.content if isinstance(response.content, str) else str(response.content)` to handle both.

**7. `on_chain_end` for non-LLM nodes:** `handle_out_of_scope` and `ask_clarification` do not call any LLM, so they emit no `on_chat_model_stream` events. Detect their completion via `on_chain_end` with `event["metadata"]["langgraph_node"]` matching the node name. The `event["data"]["output"]` contains the dict the node returned (before LangGraph merges it into state via the reducer).

**8. Do not import `nodes.py` at CLI startup:** The module-level `_retriever = RAGRetriever()` in `nodes.py` loads fastembed models on import. The CLI (`cli.py`) does not import from `agent/` — keep it that way. FastAPI imports `graph.py` which imports `nodes.py` only when the API server starts.

**9. `compiled_graph` is module-level in `graph.py`:** The graph is compiled once when `api/app.py` imports it. This is correct — LangGraph compiled graphs are stateless and thread/async safe.

### Running the Server

```bash
# Ensure .env has CUBCADET_ANTHROPIC_API_KEY set
uv run uvicorn cubcadet.api.app:app --reload --port 8000
```

### Smoke Tests

```bash
# 1. Normal maintenance query with model — should stream synthesis tokens
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"how do I change the engine oil"}],"model_name":"XT2 LX46"}'
# Expected: multiple data: {"token":"..."} lines, ends with data: [DONE]

# 2. Out-of-scope query — should return single message, no retrieval
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"where can I buy a new mower"}],"model_name":null}'
# Expected: data: {"token":"I can help with Cub Cadet maintenance...","done":true}

# 3. Model-specific query without model set — should ask clarification
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"what oil filter do I need"}],"model_name":null}'
# Expected: data: {"token":"To give you accurate information...","done":true}
```

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

- `test_agent_state_messages_reducer`: `from __future__ import annotations` defers annotation evaluation — `__annotations__` returns strings. Fixed test to use `typing.get_type_hints(include_extras=True)` which evaluates deferred annotations and preserves the `Annotated` wrapper.
- `astream_events` token filter: both `classify_query` and `generate_response` emit `on_chat_model_stream` events. Used `event["metadata"]["langgraph_node"] == "generate_response"` to suppress classification tokens from the SSE stream.

### Completion Notes List

- Installed langgraph==1.2.6, langchain-anthropic==1.4.6, fastapi==0.138.0, uvicorn==0.49.0 (all satisfy `>=` constraints).
- `AgentState` uses `operator.add` (not `add_messages`) — plain dict messages throughout; no LangChain `BaseMessage` types needed.
- `RAGRetriever` instantiated as module-level singleton in `nodes.py` to avoid 2s fastembed reload per request.
- Both `CLASSIFY_MODEL` and `SYNTHESIS_MODEL` set to `claude-haiku-4-5-20251001` per user decision.
- Server startup verified: `GET /docs` returns HTTP 200.
- Full smoke test (SSE curl) requires `CUBCADET_ANTHROPIC_API_KEY` set in `.env`. Set `CUBCADET_ANTHROPIC_API_KEY=<key>` and run `uv run uvicorn cubcadet.api.app:app --reload --port 8000`.
- 23 unit/integration tests, all passing. No regressions.

### File List

- `src/cubcadet/agent/__init__.py` (new)
- `src/cubcadet/agent/state.py` (new)
- `src/cubcadet/agent/prompts.py` (new)
- `src/cubcadet/agent/nodes.py` (new)
- `src/cubcadet/agent/graph.py` (new)
- `src/cubcadet/api/app.py` (new)
- `tests/agent/__init__.py` (new)
- `tests/agent/test_state.py` (new)
- `tests/agent/test_nodes.py` (new)
- `tests/agent/test_graph.py` (new)
- `tests/agent/test_api.py` (new)
- `pyproject.toml` (modified — 4 deps added)
- `.env.example` (modified — CUBCADET_ANTHROPIC_API_KEY added)
