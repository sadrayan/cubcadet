"""
Hybrid retriever: dense + sparse (BM25) search with Reciprocal Rank Fusion.

Usage:
    retriever = RAGRetriever()
    results = retriever.search("how do I change the oil", top_k=5)
    for r in results:
        print(r.payload["text"])
"""
from dataclasses import dataclass

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.rag.indexer import DENSE_MODEL, SPARSE_MODEL

log = structlog.get_logger()

RRF_K = 60  # standard RRF constant


@dataclass
class SearchResult:
    text: str
    section: str
    model_names: list[str]
    page_start: int
    score: float
    source_pdf: str


def _make_qdrant_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)


class RAGRetriever:
    def __init__(self) -> None:
        self.client = _make_qdrant_client()
        self._dense = TextEmbedding(model_name=DENSE_MODEL)
        self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)

    def list_models(self) -> list[str]:
        """Return sorted unique model names stored across all indexed chunks."""
        model_set: set[str] = set()
        offset = None
        while True:
            results, offset = self.client.scroll(
                collection_name=settings.qdrant_collection,
                limit=200,
                offset=offset,
                with_payload=["model_names"],
                with_vectors=False,
            )
            for point in results:
                for name in (point.payload or {}).get("model_names", []):
                    model_set.add(name)
            if offset is None:
                break
        return sorted(model_set)

    def search(
        self,
        query: str,
        top_k: int = 6,
        model_filter: str | None = None,
    ) -> list[SearchResult]:
        """
        Hybrid search: run dense and sparse queries independently,
        fuse with Reciprocal Rank Fusion, return top_k results.

        Args:
            query: User question text.
            top_k: Number of results to return.
            model_filter: Optional model name substring to restrict results.
        """
        fetch_k = top_k * 4  # over-fetch before RRF

        query_filter = None
        if model_filter:
            query_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="model_names",
                        match=models.MatchAny(any=[model_filter]),
                    )
                ]
            )

        dense_vec = next(self._dense.embed([query])).tolist()
        sparse_vec_raw = next(self._sparse.embed([query]))
        sparse_vec = models.SparseVector(
            indices=sparse_vec_raw.indices.tolist(),
            values=sparse_vec_raw.values.tolist(),
        )

        dense_response = self.client.query_points(
            collection_name=settings.qdrant_collection,
            query=dense_vec,
            using="dense",
            limit=fetch_k,
            query_filter=query_filter,
            with_payload=True,
        )
        dense_results = dense_response.points

        sparse_response = self.client.query_points(
            collection_name=settings.qdrant_collection,
            query=sparse_vec,
            using="sparse",
            limit=fetch_k,
            query_filter=query_filter,
            with_payload=True,
        )
        sparse_results = sparse_response.points

        # RRF fusion
        scores: dict[str, float] = {}
        payloads: dict[str, dict] = {}

        for rank, hit in enumerate(dense_results):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        for rank, hit in enumerate(sparse_results):
            pid = str(hit.id)
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (RRF_K + rank + 1)
            payloads[pid] = hit.payload or {}

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        return [
            SearchResult(
                text=payloads[pid].get("text", ""),
                section=payloads[pid].get("section", ""),
                model_names=payloads[pid].get("model_names", []),
                page_start=payloads[pid].get("page_start", 0),
                score=score,
                source_pdf=payloads[pid].get("source_pdf", ""),
            )
            for pid, score in ranked
        ]
