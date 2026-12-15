from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient, models

from turkdoc_mcp.ingestion.models import DocumentChunk


@dataclass(slots=True)
class VectorHit:
    chunk: DocumentChunk
    score: float


class LocalVectorStore:
    """Yerel disk modunda calisan Qdrant vektor deposu."""

    def __init__(
        self,
        storage_path: Path,
        vector_dim: int = 2048,
        collection_name: str = "turkdoc_chunks",
    ) -> None:
        self._storage_path = storage_path
        self._storage_path.mkdir(parents=True, exist_ok=True)
        self._vector_dim = vector_dim
        self._collection_name = collection_name
        self._client = QdrantClient(path=str(self._storage_path))
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        if self._client.collection_exists(self._collection_name):
            return
        self._client.create_collection(
            collection_name=self._collection_name,
            vectors_config=models.VectorParams(
                size=self._vector_dim,
                distance=models.Distance.COSINE,
            ),
        )

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        vectors: list[list[float]],
    ) -> None:
        if not chunks:
            return
        points = [
            models.PointStruct(
                id=chunk.chunk_id,
                vector=vec,
                payload={
                    "rel_path": chunk.rel_path,
                    "file_name": chunk.file_name,
                    "page_number": chunk.page_number,
                    "chunk_index": chunk.chunk_index,
                    "text": chunk.text,
                },
            )
            for chunk, vec in zip(chunks, vectors, strict=True)
        ]
        self._client.upsert(collection_name=self._collection_name, points=points)

    def delete_by_file(self, rel_path: str) -> None:
        self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="rel_path",
                            match=models.MatchValue(value=rel_path),
                        )
                    ]
                )
            ),
        )

    def search(
        self,
        query_vector: list[float],
        limit: int = 20,
        file_filter: str | None = None,
    ) -> list[VectorHit]:
        query_filter = None
        if file_filter:
            query_filter = models.Filter(
                should=[
                    models.FieldCondition(
                        key="rel_path",
                        match=models.MatchValue(value=file_filter),
                    ),
                    models.FieldCondition(
                        key="file_name",
                        match=models.MatchValue(value=file_filter),
                    ),
                ]
            )

        response = self._client.query_points(
            collection_name=self._collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )

        hits: list[VectorHit] = []
        for point in response.points:
            payload = point.payload or {}
            hits.append(
                VectorHit(
                    chunk=DocumentChunk(
                        chunk_id=str(point.id),
                        rel_path=str(payload.get("rel_path", "")),
                        file_name=str(payload.get("file_name", "")),
                        page_number=int(payload.get("page_number", 1)),
                        chunk_index=int(payload.get("chunk_index", 0)),
                        text=str(payload.get("text", "")),
                    ),
                    score=float(point.score),
                )
            )
        return hits

    def close(self) -> None:
        self._client.close()