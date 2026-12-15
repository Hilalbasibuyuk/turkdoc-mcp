import json
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

AuditStatus = Literal["allowed", "masked", "blocked", "partial"]


@dataclass(slots=True)
class AuditScorecard:
    period_days: int
    total_calls: int
    blocked_calls: int
    masked_calls: int
    total_blocked_files: int
    total_pii_masked: int
    pii_breakdown: dict[str, int] = field(default_factory=dict)
    top_accessed_files: list[tuple[str, int]] = field(default_factory=list)
    top_blocked_files: list[tuple[str, int]] = field(default_factory=list)
    avg_latency_ms: float = 0.0
    grade: str = "A"


class AuditLogger:
    """SQLite tabanli ajan denetim izi ve guvenlik karnesi ureticisi."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    query TEXT,
                    accessed_files TEXT NOT NULL,
                    blocked_files TEXT NOT NULL,
                    pii_counts TEXT NOT NULL,
                    total_pii_masked INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    latency_ms REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_audit_timestamp
                ON audit_logs (timestamp);
                """
            )

    def log_event(
        self,
        tool_name: str,
        query: str | None,
        accessed_files: list[str],
        blocked_files: list[str],
        pii_counts: dict[str, int],
        status: AuditStatus,
        latency_ms: float,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        total_pii = sum(pii_counts.values())
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO audit_logs (
                    timestamp, tool_name, query, accessed_files,
                    blocked_files, pii_counts, total_pii_masked, status, latency_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso,
                    tool_name,
                    query,
                    json.dumps(accessed_files, ensure_ascii=False),
                    json.dumps(blocked_files, ensure_ascii=False),
                    json.dumps(pii_counts, ensure_ascii=False),
                    total_pii,
                    status,
                    round(latency_ms, 2),
                ),
            )

    def build_scorecard(self, days: int = 30) -> AuditScorecard:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_logs WHERE timestamp >= ? ORDER BY id DESC",
                (since,),
            ).fetchall()

        if not rows:
            return AuditScorecard(
                period_days=days,
                total_calls=0,
                blocked_calls=0,
                masked_calls=0,
                total_blocked_files=0,
                total_pii_masked=0,
                grade="A",
            )

        pii_counter: Counter[str] = Counter()
        accessed_counter: Counter[str] = Counter()
        blocked_counter: Counter[str] = Counter()
        blocked_calls = 0
        masked_calls = 0
        total_latency = 0.0

        for row in rows:
            total_latency += float(row["latency_ms"])
            accessed = json.loads(row["accessed_files"])
            blocked = json.loads(row["blocked_files"])
            pii = json.loads(row["pii_counts"])

            accessed_counter.update(accessed)
            blocked_counter.update(blocked)
            pii_counter.update(pii)

            if blocked or row["status"] == "blocked":
                blocked_calls += 1
            if int(row["total_pii_masked"]) > 0:
                masked_calls += 1

        total_calls = len(rows)
        violation_ratio = blocked_calls / total_calls
        if violation_ratio == 0:
            grade = "A"
        elif violation_ratio < 0.10:
            grade = "B"
        elif violation_ratio < 0.25:
            grade = "C"
        else:
            grade = "D"

        return AuditScorecard(
            period_days=days,
            total_calls=total_calls,
            blocked_calls=blocked_calls,
            masked_calls=masked_calls,
            total_blocked_files=sum(blocked_counter.values()),
            total_pii_masked=sum(pii_counter.values()),
            pii_breakdown=dict(pii_counter.most_common()),
            top_accessed_files=accessed_counter.most_common(5),
            top_blocked_files=blocked_counter.most_common(5),
            avg_latency_ms=round(total_latency / total_calls, 1),
            grade=grade,
        )

    @staticmethod
    def format_markdown(card: AuditScorecard) -> str:
        lines = [
            f"# Ajan Guvenlik ve Denetim Karnesi (Son {card.period_days} Gun)",
            "",
            f"- **Uyum Notu:** `{card.grade}`",
            f"- **Toplam Ajan Cagrisi:** {card.total_calls}",
            f"- **KVKK Maskeleme Uygulanan Cagri:** {card.masked_calls} (Toplam **{card.total_pii_masked}** hassas veri korundu)",
            f"- **Yetkisiz Erisim Engelleme:** {card.blocked_calls} cagride **{card.total_blocked_files}** yasakli dosya bloklandi",
            f"- **Ortalama Yanit Suresi:** {card.avg_latency_ms} ms",
        ]

        if card.pii_breakdown:
            lines.append("")
            lines.append("## Maskelenen KVKK Veri Dagilimi")
            for label, count in card.pii_breakdown.items():
                lines.append(f"- **{label}:** {count}")

        if card.top_blocked_files:
            lines.append("")
            lines.append("## En Cok Engellenen Dosyalar (Politika Ihlali)")
            for fname, count in card.top_blocked_files:
                lines.append(f"- `{fname}` ({count} girisim)")

        if card.top_accessed_files:
            lines.append("")
            lines.append("## En Cok Erisilen Dosyalar")
            for fname, count in card.top_accessed_files:
                lines.append(f"- `{fname}` ({count} erisim)")

        return "\n".join(lines)

    def close(self) -> None:
        with self._lock:
            self._conn.close()