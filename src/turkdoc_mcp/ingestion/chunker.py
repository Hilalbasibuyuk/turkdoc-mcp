import re

from turkdoc_mcp.ingestion.models import DocumentChunk, ParsedPage

# Yaygin Turkce kisaltmalar ve madde numaralarindan sonra cumle bolmeyi engeller
_ABBREV_PATTERN = (
    r"(?<!\bMd)(?<!\bDr)(?<!\bProf)(?<!\bAv)(?<!\bNo)"
    r"(?<!\bvb)(?<!\bvs)(?<!\byy)(?<!\bBkz)(?<!\bT\.C)"
)
_SENTENCE_SPLIT_RE = re.compile(rf"{_ABBREV_PATTERN}(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"'(])")
_WHITESPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WHITESPACE_RE.sub(" ", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def _split_oversized(text: str, target_chars: int, overlap_chars: int) -> list[str]:
    """Noktalama icermeyen cok uzun bloklari kelime sinirindan boler."""
    words = text.split()
    pieces: list[str] = []
    current: list[str] = []
    current_len = 0

    for word in words:
        added = len(word) + (1 if current else 0)
        if current and current_len + added > target_chars:
            pieces.append(" ".join(current))
            # Ortusme kadar son kelimeleri tasi
            tail: list[str] = []
            tail_len = 0
            for w in reversed(current):
                if tail_len + len(w) + (1 if tail else 0) > overlap_chars:
                    break
                tail.append(w)
                tail_len += len(w) + (1 if len(tail) > 1 else 0)
            current = list(reversed(tail))
            current_len = sum(len(w) for w in current) + max(0, len(current) - 1)
        current.append(word)
        current_len += len(word) + (1 if len(current) > 1 else 0)

    if current:
        pieces.append(" ".join(current))
    return pieces


def _split_into_units(text: str, target_chars: int, overlap_chars: int) -> list[str]:
    units: list[str] = []
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    for para in paragraphs:
        if len(para) <= target_chars:
            units.append(para)
            continue
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]
        for sent in sentences:
            if len(sent) <= target_chars:
                units.append(sent)
            else:
                units.extend(_split_oversized(sent, target_chars, overlap_chars))
    return units


def chunk_pages(
    pages: list[ParsedPage],
    target_chars: int = 1800,
    overlap_chars: int = 250,
) -> list[DocumentChunk]:
    """Sayfalari Turkce paragraf/cumle butunlugunu koruyarak parcalara ayirir."""
    if overlap_chars >= target_chars:
        raise ValueError("overlap_chars degeri target_chars degerinden kucuk olmalidir.")

    chunks: list[DocumentChunk] = []
    chunk_index = 0

    for page in pages:
        cleaned = _normalize_text(page.text)
        if not cleaned:
            continue

        units = _split_into_units(cleaned, target_chars, overlap_chars)
        buffer: list[str] = []
        buffer_len = 0

        for unit in units:
            sep_len = 2 if buffer else 0
            if buffer and buffer_len + sep_len + len(unit) > target_chars:
                chunk_text = "\n\n".join(buffer)
                chunks.append(
                    DocumentChunk(
                        chunk_id=DocumentChunk.make_id(page.rel_path, chunk_index),
                        rel_path=page.rel_path,
                        file_name=page.file_name,
                        page_number=page.page_number,
                        chunk_index=chunk_index,
                        text=chunk_text,
                    )
                )
                chunk_index += 1

                # Ortusme (overlap) icin onceki parcanin son birimlerini sakla
                overlap_buf: list[str] = []
                overlap_len = 0
                for prev in reversed(buffer):
                    extra = len(prev) + (2 if overlap_buf else 0)
                    if overlap_len + extra > overlap_chars:
                        break
                    overlap_buf.append(prev)
                    overlap_len += extra
                buffer = list(reversed(overlap_buf))
                buffer_len = overlap_len

            buffer.append(unit)
            buffer_len += len(unit) + (2 if len(buffer) > 1 else 0)

        if buffer:
            chunk_text = "\n\n".join(buffer)
            chunks.append(
                DocumentChunk(
                    chunk_id=DocumentChunk.make_id(page.rel_path, chunk_index),
                    rel_path=page.rel_path,
                    file_name=page.file_name,
                    page_number=page.page_number,
                    chunk_index=chunk_index,
                    text=chunk_text,
                )
            )
            chunk_index += 1

    return chunks