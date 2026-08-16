import json

import gradio as gr
import gradio_client.utils as _gc_utils
import httpx

from cubcadet.config import settings

# Gradio 4.44.1 bug: get_type() and _json_schema_to_python_type() crash when
# schema is a JSON boolean (True/False). gr.State and gr.Chatbot produce these.
# Patch both entry points to return "Any" for boolean schemas.
_orig_get_type = _gc_utils.get_type
_orig_j2p = _gc_utils._json_schema_to_python_type

def _safe_get_type(schema):
    if isinstance(schema, bool):
        return "Any"
    return _orig_get_type(schema)

def _safe_j2p(schema, defs):
    if isinstance(schema, bool):
        return "Any"
    return _orig_j2p(schema, defs)

_gc_utils.get_type = _safe_get_type
_gc_utils._json_schema_to_python_type = _safe_j2p

QUICK_STARTS = [
    "How do I change my oil?",
    "My mower won't start",
    "Show maintenance schedule",
]

_CSS = """
body, .gradio-container { background-color: #1A1A1A !important; color: #EEEEEE !important; }
.contain, .gap { background-color: #1A1A1A !important; }
.message.user .bubble-wrap { background: #F5B800 !important; color: #1A1A1A !important; font-weight: 500; }
.message.bot .bubble-wrap { background: #242424 !important; color: #EEEEEE !important; }
button.primary, #submit-btn { background: #F5B800 !important; color: #1A1A1A !important; border: none !important; font-weight: 700 !important; }
button.primary:hover, #submit-btn:hover { background: #FFCC00 !important; }
input[type="text"], textarea { background: #242424 !important; color: #EEEEEE !important; border-color: #444444 !important; }
.chip { background: #242424 !important; color: #F5B800 !important; border: 1px solid #F5B800 !important;
        border-radius: 16px !important; padding: 4px 14px !important; font-size: 0.85em !important; }
.chip:hover { background: #F5B800 !important; color: #1A1A1A !important; }
label span { color: #CCCCCC !important; }
.chatbot { background: #1A1A1A !important; }
"""


def _fetch_models() -> list[str]:
    """Load model list from the API. Returns empty list if the API is unreachable."""
    try:
        resp = httpx.get(f"{settings.api_base_url}/models", timeout=5.0)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return []


def respond(message, history, model_name, thread_id):
    """Stream a response from the FastAPI backend. Yields (partial_text, thread_id) tuples."""
    messages = []
    for human, assistant in history:
        messages.append({"role": "user", "content": human})
        if assistant:
            messages.append({"role": "assistant", "content": assistant})
    messages.append({"role": "user", "content": message})

    payload = {
        "messages": messages,
        "model_name": model_name.strip() or None,
        "thread_id": thread_id or None,
    }

    partial = ""
    current_thread_id = thread_id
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
                        if "thread_id" in obj:
                            current_thread_id = obj["thread_id"]
                            continue
                        partial += obj.get("token", "")
                        yield partial, current_thread_id
                    except json.JSONDecodeError:
                        continue
    except httpx.ConnectError:
        yield (
            "⚠️ Cannot connect to the AI backend. "
            "Ensure the API server is running: "
            "`uv run uvicorn cubcadet.api.app:app --port 8000`",
            current_thread_id,
        )
    except httpx.HTTPStatusError as exc:
        yield f"⚠️ Backend error {exc.response.status_code}: {exc.response.text[:200]}", current_thread_id
    except Exception as exc:
        yield f"⚠️ Unexpected error: {exc}", current_thread_id


def build_ui(models: list[str] | None = None):
    if models is None:
        models = _fetch_models()

    with gr.Blocks(css=_CSS, title="Cub Cadet AI Maintenance Assistant") as demo:

        gr.Markdown(
            "# Cub Cadet AI Maintenance Assistant\n"
            "Ask anything about maintenance, troubleshooting, or specifications "
            "for your Cub Cadet equipment."
        )

        # ── Equipment model dropdown ─────────────────────────────────────────
        model_dropdown = gr.Dropdown(
            choices=models,
            label="Your Equipment Model",
            value=None,
            scale=4,
        )

        model_status = gr.Markdown("_No model set — answers will cover all models_")
        model_state = gr.State("")

        # ── Thread state (persists across troubleshooting turns) ─────────────
        thread_id_state = gr.State(None)

        # ── Chatbot ──────────────────────────────────────────────────────────
        chatbot = gr.Chatbot(height=480, show_label=False, bubble_full_width=False)

        # ── Message input ────────────────────────────────────────────────────
        with gr.Row():
            msg_box = gr.Textbox(
                placeholder="Ask about maintenance, troubleshooting, or specs...",
                show_label=False,
                scale=8,
                container=False,
            )
            send_btn = gr.Button("Send", variant="primary", scale=1, elem_id="submit-btn")
            clear_btn = gr.Button("New Conversation", scale=1)

        # ── Quick-start chips ─────────────────────────────────────────────────
        with gr.Row():
            chip_btns = [
                gr.Button(text, elem_classes=["chip"], scale=1)
                for text in QUICK_STARTS
            ]

        # ── Event: refresh dropdown on page load ─────────────────────────────
        def _load_models():
            return gr.Dropdown(choices=_fetch_models(), value=None)

        demo.load(_load_models, outputs=model_dropdown)

        # ── Event: model dropdown change ─────────────────────────────────────
        def _set_model(name):
            cleaned = name or ""
            status = (
                f"**Model:** {cleaned}"
                if cleaned
                else "_No model set — answers will cover all models_"
            )
            return cleaned, status

        model_dropdown.change(_set_model, inputs=model_dropdown, outputs=[model_state, model_status])

        # ── Event: quick-start chips ─────────────────────────────────────────
        for btn, text in zip(chip_btns, QUICK_STARTS):
            btn.click(fn=lambda t=text: t, outputs=msg_box)

        # ── Event: send message ──────────────────────────────────────────────
        def _user_turn(message, history):
            return "", history + [[message, None]]

        def _bot_turn(history, model, thread_id):
            message = history[-1][0]
            history[-1][1] = ""
            current_thread_id = thread_id
            for partial, current_thread_id in respond(message, history[:-1], model, thread_id):
                history[-1][1] = partial
                yield history, current_thread_id

        msg_box.submit(
            _user_turn, inputs=[msg_box, chatbot], outputs=[msg_box, chatbot]
        ).then(
            _bot_turn, inputs=[chatbot, model_state, thread_id_state], outputs=[chatbot, thread_id_state]
        )
        send_btn.click(
            _user_turn, inputs=[msg_box, chatbot], outputs=[msg_box, chatbot]
        ).then(
            _bot_turn, inputs=[chatbot, model_state, thread_id_state], outputs=[chatbot, thread_id_state]
        )

        # ── Event: new conversation ──────────────────────────────────────────
        clear_btn.click(
            fn=lambda: ([], None),
            outputs=[chatbot, thread_id_state],
        )

    return demo


if __name__ == "__main__":
    build_ui().launch(
        server_name=settings.ui_host,
        server_port=7860,
        show_api=False,
    )
