"""Tests for LocalRAGRetriever SQLite FTS5 indexing and freshness enforcement."""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from truthgate.retrievers.local_rag_retriever import LocalRAGRetriever


def test_local_rag_indexes_only_fresh_docs_and_rejects_old(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    fresh_date = (now - timedelta(days=5)).date().isoformat()
    old_date = (now - timedelta(days=150)).date().isoformat()

    fresh_md = docs_dir / "fresh_guide.md"
    fresh_md.write_text(
        f"---\npublished_at: {fresh_date}\n---\nTruthGate supports SQLite FTS5 local retrieval.\n",
        encoding="utf-8",
    )

    old_md = docs_dir / "old_guide.md"
    old_md.write_text(
        f"---\npublished_at: {old_date}\n---\nTruthGate legacy deprecated info about FTS5.\n",
        encoding="utf-8",
    )

    old_txt = docs_dir / "stale_notes.txt"
    old_txt.write_text("Stale notes mentioning SQLite FTS5.", encoding="utf-8")
    old_ts = (now - timedelta(days=200)).timestamp()
    os.utime(old_txt, (old_ts, old_ts))

    db_path = tmp_path / "index.db"
    retriever = LocalRAGRetriever(db_path=db_path)

    indexed, rejected = retriever.ingest_directory(docs_dir, max_age_days=90, now=now)
    assert [d.title for d in indexed] == ["fresh_guide.md"]
    assert len(rejected) == 2
    assert {r.title for r in rejected} == {"old_guide.md", "stale_notes.txt"}

    results, query_rejected = retriever.search("SQLite FTS5", max_age_days=90, now=now)
    assert len(results) == 1
    assert results[0].title == "fresh_guide.md"
    assert query_rejected == []

    # Even if queried later with a tighter max_age_days=2, the 5-day-old doc is gated out
    tight_results, tight_rejected = retriever.search("SQLite FTS5", max_age_days=2, now=now)
    assert tight_results == []
    assert len(tight_rejected) == 1
