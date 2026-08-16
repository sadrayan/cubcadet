"""Unit tests for agent node functions (LLM calls mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from cubcadet.agent.prompts import CLARIFICATION_MSG, OUT_OF_SCOPE_MSG
from cubcadet.agent.state import AgentState, QueryClassification


def _make_state(**overrides) -> AgentState:
    base: AgentState = {
        "messages": [{"role": "user", "content": "how do I change the oil"}],
        "model_name": "XT2 LX46",
        "query_type": None,
        "retrieved_chunks": [],
        "needs_clarification": False,
        "answer_text": None,
        "citation_index": None,
        "recommended_accessories": [],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# handle_out_of_scope
# ---------------------------------------------------------------------------

def test_handle_out_of_scope_returns_static_message():
    from cubcadet.agent.nodes import handle_out_of_scope

    result = handle_out_of_scope(_make_state())
    assert result["messages"] == [{"role": "assistant", "content": OUT_OF_SCOPE_MSG}]


def test_handle_out_of_scope_no_llm_call():
    """handle_out_of_scope must not call any LLM."""
    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        from cubcadet.agent.nodes import handle_out_of_scope
        handle_out_of_scope(_make_state())
        mock_cls.assert_not_called()


# ---------------------------------------------------------------------------
# ask_clarification
# ---------------------------------------------------------------------------

def test_ask_clarification_returns_static_message():
    from cubcadet.agent.nodes import ask_clarification

    result = ask_clarification(_make_state())
    assert result["messages"] == [{"role": "assistant", "content": CLARIFICATION_MSG}]


def test_ask_clarification_no_llm_call():
    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        from cubcadet.agent.nodes import ask_clarification
        ask_clarification(_make_state())
        mock_cls.assert_not_called()


# ---------------------------------------------------------------------------
# retrieve_context
# ---------------------------------------------------------------------------

def test_retrieve_context_calls_retriever_with_model_filter():
    from cubcadet.agent import nodes

    mock_result = MagicMock()
    mock_result.text = "Change oil every 50 hours."
    mock_result.section = "Maintenance"
    mock_result.source_pdf = "769-12345"
    mock_result.page_start = 14
    mock_result.model_names = ["XT2 LX46"]

    with patch.object(nodes._retriever, "search", return_value=[mock_result]) as mock_search:
        result = nodes.retrieve_context(_make_state(model_name="XT2 LX46"))

    mock_search.assert_called_once_with(
        "how do I change the oil", top_k=5, model_filter="XT2 LX46"
    )
    assert len(result["retrieved_chunks"]) == 1
    chunk = result["retrieved_chunks"][0]
    assert chunk["text"] == "Change oil every 50 hours."
    assert chunk["source_pdf"] == "769-12345"
    assert chunk["page_start"] == 14


def test_retrieve_context_passes_none_model_filter_when_no_model():
    from cubcadet.agent import nodes

    with patch.object(nodes._retriever, "search", return_value=[]) as mock_search:
        nodes.retrieve_context(_make_state(model_name=None))

    mock_search.assert_called_once_with(
        "how do I change the oil", top_k=5, model_filter=None
    )


# ---------------------------------------------------------------------------
# classify_query
# ---------------------------------------------------------------------------

def test_classify_query_returns_query_type_and_clarification_flag():
    from cubcadet.agent import nodes

    mock_classification = QueryClassification(
        query_type="maintenance", needs_clarification=False
    )
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = mock_classification

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_cls.return_value.with_structured_output.return_value = mock_llm
        result = nodes.classify_query(_make_state())

    assert result["query_type"] == "maintenance"
    assert result["needs_clarification"] is False


def test_classify_query_sets_needs_clarification_true_when_no_model():
    from cubcadet.agent import nodes

    mock_classification = QueryClassification(
        query_type="maintenance", needs_clarification=True
    )
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = mock_classification

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_cls.return_value.with_structured_output.return_value = mock_llm
        result = nodes.classify_query(_make_state(model_name=None))

    assert result["needs_clarification"] is True


# ---------------------------------------------------------------------------
# generate_response
# ---------------------------------------------------------------------------

def test_generate_response_builds_citation_context_and_returns_message():
    from cubcadet.agent import nodes

    state = _make_state(
        retrieved_chunks=[
            {
                "text": "Change oil every 50 hours.",
                "section": "Maintenance",
                "source_pdf": "769-12345",
                "page_start": 14,
                "model_names": ["XT2 LX46"],
            }
        ]
    )

    mock_response = MagicMock()
    mock_response.content = "Change the oil every 50 hours [769-12345, p.14]."
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = mock_response

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_cls.return_value = mock_llm
        result = nodes.generate_response(state)

    assert "answer_text" in result
    assert "citation_index" in result
    assert len(result["answer_text"]) > 0

    # Verify citation guide was injected into the user prompt
    call_args = mock_llm.invoke.call_args[0][0]
    user_msg = next(m for m in call_args if m["role"] == "user")
    assert "769-12345, p.14" in user_msg["content"]


def test_generate_response_returns_answer_text_not_messages():
    """generate_response returns answer_text + citation_index, never messages."""
    mock_response = MagicMock()
    mock_response.content = "Change the oil every 50 hours."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(
            retrieved_chunks=[{
                "text": "Oil change interval is 50 hours.",
                "section": "Maintenance",
                "source_pdf": "xt2_manual",
                "page_start": 42,
                "model_names": ["XT2 LX46"],
            }]
        )
        result = generate_response(state)

    assert "answer_text" in result
    assert "citation_index" in result
    assert "messages" not in result
    assert isinstance(result["answer_text"], str)
    assert len(result["answer_text"]) > 0


def test_generate_response_citation_index_is_list_never_none():
    """citation_index is always a list — [] when no chunks, never None."""
    mock_response = MagicMock()
    mock_response.content = "No specific info found."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        result = generate_response(_make_state(retrieved_chunks=[]))

    assert result["citation_index"] == []
    assert result["citation_index"] is not None


def test_generate_response_does_not_modify_messages():
    """Messages list is untouched — generate_response no longer appends to it."""
    mock_response = MagicMock()
    mock_response.content = "Oil change answer."

    original_messages = [{"role": "user", "content": "how do I change the oil"}]

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(messages=list(original_messages))
        result = generate_response(state)

    assert "messages" not in result
    assert state["messages"] == original_messages


def test_generate_response_answer_text_has_no_citations_appended():
    """answer_text is the raw LLM output — citations are NOT appended to it."""
    mock_response = MagicMock()
    mock_response.content = "Use SAE 10W-30 oil."

    with patch("cubcadet.agent.nodes.ChatAnthropic") as mock_cls:
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = mock_response
        mock_cls.return_value = mock_llm

        from cubcadet.agent.nodes import generate_response

        state = _make_state(
            retrieved_chunks=[{
                "text": "Oil spec: SAE 10W-30",
                "section": "Specs",
                "source_pdf": "xt2_manual",
                "page_start": 10,
                "model_names": ["XT2 LX46"],
            }]
        )
        result = generate_response(state)

    assert result["answer_text"] == "Use SAE 10W-30 oil."
    assert "References" not in result["answer_text"]
    assert "---" not in result["answer_text"]


# ---------------------------------------------------------------------------
# troubleshooting_flow (Story 7.2)
# ---------------------------------------------------------------------------

def test_troubleshooting_flow_returns_answer_text_not_messages():
    """troubleshooting_flow returns answer_text + citation_index, never messages."""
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


# ---------------------------------------------------------------------------
# find_accessories (Story 7.3)
# ---------------------------------------------------------------------------

def test_find_accessories_uses_answer_text_as_query():
    """find_accessories uses state['answer_text'] as the search query."""
    mock_retriever = MagicMock()
    mock_retriever.search.return_value = []

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(answer_text="change the engine oil and oil filter every 50 hours")
        find_accessories(state)

    mock_retriever.search.assert_called_once_with(
        query="change the engine oil and oil filter every 50 hours", top_k=3
    )


def test_find_accessories_returns_formatted_dicts():
    """Results are serialized to dicts with the correct keys."""
    mock_result = MagicMock()
    mock_result.name = "Oil Filter"
    mock_result.sku = "490-200-M114"
    mock_result.product_url = "https://www.cubcadet.ca/en/oil-filter.html"
    mock_result.image_url = None
    mock_result.category = "Filters"

    mock_retriever = MagicMock()
    mock_retriever.search.return_value = [mock_result]

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(answer_text="oil change procedure")
        result = find_accessories(state)

    assert result == {
        "recommended_accessories": [{
            "name": "Oil Filter",
            "sku": "490-200-M114",
            "product_url": "https://www.cubcadet.ca/en/oil-filter.html",
            "image_url": None,
            "category": "Filters",
        }]
    }


def test_find_accessories_falls_back_to_last_user_query_when_answer_text_none():
    """Falls back to last user message when answer_text is None."""
    mock_retriever = MagicMock()
    mock_retriever.search.return_value = []

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        state = _make_state(
            answer_text=None,
            messages=[{"role": "user", "content": "how do I change the blade"}],
        )
        find_accessories(state)

    mock_retriever.search.assert_called_once_with(
        query="how do I change the blade", top_k=3
    )


def test_find_accessories_returns_empty_when_singleton_is_none():
    """Returns empty list immediately when _accessory_retriever is None (init failed)."""
    with patch("cubcadet.agent.nodes._accessory_retriever", None):
        from cubcadet.agent.nodes import find_accessories
        result = find_accessories(_make_state(answer_text="oil change"))

    assert result == {"recommended_accessories": []}


def test_find_accessories_returns_empty_on_search_exception():
    """Catches search exceptions, logs warning, returns empty list."""
    mock_retriever = MagicMock()
    mock_retriever.search.side_effect = RuntimeError("Qdrant unavailable")

    with patch("cubcadet.agent.nodes._accessory_retriever", mock_retriever):
        from cubcadet.agent.nodes import find_accessories
        result = find_accessories(_make_state(answer_text="oil change"))

    assert result == {"recommended_accessories": []}


# ---------------------------------------------------------------------------
# assemble_message (Story 7.4)
# ---------------------------------------------------------------------------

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
    assert "---" in content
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
    assert "]()" not in content
