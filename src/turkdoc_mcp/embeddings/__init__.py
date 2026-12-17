from typing import Any

from turkdoc_mcp.embeddings.base import Embedder

__all__ = ["Embedder"]


def __getattr__(name: str) -> Any:
    if name == "BilgeEmbedder":
        from turkdoc_mcp.embeddings.bilge import BilgeEmbedder

        return BilgeEmbedder
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")