import atexit
import logging
import time
from collections import Counter
from dataclasses import dataclass

from mcp.server.fastmcp import FastMCP

from turkdoc_mcp.config import Settings, configure_logging
from turkdoc_mcp.embeddings import BilgeEmbedder
from turkdoc_mcp.ingestion import DocumentTracker
from turkdoc_mcp.retrieval import HybridEngine, LocalVectorStore
from turkdoc_mcp.retrieval.hybrid import SearchMode
from turkdoc_mcp.security import AuditLogger, PolicyEngine, TurkishPIIRedactor
from turkdoc_mcp.security.audit import AuditStatus

logger = logging.getLogger(__name__)


@dataclass
class ServerRuntime:
    """MCP sunucusunun tum bagimliliklarini ve yasam dongusunu tutar."""

    settings: Settings
    engine: HybridEngine
    policy: PolicyEngine
    redactor: TurkishPIIRedactor
    audit: AuditLogger

    @classmethod
    def from_settings(cls, settings: Settings) -> "ServerRuntime":
        settings.ensure_dirs()
        db_path = settings.data_dir / "state.db"

        embedder = BilgeEmbedder(
            model_name=settings.model_name,
            device=settings.device,
            batch_size=settings.batch_size,
            idle_timeout_sec=settings.idle_timeout_sec,
            vector_dim=settings.vector_dim,
        )
        tracker = DocumentTracker(db_path)
        vector_store = LocalVectorStore(
            storage_path=settings.data_dir / "qdrant",
            vector_dim=settings.vector_dim,
        )
        engine = HybridEngine(
            settings=settings,
            embedder=embedder,
            tracker=tracker,
            vector_store=vector_store,
        )
        policy = PolicyEngine.from_yaml(
            policy_path=settings.policy_file,
            default_action=settings.default_policy,  # type: ignore[arg-type]
        )
        redactor = TurkishPIIRedactor()
        audit = AuditLogger(db_path)

        return cls(
            settings=settings,
            engine=engine,
            policy=policy,
            redactor=redactor,
            audit=audit,
        )

    def close(self) -> None:
        self.engine.close()
        self.audit.close()


def _resolve_audit_status(
    accessed_files: list[str],
    blocked_files: list[str],
    pii_counts: dict[str, int],
) -> AuditStatus:
    if blocked_files and accessed_files:
        return "partial"
    if blocked_files and not accessed_files:
        return "blocked"
    if sum(pii_counts.values()) > 0:
        return "masked"
    return "allowed"


def create_mcp_server(runtime: ServerRuntime) -> FastMCP:
    """Yapilandirilmis FastMCP sunucu ornegini olusturur."""
    mcp = FastMCP(
        name="turkdoc-mcp",
        instructions=(
            "Yerel Turkce dokumanlarda Bilge-embedding-1B ve BM25 hibrit aramasi yapan, "
            "KVKK maskeleme ve klasor erisim politikasi uygulayan guvenli MCP sunucusu."
        ),
    )

    @mcp.tool()
    def search_documents(
        query: str,
        top_k: int = 5,
        mode: SearchMode = "hybrid",
        file_filter: str | None = None,
    ) -> str:
        """Indekslenmis yerel Turkce dokumanlarda hibrit (anlamsal + anahtar kelime) arama yapar.

        Args:
            query: Turkce arama sorgusu.
            top_k: Dondurulecek en alakali parca sayisi (1-15).
            mode: Arama modu ("hybrid", "dense" veya "bm25").
            file_filter: Opsiyonel dosya adi veya goreli yol filtresi.
        """
        start = time.perf_counter()
        safe_top_k = max(1, min(top_k, 15))
        raw_limit = max(safe_top_k * 3, 15)

        raw_hits = runtime.engine.search(
            query=query,
            top_k=raw_limit,
            mode=mode,
            file_filter=file_filter,
            candidate_limit=max(raw_limit, 20),
        )

        permitted_blocks: list[str] = []
        accessed_files: list[str] = []
        blocked_files: list[str] = []
        pii_counter: Counter[str] = Counter()

        for rank, hit in enumerate(raw_hits, start=1):
            if len(permitted_blocks) >= safe_top_k:
                break

            rel_path = hit.chunk.rel_path
            decision = runtime.policy.evaluate(rel_path)

            if decision.action == "deny":
                if rank <= safe_top_k and rel_path not in blocked_files:
                    blocked_files.append(rel_path)
                continue

            text = hit.chunk.text
            policy_badge = "ALLOW"

            if decision.action == "mask_pii":
                redaction = runtime.redactor.redact(text)
                text = redaction.text
                pii_counter.update(redaction.counts)
                policy_badge = (
                    f"MASK_PII ({redaction.total_masked} veri maskelendi)"
                    if redaction.total_masked > 0
                    else "MASK_PII (temiz)"
                )

            accessed_files.append(rel_path)
            idx = len(permitted_blocks) + 1
            permitted_blocks.append(
                f"### [{idx}] `{rel_path}` — Sayfa {hit.chunk.page_number} "
                f"(Parca #{hit.chunk.chunk_index} | Skor: {hit.score:.4f} | Politika: {policy_badge})\n\n"
                f"{text}"
            )

        latency_ms = (time.perf_counter() - start) * 1000.0
        pii_counts = dict(pii_counter)
        status = _resolve_audit_status(accessed_files, blocked_files, pii_counts)

        runtime.audit.log_event(
            tool_name="search_documents",
            query=query,
            accessed_files=sorted(set(accessed_files)),
            blocked_files=sorted(set(blocked_files)),
            pii_counts=pii_counts,
            status=status,
            latency_ms=latency_ms,
        )

        if not permitted_blocks:
            if blocked_files:
                return (
                    "Erisim engellendi: Eslesen dokumanlar aktif guvenlik politikasi "
                    f"geregi kapali ({', '.join(sorted(set(blocked_files)))})."
                )
            return "Sorguyla eslesen dokuman parcasi bulunamadi. Once `index_folder` aracini calistirin."

        header_notes: list[str] = [
            f"**Sorgu:** {query} | **Mod:** `{mode}` | **Sure:** {latency_ms:.1f} ms"
        ]
        if pii_counts:
            summary = ", ".join(f"{k}: {v}" for k, v in pii_counts.items())
            header_notes.append(f"**KVKK Korumasi:** Ciktida hassas veriler maskelendi ({summary}).")
        if blocked_files:
            header_notes.append(
                f"**Politika Engeli:** {len(set(blocked_files))} yasakli dosya sonuclardan cikarildi."
            )

        return "\n".join(header_notes) + "\n\n---\n\n" + "\n\n---\n\n".join(permitted_blocks)

    @mcp.tool()
    def index_folder(force_reindex: bool = False) -> str:
        """Yapilandirilmis yerel dokuman klasorunu artimli (SHA-256) olarak indeksler.

        Args:
            force_reindex: True ise degismemis dosyalar da bastan indekslenir.
        """
        report = runtime.engine.sync_folder(force_reindex=force_reindex)
        vram_info = f"{report.peak_vram_mb} MB" if report.peak_vram_mb is not None else "CPU"
        lines = [
            f"**Indeksleme Tamamlandi** (`{runtime.settings.docs_dir}`)",
            f"- Islenen dosya: {report.processed_files}",
            f"- Degismedigi icin atlanan: {report.skipped_files}",
            f"- Indeksten silinen: {report.deleted_files}",
            f"- Olusturulan parca: {report.indexed_chunks}",
            f"- Sure: {report.elapsed_sec} sn | Pik VRAM: {vram_info}",
        ]
        if report.errors:
            lines.append("- Hatalar: " + "; ".join(report.errors))
        return "\n".join(lines)

    @mcp.tool()
    def get_context_window(
        file_name: str,
        chunk_index: int,
        window: int = 1,
    ) -> str:
        """Bulunan bir parcanin oncesindeki ve sonrasindaki komsu parcalari getirir.

        Args:
            file_name: Dosyanin goreli yolu (rel_path) veya dosya adi.
            chunk_index: Arama sonucunda donen parca sira numarasi.
            window: Oncesi ve sonrasindan eklenecek komsu parca sayisi (1-3).
        """
        start = time.perf_counter()
        safe_window = max(1, min(window, 3))
        chunks = runtime.engine.get_context_window(file_name, chunk_index, safe_window)

        if not chunks:
            return f"Belirtilen dosya veya parca bulunamadi: `{file_name}` (#{chunk_index})"

        rel_path = chunks[0].rel_path
        decision = runtime.policy.evaluate(rel_path)
        latency_ms = (time.perf_counter() - start) * 1000.0

        if decision.action == "deny":
            runtime.audit.log_event(
                tool_name="get_context_window",
                query=f"{rel_path}#{chunk_index}",
                accessed_files=[],
                blocked_files=[rel_path],
                pii_counts={},
                status="blocked",
                latency_ms=latency_ms,
            )
            return f"Erisim engellendi: `{rel_path}` ({decision.reason})."

        combined = "\n\n".join(
            f"[Sayfa {c.page_number} | Parca #{c.chunk_index}]\n{c.text}" for c in chunks
        )
        pii_counts: dict[str, int] = {}
        if decision.action == "mask_pii":
            redaction = runtime.redactor.redact(combined)
            combined = redaction.text
            pii_counts = redaction.counts

        status: AuditStatus = "masked" if pii_counts else "allowed"
        runtime.audit.log_event(
            tool_name="get_context_window",
            query=f"{rel_path}#{chunk_index}",
            accessed_files=[rel_path],
            blocked_files=[],
            pii_counts=pii_counts,
            status=status,
            latency_ms=latency_ms,
        )

        pages = sorted({c.page_number for c in chunks})
        page_range = f"{pages[0]}-{pages[-1]}" if len(pages) > 1 else str(pages[0])
        return f"**Genisletilmis Baglam:** `{rel_path}` (Sayfa {page_range})\n\n{combined}"

    @mcp.tool()
    def list_indexed_docs() -> str:
        """Hafizada indekslenmis tum yerel dokumanlari ve aktif erisim politikalarini listeler."""
        files = runtime.engine.list_indexed_docs()
        if not files:
            return "Henuz indekslenmis dokuman yok. Once `index_folder` aracini calistirin."

        lines = [f"**Indekslenmis Dokumanlar ({len(files)} dosya):**", ""]
        for item in files:
            rel_path = item["rel_path"]
            action = runtime.policy.evaluate(rel_path).action.upper()
            lines.append(
                f"- `{rel_path}` | {item['chunk_count']} parca | Politika: `{action}` | "
                f"Guncelleme: {item['updated_at'][:19]}Z"
            )
        return "\n".join(lines)

    @mcp.tool()
    def get_audit_scorecard(days: int = 30) -> str:
        """Son N gundeki ajan erisimlerini, KVKK maskelemelerini ve politika ihlallerini raporlar.

        Args:
            days: Raporlanacak gun araligi (varsayilan 30).
        """
        safe_days = max(1, min(days, 365))
        card = runtime.audit.build_scorecard(days=safe_days)
        return AuditLogger.format_markdown(card)

    return mcp


def run_stdio_server(settings: Settings) -> None:
    """Sunucuyu MCP stdio modunda baslatir."""
    configure_logging(settings.log_level)
    runtime = ServerRuntime.from_settings(settings)
    atexit.register(runtime.close)

    logger.info(
        "turkdoc-mcp baslatiliyor | docs_dir=%s | data_dir=%s | policy=%s",
        settings.docs_dir,
        settings.data_dir,
        settings.policy_file or f"default({settings.default_policy})",
    )
    mcp = create_mcp_server(runtime)
    mcp.run(transport="stdio")