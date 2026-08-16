"""
Patch RAGRetriever before any test module in this package imports nodes.py.

nodes.py runs `_retriever = RAGRetriever()` at module level. RAGRetriever.__init__
opens a QdrantClient file lock and loads fastembed models — both fail or are very
slow when the API server is already running. Replacing RAGRetriever with a MagicMock
at import time prevents the lock conflict without changing production code.

This conftest is loaded by pytest before test files are collected, so the patch is
active when test_graph.py / test_api.py first import compiled_graph → nodes.py.
"""
from unittest.mock import MagicMock, patch

_retriever_patch = patch(
    "cubcadet.rag.retriever.RAGRetriever",
    return_value=MagicMock(),
)
_retriever_patch.start()

_accessory_retriever_patch = patch(
    "cubcadet.agent.nodes.AccessoryRetriever",
    return_value=MagicMock(),
)
_accessory_retriever_patch.start()
