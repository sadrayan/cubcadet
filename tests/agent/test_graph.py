"""Tests for the LangGraph graph structure."""
import pytest

from cubcadet.agent.graph import compiled_graph


def test_graph_has_all_nodes():
    nodes = set(compiled_graph.nodes)
    assert "classify_query" in nodes
    assert "retrieve_context" in nodes
    assert "generate_response" in nodes
    assert "handle_out_of_scope" in nodes
    assert "ask_clarification" in nodes
    assert "troubleshooting_flow" in nodes
    assert "find_accessories" in nodes
    assert "assemble_message" in nodes


def test_graph_has_no_direct_generate_response_to_end_edge():
    """generate_response must route to find_accessories, not directly to END."""
    edges = compiled_graph.get_graph().edges
    edge_pairs = [(e.source, e.target) for e in edges]
    assert ("generate_response", "__end__") not in edge_pairs
    assert ("troubleshooting_flow", "__end__") not in edge_pairs
    assert ("generate_response", "find_accessories") in edge_pairs
    assert ("troubleshooting_flow", "find_accessories") in edge_pairs
    assert ("find_accessories", "assemble_message") in edge_pairs
    assert ("assemble_message", "__end__") in edge_pairs


def test_graph_is_compiled():
    """compiled_graph is a CompiledStateGraph (has invoke/ainvoke)."""
    assert hasattr(compiled_graph, "invoke")
    assert hasattr(compiled_graph, "ainvoke")
    assert hasattr(compiled_graph, "astream_events")
