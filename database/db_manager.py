"""
Database manager for SQL Server 2025 vector operations.

Handles:
  - Connection pooling via pyodbc
  - Document & chunk INSERT operations
  - Vector similarity search using VECTOR_DISTANCE()
  - Duplicate detection by file hash
"""

from __future__ import annotations

import json
import logging
from typing import Optional

import pyodbc

from config.settings import get_connection_string, TOP_K_RESULTS

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Thin wrapper around pyodbc for the ShipmentAI database."""

    def __init__(self, connection_string: Optional[str] = None):
        self._conn_str = connection_string or get_connection_string()
        self._conn: Optional[pyodbc.Connection] = None

    # ------------------------------------------------------------------
    # Connection helpers
    # ------------------------------------------------------------------
    def connect(self) -> None:
        """Open (or re-open) the database connection."""
        if self._conn is None or self._conn.closed:
            self._conn = pyodbc.connect(self._conn_str)
            logger.info("Connected to SQL Server.")

    def close(self) -> None:
        if self._conn and not self._conn.closed:
            self._conn.close()
            logger.info("Database connection closed.")

    @property
    def connection(self) -> pyodbc.Connection:
        self.connect()
        return self._conn  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Document operations
    # ------------------------------------------------------------------
    def document_exists(self, file_hash: str) -> bool:
        """Return True if a document with this SHA-256 hash is already ingested."""
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT 1 FROM documents WHERE file_hash = ?", (file_hash,)
        )
        return cursor.fetchone() is not None

    def insert_document(
        self,
        filename: str,
        file_hash: str,
        title: Optional[str] = None,
        page_count: Optional[int] = None,
    ) -> int:
        """Insert a new document record and return its id."""
        cursor = self.connection.cursor()
        cursor.execute(
            """
            INSERT INTO documents (filename, title, page_count, file_hash)
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?)
            """,
            (filename, title, page_count, file_hash),
        )
        doc_id: int = cursor.fetchone()[0]
        self.connection.commit()
        logger.info("Inserted document id=%d  filename=%s", doc_id, filename)
        return doc_id

    # ------------------------------------------------------------------
    # Chunk operations
    # ------------------------------------------------------------------
    def insert_chunks(
        self,
        document_id: int,
        chunks: list[dict],
    ) -> int:
        """
        Bulk-insert chunks for a document.

        Each element in *chunks* must be a dict with keys:
            chunk_index, content, page_numbers (str|None), embedding (list[float])

        Returns the number of rows inserted.
        """
        cursor = self.connection.cursor()
        rows = 0
        for ch in chunks:
            embedding_json = json.dumps(ch["embedding"])
            cursor.execute(
                """
                INSERT INTO chunks
                    (document_id, chunk_index, content, page_numbers, embedding)
                VALUES
                    (?, ?, ?, ?, CAST(CAST(? AS VARCHAR(MAX)) AS VECTOR(768)))
                """,
                (
                    document_id,
                    ch["chunk_index"],
                    ch["content"],
                    ch.get("page_numbers"),
                    embedding_json,
                ),
            )
            rows += 1
        self.connection.commit()
        logger.info(
            "Inserted %d chunks for document_id=%d", rows, document_id
        )
        return rows

    # ------------------------------------------------------------------
    # Vector similarity search
    # ------------------------------------------------------------------
    def search_similar_chunks(
        self,
        query_embedding: list[float],
        top_k: int | None = None,
    ) -> list[dict]:
        """
        Find the *top_k* most similar chunks using cosine distance.

        Returns a list of dicts with keys:
            chunk_id, content, page_numbers, filename, distance
        """
        k = top_k or TOP_K_RESULTS
        embedding_json = json.dumps(query_embedding)
        cursor = self.connection.cursor()
        cursor.execute(
            """
            SELECT TOP (?)
                c.id            AS chunk_id,
                c.content,
                c.page_numbers,
                d.filename,
                VECTOR_DISTANCE('cosine', c.embedding, CAST(CAST(? AS VARCHAR(MAX)) AS VECTOR(768))) AS distance
            FROM chunks c
            INNER JOIN documents d ON d.id = c.document_id
            ORDER BY distance ASC
            """,
            (k, embedding_json),
        )
        results = []
        for row in cursor.fetchall():
            results.append(
                {
                    "chunk_id": row.chunk_id,
                    "content": row.content,
                    "page_numbers": row.page_numbers,
                    "filename": row.filename,
                    "distance": row.distance,
                }
            )
        return results

    # ------------------------------------------------------------------
    # Document management
    # ------------------------------------------------------------------
    def list_documents(self) -> list[dict]:
        """Return all ingested documents with chunk counts."""
        cursor = self.connection.cursor()
        cursor.execute(
            """
            SELECT
                d.id,
                d.filename,
                d.title,
                d.page_count,
                d.ingested_at,
                COUNT(c.id) AS chunk_count
            FROM documents d
            LEFT JOIN chunks c ON c.document_id = d.id
            GROUP BY d.id, d.filename, d.title, d.page_count, d.ingested_at
            ORDER BY d.ingested_at DESC
            """
        )
        results = []
        for row in cursor.fetchall():
            results.append(
                {
                    "id": row.id,
                    "filename": row.filename,
                    "title": row.title,
                    "page_count": row.page_count,
                    "ingested_at": str(row.ingested_at),
                    "chunk_count": row.chunk_count,
                }
            )
        return results

    def delete_document_by_id(self, doc_id: int) -> bool:
        """Delete a document and its chunks by document ID. Returns True if found."""
        cursor = self.connection.cursor()
        # Chunks are deleted automatically via ON DELETE CASCADE
        cursor.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        deleted = cursor.rowcount > 0
        self.connection.commit()
        if deleted:
            logger.info("Deleted document id=%d and its chunks.", doc_id)
        else:
            logger.warning("No document found with id=%d.", doc_id)
        return deleted

    def delete_document_by_filename(self, filename: str) -> int:
        """Delete all documents matching a filename. Returns number deleted."""
        cursor = self.connection.cursor()
        cursor.execute("DELETE FROM documents WHERE filename = ?", (filename,))
        count = cursor.rowcount
        self.connection.commit()
        if count:
            logger.info("Deleted %d document(s) matching '%s'.", count, filename)
        else:
            logger.warning("No documents found matching '%s'.", filename)
        return count

    # ------------------------------------------------------------------
    # Chat history (optional)
    # ------------------------------------------------------------------
    def save_chat_message(
        self, session_id: str, role: str, content: str
    ) -> None:
        cursor = self.connection.cursor()
        cursor.execute(
            """
            INSERT INTO chat_history (session_id, role, content)
            VALUES (?, ?, ?)
            """,
            (session_id, role, content),
        )
        self.connection.commit()

    # ------------------------------------------------------------------
    # Sync log
    # ------------------------------------------------------------------
    def log_sync(
        self, sync_type: str, status: str, details: Optional[str] = None
    ) -> None:
        cursor = self.connection.cursor()
        cursor.execute(
            """
            INSERT INTO sync_log (sync_type, status, details)
            VALUES (?, ?, ?)
            """,
            (sync_type, status, details),
        )
        self.connection.commit()
