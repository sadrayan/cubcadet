"""Unit tests for AgentState and QueryClassification."""
import operator
from typing import get_args, get_origin

import pytest

from cubcadet.agent.state import AgentState, QueryClassification, QueryType


def test_agent_state_fields():
    """AgentState has exactly the five required fields."""
    hints = AgentState.__annotations__
    assert "messages" in hints
    assert "model_name" in hints
    assert "query_type" in hints
    assert "retrieved_chunks" in hints
    assert "needs_clarification" in hints


def test_agent_state_messages_reducer():
    """messages field uses operator.add as reducer."""
    import typing

    # get_type_hints evaluates deferred annotations (from __future__ import annotations)
    # include_extras=True preserves the Annotated wrapper
    hints = typing.get_type_hints(AgentState, include_extras=True)
    msg_hint = hints["messages"]
    metadata = getattr(msg_hint, "__metadata__", ())
    assert operator.add in metadata, "messages reducer must be operator.add"


def test_query_type_literals():
    """QueryType covers exactly the five expected categories."""
    expected = {"maintenance", "troubleshooting", "specs", "out_of_scope", "ambiguous"}
    actual = set(get_args(QueryType))
    assert actual == expected


def test_query_classification_schema():
    """QueryClassification Pydantic model has query_type and needs_clarification fields."""
    fields = QueryClassification.model_fields
    assert "query_type" in fields
    assert "needs_clarification" in fields


def test_query_classification_instantiation():
    """QueryClassification can be instantiated with valid values."""
    obj = QueryClassification(query_type="maintenance", needs_clarification=False)
    assert obj.query_type == "maintenance"
    assert obj.needs_clarification is False


def test_query_classification_rejects_invalid_type():
    """QueryClassification rejects unknown query types."""
    with pytest.raises(Exception):
        QueryClassification(query_type="invalid_type", needs_clarification=False)
