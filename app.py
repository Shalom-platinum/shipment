"""
Chainlit chat application – the engineer-facing UI.

Start with:
    chainlit run app.py --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import uuid

import chainlit as cl
import chainlit.data as cl_data

from agent.rag_agent import RAGAgent
from database.db_manager import DatabaseManager
from data.chainlit_data_layer import SQLServerDataLayer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

# ---- Data layer for chat history persistence (SQL Server) ---------------
cl_data._data_layer = SQLServerDataLayer()

# Global instances (created once when the server starts)
_db = DatabaseManager()
_agent = RAGAgent(db=_db)


# -------------------------------------------------------------------------
# Authentication – required for Chainlit to show the history sidebar.
# This uses a simple header-auth that auto-logs every visitor in as
# "engineer" so no login screen is shown, but the user identity exists
# for thread ownership.
# -------------------------------------------------------------------------
@cl.header_auth_callback
def header_auth_callback(headers: dict) -> cl.User | None:
    """Auto-authenticate every visitor as 'engineer'."""
    return cl.User(identifier="engineer", metadata={"role": "engineer"})


# -------------------------------------------------------------------------
# Chainlit lifecycle hooks
# -------------------------------------------------------------------------
@cl.on_chat_start
async def on_chat_start():
    """Called when a new chat session begins."""
    session_id = str(uuid.uuid4())
    cl.user_session.set("session_id", session_id)

    await cl.Message(
        content=(
            "**Offshore AI Troubleshooting Assistant**\n\n"
            "I can help you diagnose and resolve technical problems "
            "using the onboard technical manuals.\n\n"
            "Ask me anything — for example:\n"
            "- *What's the procedure for an emergency generator start?*\n"
            "- *How do I troubleshoot low oil pressure on the main engine?*\n"
            "- *What safety checks are required before entering a confined space?*"
        )
    ).send()


@cl.on_chat_resume
async def on_chat_resume(thread: dict):
    """Called when a user clicks a previous conversation in the sidebar."""
    session_id = thread.get("id", str(uuid.uuid4()))
    cl.user_session.set("session_id", session_id)
    logger.info("Resumed thread %s", session_id)


@cl.on_message
async def on_message(message: cl.Message):
    """Called when the user sends a message."""
    session_id = cl.user_session.get("session_id", "unknown")
    question = message.content.strip()

    if not question:
        return

    # Save user message to DB (fire-and-forget)
    try:
        _db.save_chat_message(session_id, "user", question)
    except Exception:
        logger.exception("Failed to save user message to chat_history")

    # Stream the answer back to the user
    response_msg = cl.Message(content="")
    await response_msg.send()

    full_answer = ""
    async for token in _agent.ask_stream(question):
        full_answer += token
        await response_msg.stream_token(token)

    await response_msg.update()

    # Append source citations as a collapsible element
    sources = _agent.get_sources(question)
    if sources:
        citation_lines: list[str] = []
        for i, src in enumerate(sources, 1):
            citation_lines.append(
                f"{i}. **{src['filename']}** — page(s) {src['page_numbers'] or 'N/A'} "
                f"(similarity: {1 - src['distance']:.2f})"
            )
        citations_text = "\n".join(citation_lines)
        elements = [
            cl.Text(
                name="Sources",
                content=citations_text,
                display="side",
            )
        ]
        await cl.Message(
            content="📚 **Sources used for this answer:**",
            elements=elements,
        ).send()

    # Save assistant message to DB
    try:
        _db.save_chat_message(session_id, "assistant", full_answer)
    except Exception:
        logger.exception("Failed to save assistant message to chat_history")
