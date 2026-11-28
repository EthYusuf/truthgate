"""Local SQLite FTS5 RAG retriever with strict freshness gating."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dateutil import parser as date_parser
from pypdf import PdfReader

from truthgate.core.freshness_gate import filter_fresh_documents, normalize_to_utc
from truthgate.core.models import RejectedSource, SourceDocument

SUPPORTED_EXTENSIONS = {".pdf", ".md", ".txt"}


def _extract_frontmatter_date(text: str) -> datetime | None:
    """Extract date/published_at from YAML frontmatter if present."""
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    frontmatter = parts[1]
    match = re.search(r"^(?:published_at|date)\s*:\s*(.+)$", frontmatter, re.MULTILINE | re.IGNORECASE)
    if not match:
        return None
    raw_val = match.group(1).strip().strip("\"'")
    try:
        return normalize_to_utc(date_parser.parse(raw_val))
    except (ValueError, OverflowError, TypeError):
        return None


def _read_local_file(path: Path) -> tuple[str, datetime | None]:
    """Read text content and determine publication timestamp for a local file."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        content = "\n".join(pages).strip()
        pub_dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return content, pub_dt

    content = path.read_text(encoding="utf-8", errors="replace").strip()
    pub_dt = _extract_frontmatter_date(content)
    if pub_dt is None:
        pub_dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return content, pub_dt


def _sanitize_fts_query(query: str) -> str:
    """Convert an arbitrary user query into a safe FTS5 OR-token query."""
    tokens = re.findall(r"[\w]+", query, flags=re.UNICODE)
    if not tokens:
        return ""
    return " OR ".join(f'"{tok}"' for tok in tokens[:16])


class LocalRAGRetriever:
    """Indexes and queries only fresh local (.pdf, .md, .txt) documents via SQLite FTS5."""

    def __init__(self, db_path: str | Path = ".truthgate/index.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS docs_meta (
                    doc_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    published_at TEXT,
                    root_domain TEXT NOT NULL,
                    content TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
                    doc_id UNINDEXED,
                    title,
                    content
                )
                """
            )
            conn.commit()

    def ingest_directory(
        self,
        directory: str | Path,
        max_age_days: int = 90,
        allow_undated: bool = False,
        now: datetime | None = None,
    ) -> tuple[list[SourceDocument], list[RejectedSource]]:
        """Scan directory for .pdf/.md/.txt files and index ONLY fresh documents."""
        root = Path(directory)
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Directory not found: {directory}")

        candidates: list[SourceDocument] = []
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            try:
                content, pub_dt = _read_local_file(file_path)
            except Exception as exc:
                # Skip unreadable files cleanly
                continue

            if not content:
                continue

            resolved = str(file_path.resolve())
            doc_id = f"local_{hashlib.sha256(resolved.encode('utf-8')).hexdigest()[:16]}"
            candidates.append(
                SourceDocument(
                    id=doc_id,
                    title=file_path.name,
                    url=f"local://{resolved}",
                    content=content,
                    published_at=pub_dt,
                    root_domain="local",
                    source_type="local",
                    metadata={"file_path": resolved},
                )
            )

        fresh_docs, rejected = filter_fresh_documents(
            candidates,
            max_age_days=max_age_days,
            allow_undated=allow_undated,
            now=now,
        )

        with self._connect() as conn:
            # Remove any rejected docs if they were previously indexed
            for rej in rejected:
                if rej.url.startswith("local://"):
                    resolved = rej.url[len("local://") :]
                    rej_id = f"local_{hashlib.sha256(resolved.encode('utf-8')).hexdigest()[:16]}"
                    conn.execute("DELETE FROM docs_meta WHERE doc_id = ?", (rej_id,))
                    conn.execute("DELETE FROM docs_fts WHERE doc_id = ?", (rej_id,))

            for doc in fresh_docs:
                pub_iso = doc.published_at.isoformat() if doc.published_at else None
                conn.execute("DELETE FROM docs_meta WHERE doc_id = ?", (doc.id,))
                conn.execute("DELETE FROM docs_fts WHERE doc_id = ?", (doc.id,))
                conn.execute(
                    """
                    INSERT INTO docs_meta (doc_id, title, url, published_at, root_domain, content)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (doc.id, doc.title, doc.url, pub_iso, doc.root_domain, doc.content),
                )
                conn.execute(
                    "INSERT INTO docs_fts (doc_id, title, content) VALUES (?, ?, ?)",
                    (doc.id, doc.title, doc.content),
                )
            conn.commit()

        return fresh_docs, rejected

    def search(
        self,
        query: str,
        max_age_days: int = 90,
        limit: int = 5,
        allow_undated: bool = False,
        now: datetime | None = None,
    ) -> tuple[list[SourceDocument], list[RejectedSource]]:
        """Query indexed local documents and re-verify freshness before returning."""
        fts_query = _sanitize_fts_query(query)
        if not fts_query:
            return [], []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.doc_id, m.title, m.url, m.published_at, m.root_domain, m.content
                FROM docs_fts f
                JOIN docs_meta m ON f.doc_id = m.doc_id
                WHERE docs_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (fts_query, limit * 2),
            ).fetchall()

        docs: list[SourceDocument] = []
        for doc_id, title, url, pub_iso, root_domain, content in rows:
            pub_dt = date_parser.parse(pub_iso) if pub_iso else None
            docs.append(
                SourceDocument(
                    id=doc_id,
                    title=title,
                    url=url,
                    content=content,
                    published_at=pub_dt,
                    root_domain=root_domain,
                    source_type="local",
                )
            )

        fresh, rejected = filter_fresh_documents(
            docs,
            max_age_days=max_age_days,
            allow_undated=allow_undated,
            now=now,
        )
        return fresh[:limit], rejected
