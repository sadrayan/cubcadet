"""Tests for cubcadet.ui.app.respond() SSE streaming function."""
import json
from unittest.mock import MagicMock, patch

# Pre-import so patch("cubcadet.ui.app.httpx.Client") can resolve the module path
import cubcadet.ui.app  # noqa: F401
from cubcadet.ui.app import build_ui, respond


def _make_sse_client(lines: list[str]):
    """Build a nested mock: httpx.Client().__enter__().stream().__enter__().iter_lines()"""
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.iter_lines = MagicMock(return_value=iter(lines))

    stream_ctx = MagicMock()
    stream_ctx.__enter__ = MagicMock(return_value=mock_resp)
    stream_ctx.__exit__ = MagicMock(return_value=False)

    mock_client = MagicMock()
    mock_client.stream = MagicMock(return_value=stream_ctx)

    client_ctx = MagicMock()
    client_ctx.__enter__ = MagicMock(return_value=mock_client)
    client_ctx.__exit__ = MagicMock(return_value=False)

    return client_ctx


def test_respond_yields_accumulated_tokens():
    """respond() yields (partial_text, thread_id) tuples that accumulate token by token."""
    sse_lines = [
        f"data: {json.dumps({'token': tok})}"
        for tok in ["Change ", "the oil ", "every 50h."]
    ] + ["data: [DONE]"]

    with patch("cubcadet.ui.app.httpx.Client", return_value=_make_sse_client(sse_lines)):
        results = list(respond("how do I change oil", [], "Z2 42S", None))

    texts = [text for text, _ in results]
    assert texts == [
        "Change ",
        "Change the oil ",
        "Change the oil every 50h.",
    ]


def test_respond_ignores_non_data_lines():
    """respond() skips blank lines and SSE comment lines."""
    sse_lines = [
        "",
        ": keep-alive",
        f"data: {json.dumps({'token': 'Hello'})}",
        "data: [DONE]",
    ]

    with patch("cubcadet.ui.app.httpx.Client", return_value=_make_sse_client(sse_lines)):
        results = list(respond("hi", [], "", None))

    texts = [text for text, _ in results]
    assert texts == ["Hello"]


def test_respond_handles_connect_error():
    """respond() yields a user-friendly error on ConnectError."""
    import httpx

    client_ctx = MagicMock()
    client_ctx.__enter__ = MagicMock(side_effect=httpx.ConnectError("refused"))
    client_ctx.__exit__ = MagicMock(return_value=False)

    with patch("cubcadet.ui.app.httpx.Client", return_value=client_ctx):
        results = list(respond("hi", [], "Z2 42S", None))

    assert len(results) == 1
    text, _ = results[0]
    assert "Cannot connect" in text


def test_respond_builds_messages_with_history():
    """respond() includes history turns and thread_id in the POST payload."""
    captured: list[dict] = []

    def _fake_stream(method, url, json=None, **kwargs):
        captured.append(json)
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.iter_lines = MagicMock(return_value=iter(["data: [DONE]"]))
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=resp)
        ctx.__exit__ = MagicMock(return_value=False)
        return ctx

    mock_client = MagicMock()
    mock_client.stream = _fake_stream
    client_ctx = MagicMock()
    client_ctx.__enter__ = MagicMock(return_value=mock_client)
    client_ctx.__exit__ = MagicMock(return_value=False)

    with patch("cubcadet.ui.app.httpx.Client", return_value=client_ctx):
        history = [["What oil?", "Use SAE 30."]]
        list(respond("How often?", history, "Z2 42S", None))

    assert len(captured) == 1
    msgs = captured[0]["messages"]
    assert msgs[0] == {"role": "user", "content": "What oil?"}
    assert msgs[1] == {"role": "assistant", "content": "Use SAE 30."}
    assert msgs[2] == {"role": "user", "content": "How often?"}
    assert captured[0]["model_name"] == "Z2 42S"
    assert captured[0]["thread_id"] is None


def test_respond_empty_model_name_sends_none():
    """respond() converts blank model_name to None in payload."""
    captured: list[dict] = []

    def _fake_stream(method, url, json=None, **kwargs):
        captured.append(json)
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.iter_lines = MagicMock(return_value=iter(["data: [DONE]"]))
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=resp)
        ctx.__exit__ = MagicMock(return_value=False)
        return ctx

    mock_client = MagicMock()
    mock_client.stream = _fake_stream
    client_ctx = MagicMock()
    client_ctx.__enter__ = MagicMock(return_value=mock_client)
    client_ctx.__exit__ = MagicMock(return_value=False)

    with patch("cubcadet.ui.app.httpx.Client", return_value=client_ctx):
        list(respond("hi", [], "   ", None))

    assert captured[0]["model_name"] is None


def test_respond_captures_thread_id_from_sse():
    """respond() reads thread_id from SSE event and propagates it in subsequent yields."""
    sse_lines = [
        f"data: {json.dumps({'thread_id': 'abc-123'})}",
        f"data: {json.dumps({'token': 'Hello'})}",
        "data: [DONE]",
    ]

    with patch("cubcadet.ui.app.httpx.Client", return_value=_make_sse_client(sse_lines)):
        results = list(respond("hi", [], "Z2 42S", None))

    assert len(results) == 1
    text, thread_id = results[0]
    assert text == "Hello"
    assert thread_id == "abc-123"


def test_build_ui_returns_blocks():
    """build_ui() returns a gr.Blocks instance without raising."""
    import gradio as gr

    demo = build_ui()
    assert isinstance(demo, gr.Blocks)
