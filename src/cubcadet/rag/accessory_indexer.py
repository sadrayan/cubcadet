from datetime import datetime, timezone

import structlog
from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models

from cubcadet.config import settings
from cubcadet.ingestion.database import get_session
from cubcadet.ingestion.models import Accessory
from cubcadet.rag.indexer import DENSE_DIM, DENSE_MODEL, SPARSE_MODEL

log = structlog.get_logger()

BATCH_SIZE = 64


def _make_qdrant_client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=settings.qdrant_path)


class AccessoryIndexer:
    def __init__(self) -> None:
        self.client = _make_qdrant_client()
        log.info("loading_embed_models")
        self._dense = TextEmbedding(model_name=DENSE_MODEL)
        self._sparse = SparseTextEmbedding(model_name=SPARSE_MODEL)

    def create_collection(self) -> None:
        """Create cubcadet_accessories collection. No-op if it already exists."""
        if self.client.collection_exists(settings.accessories_collection):
            log.info("collection_already_exists", name=settings.accessories_collection)
            return
        self.client.create_collection(
            collection_name=settings.accessories_collection,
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
        log.info("collection_created", name=settings.accessories_collection)

    def index_all(self) -> int:
        """Embed and upsert all unindexed accessories. Returns count indexed."""
        with get_session() as session:
            accessories = (
                session.query(Accessory)
                .filter(Accessory.indexed == False)  # noqa: E712
                .all()
            )
            rows = [
                {
                    "id": a.id,
                    "name": a.name or "",
                    "sku": a.sku,
                    "description": a.description or "",
                    "product_url": a.product_url,
                    "image_url": a.image_url,
                    "category": a.category or "",
                }
                for a in accessories
            ]

        if not rows:
            log.info("no_unindexed_accessories")
            return 0

        log.info("indexing_accessories", count=len(rows))
        self._upsert_batch(rows)

        ids = [r["id"] for r in rows]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with get_session() as session:
            session.query(Accessory).filter(Accessory.id.in_(ids)).update(
                {"indexed": True, "indexed_at": now},
                synchronize_session=False,
            )

        log.info("accessories_indexed", count=len(rows))
        return len(rows)

    def _upsert_batch(self, rows: list[dict]) -> None:
        texts = [
            f"{r['name']}. {r['category']}. {r['description']}"
            for r in rows
        ]

        dense_vecs = list(self._dense.embed(texts, batch_size=BATCH_SIZE))
        sparse_vecs = list(self._sparse.embed(texts, batch_size=BATCH_SIZE))

        points = []
        for i, (row, dv, sv) in enumerate(zip(rows, dense_vecs, sparse_vecs)):
            sparse_qdrant = models.SparseVector(
                indices=sv.indices.tolist(),
                values=sv.values.tolist(),
            )
            points.append(
                models.PointStruct(
                    id=row["id"],
                    vector={"dense": dv.tolist(), "sparse": sparse_qdrant},
                    payload={
                        "name": row["name"],
                        "sku": row["sku"],
                        "product_url": row["product_url"],
                        "image_url": row["image_url"],
                        "category": row["category"],
                        "text": texts[i],
                    },
                )
            )

        self.client.upsert(
            collection_name=settings.accessories_collection,
            points=points,
        )
