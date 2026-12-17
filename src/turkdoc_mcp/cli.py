import argparse
import sys
import time
from collections import Counter
from pathlib import Path

from turkdoc_mcp.config import Settings, configure_logging
from turkdoc_mcp.security import AuditLogger
from turkdoc_mcp.server import ServerRuntime, _resolve_audit_status, run_stdio_server
from turkdoc_mcp.setup_wizard import run_setup_wizard


def _ensure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _build_settings(args: argparse.Namespace) -> Settings:
    overrides: dict[str, object] = {}
    if getattr(args, "docs_dir", None):
        overrides["docs_dir"] = Path(args.docs_dir)
    if getattr(args, "data_dir", None):
        overrides["data_dir"] = Path(args.data_dir)
    if getattr(args, "policy", None):
        overrides["policy_file"] = Path(args.policy)
    if getattr(args, "device", None):
        overrides["device"] = args.device
    if getattr(args, "batch_size", None):
        overrides["batch_size"] = args.batch_size
    if getattr(args, "idle_timeout", None) is not None:
        overrides["idle_timeout_sec"] = args.idle_timeout
    return Settings(**overrides)


def _cmd_index(args: argparse.Namespace) -> int:
    _ensure_utf8_stdout()
    settings = _build_settings(args)
    configure_logging(settings.log_level)
    runtime = ServerRuntime.from_settings(settings)
    try:
        report = runtime.engine.sync_folder(force_reindex=args.force)
        print(f"Klasor: {settings.docs_dir.resolve()}")
        print(
            f"Islenen: {report.processed_files} | Atlanan: {report.skipped_files} | "
            f"Silinen: {report.deleted_files} | Parca: {report.indexed_chunks}"
        )
        print(f"Sure: {report.elapsed_sec} sn | Pik VRAM: {report.peak_vram_mb or 'CPU'}")
        if report.errors:
            print("Hatalar:", "; ".join(report.errors))
            return 1
        return 0
    finally:
        runtime.close()


def _cmd_search(args: argparse.Namespace) -> int:
    _ensure_utf8_stdout()
    settings = _build_settings(args)
    configure_logging(settings.log_level)
    runtime = ServerRuntime.from_settings(settings)
    try:
        start = time.perf_counter()
        raw_hits = runtime.engine.search(
            query=args.query,
            top_k=max(args.top_k * 3, 15),
            mode=args.mode,
            file_filter=args.file,
        )

        shown = 0
        accessed: list[str] = []
        blocked: list[str] = []
        pii_counter: Counter[str] = Counter()

        for hit in raw_hits:
            if shown >= args.top_k:
                break
            rel_path = hit.chunk.rel_path
            decision = runtime.policy.evaluate(rel_path)
            if decision.action == "deny":
                blocked.append(rel_path)
                continue

            text = hit.chunk.text
            if decision.action == "mask_pii":
                redaction = runtime.redactor.redact(text)
                text = redaction.text
                pii_counter.update(redaction.counts)

            accessed.append(rel_path)
            shown += 1
            print(
                f"\n[{shown}] {rel_path} (Sayfa {hit.chunk.page_number} | "
                f"Parca #{hit.chunk.chunk_index} | Skor: {hit.score:.4f} | {decision.action.upper()})"
            )
            print("-" * 72)
            print(text)

        latency_ms = (time.perf_counter() - start) * 1000.0
        pii_counts = dict(pii_counter)
        runtime.audit.log_event(
            tool_name="cli_search",
            query=args.query,
            accessed_files=sorted(set(accessed)),
            blocked_files=sorted(set(blocked)),
            pii_counts=pii_counts,
            status=_resolve_audit_status(accessed, blocked, pii_counts),
            latency_ms=latency_ms,
        )

        if shown == 0:
            print("Gosterilecek sonuc yok (eslesme bulunamadi veya politika engeli).")
        if blocked:
            print(f"\n[Politika] {len(set(blocked))} yasakli dosya engellendi: {', '.join(sorted(set(blocked)))}")
        if pii_counts:
            print(f"[KVKK] Maskelenen veriler: {pii_counts}")
        print(f"\nSure: {latency_ms:.1f} ms")
        return 0
    finally:
        runtime.close()


def _cmd_audit(args: argparse.Namespace) -> int:
    _ensure_utf8_stdout()
    settings = _build_settings(args)
    db_path = settings.data_dir / "state.db"
    if not db_path.exists():
        print(f"Denetim veritabani bulunamadi: {db_path}")
        return 1
    audit = AuditLogger(db_path)
    try:
        card = audit.build_scorecard(days=args.days)
        print(AuditLogger.format_markdown(card))
        return 0
    finally:
        audit.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="turkdoc-mcp",
        description="KVKK korumali, Bilge-embedding-1B tabanli yerel hibrit Turkce dokuman MCP sunucusu.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Ortak bayraklar icin yardimci
    def add_common_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--docs-dir", type=str, help="Indekslenecek yerel dokuman klasoru")
        p.add_argument("--data-dir", type=str, help="Qdrant ve SQLite veri klasoru")
        p.add_argument("--policy", type=str, help="Erisim politikasi YAML dosyasi (policy.yaml)")
        p.add_argument("--device", choices=["auto", "cuda", "cpu"], help="Calisma cihazi")
        p.add_argument("--batch-size", type=int, help="Embedding batch boyutu (varsayilan: 4)")
        p.add_argument("--idle-timeout", type=int, help="Model bellek bosaltma suresi (sn)")

    p_serve = sub.add_parser("serve", help="MCP sunucusunu stdio modunda baslatir")
    add_common_flags(p_serve)

    p_index = sub.add_parser("index", help="Dokuman klasorunu artimli olarak indeksler")
    add_common_flags(p_index)
    p_index.add_argument("--force", action="store_true", help="Tum dosyalari bastan indeksle")

    p_search = sub.add_parser("search", help="Terminalden hizli hibrit arama yapar")
    p_search.add_argument("query", type=str, help="Turkce arama sorgusu")
    p_search.add_argument("--top-k", type=int, default=5, help="Dondurulecek sonuc sayisi")
    p_search.add_argument("--mode", choices=["hybrid", "dense", "bm25"], default="hybrid")
    p_search.add_argument("--file", type=str, help="Opsiyonel dosya filtresi")
    add_common_flags(p_search)

    p_audit = sub.add_parser("audit", help="Ajan Guvenlik ve Denetim Karnesini yazdirir")
    p_audit.add_argument("--data-dir", type=str, help="SQLite veritabani klasoru")
    p_audit.add_argument("--days", type=int, default=30, help="Raporlanacak gun sayisi")

    p_setup = sub.add_parser(
        "setup",
        help="Claude Desktop ve/veya Cursor icin tek tik kurulum sihirbazini baslatir",
    )
    p_setup.add_argument(
        "--target",
        choices=["claude", "cursor", "both"],
        help="Hedef istemci (belirtilmezse sorulur)",
    )
    p_setup.add_argument("--docs-dir", type=str, help="Indekslenecek yerel dokuman klasoru")
    p_setup.add_argument("--data-dir", type=str, help="Qdrant ve SQLite veri klasoru")
    p_setup.add_argument("--policy", type=str, help="Erisim politikasi YAML dosyasi")
    p_setup.add_argument(
        "--non-interactive",
        action="store_true",
        help="Kullaniciya soru sormadan varsayilanlarla kur",
    )
    p_setup.add_argument(
        "--skip-index",
        action="store_true",
        help="Kurulum sonunda otomatik indekslemeyi atla",
    )
    p_setup.add_argument(
        "--uninstall",
        action="store_true",
        help="turkdoc kaydini secilen istemciden kaldir",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "serve":
        run_stdio_server(_build_settings(args))
        return
    if args.command == "index":
        sys.exit(_cmd_index(args))
    if args.command == "search":
        sys.exit(_cmd_search(args))
    if args.command == "audit":
        sys.exit(_cmd_audit(args))

    if args.command == "setup":
        sys.exit(
            run_setup_wizard(
                target=args.target,
                docs_dir=Path(args.docs_dir) if args.docs_dir else None,
                data_dir=Path(args.data_dir) if args.data_dir else None,
                policy_path=Path(args.policy) if args.policy else None,
                interactive=not args.non_interactive,
                skip_index=args.skip_index,
                uninstall=args.uninstall,
            )
        )


if __name__ == "__main__":
    main()