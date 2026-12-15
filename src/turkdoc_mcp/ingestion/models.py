import uuid
from dataclasses import dataclass


@dataclass(slots=True)
class ParsedPage:
    """Bir dokumandan okunan tek sayfa (veya bolum) metni."""

    rel_path: str
    file_name: str
    page_number: int
    text: str


@dataclass(slots=True)
class DocumentChunk:
    """Indekslenmeye hazir tek bir metin parcasi."""

    chunk_id: str
    rel_path: str
    file_name: str
    page_number: int
    chunk_index: int
    text: str

    @staticmethod
    def make_id(rel_path: str, chunk_index: int) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{rel_path}::{chunk_index}"))