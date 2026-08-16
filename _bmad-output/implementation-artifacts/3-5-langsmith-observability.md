---
baseline_commit: NO_VCS
---

# Story 3.5: LangSmith Observability

Status: done

## Story

As a developer,
I want LangGraph runs automatically traced in LangSmith,
so that I can inspect node-by-node inputs/outputs, token usage, and latency without adding manual instrumentation.

## Acceptance Criteria

1. `langsmith>=0.8.5` is listed in `pyproject.toml` dependencies and resolved in `uv.lock`.
2. `.env.example` contains the four LangSmith env vars: `LANGCHAIN_TRACING_V2`, `LANGCHAIN_ENDPOINT`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT` — each with a placeholder value and a comment indicating they are optional.
3. Setting `LANGCHAIN_TRACING_V2=true` in `.env` (or the shell) causes every `compiled_graph.invoke()` / `astream()` call to appear as a traced run in the configured LangSmith project, with no other code changes required.
4. No `CUBCADET_` prefix is used for LangSmith vars — they are read directly by the `langsmith`/`langchain` libraries from the environment.
5. `LANGCHAIN_TRACING_V2=false` (default in `.env.example`) means the app runs normally with zero LangSmith overhead when no key is configured.

## Tasks / Subtasks

- [x] `uv add langsmith` — adds `langsmith>=0.8.5` to `pyproject.toml` and updates `uv.lock`
- [x] Add LangSmith env vars block to `.env.example` with comments
- [ ] Developer smoke test: set `LANGCHAIN_TRACING_V2=true` + valid `LANGCHAIN_API_KEY`, run the Gradio UI, ask a question, confirm the run appears in smith.langchain.com under the `cubcadet` project

## Dev Notes

LangSmith auto-instruments LangGraph via the `LANGCHAIN_TRACING_V2` env var — no explicit `with tracing_v2_enabled()` wrapper or callback additions are needed. The `compiled_graph` in `src/cubcadet/agent/graph.py` is already compatible.

The LangSmith env vars intentionally bypass `pydantic-settings` (`env_prefix="CUBCADET_"`): they are standard LangChain convention and must remain un-prefixed.

Each traced run shows: full graph path taken, per-node inputs/outputs, token counts per Claude API call, and end-to-end latency. Useful for tuning the classify → retrieve → generate pipeline.
