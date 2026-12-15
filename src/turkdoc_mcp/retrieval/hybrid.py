import logging
import time
from dataclasses import dataclass, field
from typing import Literal

from turkdoc_mcp.config import Settings
from turkdoc_mcp.embeddings.base import Embedder
from turkdoc_mcp.ingestion.chunker import chunk_pages
from turkdoc_mcp.ingestion.models import DocumentChunk
from turkdoc_mcp.ingestion.parsers import parse_document
from turkdoc_mcp.ingestion.tracker import DocumentTracker
from turkdoc_mcp.retrieval.bm25_index import BM25Hit, TurkishBM25Index
from turkdoc_mcp.retrieval.vector_store import LocalVectorStore, VectorHit

logger = logging.getLogger(__name__)

SearchMode = Literal["hybrid", "dense", "bm25"]


@dataclass(slots=True)
class SearchHit:
    chunk: DocumentChunk
    score: float
    dense_rank: int | None = None
    bm25_rank: int | None = None


@dataclass(slots=True)
class IndexReport:
    processed_files: int
    skipped_files: int
    deleted_files: int
    indexed_chunks: int
    elapsed_sec: float
    peak_vram_mb: float | None = None
    errors: list[str] = field(default_factory=list)


def fuse_rrf(
    dense_hits: list[VectorHit],
    bm25_hits: list[BM25Hit],
    k: int = 60,
    dense_weight: float = 0.7,
    bm25_weight: float = 0.3,
) -> list[SearchHit]:
    """Dense ve BM25 siralamalarini agirlikli RRF ile birlestirir."""
    chunks_by_id: dict[str, DocumentChunk] = {}
    scores: dict[str, float] = {}
    dense_ranks: dict[str, int] = {}
    bm25_ranks: dict[str, int] = {}

    for rank, hit in enumerate(dense_hits, start=1):
        cid = hit.chunk.chunk_id
        chunks_by_id[cid] = hit.chunk
        dense_ranks[cid] = rank
        scores[cid] = scores.get(cid, 0.0) + dense_weight / (k + rank)

    for rank, hit in enumerate(bm25_hits, start=1):
        cid = hit.chunk.chunk_id
        chunks_by_id[cid] = hit.chunk
        bm25_ranks[cid] = rank
        scores[cid] = scores.get(cid, 0.0) + bm25_weight / (k + rank)

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [
        SearchHit(
            chunk=chunks_by_id[cid],
            score=round(score, 6),
            dense_rank=dense_ranks.get(cid),
            bm25_rank=bm25_ranks.get(cid),
        )
        for cid, score in ordered
    ]


class HybridEngine:
    """Artimli indeksleme ve hibrit arama cekirdegi."""

    def __init__(
        self,
        settings: Settings,
        embedder: Embedder,
        tracker: DocumentTracker,
        vector_store: LocalVectorStore,
        bm25_index: TurkishBM25Index | None = None,
    ) -> None:
        self._settings = settings
        self._embedder = embedder
        self._tracker = tracker
        self._vector_store = vector_store
        self._bm25 = bm25_index or TurkishBM25Index()
        self._bm25_loaded = False

    def _ensure_bm25_loaded(self) -> None:
        if not self._bm25_loaded:
            self._bm25.rebuild(self._tracker.get_all_chunks())
            self._bm25_loaded = True

    def sync_folder(self, force_reindex: bool = False) -> IndexReport:
        """Klasordeki yeni/degisen dosyalari indeksler, silinenleri temizler."""
        start = time.perf_counter()
        docs_dir = self._settings.docs_dir.resolve()
        plan = self._tracker.plan_sync(docs_dir, force_reindex=force_reindex)

        processed = 0
        total_chunks = 0
        errors: list[str] = []

        for rel_path in plan.to_delete:
            self._vector_store.delete_by_file(rel_path)
            self._tracker.delete_file(rel_path)
            logger.info("Silinen dosya indeksten kaldirildi: %s", rel_path)

        for candidate in plan.to_process:
            try:
                pages = parse_document(candidate.abs_path, docs_dir)
                chunks = chunk_pages(
                    pages,
                    target_chars=self._settings.chunk_target_chars,
                    overlap_chars=self._settings.chunk_overlap_chars,
                )
                # Once eski vektorleri sil, sonra yenilerini yaz
                self._vector_store.delete_by_file(candidate.rel_path)
                if chunks:
                    vectors = self._embedder.embed_documents([c.text for c in chunks])
                    self._vector_store.upsert_chunks(chunks, vectors)
                self._tracker.upsert_file(candidate, chunks)
                processed += 1
                total_chunks += len(chunks)
                logger.info("Indekslendi: %s (%d parca)", candidate.rel_path, len(chunks))
            except Exception as exc:
                msg = f"{candidate.rel_path}: {exc}"
                errors.append(msg)
                logger.exception("Dosya islenemedi: %s", candidate.rel_path)

        # Herhangi bir degisiklik olduysa veya ilk kez kuruluyorsa BM25'i guncelle
        if plan.to_delete or processed > 0 or not self._bm25_loaded:
            self._bm25.rebuild(self._tracker.get_all_chunks())
            self._bm25_loaded = True

        peak_vram = (
            self._embedder.get_peak_vram_mb()
            if hasattr(self._embedder, "get_peak_vram_mb")
            else None
        )
        return IndexReport(
            processed_files=processed,
            skipped_files=plan.unchanged_count,
            deleted_files=len(plan.to_delete),
            indexed_chunks=total_chunks,
            elapsed_sec=round(time.perf_counter() - start, 2),
            peak_vram_mb=peak_vram,
            errors=errors,
        )

    def search(
        self,
        query: str,
        top_k: int = 5,
        mode: SearchMode = "hybrid",
        file_filter: str | None = None,
        candidate_limit: int = 20,
    ) -> list[SearchHit]:
        limit = max(candidate_limit, top_k * 2)

        if mode == "dense":
            q_vec = self._embedder.embed_query(query)
            dense_hits = self._vector_store.search(q_vec, limit=top_k, file_filter=file_filter)
            return [
                SearchHit(chunk=h.chunk, score=round(h.score, 6), dense_rank=i)
                for i, h in enumerate(dense_hits, start=1)
            ]

        if mode == "bm25":
            self._ensure_bm25_loaded()
            bm25_hits = self._bm25.search(query, limit=top_k, file_filter=file_filter)
            return [
                SearchHit(chunk=h.chunk, score=round(h.score, 6), bm25_rank=i)
                for i, h in enumerate(bm25_hits, start=1)
            ]

        # Hibrit mod (Bilge Dense + Turkce BM25 -> RRF)
        self._ensure_bm25_loaded()
        q_vec = self._embedder.embed_query(query)
        dense_hits = self._vector_store.search(q_vec, limit=limit, file_filter=file_filter)
        bm25_hits = self._bm25.search(query, limit=limit, file_filter=file_filter)

        fused = fuse_rrf(
            dense_hits=dense_hits,
            bm25_hits=bm25_hits,
            k=self._settings.rrf_k,
            dense_weight=self._settings.dense_weight,
            bm25_weight=self._settings.bm25_weight,
        )
        return fused[:top_k]

    def get_context_window(
        self,
        file_identifier: str,
        chunk_index: int,
        window: int = 1,
    ) -> list[DocumentChunk]:
        return self._tracker.get_context_window(file_identifier, chunk_index, window)

    def list_indexed_docs(self) -> list[dict]:
        return self._tracker.list_files()

    def close(self) -> None:
        self._embedder.unload()
        self._vector_store.close()
        self._tracker.close()