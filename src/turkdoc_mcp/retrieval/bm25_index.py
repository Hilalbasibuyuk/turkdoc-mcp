import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from turkdoc_mcp.ingestion.models import DocumentChunk

_TOKEN_RE = re.compile(r"[a-zçğıöşü0-9]+")


def turkish_lower(text: str) -> str:
    """Turkce I/İ donusumunu dogru yaparak kucuk harfe cevirir."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def tokenize_turkish(text: str) -> list[str]:
    return _TOKEN_RE.findall(turkish_lower(text))


@dataclass(slots=True)
class BM25Hit:
    chunk: DocumentChunk
    score: float


class TurkishBM25Index:
    """Bellek ici hizli Turkce BM25 anahtar kelime arama motoru."""

    def __init__(self) -> None:
        self._chunks: list[DocumentChunk] = []
        self._bm25: BM25Okapi | None = None

    @property
    def is_ready(self) -> bool:
        return self._bm25 is not None

    def rebuild(self, chunks: list[DocumentChunk]) -> None:
        self._chunks = list(chunks)
        if not self._chunks:
            self._bm25 = None
            return
        corpus = [tokenize_turkish(c.text) or [""] for c in self._chunks]
        self._bm25 = BM25Okapi(corpus)

    def search(
        self,
        query: str,
        limit: int = 20,
        file_filter: str | None = None,
    ) -> list[BM25Hit]:
        if self._bm25 is None or not self._chunks:
            return []

        tokens = tokenize_turkish(query)
        if not tokens:
            return []

        scores = self._bm25.get_scores(tokens)
        scored_indices: list[tuple[int, float]] = []

        for idx, score in enumerate(scores):
            if score <= 0.0:
                continue
            chunk = self._chunks[idx]
            if file_filter and file_filter not in (chunk.rel_path, chunk.file_name):
                continue
            scored_indices.append((idx, float(score)))

        scored_indices.sort(key=lambda item: item[1], reverse=True)
        return [
            BM25Hit(chunk=self._chunks[idx], score=score)
            for idx, score in scored_indices[:limit]
        ]