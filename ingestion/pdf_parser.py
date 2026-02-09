"""
PDF text extraction using PyMuPDF (fitz).

Extracts page-level text from each PDF so downstream modules
can chunk and embed the content.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


def extract_text_from_pdf(pdf_path: str | Path) -> list[dict]:
    """
    Extract text from every page of a PDF file.

    Returns a list of dicts:
        [{"page": 1, "text": "..."}, ...]
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    doc = fitz.open(str(pdf_path))
    pages: list[dict] = []
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text")
        if text.strip():
            pages.append({"page": page_num + 1, "text": text})
    doc.close()
    logger.info(
        "Extracted %d non-empty pages from %s", len(pages), pdf_path.name
    )
    return pages


def get_file_hash(pdf_path: str | Path) -> str:
    """Return the SHA-256 hex digest of a file (used for dedup)."""
    h = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def get_pdf_metadata(pdf_path: str | Path) -> dict:
    """Return basic PDF metadata (title, page count)."""
    doc = fitz.open(str(pdf_path))
    meta = {
        "title": doc.metadata.get("title") or Path(pdf_path).stem,
        "page_count": len(doc),
    }
    doc.close()
    return meta
