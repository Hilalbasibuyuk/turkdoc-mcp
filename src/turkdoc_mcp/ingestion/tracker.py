import hashlib
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from turkdoc_mcp.ingestion.models import DocumentChunk
from turkdoc_mcp.ingestion.parsers import SUPPORTED_EXTENSIONS


@dataclass(slots=True)
class FileCandidate:
    rel_path: str
    abs_path: Path
    sha256: str
    mtime: float


@dataclass(slots=True)
class SyncPlan:
    to_process: list[FileCandidate]
    to_delete: list[str]
    unchanged_count: int


def compute_sha256(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            hasher.update(block)
    return hasher.hexdigest()


class DocumentTracker:
    """SQLite tabanli artimli dosya ozeti ve parca deposu."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS files (
                    rel_path TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    rel_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    FOREIGN KEY (rel_path) REFERENCES files(rel_path) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_file_idx
                ON chunks (rel_path, chunk_index);

                CREATE INDEX IF NOT EXISTS idx_chunks_name_idx
                ON chunks (file_name, chunk_index);
                """
            )

    def plan_sync(self, docs_dir: Path, force_reindex: bool = False) -> SyncPlan:
        """Klasoru tarar; yeni, degisen ve silinen dosyalari ayirir."""
        root = docs_dir.resolve()
        if not root.exists():
            raise FileNotFoundError(f"Dokuman klasoru bulunamadi: {root}")

        with self._lock:
            rows = self._conn.execute("SELECT rel_path, sha256 FROM files").fetchall()
            stored = {row["rel_path"]: row["sha256"] for row in rows}

        discovered: dict[str, Path] = {}
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                rel_path = path.relative_to(root).as_posix()
                discovered[rel_path] = path

        to_process: list[FileCandidate] = []
        unchanged_count = 0

        for rel_path, abs_path in sorted(discovered.items()):
            digest = compute_sha256(abs_path)
            if not force_reindex and stored.get(rel_path) == digest:
                unchanged_count += 1
                continue
            to_process.append(
                FileCandidate(
                    rel_path=rel_path,
                    abs_path=abs_path,
                    sha256=digest,
                    mtime=abs_path.stat().st_mtime,
                )
            )

        to_delete = sorted(set(stored.keys()) - set(discovered.keys()))
        return SyncPlan(
            to_process=to_process,
            to_delete=to_delete,
            unchanged_count=unchanged_count,
        )

    def upsert_file(self, candidate: FileCandidate, chunks: list[DocumentChunk]) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM files WHERE rel_path = ?", (candidate.rel_path,))
            self._conn.execute(
                """
                INSERT INTO files (rel_path, file_name, sha256, mtime, chunk_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate.rel_path,
                    candidate.abs_path.name,
                    candidate.sha256,
                    candidate.mtime,
                    len(chunks),
                    now_iso,
                ),
            )
            self._conn.executemany(
                """
                INSERT INTO chunks (chunk_id, rel_path, file_name, page_number, chunk_index, text)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (c.chunk_id, c.rel_path, c.file_name, c.page_number, c.chunk_index, c.text)
                    for c in chunks
                ],
            )

    def delete_file(self, rel_path: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM files WHERE rel_path = ?", (rel_path,))

    def get_all_chunks(self) -> list[DocumentChunk]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT chunk_id, rel_path, file_name, page_number, chunk_index, text
                FROM chunks
                ORDER BY rel_path, chunk_index
                """
            ).fetchall()
        return [
            DocumentChunk(
                chunk_id=r["chunk_id"],
                rel_path=r["rel_path"],
                file_name=r["file_name"],
                page_number=r["page_number"],
                chunk_index=r["chunk_index"],
                text=r["text"],
            )
            for r in rows
        ]

    def get_context_window(
        self,
        file_identifier: str,
        chunk_index: int,
        window: int = 1,
    ) -> list[DocumentChunk]:
        """Hedef parcanin oncesi ve sonrasindaki komsu parcalari getirir."""
        low = max(0, chunk_index - window)
        high = chunk_index + window
        with self._lock:
            # Once tam rel_path eslesmesi, yoksa file_name eslesmesi dene
            target = self._conn.execute(
                "SELECT rel_path FROM files WHERE rel_path = ?", (file_identifier,)
            ).fetchone()
            if target is None:
                target = self._conn.execute(
                    "SELECT rel_path FROM files WHERE file_name = ? LIMIT 1", (file_identifier,)
                ).fetchone()
            if target is None:
                return []

            rows = self._conn.execute(
                """
                SELECT chunk_id, rel_path, file_name, page_number, chunk_index, text
                FROM chunks
                WHERE rel_path = ? AND chunk_index BETWEEN ? AND ?
                ORDER BY chunk_index ASC
                """,
                (target["rel_path"], low, high),
            ).fetchall()

        return [
            DocumentChunk(
                chunk_id=r["chunk_id"],
                rel_path=r["rel_path"],
                file_name=r["file_name"],
                page_number=r["page_number"],
                chunk_index=r["chunk_index"],
                text=r["text"],
            )
            for r in rows
        ]

    def list_files(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT rel_path, file_name, chunk_count, updated_at
                FROM files
                ORDER BY rel_path ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()