"""Tests for the FastAPI /chat endpoint (graph mocked)."""
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from cubcadet.api.app import app

client = TestClient(app)


def _sse_lines(response_text: str) -> list[dict]:
    """Parse SSE data lines into dicts."""
    results = []
    for line in response_text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            results.append(json.loads(line[6:]))
    return results


async def _mock_stream_synthesis(*args, **kwargs):
    """Async generator simulating generate_response token stream."""
    from unittest.mock import MagicMock
    from langchain_core.messages import AIMessageChunk

    # Simulate on_chat_model_stream events from generate_response node
    for token in ["Change ", "the oil ", "every 50 hours."]:
        chunk = MagicMock()
        chunk.content = token
        yield {
            "event": "on_chat_model_stream",
            "metadata": {"langgraph_node": "generate_response"},
            "data": {"chunk": chunk},
            "name": "ChatAnthropic",
        }

    # Simulate final chain end
    yield {
        "event": "on_chain_end",
        "metadata": {"langgraph_node": "generate_response"},
        "data": {"output": {}},
        "name": "generate_response",
    }


async def _mock_stream_out_of_scope(*args, **kwargs):
    yield {
        "event": "on_chain_end",
        "metadata": {"langgraph_node": "handle_out_of_scope"},
        "data": {"output": {"messages": [{"role": "assistant", "content": "I can help with maintenance."}]}},
        "name": "handle_out_of_scope",
    }


async def _mock_stream_clarification(*args, **kwargs):
    yield {
        "event": "on_chain_end",
        "metadata": {"langgraph_node": "ask_clarification"},
        "data": {"output": {"messages": [{"role": "assistant", "content": "Which model do you have?"}]}},
        "name": "ask_clarification",
    }


def test_chat_endpoint_exists():
    """POST /chat endpoint is registered."""
    routes = [r.path for r in app.routes]
    assert "/chat" in routes


def test_chat_returns_sse_content_type():
    with patch("cubcadet.api.app.compiled_graph") as mock_graph:
        mock_graph.astream_events = _mock_stream_synthesis
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "how do I change oil"}], "model_name": "XT2 LX46"},
        )
    assert "text/event-stream" in response.headers["content-type"]


def test_chat_streams_synthesis_tokens():
    with patch("cubcadet.api.app.compiled_graph") as mock_graph:
        mock_graph.astream_events = _mock_stream_synthesis
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "how do I change oil"}], "model_name": "XT2 LX46"},
        )

    lines = _sse_lines(response.text)
    tokens = [l["token"] for l in lines if "token" in l]
    assert len(tokens) == 3
    assert "".join(tokens) == "Change the oil every 50 hours."
    assert response.text.strip().endswith("[DONE]")


def test_chat_out_of_scope_emits_done_true():
    with patch("cubcadet.api.app.compiled_graph") as mock_graph:
        mock_graph.astream_events = _mock_stream_out_of_scope
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "where can I buy a mower"}], "model_name": None},
        )

    lines = _sse_lines(response.text)
    assert len(lines) == 1
    assert lines[0]["done"] is True
    assert "maintenance" in lines[0]["token"]


def test_chat_clarification_emits_done_true():
    with patch("cubcadet.api.app.compiled_graph") as mock_graph:
        mock_graph.astream_events = _mock_stream_clarification
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "what oil filter do I need"}], "model_name": None},
        )

    lines = _sse_lines(response.text)
    assert len(lines) == 1
    assert lines[0]["done"] is True
    assert "model" in lines[0]["token"].lower()


def test_chat_request_model_name_optional():
    """model_name defaults to None when not provided."""
    with patch("cubcadet.api.app.compiled_graph") as mock_graph:
        mock_graph.astream_events = _mock_stream_out_of_scope
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "test"}]},
        )
    assert response.status_code == 200
