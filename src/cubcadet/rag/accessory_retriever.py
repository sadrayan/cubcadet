from dataclasses import dataclass

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.rag.indexer import DENSE_MODEL, SPARSE_MODEL
from cubcadet.rag.retriever import RRF_K

log = structlog.get_logger()


@dataclass
class AccessoryResult:
    name: str
    sku: str | None
    product_url: str
    image_url: str | None
    category: str | None
    score: float


def _make_qdrant_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)


class AccessoryRetriever:
    def __init__(self, client: QdrantClient | None = None) -> None:
        self._available = False
        try:
            self.client = client or _make_qdrant_client()
            self._dense = TextEmbedding(model_name=DENSE_MODEL)
            self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)
            self._available = True
        except Exception as e:
            log.warning("accessory_retriever_init_failed", error=str(e))

    def search(self, query: str, top_k: int = 3, min_score: float = 0.0) -> list[AccessoryResult]:
        if not self._available:
            return []
        try:
            return self._search(query, top_k, min_score)
        except Exception as e:
            log.warning("accessory_search_failed", error=str(e))
            return []

    def _search(self, query: str, top_k: int, min_score: float) -> list[AccessoryResult]:
        fetch_k = top_k * 4

        dense_vec = next(self._dense.embed([query])).tolist()
        sparse_vec_raw = next(self._sparse.embed([query]))
        sparse_vec = models.SparseVector(
            indices=sparse_vec_raw.indices.tolist(),
            values=sparse_vec_raw.values.tolist(),
        )

        dense_response = self.client.query_points(
            collection_name=settings.accessories_collection,
            query=dense_vec,
            using="dense",
            limit=fetch_k,
            with_payload=True,
        )
        sparse_response = self.client.query_points(
            collection_name=settings.accessories_collection,
            query=sparse_vec,
            using="sparse",
            limit=fetch_k,
            with_payload=True,
        )

        scores: dict[str, float] = {}
        payloads: dict[str, dict] = {}

        for rank, hit in enumerate(dense_response.points):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        for rank, hit in enumerate(sparse_response.points):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        ranked = [
            (pid, score)
            for pid, score in sorted(scores.items(), key=lambda x: x[1], reverse=True)
            if score >= min_score
        ][:top_k]

        return [
            AccessoryResult(
                name=payloads[pid].get("name", ""),
                sku=payloads[pid].get("sku"),
                product_url=payloads[pid].get("product_url", ""),
                image_url=payloads[pid].get("image_url"),
                category=payloads[pid].get("category"),
                score=score,
            )
            for pid, score in ranked
        ]
