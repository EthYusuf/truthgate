"""Hybrid fresh retrievers for web and local document sources."""

from truthgate.retrievers.local_rag_retriever import LocalRAGRetriever
from truthgate.retrievers.web_retriever import (
    WebRetriever,
    extract_clean_text,
    extract_published_date,
)

__all__ = [
    "LocalRAGRetriever",
    "WebRetriever",
    "extract_clean_text",
    "extract_published_date",
]
