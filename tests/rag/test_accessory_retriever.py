"""Unit tests for AccessoryRetriever — Qdrant and fastembed fully mocked."""
from unittest.mock import MagicMock, patch

import pytest


def _make_dense_vec(dim: int = 768):
    v = MagicMock()
    v.tolist.return_value = [0.0] * dim
    return v


def _make_sparse_vec():
    v = MagicMock()
    v.indices = MagicMock()
    v.indices.tolist.return_value = [0, 1]
    v.values = MagicMock()
    v.values.tolist.return_value = [0.5, 0.5]
    return v


def _make_hit(point_id: int, payload: dict):
    hit = MagicMock()
    hit.id = point_id
    hit.payload = payload
    return hit


@pytest.fixture
def retriever():
    """AccessoryRetriever with Qdrant client and fastembed mocked."""
    with patch("cubcadet.rag.accessory_retriever._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_retriever.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_retriever.SparseTextEmbedding") as mock_sparse_cls:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense = MagicMock()
        mock_dense.embed.return_value = iter([_make_dense_vec()])
        mock_dense_cls.return_value = mock_dense

        mock_sparse = MagicMock()
        mock_sparse.embed.return_value = iter([_make_sparse_vec()])
        mock_sparse_cls.return_value = mock_sparse

        from cubcadet.rag.accessory_retriever import AccessoryRetriever
        r = AccessoryRetriever()
        r._mock_client = mock_client
        r._mock_dense = mock_dense
        r._mock_sparse = mock_sparse
        yield r


def test_search_returns_accessory_results(retriever):
    """Happy path: search returns ranked AccessoryResult objects."""
    hit1 = _make_hit(1, {
        "name": "Oil Filter",
        "sku": "490-200-M114",
        "product_url": "https://www.cubcadet.ca/en/oil-filter.html",
        "image_url": None,
        "category": "Filters",
    })
    hit2 = _make_hit(2, {
        "name": "Engine Oil",
        "sku": "737-3122",
        "product_url": "https://www.cubcadet.ca/en/engine-oil.html",
        "image_url": "https://cdn/oil.jpg",
        "category": "Oils",
    })

    mock_dense_response = MagicMock()
    mock_dense_response.points = [hit1, hit2]
    mock_sparse_response = MagicMock()
    mock_sparse_response.points = [hit2, hit1]

    retriever.client.query_points.side_effect = [mock_dense_response, mock_sparse_response]
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    from cubcadet.rag.accessory_retriever import AccessoryResult
    results = retriever.search("how to change engine oil", top_k=3)

    assert len(results) <= 3
    assert all(isinstance(r, AccessoryResult) for r in results)
    assert all(r.product_url for r in results)


def test_search_returns_empty_when_unavailable():
    """search() returns [] immediately when _available=False (init failed)."""
    with patch("cubcadet.rag.accessory_retriever._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_retriever.TextEmbedding"), \
         patch("cubcadet.rag.accessory_retriever.SparseTextEmbedding"):

        mock_client_fn.side_effect = RuntimeError("Qdrant not ready")

        from cubcadet.rag.accessory_retriever import AccessoryRetriever
        r = AccessoryRetriever()

    assert r._available is False
    results = r.search("oil change")
    assert results == []


def test_search_returns_empty_on_query_exception(retriever):
    """search() catches query exceptions, logs warning, returns []."""
    retriever._dense.embed.side_effect = RuntimeError("embedding failed")

    results = retriever.search("oil change")
    assert results == []


def test_accessory_result_dataclass_fields():
    """AccessoryResult has exactly the required fields with correct types."""
    import dataclasses
    from cubcadet.rag.accessory_retriever import AccessoryResult

    fields = {f.name: f for f in dataclasses.fields(AccessoryResult)}
    assert set(fields.keys()) == {"name", "sku", "product_url", "image_url", "category", "score"}
    assert fields["name"].type == str or "str" in str(fields["name"].type)
    assert fields["score"].type == float or "float" in str(fields["score"].type)


def test_rrf_fusion_combines_dense_and_sparse(retriever):
    """A point appearing in both dense and sparse results gets a higher RRF score."""
    shared_hit = _make_hit(10, {
        "name": "Shared Item",
        "sku": None,
        "product_url": "https://www.cubcadet.ca/en/shared.html",
        "image_url": None,
        "category": "Test",
    })
    dense_only_hit = _make_hit(20, {
        "name": "Dense Only",
        "sku": None,
        "product_url": "https://www.cubcadet.ca/en/dense.html",
        "image_url": None,
        "category": "Test",
    })

    mock_dense_response = MagicMock()
    mock_dense_response.points = [shared_hit, dense_only_hit]
    mock_sparse_response = MagicMock()
    mock_sparse_response.points = [shared_hit]

    retriever.client.query_points.side_effect = [mock_dense_response, mock_sparse_response]
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    results = retriever.search("test query", top_k=3)

    assert results[0].name == "Shared Item"


def test_no_model_filter_in_query(retriever):
    """query_points is called without query_filter (no model-specific filtering)."""
    mock_response = MagicMock()
    mock_response.points = []
    retriever.client.query_points.return_value = mock_response
    retriever._dense.embed.return_value = iter([_make_dense_vec()])
    retriever._sparse.embed.return_value = iter([_make_sparse_vec()])

    retriever.search("test")

    for call in retriever.client.query_points.call_args_list:
        kwargs = call.kwargs
        assert "query_filter" not in kwargs or kwargs.get("query_filter") is None
