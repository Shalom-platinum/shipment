"""
RAG Agent built with Semantic Kernel (Microsoft Agent Framework) + Ollama.

This module:
  1. Accepts a user question
  2. Generates an embedding for the question (via Ollama)
  3. Retrieves the most relevant chunks from SQL Server 2025 vector search
  4. Builds a grounded prompt with the retrieved context
  5. Streams the answer from the local Ollama LLM via Semantic Kernel
"""

from __future__ import annotations

import logging
from typing import AsyncGenerator

from semantic_kernel.connectors.ai.ollama import (
    OllamaChatCompletion,
    OllamaChatPromptExecutionSettings,
)
from semantic_kernel.contents import ChatHistory

from config.settings import (
    OLLAMA_HOST,
    OLLAMA_MODEL_ID,
    TOP_K_RESULTS,
)
from database.db_manager import DatabaseManager
from ingestion.embedder import generate_embedding

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------------
# System prompt – instructs the LLM to behave as a marine-tech assistant
# -------------------------------------------------------------------------
SYSTEM_PROMPT = """\
You are an expert marine vessel troubleshooting assistant deployed on a cargo ship.
You help onboard engineers diagnose and resolve technical problems with engines,
navigation systems, electrical systems, safety equipment, and other shipboard machinery.

RULES:
1. Base your answers ONLY on the provided context passages. If the context does not
   contain enough information, say so honestly – do NOT hallucinate.
2. When citing information, reference the source document filename and page number(s).
3. Keep answers practical, concise, and written for field engineers.
4. If a question is ambiguous, ask a clarifying question before answering.
5. Use numbered steps for procedures and bullet points for lists.
"""


def _build_context_prompt(results: list[dict]) -> str:
    """Format retrieval results into a context block for the LLM."""
    if not results:
        return "(No relevant passages found in the knowledge base.)"

    sections: list[str] = []
    for i, r in enumerate(results, 1):
        source = r["filename"]
        pages = r["page_numbers"] or "N/A"
        sections.append(
            f"--- Passage {i} [Source: {source}, Page(s): {pages}] ---\n"
            f"{r['content']}"
        )
    return "\n\n".join(sections)


class RAGAgent:
    """
    Retrieval-Augmented Generation agent.

    Uses:
      - ``DatabaseManager`` for vector search
      - ``generate_embedding`` (Ollama) for query embedding
      - ``OllamaChatCompletion`` (Semantic Kernel) for LLM generation
    """

    def __init__(
        self,
        db: DatabaseManager | None = None,
        llm_model: str | None = None,
        ollama_host: str | None = None,
        top_k: int | None = None,
    ):
        self.db = db or DatabaseManager()
        self.db.connect()

        self._model = llm_model or OLLAMA_MODEL_ID
        self._host = ollama_host or OLLAMA_HOST
        self._top_k = top_k or TOP_K_RESULTS

        # Semantic Kernel – Ollama chat completion service
        self._service = OllamaChatCompletion(
            ai_model_id=self._model,
            host=self._host,
        )
        self._settings = OllamaChatPromptExecutionSettings()
        logger.info(
            "RAGAgent initialised  model=%s  host=%s", self._model, self._host
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _retrieve_context(self, question: str) -> list[dict]:
        """Embed the question and search for similar chunks."""
        query_emb = generate_embedding(question)
        return self.db.search_similar_chunks(query_emb, top_k=self._top_k)

    def _build_chat_history(self, question: str, context_block: str) -> ChatHistory:
        """Build a ChatHistory object with system prompt + user message."""
        history = ChatHistory()
        history.add_system_message(SYSTEM_PROMPT)
        history.add_user_message(
            f"### Retrieved Context\n{context_block}\n\n"
            f"### Question\n{question}"
        )
        return history

    # ------------------------------------------------------------------
    # Core query flow
    # ------------------------------------------------------------------
    async def ask(self, question: str) -> str:
        """
        End-to-end RAG: retrieve context → generate answer.

        Returns the complete answer as a string.
        """
        results = self._retrieve_context(question)
        context_block = _build_context_prompt(results)
        history = self._build_chat_history(question, context_block)

        responses = await self._service.get_chat_message_contents(
            chat_history=history,
            settings=self._settings,
        )
        answer = str(responses[0]) if responses else ""
        return answer

    async def ask_stream(
        self, question: str
    ) -> AsyncGenerator[str, None]:
        """
        Streaming RAG: retrieve context → stream answer token-by-token.

        Yields string chunks as they arrive from Ollama.
        """
        results = self._retrieve_context(question)
        context_block = _build_context_prompt(results)
        history = self._build_chat_history(question, context_block)

        async for chunk_list in self._service.get_streaming_chat_message_contents(
            chat_history=history,
            settings=self._settings,
        ):
            for chunk in chunk_list:
                if chunk.content:
                    yield chunk.content

    def get_sources(self, question: str) -> list[dict]:
        """Return raw retrieval results for transparency / citations."""
        return self._retrieve_context(question)
