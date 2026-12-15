from pathlib import Path

from turkdoc_mcp.ingestion import DocumentChunk, DocumentTracker, ParsedPage, chunk_pages
from turkdoc_mcp.retrieval import BM25Hit, VectorHit, fuse_rrf


def test_chunker_preserves_turkish_abbreviations_and_pages() -> None:
    pages = [
        ParsedPage(
            rel_path="mevzuat.pdf",
            file_name="mevzuat.pdf",
            page_number=2,
            text="Md. 12 uyarinca Dr. Ali Bey tarafindan onaylanan sure 30 gundur. "
            "Ikinci cumle burada baslar.",
        )
    ]
    chunks = chunk_pages(pages, target_chars=200, overlap_chars=40)
    assert len(chunks) == 1
    assert chunks[0].page_number == 2
    assert "Md. 12" in chunks[0].text


def test_tracker_incremental_sync_detects_add_skip_update_delete(
    tmp_path: Path, sample_docs_dir: Path
) -> None:
    tracker = DocumentTracker(tmp_path / "state.db")
    try:
        plan1 = tracker.plan_sync(sample_docs_dir)
        assert len(plan1.to_process) == 2

        for cand in plan1.to_process:
            chunk = DocumentChunk(
                chunk_id=DocumentChunk.make_id(cand.rel_path, 0),
                rel_path=cand.rel_path,
                file_name=cand.abs_path.name,
                page_number=1,
                chunk_index=0,
                text="ornek metin",
            )
            tracker.upsert_file(cand, [chunk])

        # Degisiklik yoksa hepsi atlanmali
        plan2 = tracker.plan_sync(sample_docs_dir)
        assert len(plan2.to_process) == 0
        assert plan2.unchanged_count == 2

        # Bir dosya silinince plan.to_delete yakalamali
        (sample_docs_dir / "ik" / "bordrolar" / "ocak.txt").unlink()
        plan3 = tracker.plan_sync(sample_docs_dir)
        assert plan3.to_delete == ["ik/bordrolar/ocak.txt"]
    finally:
        tracker.close()


def test_rrf_boosts_chunk_present_in_both_channels() -> None:
    c1 = DocumentChunk("id-1", "a.txt", "a.txt", 1, 0, "birinci")
    c2 = DocumentChunk("id-2", "b.txt", "b.txt", 1, 0, "ikinci")
    c3 = DocumentChunk("id-3", "c.txt", "c.txt", 1, 0, "ucuncu")

    dense_hits = [VectorHit(c1, 0.90), VectorHit(c2, 0.85)]
    bm25_hits = [BM25Hit(c2, 8.5), BM25Hit(c3, 4.0)]

    fused = fuse_rrf(dense_hits, bm25_hits, k=60, dense_weight=0.7, bm25_weight=0.3)
    assert fused[0].chunk.chunk_id == "id-2"
    assert fused[0].dense_rank == 2
    assert fused[0].bm25_rank == 1