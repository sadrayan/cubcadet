"""Unit tests for AccessoryIndexer — Qdrant client and fastembed models mocked."""
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def indexer():
    """Return AccessoryIndexer with all heavy dependencies mocked."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense = MagicMock()
        mock_dense_cls.return_value = mock_dense

        mock_sparse = MagicMock()
        mock_sparse_cls.return_value = mock_sparse

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        inst = AccessoryIndexer()
        inst._mock_client = mock_client
        inst._mock_dense = mock_dense
        inst._mock_sparse = mock_sparse
        yield inst


def test_create_collection_when_not_exists(indexer):
    """create_collection() calls client.create_collection when collection absent."""
    indexer.client.collection_exists.return_value = False
    indexer.create_collection()
    indexer.client.create_collection.assert_called_once()
    call_kwargs = indexer.client.create_collection.call_args.kwargs
    assert "dense" in call_kwargs["vectors_config"]
    assert "sparse" in call_kwargs["sparse_vectors_config"]


def test_create_collection_idempotent(indexer):
    """create_collection() is a no-op when collection already exists."""
    indexer.client.collection_exists.return_value = True
    indexer.create_collection()
    indexer.client.create_collection.assert_not_called()


def _make_vec(dim: int = 768):
    vec = MagicMock()
    vec.tolist.return_value = [0.0] * dim
    return vec


def _make_sparse_vec():
    vec = MagicMock()
    vec.indices = MagicMock()
    vec.indices.tolist.return_value = [0, 1]
    vec.values = MagicMock()
    vec.values.tolist.return_value = [0.5, 0.5]
    return vec


def test_index_all_embeds_and_upserts():
    """index_all() embeds unindexed accessories and calls client.upsert."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls, \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_dense_inst = MagicMock()
        mock_dense_inst.embed.return_value = [_make_vec()]
        mock_dense_cls.return_value = mock_dense_inst

        mock_sparse_inst = MagicMock()
        mock_sparse_inst.embed.return_value = [_make_sparse_vec()]
        mock_sparse_cls.return_value = mock_sparse_inst

        mock_acc = MagicMock()
        mock_acc.id = 42
        mock_acc.name = "Oil Filter"
        mock_acc.sku = "490-200-M114"
        mock_acc.description = "High-quality oil filter"
        mock_acc.product_url = "https://www.cubcadet.ca/en/test.html"
        mock_acc.image_url = None
        mock_acc.category = "Filters"

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [mock_acc]
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        count = indexer.index_all()

    assert count == 1
    mock_client.upsert.assert_called_once()
    upsert_kwargs = mock_client.upsert.call_args.kwargs
    assert len(upsert_kwargs["points"]) == 1
    point = upsert_kwargs["points"][0]
    assert point.id == 42


def test_index_all_returns_zero_when_nothing_to_index():
    """index_all() returns 0 and skips upsert when all accessories are indexed."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client") as mock_client_fn, \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding"), \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding"), \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_client = MagicMock()
        mock_client_fn.return_value = mock_client

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        count = indexer.index_all()

    assert count == 0
    mock_client.upsert.assert_not_called()


def test_embedded_text_format():
    """Embedded text string follows {name}. {category}. {description} format."""
    with patch("cubcadet.rag.accessory_indexer._make_qdrant_client"), \
         patch("cubcadet.rag.accessory_indexer.TextEmbedding") as mock_dense_cls, \
         patch("cubcadet.rag.accessory_indexer.SparseTextEmbedding") as mock_sparse_cls, \
         patch("cubcadet.rag.accessory_indexer.get_session") as mock_session_ctx:

        mock_dense_inst = MagicMock()
        captured_texts = []

        def capture_embed(texts, batch_size=64):
            captured_texts.extend(texts)
            return [_make_vec() for _ in texts]

        mock_dense_inst.embed.side_effect = capture_embed
        mock_dense_cls.return_value = mock_dense_inst

        mock_sparse_inst = MagicMock()
        mock_sparse_inst.embed.return_value = [_make_sparse_vec()]
        mock_sparse_cls.return_value = mock_sparse_inst

        mock_acc = MagicMock()
        mock_acc.id = 1
        mock_acc.name = "Blade Kit"
        mock_acc.sku = None
        mock_acc.description = "Replacement blades"
        mock_acc.product_url = "https://www.cubcadet.ca/en/blade.html"
        mock_acc.image_url = None
        mock_acc.category = "Blades"

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [mock_acc]
        mock_session_ctx.return_value.__enter__ = MagicMock(return_value=mock_session)
        mock_session_ctx.return_value.__exit__ = MagicMock(return_value=False)

        from cubcadet.rag.accessory_indexer import AccessoryIndexer
        indexer = AccessoryIndexer()
        indexer.index_all()

    assert len(captured_texts) == 1
    assert captured_texts[0] == "Blade Kit. Blades. Replacement blades"
