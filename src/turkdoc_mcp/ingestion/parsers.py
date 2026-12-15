import logging
from pathlib import Path

import pymupdf
from docx import Document

from turkdoc_mcp.ingestion.models import ParsedPage

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx", ".md", ".txt"})


def validate_path_in_root(file_path: Path, root_dir: Path) -> Path:
    """Dosya yolunun izin verilen kok klasor icinde kaldigini dogrular."""
    resolved_root = root_dir.resolve()
    resolved_file = file_path.resolve()
    if not resolved_file.is_relative_to(resolved_root):
        raise ValueError(f"Guvenlik ihlali: '{file_path}' izin verilen klasor disinda.")
    return resolved_file


def _parse_pdf(file_path: Path, rel_path: str) -> list[ParsedPage]:
    pages: list[ParsedPage] = []
    with pymupdf.open(file_path) as doc:
        for idx, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if text:
                pages.append(
                    ParsedPage(
                        rel_path=rel_path,
                        file_name=file_path.name,
                        page_number=idx,
                        text=text,
                    )
                )
    return pages


def _parse_docx(file_path: Path, rel_path: str) -> list[ParsedPage]:
    doc = Document(str(file_path))
    blocks: list[str] = []

    for para in doc.paragraphs:
        cleaned = para.text.strip()
        if cleaned:
            blocks.append(cleaned)

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(" | ".join(cells))

    full_text = "\n\n".join(blocks).strip()
    if not full_text:
        return []
    return [
        ParsedPage(
            rel_path=rel_path,
            file_name=file_path.name,
            page_number=1,
            text=full_text,
        )
    ]


def _parse_text(file_path: Path, rel_path: str) -> list[ParsedPage]:
    text = file_path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return []
    return [
        ParsedPage(
            rel_path=rel_path,
            file_name=file_path.name,
            page_number=1,
            text=text,
        )
    ]


def parse_document(file_path: Path, root_dir: Path) -> list[ParsedPage]:
    """Desteklenen uzantilardaki dokumani sayfa bazli olarak ayristirir."""
    resolved_root = root_dir.resolve()
    resolved_file = validate_path_in_root(file_path, resolved_root)
    ext = resolved_file.suffix.lower()

    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Desteklenmeyen dosya uzantisi: {ext}")

    rel_path = resolved_file.relative_to(resolved_root).as_posix()

    if ext == ".pdf":
        return _parse_pdf(resolved_file, rel_path)
    if ext == ".docx":
        return _parse_docx(resolved_file, rel_path)
    return _parse_text(resolved_file, rel_path)
