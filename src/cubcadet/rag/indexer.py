"""
Qdrant indexer: embeds chunks and upserts to a local Qdrant collection.

Dense vectors:  BAAI/bge-base-en-v1.5 (768 dim) via fastembed
Sparse vectors: BM25 via fastembed SparseTextEmbedding

Each Qdrant point payload:
  text, section, page_start, page_end, labels, source_pdf, manual_id, model_names
"""
import uuid
from pathlib import Path

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Manual, Product
from cubcadet.rag.chunker import Chunk, chunk_docling_json

log = structlog.get_logger()

DENSE_MODEL = "BAAI/bge-base-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"
DENSE_DIM = 768
BATCH_SIZE = 64
CHARS_PER_TOKEN = 4


def _get_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)


def _ensure_collection(client: QdrantClient) -> None:
    if client.collection_exists(settings.qdrant_collection):
        return
    client.create_collection(
        collection_name=settings.qdrant_collection,
        vectors_config={
            "dense": models.VectorParams(
                size=DENSE_DIM,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            "sparse": models.SparseVectorParams(
                modifier=models.Modifier.IDF,
            )
        },
    )
    log.info("collection_created", name=settings.qdrant_collection)


class RAGIndexer:
    def __init__(self) -> None:
        self.client = _get_client()
        _ensure_collection(self.client)
        log.info("loading_embed_models")
        self._dense = TextEmbedding(model_name=DENSE_MODEL)
        self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)

    def index_all(self, force: bool = False) -> None:
        """Index all preprocessed manuals."""
        if force:
            log.info("force_reindex_clearing_collection")
            self.client.delete_collection(settings.qdrant_collection)
            _ensure_collection(self.client)

        with get_session() as session:
            manuals = session.query(Manual).filter(Manual.preprocessed == True).all()  # noqa: E712
            manual_rows = [
                {"id": m.id, "english_path": m.english_path, "product_id": m.product_id}
                for m in manuals
            ]
            product_ids = {r["product_id"] for r in manual_rows}
            product_map = {
                p.id: p.model_name
                for p in session.query(Product).filter(Product.id.in_(product_ids)).all()
            }

        # multiple products can share a single manual PDF
        manual_to_models: dict[int, list[str]] = {}
        for row in manual_rows:
            name = product_map.get(row["product_id"], "Unknown")
            manual_to_models.setdefault(row["id"], []).append(name)

        total_chunks = 0
        for row in manual_rows:
            if not row["english_path"]:
                continue
            json_path = Path(row["english_path"]).with_suffix(".json")
            if not json_path.exists():
                log.warning("json_not_found", path=str(json_path))
                continue

            model_names = manual_to_models.get(row["id"], [])
            chunks = chunk_docling_json(
                json_path,
                max_chars=settings.chunk_size * CHARS_PER_TOKEN,
                manual_id=row["id"],
                model_names=model_names,
            )
            if not chunks:
                continue

            log.info("indexing_manual", manual_id=row["id"], chunks=len(chunks))
            self._upsert_chunks(chunks)
            total_chunks += len(chunks)

        log.info("indexing_complete", total_chunks=total_chunks)

    def _upsert_chunks(self, chunks: list[Chunk]) -> None:
        texts = [c.text for c in chunks]

        dense_vecs = list(self._dense.embed(texts, batch_size=BATCH_SIZE))
        sparse_vecs = list(self._sparse.embed(texts, batch_size=BATCH_SIZE))

        points = []
        for chunk, dv, sv in zip(chunks, dense_vecs, sparse_vecs):
            sparse_qdrant = models.SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())
            points.append(
                models.PointStruct(
                    id=str(uuid.uuid4()),
                    vector={"dense": dv.tolist(), "sparse": sparse_qdrant},
                    payload={
                        "text": chunk.text,
                        "section": chunk.section,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "labels": chunk.labels,
                        "source_pdf": chunk.source_pdf,
                        "manual_id": chunk.manual_id,
                        "model_names": chunk.model_names,
                    },
                )
            )

        self.client.upsert(collection_name=settings.qdrant_collection, points=points)
