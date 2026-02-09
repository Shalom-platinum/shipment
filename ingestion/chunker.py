"""
Text chunker using LangChain's RecursiveCharacterTextSplitter.

Splits page-level text into overlapping chunks suitable for
embedding and retrieval.
"""

from __future__ import annotations

import logging

from langchain_text_splitters import RecursiveCharacterTextSplitter

from config.settings import CHUNK_SIZE, CHUNK_OVERLAP

logger = logging.getLogger(__name__)


def chunk_pages(
    pages: list[dict],
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[dict]:
    """
    Split page-level texts into smaller chunks.

    Parameters
    ----------
    pages : list[dict]
        Output of ``pdf_parser.extract_text_from_pdf``.
        Each dict has keys ``page`` (int) and ``text`` (str).
    chunk_size : int, optional
        Override the default chunk size from settings.
    chunk_overlap : int, optional
        Override the default chunk overlap from settings.

    Returns
    -------
    list[dict]
        Each dict has:
            chunk_index (int) – global ordering across the document
            content     (str) – the chunk text
            page_numbers (str) – e.g. "5" or "5-6" if chunk spans pages
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size or CHUNK_SIZE,
        chunk_overlap=chunk_overlap or CHUNK_OVERLAP,
        length_function=len,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks: list[dict] = []
    idx = 0

    for page_info in pages:
        page_num = page_info["page"]
        splits = splitter.split_text(page_info["text"])
        for text_part in splits:
            chunks.append(
                {
                    "chunk_index": idx,
                    "content": text_part,
                    "page_numbers": str(page_num),
                }
            )
            idx += 1

    logger.info("Created %d chunks from %d pages.", len(chunks), len(pages))
    return chunks
