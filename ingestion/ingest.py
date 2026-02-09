"""
Ingestion orchestrator – ties together PDF parsing, chunking,
embedding, and database storage.

Usage (CLI):
    python -m ingestion.ingest --pdf-dir ./manuals
    python -m ingestion.ingest --pdf ./manuals/engine_manual.pdf    python -m ingestion.ingest --list
    python -m ingestion.ingest --delete-id 3
    python -m ingestion.ingest --delete-name 'engine_manual.pdf'
    """

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from ingestion.pdf_parser import extract_text_from_pdf, get_file_hash, get_pdf_metadata
from ingestion.chunker import chunk_pages
from ingestion.embedder import embed_chunks
from database.db_manager import DatabaseManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


def ingest_pdf(pdf_path: Path, db: DatabaseManager) -> bool:
    """
    Ingest a single PDF: parse → chunk → embed → store.

    Returns True if the PDF was ingested, False if it was skipped
    (e.g. already in the database).
    """
    logger.info("Processing: %s", pdf_path.name)

    # 1. Dedup check
    file_hash = get_file_hash(pdf_path)
    if db.document_exists(file_hash):
        logger.info("Skipping (already ingested): %s", pdf_path.name)
        return False

    # 2. Extract text
    pages = extract_text_from_pdf(pdf_path)
    if not pages:
        logger.warning("No text extracted from %s – skipping.", pdf_path.name)
        return False

    # 3. Chunk
    chunks = chunk_pages(pages)

    # 4. Embed
    chunks = embed_chunks(chunks)

    # 5. Store metadata
    meta = get_pdf_metadata(pdf_path)
    doc_id = db.insert_document(
        filename=pdf_path.name,
        file_hash=file_hash,
        title=meta["title"],
        page_count=meta["page_count"],
    )

    # 6. Store chunks + embeddings
    db.insert_chunks(doc_id, chunks)
    logger.info(
        "✓ Ingested %s  (%d chunks)", pdf_path.name, len(chunks)
    )
    return True


def ingest_directory(directory: Path, db: DatabaseManager) -> None:
    """Ingest all PDFs in a directory (non-recursive)."""
    pdfs = sorted(directory.glob("*.pdf"))
    if not pdfs:
        logger.warning("No PDF files found in %s", directory)
        return

    logger.info("Found %d PDF(s) in %s", len(pdfs), directory)
    ingested = 0
    for pdf_path in pdfs:
        try:
            if ingest_pdf(pdf_path, db):
                ingested += 1
        except Exception:
            logger.exception("Failed to ingest %s", pdf_path.name)

    logger.info("Ingestion complete: %d / %d files ingested.", ingested, len(pdfs))


# -------------------------------------------------------------------------
# CLI entry point
# -------------------------------------------------------------------------
def list_documents(db: DatabaseManager) -> None:
    """Print a table of all ingested documents."""
    docs = db.list_documents()
    if not docs:
        print("No documents found in the knowledge base.")
        return

    print(f"\n{'ID':<6} {'Chunks':<8} {'Pages':<7} {'Ingested':<22} {'Filename'}")
    print("-" * 90)
    for d in docs:
        print(
            f"{d['id']:<6} {d['chunk_count']:<8} {d['page_count'] or '-':<7} "
            f"{d['ingested_at']:<22} {d['filename']}"
        )
    print(f"\nTotal: {len(docs)} document(s)\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest PDF manuals into the ShipmentAI knowledge base."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--pdf", type=str, help="Path to a single PDF file to ingest."
    )
    group.add_argument(
        "--pdf-dir",
        type=str,
        help="Path to a directory of PDF files to ingest.",
    )
    group.add_argument(
        "--list",
        action="store_true",
        help="List all ingested documents.",
    )
    group.add_argument(
        "--delete-id",
        type=int,
        help="Delete an ingested document by its ID (and all its chunks).",
    )
    group.add_argument(
        "--delete-name",
        type=str,
        help="Delete an ingested document by filename (and all its chunks).",
    )
    args = parser.parse_args()

    db = DatabaseManager()
    db.connect()

    try:
        if args.pdf:
            ingest_pdf(Path(args.pdf), db)
        elif args.pdf_dir:
            ingest_directory(Path(args.pdf_dir), db)
        elif args.list:
            list_documents(db)
        elif args.delete_id is not None:
            db.delete_document_by_id(args.delete_id)
        elif args.delete_name:
            db.delete_document_by_filename(args.delete_name)
    finally:
        db.close()


if __name__ == "__main__":
    main()
