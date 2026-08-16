---
baseline_commit: NO_VCS
---

# Story 3.2: Gradio Chat UI

Status: done

## Story

As a Cub Cadet equipment owner,
I want a dark-themed chat interface with my equipment model remembered for the session,
so that I can ask maintenance and troubleshooting questions and receive streamed, grounded answers without re-entering my model each time.

## Acceptance Criteria

1. `src/cubcadet/ui/app.py` defines a `build_ui() -> gr.Blocks` function and a `__main__` block that launches the app on port 7860.
2. The UI has a model input row (Textbox + "Set Model" button) above the chatbot; setting the model persists it in `gr.State` for all subsequent messages in the session.
3. A model status line below the input row reads **"Model: {name}"** when set, or "_No model set — answers will cover all models_" when not set.
4. The chatbot component displays scrollable conversation history with user and assistant turns visually distinct.
5. Three quick-start chip buttons appear below the chatbot: **"How do I change my oil?"**, **"My mower won't start"**, **"Show maintenance schedule"**. Clicking a chip populates the message input box.
6. The `respond()` function streams tokens from `POST {settings.api_base_url}/chat` via `httpx` SSE; the chatbot updates token-by-token as they arrive.
7. `data: {"token": "...", "done": true}` events (out-of-scope / clarification responses) are handled identically to streaming — the full message appears as a single non-streamed reply.
8. If the backend is unreachable, `respond()` yields a clear error message starting with "⚠️" instead of crashing.
9. Dark/yellow Cub Cadet theme applied via custom CSS: background `#1A1A1A`, surface `#242424`, primary accent `#F5B800`, user chat bubbles yellow with dark text, assistant bubbles dark surface with light text.
10. `gradio>=4.0,<5.0` added to `pyproject.toml`. `httpx>=0.27` already present — do NOT add it again.
11. `CUBCADET_API_BASE_URL=http://localhost:8000` added to `.env.example` and `api_base_url: str` field added to `Settings` in `config.py`.
12. `uv run python src/cubcadet/ui/app.py` launches the UI at `http://localhost:7860` and a UJ-1 flow (set model → ask oil-change question → receive streamed grounded answer with citation) completes without errors.

## Tasks / Subtasks

- [x] Add `gradio>=4.0,<5.0` to `pyproject.toml` and run `uv sync`
- [x] Add `api_base_url: str = "http://localhost:8000"` field to `Settings` in `src/cubcadet/config.py`
- [x] Add `CUBCADET_API_BASE_URL=http://localhost:8000` to `.env.example` (and `.env`)
- [x] Create `src/cubcadet/ui/app.py` — `respond()` generator + `build_ui()` + `__main__` launch
- [x] Write unit tests in `tests/ui/test_respond.py` covering SSE parsing, error handling, history formatting
- [ ] Manual UJ-1 smoke test: launch UI + API server, set model, ask "how do I change my oil", verify streamed response with citation

## Dev Notes

### What Already Exists — Do NOT Break

| File | Role | Constraint |
|------|------|------------|
| `src/cubcadet/config.py` | Pydantic `Settings` with `env_prefix="CUBCADET_"` | Add `api_base_url` field only. Do NOT rename or remove any existing field. |
| `src/cubcadet/api/app.py` | FastAPI backend — `POST /chat` SSE endpoint | Do not modify. UI calls this as an external HTTP service. |
| `src/cubcadet/ui/__init__.py` | Empty module marker | Leave empty. Do NOT add imports here. |
| `src/cubcadet/agent/` | All agent modules | Do not import or reference from UI. UI only calls the HTTP API. |
| `tests/agent/` | 23 existing tests | Must remain green after changes to `config.py`. |

### Backend API Contract (story 3-1 output — treat as read-only)

**Endpoint:** `POST {api_base_url}/chat`

**Request body:**
```json
{
  "messages": [{"role": "user", "content": "how do I change the oil"}],
  "model_name": "Z2 42S"
}
```
`model_name` is `null` when no model is set.

**SSE response format:**
```
data: {"token": "Here is how"}\n\n
data: {"token": " to change the oil"}\n\n
data: {"token": " [769-27092, p.25]."}\n\n
data: [DONE]\n\n
```

Non-streaming terminal nodes (out-of-scope, clarification) emit a single event with `done: true`:
```
data: {"token": "I can help with maintenance...", "done": true}\n\n
data: [DONE]\n\n
```
Both formats must be handled the same way in `respond()` — just accumulate `token` and yield.

### File Structure

**New files:**
```
src/cubcadet/ui/app.py          ← respond() + build_ui() + __main__
tests/ui/__init__.py            ← empty
tests/ui/test_respond.py        ← unit tests for respond()
```

**Modified files:**
```
pyproject.toml                  ← gradio dep
.env.example                    ← CUBCADET_API_BASE_URL
.env                            ← CUBCADET_API_BASE_URL (same value)
src/cubcadet/config.py          ← api_base_url field
```

### `src/cubcadet/config.py` — Change Required

Add one field after `anthropic_api_key`:
```python
anthropic_api_key: str = ""
api_base_url: str = "http://localhost:8000"   # ← add this line
```

No other changes to `config.py`.

### `src/cubcadet/ui/app.py` — Full Implementation

```python
from __future__ import annotations

import json

import gradio as gr
import httpx

from cubcadet.config import settings

QUICK_STARTS = [
    "How do I change my oil?",
    "My mower won't start",
    "Show maintenance schedule",
]

# Cub Cadet dark/yellow theme CSS
_CSS = """
body, .gradio-container { background-color: #1A1A1A !important; color: #EEEEEE !important; }
.contain, .gap { background-color: #1A1A1A !important; }
/* User bubble — yellow */
.message.user .bubble-wrap { background: #F5B800 !important; color: #1A1A1A !important; font-weight: 500; }
/* Assistant bubble — dark surface */
.message.bot .bubble-wrap { background: #242424 !important; color: #EEEEEE !important; }
/* Primary buttons */
button.primary, #submit-btn { background: #F5B800 !important; color: #1A1A1A !important; border: none !important; font-weight: 700 !important; }
button.primary:hover, #submit-btn:hover { background: #FFCC00 !important; }
/* Text inputs */
input[type="text"], textarea { background: #242424 !important; color: #EEEEEE !important; border-color: #444444 !important; }
/* Quick-start chip buttons */
.chip { background: #242424 !important; color: #F5B800 !important; border: 1px solid #F5B800 !important;
        border-radius: 16px !important; padding: 4px 14px !important; font-size: 0.85em !important; }
.chip:hover { background: #F5B800 !important; color: #1A1A1A !important; }
/* Label text */
label span { color: #CCCCCC !important; }
/* Chatbot area */
.chatbot { background: #1A1A1A !important; }
"""


def respond(
    message: str,
    history: list[list[str | None]],
    model_name: str,
) -> gr.Generator:
    """
    Stream a response from the FastAPI backend.

    Converts Gradio history (list of [user, assistant] pairs) to the API
    message format, streams SSE tokens, and yields partial responses.
    """
    messages: list[dict] = []
    for human, assistant in history:
        messages.append({"role": "user", "content": human})
        if assistant:
            messages.append({"role": "assistant", "content": assistant})
    messages.append({"role": "user", "content": message})

    payload = {
        "messages": messages,
        "model_name": model_name.strip() or None,
    }

    partial = ""
    try:
        with httpx.Client(timeout=60.0) as client:
            with client.stream("POST", f"{settings.api_base_url}/chat", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                        partial += obj.get("token", "")
                        yield partial
                    except json.JSONDecodeError:
                        continue
    except httpx.ConnectError:
        yield (
            "⚠️ Cannot connect to the AI backend. "
            "Ensure the API server is running: `uv run uvicorn cubcadet.api.app:app --port 8000`"
        )
    except httpx.HTTPStatusError as exc:
        yield f"⚠️ Backend error {exc.response.status_code}: {exc.response.text[:200]}"
    except Exception as exc:
        yield f"⚠️ Unexpected error: {exc}"


def build_ui() -> gr.Blocks:
    with gr.Blocks(css=_CSS, title="Cub Cadet AI Maintenance Assistant") as demo:

        gr.Markdown(
            "# Cub Cadet AI Maintenance Assistant\n"
            "Ask anything about maintenance, troubleshooting, or specifications for your Cub Cadet equipment."
        )

        # ── Equipment model row ──────────────────────────────────────────────
        with gr.Row():
            model_input = gr.Textbox(
                label="Your Equipment Model",
                placeholder="e.g. Z2 42S, XT2 LX46, CC30",
                scale=4,
            )
            set_btn = gr.Button("Set Model", variant="primary", scale=1)

        model_status = gr.Markdown("_No model set — answers will cover all models_")
        model_state = gr.State("")

        # ── Chatbot ──────────────────────────────────────────────────────────
        chatbot = gr.Chatbot(height=480, show_label=False, bubble_full_width=False)

        # ── Quick-start chips ────────────────────────────────────────────────
        with gr.Row():
            chip_btns = [
                gr.Button(text, elem_classes=["chip"], scale=1)
                for text in QUICK_STARTS
            ]

        # ── Message input ────────────────────────────────────────────────────
        with gr.Row():
            msg_box = gr.Textbox(
                placeholder="Ask about maintenance, troubleshooting, or specs...",
                show_label=False,
                scale=8,
                container=False,
            )
            send_btn = gr.Button("Send", variant="primary", scale=1, elem_id="submit-btn")

        # ── Event: set model ─────────────────────────────────────────────────
        def _set_model(name: str) -> tuple[str, str]:
            cleaned = name.strip()
            status = (
                f"**Model:** {cleaned}"
                if cleaned
                else "_No model set — answers will cover all models_"
            )
            return cleaned, status

        set_btn.click(_set_model, inputs=model_input, outputs=[model_state, model_status])
        model_input.submit(_set_model, inputs=model_input, outputs=[model_state, model_status])

        # ── Event: quick-start chips ─────────────────────────────────────────
        for btn, text in zip(chip_btns, QUICK_STARTS):
            btn.click(fn=lambda t=text: t, outputs=msg_box)

        # ── Event: send message ──────────────────────────────────────────────
        def _user_turn(
            message: str, history: list
        ) -> tuple[str, list]:
            """Append user message to history; clear input."""
            return "", history + [[message, None]]

        def _bot_turn(history: list, model: str) -> gr.Generator:
            """Stream assistant reply into the last history slot."""
            message = history[-1][0]
            history[-1][1] = ""
            for partial in respond(message, history[:-1], model):
                history[-1][1] = partial
                yield history

        submit = (
            msg_box.submit(
                _user_turn, inputs=[msg_box, chatbot], outputs=[msg_box, chatbot]
            ).then(
                _bot_turn, inputs=[chatbot, model_state], outputs=chatbot
            )
        )
        send_btn.click(
            _user_turn, inputs=[msg_box, chatbot], outputs=[msg_box, chatbot]
        ).then(
            _bot_turn, inputs=[chatbot, model_state], outputs=chatbot
        )

    return demo


if __name__ == "__main__":
    build_ui().launch(
        server_name="0.0.0.0",
        server_port=7860,
        show_api=False,
    )
```

### Key Gotchas

**1. Gradio history format (v4.x):** `history` in `respond()` is `list[list[str | None]]` — each element is `[user_msg, assistant_msg]`. The last element during streaming has `assistant_msg = ""` (set in `_bot_turn`). Convert to API format manually as shown.

**2. `_bot_turn` mutates history in place:** Gradio expects the generator to yield the *full* updated history list on each token, not just the new token. The pattern `history[-1][1] = partial; yield history` is correct — do not yield only the token string.

**3. Chip buttons before `msg_box` in layout:** Chip buttons are created before `msg_box` in the code so they appear above the input visually. This is fine — Gradio event handlers are registered after all components are created, so `msg_box` can be referenced as an output even though it's defined later in the code.

**4. `gradio>=4.0,<5.0` — do NOT use 5.x:** Gradio 5 changed the default history format for `gr.Chatbot` to `list[dict]`. The `list[list]` format used here is the v4 API. Pin to `<5.0` to prevent accidental upgrade from breaking the history handling.

**5. `httpx` timeout:** Use `timeout=60.0` seconds. Synthesis can take 5–15s depending on context size. A shorter timeout will cause premature connection drops.

**6. `settings.api_base_url`:** Read from `CUBCADET_API_BASE_URL` env var (prefix applied automatically by pydantic-settings). Default is `http://localhost:8000`. Do NOT hardcode the URL in the UI code.

**7. `bubble_full_width=False` on Chatbot:** Keeps bubbles sized to content rather than stretching full width — better for the dark theme aesthetic.

**8. Running both servers:** For UJ-1 smoke test, both servers must be running simultaneously:
```bash
# Terminal 1 — API
uv run uvicorn cubcadet.api.app:app --port 8000

# Terminal 2 — UI
uv run python src/cubcadet/ui/app.py
```

### Testing Approach

Test `respond()` in isolation by mocking `httpx.Client`. Do NOT attempt to test Gradio components directly — Gradio has no lightweight unit-test harness. The `_user_turn` and `_bot_turn` helpers are pure functions that can be imported and tested without Gradio.

```python
# tests/ui/test_respond.py
from unittest.mock import MagicMock, patch
```

Test cases:
1. **Streaming tokens** — mock SSE lines → verify partial yields accumulate correctly
2. **`done: true` single message** — single `data: {..., "done": true}` line → single yield
3. **`[DONE]` terminator** — verify iteration stops after `[DONE]`
4. **Connect error** — `httpx.ConnectError` → yields `⚠️ Cannot connect...`
5. **HTTP error** — `httpx.HTTPStatusError` → yields `⚠️ Backend error...`
6. **History formatting** — verify `messages` payload includes correct role/content from history
7. **Empty model_name** — `model_name=""` → `payload["model_name"]` is `None`
8. **`_user_turn`** — verify returns `("", history + [[msg, None]])`

### Running the UI

```bash
# Ensure API server is running first:
uv run uvicorn cubcadet.api.app:app --port 8000

# Then launch UI:
uv run python src/cubcadet/ui/app.py
# → http://localhost:7860
```

### UJ-1 Manual Smoke Test (exit criterion)

1. Open `http://localhost:7860`
2. Type `Z2 42S` in the model input → click "Set Model" → confirm status reads **Model: Z2 42S**
3. Click chip **"How do I change my oil?"** — input box populates
4. Click **Send** (or press Enter)
5. Verify: assistant reply streams token-by-token, contains a citation `[769-xxxxx, p.XX]`, no error messages
6. Type a follow-up: `"How often should I change it?"` → Send
7. Verify: context preserved (model still Z2 42S), answer is grounded

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

- **huggingface_hub incompatibility**: Gradio 4.44.1 uses `HfFolder` from `huggingface_hub`, which was removed in v1.0. Fixed by adding `huggingface_hub>=0.20,<1.0` constraint to `pyproject.toml` (resolved to 0.36.2). fastembed requires `>=0.20,<2.0` so constraint is compatible.
- **Patch path resolution in tests**: `patch("cubcadet.ui.app.httpx.Client")` requires `cubcadet.ui.app` to be in `sys.modules` before the `with patch(...)` context is entered. Fixed by adding top-level `import cubcadet.ui.app` in the test file.

### Completion Notes List

- All 29 tests pass (23 existing agent tests + 6 new UI tests) — zero regressions
- `huggingface_hub` pinned to `<1.0` to fix Gradio 4.x `HfFolder` import error
- UJ-1 smoke test pending manual run by user

### File List

- `src/cubcadet/ui/app.py` — created
- `tests/ui/__init__.py` — created (empty)
- `tests/ui/test_respond.py` — created (6 tests)
- `pyproject.toml` — added `gradio>=4.0,<5.0` and `huggingface_hub>=0.20,<1.0`
- `src/cubcadet/config.py` — added `api_base_url` field
- `.env.example` — added `CUBCADET_API_BASE_URL`
- `.env` — added `CUBCADET_API_BASE_URL`
