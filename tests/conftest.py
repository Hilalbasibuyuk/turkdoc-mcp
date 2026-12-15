import hashlib
import math
from pathlib import Path

import pytest


class FakeEmbedder:
    """Testler icin GPU gerektirmeyen deterministik sahte embedder."""

    def __init__(self, dim: int = 16) -> None:
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [((digest[i % len(digest)] / 255.0) - 0.5) for i in range(self._dim)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)

    def unload(self) -> None:
        return None


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder(dim=16)


@pytest.fixture
def sample_docs_dir(tmp_path: Path) -> Path:
    docs = tmp_path / "docs"
    (docs / "sozlesmeler").mkdir(parents=True)
    (docs / "ik" / "bordrolar").mkdir(parents=True)

    (docs / "sozlesmeler" / "hizmet.txt").write_text(
        "Md. 1: Teslim gecikmesinde gunluk binde iki kesinti uygulanir.\n\n"
        "Md. 2: Yetkili TC 10000000146, IBAN TR33 0006 1005 1978 6457 8413 26.",
        encoding="utf-8",
    )
    (docs / "ik" / "bordrolar" / "ocak.txt").write_text(
        "Ocak ayi gizli maas bordrosu ve prim tablosu.",
        encoding="utf-8",
    )
    return docs