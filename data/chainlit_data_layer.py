"""
Custom Chainlit data layer backed by SQL Server.

This enables the chat-history sidebar in the Chainlit UI so engineers
can revisit previous conversations.  Everything is stored in the same
SQL Server instance used for the knowledge base — fully offline.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pyodbc

from chainlit.data.base import BaseDataLayer
from chainlit.types import (
    Feedback,
    Pagination,
    PaginatedResponse,
    ThreadDict,
    ThreadFilter,
)
from chainlit.step import StepDict
from chainlit.element import ElementDict
from chainlit.user import PersistedUser, User

from config.settings import get_connection_string

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLServerDataLayer(BaseDataLayer):
    """SQL Server-backed data layer for Chainlit chat history."""

    def __init__(self, connection_string: str | None = None):
        self._conn_str = connection_string or get_connection_string()
        self._conn: pyodbc.Connection | None = None
        self._ensure_connection()
        logger.info("SQLServerDataLayer initialised.")

    def _ensure_connection(self) -> pyodbc.Connection:
        if self._conn is None or self._conn.closed:
            self._conn = pyodbc.connect(self._conn_str)
        return self._conn

    @property
    def conn(self) -> pyodbc.Connection:
        return self._ensure_connection()

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------
    async def close(self) -> None:
        if self._conn and not self._conn.closed:
            self._conn.close()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    async def get_user(self, identifier: str) -> Optional[PersistedUser]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM cl_users WHERE identifier = ?", (identifier,))
        row = cur.fetchone()
        if not row:
            return None
        return PersistedUser(
            id=row.id,
            identifier=row.identifier,
            metadata=json.loads(row.metadata or "{}"),
            createdAt=row.created_at,
        )

    async def create_user(self, user: User) -> Optional[PersistedUser]:
        existing = await self.get_user(user.identifier)
        if existing:
            return existing
        user_id = str(uuid.uuid4())
        now = _now_iso()
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO cl_users (id, identifier, metadata, created_at) VALUES (?, ?, ?, ?)",
            (user_id, user.identifier, json.dumps(user.metadata or {}), now),
        )
        self.conn.commit()
        return PersistedUser(
            id=user_id,
            identifier=user.identifier,
            metadata=user.metadata or {},
            createdAt=now,
        )

    # ------------------------------------------------------------------
    # Threads
    # ------------------------------------------------------------------
    async def list_threads(
        self, pagination: Pagination, filters: ThreadFilter
    ) -> PaginatedResponse[ThreadDict]:
        conditions: list[str] = []
        params: list[Any] = []

        if filters.userId:
            conditions.append("user_id = ?")
            params.append(filters.userId)

        if filters.search:
            conditions.append("name LIKE ?")
            params.append(f"%{filters.search}%")

        if pagination.cursor:
            conditions.append("created_at < ?")
            params.append(pagination.cursor)

        limit = pagination.first + 1  # fetch one extra to detect next page

        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        query = f"SELECT TOP ({limit}) * FROM cl_threads{where} ORDER BY created_at DESC"

        cur = self.conn.cursor()
        cur.execute(query, tuple(params))
        rows = cur.fetchall()

        has_more = len(rows) > pagination.first
        rows = rows[: pagination.first]

        threads: list[ThreadDict] = []
        for r in rows:
            steps = self._get_steps_for_thread(r.id)
            threads.append(
                ThreadDict(
                    id=r.id,
                    createdAt=r.created_at,
                    name=r.name or "New Chat",
                    userId=r.user_id,
                    userIdentifier=r.user_identifier,
                    tags=json.loads(r.tags or "[]"),
                    metadata=json.loads(r.metadata or "{}"),
                    steps=steps,
                    elements=[],
                )
            )

        return PaginatedResponse(
            data=threads,
            pageInfo={
                "hasNextPage": has_more,
                "startCursor": threads[0]["createdAt"] if threads else None,
                "endCursor": threads[-1]["createdAt"] if threads else None,
            },
        )

    async def get_thread(self, thread_id: str) -> Optional[ThreadDict]:
        cur = self.conn.cursor()
        cur.execute("SELECT * FROM cl_threads WHERE id = ?", (thread_id,))
        row = cur.fetchone()
        if not row:
            return None
        steps = self._get_steps_for_thread(thread_id)
        elements = self._get_elements_for_thread(thread_id)
        return ThreadDict(
            id=row.id,
            createdAt=row.created_at,
            name=row.name or "New Chat",
            userId=row.user_id,
            userIdentifier=row.user_identifier,
            tags=json.loads(row.tags or "[]"),
            metadata=json.loads(row.metadata or "{}"),
            steps=steps,
            elements=elements,
        )

    async def get_thread_author(self, thread_id: str) -> str:
        cur = self.conn.cursor()
        cur.execute(
            "SELECT user_identifier FROM cl_threads WHERE id = ?", (thread_id,)
        )
        row = cur.fetchone()
        return row.user_identifier if row else ""

    async def update_thread(
        self,
        thread_id: str,
        name: Optional[str] = None,
        user_id: Optional[str] = None,
        metadata: Optional[Dict] = None,
        tags: Optional[List[str]] = None,
    ) -> None:
        cur = self.conn.cursor()
        cur.execute("SELECT id FROM cl_threads WHERE id = ?", (thread_id,))
        existing = cur.fetchone()

        if existing:
            updates: list[str] = []
            params: list[Any] = []
            if name is not None:
                updates.append("name = ?")
                params.append(name)
            if user_id is not None:
                updates.append("user_id = ?")
                params.append(user_id)
            if metadata is not None:
                updates.append("metadata = ?")
                params.append(json.dumps(metadata))
            if tags is not None:
                updates.append("tags = ?")
                params.append(json.dumps(tags))
            if updates:
                params.append(thread_id)
                cur.execute(
                    f"UPDATE cl_threads SET {', '.join(updates)} WHERE id = ?",
                    tuple(params),
                )
                self.conn.commit()
        else:
            cur.execute(
                """INSERT INTO cl_threads
                   (id, name, user_id, metadata, tags, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    thread_id,
                    name or "New Chat",
                    user_id,
                    json.dumps(metadata or {}),
                    json.dumps(tags or []),
                    _now_iso(),
                ),
            )
            self.conn.commit()

    async def delete_thread(self, thread_id: str) -> None:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_steps WHERE thread_id = ?", (thread_id,))
        cur.execute("DELETE FROM cl_elements WHERE thread_id = ?", (thread_id,))
        cur.execute("DELETE FROM cl_threads WHERE id = ?", (thread_id,))
        self.conn.commit()

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------
    async def create_step(self, step_dict: StepDict) -> None:
        step_id = step_dict.get("id", str(uuid.uuid4()))
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_steps WHERE id = ?", (step_id,))
        cur.execute(
            """INSERT INTO cl_steps
               (id, thread_id, parent_id, name, type, input, output,
                metadata, created_at, start_time, end_time, is_error, data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                step_id,
                step_dict.get("threadId"),
                step_dict.get("parentId"),
                step_dict.get("name"),
                step_dict.get("type"),
                step_dict.get("input", ""),
                step_dict.get("output", ""),
                json.dumps(step_dict.get("metadata") or {}),
                step_dict.get("createdAt", _now_iso()),
                step_dict.get("start"),
                step_dict.get("end"),
                1 if step_dict.get("isError") else 0,
                json.dumps(step_dict),
            ),
        )
        self.conn.commit()

    async def update_step(self, step_dict: StepDict) -> None:
        await self.create_step(step_dict)

    async def delete_step(self, step_id: str) -> None:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_steps WHERE id = ?", (step_id,))
        self.conn.commit()

    def _get_steps_for_thread(self, thread_id: str) -> list[StepDict]:
        cur = self.conn.cursor()
        cur.execute(
            "SELECT data FROM cl_steps WHERE thread_id = ? ORDER BY created_at ASC",
            (thread_id,),
        )
        return [json.loads(r.data) for r in cur.fetchall()]

    # ------------------------------------------------------------------
    # Elements
    # ------------------------------------------------------------------
    async def create_element(self, element: "ElementDict") -> None:
        el_id = element.get("id", str(uuid.uuid4()))
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_elements WHERE id = ?", (el_id,))
        cur.execute(
            """INSERT INTO cl_elements
               (id, thread_id, name, type, url, mime, metadata, data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                el_id,
                element.get("threadId"),
                element.get("name"),
                element.get("type"),
                element.get("url"),
                element.get("mime"),
                json.dumps(element.get("metadata") or {}),
                json.dumps(element),
            ),
        )
        self.conn.commit()

    async def get_element(
        self, thread_id: str, element_id: str
    ) -> Optional[ElementDict]:
        cur = self.conn.cursor()
        cur.execute(
            "SELECT data FROM cl_elements WHERE id = ? AND thread_id = ?",
            (element_id, thread_id),
        )
        row = cur.fetchone()
        return json.loads(row.data) if row else None

    async def delete_element(
        self, element_id: str, thread_id: Optional[str] = None
    ) -> None:
        cur = self.conn.cursor()
        if thread_id:
            cur.execute(
                "DELETE FROM cl_elements WHERE id = ? AND thread_id = ?",
                (element_id, thread_id),
            )
        else:
            cur.execute("DELETE FROM cl_elements WHERE id = ?", (element_id,))
        self.conn.commit()

    def _get_elements_for_thread(self, thread_id: str) -> list[ElementDict]:
        cur = self.conn.cursor()
        cur.execute(
            "SELECT data FROM cl_elements WHERE thread_id = ?", (thread_id,)
        )
        return [json.loads(r.data) for r in cur.fetchall()]

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------
    async def upsert_feedback(self, feedback: Feedback) -> str:
        fb_id = feedback.id or str(uuid.uuid4())
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_feedbacks WHERE id = ?", (fb_id,))
        cur.execute(
            """INSERT INTO cl_feedbacks
               (id, step_id, value, strategy, comment, data)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                fb_id,
                feedback.forId,
                feedback.value,
                feedback.strategy,
                feedback.comment,
                json.dumps({"id": fb_id, **feedback.model_dump()}),
            ),
        )
        self.conn.commit()
        return fb_id

    async def delete_feedback(self, feedback_id: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM cl_feedbacks WHERE id = ?", (feedback_id,))
        deleted = cur.rowcount > 0
        self.conn.commit()
        return deleted

    async def get_favorite_steps(self, user_id: str) -> List[StepDict]:
        return []

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    def build_debug_url(self) -> str:
        return ""
