from __future__ import annotations

import operator
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

QueryType = Literal["maintenance", "troubleshooting", "specs", "out_of_scope", "ambiguous"]


class AgentState(TypedDict):
    messages: Annotated[list[dict], operator.add]
    model_name: str | None
    query_type: QueryType | None
    retrieved_chunks: list[dict]
    needs_clarification: bool
    # Accessory recommender intermediate state (Stories 7.1–7.4)
    answer_text: str | None
    citation_index: list[tuple[str, int, str]] | None
    recommended_accessories: list[dict]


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
