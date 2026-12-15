import argparse
import json
import statistics
import time
from pathlib import Path

from turkdoc_mcp.config import Settings
from turkdoc_mcp.embeddings import BilgeEmbedder
from turkdoc_mcp.ingestion import DocumentTracker
from turkdoc_mcp.retrieval import HybridEngine, LocalVectorStore
from turkdoc_mcp.retrieval.hybrid import SearchMode


def _matches(hit_rel_path: str, hit_file_name: str, hit_page: int, row: dict) -> bool:
    expected_file = str(row["expected_file"]).replace("\\", "/")
    file_ok = expected_file in (hit_rel_path, hit_file_name)
    if not file_ok:
        return False
    expected_page = row.get("expected_page")
    if expected_page is None:
        return True
    return hit_page == int(expected_page)


def evaluate_mode(
    engine: HybridEngine,
    dataset: list[dict],
    mode: SearchMode,
    top_k: int = 5,
) -> dict:
    recalls: list[float] = []
    rrs: list[float] = []
    latencies_ms: list[float] = []

    for row in dataset:
        t0 = time.perf_counter()
        hits = engine.search(query=row["query"], top_k=top_k, mode=mode)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        found_rank: int | None = None
        for rank, hit in enumerate(hits, start=1):
            if _matches(hit.chunk.rel_path, hit.chunk.file_name, hit.chunk.page_number, row):
                found_rank = rank
                break

        recalls.append(1.0 if found_rank is not None else 0.0)
        rrs.append(1.0 / found_rank if found_rank is not None else 0.0)

    sorted_lat = sorted(latencies_ms)
    p95_idx = max(0, int(len(sorted_lat) * 0.95) - 1)
    return {
        "mode": mode,
        "recall_at_k": round(statistics.mean(recalls) * 100, 1),
        "mrr": round(statistics.mean(rrs), 4),
        "p50_ms": round(statistics.median(sorted_lat), 1),
        "p95_ms": round(sorted_lat[p95_idx], 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="turkdoc-mcp BM25 vs Bilge vs Hybrid Benchmark")
    parser.add_argument("--corpus-dir", type=Path, default=Path("benchmarks/dataset/corpus"))
    parser.add_argument("--qa-file", type=Path, default=Path("benchmarks/dataset/qa_ground_truth.jsonl"))
    parser.add_argument("--out-file", type=Path, default=Path("benchmarks/results/report.md"))
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    dataset = [
        json.loads(line)
        for line in args.qa_file.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if not dataset:
        raise SystemExit("QA veri seti bos.")

    bench_data_dir = Path(".turkdoc_bench_data")
    settings = Settings(docs_dir=args.corpus_dir, data_dir=bench_data_dir, idle_timeout_sec=0)
    settings.ensure_dirs()

    embedder = BilgeEmbedder(batch_size=settings.batch_size, idle_timeout_sec=0)
    tracker = DocumentTracker(bench_data_dir / "state.db")
    vector_store = LocalVectorStore(bench_data_dir / "qdrant", vector_dim=settings.vector_dim)
    engine = HybridEngine(settings, embedder, tracker, vector_store)

    try:
        idx_report = engine.sync_folder(force_reindex=True)
        # Isinma (warm-up) sorgusu
        engine.search(dataset[0]["query"], top_k=args.top_k, mode="hybrid")

        modes: list[SearchMode] = ["bm25", "dense", "hybrid"]
        results = [evaluate_mode(engine, dataset, m, top_k=args.top_k) for m in modes]
        peak_vram = embedder.get_peak_vram_mb()

        lines = [
            "# turkdoc-mcp Turkce Retrieval Benchmark Raporu",
            "",
            f"- **Soru Sayisi:** {len(dataset)}",
            f"- **Indekslenen Dosya / Parca:** {idx_report.processed_files} / {idx_report.indexed_chunks}",
            f"- **Indeksleme Suresi:** {idx_report.elapsed_sec} sn",
            f"- **Pik VRAM:** {f'{peak_vram} MB' if peak_vram is not None else 'CPU'}",
            "",
            f"| Mod | Recall@{args.top_k} (%) | MRR | p50 Gecikme (ms) | p95 Gecikme (ms) |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]
        for r in results:
            lines.append(
                f"| `{r['mode']}` | {r['recall_at_k']}% | {r['mrr']:.4f} | {r['p50_ms']} | {r['p95_ms']} |"
            )

        report_text = "\n".join(lines) + "\n"
        args.out_file.parent.mkdir(parents=True, exist_ok=True)
        args.out_file.write_text(report_text, encoding="utf-8")
        print(report_text)
    finally:
        engine.close()


if __name__ == "__main__":
    main()