---
baseline_commit: NO_VCS
---

# Story 3.3: Session Context

Status: done

## Story

As a Cub Cadet equipment owner,
I want the assistant to remember my equipment model and our full conversation within a session,
so that I never need to re-state my model or repeat context when asking follow-up questions.

## Acceptance Criteria

1. The Gradio UI stores the equipment model name in `gr.State`; once set it persists for every subsequent message in the session without the user re-entering it.
2. The `respond()` function in `ui/app.py` builds a full `messages` list from `history` before appending the current message — every API call carries the complete conversation context.
3. `model_name` is passed alongside `messages` in every `POST /chat` payload.
4. `AgentState.messages` is typed `Annotated[list[dict], operator.add]` so LangGraph appends turns rather than replacing them.
5. The `classify_query` node receives `model_name` from state and uses it to scope the query and decide whether clarification is needed.

## Tasks / Subtasks

- [x] `gr.State` for model name wired through `_user_turn` and `_bot_turn` in `ui/app.py`
- [x] `respond()` reconstructs full message history from Gradio `history` pairs before each API call
- [x] `ChatRequest` in `api/app.py` accepts `messages: list[Message]` and `model_name: str | None`
- [x] `AgentState` uses `operator.add` reducer on `messages` field
- [x] `classify_query` node reads `model_name` from state

## Dev Notes

Implemented as part of story 3-2 (Gradio Chat UI). No separate code was needed — the multi-turn history and model persistence were designed into the UI and agent state from the start.
