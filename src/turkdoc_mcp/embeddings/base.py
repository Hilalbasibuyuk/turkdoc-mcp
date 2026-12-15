from typing import Protocol


class Embedder(Protocol):
    """Tum embedding saglayicilari icin ortak sozlesme."""

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...

    def unload(self) -> None: ...