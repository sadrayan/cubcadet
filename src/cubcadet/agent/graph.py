from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from cubcadet.agent.nodes import (
    ask_clarification,
    assemble_message,
    classify_query,
    find_accessories,
    generate_response,
    handle_out_of_scope,
    retrieve_context,
    troubleshooting_flow,
)
from cubcadet.agent.state import AgentState


def _route_after_classify(state: AgentState) -> str:
    if state["query_type"] == "out_of_scope":
        return "handle_out_of_scope"
    if state.get("needs_clarification"):
        return "ask_clarification"
    if state["query_type"] == "troubleshooting":
        return "troubleshooting_flow"
    return "retrieve_context"


_builder = StateGraph(AgentState)
_builder.add_node("classify_query", classify_query)
_builder.add_node("retrieve_context", retrieve_context)
_builder.add_node("generate_response", generate_response)
_builder.add_node("handle_out_of_scope", handle_out_of_scope)
_builder.add_node("ask_clarification", ask_clarification)
_builder.add_node("troubleshooting_flow", troubleshooting_flow)
_builder.add_node("find_accessories", find_accessories)
_builder.add_node("assemble_message", assemble_message)

_builder.add_edge(START, "classify_query")
_builder.add_conditional_edges(
    "classify_query",
    _route_after_classify,
    {
        "handle_out_of_scope": "handle_out_of_scope",
        "ask_clarification": "ask_clarification",
        "retrieve_context": "retrieve_context",
        "troubleshooting_flow": "troubleshooting_flow",
    },
)
_builder.add_edge("retrieve_context", "generate_response")
_builder.add_edge("generate_response", "find_accessories")
_builder.add_edge("troubleshooting_flow", "find_accessories")
_builder.add_edge("find_accessories", "assemble_message")
_builder.add_edge("assemble_message", END)
_builder.add_edge("handle_out_of_scope", END)
_builder.add_edge("ask_clarification", END)

compiled_graph = _builder.compile(checkpointer=MemorySaver())
